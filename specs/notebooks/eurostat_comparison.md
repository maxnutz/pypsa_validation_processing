# Notebook: first comparison of model output with the Eurostat energy balance

Status: draft

## Purpose
A marimo notebook that gives a **first** validation comparison between the output of this package (C10) and the Eurostat energy balance in IAMC format, as produced by the sister package `eurostat-energy-balance_processing`. It is a repository tool for modellers, not part of the package contract (mission.md, non-goals; owner decision 2026-12-09). The package code (`pypsa_validation_processing/`) does not depend on it.

Owner decisions of 2026-12-09: repository tool with a mission amendment; marimo; comparison table with relative deviation, tolerance check and bar plot; forced run by a flag on top, executed in-process; both sides use the common definitions (N11, N14); manual acceptance checks only (OQ-43). PR #216 review (owner, 2026-12-09): default config with `aggregation_level: country` (N4); networks are loaded only if the workflow runs (N8); config preconditions before any workflow run (N8, N11); one comparison item per model/scenario (N13); NaN rule and warning for one-sided variables (N13, N16); concurrent runs, interrupted exports and stale files are the user's responsibility (A-11).

Sources: `notebooks/prices.py` (existing marimo notebook); `pixi.toml` `notebook` environment (PR #161, commits `c2d6025`, `c58868e`); `../eurostat-energy-balance_processing/README.md` (`definition_path`); `pypsa_validation_processing/workflow.py::main`; `Network_Processor.write_output_to_xlsx`, `_output_name` (C10); `../eurostat-energy-balance_processing/CLAUDE.md` ("Purpose", `Validation_Creator`); `resources/IAMC_eurostat_eb_2026.xlsx`; `../eurostat-energy-balance_processing/resources/validate_data.yaml`; nomenclature docs (validate-data, https://nomenclature-iamc.readthedocs.io/en/stable/).

## File and environment
- N1. The notebook is `notebooks/eurostat_comparison.py`, a marimo app (same format as `notebooks/prices.py`).
- N2. It is started from the repository root in the pixi `notebook` environment (`pixi run -e notebook notebook`, which opens `marimo edit`, then the file), because relative config paths are resolved against the working directory (A-1).
- N3. `marimo` and `matplotlib` come from the pixi feature/environment `notebook` (`[feature.notebook.dependencies]` `marimo >=0.24`, `matplotlib >=3.8`; task `notebook = "marimo edit"`), introduced on the PR #161 branch. The implementation takes it over by cherry-picking the `pixi.toml`/`pixi.lock` changes of `c2d6025` and `c58868e` (not the notebook of #160) unless PR #161 is merged first (OQ-42, resolved). The default environment stays without `marimo`.

## Settings (top of the notebook)
The first two code cells after the title hold every setting. Nothing below them may need editing for a normal run.

**Cell "Run settings"** (N4)

| Name | Type | Default | Effect |
|---|---|---|---|
| `CONFIG_PATH` | `str \| Path` | `pypsa_validation_processing/configs/test/country-year-all.yaml` | Package config of the run to evaluate (configuration.md). The default is the local test config `country-year-all` (configuration.md, "Test configs"), which meets N11; the packaged `config.default.yaml` does not (`aggregation_level: region`). |
| `FORCE_RUN` | `bool` | `False` | `True` runs the workflow even if the output file exists (N9). |

**Cell "Comparison settings"** (N5)

| Name | Type | Default | Effect |
|---|---|---|---|
| `VARIABLES` | `list[str] \| None` | `None` | IAMC variable names to compare. `None` = every variable present in both the model output and the reference file. |
| `EUROSTAT_IAMC_PATH` | `str \| Path` | `../eurostat-energy-balance_processing/resources/IAMC_eurostat_eb_2026.xlsx` | Reference values (A-10). |
| `VALIDATE_DATA_PATH` | `str \| Path \| None` | `../eurostat-energy-balance_processing/resources/validate_data.yaml` | Tolerances. `None` skips the tolerance check (N14). |
| `MODEL_YEAR` | `int \| None` | `None` | Model year to compare. `None` = first (smallest) year in the model output. |
| `REFERENCE_YEAR` | `int \| None` | `None` | Eurostat year to compare. `None` = latest year column of the reference file. |

- N6. The settings are split in two cells so that marimo's reactive execution re-runs the workflow only when `CONFIG_PATH` or `FORCE_RUN` change. Changing only comparison settings MUST NOT trigger a workflow run.
- N7. Each setting is validated directly after its cell: a missing file, an unknown type or a year not present in the data stops the notebook with a message that names the setting (`mo.stop`, P5). Nothing is silently replaced by a default.

## Model output: read or run
- N8. Order of the steps: (1) read the config YAML and check the preconditions of N11; (2) derive the expected output file (N9); (3) only if the workflow runs (file missing or `FORCE_RUN = True`), construct `Network_Processor(config_path=CONFIG_PATH)`, so the config is validated exactly as in the CLI (C1) before any network is evaluated (P5 "Early"). Config errors propagate. Reading an existing output file needs neither `Network_Processor` nor the network results (owner, PR #216 review).
- N9. Expected output file: `<output_path>/PYPSA_<model>_<scenario>_<level>[_<country>].xlsx` (C10.3–C10.4). The notebook builds it from the config keys with the package's own token sanitising (`Network_Processor._sanitize_path_token`, a static method), so the naming of C10 is not re-implemented.
  - File missing, or `FORCE_RUN = True` → run the workflow in-process with the same steps as `workflow.py::main`: `read_definitions()` if `use_definitions`, then `calculate_variables_values()`, then `write_output_to_xlsx()`. The returned path is used.
  - File present and `FORCE_RUN = False` → the file is read, nothing is computed.
  - Exceptions of the workflow propagate unchanged (P5): the cell fails, and marimo does not run the cells that depend on it, so no partial or earlier result is compared in that session.
- N10. The notebook displays: the file path, whether it was computed in this session or read from disk, and the file's modification time (so that a stale file is visible; the notebook cannot detect a stale file, A-11).
- N11. Preconditions, checked on the config YAML before `Network_Processor` is constructed and before any workflow run (N8 step 1), reported with `mo.stop`:
  - `aggregate_per_year: true` (the comparison uses yearly values; the time series output of C10.5 is not supported).
  - The run uses the common definitions with unit conversion: `definitions_path` resolves to `sister_packages/energy-scenarios-at-workflow/definitions` and `convert_units` is `true` (owner decision 2026-12-09). The reference file is produced by `eurostat-energy-balance_processing` with `definition_path` set to the same common definitions; the notebook cannot check this and states it in its header (A-10). Together this gives both sides the units of the common definitions (C9).
  - The output contains an Austria country row: `aggregation_level: country` with `country: AT` or `country: all`. The model region `AT` (codes) or `Austria` (`map_country_codes_to_names: true`) is compared with the reference region `Austria`. Other configurations stop with a message naming `aggregation_level`/`country`.
- N12. `VARIABLES` only filters the comparison. The workflow always computes the variables given by the config (C3); there is no variable filter for the run.

## Comparison
- N13. **Data.** Model: `pyam.IamDataFrame` of the output file, region AT/Austria, `MODEL_YEAR`. Reference: `pyam.IamDataFrame` of `EUROSTAT_IAMC_PATH`, region `Austria`, `REFERENCE_YEAR`.
  - **Items.** Each `model`/`scenario` combination of a file is a separate item, labelled `<model>_<scenario>` (e.g. `pypsa-at_scenario 1`, `pypsa-at_scenario 2`). Every model item is compared with every reference item, one table row per variable, model item and reference item (owner, PR #216 review). No item is selected or dropped silently.
  - **One-sided variables.** A variable of `VARIABLES` that has no row in one of the two files (with `VARIABLES = None`: a variable of the model output without a row in the reference) gets a visible warning in the notebook (`mo.callout`, kind `warn`) that names the variable and the side without values (`model output` or `reference`), and is listed in a separate "not compared" table with the reason (`missing in model output`, `missing in reference`, `unit mismatch`); the comparison continues with the others (owner, PR #216 review). Since `pyam` drops NaN values (A-5), a NaN of either side usually shows up here, as a missing row. If no variable is left, the notebook stops with a message.
- N14. **Units.** No unit conversion in the notebook: since both sides use the common definitions (N11), model and reference units of a variable MUST be identical. A variable with different units is not compared; it is listed in the "not compared" table with reason `unit mismatch` and both units, so that a definitions mismatch is visible (P5). Note: a definition may allow several units (`Net Imports|{Final Energy Carrier}`: `[ TJ, TWh ]`, `definitions/variable/trade.yaml`); if the two sides pick different ones, this shows up as `unit mismatch`.
- N15. **Table** (one row per variable and item pair of N13, sorted by variable name, then model item, then reference item): `variable`, `unit`, `model_item`, `model_year`, `model`, `reference_item`, `reference_year`, `reference`, `diff = model − reference` (signed), `rel_diff = (model − reference) / |reference|` (signed), `tolerance_level` (N16). The sign shows the direction of the deviation; the tolerance check uses the absolute value (N16). `rel_diff` is NaN where `reference == 0` or where a value is NaN.
- N16. **Tolerance check.** For each variable, the `rtol` per `warning_level` is read from `VALIDATE_DATA_PATH` (nomenclature validate-data format; entries without `region` apply to Austria, A-12). A level is exceeded if `|model − reference| > rtol · |reference|`. NaN values (owner, PR #216 review): model and reference both NaN → no level is exceeded (`ok`); exactly one of them NaN → every level is exceeded, as if `|model − reference| > rtol · |reference|` (a NaN comparison MUST NOT count as passing). `tolerance_level` is the most severe exceeded level in the order `low < medium < high < error`, `ok` if none is exceeded, `n/a` if the file has no entry for the variable or `VALIDATE_DATA_PATH` is `None`. Only the `rtol` values are used; the `year` and `value` entries of the file are ignored, the reference value comes from N13 (A-12). If several entries give different `rtol` values for the same variable and `warning_level` (e.g. one entry per year), the largest `rtol` is used (owner decision 2026-12-09).
- N17. **Bar plot.** Grouped bars, one bar per model and reference item (N13), one bar group per compared variable; one subplot per unit (values of different units never share an axis). Axis labels give unit and years (`model <MODEL_YEAR>`, `Eurostat <REFERENCE_YEAR>`). Bars are coloured by `tolerance_level` or annotated with it (implementation choice).
- N18. No file is written by the comparison part. The only file the notebook may write is the workflow output of N9.

## Acceptance criteria
Checked manually by running the notebook (owner decision 2026-12-09, OQ-43); no automated tests.
- NB-AC1: Output file missing, `FORCE_RUN = False` → the workflow runs once, the file exists afterwards, the notebook shows "computed".
- NB-AC2: Output file present, `FORCE_RUN = False` → no workflow run (no `calculate_variables_values` log), the notebook shows "read from disk" and the modification time. This also works with `network_results_path` pointing to a missing folder (no `Network_Processor` is constructed, N8).
- NB-AC3: Output file present, `FORCE_RUN = True` → the workflow runs and the file's modification time changes.
- NB-AC4: With the file present, changing only `VARIABLES` re-runs the comparison cells but not the workflow (N6).
- NB-AC5: Config with `aggregate_per_year: false`, `aggregation_level: region`, `definitions_path: false`, `convert_units: false` or another `definitions_path` → the notebook stops before any workflow run with a message naming the key (N11).
- NB-AC6: `VARIABLES = ["Final Energy", "Does|Not|Exist"]` → `Final Energy` is in the table, `Does|Not|Exist` in the "not compared" table with reason `missing in model output`, and a warning names `Does|Not|Exist` and the model output.
- NB-AC7: model 100, reference 80, rtol `low 0.05, medium 0.4, high 0.5, error 1` → `rel_diff = 0.25`, `tolerance_level = low`; model 80, reference 80 → `ok`; model 60, reference 80 → `diff = −20`, `rel_diff = −0.25`, `tolerance_level = low`; reference 0 → `rel_diff` NaN; model and reference NaN → `ok`; only one of them NaN → `error`. Two entries for one variable with `low` `rtol` 0.05 and 0.3 → `low` uses 0.3.
- NB-AC8: Reference in `TWh`, model in `TJ` for the same variable → the variable is not in the table, but in "not compared" with reason `unit mismatch`, `TWh`, `TJ` (N14); no value is converted.
- NB-AC9: The plot has one subplot per unit present in the table.
- NB-AC10: A reference or model output file with two scenarios of one model (a copy of the file with a second scenario added) → each scenario is a separate item `<model>_<scenario>` with its own table rows and bars, each compared with the reference (N13).

## Open questions and assumptions
OQ-42 and OQ-43 (resolved), A-10, A-11, A-12 in [open_questions.md](../open_questions.md).
