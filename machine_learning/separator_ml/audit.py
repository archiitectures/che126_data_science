"""Audit the actual multivariate modeling population and leakage-safe partitions."""

import json
from collections import Counter
from pathlib import Path

import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from .data import prepare


def audit(config):
    x, records, meta, excluded, conflicts = prepare(config)
    out = Path(config["output"])
    observed = np.isfinite(x)
    counts = observed.astype(int).T @ observed.astype(int)
    denom = np.sqrt(np.outer(np.diag(counts), np.diag(counts)))
    overlap = np.divide(
        counts, denom, out=np.zeros_like(counts, dtype=float), where=denom > 0
    )
    np.savetxt(
        out / "co_observation_counts.csv",
        counts,
        delimiter=",",
        fmt="%d",
        header=",".join(meta["targets"]),
    )
    np.savetxt(
        out / "co_observation_overlap.csv",
        overlap,
        delimiter=",",
        header=",".join(meta["targets"]),
    )
    if x.shape[1]:
        fig, ax = plt.subplots(figsize=(10, 8))
        im = ax.imshow(counts)
        ax.set_xticks(range(x.shape[1]), meta["targets"], rotation=90)
        ax.set_yticks(range(x.shape[1]), meta["targets"])
        fig.colorbar(im, ax=ax)
        fig.tight_layout()
        fig.savefig(out / "co_observation.png", dpi=150)
        plt.close(fig)
    fig, ax = plt.subplots()
    ax.hist(observed.sum(axis=1), bins=np.arange(x.shape[1] + 2) - 0.5)
    ax.set(xlabel="Observed supported properties per record", ylabel="Records")
    fig.tight_layout()
    fig.savefig(out / "missingness.png", dpi=150)
    plt.close(fig)
    patterns = Counter(
        ",".join(sorted(n for n in r["cells"] if n in meta["targets"])) for r in records
    )
    (out / "observed_patterns.json").write_text(json.dumps(sorted(patterns)))
    support = {
        n: {
            s: {
                "records": sum(r["split"] == s and n in r["cells"] for r in records),
                "multivariate_records": sum(
                    r["split"] == s
                    and n in r["cells"]
                    and len(set(r["cells"]) & set(meta["targets"])) >= 2
                    for r in records
                ),
                "groups": len(
                    {
                        r["group_id"]
                        for r in records
                        if r["split"] == s
                        and n in r["cells"]
                        and len(set(r["cells"]) & set(meta["targets"])) >= 2
                    }
                ),
            }
            for s in ("train", "validation", "test")
        }
        for n in meta["targets"]
    }
    (out / "target_support.json").write_text(json.dumps(support, indent=2))
    summary = {
        "source_distribution": dict(Counter(r["source_id"] for r in records)),
        "material_distribution": dict(Counter(r["polymer"] for r in records)),
        "records": len(records),
        "multivariate_records": int((observed.sum(axis=1) >= 2).sum()),
        "targets": meta["targets"],
        "protocol_scope": {
            t["name"]: t.get("protocol_scope", "explicit registry protocol mapping")
            for t in meta["registry"]
            if t["name"] in meta["targets"]
        },
        "excluded": dict(Counter(r["reason"] for r in excluded)),
        "conflicting_cells": len(conflicts),
        "splits": {
            s: sum(r["split"] == s for r in records)
            for s in ["train", "validation", "test"]
        },
        "sources": len({r["source_id"] for r in records}),
        "groups": len({r["group_id"] for r in records}),
        "largest_group": max(
            Counter(r["group_id"] for r in records).values(), default=0
        ),
        "patterns": dict(patterns),
        "provenance": dict(
            Counter(
                p for r in records for c in r["cells"].values() for p in c["provenance"]
            )
        ),
        "status": "ready"
        if len(meta["targets"]) >= config.get("minimum_targets", 2)
        else "blocked_insufficient_supported_targets",
        "limitations": [
            "Unknown patent families may still link publications; unresolved identities remain source scoped.",
            "Protocol mappings are explicit registry rules; unrecognized protocols are excluded.",
            "Counts are records, not independent experimental replicates.",
        ],
        "input_sha256": meta["input_sha256"],
    }
    (out / "data_audit.json").write_text(json.dumps(summary, indent=2))
    return x, records, meta, summary


def result_plots(root, report):
    import csv

    root = Path(root)
    rows = list(csv.DictReader((root / "test_predictions.csv").open()))
    targets = sorted({r["target"] for r in rows})
    for target in targets:
        a = [r for r in rows if r["target"] == target and r["model"] == "transformer"]
        y = [float(r["truth"]) for r in a]
        p = [float(r["prediction"]) for r in a]
        fig, ax = plt.subplots()
        ax.scatter(y, p, s=8, alpha=0.3)
        lo = min(y + p)
        hi = max(y + p)
        ax.plot([lo, hi], [lo, hi], "k--")
        ax.set(xlabel="Observed", ylabel="Predicted", title=target)
        fig.tight_layout()
        fig.savefig(root / (target + "_predictions.png"), dpi=140)
        plt.close(fig)
    fig, ax = plt.subplots()
    for model in ["median", "tree", "transformer"]:
        a = [
            r
            for r in report["test_metrics"]
            if r["model"] == model and r["stratum"].startswith("inputs=")
        ]
        counts = sorted({int(r["stratum"].split("=")[1]) for r in a})
        scale = json.loads((root / "preprocessing.json").read_text())
        norm = dict(zip(scale["targets"], scale["scale"]))
        ax.plot(
            counts,
            [
                np.mean(
                    [
                        r["mae"] / norm[r["target"]]
                        for r in a
                        if r["stratum"] == "inputs=" + str(c)
                    ]
                )
                for c in counts
            ],
            marker="o",
            label=model,
        )
    ax.set(xlabel="Conditioning properties", ylabel="Macro normalized MAE")
    ax.legend()
    fig.tight_layout()
    fig.savefig(root / "performance_by_context.png", dpi=140)
    plt.close(fig)
    # Shareable performance table with explicit independent support.
    from .evaluate import save_csv

    table = [m for m in report["test_metrics"] if m["stratum"] == "all"]
    save_csv(root / "per_target_metrics.csv", table)
    spread = {}
    for row in rows:
        if row["model"] == "transformer":
            spread.setdefault(row["target"], {})[row["record_id"]] = float(row["truth"])
    lookup = {(m["target"], m["model"]): m for m in table}
    definitions = json.loads((root / "preprocessing.json").read_text())["registry"]
    units = {t["name"]: t["unit"] for t in definitions}
    comparisons = []
    for name, truth in sorted(spread.items()):
        comparisons.append(
            {
                "property": name,
                "unit": units[name],
                "test_records": len(truth),
                "test_sample_sd": float(np.std(list(truth.values()), ddof=1))
                if len(truth) > 1
                else None,
                **{
                    model + "_mae": lookup[name, model]["mae"]
                    for model in ("transformer", "tree", "median")
                },
                "transformer_r2": lookup[name, "transformer"]["r2"],
                "test_groups": lookup[name, "transformer"]["groups"],
            }
        )
    save_csv(root / "mae_with_property_spread.csv", comparisons)
    audit_report = json.loads((root / "data_audit.json").read_text())
    lines = [
        "# Masked separator transformer results",
        "",
        f"Input: `{audit_report['input_sha256']}`",
        "",
        f"{audit_report['records']} registry-eligible records; {audit_report['multivariate_records']} have at least two supported properties. {len(audit_report['targets'])} modeled targets. {audit_report['conflicting_cells']} conflicting cells were quarantined.",
        "",
        f"Selected masking variant: **{report['selected_mode']}**, using validation macro normalized MAE. Three seeds per variant; test labels were not used for model selection.",
        "",
        "| Model | Target | MAE | RMSE | R² | Records | Independent groups | Reliable |",
        "|---|---|---:|---:|---:|---:|---:|---|",
    ]
    for m in table:
        lines.append(
            f"| {m['model']} | {m['target']} | {m['mae']:.3g} | {m['rmse']:.3g} | {m['r2'] if m['r2'] is not None else 'undefined'} | {m['records']} | {m['groups']} | {m['reliable']} |"
        )
    lines += [
        "",
        "Units are defined in preprocessing.json. Mask cases repeat records; record and group counts are the evidence support. Groups below 10 have no bootstrap CI and are labeled unreliable. Negative R² means predictions perform worse than predicting the held-out outcome mean. Model selection does not establish superiority over the tree or median baselines.",
        "",
        "The transformer must not be used to fill the experimental dataset as if those values were observed. More independent sources with compatible co-observed properties, improved sample attribution, and reviewed protocol mappings are needed before reliable reconstruction claims.",
        "",
        "Validation residual intervals are empirical and have no guaranteed coverage for new sources or arbitrary input masks. Test interval coverage by target: `"
        + json.dumps(report.get("test_interval90_coverage", {}))
        + "`.",
    ]
    scopes = audit_report.get("protocol_scope", {})
    if scopes:
        lines += ["", "## Target protocol scope", ""]
        lines += [f"- `{name}`: {scope}." for name, scope in scopes.items()]
    (root / "REPORT.md").write_text("\n".join(lines) + "\n")
