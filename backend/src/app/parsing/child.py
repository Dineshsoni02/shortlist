"""The restricted process: document bytes on stdin, JSON on stdout.

It gets no secrets (an empty environment), no file names and no database. It limits itself
before it reads a single byte; the worker enforces time and memory from outside as well."""

import json
import re
import resource
import sys
import unicodedata
from typing import Any

from app.parsing.model import WIDE, Hidden, Line, Parsed, Refused


def _limit(cpu_seconds: int, memory_mb: int) -> None:
    resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
    if sys.platform == "linux":  # macOS refuses this limit; there the worker watches instead
        # Address space runs well above real use, so this is only a backstop.
        size = (memory_mb + 1536) * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (size, size))


def _clean(parsed: Parsed) -> None:
    """Drop characters nobody can see. They can split a word to dodge a check."""
    removed = 0
    items: list[Line | Hidden] = [*parsed.lines, *parsed.hidden, *parsed.doubtful]
    for item in items:
        text = unicodedata.normalize("NFC", item.text)
        kept = "".join(c for c in text if c in "\n\t" or unicodedata.category(c)[0] != "C")
        removed += len(text) - len(kept)
        item.text = WIDE.join(" ".join(part.split()) for part in re.split(r"\s{3,}", kept.strip()))
    parsed.lines = [line for line in parsed.lines if line.text]
    if removed > 5:
        parsed.notes.append("odd_characters")


def main() -> None:
    kind, cpu, memory, pages, chars = sys.argv[1], *map(int, sys.argv[2:6])
    _limit(cpu, memory)
    data = sys.stdin.buffer.read()
    try:
        if kind == "pdf":
            from app.parsing import pdf

            parsed = pdf.read(data, pages, chars)
        else:
            from app.parsing import docx

            parsed = docx.read(data, chars)
        _clean(parsed)
        reply: dict[str, Any] = {"parsed": parsed.model_dump()}
    except Refused as refusal:
        reply = {"refused": refusal.code}
    except MemoryError:
        reply = {"refused": "memory"}
    sys.stdout.write(json.dumps(reply))


if __name__ == "__main__":
    main()
