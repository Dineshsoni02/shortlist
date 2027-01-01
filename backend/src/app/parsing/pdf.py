"""PDF reading with PDFium. Runs only inside the restricted process.

Hidden text is found by looking, not by guessing from colours: each page is drawn twice, once as
it is and once with all text switched off. A word whose area does not change was not visible,
whatever trick hid it: white on white, covered by a shape or picture, clipped, transparent or
on a switched-off layer. Size and position are checked as well."""

import ctypes
from dataclasses import dataclass
from typing import Any

import numpy as np
import pypdfium2 as pdfium
import pypdfium2.raw as raw

from app.parsing.model import WIDE, Hidden, Line, Parsed, Refused
from app.parsing.order import Word, reading_order

MAX_SIDE = 5000  # points; A0 paper is 3370
MAX_PIXELS = 6_000_000
TINY = 3.0  # points
VISIBLE = 40  # of 255: the smallest change in any colour channel that counts as visible
MAX_DEPTH = 8


@dataclass
class Found(Word):
    fill: tuple[int, int, int, int] | None = None
    invisible: bool = False
    angle: float = 0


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
        found = _words(textpage, page)
        visible, hidden = _split_hidden(page, found)
        result.hidden += _hidden_runs(hidden, number)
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
    look: tuple[Any, ...] = ()
    box = raw.FS_RECTF()
    matrix = raw.FS_MATRIX()
    rgba = [ctypes.c_uint() for _ in range(4)]
    flags = ctypes.c_int()

    def close() -> None:
        if current:
            size, bold, fill, invisible, angle = look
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
                )
            )
            current.clear()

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
        scale = (matrix.c**2 + matrix.d**2) ** 0.5
        size = raw.FPDFText_GetFontSize(textpage, i) * (scale or 1)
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
        state = (round(size, 1), bold, fill, mode in (3, 7), angle)
        if current:
            _, _, py0, px1, py1 = current[-1]
            jumped = abs((y0 + y1) - (py0 + py1)) > size or not -size < x0 - px1 < size
            if (angle < 0.1 and jumped) or state[2:4] != look[2:4]:
                close()
        look = state
        current.append((char, x0, y0, x1, y1))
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
    return visible, hidden


def _why_hidden(
    word: Found, shown: Any, bare: Any, change: Any, scale: float, width: float, height: float
) -> str:
    if word.x1 <= 1 or word.y1 <= 1 or word.x0 >= width - 1 or word.y0 >= height - 1:
        return "outside the page"
    if word.size < TINY:
        return "too small to read"
    if word.invisible or (word.fill and word.fill[3] < 20):
        return "drawn invisibly"
    rows = slice(max(int(word.y0 * scale), 0), int(word.y1 * scale) + 1)
    cols = slice(max(int(word.x0 * scale), 0), int(word.x1 * scale) + 1)
    area = change[rows, cols]
    if area.size == 0 or area.max() < VISIBLE:
        return "same colour as its background, or covered"
    if word.fill:
        # White text laid over visible text: pixels change here, but not towards this colour.
        at = np.unravel_index(int(area.argmax()), area.shape)
        fill = np.array(word.fill[2::-1])  # the picture is blue, green, red
        with_text = np.abs(shown[rows, cols][at] - fill).sum()
        without = np.abs(bare[rows, cols][at] - fill).sum()
        if with_text > without:
            return "same colour as its background, or covered"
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


def _hidden_runs(hidden: list[tuple[Found, str]], page: int) -> list[Hidden]:
    runs: list[Hidden] = []
    for word, why in hidden:
        if runs and runs[-1].why == why:
            runs[-1].text += f" {word.text}"
        else:
            runs.append(Hidden(text=word.text, page=page, why=why))
    return runs
