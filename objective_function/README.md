# Simulation property collection

Run from the repository root:

```sh
.venv/bin/python objective_function/collect_properties.py
.venv/bin/python objective_function/collect_properties.py --offline
```

The online command resolves the simulation repository's main branch to a commit,
then downloads its revision-pinned property_values_wide.csv and property guide.
It rebuilds the combined CSV from that table and the current local
datasets/unique_points.csv. Downloads use certifi's CA bundle. Dependencies are
NumPy, Matplotlib and certifi in the project environment.

## Outputs

- data/properties.csv is the single long-format table of all extracted values.
- data/coverage.json counts available observations per requested family.
- sources/ contains revision-pinned input tables, documentation and a hash manifest.
- figures/properties_vs_temperature.pdf and .png contain eight subplots.

The current table contains 637 simulation values and 1,618 collected observations.
The eight families have the following coverage.

| Property | Values |
|---|---:|
| Puncture force | 0 |
| Tensile peak stress | 134 |
| Thermal expansion, all four variants | 64 |
| Isothermal compressibility | 118 |
| Bulk / interior film density | 197 |
| Surface tension | 124 |
| Collected thermal shrinkage | 1,483 |
| Collected porosity | 135 |

The default expansion panel shows bulk volumetric coefficients. Select another
variant using --expansion-kind bulk_linear, film_volumetric, or film_normal.
Interval fits are drawn at their reported value across their fitted temperature
interval. Their point temperature remains blank in the CSV.

Tensile values retain the reported smoothed peak true stress, loading axis and
strain rate. Simulation models, resolutions, stages, branches and specimen forms
remain separate records. The overview shows scatter with polymer colors and
performs no averaging, fitting or interpolation across those records.

Collected values include PE, PP and their multilayers, with explicit temperatures
and separator/component sample forms. Triangle markers denote exposure
temperatures. Porosity after heating describes a conditioned specimen. Shrinkage
values can have different exposure durations and directional or area/length
definitions. Inspect the source-linked canonical row before treating these as a
single response curve.

The currently published simulation table has no puncture-force result. Finished
run sidecars describe setup and progress, but do not supply peak indenter force.
The collector skips missing and nonfinite values and retains zeros. Rerunning
online downloads the new committed table and admits supported new property
columns, including peak puncture force in nN or N. Newly published quantities
with different names or layouts require an explicit definition mapping.

The CSV retains original values and units, provenance, stage, temperature role,
strain rate and direction. The wide upstream table provides no uncertainty
column for these extracted values, so uncertainty remains blank. Convergence
and validity verdicts are not independently calculated here. Mechanical response
is rate-dependent and simulation geometry differs from a separator test.

## Temperature KPI notebook

The two KPIs measure temperature stability across eight properties. Each matched series uses its mean at 25 °C when available and its mean at the lowest measured temperature otherwise. The input is absolute departure from that mean divided by a positive sample SD. Use the reference replicate SD first, then the spread of same-polymer series means at the same reference temperature, then pooled within-temperature replicate spread. The penalty CSV records the reference temperature, SD and SD source. Series without a positive scale are logged as exclusions. The transforms are tanh(d)^2 and d²/(1+d²). Property means are combined with fixed weights: 26⅔% each for thermal shrinkage, tensile strength, and puncture force and 4% each for the other five properties. Full coverage ranges from 0 to 1. Partial material totals retain the fixed weights, with available weight reported separately.

The reference panels retain the separate engineering limits for tensile, density, porosity and shrinkage. The other panels show percent change from the matched reference. The temperature-stability KPI keeps crystalline tensile, measured-state porosity, PE density, and custom experimental shrinkage as its eligible cohorts. The main dataset is separate.

The plots and grid CSVs use the union of measured temperatures. At missing temperatures each property and polymer holds its most recent measured score, or its first measured score before its observed range. Series without observations stay unavailable. Open markers identify estimates. The original KPI CSV retains measured-only scores. Shaded bands describe sample spread and total bands combine property spreads in quadrature. This assumes zero covariance and is approximate, especially for density and derived expansion, which share inputs.

Outputs are the reference deviations, penalties, exclusions and KPI CSVs in `objective_function/data`, plus the PDF and PNG in `visualizations/figures`.

Thermal expansion holds the last measured contribution across missing grid temperatures. Single-temperature simulation series are excluded from expansion scoring because their self-reference does not establish stability.

Contribution curves use a Gaussian kernel with σ = 10 °C over measured temperature means for display. Grid gaps hold the most recent smoothed mean (or the first before the measured range). Plotted totals sum the displayed contributions. CSVs retain unsmoothed scores, and the bands keep their observed SD widths around the smoothed curves.

### Recalculate from a fresh checkout

With Python 3.12, run from the repository root:

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r objective_function/requirements.txt
.venv/bin/python objective_function/recalculate.py
```

The recalculation uses the committed `objective_function/data/properties.csv`
and the two `data/paired_shrinkage*.csv` files. It writes the score tables,
the reference panels, and the PE and PP comparison figures. To rebuild
`properties.csv` first from the committed upstream snapshot and collected
dataset, run `.venv/bin/python objective_function/collect_properties.py --offline`.
