"""Dates as written on resumes, and years of experience computed from them.

How a period is counted (the tests work these out by hand):
- a month counts as worked if the role covers any of it, so Jan 2020 to Mar 2020 is 3 months;
- overlapping roles count once, gaps do not count;
- a bare year means January, so 2016 to 2018 is 24 months. That is a low estimate, and the
  result is marked approximate;
- "Present" is the day the resume was processed, which the caller passes in."""

import re
from dataclasses import dataclass
from datetime import date

_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_MONTH = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|"
    r"sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
)
_YEAR = r"(?:19[5-9]\d|20[0-4]\d)"
_POINT = (
    rf"(?:\d{{1,2}}(?:st|nd|rd|th)?[\s-]+(?:of\s+)?{_MONTH}\.?,?[\s-]+{_YEAR}"  # 12 Jan 2020
    rf"|{_MONTH}\.?\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+{_YEAR}"  # January 12, 2020
    rf"|{_MONTH}\.?[\s,/-]*{_YEAR}"  # Jan 2020, Jan-2020
    rf"|{_MONTH}\.?\s?['\u2019]\s?\d{{2}}"  # Jan'20
    rf"|\d{{1,2}}[/.-]\d{{1,2}}[/.-]{_YEAR}"  # 12/01/2020
    rf"|(?:0?[1-9]|1[0-2])\s?[/.-]\s?{_YEAR}"  # 01/2020
    rf"|{_YEAR}\s?[/.-]\s?(?:0[1-9]|1[0-2])(?!\d)"  # 2020-01
    rf"|Q[1-4]\s?[/,-]?\s?{_YEAR}"  # Q3 2021
    rf"|{_YEAR})"
)
_NOW = (
    r"(?:till\s+(?:date|now|present|today)|to\s+date|until\s+now|up\s?to\s+(?:date|now|present)|present|"
    r"current(?:ly)?|now|today|on\s?going|onwards?|continuing|date)"
)
_TO = r"\s*(?:-+>|\u2192|-|\u2013|\u2014|\u2012|~|\bto\b|\btill\b|\buntil\b|\bthrough\b)\s*"
POINT = re.compile(rf"(?<![\w/]){_POINT}(?![\w/])", re.I)
RANGE = re.compile(
    rf"(?<![\w/.])(?P<start>{_POINT})(?:{_TO}(?P<end>{_POINT}|{_NOW})|\s*(?P<open>{_NOW}))(?!\w)",
    re.I,
)
SINCE = re.compile(rf"\b(?:since|from)\s+(?P<start>{_POINT})(?![\w/])", re.I)


@dataclass(frozen=True, order=True)
class Month:
    year: int
    month: int | None  # None when only the year was written

    def index(self) -> int:
        return self.year * 12 + (self.month or 1) - 1


def parse_point(text: str) -> Month | None:
    text = text.strip().lower()
    name = re.search(r"[a-z]{3,}", text)
    year = re.search(_YEAR, text)
    if name and name[0][:3] in _MONTHS:
        month = _MONTHS.index(name[0][:3]) + 1
        if year:
            return Month(int(year[0]), month)
        short = re.search(r"['\u2019]\s?(\d{2})$", text)
        if short:
            number = int(short[1])
            return Month(number + (2000 if number < 50 else 1900), month)
        return None
    if not year:
        return None
    if quarter := re.match(r"q([1-4])", text):
        return Month(int(year[0]), int(quarter[1]) * 3 - 2)
    numbers = [int(n) for n in re.findall(r"\d+", text.replace(year[0], " ", 1))]
    if not numbers:
        return Month(int(year[0]), None)
    # 12/01/2020 is 12 January outside the US; 01/25/2020 can only be January 25.
    month = numbers[-1] if numbers[-1] <= 12 else numbers[0]
    return Month(int(year[0]), month) if 1 <= month <= 12 else None


def is_open_ended(text: str | None) -> bool:
    return bool(text and re.fullmatch(_NOW, text.strip(), re.I))


@dataclass(frozen=True)
class Experience:
    months: int
    approximate: bool
    unreadable: int  # roles left out because their dates made no sense

    @property
    def years(self) -> float:
        return round(self.months / 12, 1)


def experience(periods: list[tuple[str | None, str | None]], today: date) -> Experience:
    now = today.year * 12 + today.month - 1
    spans: list[tuple[int, int]] = []
    approximate = False
    unreadable = 0
    for start_text, end_text in periods:
        start = parse_point(start_text or "")
        end = None if is_open_ended(end_text) else parse_point(end_text or "")
        if start is None or (end is None and not is_open_ended(end_text)):
            unreadable += 1
            continue
        first = start.index()
        if end is None:
            stop = now + 1
        else:
            stop = end.index() + (1 if end.month else 0)
            if end.month is None and end.year == start.year:
                stop = max(stop, first + 1)
        approximate = approximate or start.month is None or bool(end and end.month is None)
        stop = min(stop, now + 1)
        if stop <= first:
            unreadable += 1
            continue
        spans.append((first, stop))
    worked = 0
    covered = -1
    for first, stop in sorted(spans):
        worked += max(stop - max(first, covered), 0)
        covered = max(covered, stop)
    return Experience(worked, approximate, unreadable)
