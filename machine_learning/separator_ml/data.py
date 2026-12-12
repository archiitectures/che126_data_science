"""Source-bound multivariate records, protocol registry, splits and scaling."""

import csv
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def read_config(path=None):
    path = Path(path or ROOT / "configs/masked_transformer_v1.json").resolve()
    config = json.loads(path.read_text())
    for field in ("input", "output", "registry"):
        config[field] = str((path.parent / config[field]).resolve())
    return config


def ambient(row):
    value = row.get("temperature_C")
    role = row.get("temperature_role")
    if role == "interval":
        return None
    if value:
        return (
            "explicit_ambient"
            if role == "measurement" and 20 <= float(value) <= 30
            else None
        )
    text = row.get("measurement_context", "")
    # Explicit numeric temperature always takes precedence. No conversion to 25 C.
    return (
        "explicit_ambient_wording"
        if re.search(r"\b(?:room|ambient) temperature\b", text, re.IGNORECASE)
        else "unspecified"
    )


def target_for(row, registry):
    text = " ".join(
        row.get(k, "")
        for k in ("method", "measurement_context", "original_property_label")
    )
    for t in registry:
        if row["property"] != t["property"] or row["unit"] != t["unit"]:
            continue
        if t.get("direction") and row["direction"] != t["direction"]:
            continue
        if not all(
            re.search(pattern, text, re.IGNORECASE) for pattern in t.get("require", [])
        ):
            continue
        if re.search(t["include"], text, re.IGNORECASE) and not re.search(
            t.get("exclude", r"(?!)"), text, re.IGNORECASE
        ):
            return t
    return None


def construct(config):
    registry = json.loads(Path(config["registry"]).read_text())
    with Path(config["input"]).open() as f:
        rows = list(csv.DictReader(f))
    input_path = Path(config["input"])
    protocol_index = (
        input_path.parent.parent / "quality/protocol_eligibility.json"
        if input_path.parent.name == "evidence"
        else input_path.with_name("protocol_eligibility.json")
    )
    protocols = None
    cohorts = {}
    if input_path.name == "master_observations.csv" or config.get(
        "require_protocol_eligibility"
    ):
        index = json.loads(protocol_index.read_text())
        if (
            index["master_csv_sha256"]
            != hashlib.sha256(input_path.read_bytes()).hexdigest()
        ):
            raise ValueError(
                "Protocol eligibility index does not match the evidence CSV"
            )
        protocols = index["observations"]
        if any(row["observation_id"] not in protocols for row in rows):
            raise ValueError("Protocol eligibility index is missing observations")
        cohorts = config.get("protocol_cohorts", {})
    identities = defaultdict(
        lambda: {"families": set(), "products": set(), "source_links": set()}
    )
    for row in rows:
        url = row.get("source_url", "")
        if url:
            patent = re.search(r"/patent/([^/?#]+)", url)
            identities[row["source_id"]]["source_links"].add(
                "patent:" + patent[1].upper() if patent else url.rstrip("/")
            )
        if row.get("family_id"):
            identities[row["source_id"]]["families"].add(row["family_id"])
        if row.get("product"):
            identities[row["source_id"]]["products"].add(
                (
                    row.get("manufacturer", "").casefold().strip(),
                    row["product"].casefold().strip(),
                )
            )
    groups = defaultdict(lambda: defaultdict(list))
    excluded = []
    for row in rows:
        reason = None
        provenance = ambient(row)
        if row["review_status"] != "accepted" or row["record_type"] != "measured":
            reason = "not_accepted_measured"
        elif row["sample_form"] != "separator":
            reason = "not_separator"
        elif provenance is None:
            reason = "explicit_nonambient_or_nonmeasurement_condition"
        target = target_for(row, registry) if reason is None else None
        if reason is None and target is None:
            reason = "unmapped_protocol_or_property"
        if reason is None and protocols is not None:
            entry = protocols[row["observation_id"]]
            if entry["status"] != "eligible":
                reason = "protocol:" + entry["status"]
            elif cohorts.get(target["name"]) != entry["protocol_key"]:
                reason = "protocol_cohort_not_selected"
        if reason is None and not row.get("sample_id"):
            reason = "missing_sample_identity"
        if reason is None:
            value = float(row["value"])
            if (
                not np.isfinite(value)
                or not target["range"][0] <= value <= target["range"][1]
            ):
                reason = "outside_target_plausibility_range"
        if reason:
            excluded.append(
                {
                    "observation_id": row["observation_id"],
                    "reason": reason,
                    "property": row["property"],
                }
            )
            continue
        entity = tuple(
            row.get(k, "")
            for k in (
                "source_id",
                "sample_id",
                "polymer",
                "separator_architecture",
                "coating",
                "product",
            )
        )
        if protocols is not None:
            entity += tuple(
                row.get(field, "")
                for field in (
                    "temperature_C",
                    "temperature_role",
                    "electrolyte_state",
                    "electrolyte_salt",
                    "electrolyte_solvent",
                    "electrolyte_concentration",
                    "pressure_MPa",
                )
            )
        groups[entity][target["name"]].append((value, provenance, row))
    records, conflicts = [], []
    for entity, cells in sorted(groups.items()):
        record = {
            "record_id": digest(entity),
            "source_id": entity[0],
            "sample_id": entity[1],
            "polymer": entity[2],
            "cells": {},
            "families": sorted(identities[entity[0]]["families"]),
            "products": sorted(identities[entity[0]]["products"]),
            "source_links": sorted(identities[entity[0]]["source_links"]),
        }
        for name, evidence in sorted(cells.items()):
            # Each evidence group contributes once. Distinct values require explicit replicate identities.
            unique = {
                x[2].get("evidence_group") or x[2]["observation_id"]: x
                for x in evidence
            }
            evidence = list(unique.values())
            vals = [x[0] for x in evidence]
            if len(set(vals)) > 1 and (
                not all(x[2].get("replicate_id") for x in evidence)
                or len({x[2]["replicate_id"] for x in evidence}) != len(evidence)
            ):
                conflicts.append(
                    {
                        "record_id": record["record_id"],
                        "target": name,
                        "observations": [x[2]["observation_id"] for x in evidence],
                    }
                )
                continue
            record["cells"][name] = {
                "value": float(np.median(vals)),
                "count": len(evidence),
                "sd": float(np.std(vals, ddof=1)) if len(vals) > 1 else None,
                "provenance": sorted({x[1] for x in evidence}),
                "observation_ids": [x[2]["observation_id"] for x in evidence],
            }
            for _, _, row in evidence:
                if row.get("family_id"):
                    record["families"].append(row["family_id"])
                if row.get("product"):
                    record["products"].append(
                        (
                            row.get("manufacturer", "").casefold().strip(),
                            row["product"].casefold().strip(),
                        )
                    )
        if record["cells"]:
            records.append(record)
    # Union source, family and commercial product links before splitting.
    parent = list(range(len(records)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    links = {}
    for i, r in enumerate(records):
        keys = (
            [("source", r["source_id"])]
            + [("source_url", x) for x in r["source_links"]]
            + [("family", x) for x in r["families"]]
            + [("product", tuple(x)) for x in r["products"]]
        )
        for key in keys:
            if key in links:
                parent[find(i)] = find(links[key])
            else:
                links[key] = i
    components = defaultdict(list)
    for i in range(len(records)):
        components[find(i)].append(i)
    # Choose a reproducible group allocation using coverage only, never numeric values.
    rng = np.random.default_rng(config["split_seed"])
    ids = list(components)
    candidates = []
    names = [t["name"] for t in registry]
    for trial in range(100):
        order = list(ids)
        rng.shuffle(order)
        sizes = np.zeros(3)
        assignment = {}
        support = np.zeros((3, len(names)))
        totals = np.array([0.7, 0.15, 0.15]) * len(records)
        for group in order:
            split = int(np.argmax((totals - sizes) / np.maximum(totals, 1)))
            assignment[group] = split
            sizes[split] += len(components[group])
            for i in components[group]:
                if len(records[i]["cells"]) >= 2:
                    for j, name in enumerate(names):
                        support[split, j] += name in records[i]["cells"]
        required = np.array(
            [config["minimum_counts"][s] for s in ("train", "validation", "test")]
        )[:, None]
        score = (
            int((support >= required).all(axis=0).sum()),
            float(np.minimum(support / required, 1).sum()),
            -float(np.abs(sizes - totals).sum()),
        )
        candidates.append((score, assignment))
    assignment = max(candidates, key=lambda c: c[0])[1]
    for group, members in components.items():
        group_id = digest(sorted(records[j]["record_id"] for j in members))
        for i in members:
            records[i]["group_id"] = group_id
            records[i]["split"] = ("train", "validation", "test")[assignment[group]]
    return registry, records, excluded, conflicts


def prepare(config):
    registry, records, exclusions, conflicts = construct(config)
    names = [t["name"] for t in registry]
    counts = {
        s: Counter(
            n
            for r in records
            if r["split"] == s and len(r["cells"]) > 1
            for n in r["cells"]
        )
        for s in ("train", "validation", "test")
    }
    targets = [
        n
        for n in names
        if all(counts[s][n] >= config["minimum_counts"][s] for s in counts)
        and sum(n in r["cells"] for r in records)
        >= config.get("minimum_total_records", 0)
        and len(
            {
                r["cells"][n]["value"]
                for r in records
                if r["split"] == "train" and n in r["cells"]
            }
        )
        > 1
    ]
    # Recheck support using only retained features, until the eligibility set stabilizes.
    while targets:
        usable = [r for r in records if len(set(r["cells"]) & set(targets)) >= 2]
        new = [
            n
            for n in targets
            if all(
                sum(r["split"] == s and n in r["cells"] for r in usable)
                >= config["minimum_counts"][s]
                for s in counts
            )
        ]
        if new == targets:
            break
        targets = new
    output = Path(config["output"])
    output.mkdir(parents=True, exist_ok=True)
    eligibility = []
    for target in registry:
        n = target["name"]
        total = sum(n in r["cells"] for r in records)
        reason = (
            "included"
            if n in targets
            else (
                "not_enough_distinct_sample_records"
                if total < config.get("minimum_total_records", 0)
                else "no_compatible_records"
                if not total
                else "insufficient_group_split_coobservations_or_training_variation"
            )
        )
        eligibility.append(
            {
                "target": n,
                "property": target["property"],
                "unit": target["unit"],
                "records": total,
                "status": reason,
                **{
                    s + "_coobserved_records": sum(
                        r["split"] == s
                        and n in r["cells"]
                        and len(set(r["cells"]) & set(targets)) >= 2
                        for r in records
                    )
                    for s in counts
                },
            }
        )
    with (output / "target_eligibility.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(eligibility[0]))
        writer.writeheader()
        writer.writerows(eligibility)
    for name, content in [
        ("records.json", records),
        ("exclusions.json", exclusions),
        ("conflicts.json", conflicts),
    ]:
        (output / name).write_text(json.dumps(content, indent=2))
    x = np.full((len(records), len(targets)), np.nan, dtype=np.float32)
    for i, r in enumerate(records):
        for j, n in enumerate(targets):
            if n in r["cells"]:
                x[i, j] = r["cells"][n]["value"]
    train = np.array([r["split"] == "train" for r in records])
    center = np.nanmedian(x[train], axis=0) if targets else np.array([])
    scale = (
        np.nanpercentile(x[train], 75, axis=0) - np.nanpercentile(x[train], 25, axis=0)
        if targets
        else np.array([])
    )
    if targets:
        scale = np.where(scale > 0, scale, np.nanstd(x[train], axis=0))
        keep = np.isfinite(scale) & (scale > 0)
        targets = [n for n, k in zip(targets, keep) if k]
        x = x[:, keep]
        center = center[keep]
        scale = scale[keep]
    meta = {
        "targets": targets,
        "center": center.tolist(),
        "scale": scale.tolist(),
        "registry": registry,
        "input_sha256": hashlib.sha256(Path(config["input"]).read_bytes()).hexdigest(),
        "split_seed": config["split_seed"],
    }
    (output / "preprocessing.json").write_text(json.dumps(meta, indent=2))
    return x, records, meta, exclusions, conflicts
