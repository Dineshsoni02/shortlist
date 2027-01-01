"""Compare ranking methods on the labelled test set.

    make evaluate                       the tables of both test sets, written to evals/results/
    RANKING_SET=human in .env           the same on labels given by people

Everything is read from the repository and var/models, nothing is random without a fixed seed,
and no method sees a label."""

import argparse
import json
import math
import os
import platform
import re
import sys
import time
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import torch

from app.ranking.engine import load
from app.ranking.model import BiEncoder, Scorer
from app.ranking.passages import Passage
from app.ranking.score import Cuts, total
from ml.data import RankingSet, load_set, read_resume
from ml.metrics import METRICS, bootstrap, ndcg, verdict, weighted_kappa

ROOT = Path(__file__).resolve().parents[1]
MODELS = ROOT / "var/models"
RESULTS = ROOT / "evals/results"
# One score per (requirement, passage), for one job and one resume.
PairScores = list[list[float]]
Method = Callable[[list[str], list[str]], PairScores]
Numbers = dict[str, dict[str, list[float]]]  # method, measure, one value per job

PRETRAINED = ROOT / "ml/models/pretrained/config.json"
SETS = ("provisional", "harder")
BASELINE = "Pretrained cross-encoder, scores 0 to 1"


@dataclass
class Row:
    name: str
    metrics: dict[str, list[float]]  # per job
    resume_ms: float | None  # one resume against the six requirements of one job
    pairs: dict[tuple[str, str, str], float]  # best score per job, resume, requirement


class Bm25:
    """Okapi BM25 with the usual constants. Word statistics come from all passages in the set."""

    def __init__(self, passages: list[str]) -> None:
        self.found = Counter(w for p in passages for w in set(self.words(p)))
        self.n = len(passages)
        self.average = sum(len(self.words(p)) for p in passages) / self.n

    @staticmethod
    def words(text: str) -> list[str]:
        return re.findall(r"[a-z0-9+#]+", text.lower())

    def __call__(self, asks: list[str], parts: list[str]) -> PairScores:
        out = []
        counted = [(Counter(self.words(p)), len(self.words(p))) for p in parts]
        for ask in asks:
            row = []
            for counts, length in counted:
                score = 0.0
                for word in set(self.words(ask)):
                    n = self.found[word]
                    rarity = math.log(1 + (self.n - n + 0.5) / (n + 0.5))
                    tf = counts[word]
                    score += rarity * tf * 2.5 / (tf + 1.5 * (0.25 + 0.75 * length / self.average))
                row.append(score)
            out.append(row)
        return out


def bi_encoder(model: BiEncoder) -> Method:
    def run(asks: list[str], parts: list[str]) -> PairScores:
        found: PairScores = (model.embed(asks) @ model.embed(parts).T).tolist()
        return found

    return run


def cross_encoder(scorer: Scorer) -> Method:
    def run(asks: list[str], parts: list[str]) -> PairScores:
        flat = scorer.raw([(a, p) for a in asks for p in parts])
        return [flat[i : i + len(parts)] for i in range(0, len(flat), len(parts))]

    return run


def squashed(raw: Method) -> Method:
    """The same scores between 0 and 1 and rounded, as the product uses them."""

    def run(asks: list[str], parts: list[str]) -> PairScores:
        return [
            [round(x, 4) for x in torch.sigmoid(torch.tensor(row)).tolist()]
            for row in raw(asks, parts)
        ]

    return run


def remembered(method: Method) -> Method:
    """So that two rows about one model run it once."""
    seen: dict[tuple[str, ...], PairScores] = {}

    def run(asks: list[str], parts: list[str]) -> PairScores:
        key = (*asks, "", *parts)
        if key not in seen:
            seen[key] = method(asks, parts)
        return seen[key]

    return run


def measure(name: str, method: Method, test: RankingSet, parts: dict[str, list[Passage]]) -> Row:
    metrics: dict[str, list[float]] = defaultdict(list)
    best: dict[tuple[str, str, str], float] = {}
    started = time.perf_counter()
    for job in test.jobs:
        totals = {}
        for resume in job.resumes:
            found = method([r.text for r in job.requirements], [p.text for p in parts[resume]])
            top = {r.id: max(row) for r, row in zip(job.requirements, found, strict=True)}
            best |= {(job.id, resume, rid): s for rid, s in top.items()}
            totals[resume] = total(job.requirements, top)
        # Equal scores are ordered by resume number, which was given out at random.
        order = sorted(job.resumes, key=lambda r: (-totals[r], r))
        ranked = [test.grades[job.id][r]["overall"] for r in order]
        for metric, measure_one in METRICS.items():
            metrics[metric].append(measure_one(ranked))
    pairs = sum(len(j.resumes) for j in test.jobs)
    return Row(name, metrics, 1000 * (time.perf_counter() - started) / pairs, best)


def chance(test: RankingSet, draws: int = 2000) -> Row:
    """What a random order scores on average. Few resumes per job make this high."""
    import random

    rng = random.Random(0)
    metrics: dict[str, list[float]] = defaultdict(list)
    for job in test.jobs:
        grades = [test.grades[job.id][r]["overall"] for r in job.resumes]
        sums: Counter[str] = Counter()
        for _ in range(draws):
            rng.shuffle(grades)
            for metric, measure_one in METRICS.items():
                sums[metric] += measure_one(grades)  # type: ignore[assignment]
        for metric in METRICS:
            metrics[metric].append(sums[metric] / draws)
    return Row("Random order", metrics, None, {})


def llm_row(test: RankingSet) -> Row | None:
    """Filled in by `make evaluate-llm`, which costs money. Absent means NOT MEASURED."""
    file = RESULTS / f"llm-ranker-{test.name}.json"
    if not file.exists():
        return None
    saved = json.loads(file.read_text())
    metrics: dict[str, list[float]] = defaultdict(list)
    for job in test.jobs:
        scores = saved["scores"][job.id]
        ranked = [
            test.grades[job.id][r]["overall"]
            for r in sorted(job.resumes, key=lambda r: (-scores[r], r))
        ]
        for metric, measure_one in METRICS.items():
            metrics[metric].append(measure_one(ranked))
    row = Row(f"Large LLM ({saved['model']})", metrics, saved["ms_per_resume"], {})
    row.name += f", ${saved['usd_per_100']:.2f} per 100"
    return row


def per_requirement(row: Row, test: RankingSet) -> list[float]:
    """Per job: how well one requirement orders the resumes, averaged over its requirements."""
    out = []
    for job in test.jobs:
        values = []
        for ask in job.requirements:
            order = sorted(job.resumes, key=lambda r: (-row.pairs[job.id, r, ask.id], r))
            graded = [test.grades[job.id][r][ask.id] for r in order]
            if any(graded):
                values.append(ndcg(graded))
        out.append(sum(values) / len(values))
    return out


def shown_as_found(row: Row, cuts: Cuts, test: RankingSet) -> tuple[list[bool], list[bool]]:
    """For requirements graded met and graded absent: does the product say it found text?"""
    shown_as: dict[int, list[bool]] = {0: [], 3: []}
    for job in test.jobs:
        for resume in job.resumes:
            for ask in job.requirements:
                grade = test.grades[job.id][resume][ask.id]
                if grade in shown_as:
                    score = row.pairs[job.id, resume, ask.id]
                    shown_as[grade].append(cuts.found(score))
    return shown_as[3], shown_as[0]


def bands(row: Row, cuts: Cuts, test: RankingSet) -> str:
    met, absent = shown_as_found(row, cuts, test)
    return (
        f"| {row.name} | {sum(met)}/{len(met)} ({100 * sum(met) / len(met):.0f}%) "
        f"| {sum(absent)}/{len(absent)} ({100 * sum(absent) / len(absent):.0f}%) |"
    )


def agreement(test: RankingSet) -> list[str]:
    if not test.second:
        return ["There is no second labeller yet, so agreement is NOT MEASURED."]
    out = []
    for part in ("requirements", "overall"):
        a, b = [], []
        for job, rows in test.second.items():
            for resume, grades in rows.items():
                for key, grade in grades.items():
                    if (key == "overall") == (part == "overall"):
                        a.append(test.grades[job][resume][key])
                        b.append(grade)
        same = sum(x == y for x, y in zip(a, b, strict=True))
        out.append(
            f"- {part}: weighted kappa {weighted_kappa(a, b):.2f}, same grade in {same} of "
            f"{len(a)}, two or more grades apart in "
            f"{sum(abs(x - y) > 1 for x, y in zip(a, b, strict=True))}"
        )
    return out


def shown(values: list[float]) -> str:
    low, high = bootstrap(values)
    return f"{sum(values) / len(values):.3f} [{low:.3f}, {high:.3f}]"


def latency(scorer: Scorer, test: RankingSet, parts: dict[str, list[Passage]]) -> list[str]:
    """One job's six requirements against 1 and 100 resumes, scored as the worker does."""
    method = squashed(cross_encoder(scorer))
    job = test.jobs[0]
    asks = [r.text for r in job.requirements]
    resumes = [[p.text for p in parts[r]] for r in test.texts]
    hundred = (resumes * 2)[:100]
    method(asks, hundred[0])  # warm up
    single = []
    for one in hundred[:30]:
        started = time.perf_counter()
        method(asks, one)
        single.append(1000 * (time.perf_counter() - started))
    started = time.perf_counter()
    cpu = time.process_time()
    for one in hundred:
        method(asks, one)
    wall, cpu = time.perf_counter() - started, time.process_time() - cpu
    single.sort()
    return [
        f"- one resume: median {single[15]:.0f} ms, slowest of 30 {single[-1]:.0f} ms",
        f"- 100 resumes, one after another: {wall:.1f} s, {cpu:.1f} CPU seconds",
        f"- {sum(len(r) for r in hundred) * len(asks)} pairs; {platform.machine()} CPU, "
        f"{torch.get_num_threads()} threads, no GPU",
    ]


def models() -> list[tuple[str, Path]]:
    """The two fine-tuned models. The last one is compared with every other method."""
    return [
        ("Fine-tuned, first attempt", ROOT / "ml/models/tuned/config.json"),
        ("Fine-tuned, second attempt", ROOT / "ml/models/tuned-2/config.json"),
    ]


def untrained(plain: Scorer, parts: dict[str, list[Passage]]) -> list[tuple[str, Method]]:
    everything = [p.text for found in parts.values() for p in found]
    raw = remembered(cross_encoder(plain))
    return [
        ("BM25 keywords", Bm25(everything)),
        ("Bi-encoder, not trained by us", bi_encoder(BiEncoder(MODELS / "bi-encoder"))),
        (BASELINE, squashed(raw)),
        ("Pretrained cross-encoder, raw scores", raw),
    ]


def trained() -> list[tuple[str, Method]]:
    return [(name, squashed(cross_encoder(load(MODELS, config)))) for name, config in models()]


def numbers_of(rows: list[Row]) -> Numbers:
    return {r.name: {m: [round(v, 6) for v in r.metrics[m]] for m in METRICS} for r in rows}


def report(
    test: RankingSet, *, timing: bool, methods: list[tuple[str, Method]] | None = None
) -> tuple[str, Numbers]:
    """`methods` replaces the real models, to test how the page is put together."""
    plain = load(MODELS, PRETRAINED)
    parts = {name: read_resume(text, plain.pairs.count) for name, text in test.texts.items()}
    methods = methods or [*untrained(plain, parts), *trained()]
    rows = [chance(test), *(measure(name, m, test, parts) for name, m in methods)]
    by_name = {r.name: r for r in rows}
    by_name["Pretrained cross-encoder, raw scores"].resume_ms = by_name[BASELINE].resume_ms
    large = llm_row(test)

    status = test.about["status"]
    out = [
        f"# Ranking results, {test.name} set",
        "",
        f"**{status}**",
        "",
        *([test.about["note"], ""] if "note" in test.about else []),
        f"{len(test.jobs)} jobs, {sum(len(j.resumes) for j in test.jobs)} pairs of job and resume. "
        "Mean over jobs, with a bootstrap 95% interval over jobs.",
        "Made by `make evaluate`.",
        "",
        "| Method | nDCG@10 | MRR | Recall@10 |" + (" ms per resume |" if timing else ""),
        "|---|---|---|---|" + ("---|" if timing else ""),
    ]
    for row in [*rows, *([large] if large else [])]:
        cells = [shown(row.metrics[m]) for m in METRICS]
        speed = f" {row.resume_ms:.0f} |" if row.resume_ms is not None else " |"
        out.append(f"| {row.name} | {' | '.join(cells)} |" + (speed if timing else ""))
    if not large:
        out.append(
            "| Large LLM as the ranker | NOT MEASURED | NOT MEASURED | NOT MEASURED |"
            + (" NOT MEASURED |" if timing else "")
        )
    out += ["", f"Label status of every row: {status}.", "", "## Comparisons", ""]
    base = next(r for r in rows if r.name == BASELINE)
    target = rows[-1]
    for row in rows[1:] + ([large] if large else []):
        if row is target:
            continue
        words = [
            f"{m}: {verdict(bootstrap(target.metrics[m]), bootstrap(row.metrics[m]))}"
            for m in METRICS
        ]
        paired = [
            x - y for x, y in zip(target.metrics["nDCG@10"], row.metrics["nDCG@10"], strict=True)
        ]
        out.append(
            f"- {target.name} against {row.name}: {'; '.join(words)}. "
            f"nDCG@10 difference job by job: {shown(paired)}"
        )
    for m in ("nDCG@10", "MRR"):
        paired = [x - y for x, y in zip(target.metrics[m], base.metrics[m], strict=True)]
        out.append(f"- Switch rule (docs/TRAINING-2.md), {m}, job by job: {shown(paired)}")
    out += [
        "",
        '"Better" is written only when the two intervals do not overlap. The difference job by job '
        "is a finer test on the same jobs; it is shown for information and changes no wording.",
        "",
        "## One requirement at a time (nDCG@10 of the resumes for that requirement)",
        "",
        "| Method | nDCG@10 |",
        "|---|---|",
        *(f"| {r.name} | {shown(per_requirement(r, test))} |" for r in rows if r.pairs),
        "",
        "## Is text found where it is, and only there?",
        "",
        "| Method | Met (grade 3) and shown as found | Absent (grade 0) but shown as found |",
        "|---|---|---|",
        *(
            bands(by_name[name], Cuts.load(config), test)
            for name, config in ((BASELINE, PRETRAINED), *models())
        ),
        "",
        "## By line of work (nDCG@10, 2 or 3 jobs each, so only a hint)",
        "",
    ]
    families = sorted({j.family for j in test.jobs})
    out += [f"| Method | {' | '.join(families)} |", "|---|" + "---|" * len(families)]
    for row in rows:
        cells = []
        for family in families:
            picked = [
                v
                for v, j in zip(row.metrics["nDCG@10"], test.jobs, strict=True)
                if j.family == family
            ]
            cells.append(f"{sum(picked) / len(picked):.3f}")
        out.append(f"| {row.name} | {' | '.join(cells)} |")
    out += ["", "## Agreement of the two labellers", "", f"{status}.", *agreement(test)]
    if timing:
        out += [
            "",
            f"## Speed on this machine, {BASELINE}",
            "",
            *latency(plain, test, parts),
        ]
        out += [
            "",
            "The local models have no price per use. The CPU seconds above, at your "
            "machine's price, are the cost per 100 resumes.",
        ]
    return "\n".join(out) + "\n", numbers_of(rows)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--set", default=os.environ.get("RANKING_SET"))
    parser.add_argument("--check", action="store_true", help="compare with the committed numbers")
    args = parser.parse_args()
    for name in [args.set] if args.set else SETS:
        one(load_set(name), args.check)


def one(test: RankingSet, check: bool) -> None:
    table, numbers = RESULTS / f"ranking-{test.name}.md", RESULTS / f"ranking-{test.name}.json"
    if check:
        _, fresh = report(test, timing=False)
        if wrong := differences(fresh, json.loads(numbers.read_text())):
            sys.exit("Not reproduced:\n" + "\n".join(wrong))
        return
    text, fresh = report(test, timing=True)
    table.write_text(text)
    numbers.write_text(json.dumps(fresh, indent=1) + "\n")
    print(text)


def differences(fresh: Numbers, saved: Numbers, tolerance: float = 0.001) -> list[str]:
    """Processors round differently, and a near tie can then swap two resumes. So the mean of
    each measure is compared, not every digit."""
    wrong = [f"{name}: only in one of the two" for name in fresh.keys() ^ saved.keys()]
    for name in fresh.keys() & saved.keys():
        for measure, values in fresh[name].items():
            a, b = (sum(v) / len(v) for v in (values, saved[name][measure]))
            if abs(a - b) > tolerance:
                wrong.append(f"{name}, {measure}: {a:.4f} now, {b:.4f} saved")
    return wrong


if __name__ == "__main__":
    main()
