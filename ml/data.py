"""Read the ranking test set and the training pairs."""

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from app.parsing.model import Line, Parsed
from app.pipeline import analyse
from app.ranking.passages import Passage, passages
from app.ranking.score import MUST, NICE, Requirement

RANKING = Path(__file__).resolve().parents[1] / "evals/data/ranking"
Grades = dict[str, dict[str, dict[str, int]]]  # job, resume, requirement or "overall"


@dataclass(frozen=True)
class Job:
    id: str
    family: str
    title: str
    requirements: list[Requirement]
    resumes: list[str]


@dataclass(frozen=True)
class RankingSet:
    name: str
    about: dict[str, str]
    jobs: list[Job]
    texts: dict[str, str]
    grades: Grades
    second: Grades


def grades(folder: Path) -> Grades:
    out: Grades = {}
    for file in sorted(folder.glob("*.json")):
        for job, rows in json.loads(file.read_text())["labels"].items():
            out.setdefault(job, {}).update(rows)
    return out


def load_set(name: str) -> RankingSet:
    """`provisional` or `human`: the same jobs and resumes, other labellers. Set RANKING_SET."""
    folder = RANKING / name
    about: dict[str, str] = json.loads((folder / "set.json").read_text())
    source = RANKING / about.get("jobs_from", name)
    texts = {f.stem: f.read_text() for f in sorted((source / "resumes").glob("*.txt"))}
    jobs = []
    for file in sorted((source / "jobs").glob("*.json")):
        raw = json.loads(file.read_text())
        asks = [
            Requirement(r["id"], r["text"], r["must"], MUST if r["must"] else NICE)
            for r in raw["requirements"]
        ]
        mine = [t for t in texts if t.rsplit("-", 1)[0] == raw["family"]]
        jobs.append(Job(raw["id"], raw["family"], raw["title"], asks, mine))
    found = RankingSet(
        name, about, jobs, texts, grades(folder / "labels"), grades(folder / "second")
    )
    missing = [
        f"{job.id}/{resume}"
        for job in jobs
        for resume in job.resumes
        if set(found.grades.get(job.id, {}).get(resume, {}))
        != {"overall", *(r.id for r in job.requirements)}
    ]
    if missing:
        raise SystemExit(
            f"The '{name}' set is not fully labelled: {len(missing)} of "
            f"{sum(len(j.resumes) for j in jobs)} pairs are missing, first {missing[0]}. "
            "See docs/LABELLING.md."
        )
    return found


def read_resume(text: str, count: Callable[[str], int]) -> list[Passage]:
    """Exactly what the product does: split into sections, hide personal details, cut."""
    lines, gap = [], False
    for raw in text.split("\n"):
        if raw.strip():
            lines.append(Line(text=raw.strip(), page=1, gap=gap))
        gap = not raw.strip()
    found = analyse(Parsed(lines=lines, pages=1), date(2027, 1, 1), None, "rules")
    return passages(
        found.blind.text,
        [(s.kind, s.start, s.end) for s in found.sections],
        [(i.start, i.end) for i in found.items if i.kind == "role"],
        count,
    )


@dataclass(frozen=True)
class Group:
    """One requirement with six graded passages."""

    job: str
    title: str
    requirement: str
    texts: tuple[str, ...]
    grades: tuple[int, ...]


# Whole jobs go to one side. Four from each writer, chosen by number before any training.
VALIDATION = {f"{writer}-{n:02d}" for writer in "ab" for n in (4, 8, 12, 16)}


def load_training() -> tuple[list[Group], list[Group]]:
    train: list[Group] = []
    validation: list[Group] = []
    for file in sorted((RANKING / "train").glob("*.jsonl")):
        for line in file.read_text().splitlines():
            row: dict[str, Any] = json.loads(line)
            group = Group(
                row["job"],
                row["title"],
                row["requirement"],
                tuple(p["text"] for p in row["passages"]),
                tuple(p["grade"] for p in row["passages"]),
            )
            (validation if group.job in VALIDATION else train).append(group)
    return train, validation
