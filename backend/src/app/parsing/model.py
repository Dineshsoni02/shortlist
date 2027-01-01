"""What the restricted process sends back. Plain JSON, validated again by the worker."""

from pydantic import BaseModel, ConfigDict

WIDE = "   "  # stands for a wide gap, such as between the cells of a table row


class Line(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str
    page: int
    size: float = 0
    bold: bool = False
    gap: bool = False  # clearly more space above than between lines of a paragraph


class Hidden(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str
    page: int
    why: str


class Parsed(BaseModel):
    model_config = ConfigDict(extra="forbid")
    lines: list[Line] = []
    hidden: list[Hidden] = []
    doubtful: list[Hidden] = []  # part of the text, but a person might not see it
    notes: list[str] = []  # codes from NOTES
    pages: int = 0


NOTES = {
    "macro": "The Word file contains a macro. It was not run.",
    "external": "The Word file links to outside content. It was not fetched.",
    "picture_pages": "Some pages are pictures, so their text could not be read.",
    "may_cover": "A picture or shape lies in front of the page and may cover some text. Compare "
    "the text below with the file.",
    "odd_characters": "Invisible control characters were removed from the text.",
}

REASONS = {
    "password": "Protected with a password. Ask for an unprotected copy.",
    "corrupted": "Damaged or not a complete file, so it could not be opened.",
    "not_word": "This is a zip file but not a Word (.docx) document.",
    "scanned": "Cannot read: the pages are pictures of text (a scan), not text.",
    "no_text": "Cannot read: there is no readable text in this file.",
    "too_many_pages": "Too many pages. The limit is {max_pages}.",
    "page_too_large": "A page is far larger than any paper size.",
    "expands": "Stopped: the file expands to an unreasonable size.",
    "too_much_text": "Stopped: far more text than a resume holds.",
    "timeout": "Stopped: the file took too long to read.",
    "memory": "Stopped: the file needed too much memory.",
    "crashed": "The file could not be read.",
}


class Refused(Exception):
    """This file cannot be used. Final: trying again would give the same answer."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code
