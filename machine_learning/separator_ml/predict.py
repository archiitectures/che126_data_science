"""Inference on partial rows in canonical physical units."""

import json
from pathlib import Path

import numpy as np
import torch

from .device import select_device
from .model import MaskedTransformer


def predict(run_dir, observed, requested=None, device="auto"):
    root = Path(run_dir)
    meta = json.loads((root / "preprocessing.json").read_text())
    report = json.loads((root / "training_report.json").read_text())
    config_path = root / "run_config.json"
    config = json.loads(config_path.read_text()) if config_path.exists() else {}
    architecture = config.get("architecture", {})
    names = meta["targets"]
    center = np.array(meta["center"])
    scale = np.array(meta["scale"])
    if any(k not in names for k in observed):
        raise ValueError("Unknown target name; consult preprocessing.json")
    values = np.full((1, len(names)), np.nan, dtype=np.float32)
    for name, v in observed.items():
        if not np.isfinite(v):
            raise ValueError(
                "Observed values must be finite numbers in canonical units"
            )
        definition = next(t for t in meta["registry"] if t["name"] == name)
        if not definition["range"][0] <= v <= definition["range"][1]:
            raise ValueError(
                "Observed value outside target plausibility range: " + name
            )
        values[0, names.index(name)] = v
    requested = (
        requested if requested is not None else [n for n in names if n not in observed]
    )
    if any(n not in names for n in requested):
        raise ValueError("Requested unsupported target")
    dev = select_device(device)
    known = np.isfinite(values)
    z = np.nan_to_num((values - center) / scale).astype(np.float32)
    paths = [
        root / f"{e['mode']}_{e['seed']}.pt"
        for e in report["experiments"]
        if e["mode"] == report["selected_mode"]
    ]
    guesses = []
    queries = [names.index(n) for n in requested if n not in observed]
    for path in paths:
        m = MaskedTransformer(len(names), **architecture)
        m.load_state_dict(torch.load(path, map_location="cpu", weights_only=True))
        m.to(dev).eval()
        with torch.no_grad():
            p = center.copy()
            if queries:
                query = np.zeros((len(queries), len(names)), dtype=bool)
                query[np.arange(len(queries)), queries] = True
                batch = (
                    m(
                        torch.tensor(np.repeat(z, len(queries), axis=0), device=dev),
                        torch.tensor(
                            np.repeat(known, len(queries), axis=0), device=dev
                        ),
                        torch.tensor(query, device=dev),
                    )
                    .cpu()
                    .numpy()
                    * scale
                    + center
                )
                p[queries] = batch[np.arange(len(queries)), queries]
        guesses.append(p)
    if not guesses:
        raise ValueError("No checkpoints found")
    mean = np.mean(guesses, axis=0)
    sd = np.std(guesses, axis=0)
    output = []
    patterns = (
        json.loads((root / "observed_patterns.json").read_text())
        if (root / "observed_patterns.json").exists()
        else []
    )
    pattern = ",".join(sorted(observed))
    for name in requested:
        if name in observed:
            continue
        j = names.index(name)
        interval = report["intervals"][name]
        count = len(observed)
        value = float(mean[j]) if count else float(center[j])
        q = interval["absolute_residual_q90"]
        definition = next(t for t in meta["registry"] if t["name"] == name)
        output.append(
            {
                "target": name,
                "unit": definition["unit"],
                "value": value,
                "record_type": "predicted",
                "conditioning_count": count,
                "status": "unsupported_median_fallback"
                if not count
                else "limited_single_input"
                if count == 1
                else "model_prediction",
                "unseen_pattern": pattern not in patterns,
                "seed_sd": float(sd[j]) if count else None,
                "interval90": [value - q, value + q] if count else None,
                "validation_records": interval["records"],
                "validation_groups": interval["groups"],
                "unreliable_validation": interval["groups"] < 10,
                "interval_caveat": "Empirical validation residual interval; coverage under new sources or masks is not guaranteed",
            }
        )
    return {"observed": observed, "predictions": output}
