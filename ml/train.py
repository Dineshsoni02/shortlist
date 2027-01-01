"""Fine-tune the cross-encoder on graded passages, in plain PyTorch.

    make train

The steps, in the order of this file:

1. `Groups`, a Dataset: one item is one requirement with its six graded passages.
2. `collate`: puts several groups into one padded batch for the DataLoader.
3. `loss_of`: what "wrong" means. Two parts, explained there.
4. `train`: the loop. AdamW with warm-up, gradient clipping, early stopping on validation,
   a checkpoint after every epoch so that a stopped run can go on.
5. `main`: trains the few settings below, keeps the one with the best *validation* loss,
   and writes only the changed layers.

The test set is never opened here. The settings were written down before the first run."""

import argparse
import json
import random
import sys
import time
from collections.abc import Callable, Iterator
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np
import torch
from safetensors.torch import save_file
from torch import Tensor
from torch.nn import functional
from torch.utils.data import DataLoader, Dataset

from app.ranking.engine import load
from app.ranking.model import CrossEncoder, Pairs, load_into, load_weights
from ml.data import Group, load_training
from ml.metrics import weighted_kappa

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "var/models/cross-encoder"
RUNS = ROOT / "var/runs"
OUT = ROOT / "ml/models/tuned"

Batch = tuple[tuple[Tensor, Tensor, Tensor], Tensor]


@dataclass(frozen=True)
class Config:
    layers: int  # how many of the 6 layers are trained, counted from the top
    lr: float = 3e-5
    seed: int = 0
    groups_per_batch: int = 8  # 8 requirements with 6 passages each: 48 pairs
    epochs: int = 15
    patience: int = 3  # stop after this many epochs without a better validation loss
    warmup: float = 0.1  # share of all steps in which the learning rate climbs from 0
    weight_decay: float = 0.01
    clip: float = 1.0
    dropout: float = 0.1

    @property
    def name(self) -> str:
        return f"layers{self.layers}-lr{self.lr:g}-seed{self.seed}"


# Everything that was tried. Few on purpose: each extra try is another chance to fit
# the 32 validation requirements by luck.
TRIED = [Config(layers=2), Config(layers=3), Config(layers=3, lr=1e-4)]


class Groups(Dataset[Group]):
    def __init__(self, groups: list[Group]) -> None:
        self.groups = groups

    def __len__(self) -> int:
        return len(self.groups)

    def __getitem__(self, index: int) -> Group:
        return self.groups[index]


def collate(pairs: Pairs) -> Any:
    """Six pairs per group, in one long batch. The grades keep the shape (groups, passages)."""

    def run(groups: list[Group]) -> Batch:
        flat: list[tuple[str, str | None]] = [(g.requirement, t) for g in groups for t in g.texts]
        return pairs.batch(flat), torch.tensor([g.grades for g in groups], dtype=torch.float)

    return run


def loss_of(scores: Tensor, grades: Tensor) -> Tensor:
    """`scores` and `grades` have the shape (groups, passages).

    Ranking part (RankNet): for every two passages of the same requirement with different
    grades, the better one should score higher. softplus(-(difference)) is near 0 when it does
    and grows with the mistake when it does not.

    Level part: the score, squeezed to 0..1, should be near grade / 3. Without it each
    requirement would have its own scale, and adding requirements up would make no sense."""
    score_gap = scores[:, :, None] - scores[:, None, :]
    better = (grades[:, :, None] > grades[:, None, :]).float()
    ranking = (functional.softplus(-score_gap) * better).sum() / better.sum().clamp(min=1)
    level = functional.binary_cross_entropy_with_logits(scores, grades / 3)
    return ranking + level


def learning_rate(step: int, steps: int, warmup: float) -> float:
    """A factor: climbs to 1, then falls in a straight line to 0."""
    climb = max(1, int(steps * warmup))
    return (step + 1) / climb if step < climb else max(0.0, (steps - step) / max(1, steps - climb))


def pick_device(wanted: str | None = None) -> torch.device:
    return torch.device(wanted or ("mps" if torch.backends.mps.is_available() else "cpu"))


def seed_everything(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)


def choose_trained(model: CrossEncoder, layers: int) -> list[str]:
    """Freeze the lower part. It knows English already, and 576 passages cannot teach it more."""
    total = len(model.bert.encoder.layer)
    top = tuple(f"bert.encoder.layer.{n}." for n in range(total - layers, total))
    names = []
    for name, weight in model.named_parameters():
        weight.requires_grad = name.startswith((*top, "bert.pooler.", "classifier."))
        if weight.requires_grad:
            names.append(name)
    return names


def loader(
    groups: list[Group], pairs: Pairs, config: Config, epoch: int | None
) -> DataLoader[Group]:
    """With an epoch: shuffled, in an order that depends only on the seed and the epoch."""
    order = torch.Generator().manual_seed(config.seed * 1000 + (epoch or 0))
    return DataLoader(
        Groups(groups),
        batch_size=config.groups_per_batch,
        shuffle=epoch is not None,
        generator=order,
        collate_fn=collate(pairs),
    )


def moved(batches: DataLoader[Group], device: torch.device) -> Iterator[Batch]:
    for (tokens, mask, types), grades in batches:
        yield (tokens.to(device), mask.to(device), types.to(device)), grades.to(device)


@torch.inference_mode()
def check(
    model: CrossEncoder, groups: list[Group], pairs: Pairs, config: Config, device: torch.device
) -> dict[str, float]:
    """Loss, share of passage pairs in the right order, and agreement with the grades."""
    model.eval()
    losses, right, compared = [], 0, 0
    given: list[int] = []
    guessed: list[int] = []
    for inputs, grades in moved(loader(groups, pairs, config, None), device):
        scores = model(*inputs).view(grades.shape)
        losses.append(loss_of(scores, grades).item() * len(grades))
        better = grades[:, :, None] > grades[:, None, :]
        right += int(((scores[:, :, None] > scores[:, None, :]) & better).sum())
        compared += int(better.sum())
        given += grades.int().flatten().tolist()
        guessed += (torch.sigmoid(scores) * 3).round().int().flatten().tolist()
    return {
        "loss": round(sum(losses) / len(groups), 4),
        "pairs_in_order": round(right / compared, 4),
        "kappa": round(weighted_kappa(given, guessed), 4),
    }


def train(
    model: CrossEncoder,
    pairs: Pairs,
    groups: list[Group],
    validation: list[Group],
    config: Config,
    device: torch.device,
    folder: Path | None = None,
    *,
    drawn: Callable[[int], list[Group]] | None = None,
    judge: Callable[[CrossEncoder], dict[str, float]] | None = None,
) -> dict[str, Any]:
    """Trains `model` in place and leaves it at its best epoch.

    The second attempt (train2.py) passes `drawn`, which gives the groups of one epoch, and
    `judge`, whose "value" decides the epoch. Without them the validation loss decides."""

    def measured() -> dict[str, float]:
        if judge:
            return judge(model)
        return check(model, validation, pairs, config, device)

    def value(entry: dict[str, Any]) -> float:
        return float(entry["value"] if judge else -entry["loss"])

    seed_everything(config.seed)
    trained = choose_trained(model, config.layers)
    model.to(device)
    weights = dict(model.named_parameters())
    # Weight decay pulls weights towards 0. Offsets and normalisation are left alone, as usual.
    plain = [n for n in trained if n.endswith("bias") or "LayerNorm" in n]
    groups_of_weights: list[dict[str, Any]] = [
        {"params": [weights[n] for n in trained if n not in plain]},
        {"params": [weights[n] for n in plain], "weight_decay": 0.0},
    ]
    optimiser = torch.optim.AdamW(
        groups_of_weights,
        lr=config.lr,
        weight_decay=config.weight_decay,
    )
    per_epoch = len(loader(groups, pairs, config, 0))
    steps = config.epochs * per_epoch
    schedule = torch.optim.lr_scheduler.LambdaLR(
        optimiser, lambda step: learning_rate(step, steps, config.warmup)
    )

    def snapshot() -> dict[str, Tensor]:
        return {n: weights[n].detach().cpu().clone() for n in trained}

    log: list[dict[str, Any]] = [{"epoch": 0, "train_loss": None, **measured()}]
    best, best_epoch, seconds, first = snapshot(), 0, 0.0, 1
    checkpoint = folder / "checkpoint.pt" if folder else None
    if checkpoint and checkpoint.exists():
        # Our own file, just written by this script. Even so, only plain numbers are read.
        saved = torch.load(checkpoint, weights_only=True)
        load_into(model, saved["weights"], partial=True)
        optimiser.load_state_dict(saved["optimiser"])
        schedule.load_state_dict(saved["schedule"])
        log, best, best_epoch = saved["log"], saved["best"], saved["best_epoch"]
        seconds, first = saved["seconds"], saved["epoch"] + 1
        print(f"  going on after epoch {first - 1}")

    for epoch in range(first, config.epochs + 1):
        if epoch - 1 - best_epoch >= config.patience:
            break
        started = time.perf_counter()
        torch.manual_seed(config.seed * 1000 + epoch)  # so a resumed run drops the same words
        model.train()
        losses = []
        now_groups = drawn(epoch) if drawn else groups
        for inputs, grades in moved(loader(now_groups, pairs, config, epoch), device):
            optimiser.zero_grad()
            loss = loss_of(model(*inputs).view(grades.shape), grades)
            loss.backward()  # type: ignore[no-untyped-call]
            # One odd batch must not throw the weights far off.
            torch.nn.utils.clip_grad_norm_([weights[n] for n in trained], config.clip)
            optimiser.step()
            schedule.step()
            losses.append(loss.item())
        now = measured()
        seconds += time.perf_counter() - started
        log.append({"epoch": epoch, "train_loss": round(sum(losses) / len(losses), 4), **now})
        print(f"  {log[-1]}", flush=True)
        if value(now) > value(log[best_epoch]):
            best, best_epoch = snapshot(), epoch
        if checkpoint:
            checkpoint.parent.mkdir(parents=True, exist_ok=True)
            part = checkpoint.with_suffix(".part")
            torch.save(
                {
                    "epoch": epoch,
                    "weights": snapshot(),
                    "optimiser": optimiser.state_dict(),
                    "schedule": schedule.state_dict(),
                    "log": log,
                    "best": best,
                    "best_epoch": best_epoch,
                    "seconds": seconds,
                },
                part,
            )
            part.rename(checkpoint)
    load_into(model, best, partial=True)
    return {
        "config": asdict(config),
        "device": device.type,
        "seconds": round(seconds, 1),
        "best_epoch": best_epoch,
        "validation": log[best_epoch],
        "before": log[0],
        "log": log,
    }


def fresh(config: Config) -> CrossEncoder:
    model = CrossEncoder(dropout=config.dropout)
    load_into(model, load_weights(BASE / "model.safetensors"))
    return model


def cuts(scores: list[float], grades: list[int]) -> dict[str, float]:
    """Where the bands weak, partial and strong begin: each limit is the one that best splits
    "at least this grade" from the rest on the validation passages."""
    chosen: list[float] = []
    for grade in (1, 2, 3):
        above = [g >= grade for g in grades]
        steps = [round(n / 100, 2) for n in range(1, 100)]
        chosen.append(
            max(
                (s for s in steps if not chosen or s > chosen[-1]),
                key=lambda c: (sum((x >= c) == a for x, a in zip(scores, above, strict=True)), -c),
            )
        )
    return dict(zip(("weak", "partial", "strong"), chosen, strict=True))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--device", help="cpu or mps; the default is mps when there is one")
    parser.add_argument("--bands", action="store_true", help="only set the bands again")
    args = parser.parse_args()
    device = pick_device(args.device)
    groups, validation = load_training()
    if args.bands:
        set_bands(validation)
        return
    pairs = Pairs(BASE / "tokenizer.json")
    print(f"{len(groups)} requirements to train on, {len(validation)} to validate, on {device}")
    results = []
    for config in TRIED:
        print(config.name)
        model = fresh(config)
        found = train(model, pairs, groups, validation, config, device, RUNS / config.name)
        results.append((found, model.cpu()))
    found, model = min(results, key=lambda r: r[0]["validation"]["loss"])
    save(found, model, [r[0] for r in results])
    set_bands(validation)


def save(found: dict[str, Any], model: CrossEncoder, tried: list[dict[str, Any]]) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    weights = dict(model.named_parameters())
    # Half precision: half the size. The scores hardly move, and what ships is what is measured.
    save_file(
        {
            name: weights[name].detach().half().contiguous()
            for name in choose_trained(model, found["config"]["layers"])
        },
        OUT / "changed.safetensors",
    )
    about = {"version": "shortlist-tuned-1", "weights": "changed.safetensors"}
    (OUT / "config.json").write_text(json.dumps(about))
    (OUT / "training.json").write_text(
        json.dumps({"kept": found["config"], "tried": tried}, indent=1) + "\n"
    )
    print(f"kept {Config(**found['config']).name}, validation {found['validation']}")


def set_bands(validation: list[Group]) -> None:
    """Scored exactly as the product scores. The pretrained model has no fitted bands: on these
    passages its scores do not follow the grades, so no limits would mean anything."""
    file = OUT / "config.json"
    scorer = load(BASE.parent, file)
    scores = scorer.score([(g.requirement, t) for g in validation for t in g.texts])
    limits = cuts(scores, [grade for g in validation for grade in g.grades])
    about = json.loads(file.read_text()) | {"cuts": limits}
    file.write_text(json.dumps(about, indent=2) + "\n")
    print("bands", limits)


if __name__ == "__main__":
    main()
