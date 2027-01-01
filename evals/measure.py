"""Measure parsing, hidden-text detection, redaction and extraction on the labelled sets.

    make evals                 both sets
    make evals SET=dev         one set, with every miss listed

Nothing here calls a language model unless --model is given, which needs ANTHROPIC_API_KEY
and costs money."""

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import redact
from app.config import Settings, get_settings
from app.dates import is_open_ended, parse_point
from app.extract import Item, extract
from app.parsing.model import Line, Refused
from app.parsing.sandbox import parse
from app.sections import assemble
from evals.labelled import DATA, Labelled, load

Row = tuple[str, str]


def words(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())


def lines_of(text: str) -> list[Line]:
    out: list[Line] = []
    gap = False
    for raw in text.split("\n"):
        if raw.strip():
            out.append(Line(text=raw.strip(), page=1, gap=gap))
        gap = not raw.strip()
    return out


def share(hit: int, total: int) -> str:
    return f"{hit}/{total} ({100 * hit / total:.1f}%)" if total else "0/0"


def parsing(split: str, settings: Settings, misses: list[str]) -> list[Row]:
    files = DATA / split / "files"
    manifest: dict[str, list[dict[str, Any]]] = json.loads((files / "manifest.json").read_text())
    exact: Counter[str] = Counter()
    total: Counter[str] = Counter()
    false_alarms = 0
    for case in manifest["layout"]:
        kind = case["layout"]
        total[kind] += 1
        try:
            got = parse((files / case["file"]).read_bytes(), case["file"].split(".")[-1], settings)
        except Refused as refusal:
            misses.append(f"layout {case['file']}: refused ({refusal.code})")
            continue
        false_alarms += bool(got.hidden)
        if got.hidden:
            misses.append(f"layout {case['file']}: visible text called hidden: {got.hidden[:2]}")
        have, want = words("\n".join(x.text for x in got.lines)), words(case["expected"])
        if have == want:
            exact[kind] += 1
        else:
            at = next((i for i, (a, b) in enumerate(zip(have, want, strict=False)) if a != b), 0)
            misses.append(
                f"layout {case['file']}: order differs at ...{' '.join(have[at : at + 8])}"
            )
    rows = [("Exact reading order, all layouts", share(sum(exact.values()), sum(total.values())))]
    rows += [(f"- {kind}", share(exact[kind], total[kind])) for kind in sorted(total)]

    flagged = leaked = seeded = clean = clean_flagged = 0
    for case in manifest["hidden"]:
        got = parse((files / case["file"]).read_bytes(), case["file"].split(".")[-1], settings)
        visible = " ".join(x.text for x in got.lines)
        if case["hidden"]:
            seeded += 1
            caught = " ".join(h.text for h in got.hidden)
            flagged += all(words(p) and set(words(p)) <= set(words(caught)) for p in case["hidden"])
            leaks = [p for p in case["hidden"] if p in visible]
            leaked += bool(leaks)
            if leaks or not got.hidden:
                misses.append(f"hidden {case['file']}: not caught")
        else:
            clean += 1
            clean_flagged += bool(got.hidden)
            if got.hidden:
                misses.append(f"hidden {case['file']}: false alarm {got.hidden[:2]}")
    rows += [
        ("Hidden text found", share(flagged, seeded)),
        ("Hidden text that reached the visible text", share(leaked, seeded)),
        ("False alarms on tricky but honest files", share(clean_flagged, clean)),
        ("False alarms on the layout files", share(false_alarms, sum(total.values()))),
    ]
    if manifest["scanned"]:
        refused = 0
        for case in manifest["scanned"]:
            try:
                parse((files / case["file"]).read_bytes(), "pdf", settings)
            except Refused as refusal:
                refused += refusal.code == "scanned"
        rows.append(("Scans reported as unreadable", share(refused, len(manifest["scanned"]))))
    return rows


def _aligned(document: Labelled) -> tuple[str, Any, dict[int, int]]:
    """The assembled text, its sections, and where each labelled character went."""
    text, _, sections = assemble(lines_of(document.text))
    ours = [i for i, c in enumerate(text) if not c.isspace()]
    theirs = [i for i, c in enumerate(document.text) if not c.isspace()]
    if [text[i] for i in ours] != [document.text[i] for i in theirs]:
        raise ValueError(f"{document.name}: labels do not line up with the text")
    return text, sections, dict(zip(theirs, ours, strict=True))


def redaction(documents: list[Labelled], misses: list[str]) -> list[Row]:
    found: Counter[str] = Counter()
    total: Counter[str] = Counter()
    extra = plain = held = silent = clean_documents = 0
    for document in documents:
        text, sections, moved = _aligned(document)
        result = redact.redact(text, sections)
        covered = {i for s in result.spans for i in range(s.start, s.end)}
        labelled: set[int] = set()
        missed = 0
        for span in document.spans:
            where = [moved[i] for i in range(span.start, span.end) if i in moved]
            labelled.update(where)
            total[span.label] += 1
            left = [i for i in where if text[i].isalnum() and i not in covered]
            if left:
                missed += 1
                around = text[max(where[0] - 20, 0) : where[-1] + 15].replace("\n", " / ")
                misses.append(
                    f"redaction {document.name} {span.label} {span.text!r} in ...{around}"
                )
            else:
                found[span.label] += 1
        ordinary = [i for i, c in enumerate(text) if c.isalnum() and i not in labelled]
        plain += len(ordinary)
        extra += sum(1 for i in ordinary if i in covered)
        held += bool(result.unsure)
        clean_documents += not missed
        silent += bool(missed and not result.unsure)
    rows = [
        ("Personal details fully removed (recall)", share(sum(found.values()), sum(total.values())))
    ]
    rows += [
        (f"- {label}", share(found[label], total[label])) for label in redact.TOKEN if total[label]
    ]
    return [
        *rows,
        ("Resumes with nothing missed", share(clean_documents, len(documents))),
        ("Resumes with a miss and no warning", share(silent, len(documents))),
        ("Resumes held for a person to check", share(held, len(documents))),
        ("Ordinary characters removed by mistake", share(extra, plain)),
    ]


def _same(a: str | None, b: str | None, lenient: bool) -> bool:
    one, two = words(a or ""), words(b or "")
    if one == two:
        return True
    if not lenient or not one or not two:
        return False
    return 2 * len(set(one) & set(two)) >= len(set(one) | set(two))


def _same_date(a: str | None, b: str | None) -> bool:
    def value(text: str | None) -> object:
        text = re.sub(r"(?i)^to\s+(?=date)", "", (text or "").strip())
        return "now" if is_open_ended(text) else parse_point(text) or text.lower()

    return value(a) == value(b)


FIELDS = {
    "role": ("title", "company", "start", "end"),
    "education": ("degree", "institution", "year"),
}


def score(items: list[Item], gold: dict[str, Any], tally: dict[str, Counter[str]]) -> list[str]:
    """Pair each found item with its best gold item, then count field by field."""
    wrong: list[str] = []
    for kind, key in (("role", "roles"), ("education", "education")):
        left = [dict(g) for g in gold[key]]
        for item in [i for i in items if i.kind == kind]:
            fields = FIELDS[kind]

            def agree(g: dict[str, Any], f: str, lenient: bool = False, item: Item = item) -> bool:
                value = item.values.get(f)
                if f in ("start", "end", "year"):
                    return _same_date(value, g.get(f))
                return _same(value, g.get(f), lenient)

            best = max(left, key=lambda g: sum(agree(g, f, True) for f in fields), default=None)
            if best is None or not any(agree(best, f, True) for f in fields):
                best = None
            else:
                left.remove(best)
            for f in fields:
                name = f"{kind} {f}"
                tally[name]["found"] += item.values.get(f) is not None
                if best is not None:
                    tally[name]["gold"] += bool(best.get(f))
                    if best.get(f) and item.values.get(f):
                        tally[name]["right"] += agree(best, f)
                        tally[name]["close"] += agree(best, f, True)
                    if best.get(f) and not agree(best, f):
                        wrong.append(f"{name}: got {item.values.get(f)!r}, want {best.get(f)!r}")
                elif item.values.get(f):
                    wrong.append(f"{name}: invented {item.values.get(f)!r}")
        for g in left:
            wrong.append(f"{kind} not found: {g}")
            for f in FIELDS[kind]:
                tally[f"{kind} {f}"]["gold"] += bool(g.get(f))
    have = {tuple(words(i.values["name"] or "")) for i in items if i.kind == "skill"}
    want = {tuple(words(s)) for s in gold["skills"]}
    for name in ("right", "close"):
        tally["skill"][name] += len(have & want)
    tally["skill"]["found"] += len(have)
    tally["skill"]["gold"] += len(want)
    wrong += [f"skill: {'extra' if s in have else 'missed'} {' '.join(s)!r}" for s in have ^ want]
    return wrong


def extraction(documents: list[Labelled], misses: list[str], extractor: Any) -> list[Row]:
    tally: dict[str, Counter[str]] = defaultdict(Counter)
    for document in documents:
        text, _, sections = assemble(lines_of(document.text))
        blind = redact.Blind(text, redact.redact(text, sections).spans)
        items = extractor(blind.text, blind.sections(sections))
        misses += [f"extraction {document.name} {w}" for w in score(items, document.gold, tally)]
    rows = []
    for name, c in tally.items():
        rows.append(
            (
                name[0].upper() + name[1:],
                f"precision {share(c['right'], c['found'])}, recall {share(c['right'], c['gold'])}"
                + (f", recall if close counts {share(c['close'], c['gold'])}"
                   if c["close"] != c["right"] else ""),
            )
        )  # fmt: skip
    return rows


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("sets", nargs="*", default=["dev", "round1", "heldout"])
    parser.add_argument("--misses", action="store_true")
    parser.add_argument("--model", action="store_true", help="extract with the language model")
    options = parser.parse_args()
    settings = get_settings()
    extractor: Any = extract
    if options.model:
        from app.llm import paid_extractor

        extractor = paid_extractor(settings)
    for split in options.sets:
        documents = load(split)
        misses: list[str] = []
        parts = [("Extraction", extraction(documents, misses, extractor))]
        if not options.model:
            parts = [
                ("Parsing", parsing(split, settings, misses)),
                ("Redaction", redaction(documents, misses)),
                *parts,
            ]
        for title, rows in parts:
            print(f"\n{title}, {split} set ({len(documents)} resumes)\n")
            print("| Measure | Result |\n|---|---|")
            for name, value in rows:
                print(f"| {name} | {value} |")
        if options.misses:
            print("\nMisses:\n" + "\n".join(f"- {m}" for m in misses))


if __name__ == "__main__":
    main()
