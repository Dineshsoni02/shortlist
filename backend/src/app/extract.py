"""Roles, education and skills from the blind text, by rules.

This is also what runs when no language model is configured or it is unavailable. Every item
carries the place it was read from, so a person can check it against the resume."""

import re
from dataclasses import dataclass, field

from app.dates import POINT, RANGE, SINCE
from app.sections import Section, heading_kind
from app.vocabulary import DEGREE, PLACES, SCHOOL, is_job_title, is_organisation, tokens


@dataclass(frozen=True)
class Item:
    kind: str  # role, education or skill
    values: dict[str, str | None]
    start: int  # where in the text it was read
    end: int


@dataclass(frozen=True)
class _Line:
    start: int
    text: str

    @property
    def end(self) -> int:
        return self.start + len(self.text)


@dataclass
class _Entry:
    values: dict[str, str | None] = field(default_factory=dict)
    lines: list[_Line] = field(default_factory=list)


_BULLET = re.compile(r"^\s*[-\u2022\u25cf\u25aa*\u2013>\u00b7\u25e6]\s*")
_SPLIT = re.compile(
    r"\s*(?:,|\||\u00b7|\u2022|;|\t|/(?=\s)|\s[-\u2013\u2014]\s|\s@\s|\bat\b(?=\s+\S)|:\s)\s*"
)
_SUFFIX = re.compile(r"(?:inc|ltd|llc|llp|limited|pvt\.? ltd|gmbh|co)\.?", re.I)


def extract(text: str, sections: list[Section]) -> list[Item]:
    out: list[Item] = []
    for section in sections:
        lines = _lines(text, section)
        if section.kind == "experience":
            out += _roles(lines)
        elif section.kind == "education":
            out += _education(lines)
        elif section.kind == "skills":
            out += _skills(lines)
    return out


def _lines(text: str, section: Section) -> list[_Line | None]:
    """The section's lines without its heading; None stands for a blank line."""
    out: list[_Line | None] = []
    offset = section.start
    for raw in text[section.start : section.end].split("\n"):
        line = _Line(offset + len(raw) - len(raw.lstrip()), raw.strip())
        offset += len(raw) + 1
        if not out and heading_kind(raw):
            continue
        if not out and raw.partition(":")[2].strip() and heading_kind(raw.partition(":")[0]):
            at = raw.index(":") + 1
            at += len(raw[at:]) - len(raw[at:].lstrip())
            line = _Line(line.start + at, raw[at:].strip())
        out.append(line if line.text else None)
    return out


def _clean(text: str) -> str:
    text = text.strip(" ,;|-\u2013\u2014:\u00b7\u2022\t")
    if text.startswith("(") and text.endswith(")"):
        text = text[1:-1]
    return text.strip(" ,;|")


def _pieces(text: str) -> list[str]:
    out: list[str] = []
    for piece in _SPLIT.split(text):
        piece = _clean(re.sub(r"\(\s*\)", "", piece))
        if out and _SUFFIX.fullmatch(piece):
            out[-1] += f", {piece}"
        elif piece and re.search(r"\w", piece):
            out.append(piece)
    return out


def _is_place(piece: str) -> bool:
    words = tokens(piece)
    return bool(words) and len(words) <= 4 and any(w in PLACES for w in words)


# Roles


def _period(text: str) -> tuple[int, int, str, str] | None:
    if m := RANGE.search(text):
        return *m.span(), m["start"], m["end"] or m["open"]
    if (m := SINCE.search(text)) and len(text.split()) <= 12:
        return *m.span(), m["start"], "present"
    return None


def _headerish(line: _Line | None) -> bool:
    if line is None or _BULLET.match(line.text) or len(line.text.split()) > 14:
        return False
    sentence = line.text.endswith(".") and not re.search(
        r"(?:ltd|inc|co|pvt|corp)\.$", line.text, re.I
    )
    return not sentence and not re.match(r"(?i)(?:tech\w*|tools|stack|environment)\b.*:", line.text)


def _roles(lines: list[_Line | None]) -> list[Item]:
    dated = [i for i, line in enumerate(lines) if line and _period(line.text)]
    dated = [i for i in dated if len(lines[i].text.split()) <= 22]  # type: ignore[union-attr]
    out: list[Item] = []
    used: set[int] = set()
    for i in dated:
        line = lines[i]
        if line is None or (_BULLET.match(line.text) and len(line.text.split()) > 14):
            continue
        found = _period(line.text)
        if found is None:
            continue
        rest = f"{line.text[: found[0]]} | {line.text[found[1] :]}"
        rest = re.sub(r"\(\s*\||\|\s*\)|\(\s*\d+\s+(?:years?|months?|yrs?)[^)]*\)", "|", rest)
        block = [i]
        pieces = _pieces(_BULLET.sub("", rest))
        if not _complete(pieces):
            above: list[int] = []
            j = i - 1
            while j >= 0 and len(above) < 2 and j not in used and _headerish(lines[j]):
                above.insert(0, j)
                j -= 1
            below: list[int] = []
            j = i + 1
            while j < len(lines) and len(below) < 2 and j not in dated and _headerish(lines[j]):
                below.append(j)
                j += 1
            # Dates above the title, or below it? Whichever side names a job.
            extra = above if _named(lines, above) or not below else below
            if pieces and not above and below:
                extra = below[:1]
            texts = [p for k in extra for p in _pieces(lines[k].text)]  # type: ignore[union-attr]
            pieces = [*texts, *pieces] if extra is above else [*pieces, *texts]
            block = sorted([i, *extra])
        used.update(block)
        title, company = _title_and_company(pieces)
        if title is None and company is None:
            continue
        first, last = lines[block[0]], lines[block[-1]]
        if first is None or last is None:
            continue
        values = {"title": title, "company": company, "start": found[2], "end": found[3]}
        out.append(Item("role", values, first.start, last.end))
    return out


def _complete(pieces: list[str]) -> bool:
    useful = [p for p in pieces if not _is_place(p) or is_organisation(p)]
    return len(useful) >= 2 and any(is_job_title(p) for p in useful)


def _named(lines: list[_Line | None], block: list[int]) -> bool:
    return any(is_job_title(lines[k].text) for k in block)  # type: ignore[union-attr]


def _title_and_company(pieces: list[str]) -> tuple[str | None, str | None]:
    if not pieces:
        return None, None
    jobs = [p for p in pieces if is_job_title(p)]
    title = next((p for p in jobs if not is_organisation(p)), jobs[0] if jobs else None)
    if title is None:
        title = next((p for p in pieces if not is_organisation(p) and not _is_place(p)), None)
    others = [p for p in pieces if p != title]
    company = next((p for p in others if is_organisation(p)), None)
    if company is None:
        company = next((p for p in others if not _is_place(p)), None)
    return title, company


# Education


def _education(lines: list[_Line | None]) -> list[Item]:
    entries: list[_Entry] = []
    current = _Entry()

    def close() -> None:
        nonlocal current
        if current.values.get("degree") or current.values.get("institution"):
            entries.append(current)
        current = _Entry()

    for line in lines:
        if line is None:
            if current.values.get("degree") and current.values.get("institution"):
                close()
            continue
        if re.match(
            r"(?i)\W*(?:cgpa|gpa|grade|percentage|marks|score|coursework|thesis)\b", line.text
        ):
            continue
        body = _BULLET.sub("", line.text)
        dates = RANGE.search(body)
        points = list(POINT.finditer(body))
        year = dates["end"] if dates and dates["end"] else points[-1][0] if points else None
        for m in reversed([dates, *points] if dates else points):
            if m:
                body = body[: m.start()] + " | " + body[m.end() :] if m.end() <= len(body) else body
        body = re.sub(r"\(\s*\||\|\s*\)", "|", body)
        pieces = [
            p for p in _pieces(body) if not re.fullmatch(r"(?i)[\d.\s%/]+|.*\b(?:cgpa|gpa|%).*", p)
        ]
        degree, school = _degree_and_school(pieces, bool(current.values.get("degree")))
        clash = (degree and current.values.get("degree")) or (
            school and current.values.get("institution")
        )
        if clash or (year and current.values.get("year") and (degree or school)):
            close()
        for name, value in (("degree", degree), ("institution", school), ("year", year)):
            if value and not current.values.get(name):
                current.values[name] = value
        if degree or school or year:
            current.lines.append(line)
    close()
    return [
        Item(
            "education",
            {k: e.values.get(k) for k in ("degree", "institution", "year")},
            e.lines[0].start,
            e.lines[-1].end,
        )
        for e in entries
    ]


def _degree_and_school(pieces: list[str], have_degree: bool) -> tuple[str | None, str | None]:
    degree_at = next(
        (i for i, p in enumerate(pieces) if DEGREE.search(p) and not _school_first(p)), None
    )
    schools = [i for i, p in enumerate(pieces) if SCHOOL.search(p) and i != degree_at]
    if degree_at is None:
        if schools:
            return None, pieces[schools[0]]
        plain = [p for p in pieces if not _is_place(p)]
        return None, plain[0] if have_degree and plain else None
    degree = pieces[degree_at]
    school = pieces[schools[0]] if schools else None
    if schools and schools[0] - degree_at == 2:  # B.Tech, Computer Science, Some Institute
        degree = f"{degree}, {pieces[degree_at + 1]}"
    if school is None:
        later = [p for p in pieces[degree_at + 1 :] if not _is_place(p)]
        if len(later) >= 2:
            degree, school = f"{degree}, {later[0]}", later[1]
        elif later:
            school = later[0]
        elif " from " in degree:
            degree, _, school = degree.partition(" from ")
    return degree, school


def _school_first(piece: str) -> bool:
    """ "Musi Degree College" is a school although it says degree."""
    return bool(SCHOOL.search(piece)) and not DEGREE.match(piece)


# Skills


def _skills(lines: list[_Line | None]) -> list[Item]:
    out: list[Item] = []
    seen: set[str] = set()
    for line in lines:
        if line is None:
            continue
        if re.search(r"\[[A-Z ]+\]", line.text):
            continue  # a removed personal detail: a contact line or signature, not skills
        body = _BULLET.sub("", line.text)
        offset = line.start + len(line.text) - len(body)
        if label := re.match(r"[^:,]{2,40}:\s+", body):
            body = body[label.end() :]
            offset += label.end()
        for m in re.finditer(r"(?:[^,;|\u2022\u00b7\t()/]|(?<! )/|/(?! ))+", body):
            name = re.sub(r"^(?:and|&)\s+", "", m[0].strip()).strip(" .")
            if not name or len(name.split()) > 6 or not re.search(r"\w", name):
                continue
            if name.lower() in seen or re.fullmatch(
                r"(?i)signature|date|place|basic|advanced|intermediate|expert|fluent|\d+.*years?",
                name,
            ):
                continue
            seen.add(name.lower())
            at = offset + m.start() + m[0].index(name)
            out.append(Item("skill", {"name": name}, at, at + len(name)))
    return out
