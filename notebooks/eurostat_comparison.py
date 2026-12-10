import marimo

__generated_with = "0.25.1"
app = marimo.App(width="medium")

with app.setup:
    from datetime import datetime
    from pathlib import Path

    import marimo as mo
    import numpy as np
    import pandas as pd
    import plotly.graph_objects as go
    import pyam
    import yaml
    from plotly.subplots import make_subplots

    from pypsa_validation_processing import Network_Processor
    from pypsa_validation_processing.utils import setup_logging
    from pypsa_validation_processing.workflow import resolve_config_path

    # common definitions both sides MUST use (N11), relative to the repository root (A-1)
    COMMON_DEFINITIONS: Path = Path(
        "sister_packages/energy-scenarios-at-workflow/definitions"
    )
    # warning levels of validate_data.yaml, least to most severe (N16)
    WARNING_LEVELS: list[str] = ["low", "medium", "high", "error"]
    REFERENCE_REGION: str = "Austria"
    # fill of the tolerance bands; nested bands overlap and get darker inwards (N17)
    BAND_COLOR: str = "rgba(110, 110, 110, 0.15)"
    # categorical colours in fixed order: model items first, then reference items (N17)
    SERIES_COLORS: list[str] = [
        "#257de0",
        "#f47230",
        "#00b894",
        "#f2a600",
        "#ee7fac",
        "#008a17",
    ]


@app.cell(hide_code=True)
def _():
    mo.md(r"""
    # First comparison of model output with the Eurostat energy balance

    Compares the yearly output of `pypsa_validation_processing` for Austria with the
    Eurostat energy balance in IAMC format (`eurostat-energy-balance_processing`),
    following `specs/notebooks/eurostat_comparison.md`. Start the notebook from the
    repository root (`pixi run -e notebook notebook`).

    **Assumption (A-10):** the reference file was produced with `definition_path` set to
    the common definitions (`sister_packages/energy-scenarios-at-workflow/definitions`).
    The notebook cannot check this. No unit is converted: a variable whose units differ
    between the two sides is listed as `unit mismatch`.

    **A-11:** the notebook cannot detect a stale output file, a concurrent run or an
    interrupted export; check the modification time shown below.

    Edit only the two settings cells below; variables and tolerance bands are chosen
    with the checkboxes further down.
    """)
    return


@app.cell
def _():
    # Run settings (N4): changing these may start a workflow run
    CONFIG_PATH = "pypsa_validation_processing/configs/test/country-year-all.yaml"
    FORCE_RUN = False
    return CONFIG_PATH, FORCE_RUN


@app.cell
def _():
    # Comparison settings (N5): changing these never starts a workflow run (N6)
    EUROSTAT_IAMC_PATH = (
        "../eurostat-energy-balance_processing/resources/IAMC_eurostat_eb_2026.xlsx"
    )
    VALIDATE_DATA_PATH = (
        "../eurostat-energy-balance_processing/resources/validate_data.yaml"
    )
    MODEL_YEAR = None
    REFERENCE_YEAR = None
    return (
        EUROSTAT_IAMC_PATH,
        MODEL_YEAR,
        REFERENCE_YEAR,
        VALIDATE_DATA_PATH,
    )


@app.function
def stop_message(message: str) -> mo.Html:
    """Return the callout shown when a setting or precondition stops the notebook.

    Parameters
    ----------
    message
        Markdown text that names the setting or config key.

    Returns
    -------
    mo.Html
        Callout of kind ``danger``.
    """
    return mo.callout(mo.md(message), kind="danger")


@app.function
def check_run_config(config: dict) -> str | None:
    """Check the preconditions of N11 on the config YAML.

    Missing optional keys take the package defaults of ``Network_Processor``.

    Parameters
    ----------
    config
        Parsed package config.

    Returns
    -------
    str | None
        Message naming the first violating key, ``None`` if all checks pass.
    """
    for key in ("model_name", "scenario_name", "country", "definitions_path"):
        if config.get(key) is None:
            return f"`{key}` is missing in the config (CONFIG_PATH)."
    if config.get("aggregate_per_year", True) is not True:
        return "`aggregate_per_year` must be `true`: the comparison uses yearly values."
    definitions_path = config["definitions_path"]
    if not Network_Processor._uses_definitions(definitions_path) or (
        Path(str(definitions_path)).resolve() != COMMON_DEFINITIONS.resolve()
    ):
        return (
            f"`definitions_path` must be `{COMMON_DEFINITIONS}` (common definitions), "
            f"got `{definitions_path}`."
        )
    if config.get("convert_units", True) is not True:
        return "`convert_units` must be `true` (units of the common definitions)."
    aggregation_level = config.get("aggregation_level", "country")
    if aggregation_level != "country":
        return f"`aggregation_level` must be `country`, got `{aggregation_level}`."
    if config["country"] not in ("AT", "all"):
        return f"`country` must be `AT` or `all`, got `{config['country']}`."
    return None


@app.function
def expected_output_path(config: dict) -> Path:
    """Return the yearly output file the config writes (C10.3–C10.4, N9).

    Parameters
    ----------
    config
        Parsed package config that passed :func:`check_run_config`.

    Returns
    -------
    Path
        ``<output_path>/PYPSA_<model>_<scenario>_<level>[_<country>].xlsx``.
    """
    sanitize = Network_Processor._sanitize_path_token
    tokens = [
        sanitize(str(config["model_name"])),
        sanitize(str(config["scenario_name"])),
        config.get("aggregation_level", "country"),
    ]
    if config["country"] != "all":
        tokens.append(sanitize(str(config["country"])))
    output_dir = Path(config.get("output_path", "resources"))
    return output_dir / f"PYPSA_{'_'.join(tokens)}.xlsx"


@app.cell
def _(CONFIG_PATH):
    mo.stop(
        not isinstance(CONFIG_PATH, (str, Path)),
        stop_message("`CONFIG_PATH` must be a `str` or `Path`."),
    )
    config_path = resolve_config_path(str(CONFIG_PATH))
    mo.stop(
        not config_path.is_file(),
        stop_message(f"`CONFIG_PATH`: no file at `{config_path}`."),
    )
    with config_path.open() as config_file:
        run_config = yaml.safe_load(config_file)
    mo.stop(
        not isinstance(run_config, dict),
        stop_message(f"`CONFIG_PATH`: `{config_path}` is not a YAML mapping."),
    )
    _problem = check_run_config(run_config)
    mo.stop(_problem is not None, stop_message(f"Config `{config_path}`: {_problem}"))
    expected_path = expected_output_path(run_config)
    model_region = (
        REFERENCE_REGION
        if run_config.get("map_country_codes_to_names", False)
        else "AT"
    )
    return config_path, expected_path, model_region


@app.cell
def _(FORCE_RUN, config_path, expected_path):
    mo.stop(
        not isinstance(FORCE_RUN, bool),
        stop_message("`FORCE_RUN` must be `True` or `False`."),
    )
    if FORCE_RUN or not expected_path.is_file():
        # same steps as workflow.py::main; exceptions propagate (N9, P5)
        setup_logging(level="INFO")
        _processor = Network_Processor(config_path=config_path)
        if _processor.use_definitions:
            _processor.read_definitions()
        _processor.calculate_variables_values()
        output_file = _processor.write_output_to_xlsx()
        computed = True
    else:
        output_file = expected_path
        computed = False
    return computed, output_file


@app.cell
def _(computed, output_file):
    _modified = datetime.fromtimestamp(output_file.stat().st_mtime)
    mo.md(f"""
    **Model output:** `{output_file}`
    **Status:** {"computed in this session" if computed else "read from disk"}
    **Modified:** {_modified:%Y-%m-%d %H:%M:%S}
    """)
    return


@app.function
def check_comparison_settings(
    eurostat_iamc_path: object,
    validate_data_path: object,
    model_year: object,
    reference_year: object,
) -> str | None:
    """Check types and files of the comparison settings (N5, N7).

    Parameters
    ----------
    eurostat_iamc_path
        Value of ``EUROSTAT_IAMC_PATH``.
    validate_data_path
        Value of ``VALIDATE_DATA_PATH``.
    model_year
        Value of ``MODEL_YEAR``.
    reference_year
        Value of ``REFERENCE_YEAR``.

    Returns
    -------
    str | None
        Message naming the first invalid setting, ``None`` if all are valid.
    """
    for name, value, optional in (
        ("EUROSTAT_IAMC_PATH", eurostat_iamc_path, False),
        ("VALIDATE_DATA_PATH", validate_data_path, True),
    ):
        if value is None and optional:
            continue
        if not isinstance(value, (str, Path)):
            return f"`{name}` must be a `str` or `Path`."
        if not Path(value).is_file():
            return f"`{name}`: no file at `{value}`."
    for name, value in (("MODEL_YEAR", model_year), ("REFERENCE_YEAR", reference_year)):
        if value is not None and (
            isinstance(value, bool) or not isinstance(value, int)
        ):
            return f"`{name}` must be `None` or an `int`."
    return None


@app.function
def read_tolerances(path: str | Path) -> dict[str, dict[str, float]]:
    """Read the ``rtol`` per warning level and variable from a validate-data file (N16).

    Entries without ``region`` or with region ``Austria`` apply (A-12); ``year``,
    ``value`` and non-``rtol`` criteria are ignored. If several entries give
    different ``rtol`` values for the same variable and level, the largest is used.

    Parameters
    ----------
    path
        Path to the nomenclature ``validate_data.yaml``.

    Returns
    -------
    dict[str, dict[str, float]]
        ``{variable: {warning_level: rtol}}``.

    Raises
    ------
    ValueError
        If the file is not a list or uses an unknown warning level.
    """
    with Path(path).open() as file:
        entries = yaml.safe_load(file)
    if not isinstance(entries, list):
        raise ValueError(f"VALIDATE_DATA_PATH: {path} is not a list of entries.")
    tolerances: dict[str, dict[str, float]] = {}
    for entry in entries:
        if entry.get("region", REFERENCE_REGION) != REFERENCE_REGION:
            continue
        rtols = tolerances.setdefault(entry["variable"], {})
        for criterion in entry.get("validation", []):
            level = criterion.get("warning_level", "error")
            if "rtol" not in criterion:
                continue
            if level not in WARNING_LEVELS:
                raise ValueError(
                    f"VALIDATE_DATA_PATH: unknown warning_level {level!r}."
                )
            rtols[level] = max(rtols.get(level, criterion["rtol"]), criterion["rtol"])
    return tolerances


@app.function
def tolerance_level(
    model: float, reference: float, rtols: dict[str, float] | None
) -> str:
    """Return the most severe exceeded warning level (N16).

    A level is exceeded if ``|model - reference| > rtol * |reference|``. Both
    values NaN → ``ok``; exactly one NaN → every level is exceeded.

    Parameters
    ----------
    model
        Model value.
    reference
        Reference value.
    rtols
        ``{warning_level: rtol}`` of the variable; ``None`` or empty → ``n/a``.

    Returns
    -------
    str
        ``ok``, ``n/a`` or one of :data:`WARNING_LEVELS`.
    """
    if not rtols:
        return "n/a"
    model_nan, reference_nan = pd.isna(model), pd.isna(reference)
    if model_nan and reference_nan:
        return "ok"
    exceeded = [
        level
        for level in WARNING_LEVELS
        if level in rtols
        and (
            model_nan
            or reference_nan
            or abs(model - reference) > rtols[level] * abs(reference)
        )
    ]
    return exceeded[-1] if exceeded else "ok"


@app.function
def item_frames(frame: pd.DataFrame, items: list[str]) -> dict[str, pd.DataFrame]:
    """Split a long IAMC frame into one frame per ``<model>_<scenario>`` item (N13).

    Parameters
    ----------
    frame
        ``IamDataFrame.as_pandas()`` of one region and year.
    items
        All item labels of the file, so that an item without data stays visible.

    Returns
    -------
    dict[str, pd.DataFrame]
        Item label → rows of that item (possibly empty).
    """
    labels = frame["model"] + "_" + frame["scenario"]
    return {item: frame[labels == item] for item in items}


@app.function
def item_labels(data: pyam.IamDataFrame) -> list[str]:
    """Return the sorted ``<model>_<scenario>`` labels of a file (N13)."""
    return sorted(f"{model}_{scenario}" for model, scenario in data.index)


@app.function
def compare_pair(
    variable: str, model_rows: pd.DataFrame, reference_rows: pd.DataFrame
) -> tuple[float, float, str] | tuple[None, None, str]:
    """Return ``(model, reference, unit)`` or ``(None, None, reason)`` (N13, N14).

    Parameters
    ----------
    variable
        Variable name.
    model_rows
        Rows of one model item.
    reference_rows
        Rows of one reference item.

    Returns
    -------
    tuple
        Values and common unit, or ``None`` values and the reason why the
        variable is not compared.
    """
    model_var = model_rows[model_rows["variable"] == variable]
    reference_var = reference_rows[reference_rows["variable"] == variable]
    if model_var.empty:
        return None, None, "missing in model output"
    if reference_var.empty:
        return None, None, "missing in reference"
    units = set(model_var["unit"]) | set(reference_var["unit"])
    if len(units) > 1 or len(model_var) > 1 or len(reference_var) > 1:
        return None, None, "unit mismatch"
    return model_var["value"].iloc[0], reference_var["value"].iloc[0], units.pop()


@app.function
def compare(
    model_items: dict[str, pd.DataFrame],
    reference_items: dict[str, pd.DataFrame],
    variables: list[str],
    tolerances: dict[str, dict[str, float]] | None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Compare every model item with every reference item per variable (N13–N16).

    Parameters
    ----------
    model_items
        Model rows per item (:func:`item_frames`).
    reference_items
        Reference rows per item (:func:`item_frames`).
    variables
        Variables to compare.
    tolerances
        Result of :func:`read_tolerances`, ``None`` to skip the check.

    Returns
    -------
    tuple[pd.DataFrame, pd.DataFrame]
        Comparison table (N15) and "not compared" table.
    """
    rows, skipped = [], []
    for variable in variables:
        for model_item, model_rows in model_items.items():
            for reference_item, reference_rows in reference_items.items():
                model, reference, unit = compare_pair(
                    variable, model_rows, reference_rows
                )
                pair = {
                    "variable": variable,
                    "model_item": model_item,
                    "reference_item": reference_item,
                }
                if model is None:
                    skipped.append(
                        pair
                        | {
                            "reason": unit,
                            "model_unit": ", ".join(
                                sorted(
                                    set(
                                        model_rows.loc[
                                            model_rows["variable"] == variable, "unit"
                                        ]
                                    )
                                )
                            ),
                            "reference_unit": ", ".join(
                                sorted(
                                    set(
                                        reference_rows.loc[
                                            reference_rows["variable"] == variable,
                                            "unit",
                                        ]
                                    )
                                )
                            ),
                        }
                    )
                    continue
                rtols = None if tolerances is None else tolerances.get(variable)
                rows.append(
                    pair
                    | {
                        "unit": unit,
                        "model": model,
                        "reference": reference,
                        "tolerance_level": tolerance_level(model, reference, rtols),
                    }
                )
    table = pd.DataFrame(
        rows,
        columns=[
            "variable",
            "model_item",
            "reference_item",
            "unit",
            "model",
            "reference",
            "tolerance_level",
        ],
    )
    table["diff"] = table["model"] - table["reference"]
    table["rel_diff"] = table["diff"] / table["reference"].abs().replace(0, np.nan)
    not_compared = pd.DataFrame(
        skipped,
        columns=[
            "variable",
            "model_item",
            "reference_item",
            "reason",
            "model_unit",
            "reference_unit",
        ],
    )
    return table.sort_values(["variable", "model_item", "reference_item"]), not_compared


@app.cell
def _(
    EUROSTAT_IAMC_PATH,
    MODEL_YEAR,
    REFERENCE_YEAR,
    VALIDATE_DATA_PATH,
    model_region,
    output_file,
):
    _problem = check_comparison_settings(
        EUROSTAT_IAMC_PATH, VALIDATE_DATA_PATH, MODEL_YEAR, REFERENCE_YEAR
    )
    mo.stop(_problem is not None, stop_message(str(_problem)))
    model_data = pyam.IamDataFrame(output_file)
    reference_data = pyam.IamDataFrame(Path(EUROSTAT_IAMC_PATH))
    _model_region = model_data.filter(region=model_region)
    _reference_region = reference_data.filter(region=REFERENCE_REGION)
    mo.stop(
        _model_region.empty,
        stop_message(f"The model output has no region `{model_region}`."),
    )
    mo.stop(
        _reference_region.empty,
        stop_message(f"`EUROSTAT_IAMC_PATH` has no region `{REFERENCE_REGION}`."),
    )
    model_year = min(_model_region.year) if MODEL_YEAR is None else MODEL_YEAR
    reference_year = (
        max(_reference_region.year) if REFERENCE_YEAR is None else REFERENCE_YEAR
    )
    mo.stop(
        model_year not in _model_region.year,
        stop_message(
            f"`MODEL_YEAR` {model_year} is not in the model output "
            f"(years: {_model_region.year})."
        ),
    )
    mo.stop(
        reference_year not in _reference_region.year,
        stop_message(
            f"`REFERENCE_YEAR` {reference_year} is not in `EUROSTAT_IAMC_PATH` "
            f"(years: {_reference_region.year})."
        ),
    )
    tolerances = (
        None if VALIDATE_DATA_PATH is None else read_tolerances(VALIDATE_DATA_PATH)
    )
    model_items = item_frames(
        _model_region.filter(year=model_year).as_pandas(), item_labels(model_data)
    )
    reference_items = item_frames(
        _reference_region.filter(year=reference_year).as_pandas(),
        item_labels(reference_data),
    )
    return (
        model_data,
        model_items,
        model_year,
        reference_items,
        reference_year,
        tolerances,
    )


@app.function
def variable_sides(
    model_items: dict[str, pd.DataFrame],
    reference_items: dict[str, pd.DataFrame],
    model_file_variables: list[str],
) -> tuple[list[str], pd.DataFrame]:
    """Split the variables into comparable and one-sided ones (N13).

    Parameters
    ----------
    model_items
        Model rows per item for the compared region and year.
    reference_items
        Reference rows per item for the compared region and year.
    model_file_variables
        All variables of the model output file (any region and year).

    Returns
    -------
    tuple[list[str], pd.DataFrame]
        Sorted variables with values on both sides, and a frame of the model
        variables without values on one side (``variable``, ``reason``).
    """
    model_vars = set().union(*(set(f["variable"]) for f in model_items.values()))
    reference_vars = set().union(
        *(set(f["variable"]) for f in reference_items.values())
    )
    one_sided = [(v, "missing in reference") for v in model_vars - reference_vars]
    one_sided += [
        (v, "missing in model output") for v in set(model_file_variables) - model_vars
    ]
    return sorted(model_vars & reference_vars), pd.DataFrame(
        sorted(one_sided), columns=["variable", "reason"]
    )


@app.function
def one_sided_warning(missing: pd.DataFrame) -> mo.Html:
    """Return a ``warn`` callout naming each variable and the side without values.

    Parameters
    ----------
    missing
        Frame with columns ``variable`` and ``reason`` (``missing in ...``).

    Returns
    -------
    mo.Html
        The callout, or empty markdown if ``missing`` is empty.
    """
    if missing.empty:
        return mo.md("")
    lines = [
        f"- `{row.variable}`: no values in the {row.reason.removeprefix('missing in ')}"
        for row in missing.drop_duplicates(["variable", "reason"]).itertuples()
    ]
    return mo.callout(
        mo.md("**Not compared, no values on one side:**\n\n" + "\n".join(lines)),
        kind="warn",
    )


@app.cell
def _(model_data, model_items, reference_items):
    available_variables, _one_sided = variable_sides(
        model_items, reference_items, list(model_data.variable)
    )
    mo.stop(
        not available_variables,
        mo.vstack(
            [
                one_sided_warning(_one_sided),
                stop_message("No variable has values in both files."),
            ]
        ),
    )
    variable_checks = mo.ui.array(
        [mo.ui.checkbox(label=variable) for variable in available_variables]
    )
    mo.vstack(
        [
            one_sided_warning(_one_sided),
            mo.md("### Variables to compare\nTick the variables to evaluate."),
            variable_checks.vstack(),
        ]
    )
    return available_variables, variable_checks


@app.cell
def _(
    available_variables,
    model_items,
    model_year,
    reference_items,
    reference_year,
    tolerances,
    variable_checks,
):
    _selected = [
        variable
        for variable, ticked in zip(available_variables, variable_checks.value)
        if ticked
    ]
    mo.stop(
        not _selected,
        mo.callout(mo.md("Tick at least one variable above."), kind="info"),
    )
    table, not_compared = compare(model_items, reference_items, _selected, tolerances)
    table.insert(3, "model_year", model_year)
    table.insert(6, "reference_year", reference_year)
    table = table[
        [
            "variable",
            "unit",
            "model_item",
            "model_year",
            "model",
            "reference_item",
            "reference_year",
            "reference",
            "diff",
            "rel_diff",
            "tolerance_level",
        ]
    ]
    _warning = one_sided_warning(
        not_compared[not_compared["reason"].str.startswith("missing")]
    )
    mo.stop(
        table.empty,
        mo.vstack([_warning, stop_message("No variable is left to compare.")]),
    )
    mo.vstack(
        [
            _warning,
            mo.md(f"### Comparison (model {model_year}, Eurostat {reference_year})"),
            mo.ui.table(table, selection=None, pagination=False),
            mo.md("### Not compared"),
            mo.ui.table(not_compared, selection=None, pagination=False),
        ]
    )
    return (table,)


@app.function
def available_levels(tolerances: dict[str, dict[str, float]] | None) -> list[str]:
    """Return the warning levels with an ``rtol`` for at least one variable, in order."""
    if tolerances is None:
        return []
    return [
        level
        for level in WARNING_LEVELS
        if any(level in rtols for rtols in tolerances.values())
    ]


@app.cell
def _(tolerances):
    band_levels = mo.ui.array(
        [
            mo.ui.checkbox(label=level, value=True)
            for level in available_levels(tolerances)
        ]
    )
    mo.vstack(
        [
            mo.md(
                "### Tolerance bands\n"
                "Grey background per variable: minimum and maximum value within the "
                "`rtol` of the ticked warning levels, "
                "`reference ± rtol · |reference|` (nested, darker towards the "
                "narrowest level)."
            ),
            band_levels.hstack(justify="start"),
        ]
        if available_levels(tolerances)
        else [mo.md("_No tolerances available (`VALIDATE_DATA_PATH`)._")]
    )
    return (band_levels,)


@app.function
def tolerance_bands(
    references: pd.Series,
    tolerances: dict[str, dict[str, float]] | None,
    levels: list[str],
) -> pd.DataFrame:
    """Return the minimum and maximum value per variable and warning level (N17).

    Parameters
    ----------
    references
        Reference value per variable (index ``variable``).
    tolerances
        Result of :func:`read_tolerances`, ``None`` if no tolerance file is used.
    levels
        Warning levels to return.

    Returns
    -------
    pd.DataFrame
        Columns ``variable``, ``level``, ``minimum``, ``maximum``; widest level
        first, so that narrower bands are drawn on top.
    """
    rows = []
    for level in reversed([lvl for lvl in WARNING_LEVELS if lvl in levels]):
        for variable, reference in references.items():
            rtol = (tolerances or {}).get(variable, {}).get(level)
            if rtol is None or pd.isna(reference):
                continue
            margin = rtol * abs(reference)
            rows.append((variable, level, reference - margin, reference + margin))
    return pd.DataFrame(rows, columns=["variable", "level", "minimum", "maximum"])


@app.function
def plot_comparison(
    table: pd.DataFrame,
    tolerances: dict[str, dict[str, float]] | None,
    band_levels: list[str],
    model_year: int,
    reference_year: int,
) -> go.Figure:
    """Plot grouped bars per variable, one subplot per unit (N17).

    One bar per model item and per reference item; model bars are labelled
    with their ``tolerance_level`` (joined over reference items). The
    tolerance bands of ``band_levels`` around each reference value are drawn
    as grey background.

    Parameters
    ----------
    table
        Comparison table of :func:`compare`.
    tolerances
        Result of :func:`read_tolerances`, ``None`` if no tolerance file is used.
    band_levels
        Warning levels whose bands are drawn.
    model_year
        Compared model year.
    reference_year
        Compared Eurostat year.

    Returns
    -------
    go.Figure
        The figure.
    """
    units = sorted(table["unit"].unique())
    series = [("model", item) for item in sorted(table["model_item"].unique())]
    series += [("reference", item) for item in sorted(table["reference_item"].unique())]
    fig = make_subplots(rows=len(units), cols=1, vertical_spacing=0.25 / len(units))
    for row, unit in enumerate(units, start=1):
        sub = table[table["unit"] == unit]
        variables = sorted(sub["variable"].unique())
        for k, (side, item) in enumerate(series):
            grouped = sub[sub[f"{side}_item"] == item].groupby("variable")
            year = model_year if side == "model" else reference_year
            name = f"{side}: {item} ({year})"
            text = (
                grouped["tolerance_level"].agg("/".join).reindex(variables).fillna("")
                if side == "model"
                else None
            )
            fig.add_trace(
                go.Bar(
                    x=variables,
                    y=grouped[side].first().reindex(variables),
                    name=name,
                    legendgroup=name,
                    showlegend=row == 1,
                    marker_color=SERIES_COLORS[k % len(SERIES_COLORS)],
                    text=text,
                    textposition="outside",
                    cliponaxis=False,
                    hovertemplate=f"%{{x}}<br>{name}<br>%{{y:,.1f}} {unit}<extra></extra>",
                ),
                row=row,
                col=1,
            )
        references = sub.groupby(["reference_item", "variable"])["reference"].first()
        for _, item_references in references.groupby(level="reference_item"):
            bands = tolerance_bands(
                item_references.droplevel("reference_item"), tolerances, band_levels
            )
            for band in bands.itertuples():
                position = variables.index(band.variable)
                fig.add_shape(
                    type="rect",
                    x0=position - 0.45,
                    x1=position + 0.45,
                    y0=band.minimum,
                    y1=band.maximum,
                    fillcolor=BAND_COLOR,
                    line_width=0,
                    layer="below",
                    row=row,
                    col=1,
                )
        fig.update_yaxes(
            title_text=f"{unit} (model {model_year}, Eurostat {reference_year})",
            zeroline=True,
            row=row,
            col=1,
        )
    fig.update_xaxes(tickangle=-30)
    fig.update_layout(
        barmode="group",
        height=480 * len(units),
        template="plotly_white",
        legend={"orientation": "h", "y": 1.02, "yanchor": "bottom", "x": 0},
    )
    return fig


@app.cell
def _(band_levels, model_year, reference_year, table, tolerances):
    _ticked = [
        level
        for level, ticked in zip(available_levels(tolerances), band_levels.value)
        if ticked
    ]
    plot_comparison(table, tolerances, _ticked, model_year, reference_year)
    return


if __name__ == "__main__":
    app.run()
