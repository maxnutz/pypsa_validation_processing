from __future__ import annotations
import ast
import datetime
import glob
import importlib
import inspect
import logging
from pathlib import Path
import re
import yaml
import numpy as np
import pandas as pd
import pypsa
import nomenclature
import pyam

from pypsa_validation_processing.utils import (
    COPPERPLATE_LOCATION,
    EU_MEMBER_STATES,
    ISO_3166_ALPHA2_CODES,
    REGION_MAPPING,
    UNITS_MAPPING,
    MissingInputError,
)

logger = logging.getLogger(__name__)

# last group of exactly four digits not adjacent to other digits (C2.2)
_YEAR_IN_FILE_NAME = re.compile(r"(?<!\d)\d{4}(?!\d)")

# interface to eurostat-energy-balance_processing (C2.5)
_SHARES_COLUMNS = [
    "country",
    "carrier",
    "siec",
    "year",
    "unit",
    "energy_use",
    "non_energy_use",
    "non_energy_share",
]
_SHARES_CARRIERS = ["Natural Gas", "Oil", "Coal"]

# required keys of the package config (C1.2)
_REQUIRED_CONFIG_KEYS = (
    "network_results_path",
    "definitions_path",
    "country",
    "model_name",
    "scenario_name",
)

# data type and its description per config key (C1.4, configuration.md)
_CONFIG_TYPES: dict[str, tuple[type | tuple[type, ...], str]] = {
    "network_results_path": (str, "a path string"),
    "definitions_path": ((str, bool), "a folder path or false"),
    "country": (str, "a string"),
    "model_name": (str, "a string"),
    "scenario_name": (str, "a string"),
    "convert_units": (bool, "true or false"),
    "mapping_path": (str, "a path string"),
    "output_path": (str, "a path string"),
    "aggregation_level": (str, "'country' or 'region'"),
    "aggregate_per_year": (bool, "true or false"),
    "map_country_codes_to_names": (bool, "true or false"),
}

# aggregation classes of a mapped variable (C4.5)
_AGGREGATION_CLASSES = ("flow", "stock", "intensive")

# share columns of D4, required in every energy totals table (C2.4)
_ENERGY_TOTALS_REQUIRED_COLUMNS = [
    "total domestic aviation",
    "total international aviation",
    "total domestic navigation",
    "total international navigation",
]


def format_timestamps(df: pd.DataFrame) -> pd.DataFrame:
    """Normalize timestamp-like columns to tz-aware objects or
    formatted integers in UTC+00:00.

    Parameters
    ----------
    df : pd.DataFrame
        DataFrame whose columns may contain year strings, date strings, or
        timestamp-like values.

    Returns
    -------
    pd.DataFrame
        The same DataFrame with columns converted to Python ``datetime``
        objects localized to ``+00:00`` where possible for timeseries. For
        yearly aggregated data, columns are converted to integers.

    Notes
    -----
    Columns that cannot be parsed as timestamps are left unchanged. Values
    that can be parsed but cannot be localized are replaced with ``pd.NaT``
    and reported via logger warnings.
    Yearly aggregated data is identified by all column labels being
    4-digit year strings only. In this case, the columns are converted to
    integers. For non-aggregated data, columns are converted to Python
    ``datetime`` objects localized to UTC+00:00.
    """
    fixed_tz = datetime.timezone(datetime.timedelta(hours=0))

    cols = list(df.columns)
    idx_name = df.columns.name
    try:
        parsed = pd.to_datetime(cols, errors="coerce", format="mixed")
    except TypeError:
        parsed = pd.to_datetime(cols, errors="coerce")

    converted_list: list[object] = []
    nat_list: list[object] = []

    # for yearly aggregated data, use integers as column labels.
    if all([(isinstance(elem, str) and re.match(r"^\d{4}$", elem)) for elem in cols]):
        converted_list = [int(col) for col in cols]
        df.columns = pd.Index(converted_list, name=idx_name)
    # for non-aggregated data, use timestamps as column labels.
    else:
        for i, col in enumerate(cols):
            is_year_only = (
                isinstance(col, str) and re.match(r"^\d{4}$", col) is not None
            )
            parsed_value = parsed[i]

            if pd.isna(parsed_value) and not is_year_only:
                continue

            ts = (
                parsed_value
                if not pd.isna(parsed_value)
                else pd.Timestamp(f"{col}-01-01 00:00:00")
            )

            if ts.tz is not None:
                cols[i] = ts
                converted_list.append(col)
                continue

            try:
                ts_tz = ts.tz_localize(fixed_tz)
            except (TypeError, ValueError) as exc:
                logger.warning(
                    "format_timestamps: failed to localize column %r: %s. "
                    "Setting label to pd.NaT",
                    col,
                    exc,
                )
                ts_tz = pd.NaT
                nat_list.append(col)

            cols[i] = ts_tz
            if not pd.isna(ts_tz):
                converted_list.append(col)

        py_datetimes = pd.Index(cols, name=idx_name).to_pydatetime()
        df.columns = pd.Index(py_datetimes, dtype="object", name=idx_name)
    if nat_list:
        logger.warning("format_timestamps: columns set to NaT: %s", nat_list)
    return df


class Network_Processor:
    """Processes a PyPSA NetworkCollection against IAMC variable definitions.

    Reads variable definitions from a definitions folder, executes the
    corresponding statistics functions to extract values from a given PyPSA
    NetworkCollection, and returns the results as a pyam.IamDataFrame.

    Outputs are converted to the units of common definitions, set in the
    definitions variable in ``definitions_path`` via
    :meth:`pyam.IamDataFrame.convert_unit` if ``convert_units`` is ``True`` in config.

    If ``definitions_path`` is set to ``False`` (as a YAML bool or the string
    ``"False"``/``"false"``), definitions are disabled entirely: every
    variable in the mapping file (``mapping_path``) is evaluated regardless
    of whether it has a definitions-folder entry, and unit conversion is
    skipped.
    """

    def __init__(
        self,
        config_path: Path,
    ) -> None:
        """Initialize the processor from a YAML configuration file.

        Parameters
        ----------
        config_path : Path
            Path to the YAML configuration file used to configure the
            processor.

        Notes
        -----
        The configuration is expected to define the network results path,
        definitions path, country, model name, scenario name, and optional
        settings such as mapping, aggregation, output, and unit conversion
        behavior.

        ``definitions_path`` may also be set to ``False`` (YAML bool, or the
        string ``"False"``/``"false"``) to disable definitions entirely: all
        variables from the mapping file are evaluated and unit conversion is
        skipped.

        Raises
        ------
        ValueError
            If a required key is missing, ``null`` or empty, or a key has a
            wrong data type or a value outside the allowed values (C1.2–C1.6).
            All config checks run before any network is read (C1.7).
        FileNotFoundError
            If the configured network results folder, definitions folder or
            mapping file does not exist.
        """

        self.config_path = config_path
        self.config = self._read_config()
        self._validate_config()

        self.network_results_path: Path = Path(self.config["network_results_path"])
        definitions_path = self.config["definitions_path"]
        self.use_definitions: bool = self._uses_definitions(definitions_path)
        self.definitions_path: Path | None = (
            Path(definitions_path) if self.use_definitions else None
        )

        default_mappings_path = (
            Path(__file__).resolve().parent / "configs" / "mapping.default.yaml"
        )
        self.mappings_path: Path = Path(
            self.config.get("mapping_path", default_mappings_path)
        )

        self.country: str = self.config["country"]
        self.model_name: str = self.config["model_name"]
        self.scenario_name: str = self.config["scenario_name"]
        self.aggregation_level: str = self.config.get("aggregation_level", "country")
        self.aggregate_per_year: bool = self.config.get("aggregate_per_year", True)
        self.map_country_codes_to_names: bool = self.config.get(
            "map_country_codes_to_names", False
        )
        self.convert_units: bool = self.config.get("convert_units", True)
        # output_path is always a directory, relative to the working directory (C10.2, A-1)
        self.path_dsd_with_values: Path = Path(
            self.config.get("output_path", "resources")
        )
        self.model_name_path_token: str = self._sanitize_path_token(self.model_name)
        self.scenario_name_path_token: str = self._sanitize_path_token(
            self.scenario_name
        )
        self.country_path_token: str = self._sanitize_path_token(self.country)

        if self.use_definitions and self.convert_units:
            self.common_dsd: nomenclature.DataStructureDefinition | None = (
                nomenclature.DataStructureDefinition(self.definitions_path)
            )
        else:
            self.common_dsd = None
        self.dsd: nomenclature.DataStructureDefinition | None = (
            self.read_definitions() if self.use_definitions else None
        )
        self.functions_dict: dict[str, str]
        self.aggregation_classes: dict[str, str]
        self.functions_dict, self.aggregation_classes = self._read_mappings()
        self._validate_mapped_functions()
        self.industry_non_energy_shares: pd.DataFrame | None = (
            self._read_industry_non_energy_shares()
        )
        self._function_parameter_cache: dict[object, set[str]] = {}
        self.dsd_with_values: (
            pyam.IamDataFrame | list[tuple[int, pyam.IamDataFrame]] | None
        ) = None
        # networks are read only after every config check has passed (C1.7)
        self.network_collection = self._read_pypsa_network_collection()
        self.network_inputs: list[dict] = self._collect_network_inputs()

    def __repr__(self) -> str:
        return (
            f"Network_Processor\n"
            f"  country: {self.country}\n"
            f"  aggregation_level: {self.aggregation_level}\n"
            f"  network_results_path: {self.network_results_path}\n"
            f"  definitions_path: {self.definitions_path if self.use_definitions else 'False (all variables, no unit conversion)'}\n"
        )

    @staticmethod
    def _sanitize_path_token(value: str) -> str:
        """Strip and replace whitespace runs with underscores for path safety."""
        return re.sub(r"\s+", "_", value.strip())

    def _is_valid_country_identifier(self, country: str) -> bool:
        """Check if country is an ISO 3166-1 alpha-2 code, ``XK``, ``EU`` or ``all`` (C1.6).

        ``XK`` (Kosovo) is not an assigned ISO code but is used by pypsa-eur.
        """
        return country in ("all", "EU", "XK") or country in ISO_3166_ALPHA2_CODES

    def _config_error(self, key: str, expected: str, hint: str = "") -> ValueError:
        """Build the ``ValueError`` for an invalid config value (C1.4)."""
        return ValueError(
            f"Invalid {key}: {self.config[key]!r} in config at {self.config_path}; "
            f"expected {expected}.{hint}"
        )

    def _validate_config(self) -> None:
        """Validate required keys, data types and allowed values of the config (C1.2–C1.6).

        Runs before any file other than the config is read (C1.7).
        ``industry_non_energy_shares_path`` and ``industry_non_energy_shares_year``
        are checked when the shares file is read (C2.5).

        Raises
        ------
        ValueError
            If the config is not a mapping, a required key is missing, ``null``
            or empty, or a key has a wrong data type or a value outside the
            allowed values. ``null`` for an optional key is removed from the
            config, so that its default applies.
        FileNotFoundError
            If the results or definitions folder does not exist (C1.5).
        """
        if not isinstance(self.config, dict):
            raise ValueError(
                f"Config at {self.config_path} is empty or not a YAML mapping."
            )
        for key in _REQUIRED_CONFIG_KEYS:
            value = self.config.get(key)
            if value is None or (isinstance(value, str) and not value.strip()):
                hint = (
                    " Set it to a valid definitions folder path, or to False to "
                    "evaluate all variables from the mapping file without unit "
                    "conversion."
                    if key == "definitions_path"
                    else ""
                )
                raise ValueError(
                    f"'{key}' not set in config at {self.config_path}.{hint}"
                )
        # null for an optional key means "not set": the default applies (C1.4)
        for key in set(_CONFIG_TYPES) - set(_REQUIRED_CONFIG_KEYS):
            if key in self.config and self.config[key] is None:
                del self.config[key]
        for key, (expected_type, expected) in _CONFIG_TYPES.items():
            if key in self.config and not isinstance(self.config[key], expected_type):
                hint = (
                    ' YAML reads some unquoted codes as booleans; quote it, e.g. country: "NO".'
                    if key == "country" and isinstance(self.config[key], bool)
                    else ""
                )
                raise self._config_error(key, expected, hint)
        if self.config["definitions_path"] is True:
            raise self._config_error("definitions_path", "a folder path or false")
        if not self._is_valid_country_identifier(self.config["country"]):
            raise self._config_error(
                "country", "an ISO 3166-1 alpha-2 code, 'XK', 'EU' or 'all'"
            )
        if self.config.get("aggregation_level", "country") not in ("country", "region"):
            raise self._config_error("aggregation_level", "'country' or 'region'")
        self._validate_config_paths()

    def _validate_config_paths(self) -> None:
        """Check that the configured results and definitions folders exist (C1.5).

        ``mapping_path`` is checked when the mapping file is read.

        Raises
        ------
        FileNotFoundError
            If ``network_results_path`` or ``definitions_path`` (unless
            disabled) does not exist.
        """
        network_results_path = Path(self.config["network_results_path"])
        if not network_results_path.exists():
            raise FileNotFoundError(
                f"Network results folder does not exist: {network_results_path}"
            )
        definitions_path = self.config["definitions_path"]
        if (
            self._uses_definitions(definitions_path)
            and not Path(definitions_path).exists()
        ):
            raise FileNotFoundError(
                f"Definition folder does not exist: {definitions_path}"
            )

    @staticmethod
    def _uses_definitions(definitions_path: str | bool) -> bool:
        """Return ``False`` if ``definitions_path`` disables definitions (C3).

        After :meth:`_validate_config` the value is a path string, ``False``
        or the string ``"false"`` (any case); ``str(False)`` is ``"False"``,
        so one string comparison covers both disabled forms.
        """
        return str(definitions_path).strip().lower() != "false"

    def _read_config(self) -> dict:
        """Read and return the YAML configuration file."""
        with open(self.config_path, "r") as f:
            return yaml.safe_load(f)

    def _read_mappings(self) -> tuple[dict[str, str], dict[str, str]]:
        """Read the YAML mapping file (C4.1, C4.2).

        An entry is either a function name (short form, class ``flow``) or a
        mapping ``{function: <name>, aggregation: <class>}`` (long form,
        ``aggregation`` optional, default ``flow``).

        Returns
        -------
        tuple[dict[str, str], dict[str, str]]
            Function name per variable and aggregation class per variable.

        Raises
        ------
        FileNotFoundError
            If the mapping file does not exist.
        ValueError
            If the mapping file is empty or not a YAML mapping, or an entry is
            neither of the two forms.
        """
        if not self.mappings_path.exists():
            raise FileNotFoundError(f"Mapping file not found: {self.mappings_path}")
        with open(self.mappings_path, "r", encoding="utf-8") as f:
            mappings = yaml.safe_load(f)
        if not isinstance(mappings, dict) or not mappings:
            raise ValueError(
                f"Mapping file {self.mappings_path} is empty or not a mapping of "
                "IAMC variable to function name."
            )
        functions: dict[str, str] = {}
        classes: dict[str, str] = {}
        for variable, entry in mappings.items():
            if isinstance(entry, str):
                entry = {"function": entry}
            if (
                not isinstance(entry, dict)
                or not isinstance(entry.get("function"), str)
                or set(entry) - {"function", "aggregation"}
                or entry.get("aggregation", "flow") not in _AGGREGATION_CLASSES
            ):
                raise ValueError(
                    f"Variable '{variable}': invalid mapping entry {entry!r} in "
                    f"{self.mappings_path}; expected a function name or "
                    "{function: <name>, aggregation: flow | stock | intensive}."
                )
            functions[variable] = entry["function"]
            classes[variable] = entry.get("aggregation", "flow")
        return functions, classes

    def _get_selected_variables(self) -> list[str]:
        """Return the variables selected for evaluation (C3).

        With definitions, the definition variables that have a mapping entry,
        in definition order; without definitions, all mapping variables.
        """
        if self.use_definitions:
            return [
                variable
                for variable in self.dsd.variable.to_pandas()["variable"]
                if variable in self.functions_dict
            ]
        return list(self.functions_dict)

    def _validate_mapped_functions(self) -> None:
        """Check that every selected variable maps to a valid statistics function (C4.4, C5.6).

        Raises
        ------
        ValueError
            If a function does not exist in ``statistics_functions.py``, does
            not declare ``n`` and ``aggregate_per_year`` as its first two
            parameters, or has a parameter other than ``n`` without default.
        """
        stats_module = importlib.import_module(
            "pypsa_validation_processing.statistics_functions"
        )
        for variable in self._get_selected_variables():
            func_name = self.functions_dict[variable]
            func = (
                getattr(stats_module, func_name, None)
                if isinstance(func_name, str)
                else None
            )
            if not callable(func):
                raise ValueError(
                    f"Variable '{variable}': function '{func_name}' not found in "
                    f"statistics_functions.py (mapping file {self.mappings_path})."
                )
            params = [
                p
                for p in inspect.signature(func).parameters.values()
                if p.kind not in (p.VAR_POSITIONAL, p.VAR_KEYWORD)
            ]
            first_two = [p.name for p in params[:2]]
            without_default = [p.name for p in params[1:] if p.default is p.empty]
            if first_two != ["n", "aggregate_per_year"] or without_default:
                raise ValueError(
                    f"Variable '{variable}': function '{func_name}' must declare "
                    "'n' and 'aggregate_per_year' as its first two parameters, "
                    "and all parameters except 'n' need defaults; got "
                    f"{inspect.signature(func)}."
                )

    def _read_pypsa_network_collection(self) -> pypsa.NetworkCollection:
        """Reads in pypsa networks as NetworkCollection from network_results_path / networks.

        The sorted file paths are stored in ``self.network_files``, in the
        order of the networks in the collection.

        Raises
        ------
        FileNotFoundError
            If the ``networks`` folder does not exist or contains no ``.nc`` file.
        """
        nw_path = self.network_results_path / "networks"
        if not nw_path.is_dir():
            raise FileNotFoundError(f"Networks folder does not exist: {nw_path}")
        self.network_files: list[Path] = sorted(nw_path.glob("*.nc"))
        if not self.network_files:
            raise FileNotFoundError(f"No .nc files found in networks folder: {nw_path}")
        return pypsa.NetworkCollection(self.network_files)

    @staticmethod
    def _get_investment_year(n: pypsa.Network, label: str) -> int:
        """Return the investment year of a network (C2.2).

        Uses ``n.meta["wildcards"]["planning_horizons"]``, else
        ``n.meta["wildcards"]["horizon"]``, else the last four-digit group of
        the file name (with a WARNING).

        Parameters
        ----------
        n : pypsa.Network
            Network to inspect.
        label : str
            File name of the network, used for the fallback and in messages.

        Returns
        -------
        int
            The investment year.

        Raises
        ------
        ValueError
            If neither ``n.meta`` nor the file name holds a year.
        """
        wildcards = (getattr(n, "meta", None) or {}).get("wildcards") or {}
        for key in ("planning_horizons", "horizon"):
            if wildcards.get(key) is not None:
                return int(wildcards[key])
        matches = _YEAR_IN_FILE_NAME.findall(label)
        if not matches:
            raise ValueError(
                f"Cannot determine the investment year of network '{label}': "
                "no 'planning_horizons' or 'horizon' in n.meta['wildcards'] and "
                "no four-digit year in the file name."
            )
        year = int(matches[-1])
        logger.warning(
            "Network '%s' has no investment year in n.meta; using %s from the file name.",
            label,
            year,
        )
        return year

    @staticmethod
    def _stringify_keys(value: object) -> object:
        """Recursively convert all mapping keys to ``str`` (C2.3)."""
        if isinstance(value, dict):
            return {
                str(k): Network_Processor._stringify_keys(v) for k, v in value.items()
            }
        if isinstance(value, list):
            return [Network_Processor._stringify_keys(v) for v in value]
        return value

    def _get_energy_totals(
        self, n: pypsa.Network, config: dict | None, label: str
    ) -> pd.DataFrame | None:
        """Return the energy totals of one network, indexed by ``country`` (C2.4).

        Uses ``n.meta["resources"]["energy_totals"]`` (pandas ``split``
        orientation) if present, else the rows of
        ``<network_results_path>/resources/energy_totals.csv`` with
        ``year == config["energy"]["energy_totals_year"]``.

        Parameters
        ----------
        n : pypsa.Network
            Network to inspect.
        config : dict | None
            Network config of the same network (C2.3).
        label : str
            File name of the network, used in messages.

        Returns
        -------
        pd.DataFrame | None
            One row per country, or ``None`` (with a WARNING) if neither
            source is available, the CSV cannot be read, or the selected table
            lacks a column of ``_ENERGY_TOTALS_REQUIRED_COLUMNS``. There is no
            fallback from an incomplete ``n.meta`` table to the CSV. Countries
            with NaN in one of these columns are dropped (with a WARNING).
        """
        resources = (getattr(n, "meta", None) or {}).get("resources") or {}
        table = resources.get("energy_totals")
        csv_path = self.network_results_path / "resources" / "energy_totals.csv"
        energy_totals = None
        if table is not None:
            source = "n.meta['resources']['energy_totals']"
            energy_totals = pd.DataFrame(
                data=table["data"], index=table["index"], columns=table["columns"]
            )
            energy_totals.index.name = "country"
        else:
            source = str(csv_path)
            energy_config = (config or {}).get("energy")
            year = (
                energy_config.get("energy_totals_year")
                if isinstance(energy_config, dict)
                else None
            )
            if not csv_path.exists():
                missing = f"file {csv_path}"
            elif year is None:
                missing = "config key 'energy.energy_totals_year'"
            else:
                try:
                    csv = pd.read_csv(csv_path, index_col=["country", "year"])
                except Exception as exc:
                    csv = None
                    missing = f"a readable file {csv_path} ({exc})"
                if csv is not None:
                    if int(year) in csv.index.get_level_values("year"):
                        energy_totals = csv.xs(int(year), level="year")
                    else:
                        missing = f"rows of year {year} in {csv_path}"
        if energy_totals is not None:
            missing_columns = [
                c
                for c in _ENERGY_TOTALS_REQUIRED_COLUMNS
                if c not in energy_totals.columns
            ]
            if not missing_columns:
                incomplete = energy_totals[_ENERGY_TOTALS_REQUIRED_COLUMNS].isna()
                incomplete = energy_totals.index[incomplete.any(axis=1)]
                if not incomplete.empty:
                    logger.warning(
                        "Network '%s': energy totals in %s have NaN in the D4 "
                        "columns for the countries %s. These countries are "
                        "removed from the energy totals; their aviation and "
                        "navigation demand is weighted with the mean domestic "
                        "share of the other countries where one exists (D4).",
                        label,
                        source,
                        sorted(incomplete),
                    )
                return energy_totals.drop(index=incomplete)
            missing = f"columns {missing_columns} in {source}"
        logger.warning(
            "Network '%s': no energy totals available (missing %s). Variables "
            "whose function declares 'energy_totals' are skipped.",
            label,
            missing,
        )
        return None

    @staticmethod
    def _has_physical_non_energy_method(n: pypsa.Network) -> bool:
        """Return whether *n* carries the inputs of the physical method (C2.5).

        No PyPSA-AT network stores industry production and sector ratios in
        ``n.meta["resources"]`` yet; their format is left to a follow-up spec.
        Until then the physical method is never available.
        """
        return False

    def _read_industry_non_energy_shares(self) -> pd.DataFrame | None:
        """Read and select the Eurostat industry non-energy shares (C2.5).

        Returns
        -------
        pd.DataFrame | None
            Index (``country``, ``carrier``), column ``non_energy_share``,
            one row per country and carrier for the configured
            ``industry_non_energy_shares_year``; ``None`` if
            ``industry_non_energy_shares_path`` is not set (``null`` or an
            empty string), does not exist or cannot be read. A read error is
            kept in ``self.industry_non_energy_shares_error`` for the WARNING
            of ``_collect_network_inputs``.

        Raises
        ------
        ValueError
            If ``industry_non_energy_shares_path`` is not a string, or the file
            was read and ``industry_non_energy_shares_year`` has a wrong type or
            the file fails a check of C2.5.
        """
        self.industry_non_energy_shares_error: str | None = None
        path_value = self.config.get("industry_non_energy_shares_path")
        if isinstance(path_value, str) and not path_value.strip():
            path_value = None
        if path_value is not None and not isinstance(path_value, str):
            raise ValueError(
                "'industry_non_energy_shares_path' must be a path string, "
                f"got: {path_value!r}"
            )
        if path_value is None or not Path(path_value).exists():
            return None

        path = Path(path_value)
        try:
            raw = pd.read_csv(path)
        except (
            OSError,
            UnicodeDecodeError,
            pd.errors.EmptyDataError,
            pd.errors.ParserError,
        ) as exc:
            self.industry_non_energy_shares_error = f"{path} ({exc})"
            return None
        year = self.config.get("industry_non_energy_shares_year")
        if year is None:
            year = "latest"
        if isinstance(year, bool) or not (year == "latest" or isinstance(year, int)):
            raise ValueError(
                "'industry_non_energy_shares_year' must be 'latest' or an integer "
                f"year, got: {year!r}"
            )
        missing_columns = [c for c in _SHARES_COLUMNS if c not in raw.columns]
        if missing_columns:
            raise ValueError(f"Shares file {path} lacks the columns {missing_columns}.")
        countries = raw["country"].astype(str)
        if countries.isin(["EL", "UK"]).any():
            raise ValueError(
                f"Shares file {path} uses the Eurostat codes 'EL'/'UK' instead of "
                "'GR'/'GB'. Regenerate the file with eurostat-energy-balance_processing."
            )
        shares = raw[countries.str.fullmatch(r"[A-Z]{2}")]

        if year == "latest":
            selected = (
                shares.sort_values("year").groupby(["country", "carrier"]).tail(1)
            )
        else:
            selected = shares[shares["year"] == year]
            if selected.empty:
                raise ValueError(f"Shares file {path} has no rows for year {year}.")
        for carrier in _SHARES_CARRIERS:
            if not (selected["carrier"] == carrier).any():
                raise ValueError(
                    f"Shares file {path} has no row for carrier '{carrier}' "
                    f"(industry_non_energy_shares_year: {year})."
                )
        selected = selected.set_index(["country", "carrier"])[["non_energy_share"]]
        if selected.index.duplicated().any():
            raise ValueError(
                f"Shares file {path} has several rows per country and carrier "
                f"for year {year}."
            )
        values = pd.to_numeric(selected["non_energy_share"], errors="coerce")
        invalid = ~(values.between(0, 1) & values.notna())
        if invalid.any():
            raise ValueError(
                f"Shares file {path}: 'non_energy_share' is not a number in [0, 1] "
                f"for {list(selected.index[invalid])}."
            )
        selected["non_energy_share"] = values.astype(float)
        return selected

    def _selected_functions_declare(self, parameter: str) -> bool:
        """Return whether a function selected for evaluation declares *parameter*.

        Parameters
        ----------
        parameter : str
            Parameter name to look for, e.g. ``industry_non_energy_shares``.

        Returns
        -------
        bool
            ``True`` if at least one selected function declares *parameter*.
        """
        stats_module = importlib.import_module(
            "pypsa_validation_processing.statistics_functions"
        )
        functions = [
            getattr(stats_module, str(self.functions_dict[variable]), None)
            for variable in self._get_selected_variables()
        ]
        return any(
            parameter in inspect.signature(func).parameters
            for func in functions
            if callable(func)
        )

    def _collect_network_inputs(self) -> list[dict]:
        """Determine investment year, config and energy totals per network.

        Returns
        -------
        list[dict]
            One dict per network of ``self.network_collection`` (same order)
            with keys ``investment_year``, ``config``, ``energy_totals``,
            ``industry_non_energy_shares`` and ``physical_non_energy_method``.

        Raises
        ------
        ValueError
            If an investment year cannot be determined or occurs twice.
        """
        inputs: list[dict] = []
        for i in range(len(self.network_collection)):
            n = self.network_collection[i]
            files = self.network_files
            label = files[i].name if i < len(files) else str(n.name)
            year = self._get_investment_year(n, label)
            config = self._get_network_config(n, year)
            inputs.append(
                {
                    "investment_year": year,
                    "config": config,
                    "energy_totals": self._get_energy_totals(n, config, label),
                    "industry_non_energy_shares": self.industry_non_energy_shares,
                    "physical_non_energy_method": self._has_physical_non_energy_method(
                        n
                    ),
                }
            )
        needs_shares = self._selected_functions_declare(
            "industry_non_energy_shares"
        ) and not all(entry["physical_non_energy_method"] for entry in inputs)
        if needs_shares and self.industry_non_energy_shares is None:
            reason = (
                f"file not readable: {self.industry_non_energy_shares_error}"
                if self.industry_non_energy_shares_error
                else "'industry_non_energy_shares_path' not set or file not "
                f"existing: {self.config.get('industry_non_energy_shares_path')!r}"
            )
            logger.warning(
                "No industry non-energy shares available (%s). Variables whose "
                "function declares 'industry_non_energy_shares' are skipped for "
                "networks without industry production data.",
                reason,
            )
        years = [entry["investment_year"] for entry in inputs]
        duplicates = sorted({year for year in years if years.count(year) > 1})
        if duplicates:
            raise ValueError(
                f"Several networks in {self.network_results_path / 'networks'} "
                f"have the same investment year: {duplicates}"
            )
        return inputs

    def read_definitions(self) -> nomenclature.DataStructureDefinition:
        """Read IAMC variable definitions from the definitions folder.

        Populates ``dsd`` with a
        :class:`nomenclature.DataStructureDefinition` built from
        ``self.definitions_path`` and returns it.

        Returns
        -------
        nomenclature.DataStructureDefinition
            The loaded data structure definition.
        """
        dsd = nomenclature.DataStructureDefinition(self.definitions_path)
        return dsd

    def _execute_function_for_variable(
        self,
        variable: str,
        n: pypsa.Network,
        config: dict | None = None,
        energy_totals: pd.DataFrame | None = None,
        industry_non_energy_shares: pd.DataFrame | None = None,
        physical_non_energy_method: bool = False,
        investment_year: int | None = None,
    ) -> pd.Series | None:
        """Look up and execute the statistics function for a single variable.

        Looks up *variable* in ``self.functions_dict``, imports the
        corresponding function from :mod:`pypsa_validation_processing.statistics_functions`,
        calls it with ``self.network_collection``, and returns the result.

        Parameters
        ----------
        variable : str
            IAMC variable name to process.
        n : pypsa.Network
            PyPSA network to process.
        config : dict | None, optional
            Network config of the corresponding investment year.
            Passed to the statistics function only if the function's
            signature includes a ``config`` parameter.
        energy_totals : pd.DataFrame | None, optional
            Energy totals of the corresponding investment year.
            Passed only if the function's signature includes an
            ``energy_totals`` parameter.
        industry_non_energy_shares : pd.DataFrame | None, optional
            Eurostat industry non-energy shares (C2.5). Passed only if the
            function's signature includes an ``industry_non_energy_shares``
            parameter.
        physical_non_energy_method : bool, optional
            Whether *n* provides the physical method for non-energy use
            (C2.5). If ``True``, a function declaring
            ``industry_non_energy_shares`` is called even without the table.
        investment_year : int | None, optional
            Investment year of *n*, used in skip messages.

        Returns
        -------
        pd.Series | None
            Computed values for the variable, or ``None`` if no function
            is mapped to it, if a declared input (``config``,
            ``energy_totals``, ``industry_non_energy_shares``) is ``None``,
            or if the function raises
            :class:`~pypsa_validation_processing.utils.MissingInputError`.
            Each skip is logged as WARNING.

        Raises
        ------
        ValueError
            If the function's return value is structurally invalid (C6.9),
            including ``None``.
        """
        func_name = self.functions_dict.get(variable)
        if func_name is None:
            return None

        stats_module = importlib.import_module(
            "pypsa_validation_processing.statistics_functions"
        )
        # existence is checked at initialisation (C4, _validate_mapped_functions)
        func = getattr(stats_module, func_name)

        params = self._function_parameter_cache.get(func)
        if params is None:
            params = set(inspect.signature(func).parameters)
            self._function_parameter_cache[func] = params
        kwargs: dict = {"aggregate_per_year": self.aggregate_per_year}
        optional_inputs = (
            ("config", config),
            ("energy_totals", energy_totals),
            ("industry_non_energy_shares", industry_non_energy_shares),
        )
        for name, value in optional_inputs:
            if name not in params:
                continue
            if value is None and not (
                name == "industry_non_energy_shares" and physical_non_energy_method
            ):
                logger.warning(
                    "Variable %s: skipped, function '%s' declares '%s' but it is "
                    "not available for the network of investment year %s.",
                    variable,
                    func_name,
                    name,
                    investment_year,
                )
                return None
            kwargs[name] = value

        try:
            result = func(n, **kwargs)
        except MissingInputError as exc:
            logger.warning(
                "Variable %s: skipped, function '%s' is missing input '%s'.",
                variable,
                func_name,
                exc,
            )
            return None
        self._validate_result(variable, result, n)
        return result

    def _validate_result(self, variable: str, result: object, n: pypsa.Network) -> None:
        """Check the structure of a statistics-function result (C6.8, C6.9).

        Values themselves (zero, NaN, sign, magnitude) are not checked.

        Parameters
        ----------
        variable : str
            IAMC variable the result belongs to, used in the message.
        result : object
            Return value of the statistics function.
        n : pypsa.Network
            Evaluated network; its ``buses.location``, ``carriers`` and
            ``snapshots`` define the valid locations, carrier labels and columns.

        Raises
        ------
        ValueError
            If the result violates C6.1, C6.2, C6.4–C6.7 or C6.10–C6.12
            (``quantity`` level), naming the variable and the violation.
        """
        expected = pd.Series if self.aggregate_per_year else pd.DataFrame
        violation = None
        if not isinstance(result, expected):
            violation = (
                f"expected pd.{expected.__name__} for aggregate_per_year="
                f"{self.aggregate_per_year}, got {type(result).__name__} (C6.1, C6.2)"
            )
        elif not isinstance(result.index, pd.MultiIndex) or not {
            "location",
            "unit",
        }.issubset(result.index.names):
            violation = (
                "index must be a MultiIndex with levels 'location' and 'unit', "
                f"got {list(result.index.names)} (C6.1, C6.2)"
            )
        elif result.empty:
            violation = "result has zero rows (C6.7)"
        # Only the values are checked; ``location`` and ``unit`` are index
        # levels (checked above), not columns, so they never enter the dtypes.
        elif not all(
            pd.api.types.is_numeric_dtype(dtype)
            for dtype in (
                [result.dtype] if isinstance(result, pd.Series) else result.dtypes
            )
        ):
            violation = "values must be numeric (C6.4)"
        else:
            violation = self._invalid_quantity_level(
                result, self.aggregation_classes.get(variable, "flow")
            ) or self._invalid_result_labels(result, n)
        if violation is not None:
            raise ValueError(
                f"Variable '{variable}': invalid result of function "
                f"'{self.functions_dict.get(variable)}': {violation}."
            )

    @staticmethod
    def _invalid_quantity_level(
        result: pd.Series | pd.DataFrame, aggregation: str
    ) -> str | None:
        """Return the violation of the ``quantity`` level rules (C6.10–C6.12), if any.

        Parameters
        ----------
        result : pd.Series | pd.DataFrame
            Result with a MultiIndex.
        aggregation : str
            Aggregation class of the variable (C4.5).

        Returns
        -------
        str | None
            Description of the violation, or ``None`` if the level is valid.
        """
        names = list(result.index.names)
        if aggregation != "intensive":
            if "quantity" in names:
                return f"level 'quantity' is reserved for intensive variables, class is '{aggregation}'"
            return None
        if "quantity" not in names:
            return "intensive result needs a level 'quantity' with 'value' and 'weight'"
        quantity = result.index.get_level_values("quantity")
        foreign = sorted(set(quantity) - {"value", "weight"})
        if foreign:
            return (
                f"level 'quantity' has values {foreign}; allowed are 'value', 'weight'"
            )
        others = [name for name in names if name != "quantity"]
        keys = result.index.droplevel("quantity")
        value_keys = keys[quantity == "value"]
        weight_keys = keys[quantity == "weight"]
        if value_keys.duplicated().any() or weight_keys.duplicated().any():
            return "duplicate rows per 'quantity'"
        unpaired = value_keys.symmetric_difference(weight_keys)
        if len(unpaired):
            return f"rows without matching 'value'/'weight' row {list(unpaired[:3])} (levels {others})"
        weights = result[quantity == "weight"]
        if (weights < 0).to_numpy().any():
            return "negative weight"
        return None

    @staticmethod
    def _invalid_result_labels(
        result: pd.Series | pd.DataFrame, n: pypsa.Network
    ) -> str | None:
        """Return the first label violation of *result* (C6.2, C6.5, C6.6), if any.

        Parameters
        ----------
        result : pd.Series | pd.DataFrame
            Result with a MultiIndex containing ``location`` and ``unit``.
        n : pypsa.Network
            Evaluated network.

        Returns
        -------
        str | None
            Description of the violation, or ``None`` if all labels are valid.
        """
        # a unit may share its name with a carrier of n (SC-46)
        units = result.index.get_level_values("unit").unique()
        invalid_units = [
            u
            for u in units
            if not isinstance(u, str) or not u.strip() or u not in UNITS_MAPPING
        ]
        if invalid_units:
            return f"invalid units {invalid_units} (C6.5, C9.1)"
        if "location" not in n.buses.columns:
            return "the network has no column 'location' in n.buses (C6.6)"
        locations = set(n.buses.location.dropna()) - {""}
        invalid_locations = [
            loc
            for loc in result.index.get_level_values("location").unique()
            if loc not in locations
        ]
        if invalid_locations:
            return f"locations {invalid_locations} are not in n.buses.location (C6.6)"
        if isinstance(result, pd.DataFrame):
            foreign = result.columns[~result.columns.isin(n.snapshots)]
            if len(foreign):
                return (
                    f"columns {list(foreign[:3])} are not snapshots of the "
                    "network (C6.2)"
                )
        return None

    def _aggregate_to_country(self, result: pd.DataFrame) -> pd.DataFrame:
        """Aggregate a regional Series/DataFrame to country level by summing regions.

        Parameters
        ----------
        result : pd.DataFrame
            DataFrame with MultiIndex containing at least ``location``
            and ``unit`` levels

        Returns
        -------
        pd.DataFrame
            When ``self.country`` is a specific code: DataFrame with
            MultiIndex containing only the ``unit`` level (regions filtered to
            the configured country and summed). ``country: EU`` sums the
            locations of the 27 member states (C8.8).

            When ``self.country == "all"``: DataFrame with MultiIndex
            ``["country", "unit"]`` where each country's regions are summed
            independently (country derived from the first two characters of the
            location identifier).
        """
        if self.country == "all":
            # Derive 2-letter country code from location prefix, then group by
            # (country, unit) so each country is summed independently.
            locations = result.index.get_level_values("location")
            countries = pd.Index([loc[:2] for loc in locations], name="country")
            units = result.index.get_level_values("unit")
            new_index = pd.MultiIndex.from_arrays(
                [countries, units], names=["country", "unit"]
            )
            result = pd.DataFrame(
                result.values, index=new_index, columns=result.columns
            )
            # dropna=False keeps null units, so _map_unit_level rejects them
            return result.groupby(["country", "unit"], dropna=False).sum()
        return (
            result.loc[self._country_mask(result)].groupby("unit", dropna=False).sum()
        )

    def _country_mask(self, result: pd.DataFrame) -> np.ndarray:
        """Return which rows of *result* belong to the configured country (C8).

        ``country: EU`` selects the locations of the 27 member states
        (C8.8); every other code selects the locations starting with it.

        Parameters
        ----------
        result : pd.DataFrame
            DataFrame with MultiIndex containing a ``location`` level.

        Returns
        -------
        np.ndarray
            One boolean flag per row.
        """
        locations = result.index.get_level_values("location")
        if self.country == "EU":
            return locations.str[:2].isin(EU_MEMBER_STATES)
        return locations.str.startswith(self.country)

    def _filter_to_regions(self, result: pd.DataFrame) -> pd.DataFrame:
        """Filter a regional Series to the all regions of the given country.

        Parameters
        ----------
        result : pd.DataFrame
            DataFrame with MultiIndex containing at least ``location`` and ``unit``
            levels, as returned by statistics functions.

        Returns
        -------
        pd.DataFrame
            Datafrme with MultiIndex containing levels ``location`` and ``unit``.

        Notes
        -----
        When ``self.country == "all"``, all regions are returned without
        filtering.  When ``self.country == "EU"``, only locations whose
        two-character country code is an EU member state are returned (C8.8).
        For any other specific country code, only locations starting with that
        code are returned.
        """
        if self.country == "all":
            return result
        return result.loc[self._country_mask(result)]

    def _select_aggregation_result(
        self, result: pd.Series | pd.DataFrame
    ) -> pd.DataFrame:
        """Return result at configured aggregation level (country or region)."""
        if self.aggregation_level == "country":
            return self._aggregate_to_country(result)
        return self._filter_to_regions(result)

    def _map_unit_level(self, data: pd.DataFrame, variable: str) -> pd.DataFrame:
        """Normalise the ``unit`` index level using ``UNITS_MAPPING`` (C9.1).

        Parameters
        ----------
        data : pd.DataFrame
            DataFrame with a ``unit`` index level (or a plain ``unit`` index).
        variable : str
            IAMC variable the data belongs to, used in the message.

        Returns
        -------
        pd.DataFrame
            *data* with normalised units.

        Raises
        ------
        ValueError
            If a unit is not a key of ``UNITS_MAPPING``; it never becomes NaN.
        """
        units = data.index.get_level_values("unit")
        unknown = sorted(set(units) - set(UNITS_MAPPING), key=str)
        if unknown:
            raise ValueError(
                f"Variable '{variable}': units {unknown} are not keys of "
                "UNITS_MAPPING (C9.1)."
            )
        if isinstance(data.index, pd.MultiIndex):
            idx_frame = data.index.to_frame(index=False)
            idx_frame["unit"] = idx_frame["unit"].map(UNITS_MAPPING)
            data.index = pd.MultiIndex.from_frame(idx_frame)
            return data

        data.index = data.index.map(UNITS_MAPPING)
        data.index.name = "unit"
        return data

    def _postprocess_group_levels(self) -> list[str]:
        """Return grouping levels based on configured aggregation granularity."""
        if self.aggregation_level == "country":
            if self.country == "all":
                return ["variable", "country", "unit"]
            return ["variable", "unit"]
        return ["variable", "location", "unit"]

    def _postprocess_statistics_result(
        self, variable: str, result: pd.Series | pd.DataFrame
    ) -> pd.DataFrame:
        """Format a statistics-function result into a DataFrame.

        Applies aggregation based on ``self.aggregation_level``:

        - ``"country"``: sums all regions via :meth:`_aggregate_to_country`,
          then returns a DataFrame grouped by ``["variable", "unit"]``.
        - ``"region"``: keeps all regions, returns a DataFrame grouped
          by ``["variable", "location", "unit"]``.

        ``flow`` and ``stock`` variables are summed. ``intensive`` variables
        (C4.5) are aggregated as weighted mean Σ vᵢ·wᵢ / Σ wᵢ using their
        ``weight`` rows; a group with Σ wᵢ = 0 gets NaN (A-5). The ``quantity``
        level and the ``weight`` rows are dropped (C8.2, C8.6). NaN values
        and weights (e.g. a carrier missing in a region) count as ``0.0``.

        When ``self.aggregate_per_year`` is ``True`` the input *result* is a
        :class:`pandas.Series` and a ``"value"`` column is produced.
        When ``False`` the input is a :class:`pandas.DataFrame` with snapshot
        timestamps as columns, which are preserved in the output.

        Parameters
        ----------
        variable : str
            IAMC variable name.
        result : pd.Series | pd.DataFrame
            Series (``aggregate_per_year=True``) or DataFrame
            (``aggregate_per_year=False``) with MultiIndex
            ``["location", "unit"]`` (plus possible extra levels) as returned
            by statistics functions.

        Returns
        -------
        pd.DataFrame
            DataFrame with ``variable``, ``unit`` (and ``location`` when
            ``aggregation_level="region"``), and ``value`` column or snapshot
            columns, grouped accordingly.
        """
        if self.aggregation_classes.get(variable, "flow") == "intensive":
            values = result.xs("value", level="quantity")
            weights = result.xs("weight", level="quantity").reindex(values.index)
            weighted = self._sum_over_groups(variable, values * weights)
            total = self._sum_over_groups(variable, weights)
            # weighted mean; a group without weight gets NaN (C8.2, A-5)
            return weighted / total.where(total != 0)
        return self._sum_over_groups(variable, result)

    def _sum_over_groups(self, variable: str, result: pd.DataFrame) -> pd.DataFrame:
        """Sum *result* per region label and normalised unit (C8 steps 1–3).

        Parameters
        ----------
        variable : str
            IAMC variable name, added as index level ``variable``.
        result : pd.DataFrame
            DataFrame with MultiIndex containing ``location`` and ``unit``.

        Returns
        -------
        pd.DataFrame
            Sums grouped by :meth:`_postprocess_group_levels`.

        Raises
        ------
        ValueError
            If a unit is unknown, or the variable has several units after
            normalisation, also without unit conversion (C9.5).
        """
        processed = self._select_aggregation_result(result)
        processed = self._map_unit_level(processed, variable)
        units = processed.index.get_level_values("unit").unique()
        if len(units) > 1:
            raise ValueError(
                f"Variable '{variable}' has several units after normalisation: "
                f"{sorted(units)} (C9.5)."
            )

        df = pd.concat({variable: processed}, names=["variable"])
        return df.groupby(self._postprocess_group_levels()).sum()

    def structure_pyam_from_pandas(self, df: pd.DataFrame) -> pyam.IamDataFrame:
        """Creates a pyam.IamDataFrame from a pandas DataFrame.

        Parameters
        ----------
        df : pd.DataFrame
            DataFrame with IAMC variables as columns and years as index.

        Returns
        -------
        pyam.IamDataFrame
            A pyam.IamDataFrame with IAMC variables as columns and years as index.

        Notes
        -----
        When ``aggregation_level="country"``, region labels are country codes by
        default. If ``map_country_codes_to_names`` is ``True`` in config, country
        codes are mapped to full names via :data:`REGION_MAPPING`. For
        ``country="all"``, the ``country`` column in *df* (populated by
        :meth:`_aggregate_to_country`) is used as the region dimension, one row
        per country. When ``aggregation_level="region"``, the ``location`` column
        in *df* is used directly.
        """
        df = format_timestamps(df)
        # add 'variable' and 'unit' columns
        df = df.reset_index()
        # rename columns if needed
        col_renaming_dict = {
            "variable": "variable_name",
            "unit": "unit_pypsa",
            "country": "location",
        }
        df = df.rename(
            columns={k: v for k, v in col_renaming_dict.items() if k in df.columns}
        )

        if self.aggregation_level == "country" and self.country != "all":
            df["location"] = self.country

        if self.map_country_codes_to_names:
            # Map 2-letter country codes and nuts2 / nuts3 regions code
            # to full names (en for country-codes, de for nuts2/nuts3)
            df["location"] = df["location"].map(lambda c: REGION_MAPPING.get(c, c))

        if self.aggregation_level == "country":
            if self.country == "all":

                dsd = pyam.IamDataFrame(
                    data=df.drop_duplicates(),
                    model=self.model_name,
                    scenario=self.scenario_name,
                    region="location",
                    variable="variable_name",
                    unit="unit_pypsa",
                )
            else:
                dsd = pyam.IamDataFrame(
                    data=df.drop_duplicates(),
                    model=self.model_name,
                    scenario=self.scenario_name,
                    region="location",
                    variable="variable_name",
                    unit="unit_pypsa",
                )
        else:
            # region: use column "location" for pyams region-variable
            dsd = pyam.IamDataFrame(
                data=df.drop_duplicates(),
                model=self.model_name,
                scenario=self.scenario_name,
                region="location",
                variable="variable_name",
                unit="unit_pypsa",
            )
        dsd = self._convert_units_to_common_definitions(dsd)

        return dsd

    def _convert_units_to_common_definitions(
        self, iam_df: pyam.IamDataFrame
    ) -> pyam.IamDataFrame:
        """Processes unit conversion from current unit to units defined in ``self.common_dsd`` if configured.
        Leaves the structure unchanged. Leaves the IamDataFrame unchanged if ``self.common_dsd`` is not initialized.

        Parameters
        ----------
        iam_df : pyam.IamDataFrame
            The IamDataFrame to process for unit conversion.

        Returns
        -------
        pyam.IamDataFrame
            The processed IamDataFrame.

        Raises
        ------
        ValueError
            If the IamDataFrame contains multiple units for a single variable.
        ValueError
            If the IamDataFrame contains no units for a single variable.
        ValueError
            If the IamDataFrame contains no units for a single variable.
        RuntimeError
            If ``self.common_dsd`` is not initialized.
        """
        if self.common_dsd is None:
            return iam_df

        converted_parts: list[pyam.IamDataFrame] = []
        for variable in dict.fromkeys(iam_df.variable):
            var_df = iam_df.filter(variable=variable)
            units = list(var_df.unit)
            if not units:
                raise ValueError(
                    f"No unit found for variable '{variable}' in IamDataFrame."
                )
            if len(set(units)) != 1:
                raise ValueError(
                    f"Variable '{variable}' has multiple units in IamDataFrame: {sorted(set(units))}"
                )

            current_unit = units[0]
            try:
                target_unit = self._get_unit_from_common_definitions(variable)
            except KeyError as exc:
                raise RuntimeError(
                    f"Variable '{variable}' not found in common definitions: {exc}"
                ) from exc

            if current_unit != target_unit:
                try:
                    var_df = var_df.convert_unit(current=current_unit, to=target_unit)
                except (ValueError, pyam.IamDataError) as exc:
                    raise ValueError(
                        f"Failed to convert units for variable '{variable}' from "
                        f"'{current_unit}' to '{target_unit}': {exc}"
                    ) from exc

            converted_parts.append(var_df)

        return pyam.concat(converted_parts)

    def _get_unit_from_common_definitions(self, variable: str) -> str:
        """Reads the unit from the common definitions and returns it for a given variable

        Parameters
        ----------
        variable : str
            The variable name for which to retrieve the unit.

        Returns
        -------
        str
            The unit for the given variable.

        Raises
        ------
        KeyError
            If the variable is not found in the common definitions.
        KeyError
            If the unit is not found for the variable in the common definitions.
        ValueError
            If a list of several units cannot be parsed, or a unit list is
            empty (``"[]"``); there is no fallback unit (C9.3).
        RuntimeError
            If ``self.common_dsd`` is not initialized.

        Notes
        -----
        If multiple units are defined for one variable (in one entry of this variable!),
        the first one of these variables is taken. If there are more then one definitions for
        the searched variable, the first entry is taken and a warning is logged.
        """
        if self.common_dsd is None:
            raise RuntimeError("Common definitions are not initialized.")

        variables_df = self.common_dsd.variable.to_pandas()
        variable_col = "variable" if "variable" in variables_df.columns else "Variable"
        unit_col = "unit" if "unit" in variables_df.columns else "Unit"

        if variable_col not in variables_df.columns:
            raise KeyError("Variable column not found in common definitions.")
        if unit_col not in variables_df.columns:
            raise KeyError("Unit column not found in common definitions.")

        match = variables_df.loc[variables_df[variable_col] == variable]
        if match.empty:
            raise KeyError(f"Variable '{variable}' not defined in common definitions.")
        if len(match) > 1:
            logger.warning(
                "Multiple definitions found for variable '%s' in common definitions. Take first one: %s",
                variable,
                match.iloc[0],
            )

        target_unit = match.iloc[0][unit_col]
        if pd.isna(target_unit):
            raise KeyError(
                f"Unit information not found for variable '{variable}' in common definitions."
            )
        stripped = str(target_unit).strip()
        if stripped.startswith("[") and stripped.endswith("]") and "," not in stripped:
            # a bracketed unit without comma is a single-element list (C9.3)
            target_unit = stripped[1:-1].strip().strip("'\"").strip()
            if not target_unit:
                raise ValueError(
                    f"Empty unit list {stripped!r} of variable '{variable}' in the "
                    "definitions (C9.3)."
                )
            return target_unit
        if ("[" in target_unit) and ("]" in target_unit) and ("," in target_unit):
            logger.info(
                "Several possible units defined for variable '%s' in common definitions. Take first one:",
                variable,
            )
            try:
                target_unit = ast.literal_eval(target_unit)[0]
            except (ValueError, SyntaxError, TypeError, IndexError) as exc:
                raise ValueError(
                    f"Cannot parse the unit list {target_unit!r} of variable "
                    f"'{variable}' in the definitions (C9.3): {exc}"
                ) from exc
            logger.info(target_unit)
        return str(target_unit)

    @staticmethod
    def _deep_merge(base: dict, override: dict) -> dict:
        """Return *base* updated recursively with *override* (override wins)."""
        merged = dict(base)
        for key, value in override.items():
            if isinstance(value, dict) and isinstance(merged.get(key), dict):
                merged[key] = Network_Processor._deep_merge(merged[key], value)
            else:
                merged[key] = value
        return merged

    def _read_network_config_file(
        self, investment_year: int, log_level: int
    ) -> dict | None:
        """Read ``<network_results_path>/configs/config*<year>.yaml``.

        Parameters
        ----------
        investment_year : int
            Investment year used in the file pattern.
        log_level : int
            Logging level for problems (no file, several files, unreadable
            file, root not a mapping).

        Returns
        -------
        dict | None
            Content of the first matching file in lexicographic order, or
            ``None`` if no file matches, it cannot be read or its root is not
            a mapping.
        """
        config_pattern = str(
            self.network_results_path / "configs" / f"config*{investment_year}.yaml"
        )
        matching_files = sorted(glob.glob(config_pattern))
        if not matching_files:
            logger.log(
                log_level,
                "No config file found for investment year %s at pattern '%s'",
                investment_year,
                config_pattern,
            )
            return None
        selected_config_file = matching_files[0]
        if len(matching_files) > 1:
            logger.log(
                log_level,
                "Multiple config files found for investment year %s: %s; using '%s'",
                investment_year,
                matching_files,
                selected_config_file,
            )
        try:
            with open(selected_config_file, "r") as f:
                network_config = yaml.safe_load(f)
        except Exception as exc:
            logger.log(
                log_level,
                "Could not load config file '%s': %s",
                selected_config_file,
                exc,
            )
            return None
        if not isinstance(network_config, dict):
            logger.log(
                log_level,
                "Config file '%s' is not a mapping (got %s); it is ignored.",
                selected_config_file,
                type(network_config).__name__,
            )
            return None
        return network_config

    def _get_network_config(
        self, n: pypsa.Network, investment_year: int
    ) -> dict | None:
        """Return the network config of one network (C2.3).

        ``n.meta`` without ``wildcards`` and ``resources`` is deep-merged
        over the content of ``<network_results_path>/configs/config*<year>.yaml``:
        values in ``n.meta`` win, keys missing from ``n.meta`` are taken from
        the file.

        Parameters
        ----------
        n : pypsa.Network
            Network whose ``n.meta`` is used.
        investment_year : int
            Investment year of *n*, used to find the config file.

        Returns
        -------
        dict | None
            The merged config with all mapping keys converted to ``str``, or
            ``None`` if neither ``n.meta`` nor a readable config file holds
            any config.

        Notes
        -----
        Problems with the config file (none, several, unreadable, root not a
        mapping) are logged as WARNING if ``n.meta`` holds no config, else as
        INFO.
        """
        meta = getattr(n, "meta", None) or {}
        meta_config = self._stringify_keys(
            {k: v for k, v in meta.items() if k not in ("wildcards", "resources")}
        )
        file_config = self._stringify_keys(
            self._read_network_config_file(
                investment_year, logging.INFO if meta_config else logging.WARNING
            )
        )
        if not meta_config and file_config is None:
            return None
        return self._deep_merge(file_config or {}, meta_config)

    def calculate_variables_values(self) -> None:
        """Calculate values for all defined variables.

        Iterates over all variables in ``self.dsd`` (or, when
        ``self.use_definitions`` is ``False``, over every variable in
        ``self.functions_dict``), calls :meth:`_execute_function_for_variable`
        for each one, and assembles the results.

        When ``self.aggregate_per_year`` is ``True`` (default), assembles a
        single :class:`pyam.IamDataFrame` with one column per investment year
        and stores it in ``self.dsd_with_values``.

        When ``self.aggregate_per_year`` is ``False``, stores a
        ``list[tuple[int, pyam.IamDataFrame]]`` in ``self.dsd_with_values``,
        one entry per investment year.  Each :class:`pyam.IamDataFrame`
        contains the full time-series for that year.

        Applies aggregation based on ``self.aggregation_level`` config.

        Raises
        ------
        RuntimeError
            If no variable produced values for any network.
        """
        merge_keys = (
            ["variable", "country", "unit"]
            if (self.aggregation_level == "country" and self.country == "all")
            else (
                ["variable", "unit"]
                if self.aggregation_level == "country"
                else ["variable", "location", "unit"]
            )
        )
        container_investment_years = []
        for i in range(0, self.network_collection.__len__()):
            n = self.network_collection[i]
            network_inputs = self.network_inputs[i]
            investment_year = network_inputs["investment_year"]

            variables = (
                self.dsd.variable.to_pandas()["variable"]
                if self.use_definitions
                else list(self.functions_dict.keys())
            )
            results = []
            for variable in variables:
                result = self._execute_function_for_variable(
                    variable,
                    n,
                    config=network_inputs["config"],
                    energy_totals=network_inputs["energy_totals"],
                    industry_non_energy_shares=network_inputs.get(
                        "industry_non_energy_shares"
                    ),
                    physical_non_energy_method=network_inputs.get(
                        "physical_non_energy_method", False
                    ),
                    investment_year=investment_year,
                )
                if result is not None:
                    # if aggregate_per_year, function returns a Series - convert to DataFrame.
                    if self.aggregate_per_year:
                        result = result.to_frame(name="value")
                    copperplate = (
                        result.index.get_level_values("location")
                        == COPPERPLATE_LOCATION
                    )
                    result = result.loc[~copperplate]
                    if result.empty:
                        continue
                    results.append(
                        self._postprocess_statistics_result(variable, result)
                    )

            if results:
                year_df = pd.concat(results, ignore_index=False)
                if self.aggregate_per_year:
                    year_df.rename(
                        columns={"value": str(investment_year)}, inplace=True
                    )
                    container_investment_years.append(year_df)
                else:
                    # Replace the year component of each snapshot timestamp with
                    # the investment year so that e.g. 2019-01-01 becomes 2050-01-01.
                    year_df.columns = year_df.columns.map(
                        lambda ts: ts.replace(year=int(investment_year))
                    )
                    iam_df = self.structure_pyam_from_pandas(year_df)
                    container_investment_years.append((investment_year, iam_df))

        if not container_investment_years:
            raise RuntimeError(
                "No variable produced values for any network in "
                f"{self.network_results_path / 'networks'}; see the warnings above."
            )
        if self.aggregate_per_year:
            ds_with_values = container_investment_years[0]
            if len(container_investment_years) > 1:
                for year_df in container_investment_years[1:]:
                    ds_with_values = ds_with_values.merge(
                        year_df, on=merge_keys, how="outer"
                    )
            self.dsd_with_values = self.structure_pyam_from_pandas(ds_with_values)
        else:
            self.dsd_with_values = container_investment_years

    def _output_name(self) -> str:
        """Return ``<model>_<scenario>_<level>[_<country>]`` for output names (C10.3).

        ``_<country>`` is omitted for ``country: all``; all tokens are
        sanitised by :meth:`_sanitize_path_token`.
        """
        tokens = [
            self.model_name_path_token,
            self.scenario_name_path_token,
            self.aggregation_level,
        ]
        if self.country != "all":
            tokens.append(self.country_path_token)
        return "_".join(tokens)

    def write_output_to_xlsx(self) -> Path:
        """Write the computed IAMC data to an Excel file (or files) (C10).

        ``<name>`` is ``<model>_<scenario>_<level>[_<country>]``
        (:meth:`_output_name`), ``<level>`` the ``aggregation_level``.

        - When ``aggregate_per_year=True``: writes a single file
          ``<self.path_dsd_with_values>/PYPSA_<name>.xlsx``.
        - When ``aggregate_per_year=False``: creates a sub-folder
          ``<self.path_dsd_with_values>/PYPSA_timeseries_<name>/``
          and writes one file per investment year named
          ``PYPSA_<name>_<year>.xlsx``.

        The output directory is created if it does not exist.

        Returns
        -------
        Path
            Path to the written file (``aggregate_per_year=True``) or to the
            folder containing all per-year files (``aggregate_per_year=False``).

        Raises
        ------
        RuntimeError
            If :meth:`calculate_variables_values` has not been called yet.
        """
        if self.dsd_with_values is None:
            raise RuntimeError(
                "No data available. Call calculate_variables_values() first."
            )

        name = self._output_name()
        if self.aggregate_per_year:
            file_path = self.path_dsd_with_values / f"PYPSA_{name}.xlsx"
            file_path.parent.mkdir(parents=True, exist_ok=True)
            self.dsd_with_values.to_excel(file_path)
            return file_path
        folder_path = self.path_dsd_with_values / f"PYPSA_timeseries_{name}"
        folder_path.mkdir(parents=True, exist_ok=True)
        for investment_year, iam_df in self.dsd_with_values:
            iam_df.to_excel(folder_path / f"PYPSA_{name}_{investment_year}.xlsx")
        return folder_path
