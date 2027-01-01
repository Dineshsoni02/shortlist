"""What decides whether text in a Word file can be seen.

There is no safe way here to draw a Word page, so this works from the file's settings. The rule
is the reverse of a list of tricks: every setting is either understood, or on a list of settings
that cannot hide text, or it makes the text doubtful. Doubtful text is kept and a person is told.

Lengths are twips (twentieths of a point) unless a name says otherwise. 1 twip is 635 EMU."""

import colorsys
import re
from dataclasses import dataclass
from typing import Any

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
W14 = "{http://schemas.microsoft.com/office/word/2010/wordml}"
W15 = "{http://schemas.microsoft.com/office/word/2012/wordml}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
WP = "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}"
WPS = "{http://schemas.microsoft.com/office/word/2010/wordprocessingShape}"
EMU = 635

RGB = tuple[int, int, int]
Look = dict[str, Any]
WHITE: RGB = (255, 255, 255)
BLACK: RGB = (0, 0, 0)
UNKNOWN = "unknown"  # a colour that is set but could not be worked out

TINY, SMALL = 4.0, 5.0  # points, as for PDF
HIDDEN_CONTRAST, FAINT = 40, 60  # of 255, as for PDF

COVERED = "same colour as its background, or covered"
TOO_SMALL = "too small to read"
OFF_PAGE = "outside the page"
MARKED = "marked as hidden"
UNCLEAR = "its look could not be worked out"

_RUN_HARMLESS = {
    f"{W}{n}"
    for n in [
        "rStyle",
        "rFonts",
        "b",
        "bCs",
        "i",
        "iCs",
        "caps",
        "smallCaps",
        "strike",
        "dstrike",
        "outline",
        "shadow",
        "noProof",
        "snapToGrid",
        "vanish",
        "webHidden",
        "specVanish",
        "color",
        "spacing",
        "w",
        "kern",
        "position",
        "sz",
        "szCs",
        "highlight",
        "u",
        "effect",
        "bdr",
        "shd",
        "vertAlign",
        "rtl",
        "cs",
        "em",
        "lang",
        "oMath",
        "rPrChange",
        "ins",
        "del",
        "moveFrom",
        "moveTo",
    ]
} | {
    f"{W14}{n}"
    for n in [
        "ligatures",
        "numForm",
        "numSpacing",
        "stylisticSets",
        "cntxtAlts",
        "glow",
        "shadow",
        "reflection",
        "textOutline",
        "textFill",
        "props3d",
        "scene3d",
    ]
}
_PARAGRAPH_HARMLESS = {
    f"{W}{n}"
    for n in [
        "pStyle",
        "keepNext",
        "keepLines",
        "pageBreakBefore",
        "framePr",
        "widowControl",
        "numPr",
        "suppressLineNumbers",
        "pBdr",
        "shd",
        "tabs",
        "suppressAutoHyphens",
        "kinsoku",
        "wordWrap",
        "overflowPunct",
        "topLinePunct",
        "autoSpaceDE",
        "autoSpaceDN",
        "bidi",
        "adjustRightInd",
        "snapToGrid",
        "spacing",
        "ind",
        "contextualSpacing",
        "mirrorIndents",
        "suppressOverlap",
        "jc",
        "textDirection",
        "textAlignment",
        "textboxTightWrap",
        "outlineLvl",
        "divId",
        "cnfStyle",
        "rPr",
        "sectPr",
        "pPrChange",
    ]
} | {f"{W15}collapsed"}
_SYMBOL_FONTS = re.compile(r"wingdings|webdings|symbol|dingbats|marlett|icons?\b|barcode", re.I)
_THEME_NAMES = {
    "text1": "dk1", "dark1": "dk1", "tx1": "dk1", "background1": "lt1", "light1": "lt1",
    "bg1": "lt1", "text2": "dk2", "dark2": "dk2", "tx2": "dk2", "background2": "lt2",
    "light2": "lt2", "bg2": "lt2", "hyperlink": "hlink", "followedHyperlink": "folHlink",
}  # fmt: skip


def number(text: str | None) -> float | None:
    if text and (match := re.fullmatch(r"(-?\d+(?:\.\d+)?)(pt|in|cm|mm|%)?", text.strip())):
        unit = {"pt": 20, "in": 1440, "cm": 567, "mm": 56.7}.get(match[2] or "", 1)
        return float(match[1]) * unit
    return None


def on(element: Any) -> bool:
    return element.get(f"{W}val", "true") not in ("0", "false", "off")


def rgb(text: str | None) -> RGB | None:
    if text and re.fullmatch(r"[0-9A-Fa-f]{6}", text):
        return int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16)
    return None


def contrast(a: RGB, b: RGB) -> int:
    return max(abs(x - y) for x, y in zip(a, b, strict=True))


def _lighten(colour: RGB, keep: float, add: float) -> RGB:
    h, light, s = colorsys.rgb_to_hls(*(c / 255 for c in colour))
    r, g, b = colorsys.hls_to_rgb(h, min(max(light * keep + add, 0), 1), s)
    return round(r * 255), round(g * 255), round(b * 255)


class Theme:
    def __init__(self, root: Any) -> None:
        self.colours: dict[str, RGB] = {"dk1": BLACK, "lt1": WHITE}
        scheme = root.find(f".//{A}clrScheme") if root is not None else None
        for entry in scheme if scheme is not None else ():
            for value in entry:
                if found := rgb(value.get("lastClr") or value.get("val")):
                    self.colours[entry.tag.removeprefix(A)] = found

    def named(self, name: str) -> RGB | None:
        return self.colours.get(_THEME_NAMES.get(name, name))

    def word(self, element: Any, value: str, theme: str) -> Any:
        """A colour in Word's own form. The theme wins over the plain value, as it does in Word.
        None means automatic: Word picks black or white so that it can be read."""
        if name := element.get(f"{W}{theme}"):
            if name == "none":
                return None
            found = self.named(name)
            if found is None:
                return UNKNOWN
            if tint := element.get(f"{W}{theme}Tint"):
                keep = int(tint, 16) / 255
                found = _lighten(found, keep, 1 - keep)
            if shade := element.get(f"{W}{theme}Shade"):
                found = _lighten(found, int(shade, 16) / 255, 0)
            return found
        text = element.get(f"{W}{value}")
        return None if text in (None, "auto") else rgb(text) or UNKNOWN

    def drawing(self, holder: Any) -> Any:
        """The colour inside a solidFill or fontRef. Works for both drawing namespaces."""
        for value in holder:
            tag = value.tag.rsplit("}", 1)[-1]
            raw = value.get("val") or value.get(f"{W14}val")
            found = rgb(raw) if tag == "srgbClr" else self.named(raw or "")
            if tag == "sysClr":
                found = rgb(value.get("lastClr"))
            if found is None:
                return UNKNOWN
            for change in value:
                name = change.tag.rsplit("}", 1)[-1]
                amount = (number(change.get("val") or change.get(f"{W14}val")) or 0) / 100_000
                if name == "lumMod":
                    found = _lighten(found, amount, 0)
                elif name == "lumOff":
                    found = _lighten(found, 1, amount)
                elif name != "alpha":
                    return UNKNOWN
            return found
        return UNKNOWN


def run_look(properties: Any, theme: Theme, embedded: frozenset[str]) -> Look:
    """Only the settings present, so that a closer one replaces an inherited one."""
    out: Look = {}
    if properties is None:
        return out
    for item in properties:
        tag = item.tag
        name = tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""
        value = item.get(f"{W}val")
        if tag not in _RUN_HARMLESS:
            out["odd"] = name not in ("emboss", "imprint", "fitText", "eastAsianLayout") or on(item)
        elif tag in (f"{W}vanish", f"{W}webHidden"):
            out["hidden"] = on(item)
        elif tag == f"{W}b":
            out["bold"] = on(item)
        elif tag == f"{W}color":
            out["colour"] = theme.word(item, "val", "themeColor")
            out.pop("painted", None)
        elif tag == f"{W}sz":
            out["size"] = (number(value) or 0) / 2
        elif tag == f"{W}shd":
            out["behind"] = theme.word(item, "fill", "themeFill")
        elif tag == f"{W}highlight":
            # Any highlight is a clear enough background to see white on.
            out["highlight"] = None if value in (None, "none") else value
        elif tag == f"{W}w":
            out["stretch"] = number(value) or 100
        elif tag == f"{W}spacing":
            out["spacing"] = (number(value) or 0) / 20
        elif tag == f"{W}position":
            out["raised"] = abs(number(value) or 0) / 2
        elif tag == f"{W}rFonts":
            fonts = [item.get(f"{W}{k}", "") for k in ("ascii", "hAnsi")]
            out["font"] = any(f in embedded or _SYMBOL_FONTS.search(f) for f in fonts)
        elif tag == f"{W14}textFill":
            out["painted"] = _painted(item, theme)
    return out


def _painted(fill: Any, theme: Theme) -> Any:
    if fill.find(f"{W14}noFill") is not None:
        return "none"
    solid = fill.find(f"{W14}solidFill")
    if solid is None:
        return UNKNOWN
    alpha = solid.find(f".//{W14}alpha")
    clear = (number(alpha.get(f"{W14}val")) or 0) / 100_000 if alpha is not None else 0
    if clear >= 0.8:
        return "none"
    return UNKNOWN if clear > 0.4 else theme.drawing(solid)


def paragraph_look(properties: Any, theme: Theme) -> Look:
    out: Look = {}
    if properties is None:
        return out
    if any(isinstance(i.tag, str) and i.tag not in _PARAGRAPH_HARMLESS for i in properties):
        out["odd_paragraph"] = True
    if (item := properties.find(f"{W}ind")) is not None:
        for key, names in {"left": ("left", "start"), "right": ("right", "end")}.items():
            for name in names:
                if (value := number(item.get(f"{W}{name}"))) is not None:
                    out[key] = value
                if abs(number(item.get(f"{W}{name}Chars")) or 0) > 3000:  # hundredths of a letter
                    out["odd_paragraph"] = True
        if (value := number(item.get(f"{W}firstLine"))) is not None:
            out["first"] = value
        if (value := number(item.get(f"{W}hanging"))) is not None:
            out["first"] = -value
    if (item := properties.find(f"{W}spacing")) is not None:
        line = number(item.get(f"{W}line"))
        if line is not None:
            out["line"] = (line, item.get(f"{W}lineRule", "auto"))
    if (item := properties.find(f"{W}shd")) is not None:
        out["behind"] = theme.word(item, "fill", "themeFill")
    if (item := properties.find(f"{W}framePr")) is not None:
        out["frame"] = {k: number(item.get(f"{W}{k}")) for k in ("x", "y", "w", "h")}
        out["frame"]["exact"] = item.get(f"{W}hRule") == "exact"
    if (item := properties.find(f"{W}tabs")) is not None:
        out["tab"] = max((number(t.get(f"{W}pos")) or 0 for t in item), default=0)
    if (item := properties.find(f"{W15}collapsed")) is not None:
        out["folded"] = on(item)
    return out


@dataclass(frozen=True)
class Page:
    """The paper, so that text can be found to lie outside it."""

    width: float = 12240
    height: float = 15840
    left: float = 1440
    right: float = 1440

    def outside(self, x: float, y: float, width: float, height: float) -> bool:
        edge = 100
        return (
            x >= self.width - edge
            or y >= self.height - edge
            or x + width <= edge
            or y + height <= edge
        )


def page_of(root: Any) -> Page:
    sections = list(root.iter(f"{W}sectPr"))
    if not sections:
        return Page()
    size, margin = sections[-1].find(f"{W}pgSz"), sections[-1].find(f"{W}pgMar")

    def get(item: Any, name: str, default: float) -> float:
        value = number(item.get(f"{W}{name}")) if item is not None else None
        return default if value is None else value

    return Page(
        get(size, "w", 12240),
        get(size, "h", 15840),
        get(margin, "left", 1440),
        get(margin, "right", 1440),
    )


def judge_run(look: Look, behind: Any) -> tuple[str, str]:
    """(why it is hidden, why it is doubtful), each empty if it is not."""
    size = look.get("size") or 11.0
    if look.get("hidden"):
        return MARKED, ""
    if look.get("painted") == "none":
        return "drawn invisibly", ""
    stretch = look.get("stretch", 100)
    squeezed = look.get("spacing", 0) / size  # letters are about half as wide as they are high
    if size < TINY or size * stretch / 100 < TINY / 2 or stretch < 30 or squeezed <= -0.35:
        return TOO_SMALL, ""

    colour = look.get("painted") or look.get("colour")
    back = look.get("behind") or behind
    if look.get("highlight"):
        back = BLACK if look["highlight"] == "black" else None
        if look["highlight"] == "white":
            back = WHITE
        if back is None:
            colour = None
    doubt = ""
    if colour and UNKNOWN in (colour, back):
        doubt = UNCLEAR
    elif colour and back:
        difference = contrast(colour, back)
        if difference < HIDDEN_CONTRAST:
            return COVERED, ""
        if difference < FAINT:
            doubt = "very pale"
    if size < SMALL or stretch < 60 or squeezed <= -0.15:
        doubt = doubt or "very small"
    if look.get("odd") or look.get("font") or look.get("raised", 0) > 2 * size:
        doubt = doubt or UNCLEAR
    return "", doubt


def judge_paragraph(
    look: Look, size: float, page: Page, *, in_cell: bool, tabs: bool
) -> tuple[str, str]:
    if frame := look.get("frame"):
        x, y = frame["x"] or 0, frame["y"] or 0
        if page.outside(x, y, frame["w"] or 2000, frame["h"] or 400):
            return OFF_PAGE, ""
        if frame["exact"] and frame["h"] is not None and frame["h"] / 20 < 0.5 * size:
            return TOO_SMALL, ""
        if frame["w"] is not None and frame["w"] < 300:
            return "", UNCLEAR
    if "line" in look:
        line, rule = look["line"]
        # "auto" counts in 240ths of a normal line, which is about 1.15 times the letter size.
        share = line / 240 * 1.15 if rule == "auto" else line / 20 / size
        if rule != "atLeast" and share < 0.4:
            return TOO_SMALL, ""
        if rule != "atLeast" and share < 0.65:
            return "", "lines cut off or overlapping"
    start = page.left + look.get("left", 0)
    end = page.width - page.right - look.get("right", 0)
    if start >= page.width - 100 or end <= 100:
        return OFF_PAGE, ""
    if in_cell:
        if look.get("left", 0) + look.get("right", 0) > page.width / 2:
            return "", UNCLEAR
    elif end - start < 300 or start + look.get("first", 0) >= page.width - 100:
        return "", UNCLEAR
    if tabs and look.get("tab", 0) > page.width - page.left:
        return "", UNCLEAR
    if look.get("odd_paragraph"):
        return "", UNCLEAR
    return "", ""


class Styles:
    def __init__(self, root: Any, theme: Theme, embedded: frozenset[str]) -> None:
        self.base: Look = {}
        self.default = "Normal"
        self.own: dict[str, tuple[str | None, Look, str]] = {}
        self.tables: dict[str, list[tuple[Look, Any]]] = {}
        if root is None:
            return
        defaults = f"{W}docDefaults/{W}"
        self.base = run_look(
            root.find(f"{defaults}rPrDefault/{W}rPr"), theme, embedded
        ) | paragraph_look(root.find(f"{defaults}pPrDefault/{W}pPr"), theme)
        for style in root.iter(f"{W}style"):
            key = style.get(f"{W}styleId", "")
            parent, name = style.find(f"{W}basedOn"), style.find(f"{W}name")
            look = run_look(style.find(f"{W}rPr"), theme, embedded)
            look |= paragraph_look(style.find(f"{W}pPr"), theme)
            self.own[key] = (
                parent.get(f"{W}val") if parent is not None else None,
                look,
                name.get(f"{W}val", "") if name is not None else "",
            )
            kind = style.get(f"{W}type")
            if kind == "paragraph" and style.get(f"{W}default") in ("1", "true"):
                self.default = key
            if kind == "table":
                parts = [style, *style.iter(f"{W}tblStylePr")]
                self.tables[key] = []
                for part in parts:
                    shade = part.find(f"{W}tcPr/{W}shd")
                    fill = theme.word(shade, "fill", "themeFill") if shade is not None else None
                    own = run_look(part.find(f"{W}rPr"), theme, embedded)
                    own |= paragraph_look(part.find(f"{W}pPr"), theme)
                    self.tables[key].append((own, fill))

    def resolve(self, key: str | None, depth: int = 0) -> Look:
        if key not in self.own or depth > 10:
            return {}
        parent, look, _ = self.own[key]
        return self.resolve(parent, depth + 1) | look

    def is_heading(self, key: str | None) -> bool:
        name = self.own.get(key or "", (None, {}, ""))[2].lower()
        return name.startswith(("heading", "title"))

    def table_doubt(self, key: str | None, page_colour: Any, depth: int = 0) -> str:
        """Which cells a table style's parts apply to is not worked out here. If any part could
        hide text on its own, the whole table is doubtful."""
        if key not in self.tables or depth > 10:
            return ""
        for look, fill in self.tables[key]:
            if any(judge_run(look, fill or page_colour)):
                return UNCLEAR
            if any(judge_paragraph(look, 11, Page(), in_cell=True, tabs=False)):
                return UNCLEAR
        return self.table_doubt(self.own[key][0], page_colour, depth + 1)
