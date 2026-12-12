"""Per-property regression benchmarks on a frozen, source-grouped population."""

import argparse
import hashlib
import json
import pickle
import warnings
from pathlib import Path

import numpy as np
from sklearn.compose import TransformedTargetRegressor
from sklearn.exceptions import ConvergenceWarning
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Lasso, LinearRegression, Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVR
from threadpoolctl import threadpool_limits

from .audit import result_plots
from .baselines import features
from .evaluate import metrics, save_csv, scenarios
from .train import run as train_transformer


def estimator(family, parameters):
    """All imputation/scaling is fitted independently on this target's train rows."""
    model = {
        "MLR": lambda: LinearRegression(),
        "Lasso": lambda: Lasso(max_iter=50000, tol=1e-5, **parameters),
        "Ridge": lambda: Ridge(**parameters),
        "SVR": lambda: SVR(kernel="rbf", gamma="scale", **parameters),
    }[family]()
    return TransformedTargetRegressor(
        regressor=make_pipeline(
            SimpleImputer(strategy="median", keep_empty_features=True),
            StandardScaler(),
            model,
        ),
        transformer=StandardScaler(),
    )


def tasks(x, records, meta, split):
    cases = list(scenarios(x, records, split))
    values = np.full((len(cases), x.shape[1]), np.nan)
    rows = []
    for k, (i, j, context, realization) in enumerate(cases):
        values[k, context] = x[i, context]
        rows.append(
            {
                "record_id": records[i]["record_id"],
                "group_id": records[i]["group_id"],
                "target": meta["targets"][j],
                "truth": float(x[i, j]),
                "conditioning_count": len(context),
                "provenance": "+".join(
                    records[i]["cells"][meta["targets"][j]]["provenance"]
                ),
                "pattern": ",".join(meta["targets"][c] for c in context),
                "realization": realization,
            }
        )
    return cases, values, rows


def full_context(rows, x, records):
    """One all-available-context prediction per record/target, no repeated masks."""
    available = {
        r["record_id"]: int(np.isfinite(v).sum()) - 1 for r, v in zip(records, x)
    }
    return [
        r
        for r in rows
        if r["realization"] == 0
        and r["conditioning_count"] == available[r["record_id"]]
    ]


def select_columns(records, names, top, minimum):
    ranked = []
    for name in names:
        total = sum(name in r["cells"] for r in records)
        train = sum(
            r["split"] == "train"
            and name in r["cells"]
            and len(set(r["cells"]) & set(names)) >= 2
            for r in records
        )
        ranked.append(
            {"target": name, "records": total, "train_coobserved_records": train}
        )
    ranked.sort(
        key=lambda r: (-r["train_coobserved_records"], -r["records"], r["target"])
    )
    selected = [
        r["target"]
        for r in ranked
        if r["records"] >= minimum and r["train_coobserved_records"] >= 2
    ][:top]
    if len(selected) != top:
        raise ValueError(f"Only {len(selected)} eligible columns, requested {top}")
    return selected, [dict(r, selected=r["target"] in selected) for r in ranked]


def run(source, output, top=15, minimum=21):
    source, output = Path(source).resolve(), Path(output).resolve()
    if source == output:
        raise ValueError(
            "Use a separate benchmark output; preserve the source experiment"
        )
    output.mkdir(parents=True, exist_ok=True)
    source_meta = json.loads((source / "preprocessing.json").read_text())
    config = json.loads((source / "run_config.json").read_text())
    if (
        hashlib.sha256(Path(config["input"]).read_bytes()).hexdigest()
        != source_meta["input_sha256"]
    ):
        raise ValueError(
            "Experimental input changed since source population was frozen"
        )
    records = json.loads((source / "records.json").read_text())
    names, ranking = select_columns(records, source_meta["targets"], top, minimum)
    x = np.array(
        [[r["cells"].get(n, {}).get("value", np.nan) for n in names] for r in records],
        dtype=np.float32,
    )
    train = np.array([r["split"] == "train" for r in records])
    center = np.nanmedian(x[train], axis=0)
    scale = np.nanpercentile(x[train], 75, axis=0) - np.nanpercentile(
        x[train], 25, axis=0
    )
    scale = np.where(scale > 0, scale, np.nanstd(x[train], axis=0))
    if not np.all(np.isfinite(scale) & (scale > 0)):
        raise ValueError("Selected training feature is constant or unsupported")
    meta = dict(
        source_meta, targets=names, center=center.tolist(), scale=scale.tolist()
    )
    config.update(
        output=str(output),
        minimum_total_records=minimum,
        minimum_targets=top,
        frozen_source_population=str(source),
        selected_targets=names,
    )
    for filename, value in [
        ("records.json", records),
        ("preprocessing.json", meta),
        ("selection.json", ranking),
    ]:
        (output / filename).write_text(json.dumps(value, indent=2))
    save_csv(output / "property_ranking.csv", ranking)
    # Reuse the encoder/tree recipe on exactly these columns and original split assignments.
    audit = json.loads((source / "data_audit.json").read_text())
    audit.update(
        targets=names, multivariate_records=int((np.isfinite(x).sum(axis=1) >= 2).sum())
    )
    audit["protocol_scope"] = {
        n: scope for n, scope in audit.get("protocol_scope", {}).items() if n in names
    }
    (output / "data_audit.json").write_text(json.dumps(audit, indent=2))
    print(f"Training matching {top}-column transformer/tree reference", flush=True)
    reference = train_transformer(config, x, records, meta)
    result_plots(output, reference)
    grids = {
        "MLR": [{}],
        "Lasso": [{"alpha": a} for a in (0.001, 0.01, 0.1, 1.0)],
        "Ridge": [{"alpha": a} for a in (0.01, 0.1, 1.0, 10.0, 100.0)],
        "SVR": [
            {"C": c, "epsilon": e} for c in (0.1, 1.0, 10.0, 100.0) for e in (0.01, 0.1)
        ],
    }
    data = {s: tasks(x, records, meta, s) for s in ("validation", "test")}
    full_validation_keys = {
        (r["record_id"], r["target"], r["conditioning_count"], r["realization"])
        for r in full_context(data["validation"][2], x, records)
    }
    predictions = {s: [] for s in data}
    fitted, tuning, support, selected_parameters = {}, [], [], []
    for j, name in enumerate(names):
        valid = train & np.isfinite(x[:, j]) & (np.isfinite(x).sum(axis=1) >= 2)
        inputs = features(x[valid], j)
        indices = {
            s: [k for k, case in enumerate(data[s][0]) if case[1] == j] for s in data
        }
        full_ids = [
            k
            for k in indices["validation"]
            if tuple(
                data["validation"][2][k][f]
                for f in ("record_id", "target", "conditioning_count", "realization")
            )
            in full_validation_keys
        ]
        if valid.sum() < 2 or not full_ids or not indices["test"]:
            raise ValueError(
                f"Insufficient paired train/validation/test support for {name}"
            )
        support.append(
            {
                "target": name,
                "train_records": int(valid.sum()),
                "validation_records": len(full_ids),
                "test_records": len(
                    {data["test"][2][k]["record_id"] for k in indices["test"]}
                ),
            }
        )
        for family, options in grids.items():
            candidates = []
            for parameters in options:
                model = estimator(family, parameters)
                with (
                    warnings.catch_warnings(record=True) as caught,
                    threadpool_limits(limits=1),
                ):
                    warnings.simplefilter("always", ConvergenceWarning)
                    model.fit(inputs, x[valid, j])
                    guess = model.predict(features(data["validation"][1][full_ids], j))
                converged = not any(
                    issubclass(w.category, ConvergenceWarning) for w in caught
                )
                score = float(
                    np.mean(
                        np.abs(
                            guess
                            - [data["validation"][2][k]["truth"] for k in full_ids]
                        )
                    )
                )
                tuning.append(
                    {
                        "target": name,
                        "model": family,
                        "parameters": parameters,
                        "validation_mae": score,
                        "converged": converged,
                        "warnings": [str(w.message) for w in caught],
                    }
                )
                if converged and np.isfinite(score):
                    candidates.append((score, parameters, model))
            if not candidates:
                raise ValueError(f"No converged {family} fit for {name}")
            score, parameters, model = min(candidates, key=lambda q: q[0])
            fitted[name, family] = model
            selected_parameters.append(
                {
                    "target": name,
                    "model": family,
                    "parameters": json.dumps(parameters),
                    "validation_mae": score,
                }
            )
            for split in data:
                with threadpool_limits(limits=1):
                    guess = model.predict(features(data[split][1][indices[split]], j))
                predictions[split].extend(
                    dict(
                        data[split][2][k],
                        model=family,
                        prediction=float(p),
                        seed_sd=0.0,
                    )
                    for k, p in zip(indices[split], guess)
                )
            print(
                f"{name}: {family} validation MAE={score:.4g}, {parameters}", flush=True
            )
    with (output / "regressions.pkl").open("wb") as f:
        pickle.dump(fitted, f)
    (output / "tuning.json").write_text(
        json.dumps({"grids": grids, "candidates": tuning}, indent=2)
    )
    save_csv(output / "regression_support.csv", support)
    save_csv(output / "selected_parameters.csv", selected_parameters)
    # Reuse the exact saved reference tasks, preserving all seven model families.
    import csv

    combined = []
    for row in csv.DictReader((output / "test_predictions.csv").open()):
        for key in ("truth", "prediction", "seed_sd"):
            row[key] = float(row[key])
        for key in ("conditioning_count", "realization"):
            row[key] = int(row[key])
        combined.append(row)
    combined.extend(predictions["test"])
    primary = full_context(combined, x, records)
    save_csv(output / "all_models_test_predictions.csv", combined)
    save_csv(
        output / "regression_validation_predictions.csv", predictions["validation"]
    )
    save_csv(
        output / "full_context_metrics.csv",
        metrics(primary, config["bootstrap_samples"]),
    )
    save_csv(
        output / "all_mask_metrics.csv", metrics(combined, config["bootstrap_samples"])
    )
    table = []
    scores = {
        (r["target"], r["model"]): r
        for r in metrics(primary, 0)
        if r["stratum"] == "all"
    }
    for name in names:
        truth = [
            r["truth"] for r in primary if r["target"] == name and r["model"] == "MLR"
        ]
        row = {
            "target": name,
            "test_records": len(truth),
            "property_sd": float(np.std(truth, ddof=1)) if len(truth) > 1 else None,
        }
        row.update(
            {
                model + "_mae": scores[name, model]["mae"]
                for model in (
                    "MLR",
                    "Lasso",
                    "Ridge",
                    "SVR",
                    "tree",
                    "transformer",
                    "median",
                )
            }
        )
        table.append(row)
    save_csv(output / "comparison.csv", table)
    (output / "benchmark_config.json").write_text(
        json.dumps(
            {
                "source": str(source),
                "top": top,
                "minimum_records": minimum,
                "rank_by": "training coobserved record count",
                "selection_metric": "validation full-context MAE",
                "input_sha256": meta["input_sha256"],
            },
            indent=2,
        )
    )
    return table


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=Path("reports/v3_all"))
    parser.add_argument("--output", type=Path, default=Path("reports/v4_regressions"))
    parser.add_argument("--top", type=int, default=15)
    parser.add_argument("--minimum-records", type=int, default=21)
    args = parser.parse_args()
    print(
        json.dumps(
            run(args.source, args.output, args.top, args.minimum_records), indent=2
        )
    )
