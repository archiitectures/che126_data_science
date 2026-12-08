"""Compare published pouch-cell discharge efficiency with the PE stability KPI."""
import csv
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
# Landini et al., controlled Li-ion pouch-cell study, Table 5, fresh cells at 2C discharge.
SOURCE = "https://pure.hw.ac.uk/ws/portalfiles/portal/52058465/Manuscript_Reviewed.pdf#page=12"
DISCHARGE_EFFICIENCY = [
    (0, 70.9), (5, 76.7), (10, 77.2), (15, 80.7), (20, 83.4),
    (25, 85.9), (27.5, 87.1), (30, 88.2), (35, 90.0), (40, 92.2),
    (45, 93.8), (50, 94.7),
]


# Advanced Science (2021), Table 1. Measured bulk conductivity in mS/cm.
CONDUCTIVITY = [(25, 3.1), (55, 7.3), (70, 9.9), (90, 14), (100, 16), (120, 19)]


def plot_tradeoff(data, indicator, panel_title, source, output_name, *, combined_axes=None, polymer="PE"):
    with (ROOT / "objective_function/data/reference_kpi_display.csv").open() as handle:
        rows = sorted(
            (float(r["temperature_C"]), float(r["sigmoid_kpi"]), int(r["estimated_property_count"]))
            for r in csv.DictReader(handle)
            if r["polymer"] == polymer and (polymer != "PE" or int(r["property_count"]) == 8)
        )
    if not rows:
        raise ValueError(f"No KPI data for {polymer}")
    low = max(rows[0][0], data[0][0])
    high = min(rows[-1][0], data[-1][0])
    within = [row for row in rows if low <= row[0] <= high]
    if len(within) < 2:
        raise ValueError("Insufficient overlapping temperature points")

    if combined_axes is None:
        fig, (eff_ax, kpi_ax, ratio_ax) = plt.subplots(3, 1, sharex=True, figsize=(8.6, 8.4))
        fig.suptitle(f"{indicator} and PE separator stability", fontsize=16)
    else:
        eff_ax, ratio_ax = combined_axes
        kpi_ax = eff_ax
    x, eta = zip(*data)
    temp = np.array([row[0] for row in rows])
    penalty = np.array([row[1] for row in rows])
    degree_points = np.arange(np.ceil(low), np.floor(high) + 1)
    comparison_points = np.unique(np.r_[low, high, degree_points,
                                       [t for t in x if low <= t <= high],
                                       [row[0] for row in within]])
    efficiency_grid = np.interp(comparison_points, x, eta)
    kpi_grid = np.interp(comparison_points, temp, penalty)

    def equal_span_index(values):
        span = np.ptp(values)
        if span <= 0:
            raise ValueError("A constant indicator cannot be range-normalized")
        return 100 * (1 + (values - values.min()) / span)

    efficiency_index = equal_span_index(efficiency_grid)
    flat_penalty = np.ptp(kpi_grid) <= 1e-12
    kpi_index = np.full_like(kpi_grid, 100) if flat_penalty else equal_span_index(kpi_grid)
    ratio = efficiency_index / kpi_index
    for ax, original, index, title, color in (
        (eff_ax, x, efficiency_index, panel_title, "#087073"),
        (kpi_ax, temp, kpi_index, f"{polymer} separator · smoothed sigmoid KPI", "#a04b10"),
    ):
        ax.plot(comparison_points, index, color=color, lw=1.8,
                label=indicator if color == "#087073" else f"{polymer} sigmoid KPI")
        original_mask = np.isin(comparison_points, original)
        ax.plot(comparison_points[~original_mask], index[~original_mask], ".", color=color, ms=4)
        ax.plot(comparison_points[original_mask], index[original_mask], "o", color=color, ms=5)
        ax.set(title=title, ylabel="Index (100–200)", ylim=(95, 205), yticks=[100, 125, 150, 175, 200])
    if combined_axes is not None:
        eff_ax.set_title(f"{indicator} and {polymer} KPI  |  {low:g}–{high:g} °C", fontsize=11)
        eff_ax.legend(frameon=False, fontsize=8)
    ratio_ax.plot(comparison_points, ratio, "-o", ms=3, lw=1.6, color="#394e9b")
    ratio_ax.axhline(1, color="gray", lw=.8, ls=":")
    if flat_penalty:
        ratio_ax.text(.04, .88, "Penalty index held at 100",
                      transform=ratio_ax.transAxes, fontsize=8, va="top")
    ratio_ax.set(xlabel="Temperature (°C)", ylabel="Index ratio",
                 title=f"{indicator} index ÷ penalty index", xlim=(low, high))
    assert flat_penalty or np.isclose(np.ptp(efficiency_index), np.ptp(kpi_index))
    assert np.isfinite(ratio).all()
    for ax in (eff_ax, kpi_ax, ratio_ax):
        ax.grid(alpha=.23)
        ax.spines[["right", "top"]].set_visible(False)
    if combined_axes is not None:
        return
    fig.text(.12, .045, f"Each indicator maps its minimum to 100 and maximum to 200 over {low:g}–{high:g} °C.\n"
             "Small dots are interpolated. The separator contribution is a separate dataset.",
             fontsize=9, url=source)
    fig.subplots_adjust(left=.13, right=.97, top=.87, bottom=.14, hspace=.57)
    stem = ROOT / "visualizations/figures" / output_name
    for extension in (".pdf", ".png"):
        fig.savefig(stem.with_suffix(extension), dpi=180)
    print(f"Shared temperature range: {low:g}–{high:g} °C; {len(comparison_points)} plotted comparison points ({len(within)} original PE grid points)")


def main():
    cases = [
        (DISCHARGE_EFFICIENCY, "Discharge efficiency", "Fresh Li-ion pouch cells, 2C discharge",
         SOURCE, "battery_efficiency_vs_separator_kpi"),
        (CONDUCTIVITY, "Electrolyte conductivity", "4.0 M LiFSA/DMC · measured bulk ionic conductivity",
         "https://pmc.ncbi.nlm.nih.gov/articles/PMC8456280/pdf/#page=4",
         "electrolyte_conductivity_vs_separator_kpi"),
    ]
    save_combined(cases, "PE", "battery_temperature_tradeoffs")
    save_combined(cases, "PP", "polypropylene_battery_temperature_tradeoffs")


def save_combined(cases, polymer, output_name):
    fig, axes = plt.subplots(2, 2, sharex="col", figsize=(12, 7.6))
    fig.suptitle(f"Temperature trade-offs with {polymer} separator stability", fontsize=16)
    for col, case in enumerate(cases):
        plot_tradeoff(*case, combined_axes=axes[:, col], polymer=polymer)
    note = (
        "PP KPI covers two properties: porosity and thermal shrinkage (30⅔% of total assigned weight).\n"
        "Varying indicators are scaled to 100–200 within each column. The flat low-temperature penalty is shown at 100."
        if polymer == "PP" else
        "Each column scales its indicator and penalty to 100–200 over its stated temperature window."
    )
    fig.text(.09, .04, note + "\nSources: Landini et al., Table 5 and Advanced Science 2101646, Table 1.", fontsize=8)
    fig.subplots_adjust(left=.09, right=.97, top=.87, bottom=.16, wspace=.24, hspace=.38)
    stem = ROOT / "visualizations/figures" / output_name
    assert len(fig.axes) == 4
    for extension in (".pdf", ".png"):
        fig.savefig(stem.with_suffix(extension), dpi=180)


if __name__ == "__main__":
    main()
