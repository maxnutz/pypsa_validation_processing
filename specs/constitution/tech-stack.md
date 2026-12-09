# Tech stack

Status: reviewed

Version constraints are taken from `pixi.toml` and `pyproject.toml`; locked versions from the committed `pixi.lock` (linux-64 / noarch / pure-Python wheels). Nothing here is a new requirement unless written with MUST/SHOULD.

`pixi.toml` is the authoritative source for versions. Where `CLAUDE.md` or other documentation states a different version, `pixi.toml` wins (owner decision, kick-off review).

## Language
| Item | Constraint | Locked | Source |
|---|---|---|---|
| Python | `>=3.11` | 3.14.3 | `pixi.toml` `[dependencies]`, `pyproject.toml` `requires-python`, `pixi.lock` |

The package MUST support Python `>=3.11` (`pixi.toml`). `docs/contributing.md` was aligned in PR #125, `CLAUDE.md` in PR #131 (SC-12 resolved, [open_questions.md](../open_questions.md)).

## Environment
- Pixi workspace `pypsa-validation-processing`, channel `conda-forge`, platforms `linux-64`, `osx-arm64`, `osx-64`, `win-64` (`pixi.toml` `[workspace]`).
- Tasks (`pixi.toml` `[tasks]`):
  - `workflow`: `python workflow.py` (packaged default config).
  - `workflow_test`: runs the test configs `configs/test/<setup>.yaml` (configuration.md, "Test configs"), then `pytest tests/ -v`. These configs are local files, not in the repository (`.gitignore` l.76).
  - `test`: `pytest tests/ -v --cov=pypsa_validation_processing --cov-report=term-missing --cov-fail-under=90`.
- Environment `notebook` (pixi feature `notebook`: `marimo >=0.24`, `matplotlib >=3.8`; task `notebook = "marimo edit"`) for the notebooks in `notebooks/`, e.g. the Eurostat comparison notebook (`specs/notebooks/eurostat_comparison.md` N1–N3). Not in the default environment; the package does not depend on it. Not yet in `pixi.toml` on `main`: it comes from the PR #161 branch (`c2d6025`, `c58868e`) with the WP9 code PR or with PR #161, whichever is merged first (OQ-42).
- Package build: setuptools (`pyproject.toml` `[build-system]`); CLI entry point `pypsa-validation-processing = pypsa_validation_processing.workflow:main`.

## Runtime libraries
| Library | Constraint | Locked | Role in this package |
|---|---|---|---|
| `pypsa` | `>=1.1` (`pixi.toml` `[pypi-dependencies]`, since PR #125) | 1.1.2 | Reads networks as `pypsa.NetworkCollection`; `n.statistics` accessor is the main computation API of statistics functions; `n.meta` carries the investment year. |
| `pandas` | `>=1.0.0` | 2.3.3 | Internal data model: `pd.Series` / `pd.DataFrame` with MultiIndex (`location`, `unit`, …). |
| `pyam-iamc` | `>=2.0.0` | 3.2.0 | `pyam.IamDataFrame` as output structure; `convert_unit`; `to_excel`. |
| `nomenclature-iamc` | `>=0.29` | 0.29.4 | `nomenclature.DataStructureDefinition` reads variable/region definitions and their units. |
| `iam-units` | transitive | 2026.3.10 | Unit registry used by `pyam.IamDataFrame.convert_unit`. |
| `pint` | transitive | 0.25.3 | Unit handling behind `iam-units`. |
| `pyyaml` | `>=5.3` | 6.0.3 | Reads package config, mapping file and network configs (`yaml.safe_load`). |
| `openpyxl` | `>=3.0` | 3.1.5 | Excel engine for `IamDataFrame.to_excel`. |
| `numpy` | `>=1.18.0` | 2.4.3 | Numerical helper in statistics functions. |

`requests` is not a direct dependency (removed from `pixi.toml` in PR #125, OQ-16 resolved); it is installed only transitively.

Which behaviour of each library the package relies on is specified in [contracts.md](../contracts.md) C11.

## Sister packages (read-only, `sister_packages/`)
| Package | Use | Source |
|---|---|---|
| `energy-scenarios-at-workflow` | IAMC variable and region definitions (`definitions/variable`, `definitions/region`). | `CLAUDE.md`; `sister_packages/CLAUDE.md` |
| `pypsa-de` | `scripts/pypsa-de/export_ariadne_variables.py`: primary implementation source for statistics functions ([principles.md](principles.md) P6). | `CLAUDE.md` "Blueprint"; `sister_packages/CLAUDE.md` |
| `eurostat-energy-balance_processing` | Produces the reference data this package's output is validated against, and the industry non-energy shares file (C2.5). Its `resources/IAMC_eurostat_eb_<year>.xlsx` and `resources/validate_data.yaml` are the reference and tolerance files of the Eurostat comparison notebook; checked out next to this repository (A-10). | `README.md` tip box; `specs/notebooks/eurostat_comparison.md` |

## Testing
- `pytest` (`>=7.0`, locked 9.0.2), `pytest-cov` (`>=4.0`, locked 7.0.0), `pytest-mock` (`>=3.0`, locked 3.15.1).
- Coverage of `pypsa_validation_processing` MUST be ≥ 90 % (`pixi.toml` task `test`).
- Tests live only in `tests/`; statistics-function tests MUST check the output format of contract C6 (`CLAUDE.md`, "Testing Rules").

## Formatting
- Black (`>=26.5.1,<27`, locked 26.5.1), run via `pixi run black .` (`CLAUDE.md`, "Code Style").
- NumPy-style docstrings without types; type hints in all signatures (`CLAUDE.md`). This includes private helpers and module constants (owner, PR #138 review 2026-11-04).
- Module constants of `utils.py` (e.g. carrier lists of D2, D3, D8, `MWH_COAL_PER_MWH_COKE`) are defined in the constant block at the top of the module, not between functions (owner, reviews of PR #133, #134, #137, #138, 2026-11-04).

## Documentation
- mkdocs (`>=1.6`, locked 1.6.1), mkdocs-material (`>=9.5`, locked 9.7.6), mkdocstrings[python] (`>=0.26`, locked 1.0.4); config `mkdocs.yml`, sources `docs/`.
- New public functions in `utils.py`, `class_definitions.py`, `workflow.py` MUST be added to the `members:` allowlist in `docs/api/*.md` (`README.md`, "Documentation Pages").
