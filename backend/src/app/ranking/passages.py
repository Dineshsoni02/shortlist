"""Cut a resume into the passages the model reads: one job at a time, one section at a time.

Each passage points at a piece of the blind text, so what is shown as evidence is exactly what
was scored. Nothing is cut off: a piece that is too long becomes two passages."""

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from app.ranking import orders

# A requirement has at most 300 characters, so at most 300 tokens, and the pair adds 3.
# 300 + 200 + 3 is below the 512 tokens the model can read, whatever the text.
MAX_REQUIREMENT = 300
PASSAGE_TOKENS = 200
HEAD_TOKENS = 40

# About the person rather than the work. A licence mentioned there still counts.
SKIPPED = {"personal", "references", "declaration", "interests"}
_KEPT = re.compile(r"(?i)\b(?:licen[cs]es?|licen[cs]ed|certificates?|registration|clearance)\b")

Count = Callable[[str], int]


@dataclass(frozen=True)
class Passage:
    kind: str
    start: int  # in the blind text
    end: int
    text: str  # what the model reads


def passages(
    text: str,
    sections: Sequence[tuple[str, int, int]],
    roles: Sequence[tuple[int, int]],
    count: Count,
) -> list[Passage]:
    """`sections` are (kind, start, end); `roles` are where each job's title and dates stand."""
    out: list[Passage] = []
    for kind, start, end in sections:
        if kind in SKIPPED:
            for a, b in _lines(text, start, end):
                if _KEPT.search(text[a:b]):
                    out += _fit(text, kind, a, b, "", count)
            continue
        heads = sorted(
            {_line_start(text, a, start): b for a, b in roles if start <= a < end}.items()
        )
        if not heads:
            out += _fit(text, kind, start, end, "", count)
            continue
        if len(_lines(text, start, heads[0][0])) > 1:  # more than the heading stands first
            out += _fit(text, kind, start, heads[0][0], "", count)
        for i, (a, b) in enumerate(heads):
            until = heads[i + 1][0] if i + 1 < len(heads) else end
            head = " ".join(text[a : min(b, until)].split())
            out += _fit(text, kind, a, until, head if count(head) <= HEAD_TOKENS else "", count)
    return out


def in_total(months: int, approximate: bool) -> str:
    """Total time worked, as a sentence. It is calculated, so it stands nowhere in the resume."""
    years, rest = divmod(months, 12)
    parts = [f"{years} year{'s' * (years != 1)}"] if years else []
    if rest or not years:
        parts.append(f"{rest} month{'s' * (rest != 1)}")
    return f"Work experience in total: {'about ' * approximate}{' '.join(parts)}"


def _line_start(text: str, at: int, low: int) -> int:
    return max(text.rfind("\n", 0, at) + 1, low)


def _lines(text: str, start: int, end: int) -> list[tuple[int, int]]:
    return [(start + m.start(), start + m.end()) for m in re.finditer(r"[^\n]+", text[start:end])]


def _pieces(text: str, start: int, end: int, budget: int, count: Count) -> list[tuple[int, int]]:
    """Lines; words where a line alone is too long; parts of a word where even that is."""
    out: list[tuple[int, int]] = []
    for a, b in _lines(text, start, end):
        if count(text[a:b]) <= budget:
            out.append((a, b))
            continue
        for match in re.finditer(r"\S+", text[a:b]):
            stack = [(a + match.start(), a + match.end())]
            while stack:
                c, d = stack.pop()
                if d - c > 1 and count(text[c:d]) > budget:
                    middle = (c + d) // 2
                    stack += [(middle, d), (c, middle)]
                else:
                    out.append((c, d))
    return out


def _fit(text: str, kind: str, start: int, end: int, head: str, count: Count) -> list[Passage]:
    budget = PASSAGE_TOKENS - count(head)
    groups: list[tuple[int, int]] = []
    for a, b in _pieces(text, start, end, budget, count):
        if groups and count(text[groups[-1][0] : b]) <= budget:
            groups[-1] = (groups[-1][0], b)
        else:
            groups.append((a, b))
    out = []
    for n, (a, b) in enumerate(groups):
        body = orders.without(text[a:b])
        # Words, not counting headings such as "[NAME]" that stand for something removed.
        if not re.search(r"\w", re.sub(r"\[[A-Z ]+\]", "", body)):
            continue
        # The second half of a long job still says which job and when.
        out.append(Passage(kind, a, b, f"{head}\n{body}" if n and head else body))
    return out
