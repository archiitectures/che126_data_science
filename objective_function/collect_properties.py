"""Download revision-pinned simulation properties and plot eight property families."""

import argparse
import csv
import hashlib
import io
import json
import math
import os
import ssl
from pathlib import Path
from urllib.request import urlopen

import certifi

os.environ.setdefault("MPLCONFIGDIR", "/private/tmp/che126-matplotlib")
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = Path(__file__).resolve().parent
REPO = "rdyu-cm/che126_sims"
FIELDS = [
    "origin",
    "system",
    "polymer",
    "morphology",
    "resolution",
    "stage",
    "segment",
    "property",
    "variant",
    "value",
    "unit",
    "original_value",
    "original_unit",
    "temperature_C",
    "temperature_min_C",
    "temperature_max_C",
    "temperature_role",
    "strain_rate_per_s",
    "direction",
    "source_url",
    "source_sha256",
    "revision",
    "source_row",
    "observation_id",
    "quality_flags",
    "uncertainty",
]
PROPERTIES = [
    "puncture_force",
    "tensile_strength",
    "thermal_expansion",
    "compressibility",
    "density",
    "surface_tension",
    "thermal_shrinkage",
    "porosity",
]


def atomic(path, blob):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_bytes(blob)
    temp.replace(path)


def fetch(url):
    with urlopen(
        url, timeout=90, context=ssl.create_default_context(cafile=certifi.where())
    ) as response:
        return response.read()


def definition(label):
    rules = [
        (
            "Peak stress and peak strain: peak stress",
            "tensile_strength",
            "peak_true_stress",
            "MPa",
            1,
        ),
        ("Isothermal compressibility", "compressibility", "isothermal", "GPa^-1", 1),
        ("Density ρ(T): density", "density", "bulk", "kg/m3", 1000),
        ("Interior (plateau) density", "density", "film_interior", "kg/m3", 1000),
        ("Surface tension γ(T): gamma", "surface_tension", "film_interface", "mN/m", 1),
        (
            "Volumetric thermal expansion",
            "thermal_expansion",
            "bulk_volumetric",
            "K^-1",
            1,
        ),
        ("Linear thermal expansion", "thermal_expansion", "bulk_linear", "K^-1", 1),
    ]
    for prefix, prop, variant, unit, factor in rules:
        if label.startswith(prefix):
            return prop, variant, unit, factor
    if "Film thermal expansion" in label:
        return (
            "thermal_expansion",
            "film_volumetric" if "alpha_V(film)" in label else "film_normal",
            "K^-1",
            1,
        )
    if "puncture" in label.lower() and (
        "F_peak" in label or "peak force" in label.lower()
    ):
        if "[nN]" in label:
            return "puncture_force", "peak_indenter_force", "N", 1e-9
        if "[N]" in label:
            return "puncture_force", "peak_indenter_force", "N", 1
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true")
    parser.add_argument(
        "--expansion-kind",
        default="bulk_volumetric",
        choices=["bulk_volumetric", "bulk_linear", "film_volumetric", "film_normal"],
    )
    args = parser.parse_args()
    cache = HERE / "sources"
    if args.offline:
        manifest = json.loads((cache / "manifest.json").read_text())
        revision = manifest["revision"]
        raw = (cache / manifest["table_file"]).read_bytes()
        assert hashlib.sha256(raw).hexdigest() == manifest["sha256"]
    else:
        revision = json.loads(
            fetch(f"https://api.github.com/repos/{REPO}/commits/main")
        )["sha"]
        base = f"https://raw.githubusercontent.com/{REPO}/{revision}"
        raw = fetch(base + "/results/analysis/property_values_wide.csv")
        guide = fetch(base + "/docs/property_guide.md")
        manifest = {
            "revision": revision,
            "sha256": hashlib.sha256(raw).hexdigest(),
            "table_file": f"{revision}_property_values_wide.csv",
        }
        atomic(cache / manifest["table_file"], raw)
        manifest["guide_sha256"] = hashlib.sha256(guide).hexdigest()
        atomic(cache / f"{revision}_property_guide.md", guide)
    rows = []
    source_url = f"https://github.com/{REPO}/blob/{revision}/results/analysis/property_values_wide.csv"
    for index, source in enumerate(csv.DictReader(io.StringIO(raw.decode())), 2):
        for label, raw_value in source.items():
            rule = definition(label)
            if not rule or not raw_value:
                continue
            try:
                number = float(raw_value)
                if not math.isfinite(number):
                    continue
            except ValueError:
                continue
            prop, variant, unit, factor = rule
            rows.append(
                {
                    "origin": "simulation",
                    "system": source["system"],
                    "polymer": source["polymer"].upper(),
                    "morphology": source["kind"],
                    "resolution": source["resolution"],
                    "stage": source["stage"],
                    "segment": source["segment"],
                    "property": prop,
                    "variant": variant,
                    "value": number * factor,
                    "unit": unit,
                    "original_value": raw_value,
                    "original_unit": label.rsplit("[", 1)[-1].rstrip("]"),
                    "temperature_C": source["T_C"],
                    "temperature_min_C": source["T_lo_C"],
                    "temperature_max_C": source["T_hi_C"],
                    "temperature_role": "measurement" if source["T_C"] else "interval",
                    "strain_rate_per_s": source["strain_rate_per_s"],
                    "direction": source["axis_or_layer"],
                    "source_url": source_url,
                    "source_sha256": manifest["sha256"],
                    "revision": revision,
                    "source_row": index,
                    "observation_id": "",
                    "quality_flags": "Published summary; convergence verdict not independently evaluated",
                }
            )
    # Puncture analysis is published separately from the wide summary.
    puncture_file = cache / f"{revision}_puncture_results.json"
    puncture_url = f"https://raw.githubusercontent.com/{REPO}/{revision}/results/analysis/puncture/results.json"
    if not args.offline:
        from urllib.error import HTTPError
        try:
            atomic(puncture_file, fetch(puncture_url))
        except HTTPError as error:
            if error.code != 404:
                raise
    if puncture_file.exists():
        puncture_raw = puncture_file.read_bytes()
        puncture_hash = hashlib.sha256(puncture_raw).hexdigest()
        manifest["puncture_sha256"] = puncture_hash
        for index, run in enumerate(json.loads(puncture_raw)["runs"]):
            force = run.get("summary", {}).get("f_peak_nN")
            if force is None or not math.isfinite(force):
                continue
            rows.append(dict(origin="simulation", system=run["system"],
                polymer="PE", morphology="amorph", resolution=run["resolution"],
                stage=run["stage"], segment=run.get("tag", ""),
                property="puncture_force", variant="peak_indenter_force",
                value=force*1e-9, unit="N", original_value=force, original_unit="nN",
                temperature_C=run["t_c"], temperature_role="measurement",
                direction="z", source_url=puncture_url, source_sha256=puncture_hash,
                revision=revision, source_row=f"runs[{index}]",
                observation_id=run["system"]+"/"+run["stage"],
                quality_flags=json.dumps(dict(caveat="Nanoscale melt puncture, not separator certification",
                    radius_nm=run["r_nm"], speed_m_s=run["v_m_s"],
                    thickness_nm=run.get("thickness_nm"), flags=run.get("flags",[])))))
    local = HERE.parent / "datasets/unique_points.csv"
    for r in csv.DictReader(local.open()):
        if (
            r["property"] not in {"porosity", "thermal_shrinkage"}
            or not r["temperature_C"]
        ):
            continue
        if r["polymer"] not in {"PE", "PP", "PE/PP", "PP/PE/PP", "PE/PP/PE"}:
            continue
        if r["sample_form"] not in {"separator", "separator_component"}:
            continue
        rows.append(
            {
                "origin": "collected",
                "system": r["sample_id"],
                "polymer": r["polymer"],
                "morphology": r["polymer_morphology"],
                "property": r["property"],
                "variant": r["shrinkage_basis"] or "",
                "value": r["value"],
                "unit": r["unit"],
                "original_value": r["original_value"],
                "original_unit": r["original_unit"],
                "temperature_C": r["temperature_C"],
                "temperature_role": r["temperature_role"],
                "direction": r["direction"],
                "source_url": r["source_url"],
                "source_sha256": r["source_sha256"],
                "source_row": r["source_row"],
                "observation_id": r["observation_id"],
                "quality_flags": r["quality_flag"],
            }
        )
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=FIELDS)
    writer.writeheader()
    writer.writerows({k: r.get(k, "") for k in FIELDS} for r in rows)
    fig, axes = plt.subplots(2, 4, figsize=(20, 10))
    colors = {
        "PE": "#277DA8",
        "IPP": "#D58636",
        "PP": "#D58636",
        "PE/PP": "#8B6DA8",
        "PP/PE/PP": "#3F8D70",
        "PE/PP/PE": "#A5B55A",
    }
    for ax, prop in zip(axes.flat, PROPERTIES, strict=True):
        subset = [
            r
            for r in rows
            if r["property"] == prop
            and (prop != "thermal_expansion" or r["variant"] == args.expansion_kind)
        ]
        for r in subset:
            color = colors.get(r["polymer"], "#777777")
            value = float(r["value"])
            if r.get("temperature_C"):
                ax.scatter(
                    float(r["temperature_C"]),
                    value,
                    color=color,
                    s=13,
                    alpha=0.5,
                    marker="^" if r["temperature_role"] == "exposure" else "o",
                )
            elif r.get("temperature_min_C") and r.get("temperature_max_C"):
                ax.plot(
                    [float(r["temperature_min_C"]), float(r["temperature_max_C"])],
                    [value, value],
                    color=color,
                    alpha=0.45,
                    lw=2,
                )
        ax.set_title(prop.replace("_", " ").capitalize(), loc="left", weight="bold")
        ax.set_xlabel("Temperature (°C)")
        if subset:
            ax.set_ylabel(subset[0]["unit"])
        else:
            ax.text(
                0.5,
                0.5,
                "Numeric results unavailable",
                ha="center",
                transform=ax.transAxes,
                color="#777",
            )
        ax.spines[["top", "right"]].set_visible(False)
    from matplotlib.lines import Line2D

    fig.legend(
        handles=[
            Line2D([], [], color=c, marker="o", ls="", label=k)
            for k, c in colors.items()
        ],
        loc="lower center",
        ncol=6,
        bbox_to_anchor=(0.5, 0.025),
        frameon=False,
    )
    fig.suptitle(
        "Simulation properties and collected separator data",
        fontsize=20,
        weight="bold",
        x=0.05,
        ha="left",
    )
    fig.text(
        0.05,
        0.012,
        "Circles: measurement temperature • Triangles: prior heat exposure • Horizontal segments: interval-fit coefficients • Mixed models/protocols remain distinct CSV rows.",
        fontsize=10,
    )
    fig.tight_layout(rect=(0, 0.075, 1, 0.94))
    (HERE / "figures").mkdir(exist_ok=True)
    fig.savefig(HERE / "figures/properties_vs_temperature.pdf")
    fig.savefig(HERE / "figures/properties_vs_temperature.png", dpi=160)
    plt.close(fig)
    atomic(HERE / "data/properties.csv", stream.getvalue().encode())
    manifest["local_dataset_sha256"] = hashlib.sha256(local.read_bytes()).hexdigest()
    atomic(cache / "manifest.json", (json.dumps(manifest, indent=2) + "\n").encode())
    counts = {p: sum(r["property"] == p for r in rows) for p in PROPERTIES}
    atomic(HERE / "data/coverage.json", (json.dumps(counts, indent=2) + "\n").encode())
    print(revision, counts)


if __name__ == "__main__":
    main()
