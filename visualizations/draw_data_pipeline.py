"""Draw the repository workflow using the presentation's pastel blocks."""
import argparse
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("che126_data_pipeline.png"))
    args = parser.parse_args()

    fig, ax = plt.subplots(figsize=(15.5, 14), facecolor="white")
    ax.set(xlim=(0, 15.5), ylim=(0, 14))
    ax.axis("off")
    ink = "#18212d"

    def card(x, y, w, h, color, title, body, files, commands):
        ax.add_patch(FancyBboxPatch((x, y), w, h,
                     boxstyle="round,pad=.025,rounding_size=.17", fc=color,
                     ec="#b5bdc7", lw=.65))
        text_x = x + .22
        ax.text(text_x, y+h-.19, title, fontsize=15, weight="bold", color=ink, va="top")
        ax.text(text_x, y+h-.58, body, fontsize=11.5, color=ink, va="top", linespacing=1.24)
        body_height = .215 * (body.count("\n")+1)
        ax.text(text_x, y+h-.64-body_height, files, fontsize=9.6, family="monospace",
                weight="bold", color="#30465e", va="top", linespacing=1.25)
        ax.text(text_x, y+.18, commands, fontsize=9.2, family="monospace",
                color="#344252", va="bottom", linespacing=1.25)

    def arrow(x0, y0, x1, y1, tip=True):
        ax.add_patch(FancyArrowPatch((x0, y0), (x1, y1), arrowstyle="-|>" if tip else "-",
                                    mutation_scale=15, lw=1.4, color=ink, shrinkA=0, shrinkB=0))

    ax.text(.5, 13.65, "How separator data becomes usable evidence", fontsize=26,
            weight="bold", color=ink, va="top")
    ax.text(.52, 13.08, "ChE126  •  Source acquisition, dataset assembly, and three independent analysis paths",
            fontsize=13, color="#425770", va="top")

    x, w = 2.05, 11.4
    card(x, 10.60, w, 1.96, "#e1e3e7", "01  Find and archive the sources",
         "Discover Celgard datasheets, FSRI records, and patents. Archive raw files with hashes and provenance.\n"
         "Add reviewed literature tables with an explicit column and context mapping.",
         "mining/pipeline_cli.py · discovery.py · acquisition.py",
         "python -m che126_data_science collect --sources celgard fsri --max-documents 50\n"
         "python -m che126_data_science manual-import --input TABLE.csv --context CONTEXT.json")
    arrow(7.75, 10.58, 7.75, 10.26)
    card(x, 8.28, w, 1.96, "#dcb4c8", "02  Extract and validate individual observations",
         "Read supported PDF, patent HTML, and structured tables. Normalize values and units.\n"
         "Keep method, specimen, direction, and temperature roles. Route ambiguous rows to review.",
         "mining/pdf_tables.py · patent_html.py · structured.py · pipeline.py\n"
         "science/master.py",
         "python -m che126_data_science aggregate --data-dir data")
    arrow(7.75, 8.26, 7.75, 7.94)
    card(x, 6.02, w, 1.90, "#bcd4ee", "03  Export evidence and distinct property measurements",
         "Preserve source observations in the master table. Group equal values in equal recorded contexts.\n"
         "Export datasets/unique_points.csv and audit provenance, units, and grouping.",
         "scripts/assemble_dataset.py · export_unique_points.py · audit_dataset.py",
         "python scripts/assemble_dataset.py --check-replay\n"
         "python scripts/export_unique_points.py  &&  python scripts/audit_dataset.py")
    arrow(7.75, 6.00, 7.75, 5.71, False)
    arrow(2.86, 5.71, 12.64, 5.71, False)
    for center in (2.86, 7.75, 12.64):
        arrow(center, 5.71, center, 5.39)
    card(.50, 1.79, 4.72, 3.58, "#dbdedf", "04A  Map the missing data",
         "Count separator observations by property\nand temperature. Report unknown temperatures\nseparately and distinguish bulk references.\n\nOutput: coverage tables and plots.",
         "visualizations/generate_figures.py",
         "python visualizations/generate_figures.py")
    card(5.39, 1.79, 4.72, 3.58, "#deb8ce", "04B  Test missing-property models",
         "Build co-observed records from the evidence.\nSplit by source group, mask a property, and\nevaluate held-out errors against baselines.\n\nOutputs: predictions, metrics, training histories.",
         "machine_learning/separator_ml/\n  audit.py · mask­ing.py · train.py\n  evaluate.py · regression.py\n  gaussian_process.py · plot_grid.py".replace("mask­ing", "masking"),
         "cd machine_learning && uv sync --locked\n"
         "uv run python -m separator_ml run --config\n"
         "    configs/masked_transformer_v3_all.json")
    card(10.28, 1.79, 4.72, 3.58, "#bbd5f0", "04C  Score temperature stability",
         "Combine the published data snapshot with\npinned simulations and paired shrinkage CSVs.\nScore reference-relative departures, weight\nproperties, and compare with cell and electrolyte data.",
         "objective_function/collect_properties.py\n"
         "objective_function/recalculate.py\n"
         "objective_function/plot_efficiency_tradeoff.py",
         "python objective_function/collect_properties.py\n"
         "    --offline\npython objective_function/recalculate.py")
    ax.plot([.5, 15], [1.48, 1.48], color="#b9c4d0", lw=.8)
    notes = [
        "Commands assume the project Python environment and repo root unless indicated. Indented lines continue the preceding command.",
        "mining/ = src/che126_data_science/data_mining/  •  science/ = src/che126_data_science/data_science/",
        "Full ingestion replay and ML training require the authorized local source archive or master evidence CSV, respectively.",
        "GitHub: archiitectures/che126_data_science  •  The published KPI snapshot supports offline recalculation.",
    ]
    for i, note in enumerate(notes):
        ax.text(.55, 1.21 - i*.27, note, fontsize=10, color="#425770", va="top")
    fig.subplots_adjust(0, 0, 1, 1)
    fig.savefig(args.output, dpi=220, facecolor="white")


if __name__ == "__main__":
    main()
