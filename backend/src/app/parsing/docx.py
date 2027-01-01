"""DOCX reading: our own small walk over the XML. Runs only inside the restricted process.

Not python-docx: it skips text boxes, where many templates put the name and contact details,
and it opens every part of the package. This reads four kinds of part and nothing else, so a
macro or an outside link is never touched."""

import re
import zipfile
from dataclasses import dataclass, replace
from io import BytesIO
from typing import Any

from lxml import etree

from app.parsing.docx_look import (
    EMU,
    MARKED,
    OFF_PAGE,
    TINY,
    TOO_SMALL,
    UNCLEAR,
    UNKNOWN,
    WHITE,
    WP,
    WPS,
    A,
    Look,
    Styles,
    Theme,
    W,
    judge_paragraph,
    judge_run,
    number,
    on,
    page_of,
    paragraph_look,
    rgb,
    run_look,
)
from app.parsing.model import WIDE, Hidden, Line, Parsed, Refused

R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
VML = "{urn:schemas-microsoft-com:vml}"
REMOVED = (f"{W}del", f"{W}moveFrom")  # tracked deletions: nobody sees them, nobody reads them
MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
MAX_ENTRIES = 2000
MAX_TOTAL = 60 * 1024 * 1024
MAX_PART = 15 * 1024 * 1024
MAX_RATIO = 200


def read(data: bytes, max_chars: int) -> Parsed:
    try:
        package = zipfile.ZipFile(BytesIO(data))
        entries = package.infolist()
    except (zipfile.BadZipFile, ValueError, NotImplementedError):
        raise Refused("corrupted") from None
    if len(entries) > MAX_ENTRIES or sum(e.file_size for e in entries) > MAX_TOTAL:
        raise Refused("expands")
    for entry in entries:
        if entry.file_size > MAX_PART and entry.file_size > MAX_RATIO * max(entry.compress_size, 1):
            raise Refused("expands")
    if any(e.flag_bits & 1 for e in entries):
        raise Refused("password")
    names = {e.filename for e in entries}
    if "word/document.xml" not in names:
        raise Refused("not_word")
    reader = _Reader(package, names)
    result = Parsed(pages=1)
    if any("vbaproject" in n.lower() for n in names):
        result.notes.append("macro")
    if reader.links_outside():
        result.notes.append("external")

    shown = reader.shown_parts()
    parts = sorted(n for n in names if re.fullmatch(r"word/header\d*\.xml", n))
    parts.append("word/document.xml")
    parts += sorted(n for n in names if re.fullmatch(r"word/footer\d*\.xml", n))
    seen: set[str] = set()
    for name in parts:
        body = name == "word/document.xml"
        why = "" if body or name in shown else "in a header or footer that is never shown"
        walker = _Walker(reader, Place(behind=reader.page_colour, why=why))
        walker.walk(reader.xml(name))
        lines = walker.lines
        if not body:  # the same header is stored once per section type
            lines = [line for line in lines if line.text not in seen]
            seen |= {line.text for line in lines}
        result.lines += lines
        result.hidden += walker.hidden
        result.doubtful += walker.doubtful
        if walker.may_cover and "may_cover" not in result.notes:
            result.notes.append("may_cover")
        if sum(len(line.text) for line in result.lines) > max_chars:
            raise Refused("too_much_text")
    if not result.lines:
        pictures = any(n.startswith("word/media/") for n in names)
        raise Refused("scanned" if pictures else "no_text")
    return result


class _Reader:
    def __init__(self, package: zipfile.ZipFile, names: set[str]) -> None:
        self.package = package
        self.names = names
        self.total = 0
        theme = next((n for n in sorted(names) if re.fullmatch(r"word/theme/\w+\.xml", n)), None)
        self.theme = Theme(self.xml(theme) if theme else None)
        fonts = self._part("word/fontTable.xml")
        self.embedded = frozenset(
            f.get(f"{W}name", "")
            for f in (fonts if fonts is not None else ())
            if any(str(x.tag).startswith(f"{W}embed") for x in f)
        )
        self.styles = Styles(self._part("word/styles.xml"), self.theme, self.embedded)
        self.numbering = self._numbering(self._part("word/numbering.xml"))
        self.document = self.xml("word/document.xml")
        self.settings = self._part("word/settings.xml")
        self.page = page_of(self.document)
        background = self.document.find(f"{W}background")
        self.page_colour: Any = WHITE
        if background is not None and self._setting("displayBackgroundShape"):
            self.page_colour = self.theme.word(background, "color", "themeColor") or WHITE

    def _part(self, name: str) -> Any:
        return self.xml(name) if name in self.names else None

    def _setting(self, name: str) -> bool:
        item = self.settings.find(f"{W}{name}") if self.settings is not None else None
        return item is not None and on(item)

    def _numbering(self, root: Any) -> dict[tuple[str, str], Look]:
        """The indents that lists give to their paragraphs."""
        if root is None:
            return {}
        kinds = {
            a.get(f"{W}abstractNumId"): {
                level.get(f"{W}ilvl", "0"): paragraph_look(level.find(f"{W}pPr"), self.theme)
                for level in a.iter(f"{W}lvl")
            }
            for a in root.iter(f"{W}abstractNum")
        }
        out: dict[tuple[str, str], Look] = {}
        for item in root.iter(f"{W}num"):
            link = item.find(f"{W}abstractNumId")
            kind = kinds.get(link.get(f"{W}val")) if link is not None else None
            for level, look in (kind or {}).items():
                out[item.get(f"{W}numId", ""), level] = look
        return out

    def shown_parts(self) -> set[str]:
        """Headers and footers that some section of the document really uses."""
        links = self._part("word/_rels/document.xml.rels")
        files = {
            link.get("Id"): "word/" + link.get("Target", "").removeprefix("/word/")
            for link in (links if links is not None else ())
        }
        out: set[str] = set()
        for section in self.document.iter(f"{W}sectPr"):
            title = section.find(f"{W}titlePg")
            for use in section.iter(f"{W}headerReference", f"{W}footerReference"):
                kind = use.get(f"{W}type", "default")
                first = kind == "first" and (title is None or not on(title))
                even = kind == "even" and not self._setting("evenAndOddHeaders")
                if not first and not even:
                    out.add(files.get(use.get(f"{R}id"), ""))
        return out

    def xml(self, name: str) -> Any:
        """Read one part, counting real bytes: the sizes in a zip header can lie."""
        try:
            with self.package.open(name) as part:
                body = part.read(MAX_PART + 1)
        except (zipfile.BadZipFile, EOFError, OSError, ValueError, NotImplementedError):
            raise Refused("corrupted") from None
        self.total += len(body)
        if len(body) > MAX_PART or self.total > MAX_TOTAL:
            raise Refused("expands")
        if b"<!DOCTYPE" in body[:4096] or b"<!ENTITY" in body[:4096]:
            raise Refused("corrupted")  # Word never writes these; entity bombs need them
        parser = etree.XMLParser(
            resolve_entities=False, no_network=True, load_dtd=False, huge_tree=False
        )
        try:
            return etree.fromstring(body, parser)
        except etree.XMLSyntaxError:
            raise Refused("corrupted") from None

    def links_outside(self) -> bool:
        for name in self.names:
            if name.startswith("word/") and name.endswith(".rels"):
                for link in self.xml(name):
                    kind = link.get("Type", "").rsplit("/", 1)[-1]
                    if link.get("TargetMode") == "External" and kind != "hyperlink":
                        return True
        return False


@dataclass(frozen=True)
class Place:
    """Where a block of text sits. Passed down, so a cell inside a hidden row is hidden too."""

    behind: Any = WHITE
    why: str = ""  # hidden, for this reason
    doubt: str = ""
    look: Any = None  # settings a shape gives to the text inside it
    in_cell: bool = False


class _Walker:
    def __init__(self, reader: "_Reader", place: Place) -> None:
        self.styles = reader.styles
        self.theme = reader.theme
        self.embedded = reader.embedded
        self.numbering = reader.numbering
        self.page = reader.page
        self.place = place
        self.lines: list[Line] = []
        self.hidden: list[Hidden] = []
        self.doubtful: list[Hidden] = []
        self.may_cover = False
        self.empty_before = False
        self.folded = False
        # Word fields: the code part is never shown. True while inside a code part.
        self.fields: list[bool] = []

    def walk(self, root: Any) -> None:
        self._blocks(root, self.place, 0)

    def _blocks(self, parent: Any, place: Place, depth: int) -> None:
        if depth > 60:
            raise Refused("corrupted")
        for item in parent:
            if item.tag == f"{W}p":
                self._paragraph(item, place, depth)
            elif item.tag == f"{W}tbl":
                self._blocks(item, self._table(item, place), depth + 1)
            elif item.tag == f"{W}tr":
                self._blocks(item, self._row(item, place), depth + 1)
            elif item.tag == f"{W}tc":
                self.empty_before = True
                self._blocks(item, self._cell(item, place), depth + 1)
            elif item.tag == f"{MC}AlternateContent":
                choice = item.find(f"{MC}Choice")
                if choice is not None:  # Fallback repeats the same text for old versions
                    self._blocks(choice, place, depth + 1)
            elif isinstance(item.tag, str) and item.tag not in REMOVED:
                self._blocks(item, place, depth + 1)

    def _table(self, table: Any, place: Place) -> Place:
        own = table.find(f"{W}tblPr")
        if own is None:
            return place
        why, doubt = place.why, place.doubt
        style = own.find(f"{W}tblStyle")
        if style is not None:
            doubt = doubt or self.styles.table_doubt(style.get(f"{W}val"), place.behind)
        indent, float_at = own.find(f"{W}tblInd"), own.find(f"{W}tblpPr")
        x = y = 0.0
        if indent is not None:
            x = self.page.left + (number(indent.get(f"{W}w")) or 0)
        if float_at is not None:
            x = number(float_at.get(f"{W}tblpX")) or 0
            y = number(float_at.get(f"{W}tblpY")) or 0
        if self.page.outside(x, y, 2000 if x < 0 else 5000, 2000):
            why = why or OFF_PAGE
        if colour := _background(own, self.theme):
            place = replace(place, behind=colour)
        return replace(place, why=why, doubt=doubt, in_cell=True)

    def _row(self, row: Any, place: Place) -> Place:
        own = row.find(f"{W}trPr")
        if own is None:
            return place
        mark = own.find(f"{W}hidden")
        if mark is not None and on(mark):
            return replace(place, why=place.why or MARKED)
        if own.find(f"{W}del") is not None:
            return replace(place, why=place.why or "deleted, but still in the file")
        height = own.find(f"{W}trHeight")
        if height is not None and height.get(f"{W}hRule") == "exact":
            points = (number(height.get(f"{W}val")) or 0) / 20
            if points < TINY:
                return replace(place, why=place.why or TOO_SMALL)
            if points < 9:
                return replace(place, doubt=place.doubt or "lines cut off or overlapping")
        return place

    def _cell(self, cell: Any, place: Place) -> Place:
        own = cell.find(f"{W}tcPr")
        if own is None:
            return place
        if colour := _background(own, self.theme):
            place = replace(place, behind=colour)
        width = own.find(f"{W}tcW")
        if width is not None and width.get(f"{W}type") == "dxa":
            size = number(width.get(f"{W}w"))
            if size is not None and 0 < size < 300:
                place = replace(place, doubt=place.doubt or UNCLEAR)
        margins = own.find(f"{W}tcMar")
        if margins is not None and any(abs(number(m.get(f"{W}w")) or 0) > 3000 for m in margins):
            place = replace(place, doubt=place.doubt or UNCLEAR)
        return place

    def _paragraph(self, p: Any, place: Place, depth: int) -> None:
        own = p.find(f"{W}pPr")
        style = own.find(f"{W}pStyle") if own is not None else None
        style_id = style.get(f"{W}val") if style is not None else self.styles.default
        from_style = self.styles.resolve(style_id)
        listed = self._list_look(own)
        look = self.styles.base | (place.look or {}) | from_style | listed
        look |= paragraph_look(own, self.theme)
        heading = self.styles.is_heading(style_id)
        if heading:
            self.folded = False
        seen: list[tuple[str, Look]] = []
        boxes: list[tuple[Any, Place]] = []
        self._runs(p, look, seen, boxes, place, depth)

        sizes = [run.get("size") or 11.0 for piece, run in seen if piece.strip()]
        size = max(sizes, default=11.0)
        tabs = any(piece == WIDE for piece, _ in seen)
        why, doubt = judge_paragraph(look, size, self.page, in_cell=place.in_cell, tabs=tabs)
        why = place.why or why
        doubt = place.doubt or doubt or ("folded away under a heading" if self.folded else "")
        text = ""
        bold = True
        for piece, run in seen:
            if piece.strip():
                hidden, unsure = judge_run(run, place.behind)
                if run.get("code"):
                    hidden = "part of a field's code, which Word does not show"
                if reason := why or hidden:
                    _add(self.hidden, piece, reason)
                    continue
                if reason := doubt or unsure:
                    _add(self.doubtful, piece, reason)
                bold = bold and bool(run.get("bold"))
            text += piece
        for i, line in enumerate(text.split("\n")):
            clean = re.sub(r"\s{3,}", WIDE, line.strip())
            if clean:
                gap = self.empty_before or (heading and i == 0)
                self.lines.append(
                    Line(text=clean, page=1, size=size, bold=bold or heading, gap=gap)
                )
                self.empty_before = False
            else:
                self.empty_before = True
        if look.get("folded"):
            self.folded = True
        for box, where in boxes:
            self.empty_before = True
            self._blocks(box, where, depth + 1)

    def _list_look(self, own: Any) -> Look:
        mark = own.find(f"{W}numPr") if own is not None else None
        if mark is None:
            return {}
        key, level = mark.find(f"{W}numId"), mark.find(f"{W}ilvl")
        return self.numbering.get(
            (
                key.get(f"{W}val", "") if key is not None else "",
                level.get(f"{W}val", "0") if level is not None else "0",
            ),
            {},
        )

    def _runs(
        self,
        parent: Any,
        look: Look,
        seen: list[tuple[str, Look]],
        boxes: list[tuple[Any, Place]],
        place: Place,
        depth: int,
    ) -> None:
        if depth > 60:
            raise Refused("corrupted")
        for item in parent:
            tag = item.tag
            if tag == f"{W}r":
                properties = item.find(f"{W}rPr")
                own = run_look(properties, self.theme, self.embedded)
                named = properties.find(f"{W}rStyle") if properties is not None else None
                style = self.styles.resolve(named.get(f"{W}val")) if named is not None else {}
                self._runs(item, look | style | own, seen, boxes, place, depth + 1)
            elif tag == f"{W}t":
                seen.append((item.text or "", look | {"code": any(self.fields)}))
            elif tag == f"{W}fldChar":
                kind = item.get(f"{W}fldCharType")
                if kind == "begin":
                    self.fields.append(True)
                elif self.fields and kind == "separate":
                    self.fields[-1] = False
                elif self.fields and kind == "end":
                    self.fields.pop()
            elif tag in (f"{W}tab", f"{W}ptab"):
                seen.append((WIDE, look))
            elif tag in (f"{W}br", f"{W}cr"):
                seen.append(("\n", look))
            elif tag == f"{W}noBreakHyphen":
                seen.append(("-", look))
            elif tag in (f"{W}drawing", f"{W}pict", f"{W}object"):
                self._drawing(item, boxes, place)
            elif tag == f"{MC}AlternateContent":
                choice = item.find(f"{MC}Choice")
                if choice is not None:
                    self._runs(choice, look, seen, boxes, place, depth + 1)
            elif isinstance(tag, str) and tag not in (f"{W}pPr", f"{W}rPr", *REMOVED):
                self._runs(item, look, seen, boxes, place, depth + 1)

    def _drawing(self, drawing: Any, boxes: list[tuple[Any, Place]], place: Place) -> None:
        contents = list(drawing.iter(f"{W}txbxContent"))
        frame = next(drawing.iter(f"{WP}anchor", f"{WP}inline"), None)
        if frame is not None:
            place = self._frame(frame, place)
        for content in contents:
            where = place
            shape = next(content.iterancestors(f"{WPS}wsp"), None)
            if shape is not None:
                where = self._shape(shape, place)
            old = next((a for a in content.iterancestors() if a.tag.startswith(VML)), None)
            if old is not None:
                where = self._old_shape(content, place)
            if shape is not None and _overflows(content, shape):
                where = replace(where, doubt=where.doubt or "more text than its box can show")
            boxes.append((content, where))
        if frame is not None and frame.tag == f"{WP}anchor":
            words = sum(len("".join(c.itertext()).split()) for c in contents)
            self.may_cover = self.may_cover or _covers(frame, words)

    def _frame(self, frame: Any, place: Place) -> Place:
        size, about = frame.find(f"{WP}extent"), frame.find(f"{WP}docPr")
        wide = (number(size.get("cx")) or 0) / EMU if size is not None else 1000
        high = (number(size.get("cy")) or 0) / EMU if size is not None else 1000
        if about is not None and about.get("hidden") in ("1", "true"):
            return replace(place, why=place.why or MARKED)
        x, y = (_offset(frame, f"{WP}position{axis}") for axis in "HV")
        if self.page.outside(x, y, wide, high):
            return replace(place, why=place.why or OFF_PAGE)
        grows = next(frame.iter(f"{A}spAutoFit"), None) is not None
        if min(wide, high) < 100:
            if grows:  # the stored size may be out of date
                return replace(place, doubt=place.doubt or UNCLEAR)
            return replace(place, why=place.why or TOO_SMALL)
        if min(wide, high) < 200 and not grows:
            return replace(place, doubt=place.doubt or UNCLEAR)
        return place

    def _shape(self, shape: Any, place: Place) -> Place:
        """A shape's own fill and text colour, and its size inside a group."""
        behind = place.behind
        look: Look = {}
        style, own = shape.find(f"{WPS}style"), shape.find(f"{WPS}spPr")
        if style is not None:
            font, fill = style.find(f"{A}fontRef"), style.find(f"{A}fillRef")
            if font is not None and len(font):
                look["colour"] = self.theme.drawing(font)
            if fill is not None and fill.get("idx") != "0" and len(fill):
                behind = self.theme.drawing(fill)
        if own is not None:
            if own.find(f"{A}noFill") is not None:
                behind = place.behind
            elif (solid := own.find(f"{A}solidFill")) is not None:
                alpha = solid.find(f".//{A}alpha")
                clear = alpha is not None and (number(alpha.get("val")) or 0) < 60_000
                behind = UNKNOWN if clear else self.theme.drawing(solid)
            elif any(own.find(f"{A}{k}") is not None for k in ("gradFill", "blipFill", "pattFill")):
                behind = UNKNOWN
            size = own.find(f"{A}xfrm/{A}ext")
            if size is not None and min(number(size.get(k)) or 0 for k in ("cx", "cy")) < 60_000:
                place = replace(place, doubt=place.doubt or UNCLEAR)
        body = shape.find(f"{WPS}bodyPr")
        if body is not None:
            inside = sum(abs(number(body.get(k)) or 0) for k in ("lIns", "tIns", "rIns", "bIns"))
            if inside > 2_000_000 or number(body.get("rot")):
                place = replace(place, doubt=place.doubt or UNCLEAR)
        return replace(place, behind=behind, look=look, in_cell=True)

    def _old_shape(self, content: Any, place: Place) -> Place:
        """VML, from Word 2007 and before."""
        behind = place.behind
        for shape in content.iterancestors():
            if not shape.tag.startswith(VML):
                continue
            style = dict(
                part.split(":", 1) for part in shape.get("style", "").split(";") if ":" in part
            )
            style = {k.strip().lower(): v.strip().lower() for k, v in style.items()}
            if style.get("visibility") == "hidden" or style.get("display") == "none":
                return replace(place, why=place.why or MARKED)
            sizes = {
                k: number(style.get(k)) for k in ("width", "height", "margin-left", "margin-top")
            }
            wide, high = sizes["width"], sizes["height"]
            x, y = sizes["margin-left"] or 0, sizes["margin-top"] or 0
            if self.page.outside(self.page.left + x, 1440 + y, wide or 2000, high or 2000):
                return replace(place, why=place.why or OFF_PAGE)
            if min(wide or 1000, high or 1000) < 100:
                return replace(place, why=place.why or TOO_SMALL)
            if shape.get("filled") not in ("f", "false") and (fill := shape.get("fillcolor")):
                behind = rgb(fill.split()[0].lstrip("#")) or UNKNOWN
        return replace(place, behind=behind, in_cell=True)


def _add(runs: list[Hidden], text: str, why: str) -> None:
    if runs and runs[-1].why == why:
        runs[-1].text += text if text[:1].isspace() else f" {text}"
    else:
        runs.append(Hidden(text=text, page=1, why=why))


def _background(properties: Any, theme: Theme) -> Any:
    shade = properties.find(f"{W}shd")
    return theme.word(shade, "fill", "themeFill") if shade is not None else None


def _offset(frame: Any, name: str) -> float:
    """Distance from the page edge. Positions given from a margin or column start at one inch."""
    position = frame.find(name)
    if position is None:
        return 1440
    offset = position.find(f"{WP}posOffset")
    if offset is None:
        return 1440
    start = 0 if position.get("relativeFrom") == "page" else 1440
    return start + (number(offset.text) or 0) / EMU


def _overflows(content: Any, shape: Any) -> bool:
    """Word cuts off what does not fit a box of fixed size. Estimated, since nothing is drawn."""
    size = shape.find(f"{WPS}spPr/{A}xfrm/{A}ext")
    grows = shape.find(f"{WPS}bodyPr/{A}spAutoFit") is not None
    if size is None or grows:
        return False
    wide, high = ((number(size.get(k)) or 0) / 12700 for k in ("cx", "cy"))  # points
    need = 0.0
    for p in content.iter(f"{W}p"):
        sizes = [number(s.get(f"{W}val")) or 22 for s in p.iter(f"{W}sz")]
        letter = max(sizes, default=22) / 2
        length = len("".join(t.text or "" for t in p.iter(f"{W}t")))
        rows = max(1, -(-length * 0.5 * letter // max(wide - 14, 1)))
        space = p.find(f"{W}pPr/{W}spacing")
        if space is not None:
            need += sum(number(space.get(f"{W}{k}")) or 0 for k in ("before", "after")) / 20
        need += rows * 1.2 * letter
    return need > 1.25 * high


def _covers(frame: Any, words: int) -> bool:
    """A filled shape or picture that floats in front of the text, and could lie on top of it."""
    if frame.get("behindDoc") in ("1", "true") or frame.find(f"{WP}wrapNone") is None:
        return False
    size = frame.find(f"{WP}extent")
    wide = (number(size.get("cx")) or 0) / EMU if size is not None else 0
    high = (number(size.get("cy")) or 0) / EMU if size is not None else 0
    if wide < 2000 or high < 120 or words > 2:
        return False
    picture = next(frame.iter(f"{A}blip"), None) is not None
    return picture or any(s.getparent().tag == f"{WPS}spPr" for s in frame.iter(f"{A}solidFill"))
