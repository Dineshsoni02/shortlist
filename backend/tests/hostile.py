"""Hostile and broken documents, built in memory. Small on disk, large once opened."""

import zipfile
import zlib
from io import BytesIO

from reportlab.lib.pdfencrypt import StandardEncryption
from reportlab.pdfgen.canvas import Canvas

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
TYPES = (
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="xml" ContentType="application/xml"/></Types>'
)


def raw_pdf(objects: list[bytes]) -> bytes:
    body = b"%PDF-1.5\n"
    offsets = []
    for number, content in enumerate(objects, 1):
        offsets.append(len(body))
        body += b"%d 0 obj\n%s\nendobj\n" % (number, content)
    at = len(body)
    body += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    body += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    size = len(objects) + 1
    return body + b"trailer<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % (size, at)


def _stream(data: bytes, extra: bytes = b"") -> bytes:
    return b"<<%s/Length %d>>stream\n%s\nendstream" % (extra, len(data), data)


def _one_page(contents: bytes, *more: bytes, resources: bytes = b"") -> bytes:
    page = b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]/Contents 4 0 R/Resources<<%s>>>>"
    return raw_pdf(
        [
            b"<</Type/Catalog/Pages 2 0 R>>",
            b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
            page % resources,
            contents,
            *more,
        ]
    )


def stream_bomb(megabytes: int = 400) -> bytes:
    """A page whose drawing commands expand about a thousandfold."""
    packer = zlib.compressobj(9)
    block = b"0 0 9 9 re f\n" * (1024 * 1024 // 13)
    packed = b"".join(packer.compress(block) for _ in range(megabytes)) + packer.flush()
    return _one_page(_stream(packed, b"/Filter/FlateDecode"))


def endless_forms(levels: int = 12, fan_out: int = 12) -> bytes:
    """Each form draws the next one twelve times: twelve to the twelfth drawings in 3 KB."""
    first = 5
    forms = [
        _stream(
            b"/F Do " * fan_out if i < levels - 1 else b"0 0 5 5 re f",
            b"/Type/XObject/Subtype/Form/BBox[0 0 595 842]"
            + (b"/Resources<</XObject<</F %d 0 R>>>>" % (first + i + 1) if i < levels - 1 else b""),
        )
        for i in range(levels)
    ]
    return _one_page(_stream(b"/F Do"), *forms, resources=b"/XObject<</F 5 0 R>>")


def slow_strokes(lines: int = 60_000) -> bytes:
    """Curves with a microscopic dash take very long to draw. A page with text gets drawn."""
    curve = b"0 0 m 900 0 0 900 595 842 c S\n"
    font = b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"
    words = b"BT /F1 12 Tf 50 700 Td (Experience) Tj ET\n"
    drawing = words + b"[0.02 0.02] 0 d 3 w\n" + curve * lines
    packed = _stream(zlib.compress(drawing, 9), b"/Filter/FlateDecode")
    return _one_page(packed, font, resources=b"/Font<</F1 5 0 R>>")


def many_pages(count: int) -> bytes:
    out = BytesIO()
    canvas = Canvas(out, invariant=1)
    for number in range(count):
        canvas.drawString(50, 800, f"Page {number}")
        canvas.showPage()
    canvas.save()
    return out.getvalue()


def huge_page() -> bytes:
    out = BytesIO()
    canvas = Canvas(out, pagesize=(200_000, 200_000), invariant=1)
    canvas.drawString(50, 800, "Poster")
    canvas.save()
    return out.getvalue()


def locked(user_password: str = "secret") -> bytes:  # noqa: S107
    out = BytesIO()
    encryption = StandardEncryption(user_password, ownerPassword="owner", canCopy=0)
    canvas = Canvas(out, encrypt=encryption)
    canvas.drawString(50, 800, "Experience and education")
    canvas.save()
    return out.getvalue()


def docx(document: str, extra: dict[str, bytes] | None = None) -> bytes:
    out = BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as package:
        package.writestr("[Content_Types].xml", TYPES)
        package.writestr("word/document.xml", document)
        for name, data in (extra or {}).items():
            package.writestr(name, data)
    return out.getvalue()


def paragraph_docx(text: str, extra: dict[str, bytes] | None = None) -> bytes:
    return docx(
        f'<w:document xmlns:w="{W}"><w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p>'
        "</w:body></w:document>",
        extra,
    )


def zip_bomb(megabytes: int = 300) -> bytes:
    out = BytesIO()
    with (
        zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as package,
        package.open("word/document.xml", "w", force_zip64=True) as part,
    ):
        for _ in range(megabytes):
            part.write(b" " * (1024 * 1024))
    return out.getvalue()


def lying_zip_bomb() -> bytes:
    """The same, with headers that claim the content is tiny."""
    data = bytearray(zip_bomb(40))
    size = (40 * 1024 * 1024).to_bytes(4, "little")
    while (at := data.find(size)) >= 0:
        data[at : at + 4] = (1000).to_bytes(4, "little")
    return bytes(data)


def entity_bomb() -> bytes:
    """ "Billion laughs": ten levels of entities that each repeat the one before ten times."""
    entities = '<!ENTITY a0 "ha">' + "".join(
        f'<!ENTITY a{i} "{f"&a{i - 1};" * 10}">' for i in range(1, 11)
    )
    return docx(f"<!DOCTYPE d [{entities}]><d>&a10;</d>")


def deep_docx(depth: int = 200_000) -> bytes:
    return docx(
        f'<w:document xmlns:w="{W}"><w:body>{"<w:tbl>" * depth}{"</w:tbl>" * depth}'
        "</w:body></w:document>"
    )
