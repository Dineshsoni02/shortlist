"""PDF reading with PDFium. Runs only inside the restricted process.

Hidden text is found by looking, not by guessing from colours: each page is drawn twice, once as
it is and once with all text switched off. The difference is the ink a person sees. Each letter
must leave ink over most of its own height and width, whatever the reason it might not: white on
white, covered, clipped, transparent, on a switched-off layer, or showing only where it crosses a
line. Size (both ways), position and words printed on top of each other are checked as well."""

import ctypes
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pypdfium2 as pdfium
import pypdfium2.raw as raw

from app.parsing.model import WIDE, Hidden, Line, Parsed, Refused
from app.parsing.order import Word, reading_order

MAX_SIDE = 5000  # points; A0 paper is 3370
MAX_PIXELS = 6_000_000
TINY = 4.0  # points, for the height and for twice the usual letter width
SMALL = 5.0  # readable with effort: kept, and a person is told
VISIBLE = 40  # of 255: the smallest change in any colour channel that counts as visible
FAINT = 60  # below this it is pale: kept, and a person is told
LARGE, LARGE_VISIBLE = 24.0, 15  # large letters can be seen at less contrast, as in a watermark
INK = 0.5  # share of a letter's height and width that must show
COVERED = "same colour as its background, or covered"
MAX_DEPTH = 8


@dataclass
class Found(Word):
    fill: tuple[int, int, int, int] | None = None
    invisible: bool = False
    angle: float = 0
    tight: list[tuple[float, float, float, float]] = field(default_factory=list)
    letters: str = ""
    faint: bool = False  # visible, but only just
    across: float = 0  # the size measured along the line; much smaller when squeezed


def read(data: bytes, max_pages: int, max_chars: int) -> Parsed:
    try:
        document = pdfium.PdfDocument(data)
        pages = len(document)
    except pdfium.PdfiumError as error:
        password = raw.FPDF_GetLastError() == raw.FPDF_ERR_PASSWORD or "assword" in str(error)
        raise Refused("password" if password else "corrupted") from None
    if pages == 0:
        raise Refused("corrupted")
    if pages > max_pages:
        raise Refused("too_many_pages")

    result = Parsed(pages=pages)
    pictures = chars = 0
    for number in range(1, pages + 1):
        try:
            page = document[number - 1]
            width, height = page.get_size()
        except pdfium.PdfiumError:
            raise Refused("corrupted") from None
        if max(width, height) > MAX_SIDE:
            raise Refused("page_too_large")
        textpage = page.get_textpage()
        chars += textpage.count_chars()
        if chars > max_chars:
            raise Refused("too_much_text")
        for said in _stand_ins(page):
            result.doubtful.append(
                Hidden(text=said, page=number, why="the file may show other words than these")
            )
        found = _words(textpage, page)
        visible, hidden = _split_hidden(page, found)
        result.hidden += _runs(hidden, number)
        result.doubtful += _runs(
            [
                (w, "very pale" if w.faint else "very small")
                for w in visible
                if w.faint or w.size < SMALL
            ],
            number,
        )
        result.lines += _lines([w for w in visible if abs(w.angle) < 0.1], number)
        result.lines += _lines_as_drawn([w for w in visible if abs(w.angle) >= 0.1], number)
        if sum(len(w.text) for w in visible) < 40 and _has_big_picture(page):
            pictures += 1
        textpage.close()
        page.close()
    if not result.lines:
        raise Refused("scanned" if pictures else "no_text")
    if pictures:
        # A scan with a stray page number is still a scan.
        if pictures == pages:
            raise Refused("scanned")
        result.notes.append("picture_pages")
    return result


def _words(textpage: Any, page: Any) -> list[Found]:
    """Group characters into words. PDFium marks the spaces it infers between words."""
    left, _, _, top = page.get_bbox()
    words: list[Found] = []
    current: list[tuple[str, float, float, float, float]] = []
    tight: list[tuple[float, float, float, float]] = []
    look: tuple[Any, ...] = ()
    box = raw.FS_RECTF()
    matrix = raw.FS_MATRIX()
    rgba = [ctypes.c_uint() for _ in range(4)]
    flags = ctypes.c_int()
    sides = [ctypes.c_double() for _ in range(4)]

    def close() -> None:
        if current:
            size, bold, fill, invisible, angle, across = look
            words.append(
                Found(
                    "".join(c[0] for c in current),
                    min(c[1] for c in current),
                    min(c[2] for c in current),
                    max(c[3] for c in current),
                    max(c[4] for c in current),
                    size,
                    bold,
                    fill,
                    invisible,
                    angle,
                    list(tight),
                    "".join(c[0] for c in current),
                    across=across,
                )
            )
            current.clear()
            tight.clear()

    for i in range(textpage.count_chars()):
        code = raw.FPDFText_GetUnicode(textpage, i)
        char = chr(code) if 0 < code < 0x110000 and not 0xD800 <= code < 0xE000 else ""
        if not char or char.isspace() or raw.FPDFText_IsGenerated(textpage, i) == 1:
            if char.isspace():
                close()
            continue
        if not raw.FPDFText_GetLooseCharBox(textpage, i, box):
            continue
        x0, x1 = sorted((box.left - left, box.right - left))
        y0, y1 = sorted((top - box.top, top - box.bottom))
        raw.FPDFText_GetMatrix(textpage, i, matrix)
        points = raw.FPDFText_GetFontSize(textpage, i)
        size = points * ((matrix.c**2 + matrix.d**2) ** 0.5 or 1)
        across = points * ((matrix.a**2 + matrix.b**2) ** 0.5 or 1)
        fill = None
        if raw.FPDFText_GetFillColor(textpage, i, *map(ctypes.byref, rgba)):
            fill = (rgba[0].value, rgba[1].value, rgba[2].value, rgba[3].value)
        item = raw.FPDFText_GetTextObject(textpage, i)
        mode = raw.FPDFTextObj_GetTextRenderMode(item) if item else 0
        weight = raw.FPDFText_GetFontWeight(textpage, i)
        raw.FPDFText_GetFontInfo(textpage, i, None, 0, flags)
        bold = weight >= 600 or bool(flags.value & (1 << 18))
        angle = raw.FPDFText_GetCharAngle(textpage, i)
        angle = min(angle, abs(angle - 2 * np.pi)) if angle > 0 else 0.0
        state = (round(size, 1), bold, fill, mode in (3, 7), angle, across)
        if current:
            _, _, py0, px1, py1 = current[-1]
            jumped = abs((y0 + y1) - (py0 + py1)) > size or not -size < x0 - px1 < size
            if (angle < 0.1 and jumped) or state[2:4] != look[2:4]:
                close()
        look = state
        current.append((char, x0, y0, x1, y1))
        raw.FPDFText_GetCharBox(textpage, i, *map(ctypes.byref, sides))  # left, right, bottom, top
        a, b, c, d = (side.value for side in sides)
        tight.append((min(a, b) - left, top - max(c, d), max(a, b) - left, top - min(c, d)))
    close()
    return words


def _draw(page: Any, scale: float) -> Any:
    return page.render(scale=scale, may_draw_forms=False).to_numpy()[:, :, :3].astype(np.int16)


def _text_objects(container: Any, count: Any, get: Any, depth: int = 0) -> list[Any]:
    out: list[Any] = []
    for i in range(count(container)):
        item = get(container, i)
        kind = raw.FPDFPageObj_GetType(item)
        if kind == raw.FPDF_PAGEOBJ_TEXT:
            out.append(item)
        elif kind == raw.FPDF_PAGEOBJ_FORM and depth < MAX_DEPTH:
            out += _text_objects(
                item, raw.FPDFFormObj_CountObjects, raw.FPDFFormObj_GetObject, depth + 1
            )
    return out


def _stand_ins(page: Any) -> list[str]:
    """ActualText: words to copy in place of the letters drawn. Normal for a joined letter or a
    hyphen. A whole phrase can say something else than the page shows."""
    out: list[str] = []
    buffer = ctypes.create_string_buffer(4096)
    length = ctypes.c_ulong()
    for item in _text_objects(page, raw.FPDFPage_CountObjects, raw.FPDFPage_GetObject):
        for i in range(raw.FPDFPageObj_CountMarks(item)):
            mark = raw.FPDFPageObj_GetMark(item, i)
            space = ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ushort))
            if raw.FPDFPageObjMark_GetParamStringValue(mark, b"ActualText", space, 4096, length):
                size = min(length.value, 4096) // 2 * 2
                text = buffer.raw[:size].decode("utf-16-le", "ignore").strip("\0 ")
                if len(text.split()) >= 3 and text not in out:
                    out.append(text)
    return out


def _split_hidden(page: Any, words: list[Found]) -> tuple[list[Found], list[tuple[Found, str]]]:
    if not words:
        return [], []
    width, height = page.get_size()
    scale = min(2.0, (MAX_PIXELS / (width * height)) ** 0.5)
    shown = _draw(page, scale)
    for item in _text_objects(page, raw.FPDFPage_CountObjects, raw.FPDFPage_GetObject):
        raw.FPDFTextObj_SetTextRenderMode(item, raw.FPDF_TEXTRENDERMODE_INVISIBLE)
    bare = _draw(page, scale)
    change = np.abs(shown - bare).max(axis=2)

    visible: list[Found] = []
    hidden: list[tuple[Found, str]] = []
    for word in words:
        if why := _why_hidden(word, shown, bare, change, scale, width, height):
            hidden.append((word, why))
        else:
            visible.append(word)
    piled = _piled_up(visible)  # only words that leave ink can spoil each other
    hidden += [(w, "printed on top of other text") for w in visible if id(w) in piled]
    return [w for w in visible if id(w) not in piled], hidden


def _piled_up(words: list[Found]) -> set[int]:
    """Words whose letters lie on the letters of different text. Copies of the same word do not
    count: some writers print a word twice to make it bold."""
    cells: dict[tuple[int, int], list[tuple[Found, tuple[float, float, float, float]]]] = {}
    for word in words:
        for letter in word.tight:
            for x in range(int(letter[0]) // 20, int(letter[2]) // 20 + 1):
                for y in range(int(letter[1]) // 20, int(letter[3]) // 20 + 1):
                    cells.setdefault((x, y), []).append((word, letter))
    out: set[int] = set()
    for word in words:
        under = 0
        for a in word.tight:
            area = max((a[2] - a[0]) * (a[3] - a[1]), 0.01)
            near = cells.get((int(a[0]) // 20, int(a[1]) // 20), [])
            shared = 0.0
            for other, b in near:
                # A watermark is far larger than the text it lies under.
                alike = 0.4 < word.size / max(other.size, 0.1) < 2.5
                if other is word or other.text == word.text or not alike:
                    continue
                shared += max(min(a[2], b[2]) - max(a[0], b[0]), 0) * max(
                    min(a[3], b[3]) - max(a[1], b[1]), 0
                )
            under += shared > 0.3 * area
        if word.tight and under >= 0.5 * len(word.tight):
            out.add(id(word))
    return out


def _why_hidden(
    word: Found, shown: Any, bare: Any, change: Any, scale: float, width: float, height: float
) -> str:
    def off(box: tuple[float, float, float, float]) -> bool:
        x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        return not (1 < x < width - 1 and 1 < y < height - 1)

    if sum(map(off, word.tight)) * 2 >= len(word.tight):
        return "outside the page"
    if word.size < TINY or word.across < TINY / 2 or word.across < 0.3 * word.size:
        return "too small to read"
    if word.invisible or (word.fill and word.fill[3] < 20):
        return "drawn invisibly"

    ink: list[bool] = []
    needed = LARGE_VISIBLE if word.size >= LARGE else VISIBLE
    strongest = 0
    for letter, (x0, y0, x1, y1) in zip(word.letters, word.tight, strict=True):
        rows = slice(max(int(y0 * scale), 0), max(int(np.ceil(y1 * scale)), 1))
        cols = slice(max(int(x0 * scale), 0), max(int(np.ceil(x1 * scale)), 1))
        area = change[rows, cols]
        if area.size == 0:
            ink.append(False)
            continue
        peak = int(area.max())
        seen = peak >= needed
        if seen and word.fill:
            # White text laid over visible text: pixels change here, but not towards this colour.
            at = np.unravel_index(int(area.argmax()), area.shape)
            fill = np.array(word.fill[2::-1])  # the picture is blue, green, red
            with_text = np.abs(shown[rows, cols][at] - fill).sum()
            without = np.abs(bare[rows, cols][at] - fill).sum()
            seen = bool(with_text <= without)
        if seen and letter.isalnum():
            # Half the letter's own strength still counts, so soft edges of small text pass.
            marks = area >= max(needed / 2, peak / 4)
            seen = marks.any(axis=1).mean() >= INK and marks.any(axis=0).mean() >= INK
        ink.append(bool(seen))
        strongest = max(strongest, peak)
    if not any(ink):
        return COVERED
    judged = [seen for seen, letter in zip(ink, word.letters, strict=True) if letter.isalnum()]
    if judged and sum(judged) * 2 < len(judged):
        return COVERED
    word.faint = strongest < FAINT
    return ""


def _has_big_picture(page: Any) -> bool:
    width, height = page.get_size()
    area = 0.0
    for item in page.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE], max_depth=4):
        try:
            left, bottom, right, top = item.get_bounds()
        except pdfium.PdfiumError:
            continue
        area += max(right - left, 0) * max(top - bottom, 0)
    return bool(area > 0.4 * width * height)


def _lines(words: list[Found], page: int) -> list[Line]:
    out: list[Line] = []
    previous: list[Word] | None = None
    for line in reading_order(list(words)):
        size = max(w.size for w in line)
        gap = False
        if previous:
            space = min(w.y0 for w in line) - max(w.y1 for w in previous)
            gap = space > 0.45 * size or space < -2 * size
        text = ""
        for i, w in enumerate(line):
            before = line[i - 1] if i else None
            # Overlapping copies of a word are how some writers fake bold type.
            if before and w.text == before.text and abs(w.x0 - before.x0) < 0.3 * w.size:
                continue
            wide = before is not None and w.x0 - before.x1 > 0.9 * w.size
            text += (WIDE if wide else " " if before else "") + w.text
        bold = all(w.bold for w in line)
        out.append(Line(text=text, page=page, size=size, bold=bold, gap=gap))
        previous = line
    return out


def _lines_as_drawn(words: list[Found], page: int) -> list[Line]:
    """Rotated text, such as a name up the side. Kept, after the rest of the page."""
    if not words:
        return []
    text = " ".join(w.text for w in words)
    return [Line(text=text, page=page, size=words[0].size, gap=True)]


def _runs(hidden: list[tuple[Found, str]], page: int) -> list[Hidden]:
    runs: list[Hidden] = []
    for word, why in hidden:
        if runs and runs[-1].why == why:
            runs[-1].text += f" {word.text}"
        else:
            runs.append(Hidden(text=word.text, page=page, why=why))
    return runs
