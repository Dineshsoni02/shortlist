"""DOCX reading: our own small walk over the XML. Runs only inside the restricted process.

Not python-docx: it skips text boxes, where many templates put the name and contact details,
and it opens every part of the package. This reads four kinds of part and nothing else, so a
macro or an outside link is never touched."""

import re
import zipfile
from io import BytesIO
from typing import Any

from lxml import etree

from app.parsing.model import WIDE, Hidden, Line, Parsed, Refused

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
MAX_ENTRIES = 2000
MAX_TOTAL = 60 * 1024 * 1024
MAX_PART = 15 * 1024 * 1024
MAX_RATIO = 200
TINY_HALF_POINTS = 6
NEAR = 40
WHITE = (255, 255, 255)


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

    parts = sorted(n for n in names if re.fullmatch(r"word/header\d*\.xml", n))
    parts.append("word/document.xml")
    parts += sorted(n for n in names if re.fullmatch(r"word/footer\d*\.xml", n))
    seen: set[str] = set()
    for name in parts:
        root = reader.xml(name)
        lines, hidden = _Walker(reader.styles, reader.page_colour).walk(root)
        if name != "word/document.xml":  # the same header is stored once per section type
            lines = [line for line in lines if line.text not in seen]
            seen |= {line.text for line in lines}
        result.lines += lines
        result.hidden += hidden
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
        self.styles = _Styles(self.xml("word/styles.xml") if "word/styles.xml" in names else None)
        background = self.xml("word/document.xml").find(f"{W}background")
        self.page_colour = _colour(background.get(f"{W}color")) if background is not None else None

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


def _colour(value: str | None) -> tuple[int, int, int] | None:
    if value and re.fullmatch(r"[0-9A-Fa-f]{6}", value):
        return int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)
    return None


def _on(element: Any) -> bool:
    return element.get(f"{W}val", "true") not in ("0", "false", "off")


def _look(properties: Any) -> dict[str, Any]:
    """The run properties that decide whether text can be seen."""
    out: dict[str, Any] = {}
    if properties is None:
        return out
    for tag in ("vanish", "webHidden", "b"):
        if (item := properties.find(f"{W}{tag}")) is not None:
            out["hidden" if tag != "b" else "bold"] = _on(item)
    if (item := properties.find(f"{W}color")) is not None:
        out["colour"] = _colour(item.get(f"{W}val"))
    if (item := properties.find(f"{W}sz")) is not None and item.get(f"{W}val", "").isdigit():
        out["size"] = int(item.get(f"{W}val"))
    if (item := properties.find(f"{W}shd")) is not None and _colour(item.get(f"{W}fill")):
        out["behind"] = _colour(item.get(f"{W}fill"))
    highlight = properties.find(f"{W}highlight")
    if highlight is not None and highlight.get(f"{W}val") not in (None, "none", "white"):
        out["behind"] = (128, 128, 0)  # any highlight is enough background to see white on
    return out


class _Styles:
    def __init__(self, root: Any) -> None:
        self.base: dict[str, Any] = {}
        self.own: dict[str, tuple[str | None, dict[str, Any], str]] = {}
        if root is None:
            return
        self.base = _look(root.find(f"{W}docDefaults/{W}rPrDefault/{W}rPr"))
        for style in root.iter(f"{W}style"):
            parent = style.find(f"{W}basedOn")
            name = style.find(f"{W}name")
            look = _look(style.find(f"{W}rPr"))
            shade = style.find(f"{W}pPr/{W}shd")
            if shade is not None and _colour(shade.get(f"{W}fill")):
                look["behind"] = _colour(shade.get(f"{W}fill"))
            self.own[style.get(f"{W}styleId", "")] = (
                parent.get(f"{W}val") if parent is not None else None,
                look,
                name.get(f"{W}val", "") if name is not None else "",
            )

    def resolve(self, style_id: str | None, depth: int = 0) -> dict[str, Any]:
        if style_id not in self.own or depth > 10:
            return {}
        parent, look, _ = self.own[style_id]
        return self.resolve(parent, depth + 1) | look

    def is_heading(self, style_id: str | None) -> bool:
        name = self.own.get(style_id or "", (None, {}, ""))[2].lower()
        return name.startswith(("heading", "title"))


class _Walker:
    def __init__(self, styles: _Styles, page_colour: tuple[int, int, int] | None) -> None:
        self.styles = styles
        self.page_colour = page_colour or WHITE
        self.lines: list[Line] = []
        self.hidden: list[Hidden] = []
        self.empty_before = False

    def walk(self, root: Any) -> tuple[list[Line], list[Hidden]]:
        self._blocks(root, self.page_colour, 0)
        return self.lines, self.hidden

    def _blocks(self, parent: Any, behind: tuple[int, int, int], depth: int) -> None:
        if depth > 60:
            raise Refused("corrupted")
        for item in parent:
            if item.tag == f"{W}p":
                self._paragraph(item, behind, depth)
            elif item.tag == f"{W}tc":
                shade = item.find(f"{W}tcPr/{W}shd")
                colour = _colour(shade.get(f"{W}fill")) if shade is not None else None
                self.empty_before = True
                self._blocks(item, colour or behind, depth + 1)
            elif item.tag == f"{MC}AlternateContent":
                choice = item.find(f"{MC}Choice")
                if choice is not None:  # Fallback repeats the same text for old versions
                    self._blocks(choice, behind, depth + 1)
            elif isinstance(item.tag, str) and item.tag != f"{W}del":
                self._blocks(item, behind, depth + 1)

    def _paragraph(self, p: Any, behind: tuple[int, int, int], depth: int) -> None:
        style = p.find(f"{W}pPr/{W}pStyle")
        style_id = style.get(f"{W}val") if style is not None else None
        look = self.styles.base | self.styles.resolve(style_id or "Normal")
        shade = p.find(f"{W}pPr/{W}shd")
        if shade is not None and _colour(shade.get(f"{W}fill")):
            look["behind"] = _colour(shade.get(f"{W}fill"))
        seen: list[tuple[str, dict[str, Any]]] = []
        boxes: list[Any] = []
        self._runs(p, look, seen, boxes, depth)
        text = ""
        bold = True
        size = 0
        for piece, run in seen:
            why = self._why_hidden(run, behind) if piece.strip() else ""
            if why:
                if self.hidden and self.hidden[-1].why == why:
                    self.hidden[-1].text += piece
                else:
                    self.hidden.append(Hidden(text=piece, page=1, why=why))
                continue
            text += piece
            if piece.strip():
                bold = bold and bool(run.get("bold"))
                size = max(size, run.get("size") or 22)
        heading = self.styles.is_heading(style_id)
        for i, line in enumerate(text.split("\n")):
            clean = re.sub(r"\s{3,}", WIDE, line.strip())
            if clean:
                gap = self.empty_before or (heading and i == 0)
                self.lines.append(
                    Line(text=clean, page=1, size=size / 2, bold=bold or heading, gap=gap)
                )
                self.empty_before = False
            else:
                self.empty_before = True
        for box in boxes:
            self.empty_before = True
            self._blocks(box, behind, depth + 1)

    def _runs(
        self,
        parent: Any,
        look: dict[str, Any],
        seen: list[tuple[str, dict[str, Any]]],
        boxes: list[Any],
        depth: int,
    ) -> None:
        if depth > 60:
            raise Refused("corrupted")
        for item in parent:
            tag = item.tag
            if tag == f"{W}r":
                properties = item.find(f"{W}rPr")
                own = _look(properties)
                named = properties.find(f"{W}rStyle") if properties is not None else None
                style = self.styles.resolve(named.get(f"{W}val")) if named is not None else {}
                self._runs(item, look | style | own, seen, boxes, depth + 1)
            elif tag == f"{W}t":
                seen.append((item.text or "", look))
            elif tag in (f"{W}tab", f"{W}ptab"):
                seen.append((WIDE, look))
            elif tag in (f"{W}br", f"{W}cr"):
                seen.append(("\n", look))
            elif tag == f"{W}noBreakHyphen":
                seen.append(("-", look))
            elif tag == f"{W}txbxContent":
                boxes.append(item)
            elif tag == f"{MC}AlternateContent":
                choice = item.find(f"{MC}Choice")
                if choice is not None:
                    self._runs(choice, look, seen, boxes, depth + 1)
            elif isinstance(tag, str) and tag not in (f"{W}pPr", f"{W}rPr", f"{W}del"):
                self._runs(item, look, seen, boxes, depth + 1)

    @staticmethod
    def _why_hidden(run: dict[str, Any], behind: tuple[int, int, int]) -> str:
        if run.get("hidden"):
            return "marked as hidden"
        if run.get("size") is not None and run["size"] < TINY_HALF_POINTS:
            return "too small to read"
        colour = run.get("colour")
        back = run.get("behind") or behind
        if colour and max(abs(a - b) for a, b in zip(colour, back, strict=True)) < NEAR:
            return "same colour as its background, or covered"
        return ""
