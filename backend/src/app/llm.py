"""Extraction with a language model. Off unless LLM_EXTRACTION is set.

The model sees only the blind text, never the original. It returns quotes, and this code finds
each quote in the text: an item whose quote or values are not there is thrown away. The rules in
extract.py take over whenever the model is off, over budget, slow, failing or unusable."""

import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

import anthropic
from pydantic import BaseModel, Field, ValidationError

from app.config import Settings
from app.extract import Item
from app.logs import log
from app.sections import Section

PROMPT_VERSION = "extract-v1"
PROMPT = (Path(__file__).parent / "prompts" / f"{PROMPT_VERSION}.md").read_text()


class RoleOut(BaseModel):
    title: str | None
    company: str | None
    start: str | None
    end: str | None
    quote: str


class EducationOut(BaseModel):
    degree: str | None
    institution: str | None
    year: str | None
    quote: str


class SkillOut(BaseModel):
    name: str
    quote: str


class Extracted(BaseModel):
    roles: list[RoleOut] = Field(max_length=60)
    education: list[EducationOut] = Field(max_length=30)
    skills: list[SkillOut] = Field(max_length=200)


@dataclass(frozen=True)
class Reply:
    parsed: Extracted | None  # None: the answer did not fit the schema
    tokens_in: int
    tokens_out: int


class Unavailable(Exception):
    """The model cannot be used right now: timeout, error, limit or open circuit."""


class Unusable(Exception):
    """The model answered twice and neither answer fits the schema."""


class Model(Protocol):
    def ask(self, text: str, repair: bool) -> Reply: ...


class Claude:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.client = anthropic.Anthropic(timeout=settings.llm_timeout_seconds, max_retries=2)

    def ask(self, text: str, repair: bool) -> Reply:
        # The resume is data. It is fenced, and the closing fence cannot be forged.
        body = text.replace("</resume>", "")
        request = f"<resume>\n{body}\n</resume>"
        if repair:
            request += "\n\nYour last answer did not fit the schema. Answer again, in full."
        try:
            response = self.client.messages.create(
                model=self.settings.llm_model,
                max_tokens=self.settings.llm_max_output_tokens,
                system=PROMPT,
                messages=[{"role": "user", "content": request}],
                output_config={
                    "effort": "low",
                    "format": {
                        "type": "json_schema",
                        "schema": anthropic.transform_schema(Extracted),
                    },
                },
            )
        except (anthropic.APIError, TypeError) as error:  # TypeError: no credentials found
            raise Unavailable(type(error).__name__) from None
        parsed = None
        if response.stop_reason == "end_turn":
            answer = "".join(b.text for b in response.content if b.type == "text")
            try:
                parsed = Extracted.model_validate_json(answer)
            except ValidationError:
                parsed = None
        return Reply(parsed, response.usage.input_tokens, response.usage.output_tokens)


@dataclass
class Breaker:
    """After repeated failures, stop asking for a while instead of waiting for each timeout."""

    failures: int = 0
    open_until: float = 0
    lock: threading.Lock = field(default_factory=threading.Lock)
    limit: int = 3
    rest_seconds: float = 60

    def check(self) -> None:
        with self.lock:
            if time.monotonic() < self.open_until:
                raise Unavailable("circuit open")

    def note(self, ok: bool) -> None:
        with self.lock:
            self.failures = 0 if ok else self.failures + 1
            if self.failures >= self.limit:
                self.open_until = time.monotonic() + self.rest_seconds
                self.failures = 0


def cost(settings: Settings, tokens_in: int, tokens_out: int) -> float:
    return (
        tokens_in * settings.llm_usd_per_mtok_in + tokens_out * settings.llm_usd_per_mtok_out
    ) / 1_000_000


def worst_case_cost(settings: Settings, text: str) -> float:
    """Booked before the call. One token per character is more than any real text needs."""
    return cost(settings, len(text) + len(PROMPT) + 3000, settings.llm_max_output_tokens)


def extract_with_model(
    model: Model, text: str, breaker: Breaker, settings: Settings, spent: Callable[[float], None]
) -> list[Item]:
    breaker.check()
    for attempt in range(2):
        started = time.monotonic()
        try:
            reply = model.ask(text, repair=attempt > 0)
        except Unavailable as error:
            breaker.note(ok=False)
            log.warning("model unavailable", extra={"reason": str(error)})
            raise
        breaker.note(ok=True)
        usd = cost(settings, reply.tokens_in, reply.tokens_out)
        spent(usd)
        log.info(
            "model called",
            extra={
                "model": settings.llm_model,
                "prompt_version": PROMPT_VERSION,
                "tokens_in": reply.tokens_in,
                "tokens_out": reply.tokens_out,
                "cost_usd": round(usd, 6),
                "attempt": attempt + 1,
                "ms": round((time.monotonic() - started) * 1000),
            },
        )
        if reply.parsed is not None:
            return grounded(text, reply.parsed)
    raise Unusable


def grounded(text: str, answer: Extracted) -> list[Item]:
    """Keep only what can be pointed at in the text."""
    out: list[Item] = []
    groups: list[tuple[str, list[Any]]] = [
        ("role", list(answer.roles)),
        ("education", list(answer.education)),
        ("skill", list(answer.skills)),
    ]
    for kind, found in groups:
        for entry in found:
            values: dict[str, str | None] = entry.model_dump(exclude={"quote"})
            place = locate(text, entry.quote)
            if place is None:
                continue
            quote = _flat(text[place[0] : place[1]])
            values = {k: v if v and _flat(v) in quote else None for k, v in values.items()}
            if any(values.values()):
                out.append(Item(kind, values, *place))
    return out


def _flat(text: str) -> str:
    return " ".join(re.findall(r"\w+", text.lower()))


def locate(text: str, quote: str) -> tuple[int, int] | None:
    """Where the quote stands in the text, ignoring differences in spacing only."""
    words = quote.split()
    if not words:
        return None
    found = re.search(r"\s+".join(map(re.escape, words)), text)
    return found.span() if found else None


def paid_extractor(settings: Settings) -> Callable[[str, list[Section]], list[Item]]:
    """For `make evals-model`. Stops at the daily cap."""
    model, breaker = Claude(settings), Breaker()
    total = 0.0

    def add(usd: float) -> None:
        nonlocal total
        total += usd

    def run(text: str, sections: list[Section]) -> list[Item]:
        if total + worst_case_cost(settings, text) > settings.llm_daily_cap_usd:
            raise SystemExit(f"Stopped at the spend cap after ${total:.4f}")
        return extract_with_model(model, text, breaker, settings, add)

    return run
