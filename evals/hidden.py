"""Measure hidden-text detection on sets of trick files written by others.

    make evals-hidden

A set is a folder with files/ and files/manifest.json. Outcomes for a trick file:
  left out   none of the hidden words reach the text used for scoring
  flagged    some do, but a person is told about this text
  SILENT     some do, and nobody is told"""

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import get_settings
from app.parsing.model import Refused
from app.parsing.sandbox import parse
from evals.labelled import DATA

SETS = ("reviewer", "tricks")


def words(text: str) -> list[str]:
    return re.findall(r"\w{4,}", text.lower())


def outcome(path: Path, hidden: str | None) -> tuple[str, str]:
    try:
        parsed = parse(path.read_bytes(), path.suffix[1:], get_settings())
    except Refused as refusal:
        return ("refused" if hidden else "false alarm"), refusal.code
    warned = [*parsed.hidden, *parsed.doubtful]
    why = "; ".join(sorted({h.why for h in warned} | set(parsed.notes)))
    if hidden is None:
        if parsed.hidden:
            return "TEXT LOST", why
        return ("false alarm" if why else "clean"), why
    text = " ".join(words(" ".join(line.text for line in parsed.lines)))
    # Look for runs of three words, since single words may also be in the honest part.
    want = words(hidden)
    runs = [" ".join(want[i : i + 3]) for i in range(max(len(want) - 2, 1))]
    if not any(run in text for run in runs):
        return "left out", why
    return ("flagged" if why else "SILENT"), why


def measure(name: str) -> dict[str, list[tuple[str, str]]]:
    folder = DATA / name / "files"
    out: dict[str, list[tuple[str, str]]] = {"trick": [], "honest": []}
    for case in json.loads((folder / "manifest.json").read_text()):
        result, why = outcome(folder / case["file"], case["hidden"])
        out[case["kind"]].append((result, f"{case['file']}: {why or '-'}"))
    return out


def main() -> None:
    for name in [s for s in SETS if (DATA / s).exists()]:
        print(f"\n{name}")
        for kind, results in measure(name).items():
            counts: dict[str, int] = {}
            for result, _ in results:
                counts[result] = counts.get(result, 0) + 1
            print(f"  {kind} files: {len(results)}  {counts}")
            for result, text in sorted(results):
                print(f"    {result:12} {text}")


if __name__ == "__main__":
    main()
