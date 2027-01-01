"""What happens to one uploaded file: read it, hide personal details, pick out the facts.

Personal details are removed before anything is extracted, so neither the extraction rules nor a
language model ever works on the original text."""

import uuid
from bisect import bisect_right
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime

from sqlalchemy import Engine, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app import llm, queue, redact, storage
from app.config import Settings
from app.dates import Experience, experience
from app.db import tenant
from app.extract import Item, extract
from app.logs import log
from app.models import Document, ExtractedField, Flag, LlmUsage, Org, ResumeFile, ResumeSection
from app.parsing.model import NOTES, REASONS, Parsed, Refused
from app.parsing.sandbox import parse
from app.ranking import orders
from app.sections import Section, assemble
from app.states import Status

PARSER_VERSION = "3"

FLAGS = {
    **NOTES,
    "hidden_text": "Hidden text was found. It is not part of the resume text and is not used.",
    "hard_to_see": "Some text may be hard or impossible to see in the file. It is kept in the "
    "resume text. Compare it with the file.",
    "gives_orders": "The resume tells the reader or the software how to judge it. That sentence is "
    "left out of scoring.",
    "model_unavailable": "The language model could not be used. Simpler rules read this resume.",
    "model_budget": "Today's language model budget is used up. Simpler rules read this resume.",
    "model_unusable": "The language model gave no usable answer. Check the details below.",
    "nothing_extracted": "No jobs, education or skills were recognised.",
    "dates_unclear": "Some job dates could not be understood and are not counted.",
    **redact.UNSURE,
}
# These say that a person should look here first.
REVIEW = {
    *redact.UNSURE,
    "hidden_text",
    "hard_to_see",
    "may_cover",
    "gives_orders",
    "model_unusable",
    "nothing_extracted",
}


@dataclass(frozen=True)
class Result:
    text: str
    blind: redact.Blind
    sections: list[Section]  # positions in the blind text
    items: list[Item]
    method: str
    worked: Experience
    flags: list[tuple[str, int | None, str | None]]
    starts: list[int]
    pages: list[int]

    @property
    def needs_review(self) -> bool:
        return any(code in REVIEW for code, _, _ in self.flags)

    def page_at(self, offset: int) -> int:
        return self.pages[max(bisect_right(self.starts, offset) - 1, 0)]


Extractor = Callable[[str], list[Item]]


def analyse(parsed: Parsed, today: date, model: Extractor | None, method: str) -> Result:
    text, starts, sections = assemble(parsed.lines)
    found = redact.redact(text, sections)
    blind = redact.Blind(text, found.spans)
    blind_sections = blind.sections(sections)
    flags: list[tuple[str, int | None, str | None]] = [(n, None, None) for n in parsed.notes]
    for code, runs in (("hidden_text", parsed.hidden), ("hard_to_see", parsed.doubtful)):
        for run in runs[:20]:
            shown = redact.apply(run.text, redact.redact(run.text, []).spans)
            flags.append((code, run.page, f"{shown[:300]} ({run.why})"))
    flags += [(code, None, None) for code in found.unsure]
    flags += [
        ("gives_orders", None, blind.text[a:b].strip()[:300])
        for a, b in orders.find(blind.text)[:20]
    ]

    items: list[Item] | None = None
    if model:
        try:
            items = model(blind.text)
        except OverBudget:
            flags.append(("model_budget", None, None))
        except llm.Unavailable:
            flags.append(("model_unavailable", None, None))
        except llm.Unusable:
            flags.append(("model_unusable", None, None))
    if items is None:
        items, method = extract(blind.text, blind_sections), "rules"

    roles = [i.values for i in items if i.kind == "role"]
    worked = experience([(r["start"], r["end"]) for r in roles], today)
    if worked.unreadable:
        flags.append(("dates_unclear", None, None))
    if not items:
        flags.append(("nothing_extracted", None, None))
    pages = [line.page for line in parsed.lines]
    return Result(text, blind, blind_sections, items, method, worked, flags, starts, pages)


class OverBudget(Exception):
    pass


def _reserve(engine: Engine, item: queue.Claim, usd: float, cap: float) -> None:
    """Book the worst case before the call, so parallel workers cannot pass the cap together."""
    day = datetime.now(UTC).date()
    with tenant(engine, item.org_id) as session:
        booked = insert(LlmUsage).values(org_id=item.org_id, day=day, usd=usd)
        total = LlmUsage.usd + booked.excluded.usd
        if usd > cap or not session.scalar(
            booked.on_conflict_do_update(
                index_elements=["org_id", "day"], set_={"usd": total}, where=total <= cap
            ).returning(LlmUsage.day)
        ):
            raise OverBudget


def _settle(engine: Engine, item: queue.Claim, difference: float) -> None:
    day = datetime.now(UTC).date()
    with tenant(engine, item.org_id) as session:
        usage = session.scalars(
            select(LlmUsage)
            .where(LlmUsage.org_id == item.org_id, LlmUsage.day == day)
            .with_for_update()
        ).first()
        if usage:
            usage.usd = func.greatest(LlmUsage.usd + difference, 0)


_breaker = llm.Breaker()


def _is_demo(engine: Engine, org_id: uuid.UUID) -> bool:
    """A visitor can never cause a paid call."""
    with tenant(engine, org_id) as session:
        ends = session.scalar(select(Org.expires_at).where(Org.id == org_id))
    return ends is not None


def _model(
    engine: Engine, item: queue.Claim, settings: Settings, model: llm.Model | None
) -> Extractor | None:
    if model is None:
        if not settings.llm_extraction:
            return None
        model = llm.Claude(settings)
    chosen = model

    def run(text: str) -> list[Item]:
        _breaker.check()
        reserved = 2 * llm.worst_case_cost(settings, text)  # the call and one repair
        _reserve(engine, item, reserved, settings.llm_daily_cap_usd)
        used: list[float] = []
        try:
            return llm.extract_with_model(chosen, text, _breaker, settings, used.append)
        finally:
            _settle(engine, item, sum(used) - reserved)

    return run


def process(
    engine: Engine, item: queue.Claim, settings: Settings, model: llm.Model | None = None
) -> tuple[Status, str | None]:
    queue.progress(engine, item, "reading", 10)
    with tenant(engine, item.org_id) as session:
        file = session.get_one(ResumeFile, item.file_id)
        key, kind = file.storage_key, file.kind
    try:
        parsed = parse(storage.load(key), kind, settings)
    except Refused as refusal:
        reason = REASONS[refusal.code].format(max_pages=settings.parse_max_pages)
        with tenant(engine, item.org_id) as session:
            queue.finish(session, item, Status.FAILED, "refused", reason)
        return Status.FAILED, refusal.code

    queue.progress(engine, item, "extracting", 60)
    if model is None and _is_demo(engine, item.org_id):
        settings = settings.model_copy(update={"llm_extraction": False})
    method = f"{settings.llm_model} {llm.PROMPT_VERSION}"
    result = analyse(
        parsed, datetime.now(UTC).date(), _model(engine, item, settings, model), method
    )
    stage = "needs_check" if result.needs_review else "ready"
    with tenant(engine, item.org_id) as session:
        queue.finish(session, item, Status.SUCCEEDED, stage, None)
        _store(session, item, parsed, result)
    for code, _, _ in result.flags:
        log.info("resume flagged", extra={"file_id": item.file_id, "reason": code})
    return Status.SUCCEEDED, None


def _store(session: Session, item: queue.Claim, parsed: Parsed, result: Result) -> None:
    owner = {"org_id": item.org_id, "resume_file_id": item.file_id}
    session.add(
        Document(
            **owner,
            parser_version=PARSER_VERSION,
            method=result.method,
            pages=parsed.pages,
            text=result.text,
            blind_text=result.blind.text,
            needs_review=result.needs_review,
            experience_months=result.worked.months,
            experience_approximate=result.worked.approximate,
        )
    )
    session.flush()
    for position, section in enumerate(result.sections):
        session.add(
            ResumeSection(
                **owner,
                position=position,
                kind=section.kind,
                page=section.page,
                blind_start=section.start,
                blind_end=section.end,
            )
        )
    for number, found in enumerate(result.items):
        start = result.blind.to_original(found.start)
        end = result.blind.to_original(found.end, closing=True)
        for name, value in found.values.items():
            if value:
                session.add(
                    ExtractedField(
                        **owner,
                        item=number,
                        name=name,
                        kind=found.kind,
                        value=value,
                        page=result.page_at(start),
                        source_start=start,
                        source_end=end,
                        blind_start=found.start,
                        blind_end=found.end,
                    )
                )
    for position, (code, page, detail) in enumerate(result.flags):
        session.add(Flag(**owner, position=position, code=code, page=page, detail=detail))


class Held(Exception):
    """A person has to check this resume before its text may be used."""


def text_for_scoring(session: Session, file_id: object) -> str:
    """The only way for scoring to get resume text: the blind text, once a person confirmed it.

    Resumes without a flag are held as well. On unseen resumes half had a missed personal detail
    and no flag (docs/EVALS.md), so a missing flag does not mean the text is clean."""
    document = session.scalars(select(Document).where(Document.resume_file_id == file_id)).one()
    if document.checked_at is None:
        raise Held
    return document.blind_text
