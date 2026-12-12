"""Controlled masked reconstruction experiments and portable checkpoints."""

import copy
import json
import platform
import random
import sys
from importlib.metadata import version
from pathlib import Path

import numpy as np
import torch

from .baselines import fit_baselines
from .device import select_device
from .evaluate import metrics, predictions, save_csv
from .masking import sample_masks
from .model import MaskedTransformer


def run(config, x, records, meta):
    out = Path(config["output"])
    device = select_device(config["device"])
    (out / "run_config.json").write_text(json.dumps(config, indent=2))
    (out / "environment.json").write_text(
        json.dumps(
            {
                "python": sys.version,
                "platform": platform.platform(),
                "machine": platform.machine(),
                "device": str(device),
                "packages": {
                    name: version(name)
                    for name in ("torch", "numpy", "scikit-learn", "matplotlib")
                },
            },
            indent=2,
        )
    )
    torch.set_num_threads(2)
    eligible = np.isfinite(x).sum(axis=1) >= 2
    train = np.array([r["split"] == "train" for r in records]) & eligible
    validation = np.array([r["split"] == "validation" for r in records]) & eligible
    center = np.asarray(meta["center"])
    scale = np.asarray(meta["scale"])
    z = np.nan_to_num((x - center) / scale).astype(np.float32)
    known = np.isfinite(x)
    trees = fit_baselines(x[train])
    import pickle

    with (out / "baselines.pkl").open("wb") as f:
        pickle.dump(trees, f)
    experiments = []
    ensembles = {}
    for mode in config.get("masking_modes", ("uniform", "target_conditioned", "weighted")):
        ensemble = []
        for seed in config["seeds"]:
            random.seed(seed)
            np.random.seed(seed)
            torch.manual_seed(seed)
            rng = np.random.default_rng(seed)
            model = MaskedTransformer(x.shape[1], **config.get("architecture", {})).to(device)
            optimizer = torch.optim.AdamW(
                model.parameters(), lr=config["learning_rate"]
            )
            frequency = known[train].sum(axis=0)
            weights = np.ones(len(frequency))
            if mode == "weighted":
                weights = np.minimum(np.sqrt(frequency.max() / frequency), 3)
                weights /= weights.mean()
            weights = torch.tensor(weights, dtype=torch.float32, device=device)
            fixed = sample_masks(
                known[validation], np.random.default_rng(101), "uniform"
            )
            best = float("inf")
            state = None
            stale = 0
            history = []
            train_history = []
            contributions = np.zeros(x.shape[1])
            sampled = np.zeros(x.shape[1])
            for epoch in range(config["epochs"]):
                model.train()
                epoch_total, epoch_count = 0.0, 0
                indices = np.flatnonzero(train)
                rng.shuffle(indices)
                for start in range(0, len(indices), config["batch_size"]):
                    ids = indices[start : start + config["batch_size"]]
                    hidden = sample_masks(
                        known[ids],
                        rng,
                        "target_conditioned"
                        if mode == "target_conditioned"
                        else "uniform",
                        frequency,
                    )
                    a = torch.tensor(z[ids], device=device)
                    k = torch.tensor(known[ids], device=device)
                    h = torch.tensor(hidden, device=device)
                    optimizer.zero_grad()
                    p = model(a, k, h)
                    losses = (
                        torch.nn.functional.huber_loss(p, a, reduction="none") * weights
                    )
                    loss = losses[h].mean()
                    loss.backward()
                    torch.nn.utils.clip_grad_norm_(model.parameters(), 1)
                    optimizer.step()
                    n_hidden = int(h.sum())
                    epoch_total += float(loss.detach().cpu()) * n_hidden
                    epoch_count += n_hidden
                    sampled += hidden.sum(axis=0)
                    contributions += (losses.detach() * h).sum(axis=0).cpu().numpy()
                model.eval()
                with torch.no_grad():
                    a = torch.tensor(z[validation], device=device)
                    k = torch.tensor(known[validation], device=device)
                    h = torch.tensor(fixed, device=device)
                    p = model(a, k, h)
                    score = float(torch.nn.functional.huber_loss(p[h], a[h]).cpu())
                history.append(score)
                train_history.append(epoch_total / epoch_count)
                if score < best - 1e-5:
                    best = score
                    state = copy.deepcopy(model.state_dict())
                    stale = 0
                else:
                    stale += 1
                if stale >= config["patience"]:
                    break
            model.load_state_dict(state)
            model.eval()
            path = out / f"{mode}_{seed}.pt"
            torch.save({k: v.cpu() for k, v in state.items()}, path)
            ensemble.append(model)
            experiments.append(
                {
                    "mode": mode,
                    "seed": seed,
                    "epochs": len(history),
                    "best_validation_huber": best,
                    "validation_history": history,
                    "training_history": train_history,
                    "masked_target_counts": sampled.tolist(),
                    "target_loss_sums": contributions.tolist(),
                }
            )
        ensembles[mode] = ensemble
    comparisons = {}
    for mode, models in ensembles.items():
        rows = predictions(x, records, meta, "validation", models, device)
        comparisons[mode] = float(
            np.mean(
                [
                    r["mae"] / scale[meta["targets"].index(r["target"])]
                    for r in metrics(rows, 0)
                    if r["model"] == "transformer" and r["stratum"] == "all"
                ]
            )
        )
    selected = min(comparisons, key=comparisons.get)
    val = predictions(
        x, records, meta, "validation", ensembles[selected], device, trees
    )
    test = predictions(x, records, meta, "test", ensembles[selected], device, trees)
    # One residual per validation record/target: all available context, first realization.
    intervals = {}
    for name in meta["targets"]:
        v = [
            r
            for r in val
            if r["target"] == name
            and r["model"] == "transformer"
            and r["realization"] == 0
        ]
        by = {}
        for r in v:
            if (
                r["record_id"] not in by
                or r["conditioning_count"] > by[r["record_id"]]["conditioning_count"]
            ):
                by[r["record_id"]] = r
        intervals[name] = {
            "absolute_residual_q90": float(
                np.quantile(
                    [abs(r["truth"] - r["prediction"]) for r in by.values()], 0.9
                )
            ),
            "records": len(by),
            "groups": len({r["group_id"] for r in by.values()}),
        }
    coverage = {}
    for name in meta["targets"]:
        a = [r for r in test if r["target"] == name and r["model"] == "transformer"]
        q = intervals[name]["absolute_residual_q90"]
        coverage[name] = float(
            np.mean([abs(r["truth"] - r["prediction"]) <= q for r in a])
        )
    report = {
        "test_interval90_coverage": coverage,
        "selected_mode": selected,
        "validation_macro_normalized_mae": comparisons,
        "device": str(device),
        "torch": torch.__version__,
        "experiments": experiments,
        "intervals": intervals,
        "test_metrics": metrics(test, config["bootstrap_samples"]),
    }
    (out / "training_report.json").write_text(json.dumps(report, indent=2))
    save_csv(out / "test_predictions.csv", test)
    save_csv(out / "validation_predictions.csv", val)
    return report
