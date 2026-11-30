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

## Reference-deviation notebook and temperature KPIs

Run all cells in objective_function.ipynb with NumPy and Matplotlib. The original eight signed-deviation panels retain their reference lists. Two new panels show equal-weight sums of mean property penalties per polymer and exact temperature; specimens/protocols are pooled. Lines break when property coverage changes. These descriptive comparisons are not verified compliance verdicts.

Edit RULES and EXCLUSIONS in the calculation cell. Tensile uses >=98 MPa; porosity accepts 40–60%. Density lacks PE subclass, shrinkage lacks duration, surface tension/compressibility have incompatible references, and thermal expansion lacks a numeric reference. These are excluded. Puncture has no measurements. Axis summary rows are excluded when component rows exist.

Fractional violation d is absolute target error/abs(target), range violation divided by abs(range midpoint), or one-sided inequality violation/abs(threshold). Compliant points score zero. Sigmoid penalty is tanh(d)^2; bounded squared-error penalty is d^2/(1+d^2). Both lie in [0,1]; their equal-property sum lies in [0,N]. No dataset-dependent scaling or temperature interpolation is used. Missing properties are not assigned zero scores. Compare only matching coverage and recognize pooling of incompatible experimental protocols.

Outputs: data/reference_deviations.csv, reference_penalties.csv (observation provenance), reference_exclusions.csv (reasons), and reference_kpi.csv (both scores, property and observation counts). The reference_kpi.csv schema replaces the old mean-absolute-deviation KPI. PDF/PNG are saved under visualizations/figures/requirement_percent_differences.*. Inline assertions cover scoring boundaries, monotonicity, invalid rules and score bounds.
