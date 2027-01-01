"""File type from content. The name and the browser's MIME type are ignored."""


def sniff(data: bytes) -> str | None:
    if b"%PDF-" in data[:1024]:
        return "pdf"
    # A .docx is a zip; the sandboxed parser checks that it really holds a Word document.
    if data.startswith(b"PK\x03\x04"):
        return "docx"
    return None
