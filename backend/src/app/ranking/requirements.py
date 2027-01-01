"""Suggest a list of requirements from a job description, for the recruiter to correct.

Rules only. The description is data: a sentence that gives orders to the software is left out,
and nothing in the text can change how scoring works."""

import re
from dataclasses import dataclass

from app.ranking import orders
from app.ranking.passages import MAX_REQUIREMENT

MOST = 20
_NICE = re.compile(
    r"(?i)\b(?:nice[- ]to[- ]haves?|preferred|preferably|desirable|desired|bonus|a plus|an advantage|"
    r"advantageous|ideally|optional|helpful|welcome)\b"
)
_MUST = re.compile(
    r"(?i)\b(?:must(?:[- ]haves?)?|required|requirements?|essential|mandatory|minimum|you (?:have|bring)|"
    r"what you need|who you are|qualifications|need(?:ed|s)?)\b"
)
_ASKS = re.compile(
    r"(?i)\b(?:experience|experienced|years?|degree|diploma|qualified|qualification|certifi\w+|"
    r"licen[cs]e|registered|registration|knowledge|skills?|skilled|proficien\w+|familiar\w*|able to|"
    r"ability|fluent|understanding|track record|background in|trained)\b"
)
_BULLET = re.compile(r"^\s*(?:[-*\u2022\u25cf\u25aa\u2013]|\d{1,2}[.)])\s+")


@dataclass(frozen=True)
class Suggested:
    text: str
    must: bool


def suggest(description: str) -> list[Suggested]:
    out: list[Suggested] = []
    must, listed = True, False
    for line in orders.without(description).split("\n"):
        bullet = bool(_BULLET.match(line))
        text = _BULLET.sub("", line).strip()
        if not text:
            continue
        if not bullet and len(text.split()) <= 6 and (_NICE.search(text) or _MUST.search(text)):
            must, listed = not _NICE.search(text), True  # a heading over a list
            continue
        if bullet:
            if listed or _ASKS.search(text) or _MUST.search(text):
                out.append(Suggested(_short(text), must and not _NICE.search(text)))
            continue
        listed, must = False, True
        for sentence in re.split(r"(?<=[.;!?])\s+", text):
            if _ASKS.search(sentence) or _MUST.search(sentence) or _NICE.search(sentence):
                out.append(Suggested(_short(sentence), not _NICE.search(sentence)))
    unique = {s.text.lower(): s for s in reversed(out)}
    return [s for s in out if unique[s.text.lower()] is s][:MOST]


def _short(text: str) -> str:
    text = text.strip(" .;")
    return text if len(text) <= MAX_REQUIREMENT else text[:MAX_REQUIREMENT].rsplit(" ", 1)[0]
