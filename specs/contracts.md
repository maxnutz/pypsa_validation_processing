# Contracts

Status: reviewed

Contracts between the components of `pypsa_validation_processing`. Each contract lists the requirements, the sources it is based on, and acceptance criteria (AC) that can become unit tests in `tests/`. Spec-vs-code differences are referenced as `SC-n`, open questions as `OQ-n`, assumptions as `A-n` (all in [open_questions.md](open_questions.md)).

General rule for all contracts: [constitution/principles.md](constitution/principles.md) P5 "Fail early and loud".

---

## C1 Config → `Network_Processor`

**Requirements**
1. `Network_Processor(config_path)` MUST read the package config with `yaml.safe_load`. The keys, types, defaults and allowed values are specified in [configuration.md](configuration.md); that table is part of this contract.
2. Required keys: `network_results_path`, `definitions_path`, `country`, `model_name`, `scenario_name`. A missing, `null` or empty required key MUST raise `ValueError` naming the key and the config path. (SC-4)
3. All other keys (`convert_units`, `mapping_path`, `output_path`, `aggregation_level`, `aggregate_per_year`, `map_country_codes_to_names`) are optional: a config containing only the five required keys MUST initialise without error, and the defaults of [configuration.md](configuration.md) apply.
   > Checked against the code on 2026-10-07: `Network_Processor` initialises with only the five required keys, both with `definitions_path: false` and with a definitions folder. The two defaults that differed from the spec (`map_country_codes_to_names`, `output_path`; SC-1, SC-2) were fixed in PR #122 (2026-11-02).
4. Every key, required or optional, whose value has the wrong data type MUST make `Network_Processor` fail with `ValueError` naming the key, the expected type and the given value. The same applies to values outside the allowed values. Expected types: [configuration.md](configuration.md). (SC-5, SC-19) Exception: `industry_non_energy_shares_year` is checked only if the shares file is read (C2.5).
   - `null` (empty value) for an optional key is not a wrong type: it means "not set", and the default of [configuration.md](configuration.md) applies, for every optional key (e.g. `output_path:` → `resources`, `convert_units:` → `true`) (owner, PR #127 review 2026-11-03, OQ-30; the shares keys already follow this rule, C2.5). For required keys, `null` stays an error (item 2). (SC-44)
   - YAML 1.1 parses some unquoted values as non-strings, e.g. `country: NO` (Norway) as boolean `false`. Such a value MUST be rejected as a wrong type, and the message SHOULD advise quoting (`country: "NO"`).
5. A configured path that does not exist MUST raise `FileNotFoundError` naming the path: `network_results_path`, `definitions_path` (unless `false`), `mapping_path`.
6. `country` uses the pypsa-eur notation (owner, 2026-11-03, OQ-4): it MUST accept every ISO 3166-1 alpha-2 code, `XK` (Kosovo, used by pypsa-eur) and the value `all`; anything else MUST raise `ValueError`, in particular the Eurostat codes `EL`, `UK` (Greece = `GR`, United Kingdom = `GB`, OQ-11) and the location codes `GB0`, `GB1`. This explicitly includes the codes of all 27 EU member states: `AT`, `BE`, `BG`, `CY`, `CZ`, `DE`, `DK`, `EE`, `ES`, `FI`, `FR`, `GR`, `HR`, `HU`, `IE`, `IT`, `LT`, `LU`, `LV`, `MT`, `NL`, `PL`, `PT`, `RO`, `SE`, `SI`, `SK`, and non-EU codes such as `CH`, `NO`, `GB`. (SC-3, OQ-4, OQ-11) Codes are case-sensitive: `at` MUST be rejected (owner, PR #127 review 2026-11-03, OQ-31). `country: XK` selects the locations starting with `XK`; with `aggregation_level: country` they give one row with region label `XK` (C8). Implemented in PR #139 (SC-45 resolved).
   - `country: EU` MUST also be accepted. It denotes the **European Union**, i.e. the 27 member states listed above, aggregated per C8.8 (owner decision 2026-10-23, OQ-17). It never refers to the copperplate pseudo-location `EU` of the networks (C8.7).
7. All config validation MUST be completed before any network file is read (P5 "early"). (SC-18)
8. Relative paths are resolved against the current working directory (A-1).

**Sources:** `class_definitions.py::Network_Processor.__init__`, `_validate_config`, `_validate_config_paths`, `_is_valid_country_identifier`, `_uses_definitions` (PR #122); `utils.ISO_3166_ALPHA2_CODES`; `configs/config.default.yaml`; `README.md` "Set the config parameters"; owner decisions in the kick-off.

**Acceptance criteria**
- C1-AC1: For each required key, a config without it raises `ValueError` whose message contains the key name.
- C1-AC2: Each of the 27 EU member-state codes listed in requirement 6 is accepted (parametrised test), as are `CH`, `"NO"` (quoted), `GB`, `GR`, `XK` and `all`; `XX`, `Austria`, `at1`, `EL`, `UK`, `GB0`, `GB1` raise `ValueError`. With `country: XK`, `aggregation_level: country` and input `{(XK1, MWh): 1, (XK2, MWh): 2, (AT1, MWh): 4}`, the output is one row `XK, MWh = 3`.
- C1-AC3: Each of the following raises `ValueError` naming the key: `aggregation_level: nation`, `aggregation_level: 1`, `aggregate_per_year: "yes"`, `map_country_codes_to_names: "yes"`, `convert_units: "yes"`, `country: 1`, `model_name: 1.0`, `scenario_name: [a, b]`, `network_results_path: 5`, `mapping_path: true`, `output_path: 5`.
- C1-AC3b: Unquoted `country: NO` raises `ValueError` whose message mentions quoting.
- C1-AC3c: A config with the five required keys and `convert_units:`, `mapping_path:`, `output_path:`, `aggregation_level:`, `aggregate_per_year:`, `map_country_codes_to_names:` all `null` initialises without error, and the defaults of C1-AC6 apply. `country: at` raises `ValueError`.
- C1-AC4: A non-existing `network_results_path`, `definitions_path` or `mapping_path` raises `FileNotFoundError`.
- C1-AC5: With an invalid `aggregation_level`, `pypsa.NetworkCollection` is not constructed (mock asserts not called).
- C1-AC6: A config with only the five required keys initialises without error, and the defaults of [configuration.md](configuration.md) apply (`aggregation_level == "country"`, `aggregate_per_year is True`, `map_country_codes_to_names is False`, `convert_units` true, default mapping file, output directory `<cwd>/resources`).

---

## C2 Network results folder

Example: `resources/AT_KN2040/` (contains `configs/`, `networks/`, `resources/energy_totals.csv`, among others). `resources/20261020_carbon_accounting_run/` contains only `networks/`; its networks carry the run config and the energy totals in `n.meta` (OQ-27).

**Requirements**
1. **Networks.** All files `<network_results_path>/networks/*.nc` MUST be read together as one `pypsa.NetworkCollection`. Each file holds one solved network for one investment year. A missing `networks/` folder or a folder without `.nc` files MUST raise `FileNotFoundError` during initialisation. (SC-11)
2. **Investment year.** (Owner decision, kick-off review.)
   - If `n.meta["wildcards"]["planning_horizons"]` is present, it MUST be used as the investment year. `n.meta` is present in PyPSA-AT networks.
   - Else, if `n.meta["wildcards"]["horizon"]` is present (e.g. `20261020_carbon_accounting_run`: `{"run": "CA_base", "horizon": "2040"}`), it MUST be used (owner decision 2026-10-23, OQ-27).
   - If neither is present (e.g. pypsa-eur networks, which carry no `n.meta`), the investment year MUST be taken from the network's file name, and a `WARNING` naming the file and the derived year MUST be logged. The year is the last group of exactly four digits that is not adjacent to other digits, e.g. `base_s_adm__none_2030.nc` → 2030, `base_s_adm__none_2040_1H.nc` → 2040 (file names from `resources/AT_KN2040/networks/`, `resources/AT_KN2040_1H/networks/`).
   - No `planning_horizons` or `horizon` entry and no four-digit group in the file name → `ValueError` naming the file.
   - Two networks with the same investment year MUST raise `ValueError` (A-2). (SC-11)
   - The investment year MUST be determined during initialisation (P5 "early").
3. **Network config.** (Owner decision 2026-10-23, OQ-27; merge rule: owner decision 2026-10-29, PR #112 review.) For each investment year, `config` (C5) is built from the network and the results folder:
   - The **meta config** is `n.meta` without the keys `wildcards` and `resources` (empty if `n.meta` is missing or holds no other key). Measured: `n.meta` equals the config file in `resources/AT_KN2040/` (2040: 0 differences after normalising key types) and holds the run config in `electricity_network_0p3` (whose config files cannot be parsed with `yaml.safe_load`, `python/tuple` tag), `AT_KN2040_1H` and `20261020_carbon_accounting_run` (both without `configs/`).
   - The **file config** is the content of the file matching `<network_results_path>/configs/config*<year>.yaml` (e.g. `config.base_s_adm__none_2030.yaml`), loaded with `yaml.safe_load`. It MUST be read for every network, also if the meta config is non-empty.
   - In both, all mapping keys MUST be converted to `str` before merging (`n.meta` stores year keys as strings, `"2025"`; YAML yields `int`), so that both merge on the same keys and functions see one form.
   - `config` MUST be the meta config deep-merged over the file config: at every nesting level, a value from the meta config wins; a key missing from the meta config is taken from the file config. A value that is a mapping in both is merged recursively; otherwise the meta value replaces the file value, also if it is `null` (confirmed by the owner 2026-10-30, WP1 spec review).
   - File problems: no matching file; several matching files (→ use the first one in lexicographic order, the log message lists all matches; SC-17); the file cannot be read or parsed; the root of the file is not a mapping (counts as unreadable, the file config is then empty). Each problem MUST be logged naming year and pattern resp. file and error, at level `WARNING` if the meta config is empty, otherwise at level `INFO` (the meta config is then used alone or with the available file content; e.g. `electricity_network_0p3`, whose config files fail `yaml.safe_load`, and `AT_KN2040_1H`, which has no `configs/` folder, would otherwise log a `WARNING` for every network although their config is complete). A file problem MUST NOT abort the run, also if `n.meta` exists but no config file is available (owner decision 2026-10-30, PR #116 review).
   - `config=None` only if the meta config is empty AND no readable file config exists (e.g. a pypsa-eur network without `configs/`): every variable whose function declares `config` MUST be skipped for that network, each with a `WARNING` naming variable and function; the function is not called. All other variables MUST be evaluated normally (P5; owner decision 2026-10-23, OQ-6).
   - A function that needs a key missing from `config` MUST raise `utils.MissingInputError` naming the key. `Network_Processor` MUST catch it, log a `WARNING` naming variable, function and key, and skip the variable for that network. Any other exception keeps aborting the run (P5).
   - Functions MUST NOT replace a missing config value by a default (e.g. the pypsa-de default `district_heating_loss: 0.15`), so that a wrong or incomplete config is never hidden.
4. **Energy totals.** (Owner decision 2026-10-23, OQ-27, resolves OQ-1.) For each investment year, `energy_totals` (C5) is a `pd.DataFrame` with one row per country (index `country`) and the columns of pypsa-eur's `energy_totals.csv`, for one year: the energy totals year of the model run. It MUST be passed to functions declaring that parameter.
   - If `n.meta["resources"]["energy_totals"]` is present, it MUST be used. It is stored in pandas `split` orientation (`index`, `columns`, `data`, `index_names`) and holds the year `n.meta["energy"]["energy_totals_year"]` (measured: 34 countries × 50 columns; 2019 in `AT_KN2040`, 2023 in `electricity_network_0p3`, `AT_KN2040_1H`, `20261020_carbon_accounting_run`). These are the values the model used; they can differ slightly from the CSV row of the same year (AT 2019 `total domestic aviation`: 0.428 vs. 0.431 TWh).
   - Otherwise, the rows of `<network_results_path>/resources/energy_totals.csv` (index `country`, `year`) with `year == config["energy"]["energy_totals_year"]` (C2.3) MUST be used.
   - The source MUST be determined during initialisation. If neither source is available (no `n.meta` entry, and no CSV, no `energy_totals_year` in `config`, no row of that year, or the CSV exists but cannot be read or lacks the columns `country` or `year`), log one `WARNING` naming the network and the missing input or the read error.
   - **Required columns** (owner decision 2026-10-30, PR #116 review). The selected table (from `n.meta` or from the CSV) MUST also contain the share columns of D4: `total domestic aviation`, `total international aviation`, `total domestic navigation`, `total international navigation`. A table that lacks one of them counts as not available, like a missing source: one `WARNING` naming the network and the missing columns, and the skip rules below apply. There is no fallback from an incomplete `n.meta` table to the CSV. The check runs during initialisation, so that a function never fails with `KeyError` on a missing column.
   - **NaN values** (owner decision 2026-11-09, PR #156 review; SC-49). A country with NaN in any of the four D4 columns MUST be dropped from the selected table during initialisation, with one `WARNING` per network naming the network, the source (`n.meta` or the CSV) and the dropped countries. The table stays available for all other countries; it does NOT count as not available. Reason: `resources/{AT_KN2040,AT_KN2040_1H,electricity_network_0p3}/resources/energy_totals.csv` have NaN in `total domestic aviation`, `total domestic navigation` and `total international navigation` for `XK` in every year 1990–2024 (`total international aviation` is not NaN, e.g. 0.196); treating the whole table as not available would skip the variables for every network. A location of a dropped country with non-zero weighted demand gets the fallback share of D4 (mean over the other countries, `WARNING`; OQ-44). So the `WARNING` of the drop MUST NOT say that variables needing the dropped countries are skipped (SC-50).
   - If energy totals are not available, every variable whose function declares `energy_totals` MUST be skipped for that network, each with a `WARNING` naming variable and function. All other variables MUST be evaluated normally; the run MUST NOT abort. (Owner decision, kick-off review; A-3; SC-7; unreadable CSV: owner decision 2026-10-29, PR #112 review)
5. **Industrial non-energy use.** (Owner decision 2026-10-28, OQ-18, option C.) Industrial non-energy use (D5) and the coke correction (D6) are determined from the best available source:
   - **Physical method (primary).** If the network carries industry production and sector ratios in `n.meta["resources"]`, `NE_x` and `κ` MUST be computed from them as pypsa-de does (`get_final_energy` l.2034-2093, 2208-2225). No PyPSA-AT network stores these tables yet (measured 2026-10-28: `n.meta["resources"]` of `20261020_carbon_accounting_run` holds `energy_totals`, `industrial_demand_overrides` and `industrial_demand_profiles`, among others, but no production or sector ratios). The table names, their format and the computation are to be specified in a follow-up spec once PyPSA-AT stores them. Until then this source is never available.
   - **Eurostat shares (fallback).** Otherwise, `industry_non_energy_shares` (C5) is read from the file in the config key `industry_non_energy_shares_path` (configuration.md). The file is written by `eurostat-energy-balance_processing` (`IAMC_Creator.write_industry_non_energy_shares`, maxnutz/eurostat-energy-balance_processing#8). It is a CSV with the columns `country, carrier, siec, year, unit, energy_use, non_energy_use, non_energy_share`, where `non_energy_share = FC_IND_NE / (FC_IND_E + FC_IND_NE)` of the Eurostat energy balance, `carrier ∈ {Natural Gas, Oil, Coal}` (`G3000`, `O4000XBIO`, `C0000X0350-0370`; for `Coal` with `FC_NE` instead of `FC_IND_NE`, maxnutz/eurostat-energy-balance_processing#11, OQ-28), and `country` is the ISO 3166-1 alpha-2 code: the Eurostat codes `EL` and `UK` are written as `GR` and `GB` (owner decision 2026-10-29, OQ-11; maxnutz/eurostat-energy-balance_processing#10). Codes that are not two letters (e.g. `EU27_2020`) are aggregates and MUST be ignored.
   - From this file, `Network_Processor` MUST pass a `pd.DataFrame` with index (`country`, `carrier`) and the column `non_energy_share`, holding one row per country and carrier, selected by the config key `industry_non_energy_shares_year` (owner decision 2026-10-29, resolves A-6):
     - `latest` (default): per country and carrier the row of the latest `year` in the file for that country and carrier. The selected year MAY differ between countries and carriers (measured 2026-10-29: `GB` 2019, `UA` 2020, `TR` 2023, `AT`/`DE`/`GR` 2024), because the file has no row for a year whose value is missing.
     - an integer year (e.g. `2020`, to evaluate a network solved for 2020 against the energy balance of that year): the rows of exactly that year. A country and carrier without a row for that year is missing from the table (D5 then uses the mean). A year for which the file has no row at all → `ValueError` at initialisation naming the file and the year.
     - The same table is passed for every investment year.
     - `industry_non_energy_shares_year` is checked and used only if the file is read. An empty value (`null`) means "not set", i.e. `latest`. If the key is not set, the file does not exist or cannot be read, the key is ignored, also if its value has a wrong type (exception to C1.4; owner decision 2026-10-30, WP1 spec review).
   - An empty value (`null`) or an empty or whitespace-only string in `industry_non_energy_shares_path` means "not set" (owner decision 2026-10-30, WP1 spec review); `Path("")` would otherwise resolve to the current directory.
   - **Unreadable file** (owner decision 2026-10-30, WP1 spec review). A file that exists but cannot be read or parsed as CSV (e.g. empty file, I/O error, `pd.read_csv` fails) counts as not available, like a missing file: the run MUST NOT abort, the `WARNING` at initialisation (see "Skip only if the fallback is needed") MUST name the file and the read error, and the skip rules below apply. The checks below apply only to a file that was read.
   - **Checks at initialisation** (owner decision 2026-10-29, PR #111 review). Each raises `ValueError` naming the file and the failed check:
     - a column listed above is missing;
     - a row has `country` `EL` or `UK` (file written before maxnutz/eurostat-energy-balance_processing#10; the message MUST ask to regenerate the file). Without this check, `GR` and `GB` would silently get the mean (D5);
     - after the year selection, a carrier of `{Natural Gas, Oil, Coal}` has no row at all (the mean of D5 would be undefined);
     - after the year selection, a country and carrier has more than one row (owner decision 2026-10-30, WP1 spec review; files written by eurostat-energy-balance_processing have one row per country, carrier and year, so this only catches a corrupted file);
     - after the year selection, a `non_energy_share` is not a finite number or lies outside `[0, 1]` (blank, non-numeric, NaN or infinite values included). The check runs on the selected table, i.e. after reading and selecting, not only on the raw file.
     - Measured on the file of maxnutz/eurostat-energy-balance_processing `main` (`e509dc8`, regenerated 2026-10-29): all checks pass; 3655 rows, years 1990–2024 (every year has all three carriers), unit `GWH`, no `EL`/`UK`, no aggregate rows, no NaN, all shares in `[0, 1]`.
   - **Skip only if the fallback is needed** (owner decision 2026-10-29, PR #111 review). Per investment year, `Network_Processor` determines whether the physical method is available from `n.meta["resources"]` of that network:
     - physical method available → the function is called; it MUST use the physical method. The shares file is not needed; if configured, the table is passed anyway (C5) and is not used for `NE_x` and `κ`.
     - physical method not available and the table available → the function is called with the table (Eurostat fallback).
     - physical method not available and the key not set, the file not existing or not readable → the variable MUST be skipped for that investment year, with a `WARNING` naming variable, function and year, as for missing energy totals (C2.4). All other variables MUST be evaluated normally.
     - The `WARNING` at initialisation about the missing or unreadable file is logged once, and only if at least one function selected for evaluation (C3) declares `industry_non_energy_shares` (C5) and at least one network lacks the physical method (owner decision 2026-10-29, PR #114 review). Until the follow-up spec exists the physical method is never available (see above), so currently every network needs the file.
   - Hydrogen and coke have no Eurostat share. With the fallback, `NE_H2 = 0` and `κ = 0` (owner decision 2026-10-28: H2 non-energy use is skipped if only Eurostat is available). A function applying this MUST log one `WARNING` per call naming the skipped correction.
6. **No values at all.** (Owner decision 2026-10-29, PR #112 review.) If, after all networks have been processed, no variable produced values for any network (e.g. every variable was skipped by items 3–5), `Network_Processor.calculate_variables_values` MUST raise `RuntimeError` naming the networks folder, before any output is written (P5): no output file is created (confirmed by the owner 2026-10-30, WP1 spec review). This holds for `aggregate_per_year: true` and `false`. If at least one variable produced values for at least one network, the run continues normally.

**Sources:** `Network_Processor._read_pypsa_network_collection`, `_get_network_config`, `_execute_function_for_variable`, `calculate_variables_values`; `resources/AT_KN2040/` (folder listing); `README.md` "Function Signature"; owner decisions 2026-10-29 in the review of PR #112 (implemented in `210e1b4`: `_deep_merge`, `_read_network_config_file`, `RuntimeError` in `calculate_variables_values`).

**Acceptance criteria**
- C2-AC1: A results folder without `networks/`, or with an empty `networks/`, raises `FileNotFoundError` at initialisation.
- C2-AC2: A network with file name `base_s_adm__none_2030.nc` and `meta["wildcards"]["planning_horizons"] = 2040` produces output for 2040, and no file-name `WARNING` is logged. The same holds for `meta["wildcards"] = {"horizon": "2040"}` and file name `solved_2030.nc`.
- C2-AC3: A network without `n.meta` and file name `base_s_adm__none_2040_1H.nc` produces output for 2040, and a `WARNING` naming the file is logged (`caplog`).
- C2-AC3b: A network without `n.meta` and file name `network.nc` raises `ValueError` naming the file. Two networks with the same investment year (from meta or file name) raise `ValueError`.
- C2-AC4: A network without `n.meta`, with `configs/config.a_2030.yaml` and `configs/config.b_2030.yaml`: `config.a_2030.yaml` is loaded and a `WARNING` listing both files is logged (`caplog`).
- C2-AC5: A network without `n.meta` and without a matching network config (and, likewise, one whose only matching file has a list as YAML root): a function declaring `config` is not called, a `WARNING` naming its variable is logged, and a function not declaring `config` is still called and its variable appears in the output.
- C2-AC5c: A function declaring `config` that raises `utils.MissingInputError("sector.district_heating.district_heating_loss")`: its variable is skipped with a `WARNING` naming the key, the other variables appear in the output. A `KeyError` raised by the same function aborts the run.
- C2-AC5b: A network whose `n.meta` holds `{"wildcards": …, "resources": …, "sector": {"district_heating": {"district_heating_loss": 0.15}}, "co2_budget": {"2030": 0.45}}` and a `configs/` file with `{"sector": {"district_heating": {"district_heating_loss": 0.2, "forward_temperature": 90}}, "co2_budget": {2030: 0.5, 2040: 0.1}, "run": {"name": "x"}}`: a function declaring `config` receives `{"sector": {"district_heating": {"district_heating_loss": 0.15, "forward_temperature": 90}}, "co2_budget": {"2030": 0.45, "2040": 0.1}, "run": {"name": "x"}}` (meta wins at every level, missing keys from the file, all keys `str`, no `wildcards`/`resources`). Without `n.meta`, the file content is passed unchanged except that its `int` year keys arrive as `str`.
- C2-AC5d: Log levels of file problems (`caplog`), each with and without a non-empty meta config: no matching file; two matching files `config.a_2030.yaml`, `config.b_2030.yaml` (`config.a_2030.yaml` is used); a file that `yaml.safe_load` cannot parse (e.g. a `!!python/tuple` tag); a file whose root is a list. Without meta config each is logged at `WARNING`; with meta config each is logged at `INFO`, no `WARNING` about the file is logged, and the function declaring `config` is called with the meta config (merged with the file content where readable). In no case is an exception raised.
- C2-AC6: A network without `n.meta` and without `resources/energy_totals.csv`: a function declaring `energy_totals` is not called, a `WARNING` naming its variable is logged, and a function not declaring it is still called and its variable appears in the output.
- C2-AC6c: A network without `n.meta["resources"]["energy_totals"]`, with `config["energy"]["energy_totals_year"] = 2019` and a `resources/energy_totals.csv` that (a) is not valid CSV, (b) has no column `year`, (c) has no column `country`, or (d) has the 2019 rows but no column `total international aviation`: one `WARNING` naming the network and the error (for (d): the missing column) is logged, a function declaring `energy_totals` is not called (with a `WARNING` naming its variable), a function not declaring it is called and its variable appears in the output, and no exception is raised.
- C2-AC6b: A network with `n.meta["resources"]["energy_totals"]` and no CSV: a function declaring `energy_totals` receives the table from `n.meta` (index `country`). A network without that entry, with `config["energy"]["energy_totals_year"] = 2019` and a CSV with years 2018–2020: the function receives exactly the 2019 rows, indexed by `country`. A network whose `n.meta["resources"]["energy_totals"]` lacks the column `total domestic navigation`, with a complete CSV: the function is not called (no fallback to the CSV), one `WARNING` names the network and the missing column, and no exception is raised.
- C2-AC6d: An energy totals table (from `n.meta` or the CSV) with rows `AT`, `DE` and `XK`, where `XK` has NaN in `total domestic aviation`: a function declaring `energy_totals` receives a table with exactly the rows `AT` and `DE`, exactly one `WARNING` names the network and `XK`, and no exception is raised (SC-49).
- C2-AC6e: The table of C2-AC6d and a network with a non-zero `kerosene for aviation` Load at an `XK` location: `Final Energy [by Sector]|Transportation` appears in the output for every location, including `AT` and `XK`; the `XK` aviation demand is weighted by the mean of `d_aviation(AT)` and `d_aviation(DE)`; one `WARNING` names `aviation`, `XK` and the mean; no exception is raised (D4, OQ-44; previously: variable skipped, SC-49).
- C2-AC6f (`utils.apply_domestic_share`): a table with `AT` (domestic 1, international 3 → 0.25), `DE` (domestic 3, international 1 → 0.75) and `FR` (domestic 0, international 0) and non-zero demand at `AT1`, `XK1`: `AT1` is multiplied by 0.25, `XK1` by 0.5 (`FR` left out of the mean), one `WARNING` names `XK` and 0.5; a row 0 in every snapshot at a location of a country without a row gives 0 and no `WARNING`. A table where every country has a denominator of 0 for `kind`, or an empty table, with non-zero demand at `XK1` → `utils.MissingInputError` naming `kind`. Navigation separately, with navigation columns `AT` (domestic 1, international 9 → 0.1), `DE` (domestic 1, international 1 → 0.5) and `FR` (domestic 0, international 0), the aviation columns as above, and `kind="navigation"`: `XK1` is multiplied by 0.3 (navigation mean, not the aviation mean 0.5), one `WARNING` names `navigation`, `XK` and 0.3. Same for a `pd.Series` and a `pd.DataFrame` with snapshots as columns (D4, OQ-44).
- C2-AC7: With `industry_non_energy_shares_path` pointing to a CSV with rows `(AT, Natural Gas, 2023, 0.12)` and `(AT, Natural Gas, 2024, 0.10)`: a function declaring `industry_non_energy_shares` receives a table with index (`country`, `carrier`) whose value at `(AT, Natural Gas)` is `0.10`. With `industry_non_energy_shares_year: 2023` the value is `0.12`; with `industry_non_energy_shares_year: 2019` → `ValueError` naming the file and `2019`. A row with `country = EU27_2020` is not in the table. A CSV with a row `(EL, Oil, 2024, 0.36)` → `ValueError` asking to regenerate the file. A CSV whose 2024 rows have no `Coal` row, with `industry_non_energy_shares_year: 2024` → `ValueError` naming `Coal` and `2024`. A CSV with two rows `(AT, Oil, 2024, …)`, with `industry_non_energy_shares_year: 2024` → `ValueError` naming the file.
- C2-AC8: Without `industry_non_energy_shares_path` (or with a path that does not exist): a function declaring `industry_non_energy_shares` is not called, one `WARNING` at initialisation and one `WARNING` naming its variable are logged, and a function not declaring it is still called. A CSV with `non_energy_share = 1.2`, an empty `non_energy_share` in a selected row, or without the column `non_energy_share`, raises `ValueError` at initialisation naming the file. If no selected function declares `industry_non_energy_shares`, a missing `industry_non_energy_shares_path` logs no `WARNING`. An existing but empty (0 bytes) shares file raises no exception: one `WARNING` at initialisation names the file and the read error, and a function declaring `industry_non_energy_shares` is not called.
- C2-AC8c: `industry_non_energy_shares_path: ""` and `industry_non_energy_shares_path: "  "` behave like a missing key (no exception). Without `industry_non_energy_shares_path`, `industry_non_energy_shares_year: abc` and an empty `industry_non_energy_shares_year:` both initialise without error. With a valid shares file, an empty `industry_non_energy_shares_year:` gives the same table as `latest`, and `industry_non_energy_shares_year: abc` raises `ValueError` naming the key.
- C2-AC8b: A network whose `n.meta["resources"]` provides the physical method (mocked availability check) and no `industry_non_energy_shares_path`: a function declaring `industry_non_energy_shares` is called and no skip `WARNING` is logged; in the same run, a second network without the physical method gets the variable skipped with a `WARNING` naming its year.
- C2-AC9: With two networks and a single mapped variable whose function declares `config`, both networks without `n.meta` and without `configs/` (so the variable is skipped for both): `calculate_variables_values` raises `RuntimeError` naming the networks folder, for `aggregate_per_year: true` and `false`, and no output file is written. With a second mapped variable that does not declare `config`, no `RuntimeError` is raised.

---

## C3 Variable selection

**Requirements**
1. `definitions_path: <folder>` → the evaluated variables are the variables of `nomenclature.DataStructureDefinition(<folder>)` that have an entry in the mapping file, in the order of the definitions.
   - Definition variables without a mapping entry are skipped without warning: the definitions intentionally cover more variables than are implemented.
   - Mapping entries whose variable is not in the definitions are not evaluated; this SHOULD be logged once as `WARNING` at initialisation listing those variables (OQ-7).
   - Units are converted to the definition units if `convert_units: true` (C9).
2. `definitions_path: false` (YAML bool `false` or string `"false"`, case-insensitive) → every variable in the mapping file is evaluated, in file order. No unit conversion takes place, independent of `convert_units`.
3. Each selected variable is evaluated once per investment year.

**Sources:** `Network_Processor.calculate_variables_values`, `_uses_definitions`, class docstring; `README.md` "Mapping File"; `CLAUDE.md` "Key Implementation Notes".

**Acceptance criteria**
- C3-AC1: With definitions `{A, B, C}` and mapping `{A, B}`, exactly `A` and `B` are evaluated.
- C3-AC2: With `definitions_path: false` and mapping `{A, D}`, exactly `A` and `D` are evaluated and units are not converted (output unit equals the `UNITS_MAPPING`-normalised PyPSA unit).
- C3-AC3: `definitions_path: "False"` behaves like `definitions_path: false`.
- C3-AC4: With definitions `{A}` and mapping `{A, D}`, `D` is not evaluated and a `WARNING` naming `D` is logged.

---

## C4 Mapping file

**Requirements**
1. The mapping file is a YAML mapping from `<IAMC variable>` (string) to an entry in one of two forms (owner decision, aggregation classes):
   - short form `<IAMC variable>: <function name>` (string), equivalent to `{function: <function name>, aggregation: flow}`;
   - long form `<IAMC variable>: {function: <function name>, aggregation: <class>}` with `<class>` ∈ {`flow`, `stock`, `intensive`} (item 5). The key `aggregation` MAY be omitted (default `flow`); `function` is required.

   Default: `pypsa_validation_processing/configs/mapping.default.yaml`; override via `mapping_path`.
2. A missing mapping file MUST raise `FileNotFoundError`. A file that is empty, not a mapping, or has an entry that is neither of the forms in item 1 (missing `function`, unknown key, `aggregation` not one of the three classes) MUST raise `ValueError` naming the variable. (SC-6, SC-21)
3. Every function name SHOULD follow the naming convention of `README.md` ("Naming Convention"): `|` → `__`, space → `_`, other special characters removed.
4. Every function name of a variable selected for evaluation (C3) MUST exist in `pypsa_validation_processing/statistics_functions.py`.
   - The check MUST happen during initialisation, before any network is read (P5 "early").
   - A missing function is a configuration error: `Network_Processor` MUST raise `ValueError` naming the variable and the function. (Owner decision, second review round; replaces the earlier "warn and skip"; SC-6)
5. **Aggregation classes.** The aggregation class of a variable determines how values are aggregated over time (inside the statistics function, C6) and over regions and extra index levels (in `Network_Processor`, C8):

   | Class | Typical quantities (examples) | Over time (`aggregate_per_year=True`, C6) | Over regions and extra index levels (C8) |
   |---|---|---|---|
   | `flow` | energy (`MWh`), emissions (`t`), total costs (`EUR`) | sum over snapshots, weighted by snapshot weightings | sum |
   | `stock` | capacity (`MW`), storage volume (`MWh`) | end-of-year value; no sum over snapshots | sum |
   | `intensive` | prices (`EUR/MWh`), specific investment costs (`EUR/kW`) | weighted mean over snapshots, computed by the function | weighted mean with the weights returned by the function |

   The class is a property of the variable, not of the function: the same function MAY in principle serve variables of different classes, but the declared class MUST match what the function returns (C6.10–C6.12).

**Sources:** `configs/mapping.default.yaml`; `Network_Processor._read_mappings` (short and long form since PR #119), `_validate_mapped_functions`; `README.md` "Mapping File", "Naming Convention".

**Acceptance criteria**
- C4-AC1: A non-existing `mapping_path` raises `FileNotFoundError`; an empty mapping file raises `ValueError`.
- C4-AC2: With `definitions_path: false` and a mapping entry `X: does_not_exist`, constructing `Network_Processor` raises `ValueError` whose message contains `X` and `does_not_exist`, and `pypsa.NetworkCollection` is not constructed (mock asserts not called).
- C4-AC3: Every entry of `mapping.default.yaml` names an existing function in `statistics_functions.py`.
- C4-AC4: `X: f` and `X: {function: f}` both give class `flow` for `X`; `X: {function: f, aggregation: intensive}` gives class `intensive`.
- C4-AC5: Each of `X: {aggregation: flow}`, `X: {function: f, aggregation: mean}`, `X: {function: f, weight: g}` and `X: [f]` raises `ValueError` at initialisation naming `X`, and `pypsa.NetworkCollection` is not constructed.

---

## C5 Statistics function interface

**Requirements**
1. A statistics function is a module-level function in `statistics_functions.py` with signature
   ```python
   def <function_name>(
       n: pypsa.Network,
       aggregate_per_year: bool = True,
       config: dict | None = None,        # optional, only if needed
       energy_totals: pd.DataFrame | None = None, # optional, only if needed (C2.4)
       industry_non_energy_shares: pd.DataFrame | None = None, # optional, only if needed (C2.5)
   ) -> pd.Series | pd.DataFrame: ...
   ```
2. Every statistics function MUST declare `n` and `aggregate_per_year` as its first two parameters (owner decision, second review round). `n` receives one `pypsa.Network` (one investment year), not the collection.
3. `Network_Processor` MUST always call a statistics function with `n` and `aggregate_per_year` (the configured value).
4. `config`, `energy_totals` and `industry_non_energy_shares` are optional parameters. `Network_Processor` MUST pass them as keyword arguments only if the function's signature declares them (`inspect.signature`).
5. Further parameters MAY be added; they MUST have defaults, and `Network_Processor` never passes them.
6. The signature of every function selected for evaluation MUST be checked during initialisation. A function that does not declare `n` and `aggregate_per_year` as its first two parameters, or has a parameter other than `n` without default, is a configuration error: `ValueError` naming the variable and the function (P5).
7. Type hints in the signature and a NumPy-style docstring are required (`CLAUDE.md` "Code Style").

**Sources:** `Network_Processor._execute_function_for_variable` (l.384-398); `README.md` "Function Signature (fixed)"; `statistics_functions.py` module docstring.

**Acceptance criteria**
- C5-AC1: `f(n, aggregate_per_year=True)` receives the configured `aggregate_per_year` (test with `true` and `false`) and no other keyword arguments; `f(n, aggregate_per_year=True, config=None)` additionally receives the network config of its year (C2.3); `f(n, aggregate_per_year=True, energy_totals=None)` additionally receives the energy totals table of its year (C2.4); `f(n, aggregate_per_year=True, industry_non_energy_shares=None)` additionally receives the shares table (C2.5).
- C5-AC2: Mapping a variable to `f(n)` (no `aggregate_per_year`), or to `f(n, aggregate_per_year=True, x)` (`x` without default), raises `ValueError` at initialisation naming the variable and `f`.
- C5-AC3: For every public function defined in `statistics_functions.py`, the first two parameters are `n` and `aggregate_per_year`, and all parameters except `n` have defaults.

---

## C6 Statistics function output

**Requirements**
1. `aggregate_per_year=True` → MUST return a `pd.Series` with a `pd.MultiIndex` containing at least the levels `location` and `unit`. Values are the yearly values according to the variable's aggregation class (C4.5, items 10–12).
2. `aggregate_per_year=False` → MUST return a `pd.DataFrame` (not a `pd.Series`) whose columns are snapshot timestamps of `n` and whose index is a `pd.MultiIndex` containing at least `location` and `unit`.
3. Additional index levels MAY be present; they are aggregated in post-processing according to the aggregation class (C8). The level name `quantity` is reserved for `intensive` variables (item 12).
4. Values MUST be of a numeric dtype. NaN and zero are valid values; a result whose values are all zero or all NaN is valid (owner decision, second review round).
5. `unit` values MUST be valid PyPSA units per C9.1: non-empty strings that are keys of `utils.UNITS_MAPPING`. Examples are `MWh_el`, `MWh_LHV`, `MWh_th`, `t_co2`, `land transport`; the list is not exhaustive, further units of pypsa-eur / PyPSA-AT networks are added to `UNITS_MAPPING`. A unit MAY have the same name as a carrier of the evaluated network (`n.carriers.index`); this is not an error (owner, PR #127 review 2026-11-03). A statistics function MAY return raw units as pypsa returns them (e.g. `land transport`, D7); normalisation is post-processing in `Network_Processor` (C8 step 2, C9.1). A function MAY also normalise units itself via `UNITS_MAPPING`; it MUST do so before it sums flows of different units within one row. Normalised units such as `MWh` are keys of `UNITS_MAPPING` and therefore valid (owner decision, 2026-10-07; resolves OQ-15).
6. `location` values MUST be non-empty values of `n.buses.location` of the evaluated network (e.g. `AT1`). The function MUST NOT aggregate to country level (C8 does this).
7. The result MUST contain at least one row (A-4). Item 13 states how a function meets this when none of its carriers is present.
8. A result is invalid **only if its structure is incorrect**, i.e. it violates one of items 1, 2, 4–7 and the structural parts of items 10–12 (presence and values of the `quantity` level). Values themselves (zero, NaN, sign, magnitude) are not checked here, with the exception of negative weights (item 12).
9. `Network_Processor` MUST validate every result against item 8. An invalid result MUST abort the run with an exception whose message names the variable and the violation (P5, owner decision). (SC-8)
10. **`flow`**: the yearly value is the sum over all snapshots, weighted by the snapshot weightings (`n.snapshot_weightings.objective`, as applied by `n.statistics` with `groupby_time=True`). Note: pypsa 1.1.2 weights `n.statistics.energy_balance(…, groupby_time=True)` with `n.snapshot_weightings.generators`, not `.objective`; both are identical in PyPSA-AT networks (A-9), so a function MAY use `groupby_time=True` and MUST NOT weight by hand (PR #146 review, 2026-11-10). With `aggregate_per_year=False`, each snapshot column MUST hold the values as returned by `n.statistics(…, groupby_time=False)`, i.e. **not** multiplied by the snapshot weighting, and the `unit` labels MUST be kept as pypsa returns them (e.g. `MWh_el`) (owner decision, 2026-10-07; resolves OQ-13). Reason: the output units must match the units of the common definitions (`sister_packages/energy-scenarios-at-workflow/definitions/`, out of scope, P3).
    - Note: for snapshot weightings ≠ 1 these values are power per snapshot (`MW`) although labelled `MWh_*` (pypsa docs for `groupby_time`: "With False the time series is given in MW"; checked 2026-10-07 with pypsa 1.1.2 on a 6-hourly network). This is intended and MUST NOT be corrected by the function or by `Network_Processor`.
    - The result MUST NOT have a `quantity` level.
11. **`stock`**: the yearly value is the end-of-year value of the investment year, typically read from static component data (e.g. `p_nom_opt`) and not summed over snapshots. With `aggregate_per_year=False`, each snapshot column holds the value at that snapshot if time-variant data is available; otherwise every column holds the yearly value. The result MUST NOT have a `quantity` level.
12. **`intensive`**: the result MUST have an index level `quantity` with exactly the values `value` and `weight`; every row with `quantity = value` MUST have a row with `quantity = weight` and identical other index labels, and vice versa (the weight row carries the same `unit` label as its value row).
    - `value` rows hold the intensive quantity (e.g. `EUR/MWh`). `weight` rows hold the non-negative weight for aggregation, e.g. the energy volume the price applies to; a negative weight is a structural error. A weight MAY be NaN where the quantity the value refers to does not exist at the location (e.g. no priced Load, item 13). Which weight is used is part of the variable spec.
    - Where the weight is `0.0` or NaN, the `value` MUST be NaN (per location, and per snapshot with `aggregate_per_year=False`): an intensive value without weight is undefined, and `0.0` is a valid value (e.g. a price of `0.0` in a snapshot) (owner, PR #148 review 2026-11-06, A-5).
    - `weight` rows follow the same convention as `flow` values (C6.10): with `aggregate_per_year=False`, wₜ is the value per snapshot as returned by `n.statistics(…, groupby_time=False)` (e.g. withdrawal in `MW`), **not** multiplied by the snapshot weighting gₜ (`n.snapshot_weightings.objective`).
    - With `aggregate_per_year=True`, the `weight` row is Σₜ wₜ·gₜ, i.e. the yearly value as returned by `n.statistics(…, groupby_time=True)` (e.g. `MWh`), and the `value` row is the weighted mean Σₜ vₜ·wₜ·gₜ / Σₜ wₜ·gₜ.
    - In PyPSA-AT networks, gₜ is constant over time (owner statement, 2026-10-07). The value row then equals Σₜ vₜ·wₜ / Σₜ wₜ, which is the weighted-price formula of pypsa-de (`export_ariadne_variables.py::get_prices`, e.g. l.3626-3634, and `price_load`, l.3378-3402), so that logic can be ported as-is (P6). Cost-based prices that divide annual costs by weighted energy (`costs_gen_generators`, `costs_gen_links`, l.3405-3500) fit the yearly `weight` row in `MWh` directly.
    - The function computes both; `Network_Processor` never aggregates over time.
13. **Every location present**: the result MUST contain every location of the network, i.e. every non-empty unique value of `n.buses.location` (owner decision, 2026-10-07), including the copperplate pseudo-location `EU`, which `Network_Processor` drops afterwards (C8.7, OQ-17). A location in which none of the carriers (or components) that the function evaluates is present MUST get the value `0.0` and, with `aggregate_per_year=False`, `0.0` for every snapshot; it MUST NOT be missing from the result:
    - such a location gets one row with index levels `location` and `unit` only (plus `quantity` for `intensive`); the `unit` is the normalised unit of the variable spec (template section 3), a key of `UNITS_MAPPING` (item 5);
    - `aggregate_per_year=False`: the columns are all snapshots of `n`, as for every other row (item 2);
    - `intensive`: the `value` row is NaN (item 12); the `weight` row is NaN if the weighted quantity does not exist at the location (e.g. no priced Load) and `0.0` if it exists with zero volume; the variable spec states which case applies. After region aggregation a group without weight is NaN (C8.2, A-5);
    - a location whose carriers are present but whose yearly value is `0.0` MUST NOT be dropped either (e.g. by `n.statistics(…, groupby_time=True)`, which drops all-zero rows); the set of locations MUST be the same for both values of `aggregate_per_year` (C6-AC3);
    - the case "none of the carriers is present in `n` at all" is the special case in which every location gets `0.0`; it therefore never yields an empty result (item 7);
    - example: in `base_s_adm__none_2040.nc`, the coal withdrawal of `AT13` is `0.0` over the year; the result for `Final Energy [by Carrier]|Coal` still has an `AT13` row with `0.0` for both values of `aggregate_per_year`; a 2020 network without any `H2` carrier gives, for a `flow` variable on hydrogen, `(AT1, MWh): 0.0`, `(AT2, MWh): 0.0`, … for every location.

**Sources:** `CLAUDE.md` "Function Architecture (Critical)", "Local debugging", "Testing Rules"; `README.md` "Return format rules"; `Network_Processor._validate_result`, `_invalid_result_labels`, `_invalid_quantity_level` (PR #118, PR #119).

**Acceptance criteria**
- C6-AC1 (per statistics function, in `tests/test_statistics_functions.py`): with `aggregate_per_year=True` the result
  - is a `pd.Series` with a `pd.MultiIndex` and `{"location", "unit"} ⊆ set(result.index.names)`;
  - has at least one row and a numeric dtype (`pd.api.types.is_numeric_dtype`);
  - has only `unit` values that are non-empty keys of `UNITS_MAPPING` (C9.1);
  - has only `location` values contained in `n.buses.location` of the mock network and none empty.
- C6-AC2 (per statistics function): with `aggregate_per_year=False` the result
  - is a `pd.DataFrame` (not a `pd.Series`) with a `pd.MultiIndex` and `{"location", "unit"} ⊆ set(result.index.names)`;
  - has exactly the snapshots of `n` as columns, in the order of `n.snapshots` (C6.2, C6.13), at least one row, and only numeric column dtypes (tests: `_check_c6_format` since PR #154 and PR #158);
  - fulfils the `unit` and `location` checks of C6-AC1.
- C6-AC3: For one function and the same network, the `True` result follows from the `False` result according to the class (per statistics function, in `tests/test_statistics_functions.py`):
  - `flow`: the sum over the columns of the `False` result, each column multiplied by its snapshot weighting (`n.snapshot_weightings.objective`), equals the `True` result (C6.10), tested on a network with snapshot weighting ≠ 1;
  - `stock`: the last column of the `False` result equals the `True` result;
  - `intensive`: for each row, the `True` `weight` equals the sum over the columns of the `False` `weight` row, each column multiplied by gₜ (as for `flow`), and the `True` `value` equals Σₜ vₜ·wₜ·gₜ / Σₜ wₜ·gₜ computed from the `False` `value` and `weight` rows.
- C6-AC4: `Network_Processor` raises an exception naming the variable and the violation when a function returns, for `aggregate_per_year=True`:
  - a Series with zero rows;
  - a Series without `location` level, or without `unit` level, or with a flat index;
  - a Series of dtype `object` with string values;
  - a Series with unit `""` or `"foo"`;
  - a Series with location `""` or `"XX9"` (not in `n.buses.location`);
  - a `pd.DataFrame`;
  - for a `flow` or `stock` variable: a Series with a `quantity` level;
  - for an `intensive` variable: a Series without `quantity` level; with a `quantity` value other than `value`/`weight`; with a `value` row lacking its `weight` row; with a negative weight;

  and, for `aggregate_per_year=False`:
  - a `pd.Series`;
  - a DataFrame without `location` level;
  - a DataFrame with columns that are not snapshots of `n`;
  - a DataFrame with a non-numeric column.
- C6-AC6 (per statistics function, in `tests/test_statistics_functions.py`): on a mock network with two locations, where only the first holds the function's carriers, the result for both values of `aggregate_per_year` fulfils C6-AC1 / C6-AC2, contains both locations, and the second location has the value `0.0` (for `False`: in every snapshot column). On a mock network that contains none of the function's carriers, every location of `n.buses.location` is present with `0.0` (C6.13). For an `intensive` function, `0.0` reads "value NaN", with the weight of the variable spec (C6.12, C6.13).
- C6-AC5: `Network_Processor` does **not** raise for a structurally valid Series whose values are all `0.0`, nor for one whose values are all NaN; the variable appears in the output (all-NaN rows MAY be dropped by pyam, see OQ-12).

---

## C7 Function independence

**Requirements**
1. A statistics function MUST NOT call or import another statistics function.
2. Shared logic MUST live in `utils.py`. Helpers in `utils.py` MAY call other `utils.py` helpers.
3. `utils.py` MUST NOT import from `statistics_functions.py`.

**Sources:** `CLAUDE.md` "Function Architecture (Critical)"; `docs/contributing.md` "Function Architecture".

**Acceptance criteria**
- C7-AC1: Parsing `statistics_functions.py` with `ast`, no function body references the name of another function defined in that module.
- C7-AC2: `utils.py` contains no import of `statistics_functions`.

---

## C8 Aggregation (in `Network_Processor`)

The country of a location is its first two characters (`AT1` → `AT`). "Aggregate" in the table means the class-specific operation of item 2 (sum for `flow` and `stock`, weighted mean for `intensive`).

| `aggregation_level` | `country: <code>` (e.g. `AT`) | `country: all` |
|---|---|---|
| `country` | keep locations starting with `<code>`, aggregate them into one row per `(variable, unit)`; region label = `<code>` | aggregate per country prefix (`AT1 → AT`, `DE2 → DE`); one row per `(variable, country, unit)`; region label = country code |
| `region` | keep only locations starting with `<code>`; one row per `(variable, location, unit)`; region label = location | keep all locations; one row per `(variable, location, unit)` |

**Post-processing order.** After a statistics function has returned a valid result (C6.9), `Network_Processor` MUST apply these steps in this order:

1. **Aggregation** by the table below and over extra index levels (item 2), grouped by the **raw PyPSA unit labels** (`MWh_el` and `MWh_th` stay separate rows).
2. **Unit label normalisation** via `UNITS_MAPPING` (C9.1).
3. **Re-groupby** by region label (and `quantity` for `intensive`) and normalised unit, with the same class-specific operation as in step 1 (item 2).
4. **Unit conversion** (C9.2), if configured. It is always the last transformation of values.

**Requirements**
1. Aggregation MUST follow the table and the post-processing order above.
2. Index levels other than `location`, `unit` and `quantity` MUST be aggregated according to the aggregation class (C4.5), in the same step as locations:
   - `flow`, `stock`: sum.
   - `intensive`: weighted mean, value = Σ vᵢ·wᵢ / Σ wᵢ over all rows i of a group, using the `weight` row paired with each `value` row (C6.12). The `weight` of the aggregated row is Σ wᵢ, so that step 3 of the post-processing order can repeat the weighted mean. For time series this is done per snapshot column. If Σ wᵢ = 0 (e.g. a region without any of the carriers, C6.13), the value is NaN, not `0.0`, and the weight is `0.0` (A-5, revised by the owner in the PR #148 review 2026-11-06: `0.0` is a valid price). A NaN value or NaN weight counts as `0.0` in Σ vᵢ·wᵢ and Σ wᵢ (owner, PR #119 review 2026-11-02, e.g. a carrier missing in one region); a group whose values and weights are all NaN therefore has Σ wᵢ = 0 and gives NaN. Consequence, intended (owner, PR #127 review 2026-11-03): a NaN value with a positive weight lowers the weighted mean (it counts as a value of `0.0`).
3. In `Network_Processor`, normalisation (step 2) MUST NOT happen before aggregation (step 1); units already normalised by the statistics function (C6.5) pass step 2 unchanged. Rows that share region label and normalised unit after step 2 MUST be combined in step 3 with the operation of item 2.
4. If `map_country_codes_to_names: true`, region labels MUST be mapped via `utils.REGION_MAPPING`; labels without entry stay unchanged.
5. A configured country without matching locations: behaviour open (OQ-9).
6. For `intensive` variables, `weight` rows MUST be dropped after step 3 (re-groupby); only `value` rows reach unit conversion and output. With `aggregation_level: region`, no aggregation over locations takes place, but extra index levels are still aggregated as in item 2.
7. **Copperplate pseudo-location `EU`.** The label `EU` has two meanings: as a location of `n.buses.location` it is the copperplate (this item); as a value of `country` it is the European Union, an aggregate of regions (item 8, C1.6). In pypsa-eur and PyPSA-AT networks, the location `EU` holds the copperplate buses (`EU oil`, `EU coal`, `EU methanol`, `EU oil primary`, `co2 atmosphere`, …) and the Links and Generators attached to them (e.g. `oil refining`, `import oil`). It is **not** the European Union. `Network_Processor` MUST drop all rows with location `EU` from every valid result (after the validation of C6.9, before step 1), for every `aggregation_level` and `country`. Values of the copperplate location `EU` therefore never reach the output (owner decision 2026-10-23, OQ-17). The region label `EU` can reach the output, but only as the aggregate of the member-state locations with `country: EU` (item 8); it never contains copperplate values (owner, PR #127 review 2026-11-03). The drop is not logged: it is deterministic and happens for nearly every network (owner, PR #120 review 2026-11-02; replaces the earlier "one `INFO` per network").
   - A result that has no rows left after the drop (it held only location `EU`) MUST be skipped for that network, without a log message: it gets no output row and is not post-processed (PR #120, `6182623`; confirmed by the owner, PR #127 review 2026-11-03). It counts as "no values" for C2.6: if this holds for every variable of every network, the `RuntimeError` of C2.6 is raised. A result conforming to C6.13 always has rows besides `EU` if the network has other locations.
   - Measured on `20261020_carbon_accounting_run`: `EU` is the only pseudo-location; with D1, only `Net Imports|Oil` is non-zero there (−fossil oil supply, 2025: oil refining 5877.6 TWh). The current (pre-spec) `Final_Energy_by_Carrier__District_Heat` returns non-zero values at `EU` (`AT_KN2040` 2020: 389.1 TWh, 2030: 66.0 TWh; PR #120 description). Cause (measured 2026-11-03): fuel withdrawals of `urban central {coal,lignite,oil} CHP` Links at the copperplate buses `EU coal`, `EU lignite`, `EU oil`; their `bus1` (electricity) and `bus2` (`urban central heat`) are regional. This violates D1.3 and disappears with the spec formula (SC-29, District Heat spec section 12).
8. **European Union (`country: EU`).** With `aggregation_level: country`, all locations whose country (first two characters) is one of the 27 member-state codes of C1.6 MUST be aggregated into one row per `(variable, unit)` with region label `EU` (mapped to `European Union` with `map_country_codes_to_names: true`). With `aggregation_level: region`, these locations MUST be kept, one row per location. Locations of non-member countries (e.g. `CH`, `NO`, `GB0`, `RS`) are not included; the pseudo-location `EU` never contributes (item 7). The country of a location is NOT matched by prefix `EU`.

**Sources:** `Network_Processor._aggregate_to_country`, `_filter_to_regions`, `_country_mask`, `_select_aggregation_result`, `_postprocess_statistics_result`, `_sum_over_groups`, `calculate_variables_values`, `structure_pyam_from_pandas`; `utils.COPPERPLATE_LOCATION`, `utils.EU_MEMBER_STATES` (PR #119, PR #120); `CLAUDE.md` "Aggregation behavior".

**Acceptance criteria**
- C8-AC1: Input `{(AT1, MWh): 1, (AT2, MWh): 2, (DE1, MWh): 4}`:
  - `country`/`AT` → one row `AT, MWh = 3`;
  - `country`/`all` → `AT = 3`, `DE = 4`;
  - `region`/`AT` → `AT1 = 1`, `AT2 = 2`;
  - `region`/`all` → `AT1 = 1`, `AT2 = 2`, `DE1 = 4`.
- C8-AC2: Input with an extra level `carrier` is summed over `carrier`.
- C8-AC3: `{(AT1, MWh_el): 1, (AT2, MWh_el): 4, (AT1, MWh_th): 2}` with `country`/`AT`: after step 1 `{(AT, MWh_el): 5, (AT, MWh_th): 2}`; after steps 2–3 one row `AT, MWh = 7`.
- C8-AC3b (`intensive`): `{(AT1, EUR/MWh_el): value 10, weight 1; (AT1, EUR/MWh_th): value 40, weight 2}` with `region`/`AT` → after step 1 two value rows (10 and 40); after steps 2–3 one row `AT1, EUR/MWh = 30` (= (10·1 + 40·2) / 3).
- C8-AC4: With `map_country_codes_to_names: true`, region `AT` becomes `Austria`; an unmapped label is unchanged.
- C8-AC5: The same input in time series form gives the same results per column.
- C8-AC6 (`intensive`): input `{(AT1, EUR/MWh, value): 10, (AT1, EUR/MWh, weight): 1, (AT2, EUR/MWh, value): 40, (AT2, EUR/MWh, weight): 2, (DE1, EUR/MWh, value): 5, (DE1, EUR/MWh, weight): 1}`:
  - `country`/`AT` → one row `AT, EUR/MWh = 30` (= (10·1 + 40·2) / 3);
  - `country`/`all` → `AT = 30`, `DE = 5`;
  - `region`/`AT` → `AT1 = 10`, `AT2 = 40`;
  - in every case the output contains no `weight` rows and no `quantity` level.
- C8-AC7 (`intensive`): an extra level `carrier` with `(AT1, gas): value 20, weight 1` and `(AT1, oil): value 50, weight 0` gives `AT1 = 20` with `region`/`AT`; a group whose weights are all 0 or NaN gives the value NaN (weight `0.0`), not `0.0` (A-5).
- C8-AC8 (`stock`): `{(AT1, MW): 100, (AT2, MW): 50}` with `country`/`AT` → `AT, MW = 150`, identical to `flow`.
- C8-AC9: Input `{(AT1, MWh): 1, (DE1, MWh): 2, (CH, MWh): 4, (EU, MWh): -8}`: with `country`/`all` → `{AT: 1, DE: 2, CH: 4}`, no `EU` row; with `country`/`EU` → `{EU: 3}`; with `region`/`EU` → `{AT1: 1, DE1: 2}`. No log message about the drop is required.
- C8-AC9b: A variable whose result holds only the location `EU` is absent from the output and does not raise; another variable of the same network appears normally. If it is the only mapped variable, `calculate_variables_values` raises the `RuntimeError` of C2.6.
- C8-AC10: With `country`/`EU` and `map_country_codes_to_names: true`, the region label is `European Union`, and its value excludes the pseudo-location `EU`.

---

## C9 Unit conversion

**Requirements**
1. **Unit validation and normalisation.** Normalisation is step 2 of the post-processing order (C8): after aggregation, before re-groupby and conversion.
   - Before aggregation (as part of result validation, C6.5), every raw `unit` value MUST be checked. A non-string, an empty (or whitespace-only) string, and a value that is not a key of `UNITS_MAPPING` MUST be rejected with `ValueError` naming variable and value. A key of `UNITS_MAPPING` is valid even if a carrier of the evaluated network (`n.carriers.index`) has the same name: carriers and units may share a name (owner, PR #127 review 2026-11-03; SC-46).
   - `utils.UNITS_MAPPING` maps physical PyPSA units and the bus unit labels used by pypsa-eur / PyPSA-AT to physical units. The key `""` is not allowed. `land transport` → `MWh` is a permanent key (owner, PR #123 review 2026-11-02: "important unit in pypsa-eur"): it is the `unit` attribute of the `land transport oil` buses (`sister_packages/pypsa-de/scripts/prepare_sector_network.py::add_ice_cars` l.2751-2757, `unit="land transport"`); the flow it labels is fuel energy (LHV, D7). Statistics functions MAY return it as raw unit; a relabelling to `MWh_LHV` is not required (owner, PR #127 review 2026-11-03, OQ-29). `Network_Processor` normalises it to `MWh` in step 2 (C8), after the function. (SC-9)
   - Every valid PyPSA unit is then normalised via `UNITS_MAPPING` (e.g. `MWh_el`, `MWh_th`, `MWh_LHV` → `MWh`; `t_co2` → `t`).
   - A unit that is not a key of `UNITS_MAPPING` MUST raise `ValueError` naming variable and unit; it MUST NOT become NaN. (SC-9)
2. **Conversion.** Conversion is step 4 of the post-processing order (C8), the last transformation of values. If `convert_units: true` and definitions are used (C3), each variable MUST be converted with `pyam.IamDataFrame.convert_unit(current, to)` from the normalised unit to the unit in the definitions (pint with the `iam-units` registry). If both are equal, no conversion takes place.
3. If a definition lists several units (e.g. `unit: [ TJ, TWh ]` in `definitions/variable/trade.yaml`), the first one is used. A unit list that cannot be parsed MUST raise `ValueError`; there is no fallback unit. (SC-10) A bracketed unit string without comma is a list as well: `"[TJ]"` is a single-element list and MUST give `TJ`; the empty list `"[]"` MUST raise `ValueError` naming the variable. Neither is used literally as target unit (owner, PR #127 review 2026-11-03; SC-43).
4. If a variable has several definition entries, the first one is used and a `WARNING` is logged.
5. Errors (each MUST raise an exception naming the variable):
   - always: variable without unit → `ValueError`; several units for one variable after normalisation → `ValueError`. The check is per result, i.e. per variable and investment year (PR #123). Different units of one variable in different investment years are allowed if no conversion applies (`convert_units: false` or `definitions_path: false`); with conversion, every year is converted to the definition unit (owner, PR #127 review 2026-11-03, OQ-32: no cross-year check);
   - only when conversion applies (C9.2: `convert_units: true` and definitions used): definition without unit → exception; unit not convertible → `ValueError`.

   A variable missing from the definitions never reaches this step (C3.1); with `definitions_path: false`, no definition-related check takes place (C3.2, C9.6).
6. If `convert_units: false` or `definitions_path: false`, output units are the normalised PyPSA units.

**Sources:** `Network_Processor._invalid_result_labels`, `_map_unit_level`, `_sum_over_groups`, `_convert_units_to_common_definitions`, `_get_unit_from_common_definitions` (PR #123); `utils.UNITS_MAPPING`; `sister_packages/pypsa-de/scripts/prepare_sector_network.py::add_ice_cars` (bus unit `land transport`); `definitions/variable/*.yaml`; https://pyam-iamc.readthedocs.io/en/stable/ (`convert_unit`).

**Acceptance criteria**
- C9-AC1: A result with unit `MWh_el` for a variable defined in `TJ` is output as `TJ` with value × 0.0036 (1 MWh = 3.6 GJ).
- C9-AC2: A result with unit `foo` (not in `UNITS_MAPPING`) raises `ValueError` containing `foo`.
- C9-AC2b: A result with unit `""` raises `ValueError` naming the variable, and no row with unit `MWh` is produced from it. A result with unit `land transport` on a mock network that also has a carrier `land transport` does not raise and is normalised to `MWh` (SC-46).
- C9-AC2c: `UNITS_MAPPING` contains no key `""`; it contains `"land transport": "MWh"`. A result with unit `land transport` is valid and normalised to `MWh` by `Network_Processor`, whether or not the network has a carrier of that name.
- C9-AC3: For a definition `unit: [ TJ, TWh ]`, the output unit is `TJ`.
- C9-AC3b: For a definition unit string `"[TJ]"` the target unit is `TJ`; for `"[]"` a `ValueError` naming the variable is raised (SC-43).
- C9-AC4: A variable with rows in `MWh` and `t` in one result raises `ValueError`. With `convert_units: false`, a variable in `MWh` for 2030 and in `t` for 2040 does not raise; the output holds both units.
- C9-AC5: A unit pair without conversion (e.g. `t` → `TJ`) raises `ValueError`.
- C9-AC6: With `convert_units: false`, a `MWh_el` result is output as `MWh`.

---

## C10 Output

**Requirements**
1. **Data structure.** The result MUST be a `pyam.IamDataFrame` with IAMC index `model, scenario, region, variable, unit`; `model` = `model_name`, `scenario` = `scenario_name`, `region` = country or region label (C8).
2. **Output directory.** `output_path` is always a directory (default: repository-root `resources/`, see [configuration.md](configuration.md)). It MUST be created if it does not exist. (SC-1)
3. **Path tokens.** In file and folder names, whitespace runs in `model_name`, `scenario_name` and `country` are replaced by `_`; leading/trailing whitespace is removed. `_<country>` is omitted for `country: all`. `<level>` is the value of `aggregation_level` (`country` or `region`) and is always part of the name, so that runs that differ only in `aggregation_level` do not overwrite each other (owner decision, review; SC-22).
4. **Yearly output** (`aggregate_per_year: true`): one file `<output_path>/PYPSA_<model>_<scenario>_<level>[_<country>].xlsx`; year columns are integers (investment years).
5. **Time series output** (`aggregate_per_year: false`): folder `<output_path>/PYPSA_timeseries_<model>_<scenario>_<level>[_<country>]/` with one file per investment year `PYPSA_<model>_<scenario>_<level>[_<country>]_<year>.xlsx`.
   - Columns are timezone-aware timestamps. Timezone-naive snapshots are labelled UTC (`+00:00`, `tz_localize`, no shift of the clock time); timezone-aware snapshots keep their timezone, without conversion (owner, PR #124 review 2026-11-02).
   - The year of every snapshot timestamp is replaced by the investment year (e.g. `2019-01-01 00:00` → `2050-01-01 00:00`). Leap-day handling is open (OQ-5).
6. **Excel layout.** Files are written with `pyam.IamDataFrame.to_excel` defaults (pyam 3.2): sheet `data` with all IAMC dimensions and sheet `meta`.
7. Existing files with the same name are overwritten. With the naming of items 3–5, this happens only for runs with identical `output_path`, `model_name`, `scenario_name`, `aggregation_level`, `country` and `aggregate_per_year`.

**Sources:** `Network_Processor.structure_pyam_from_pandas`, `write_output_to_xlsx`, `_output_name`, `_sanitize_path_token`, `calculate_variables_values` (PR #124); `format_timestamps` (tz-aware columns kept unchanged, tz-naive localised to `+00:00`); `README.md` "Output behavior"; owner decisions in the kick-off.

**Acceptance criteria**
- C10-AC1: Without `output_path` and without `aggregation_level`, the yearly file is written to `<cwd>/resources/PYPSA_<model>_<scenario>_country_<country>.xlsx`.
- C10-AC2: With `output_path: out` (not existing), `out/` is created and contains the file.
- C10-AC3: `model_name: "Pypsa-AT v1.0"`, `scenario_name: "KN 2040"`, `aggregation_level: country`, `country: AT` → file name `PYPSA_Pypsa-AT_v1.0_KN_2040_country_AT.xlsx`; with `country: all` → `PYPSA_Pypsa-AT_v1.0_KN_2040_country.xlsx`; with `aggregation_level: region`, `country: AT` → `PYPSA_Pypsa-AT_v1.0_KN_2040_region_AT.xlsx`.
- C10-AC4: Time series for investment years 2030 and 2040 → folder `PYPSA_timeseries_<model>_<scenario>_<level>_<country>/` with files `PYPSA_<model>_<scenario>_<level>_<country>_2030.xlsx` and `…_2040.xlsx`.
- C10-AC5: Reading a yearly file with `pyam.IamDataFrame(path)` gives integer years and the configured model and scenario.
- C10-AC6: A time series column for the timezone-naive snapshot `2019-03-01 12:00` in investment year 2050 is `2050-03-01 12:00+00:00`; for the timezone-aware snapshot `2019-03-01 12:00+01:00` it is `2050-03-01 12:00+01:00`.
- C10-AC7: The written workbook contains the sheets `data` and `meta`.
- C10-AC8: Two runs into the same `output_path` with identical config except `aggregation_level` (`country`, then `region`) leave two yearly files (resp. two time series folders), and the first file is unchanged after the second run.

---

## C11 External dependencies

The package relies on the following behaviour. A dependency update that changes it is a breaking change and MUST be checked against this list. Versions: [constitution/tech-stack.md](constitution/tech-stack.md).

| Dependency | Relied-on behaviour | Used in |
|---|---|---|
| `pypsa` | `pypsa.NetworkCollection(list_of_paths)` reads `.nc` files; indexing yields `pypsa.Network`; `len()` gives the number of networks. | `_read_pypsa_network_collection`, `calculate_variables_values` |
| `pypsa` | In PyPSA-AT networks, `n.meta["wildcards"]["planning_horizons"]` (or `["horizon"]`) holds the investment year, and `n.meta` holds the run config and `n.meta["resources"]["energy_totals"]`; the run config in `n.meta` is merged over `configs/config*<year>.yaml` (meta wins, C2.3); networks without `n.meta` (e.g. pypsa-eur) fall back to the file name and the results-folder files (C2.2–C2.4). | `calculate_variables_values` |
| `pypsa` | `n.statistics.<metric>(…, groupby=[…, "location", "unit"], nice_names=False, groupby_time=…)` returns a Series (time-aggregated) or DataFrame (snapshots as columns) with the requested index levels; filters `components`, `carrier`, `bus_carrier`, `direction`, `at_port`; metrics used: `energy_balance`, `supply`, `withdrawal`, `transmission`. | statistics functions; `utils.statistics_kwargs*`; https://docs.pypsa.org/latest/api/networks/statistics/ |
| `pypsa` (1.1.2, measured 2026-11-03) | Two limits the helpers work around: `supply` / `energy_balance` grouped by `name` without `bus_carrier` keep only one of several supplying ports of a Link (e.g. a `rural gas boiler` keeps its CO2 row and loses its heat row), so multi-port Links are evaluated with one call per `bus_carrier`; `components` given as a single string drops the `component` index level, so it is passed as a list where the level is needed (D1). A pypsa update that removes these limits does not break the helpers; one that changes the index levels does. | `utils.attribute_locations`, `utils.decentral_heat_split` (D1, D8) |
| `pandas` | MultiIndex `Series`/`DataFrame`, `groupby(...).sum()` over index levels. | everywhere |
| `eurostat-energy-balance_processing` (file, not an import) | Its industry non-energy shares CSV keeps the columns `country, carrier, siec, year, non_energy_share` and the carrier names `Natural Gas`, `Oil`, `Coal`, and writes ISO 3166-1 alpha-2 codes in `country` (`GR`, `GB`, not `EL`, `UK`) (C2.5). | `Network_Processor` initialisation |
| `nomenclature-iamc` | `DataStructureDefinition(path)` reads `variable/` and `region/`; `.variable.to_pandas()` returns columns `variable` and `unit`; tag expansion such as `{Final Energy Carrier}`. | `read_definitions`, `_get_unit_from_common_definitions`, `calculate_variables_values` |
| `pyam-iamc` | `IamDataFrame(data, model=, scenario=, region=, variable=, unit=)` from a wide DataFrame; `filter`, `concat`, `convert_unit(current, to)` with `iam-units`; `to_excel` writes sheets `data` and `meta`. | `structure_pyam_from_pandas`, `_convert_units_to_common_definitions`, `write_output_to_xlsx` |
| `pyyaml` | `yaml.safe_load` for package config, mapping, network configs. | `_read_config`, `_read_mappings`, `_get_network_config` |
| `openpyxl` | Excel engine used by `to_excel`. | `write_output_to_xlsx` |

**Acceptance criteria**
- C11-AC1: The integration run `pixi run workflow_test` succeeds with the locked versions.
