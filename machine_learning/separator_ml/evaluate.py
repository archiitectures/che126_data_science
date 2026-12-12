"""Fixed held-out masks, physical-unit metrics and group bootstrap intervals."""

import csv
from collections import defaultdict
from pathlib import Path

import numpy as np
import torch
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from threadpoolctl import threadpool_limits

from .baselines import features


def scenarios(x, records, split, seed=101):
    rng = np.random.default_rng(seed)
    for i, row in enumerate(x):
        if records[i]["split"] != split:
            continue
        available = np.flatnonzero(np.isfinite(row))
        for j in available:
            others = available[available != j]
            for count in sorted({1, 2, len(others)}):
                if count < 1 or count > len(others):
                    continue
                for realization in range(3):
                    context = rng.choice(others, count, replace=False)
                    yield i, j, context, realization


def predictions(x, records, meta, split, models, device, trees=None):
    rows = []
    center = np.asarray(meta["center"])
    scale = np.asarray(meta["scale"])
    cases = list(scenarios(x, records, split))
    for start in range(0, len(cases), 256):
        batch = cases[start : start + 256]
        values = np.full((len(batch), x.shape[1]), np.nan, dtype=np.float32)
        for k, (i, j, c, r) in enumerate(batch):
            values[k, c] = x[i, c]
        known = np.isfinite(values)
        z = np.nan_to_num((values - center) / scale).astype(np.float32)
        # Only the evaluated target is queried; other unavailable cells retain
        # the natural-missing state used during training.
        query = np.zeros_like(known)
        for k, (_, j, _, _) in enumerate(batch):
            query[k, j] = True
        with torch.no_grad():
            guesses = [
                m(
                    torch.tensor(z, device=device),
                    torch.tensor(known, device=device),
                    torch.tensor(query, device=device),
                )
                .cpu()
                .numpy()
                * scale
                + center
                for m in models
            ]
        mean = np.mean(guesses, axis=0) if guesses else np.zeros_like(values)
        sd = np.std(guesses, axis=0) if guesses else np.zeros_like(values)
        tree_guesses = {}
        if trees:
            with threadpool_limits(limits=1):
                for j in sorted({case[1] for case in batch}):
                    ids = [k for k, case in enumerate(batch) if case[1] == j]
                    p = trees[j].predict(features(values[ids], j))
                    tree_guesses.update(zip(ids, p))
        for k, (i, j, c, r) in enumerate(batch):
            base = {
                "record_id": records[i]["record_id"],
                "group_id": records[i]["group_id"],
                "target": meta["targets"][j],
                "truth": float(x[i, j]),
                "conditioning_count": len(c),
                "provenance": "+".join(
                    records[i]["cells"][meta["targets"][j]]["provenance"]
                ),
                "pattern": ",".join(meta["targets"][a] for a in c),
                "realization": r,
            }
            rows.append(
                dict(base, model="median", prediction=float(center[j]), seed_sd=0.0)
            )
            if trees:
                p = tree_guesses[k]
                rows.append(dict(base, model="tree", prediction=float(p), seed_sd=0.0))
            if guesses:
                rows.append(
                    dict(
                        base,
                        model="transformer",
                        prediction=float(mean[k, j]),
                        seed_sd=float(sd[k, j]),
                    )
                )
    return rows


def metrics(rows, bootstraps=500):
    buckets = defaultdict(list)
    for r in rows:
        for stratum in [
            "all",
            "inputs=" + str(r["conditioning_count"]),
            "temperature=" + r["provenance"],
        ]:
            buckets[(r["model"], r["target"], stratum)].append(r)
    result = []
    for (model, target, stratum), values in sorted(buckets.items()):
        y = np.array([r["truth"] for r in values])
        p = np.array([r["prediction"] for r in values])
        groups = sorted({r["group_id"] for r in values})
        rng = np.random.default_rng(201)
        samples = []
        if len(groups) >= 10:
            errors = {
                g: np.array(
                    [
                        abs(r["truth"] - r["prediction"])
                        for r in values
                        if r["group_id"] == g
                    ]
                )
                for g in groups
            }
            for _ in range(bootstraps):
                samples.append(
                    np.mean(
                        np.concatenate(
                            [
                                errors[g]
                                for g in rng.choice(groups, len(groups), replace=True)
                            ]
                        )
                    )
                )
        result.append(
            {
                "model": model,
                "target": target,
                "stratum": stratum,
                "mask_cases": len(values),
                "records": len({r["record_id"] for r in values}),
                "groups": len(groups),
                "mae": float(mean_absolute_error(y, p)),
                "rmse": float(np.sqrt(mean_squared_error(y, p))),
                "r2": float(r2_score(y, p)) if len(set(y)) > 1 else None,
                "mae_ci95": np.quantile(samples, [0.025, 0.975]).tolist()
                if samples
                else None,
                "reliable": len(groups) >= 10,
            }
        )
    return result


def save_csv(path, rows):
    if not rows:
        return
    with Path(path).open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
