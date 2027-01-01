"""The training loop on a tiny model, and the files it leaves behind."""

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
import torch
from ml.data import Group, load_training
from ml.train import Config, check, choose_trained, cuts, learning_rate, loss_of, train

from app.config import get_settings
from app.ranking.engine import load
from app.ranking.model import MAX_TOKENS, CrossEncoder, Encoder, Pairs, load_weights
from conftest import BACKEND

TUNED = BACKEND.parent / "ml/models/tuned"
CPU = torch.device("cpu")


def tiny() -> CrossEncoder:
    torch.manual_seed(5)
    return CrossEncoder(Encoder(width=24, layers=2, inner=48, dropout=0.1), width=24)


def groups() -> list[Group]:
    good, bad = "ran the payroll for the staff", "painted walls and fences"
    return [Group(f"j{n}", "t", "payroll", (good, bad, good, bad), (3, 0, 3, 0)) for n in range(8)]


CONFIG = Config(layers=2, lr=1e-2, epochs=6, groups_per_batch=4)


def run(folder: Path | None = None, config: Config = CONFIG) -> tuple[CrossEncoder, dict[str, Any]]:
    model = tiny()
    pairs = Pairs(get_settings().models_dir / "cross-encoder/tokenizer.json")
    return model, train(model, pairs, groups(), groups()[:4], config, CPU, folder)


def test_S_ML_02_loss_falls_and_the_same_seed_gives_the_same_run() -> None:
    first_model, first = run()
    again_model, again = run()
    assert first["log"][-1]["train_loss"] < 0.7 * first["log"][1]["train_loss"]
    assert first["validation"]["loss"] < first["before"]["loss"]
    assert first["log"] == again["log"]
    for a, b in zip(first_model.parameters(), again_model.parameters(), strict=True):
        assert torch.equal(a, b)
    _, other = run(config=replace(CONFIG, seed=1))
    assert other["log"][1:] != first["log"][1:]


def test_a_stopped_run_goes_on_to_the_same_result(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    whole_model, whole = run()
    import ml.train as loop

    real, calls = loop.check, []

    def stops(*args: Any) -> dict[str, float]:
        calls.append(1)
        if len(calls) == 4:
            raise KeyboardInterrupt
        return real(*args)

    monkeypatch.setattr(loop, "check", stops)
    with pytest.raises(KeyboardInterrupt):
        run(tmp_path)
    monkeypatch.undo()
    model, resumed = run(tmp_path)
    assert resumed["log"] == whole["log"]
    for a, b in zip(model.parameters(), whole_model.parameters(), strict=True):
        assert torch.equal(a, b)


def test_the_loss_prefers_the_right_order_and_the_right_level() -> None:
    grades = torch.tensor([[3.0, 0.0]])
    right, wrong = torch.tensor([[2.0, -2.0]]), torch.tensor([[-2.0, 2.0]])
    shifted = right + 5
    assert loss_of(right, grades) < loss_of(shifted, grades) < loss_of(wrong, grades)
    # By hand for equal scores: softplus(0) + bce(0) = 2 ln 2.
    assert loss_of(torch.zeros(1, 2), grades).item() == pytest.approx(1.386294, abs=1e-5)


def test_the_learning_rate_warms_up_then_falls_to_zero() -> None:
    rates = [learning_rate(s, 100, 0.1) for s in range(101)]
    assert rates[0] == 0.1 and max(rates) == rates[9] == rates[10] == 1
    assert rates[100] == 0 and sorted(rates[10:], reverse=True) == rates[10:]


def test_only_the_chosen_layers_change() -> None:
    model = tiny()
    before = {n: p.detach().clone() for n, p in model.named_parameters()}
    names = choose_trained(model, 1)
    pairs = Pairs(get_settings().models_dir / "cross-encoder/tokenizer.json")
    train(model, pairs, groups(), groups(), Config(layers=1, lr=3e-3, epochs=1), CPU)
    changed = {n for n, p in model.named_parameters() if not torch.equal(p, before[n])}
    assert changed and changed <= set(names)
    assert not any(n.startswith(("bert.embeddings", "bert.encoder.layer.0.")) for n in changed)


def test_bands_split_the_grades() -> None:
    scores = [0.05, 0.1, 0.3, 0.35, 0.6, 0.65, 0.9, 0.95]
    found = cuts(scores, [0, 0, 1, 1, 2, 2, 3, 3])
    assert 0.1 < found["weak"] <= 0.3 < 0.35 < found["partial"] <= 0.6
    assert 0.65 < found["strong"] <= 0.9


def test_every_training_pair_fits_the_model() -> None:
    pairs = Pairs(get_settings().models_dir / "cross-encoder/tokenizer.json")
    for side in load_training():
        for group in side:
            tokens, _, _ = pairs.batch([(group.requirement, t) for t in group.texts])
            assert tokens.shape[1] <= MAX_TOKENS


def test_the_trained_file_is_safe_small_and_belongs_to_the_base_model() -> None:
    about = json.loads((TUNED / "config.json").read_text())
    log = json.loads((TUNED / "training.json").read_text())
    weights = load_weights(TUNED / about["weights"])
    layers = log["kept"]["layers"]
    allowed = tuple(f"bert.encoder.layer.{n}." for n in range(6 - layers, 6))
    assert all(n.startswith((*allowed, "bert.pooler.", "classifier.")) for n in weights)
    kept = [t for t in log["tried"] if t["config"] == log["kept"]]
    assert kept[0]["validation"]["loss"] == min(t["validation"]["loss"] for t in log["tried"])
    scorer = load(get_settings().models_dir, TUNED / "config.json")
    _, validation = load_training()
    # The saved half-precision weights still give the validation result of the training log.
    found = check(scorer.model, validation, scorer.pairs, Config(**log["kept"]), CPU)
    assert found["pairs_in_order"] == pytest.approx(
        kept[0]["validation"]["pairs_in_order"], abs=0.01
    )
