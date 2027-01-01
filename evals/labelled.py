"""Read the labelled resumes: inline `{{LABEL|text}}` becomes plain text plus spans."""

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DATA = Path(__file__).resolve().parent / "data"
_TAG = re.compile(r"\{\{(\w+)\|([^{}|]*)\}\}")


@dataclass(frozen=True)
class Span:
    label: str
    start: int
    end: int
    text: str


@dataclass(frozen=True)
class Labelled:
    name: str
    text: str
    spans: list[Span]
    gold: dict[str, Any]


def parse(name: str, tagged: str, gold: dict[str, Any]) -> Labelled:
    plain: list[str] = []
    spans: list[Span] = []
    length = position = 0
    for match in _TAG.finditer(tagged):
        before = tagged[position : match.start()]
        length += len(before)
        spans.append(Span(match[1], length, length + len(match[2]), match[2]))
        plain += [before, match[2]]
        length += len(match[2])
        position = match.end()
    plain.append(tagged[position:])
    return Labelled(name, "".join(plain), spans, gold)


def load(split: str) -> list[Labelled]:
    return [
        parse(path.stem, path.read_text(), json.loads(path.with_suffix(".json").read_text()))
        for path in sorted((DATA / split).glob("[0-9][0-9].txt"))
    ]


def blocks(text: str) -> list[list[str]]:
    """Paragraph blocks: runs of lines separated by a blank line."""
    return [b.split("\n") for b in re.split(r"\n\s*\n", text.strip()) if b.strip()]


def split_columns(text: str) -> tuple[list[str], list[list[str]], list[list[str]]]:
    """Header, sidebar and main blocks. Short-lined blocks go to the sidebar. This looks only
    at line length, so it borrows nothing from the parser it is used to test."""
    header, *rest = blocks(text)
    ranked = sorted(range(len(rest)), key=lambda i: max(map(len, rest[i])))
    side: set[int] = set()
    budget = sum(len(b) + 1 for b in rest) * 0.45
    for i in ranked:
        if max(map(len, rest[i])) <= 34 and budget >= len(rest[i]) + 1:
            side.add(i)
            budget -= len(rest[i]) + 1
    return (
        header,
        [b for i, b in enumerate(rest) if i in side],
        [b for i, b in enumerate(rest) if i not in side],
    )
