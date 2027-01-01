"""Reading order from positions.

A PDF stores text in drawing order, which for a two-column resume can be anything. This works
only from where words sit on the page:

1. words with overlapping heights form a row; wide gaps split a row into segments;
2. a gutter is a vertical strip that stays empty over several rows in a row;
3. a gutter separates columns if each side sometimes has text while the other has none. In a
   table, or a line with a date pushed right, the sides move together, so it is read by row.
   When one column is too short to tell, a section heading on the right decides.
"""

import itertools
from dataclasses import dataclass, field
from statistics import median

from app.sections import heading_kind


@dataclass
class Word:
    text: str
    x0: float
    y0: float  # top; y grows downwards
    x1: float
    y1: float
    size: float
    bold: bool = False


@dataclass
class Segment:
    words: list[Word]

    @property
    def x0(self) -> float:
        return self.words[0].x0

    @property
    def x1(self) -> float:
        return max(w.x1 for w in self.words)


@dataclass
class Row:
    words: list[Word]
    segments: list[Segment] = field(default_factory=list)

    @property
    def y0(self) -> float:
        return min(w.y0 for w in self.words)

    @property
    def y1(self) -> float:
        return max(w.y1 for w in self.words)


def rows_of(words: list[Word]) -> list[Row]:
    rows: list[Row] = []
    for word in sorted(words, key=lambda w: ((w.y0 + w.y1) / 2, w.x0)):
        middle = (word.y0 + word.y1) / 2
        if rows:
            last = rows[-1]
            centre = median((w.y0 + w.y1) / 2 for w in last.words)
            if abs(middle - centre) < 0.45 * min(word.size, median(w.size for w in last.words)):
                last.words.append(word)
                continue
        rows.append(Row([word]))
    for row in rows:
        row.words.sort(key=lambda w: w.x0)
        row.segments = _segments(row.words)
    return rows


def _segments(words: list[Word]) -> list[Segment]:
    out = [Segment([words[0]])]
    for word in words[1:]:
        if word.x0 - out[-1].x1 > 0.9 * word.size:
            out.append(Segment([word]))
        else:
            out[-1].words.append(word)
    return out


@dataclass(frozen=True)
class _Cut:
    start: int
    stop: int
    x: float
    rows: int


def _best_cut(rows: list[Row]) -> _Cut | None:
    candidates = {
        (a.x1 + b.x0) / 2
        for row in rows
        for a, b in zip(row.segments, row.segments[1:], strict=False)
    }
    starts = {round(s.x0) for row in rows for s in row.segments}
    candidates |= {float(x) - 2 for x in starts}
    best: _Cut | None = None
    for x in candidates:
        start = 0
        for stop in range(len(rows) + 1):
            crossed = stop == len(rows) or any(s.x0 < x < s.x1 for s in rows[stop].segments)
            if not crossed:
                continue
            cut = _judge(rows, start, stop, x)
            if cut and (best is None or cut.rows > best.rows):
                best = cut
            start = stop + 1
    return best


def _judge(rows: list[Row], start: int, stop: int, x: float) -> _Cut | None:
    left = [any(s.x1 <= x for s in row.segments) for row in rows[start:stop]]
    right = [any(s.x0 >= x for s in row.segments) for row in rows[start:stop]]
    both = [i for i, (a, b) in enumerate(zip(left, right, strict=True)) if a and b]
    if not both:
        only = _alternating(left, right)
        if only is None:
            return None
        first, last = only
    else:
        # Rows above the first shared row belong to the block if they stand in a column. The
        # page header may too: it comes out first either way, unless it is centred.
        first, last = both[0], len(left) - 1
        edges = [
            min(s.x0 for s in rows[start + i].segments if s.x0 >= x)
            for i, there in enumerate(right)
            if there
        ]
        edge = median(edges)
        while first > 0:
            row = rows[start + first - 1]
            if right[first - 1] and abs(row.segments[0].x0 - edge) > 4:
                break
            first -= 1
    a, b = left[first : last + 1], right[first : last + 1]
    left_only = sum(1 for p, q in zip(a, b, strict=True) if p and not q)
    right_only = sum(1 for p, q in zip(a, b, strict=True) if q and not p)
    block = rows[start + first : start + last + 1]
    if sum(a) < 2 or sum(b) < 2 or not (left_only or right_only):
        return None
    if not (left_only and right_only) and not _heading_on_the_right(block, x):
        return None
    edge_left = max((s.x1 for r in block for s in r.segments if s.x1 <= x), default=x)
    edge_right = min((s.x0 for r in block for s in r.segments if s.x0 >= x), default=x)
    if edge_right - edge_left < 0.8 * median(w.size for r in block for w in r.words):
        return None
    return _Cut(start + first, start + last + 1, (edge_left + edge_right) / 2, last - first + 1)


def _heading_on_the_right(block: list[Row], x: float) -> bool:
    """A short column beside a long one: no row sets them apart, but "Education" standing to the
    right of ordinary text does. On the left it may be a label, as in "Skills | Python"."""
    return any(
        row.segments[0].x1 <= x and heading_kind(" ".join(w.text for w in segment.words))
        for row in block
        for segment in row.segments[1:]
        if segment.x0 >= x
    )


def _alternating(left: list[bool], right: list[bool]) -> tuple[int, int] | None:
    """Columns whose baselines never line up: rows switch sides again and again."""
    sides = ["L" if a else "R" for a, b in zip(left, right, strict=True) if a or b]
    switches = sum(1 for a, b in itertools.pairwise(sides) if a != b)
    return (0, len(left) - 1) if switches >= 4 else None


def reading_order(words: list[Word]) -> list[list[Word]]:
    """Lines of words, in the order a person would read them."""
    if not words:
        return []
    return [[w for s in row.segments for w in s.words] for row in _order(rows_of(words), 0)]


def _order(rows: list[Row], depth: int) -> list[Row]:
    cut = _best_cut(rows) if depth < 6 and len(rows) >= 3 else None
    if cut is None:
        return rows
    block = [w for row in rows[cut.start : cut.stop] for w in row.words]
    left = [w for w in block if w.x0 < cut.x]
    right = [w for w in block if w.x0 >= cut.x]
    return [
        *_order(rows[: cut.start], depth + 1),
        *_order(rows_of(left), depth + 1),
        *_order(rows_of(right), depth + 1),
        *_order(rows[cut.stop :], depth + 1),
    ]
