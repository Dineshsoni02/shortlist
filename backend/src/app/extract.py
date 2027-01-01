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


_BULLET = re.compile(r"^\s*[-\u2022\u25cf\u25aa\u25a0*\u2013\u2014>\u00b7\u25e6+~\u27a2\u2756]\s*")
_NUMBERED = re.compile(r"^\s*\(?(?:\d{1,2}|[A-Za-z]|[ivx]{1,4})[.)]\s+")
_SPLIT = re.compile(
    r"\s*(?:,|\||\u00b7|\u2022|;|\t|\s{3}|/(?=\s)|\s[-\u2013\u2014]\s|\s@\s|\bat\b(?=\s+\S)|:\s)\s*"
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
    if not any(item.kind == "role" for item in out):
        # No section we recognise as work: dated lines elsewhere are the next best guess.
        for section in sections:
            if section.kind in ("other", "header", "summary"):
                out += _roles(_lines(text, section))
    return out


def _lines(text: str, section: Section) -> list[_Line | None]:
    """The section's lines without its heading; None stands for a blank line."""
    out: list[_Line | None] = []
    offset = section.start
    for raw in text[section.start : section.end].split("\n"):
        line = _Line(offset + len(raw) - len(raw.lstrip()), raw.strip())
        offset += len(raw) + 1
        label = raw.partition(":")[0]
        whole = raw.strip() == section.heading and not heading_kind(label)
        if not out and (heading_kind(raw) or whole):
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
    return bool(words) and 2 * sum(w in PLACES for w in words) >= len(words) and len(words) <= 4


# Roles


def _period(text: str) -> tuple[int, int, str, str] | None:
    if m := RANGE.search(text):
        return *m.span(), m["start"], m["end"] or m["open"]
    if (m := SINCE.search(text)) and len(text.split()) <= 12:
        return *m.span(), m["start"], "present"
    return None


_LABELS = {
    "title": r"(?:designation|post(?:ition)?(?:\s+held)?|position(?:\s+held)?|role|job\s+title|title)",
    "company": r"(?:company|employer|organi[sz]ation|name\s+of\s+(?:the\s+)?(?:employer|company|organi[sz]ation)|firm)"
    r"(?:\s+name)?",
    "dates": r"(?:duration|period|tenure|dates?|from|worked\s+from|term)",
}
_SENTENCE = re.compile(
    r"(?i)\b(?:worked|working|employed|serving|served)\s+as\s+(?:an?\s+|the\s+)?(?P<title>[^,.]{2,60}?)\s*,?\s+"
    r"(?:in|at|with|for)\s+(?:the\s+)?(?P<company>.{2,70}?)\s*,?\s*(?:\(|from|since|during|between|$)"
)


def _header_like(line: _Line | None) -> bool:
    if line is None or _BULLET.match(line.text) or len(line.text.split()) > 14:
        return False
    if line.text.endswith(".") and not re.search(r"(?i)\b(?:ltd|inc|co|pvt|corp)\.$", line.text):
        return False
    return not re.match(
        r"(?i)(?:tech\w*|tools|stack|environment|work|duties|project)\b.*:", line.text
    )


def _roles(lines: list[_Line | None]) -> list[Item]:
    out: list[Item] = []
    used: set[int] = set()
    dated = [
        i for i, x in enumerate(lines)
        if x and _period(x.text) and len(x.text.split()) <= 24
        and not (_BULLET.match(x.text) and len(x.text.split()) > 14)
    ]  # fmt: skip
    for i in dated:
        line = lines[i]
        found = _period(line.text) if line else None
        if line is None or found is None:
            continue
        labelled = _labelled_role(lines, i)
        if labelled:
            title, company, block = labelled
        elif sentence := _SENTENCE.search(line.text):
            title, company, block = sentence["title"], sentence["company"], [i]
        else:
            title, company, block = _free_role(lines, i, found, dated, used)
        used.update(block)
        first, last = lines[block[0]], lines[block[-1]]
        if (title is None and company is None) or first is None or last is None:
            continue
        values = {"title": title, "company": company, "start": found[2], "end": found[3]}
        out.append(Item("role", values, first.start, last.end))
    return out


def _labelled_role(
    lines: list[_Line | None], at: int
) -> tuple[str | None, str | None, list[int]] | None:
    """Blocks such as "Company : ... / Designation : ... / Duration : ...", and a first line
    without a label: "Some Company, Town / Post : ... / Period : ..."."""
    line = lines[at]
    if line is None or not re.match(rf"(?i)\W*{_LABELS['dates']}\s*:", line.text):
        return None
    found: dict[str, str] = {}
    block = [at]
    for step in (-1, 1):
        j = at + step
        while 0 <= j < len(lines) and abs(j - at) <= 4 and (near := lines[j]) is not None:
            body = _NUMBERED.sub("", near.text)
            label = re.match(r"[^:]{2,40}?\s*:\s*", body)
            if not label:
                if step < 0 and "company" not in found:
                    found["company"] = body
                    block.append(j)
                break
            for name in ("title", "company"):
                if re.fullmatch(rf"(?i){_LABELS[name]}\s*:\s*", label[0]) and name not in found:
                    found[name] = body[label.end() :]
                    block.append(j)
            if step < 0 and "company" in found and "title" in found:
                break
            j += step
    if not found:
        return None
    company = found.get("company")
    return found.get("title"), _company(company) if company else None, sorted(block)


def _free_role(
    lines: list[_Line | None],
    at: int,
    found: tuple[int, int, str, str],
    dated: list[int],
    used: set[int],
) -> tuple[str | None, str | None, list[int]]:
    line = lines[at]
    if line is None:
        return None, None, [at]
    own = f"{line.text[: found[0]]} | {line.text[found[1] :]}"
    own = re.sub(
        r"\(\s*\||\|\s*\)|\[\s*\||\|\s*\]|\(\s*\d+\s+(?:years?|months?|yrs?)[^)]*\)", "|", own
    )
    own = re.sub(r"(?i)^\W*(?:from|since)\s*(?=\|)|\.{4,}", "", own)
    own = _NUMBERED.sub("", _BULLET.sub("", own))
    pieces = _pieces(own)

    above: list[int] = []
    j = at - 1
    while j >= 0 and (town := lines[j]) and all(_is_place(p) for p in _pieces(town.text)):
        j -= 1  # a line with only the town
    while j >= 0 and len(above) < 2 and j not in used and j not in dated and _header_like(lines[j]):
        above.insert(0, j)
        j -= 1
    opens = j < 0 or lines[j] is None  # the lines above start a paragraph
    below: list[int] = []
    j = at + 1
    while j < len(lines) and len(below) < 2 and j not in dated and _header_like(lines[j]):
        below.append(j)
        j += 1

    def text(k: int) -> str:
        near = lines[k]
        return _NUMBERED.sub("", near.text) if near else ""

    if _complete(pieces):
        split = not any(is_organisation(p) for p in pieces)
        if split and len(above) == 1 and opens and not is_job_title(text(above[0])):
            return _joined(own), _company(text(above[0])), [above[0], at]
        if split and below and is_organisation(text(below[0])) and not is_job_title(text(below[0])):
            return _joined(own), _company(text(below[0])), [at, below[0]]
        return *_title_and_company(pieces), [at]
    if pieces:
        # One of the two is beside the date. The other is next to it.
        mine = is_job_title(own) and not is_organisation(own)
        for k in [*reversed(above[-1:]), *below[:1]]:
            if mine and (is_organisation(text(k)) or not is_job_title(text(k))):
                if k in above and not opens and not is_organisation(text(k)):
                    continue
                return _joined(own), _company(text(k)), sorted([k, at])
            if not mine and is_job_title(text(k)):
                return _joined(text(k)), _company(own), sorted([k, at])
        return *_title_and_company(pieces), [at]

    def jobs(where: list[int]) -> bool:
        return any(is_job_title(text(k)) for k in where)

    beside = above if above and (jobs(above) or not jobs(below)) else below
    if not beside:
        return None, None, [at]
    if len(beside) == 1 or (
        _complete(_pieces(text(beside[-1]))) and is_organisation(text(beside[-1]))
    ):
        k = beside[-1] if beside is above else beside[0]
        return *_title_and_company(_pieces(text(k))), sorted([k, at])
    a, b = beside
    title = a if is_job_title(text(a)) and not (
        is_job_title(text(b)) and is_organisation(text(a)) and not is_organisation(text(b))
    ) else b  # fmt: skip
    if not is_job_title(text(title)):
        title = a
    other = b if title == a else a
    return _joined(text(title)), _company(text(other)), sorted([*beside, at])


def _joined(text: str) -> str | None:
    """A whole line as one value, without places and loose punctuation."""
    pieces = _pieces(text)
    if not any(_is_place(p) for p in pieces) and "|" not in text:
        return _clean(text) or None
    kept = [p for p in pieces if not _is_place(p)]
    return ", ".join(kept) if kept else None


def _company(text: str) -> str | None:
    pieces = _pieces(text)
    kept = [p for p in pieces if not _is_place(p)] or pieces
    if not kept:
        return None
    place = re.search(r"\s*\(([^()]*)\)$", kept[0])
    return kept[0][: place.start()] if place and _is_place(place[1]) else kept[0]


def _complete(pieces: list[str]) -> bool:
    useful = [p for p in pieces if not _is_place(p) or is_organisation(p)]
    return len(useful) >= 2 and any(is_job_title(p) for p in useful)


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
    return title, _company(company) if company else None


# Education

_TABLE_HEAD = re.compile(
    r"(?i)s\.?\s?no\.?|sr\.?\s?no\.?|course|degree|qualifications?|exam(?:ination)?|class|division|div\.?|year(?:\s+of\s+\w+)?|"
    r"passed\s+in|marks|grade|percentage|%|institut(?:e|ion)|board|school|college|university|[\s/]+|"
    r"(?:board|institute|college|school|university)\s*/\s*\w+"
)
_GRADE = re.compile(
    r"(?i)(?:with\s+)?[\d.]+\s*%?|[ivx]{1,3}|first|second|third|distinction|pass(?:ed)?|-+|"
    r"(?:first|second)\s+(?:class|division).*|hono?u?rs|with\s+.*|thesis.*"
)


def _education(lines: list[_Line | None]) -> list[Item]:
    entries: list[_Entry] = []
    current = _Entry()
    after_gap = False

    def close() -> None:
        nonlocal current
        if current.values.get("degree") or current.values.get("institution"):
            entries.append(current)
        current = _Entry()

    for line in lines:
        if line is None:
            if current.values.get("degree") and current.values.get("institution"):
                close()
            after_gap = True
            continue
        if re.match(
            r"(?i)\W*(?:cgpa|gpa|grade|percentage|marks|score|coursework|thesis)\b", line.text
        ):
            continue
        body = _NUMBERED.sub("", _BULLET.sub("", line.text))
        heads = [p for p in _pieces(body) if not _TABLE_HEAD.fullmatch(p)]
        if not heads:
            continue
        dates = RANGE.search(body)
        points = list(POINT.finditer(body))
        year = dates["end"] if dates and dates["end"] else points[-1][0] if points else None
        body = POINT.sub(" | ", RANGE.sub(" | ", body))
        body = re.sub(r"\(\s*\||\|\s*\)", "|", body)
        body = re.sub(
            r"(?i)[\s,(]*\b(?:in|year|since|passed(?:\s+(?:out\s+)?in)?|batch)\s*(?=\||$)",
            " | ",
            body,
        )
        body = re.sub(r"\s+from\s+|(?<=\w{3})\.\s+(?=[A-Z])", " | ", body)
        pieces = [
            p
            for p in _pieces(body)
            if not _GRADE.fullmatch(p) and not re.search(r"(?i)\b(?:cgpa|gpa|marks)\b|\d\s*%", p)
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
        if after_gap and not (degree or school or year) and entries:
            break  # something else has started without a heading we know
        after_gap = False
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
            first = pieces[0] if schools[0] > 0 and not have_degree else None
            return first, pieces[schools[0]]
        plain = [p for p in pieces if not _is_place(p)]
        plain = [p for p in plain if len(p.split()) <= 8 and not p.endswith(".")]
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
        if out and len(body.split()) > 9 and not re.search(r"[,;|/]", body):
            break  # a sentence: the list is over
        for m in re.finditer(
            r"(?:\([^()]*\)|[^,;|\u2022\u00b7\t(/]|(?<! )/|/(?! )|\((?![^()]*\)))+?(?=[,;|\u2022\u00b7\t]| / |   |$)",
            body,
        ):
            name = re.sub(r"^(?:and|&)\s+", "", m[0].strip()).strip(" .\u2022")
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
