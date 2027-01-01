"""The second and last training attempt. The plan, with its rules, is docs/TRAINING-2.md.

    make train2

It uses the loop of train.py and changes two things:

- each requirement also sees passages that have nothing to do with it (`Draw`);
- the epoch and the setting are chosen by ranking whole resumes (`Judge`), not short passages.

The test sets are never opened here."""

import json
import random
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import torch
from safetensors.torch import save_file

from app.ranking.engine import load
from app.ranking.model import CrossEncoder, Pairs, load_into
from app.ranking.score import total
from ml.data import Group, RankingSet, load_set, load_training, load_unrelated, read_resume
from ml.metrics import ndcg
from ml.train import BASE, ROOT, RUNS, Config, choose_trained, cuts, fresh, pick_device, train

OUT = ROOT / "ml/models/tuned-2"
UNRELATED_PER_EPOCH = 10
A = Config(layers=3, lr=3e-5, patience=4)
B = Config(layers=3, lr=1e-4, patience=4)


class Draw:
    """The groups of one epoch: the six graded passages and ten unrelated ones, graded 0."""

    def __init__(self, groups: list[Group], unrelated: dict[str, list[str]], seed: int) -> None:
        self.seed = seed
        numbers: dict[str, int] = {}
        self.groups = []
        for group in groups:
            n = numbers.get(group.job, 0)
            numbers[group.job] = n + 1
            self.groups.append((group, unrelated[f"{group.job}.{n}"]))

    def __call__(self, epoch: int) -> list[Group]:
        rng = random.Random(self.seed * 1000 + epoch)
        out = []
        for group, others in self.groups:
            extra = rng.sample(others, UNRELATED_PER_EPOCH)
            out.append(
                replace(
                    group,
                    texts=(*group.texts, *extra),
                    grades=(*group.grades, *([0] * len(extra))),
                )
            )
        return out


class Judge:
    """Ranks the whole resumes of the validation set, as the product does."""

    def __init__(self, test: RankingSet, pairs: Pairs, device: torch.device) -> None:
        self.test, self.pairs, self.device = test, pairs, device
        parts = {name: read_resume(text, pairs.count) for name, text in test.texts.items()}
        self.keys: list[tuple[str, str, str]] = []
        flat: list[tuple[str, str | None]] = []
        for job in test.jobs:
            for resume in job.resumes:
                for ask in job.requirements:
                    for part in parts[resume]:
                        self.keys.append((job.id, resume, ask.id))
                        flat.append((ask.text, part.text))
        self.coded = pairs.read(flat)
        self.order = sorted(range(len(flat)), key=lambda i: len(self.coded[i].ids))

    @torch.inference_mode()
    def best(self, model: CrossEncoder) -> dict[tuple[str, str, str], float]:
        """The best passage per job, resume and requirement, from 0 to 1."""
        model.eval()
        out: dict[tuple[str, str, str], float] = {}
        for at in range(0, len(self.order), 64):
            rows = self.order[at : at + 64]
            inputs = self.pairs.pad([self.coded[i] for i in rows], self.device)
            for i, score in zip(rows, torch.sigmoid(model(*inputs)).tolist(), strict=True):
                out[self.keys[i]] = max(out.get(self.keys[i], 0.0), round(score, 4))
        return out

    def __call__(self, model: CrossEncoder) -> dict[str, float]:
        best = self.best(model)
        whole, single = [], []
        absent = []
        for job in self.test.jobs:
            grades = self.test.grades[job.id]
            scores = {
                r: total(job.requirements, {a.id: best[job.id, r, a.id] for a in job.requirements})
                for r in job.resumes
            }
            order = sorted(job.resumes, key=lambda r: (-scores[r], r))
            whole.append(ndcg([grades[r]["overall"] for r in order]))
            for ask in job.requirements:
                mine = sorted(job.resumes, key=lambda r: (-best[job.id, r, ask.id], r))
                graded = [grades[r][ask.id] for r in mine]
                if any(graded):
                    single.append(ndcg(graded))
                absent += [best[job.id, r, ask.id] > 0.5 for r in mine if not grades[r][ask.id]]
        a, b = sum(whole) / len(whole), sum(single) / len(single)
        return {
            "value": round((a + b) / 2, 5),
            "ndcg_whole": round(a, 4),
            "ndcg_single": round(b, 4),
            "absent_above_half": round(sum(absent) / len(absent), 4),
        }


def halfway(model: CrossEncoder, layers: int) -> CrossEncoder:
    """The mean of the published weights and the trained ones."""
    start, mixed = fresh(Config(layers)), fresh(Config(layers))
    names = choose_trained(mixed, layers)
    first, second = dict(start.named_parameters()), dict(model.named_parameters())
    load_into(
        mixed,
        {n: (first[n].detach() + second[n].detach().cpu()) / 2 for n in names},
        partial=True,
    )
    return mixed


def main() -> None:
    device = pick_device()
    groups, short = load_training()
    everything, pairs = load_unrelated(), Pairs(BASE / "tokenizer.json")
    judge = Judge(load_set("validation"), pairs, device)
    tried: list[tuple[str, dict[str, Any], CrossEncoder]] = []
    runs = {}
    for name, config in (("A", A), ("B", B)):
        print(name, config.name, flush=True)
        model = fresh(config)
        runs[name] = train(
            model,
            pairs,
            groups,
            short,
            config,
            device,
            RUNS / f"second-{name}",
            drawn=Draw(groups, everything, config.seed),
            judge=judge,
        )
        tried.append((name, judge(model), model.cpu()))
    for name, source in (("C", 0), ("D", 1)):
        mixed = halfway(tried[source][2], A.layers)
        tried.append((name, judge(mixed.to(device)), mixed.cpu()))
    published = judge(fresh(A).to(device))
    print("published", published)
    for name, found, _ in tried:
        print(name, found)
    name, found, model = max(tried, key=lambda t: t[1]["value"])  # the first one on a tie
    print("kept", name)
    OUT.mkdir(parents=True, exist_ok=True)
    weights = dict(model.named_parameters())
    save_file(
        {n: weights[n].detach().half().contiguous() for n in choose_trained(model, A.layers)},
        OUT / "changed.safetensors",
    )
    about = {"version": "shortlist-tuned-2", "weights": "changed.safetensors"}
    (OUT / "config.json").write_text(json.dumps(about))
    record = {
        "kept": name,
        "published": published,
        "tried": {n: f for n, f, _ in tried},
        "runs": runs,
        "unrelated_per_epoch": UNRELATED_PER_EPOCH,
    }
    (OUT / "training.json").write_text(json.dumps(record, indent=1) + "\n")
    set_bands(judge, about)


def set_bands(judge: Judge, about: dict[str, Any]) -> None:
    """The limits that best split the grades of the whole-resume validation set."""
    model = load(BASE.parent, OUT / "config.json").model.to(judge.device)
    best = judge.best(model)
    grades = [judge.test.grades[job][resume][ask] for job, resume, ask in best]
    limits = cuts(list(best.values()), grades)
    (OUT / "config.json").write_text(json.dumps(about | {"cuts": limits}, indent=2) + "\n")
    print("bands", limits)


if __name__ == "__main__":
    main()
