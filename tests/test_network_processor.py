"""Tests for pypsa_validation_processing.class_definitions.Network_Processor."""

from __future__ import annotations

import logging
import re
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import pandas as pd
import yaml

from pypsa_validation_processing.class_definitions import Network_Processor
from conftest import MockPyPSANetwork, MockNetworkCollection

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def mock_config_dict() -> dict:
    """Fixture providing a mock configuration dictionary."""
    return {
        "country": "AT",
        "model_name": "AT_KN2040",
        "scenario_name": "test",
        "definitions_path": "/tmp/definitions",
        "network_results_path": "/tmp/network_results",
    }


@pytest.fixture
def mock_definitions_path(tmp_path: Path) -> Path:
    """Fixture providing a mock definitions directory."""
    defs_path = tmp_path / "definitions"
    defs_path.mkdir()

    # Create a minimal definitions file (CSV format expected by nomenclature)
    definitions_file = defs_path / "variables.csv"
    definitions_file.write_text(
        "Variable\n"
        "Final Energy [by Carrier]|Electricity\n"
        "Final Energy [by Sector]|Transportation\n"
    )
    return defs_path


@pytest.fixture
def mock_network_results_path(tmp_path: Path) -> Path:
    """Fixture providing a mock network results directory with networks."""
    nw_path = tmp_path / "networks"
    nw_path.mkdir(parents=True, exist_ok=True)

    # Create dummy network files
    for year in [2020, 2030]:
        (nw_path / f"base_s_adm__none_{year}.nc").touch()
    return nw_path.parent


@pytest.fixture
def mock_config_file(
    tmp_path: Path, mock_definitions_path: Path, mock_network_results_path: Path
) -> Path:
    """Fixture providing a temporary config file for testing."""
    config_content = f"""
country: AT
model_name: AT_KN2040
scenario_name: test_scenario
definitions_path: {mock_definitions_path}
network_results_path: {mock_network_results_path}
output_path: {tmp_path / 'output.xlsx'}
"""
    config_file = tmp_path / "config.yaml"
    config_file.write_text(config_content)
    return config_file


# ---------------------------------------------------------------------------
# Tests for Network_Processor initialization
# ---------------------------------------------------------------------------


class TestNetworkProcessorInit:
    """Test Network_Processor initialization and configuration loading."""

    def test_init_with_valid_config(self, mock_config_file: Path):
        """Test initialization with a valid configuration file."""
        with patch(
            "pypsa_validation_processing.class_definitions.pypsa.NetworkCollection"
        ):
            with patch(
                "pypsa_validation_processing.class_definitions.nomenclature.DataStructureDefinition"
            ):
                processor = Network_Processor(config_path=mock_config_file)
                assert processor.country == "AT"
                assert processor.model_name == "AT_KN2040"
                assert processor.scenario_name == "test_scenario"

    def test_init_missing_required_config(self, tmp_path: Path):
        """Test initialization fails with missing required config keys."""
        config_file = tmp_path / "bad_config.yaml"
        config_file.write_text("model_name: test\n")  # Missing required keys

        with pytest.raises(ValueError):
            Network_Processor(config_path=config_file)

    def test_repr_method(self, mock_config_file: Path):
        """Test the __repr__ method returns informative string."""
        with patch(
            "pypsa_validation_processing.class_definitions.pypsa.NetworkCollection"
        ):
            with patch(
                "pypsa_validation_processing.class_definitions.nomenclature.DataStructureDefinition"
            ):
                processor = Network_Processor(config_path=mock_config_file)
                repr_str = repr(processor)
                assert "Network_Processor" in repr_str
                assert "AT" in repr_str

    def test_init_nonexistent_network_results_path_raises(
        self, tmp_path: Path, mock_definitions_path: Path
    ):
        """Test that a missing network_results_path raises FileNotFoundError."""
        missing_nw_path = tmp_path / "does_not_exist"
        config_content = f"""
country: AT
model_name: AT_KN2040
scenario_name: test_scenario
definitions_path: {mock_definitions_path}
network_results_path: {missing_nw_path}
"""
        config_file = tmp_path / "config.yaml"
        config_file.write_text(config_content)

        with pytest.raises(FileNotFoundError, match="Network results folder"):
            Network_Processor(config_path=config_file)

    def test_init_missing_definitions_path_key_raises_value_error(
        self, tmp_path: Path, mock_network_results_path: Path
    ):
        """Test that an unset definitions_path raises ValueError."""
        config_content = f"""
country: AT
model_name: AT_KN2040
scenario_name: test_scenario
network_results_path: {mock_network_results_path}
"""
        config_file = tmp_path / "config.yaml"
        config_file.write_text(config_content)

        with pytest.raises(ValueError, match="definitions_path"):
            Network_Processor(config_path=config_file)

    def test_init_empty_definitions_path_raises_value_error(
        self, tmp_path: Path, mock_network_results_path: Path
    ):
        """Test that an empty-string definitions_path raises ValueError mentioning both options."""
        config_content = f"""
country: AT
model_name: AT_KN2040
scenario_name: test_scenario
definitions_path: ""
network_results_path: {mock_network_results_path}
"""
        config_file = tmp_path / "config.yaml"
        config_file.write_text(config_content)

        with pytest.raises(ValueError, match="definitions_path") as exc_info:
            Network_Processor(config_path=config_file)
        assert "False" in str(exc_info.value)

    def test_init_definitions_path_false_bool_disables_definitions(
        self, tmp_path: Path, mock_network_results_path: Path
    ):
        """Test that definitions_path: False (YAML bool) disables definitions."""
        config_content = f"""
country: AT
model_name: AT_KN2040
scenario_name: test_scenario
definitions_path: False
network_results_path: {mock_network_results_path}
"""
        config_file = tmp_path / "config.yaml"
        config_file.write_text(config_content)

        with patch(
            "pypsa_validation_processing.class_definitions.pypsa.NetworkCollection"
        ):
            processor = Network_Processor(config_path=config_file)
            assert processor.use_definitions is False
            assert processor.dsd is None
            assert processor.common_dsd is None
            assert processor.definitions_path is None

    def test_init_definitions_path_false_string_disables_definitions(
        self, tmp_path: Path, mock_network_results_path: Path
    ):
        """Test that definitions_path: "False" (quoted string) disables definitions."""
        config_content = f"""
country: AT
model_name: AT_KN2040
scenario_name: test_scenario
definitions_path: "False"
network_results_path: {mock_network_results_path}
"""
        config_file = tmp_path / "config.yaml"
        config_file.write_text(config_content)

        with patch(
            "pypsa_validation_processing.class_definitions.pypsa.NetworkCollection"
        ):
            processor = Network_Processor(config_path=config_file)
            assert processor.use_definitions is False
            assert processor.dsd is None
            assert processor.common_dsd is None
            assert processor.definitions_path is None

    def test_init_nonexistent_definitions_path_raises(
        self, tmp_path: Path, mock_network_results_path: Path
    ):
        """Test that a missing definitions_path directory raises FileNotFoundError."""
        missing_defs_path = tmp_path / "no_definitions_here"
        config_content = f"""
country: AT
model_name: AT_KN2040
scenario_name: test_scenario
definitions_path: {missing_defs_path}
network_results_path: {mock_network_results_path}
"""
        config_file = tmp_path / "config.yaml"
        config_file.write_text(config_content)

        with pytest.raises(FileNotFoundError, match="Definition folder"):
            Network_Processor(config_path=config_file)

    def test_init_null_model_name_raises_value_error(
        self,
        tmp_path: Path,
        mock_definitions_path: Path,
        mock_network_results_path: Path,
    ):
        """C1-AC1: a null model_name raises ValueError naming the key."""
        config_content = f"""
country: AT
model_name:
scenario_name: test_scenario
definitions_path: {mock_definitions_path}
network_results_path: {mock_network_results_path}
"""
        config_file = tmp_path / "config.yaml"
        config_file.write_text(config_content)

        with patch(
            "pypsa_validation_processing.class_definitions.pypsa.NetworkCollection"
        ):
            with patch(
                "pypsa_validation_processing.class_definitions.nomenclature.DataStructureDefinition"
            ):
                with pytest.raises(ValueError, match="'model_name' not set"):
                    Network_Processor(config_path=config_file)

    def test_init_null_scenario_name_raises_value_error(
        self,
        tmp_path: Path,
        mock_definitions_path: Path,
        mock_network_results_path: Path,
    ):
        """C1-AC1: a null scenario_name raises ValueError naming the key."""
        config_content = f"""
country: AT
model_name: AT_KN2040
scenario_name:
definitions_path: {mock_definitions_path}
network_results_path: {mock_network_results_path}
"""
        config_file = tmp_path / "config.yaml"
        config_file.write_text(config_content)

        with patch(
            "pypsa_validation_processing.class_definitions.pypsa.NetworkCollection"
        ):
            with patch(
                "pypsa_validation_processing.class_definitions.nomenclature.DataStructureDefinition"
            ):
                with pytest.raises(ValueError, match="'scenario_name' not set"):
                    Network_Processor(config_path=config_file)


# ---------------------------------------------------------------------------
# Tests for config validation (C1)
# ---------------------------------------------------------------------------

_EU_MEMBER_STATE_CODES = (
    "AT BE BG CY CZ DE DK EE ES FI FR GR HR HU IE IT LT LU LV MT NL PL PT RO SE SI SK"
).split()


class TestConfigValidation:
    """Test required keys, types and allowed values of the package config (C1)."""

    @staticmethod
    def _write_config(tmp_path: Path, text: str) -> Path:
        config_file = tmp_path / "config.yaml"
        config_file.write_text(text)
        return config_file

    @pytest.fixture
    def base_config(
        self, mock_definitions_path: Path, mock_network_results_path: Path
    ) -> dict:
        """Config with only the five required keys."""
        return {
            "network_results_path": str(mock_network_results_path),
            "definitions_path": str(mock_definitions_path),
            "country": "AT",
            "model_name": "model",
            "scenario_name": "scenario",
        }

    def _init(self, tmp_path: Path, config: dict) -> Network_Processor:
        config_file = self._write_config(tmp_path, yaml.safe_dump(config))
        with (
            patch(
                "pypsa_validation_processing.class_definitions.pypsa.NetworkCollection"
            ),
            patch(
                "pypsa_validation_processing.class_definitions.nomenclature.DataStructureDefinition"
            ),
        ):
            return Network_Processor(config_path=config_file)

    @pytest.mark.parametrize(
        "key",
        [
            "network_results_path",
            "definitions_path",
            "country",
            "model_name",
            "scenario_name",
        ],
    )
    @pytest.mark.parametrize("value", ["missing", None, "", "  "])
    def test_required_key_missing_null_or_empty_raises(
        self, tmp_path: Path, base_config: dict, key: str, value: object
    ):
        """C1-AC1: a missing, null or empty required key raises ValueError naming it."""
        if value == "missing":
            del base_config[key]
        else:
            base_config[key] = value
        with pytest.raises(ValueError, match=f"'{key}' not set"):
            self._init(tmp_path, base_config)

    def test_empty_config_file_raises(self, tmp_path: Path):
        """C1-AC1: an empty config file raises ValueError."""
        config_file = self._write_config(tmp_path, "")
        with pytest.raises(ValueError, match="empty or not a YAML mapping"):
            Network_Processor(config_path=config_file)

    @pytest.mark.parametrize(
        "country",
        _EU_MEMBER_STATE_CODES
        + ["CH", "NO", "GB", "GR", "IS", "UA", "XK", "EU", "all"],
    )
    def test_country_accepted(self, tmp_path: Path, base_config: dict, country: str):
        """C1-AC2: EU member states, non-EU ISO codes, XK, EU and all are accepted."""
        base_config["country"] = country
        assert self._init(tmp_path, base_config).country == country

    @pytest.mark.parametrize(
        "country", ["XX", "Austria", "at1", "at", "EL", "UK", "GB0", "GB1"]
    )
    def test_country_rejected(self, tmp_path: Path, base_config: dict, country: str):
        """C1-AC2: values that are not ISO 3166-1 alpha-2 codes raise ValueError."""
        base_config["country"] = country
        with pytest.raises(ValueError, match="Invalid country"):
            self._init(tmp_path, base_config)

    @pytest.mark.parametrize(
        ("key", "value"),
        [
            ("aggregation_level", "nation"),
            ("aggregation_level", 1),
            ("aggregate_per_year", "yes"),
            ("map_country_codes_to_names", "yes"),
            ("convert_units", "yes"),
            ("country", 1),
            ("model_name", 1.0),
            ("scenario_name", ["a", "b"]),
            ("network_results_path", 5),
            ("mapping_path", True),
            ("output_path", 5),
            ("definitions_path", True),
        ],
    )
    def test_wrong_type_or_value_raises(
        self, tmp_path: Path, base_config: dict, key: str, value: object
    ):
        """C1-AC3: a wrong data type or value raises ValueError naming key and value."""
        base_config[key] = value
        with pytest.raises(
            ValueError, match=f"Invalid {key}: {re.escape(repr(value))}"
        ):
            self._init(tmp_path, base_config)

    def test_null_optional_keys_use_defaults(self, tmp_path: Path, base_config: dict):
        """C1-AC3c: null optional keys initialise without error and get their defaults."""
        for key in [
            "convert_units",
            "mapping_path",
            "output_path",
            "aggregation_level",
            "aggregate_per_year",
            "map_country_codes_to_names",
        ]:
            base_config[key] = None
        processor = self._init(tmp_path, base_config)
        assert processor.convert_units is True
        assert processor.mappings_path.name == "mapping.default.yaml"
        assert processor.path_dsd_with_values == Path("resources")
        assert processor.aggregation_level == "country"
        assert processor.aggregate_per_year is True
        assert processor.map_country_codes_to_names is False

    def test_unquoted_country_no_advises_quoting(
        self,
        tmp_path: Path,
        mock_definitions_path: Path,
        mock_network_results_path: Path,
    ):
        """C1-AC3b: unquoted country: NO (YAML false) raises ValueError advising quotes."""
        config_file = self._write_config(
            tmp_path,
            f"network_results_path: {mock_network_results_path}\n"
            f"definitions_path: {mock_definitions_path}\n"
            "country: NO\nmodel_name: m\nscenario_name: s\n",
        )
        with pytest.raises(ValueError, match="quote"):
            Network_Processor(config_path=config_file)

    def test_nonexistent_mapping_path_raises(self, tmp_path: Path, base_config: dict):
        """C1-AC4: a non-existing mapping_path raises FileNotFoundError."""
        base_config["mapping_path"] = str(tmp_path / "missing.yaml")
        with pytest.raises(FileNotFoundError, match="missing.yaml"):
            self._init(tmp_path, base_config)

    @pytest.mark.parametrize(
        ("key", "value"),
        [
            ("aggregation_level", "nation"),
            ("aggregate_per_year", "yes"),
            ("map_country_codes_to_names", "yes"),
            ("mapping_path", "missing.yaml"),
        ],
    )
    def test_invalid_config_does_not_read_networks(
        self, tmp_path: Path, base_config: dict, key: str, value: object
    ):
        """C1-AC5: config errors are raised before pypsa.NetworkCollection is constructed."""
        base_config[key] = value
        config_file = self._write_config(tmp_path, yaml.safe_dump(base_config))
        with (
            patch(
                "pypsa_validation_processing.class_definitions.pypsa.NetworkCollection"
            ) as collection,
            patch(
                "pypsa_validation_processing.class_definitions.nomenclature.DataStructureDefinition"
            ),
        ):
            with pytest.raises((ValueError, FileNotFoundError)):
                Network_Processor(config_path=config_file)
        collection.assert_not_called()

    def test_only_required_keys_apply_defaults(self, tmp_path: Path, base_config: dict):
        """C1-AC6: a config with only the required keys initialises with the documented defaults."""
        processor = self._init(tmp_path, base_config)
        assert processor.aggregation_level == "country"
        assert processor.aggregate_per_year is True
        assert processor.map_country_codes_to_names is False
        assert processor.convert_units is True
        assert processor.mappings_path.name == "mapping.default.yaml"
        assert processor.path_dsd_with_values == Path("resources")


# ---------------------------------------------------------------------------
# Tests for configuration reading
# ---------------------------------------------------------------------------


class TestNetworkProcessorConfigReading:
    """Test configuration file reading functionality."""

    def test_read_config(self, mock_config_file: Path):
        """Test that config is read correctly from YAML."""
        with patch(
            "pypsa_validation_processing.class_definitions.pypsa.NetworkCollection"
        ):
            with patch(
                "pypsa_validation_processing.class_definitions.nomenclature.DataStructureDefinition"
            ):
                processor = Network_Processor(config_path=mock_config_file)
                config = processor.config
                assert isinstance(config, dict)
                assert "country" in config
                assert "model_name" in config

    def test_config_path_validation(self, tmp_path: Path):
        """Test that nonexistent config file raises error."""
        nonexistent_config = tmp_path / "nonexistent.yaml"
        with pytest.raises(FileNotFoundError):
            Network_Processor(config_path=nonexistent_config)


# ---------------------------------------------------------------------------
# Tests for function execution
# ---------------------------------------------------------------------------


class TestNetworkProcessorFunctionExecution:
    """Test function lookup and execution."""

    def test_execute_function_for_variable_returns_series(self, mock_config_file: Path):
        """Test that _execute_function_for_variable returns a Series."""
        with patch(
            "pypsa_validation_processing.class_definitions.pypsa.NetworkCollection"
        ):
            with patch(
                "pypsa_validation_processing.class_definitions.nomenclature.DataStructureDefinition"
            ):
                processor = Network_Processor(config_path=mock_config_file)
                processor.functions_dict = {
                    "Final Energy [by Carrier]|Electricity": "Final_Energy_by_Carrier__Electricity"
                }

                mock_network = MockPyPSANetwork()
                result = processor._execute_function_for_variable(
                    "Final Energy [by Carrier]|Electricity", mock_network
                )

                assert isinstance(result, (pd.DataFrame, pd.Series)) or result is None

    def test_execute_function_not_found(self, mock_config_file: Path):
        """Test that function returns None when not found."""
        with patch(
            "pypsa_validation_processing.class_definitions.pypsa.NetworkCollection"
        ):
            with patch(
                "pypsa_validation_processing.class_definitions.nomenclature.DataStructureDefinition"
            ):
                processor = Network_Processor(config_path=mock_config_file)
                processor.functions_dict = {}

                mock_network = MockPyPSANetwork()
                result = processor._execute_function_for_variable(
                    "Nonexistent Variable", mock_network
                )
                assert result is None

    def test_execute_function_passes_config_when_accepted(self, mock_config_file: Path):
        """Test that config is passed to functions that accept it."""
        with patch(
            "pypsa_validation_processing.class_definitions.pypsa.NetworkCollection"
        ):
            with patch(
                "pypsa_validation_processing.class_definitions.nomenclature.DataStructureDefinition"
            ):
                processor = Network_Processor(config_path=mock_config_file)
                processor.functions_dict = {"Test Variable": "mock_func_with_config"}

                # Create a mock function that accepts config
                received_config = {}

                def mock_func_with_config(n, aggregate_per_year=True, config=None):
                    received_config["value"] = config
                    return pd.Series(
                        [1.0],
                        index=pd.MultiIndex.from_tuples(
                            [("AT1", "MWh_el")], names=["location", "unit"]
                        ),
                    )

                with patch(
                    "pypsa_validation_processing.class_definitions.importlib.import_module"
                ) as mock_import:
                    mock_module = MagicMock()
                    mock_module.mock_func_with_config = mock_func_with_config
                    mock_import.return_value = mock_module

                    mock_network = MockPyPSANetwork()
                    test_config = {"some_key": "some_value"}
                    processor._execute_function_for_variable(
                        "Test Variable", mock_network, config=test_config
                    )
                    assert received_config["value"] == test_config

    def test_execute_function_does_not_pass_config_when_not_accepted(
        self, mock_config_file: Path
    ):
        """Test that config is NOT passed to functions that don't accept it."""
        with patch(
            "pypsa_validation_processing.class_definitions.pypsa.NetworkCollection"
        ):
            with patch(
                "pypsa_validation_processing.class_definitions.nomenclature.DataStructureDefinition"
            ):
                processor = Network_Processor(config_path=mock_config_file)
                processor.functions_dict = {"Test Variable": "mock_func_without_config"}

                call_kwargs = {}

                def mock_func_without_config(n, aggregate_per_year=True):
                    call_kwargs["called_with_config"] = False
                    return pd.Series(
                        [1.0],
                        index=pd.MultiIndex.from_tuples(
                            [("AT1", "MWh_el")], names=["location", "unit"]
                        ),
                    )

                with patch(
                    "pypsa_validation_processing.class_definitions.importlib.import_module"
                ) as mock_import:
                    mock_module = MagicMock()
                    mock_module.mock_func_without_config = mock_func_without_config
                    mock_import.return_value = mock_module

                    mock_network = MockPyPSANetwork()
                    # Should not raise even though config is provided
                    result = processor._execute_function_for_variable(
                        "Test Variable", mock_network, config={"ignored": True}
                    )
                    assert isinstance(result, pd.Series)
                    assert call_kwargs.get("called_with_config") is False

    def test_execute_function_passes_energy_totals_when_accepted(
        self, mock_config_file: Path
    ):
        """Test that the energy_totals table is passed to functions that accept it."""
        with patch(
            "pypsa_validation_processing.class_definitions.pypsa.NetworkCollection"
        ):
            with patch(
                "pypsa_validation_processing.class_definitions.nomenclature.DataStructureDefinition"
            ):
                processor = Network_Processor(config_path=mock_config_file)
                processor.functions_dict = {
                    "Test Variable": "mock_func_with_energy_totals"
                }

                captured_kwargs = {}

                def mock_func_with_energy_totals(
                    n, aggregate_per_year=True, energy_totals=None
                ):
                    captured_kwargs["energy_totals"] = energy_totals
                    return pd.Series(
                        [1.0],
                        index=pd.MultiIndex.from_tuples(
                            [("AT1", "MWh_el")], names=["location", "unit"]
                        ),
                    )

                with patch(
                    "pypsa_validation_processing.class_definitions.importlib.import_module"
                ) as mock_import:
                    mock_module = MagicMock()
                    mock_module.mock_func_with_energy_totals = (
                        mock_func_with_energy_totals
                    )
                    mock_import.return_value = mock_module

                    mock_network = MockPyPSANetwork()
                    energy_totals = pd.DataFrame(
                        {"x": [1.0]}, index=pd.Index(["AT"], name="country")
                    )
                    result = processor._execute_function_for_variable(
                        "Test Variable", mock_network, energy_totals=energy_totals
                    )

                assert isinstance(result, pd.Series)
                assert captured_kwargs["energy_totals"] is energy_totals

    def test_execute_function_caches_signature_parameters(self, mock_config_file: Path):
        """Test that function signature inspection is cached per function."""
        with patch(
            "pypsa_validation_processing.class_definitions.pypsa.NetworkCollection"
        ):
            with patch(
                "pypsa_validation_processing.class_definitions.nomenclature.DataStructureDefinition"
            ):
                processor = Network_Processor(config_path=mock_config_file)
                processor.functions_dict = {"Test Variable": "mock_func_with_config"}

                def mock_func_with_config(n, aggregate_per_year=True, config=None):
                    return pd.Series(
                        [1.0],
                        index=pd.MultiIndex.from_tuples(
                            [("AT1", "MWh_el")], names=["location", "unit"]
                        ),
                    )

                with patch(
                    "pypsa_validation_processing.class_definitions.importlib.import_module"
                ) as mock_import:
                    mock_module = MagicMock()
                    mock_module.mock_func_with_config = mock_func_with_config
                    mock_import.return_value = mock_module

                    mock_network = MockPyPSANetwork()
                    processor._execute_function_for_variable(
                        "Test Variable", mock_network, config={"a": 1}
                    )
                    assert len(processor._function_parameter_cache) == 1

                    cache_keys_before = tuple(
                        processor._function_parameter_cache.keys()
                    )
                    processor._execute_function_for_variable(
                        "Test Variable", mock_network, config={"b": 2}
                    )

                    assert len(processor._function_parameter_cache) == 1
                    assert (
                        tuple(processor._function_parameter_cache.keys())
                        == cache_keys_before
                    )


# ---------------------------------------------------------------------------
# Tests for output generation
# ---------------------------------------------------------------------------


class TestNetworkProcessorOutputGeneration:
    """Test output file generation."""

    def test_write_output_raises_without_data(self, mock_config_file: Path):
        """Test that write_output raises error if no data has been calculated."""
        with patch(
            "pypsa_validation_processing.class_definitions.pypsa.NetworkCollection"
        ):
            with patch(
                "pypsa_validation_processing.class_definitions.nomenclature.DataStructureDefinition"
            ):
                processor = Network_Processor(config_path=mock_config_file)
                with pytest.raises(RuntimeError, match="No data available"):
                    processor.write_output_to_xlsx()

    def test_write_output_creates_file(self, mock_config_file: Path, tmp_path: Path):
        """Test that write_output creates an Excel file in the given directory."""
        with patch(
            "pypsa_validation_processing.class_definitions.pypsa.NetworkCollection"
        ):
            with patch(
                "pypsa_validation_processing.class_definitions.nomenclature.DataStructureDefinition"
            ):
                processor = Network_Processor(config_path=mock_config_file)

                # Mock the dsd_with_values (aggregate_per_year=True by default)
                mock_iam_df = MagicMock()
                processor.dsd_with_values = mock_iam_df

                result_path = processor.write_output_to_xlsx()

                expected_path = (
                    processor.path_dsd_with_values
                    / "PYPSA_AT_KN2040_test_scenario_country_AT.xlsx"
                )
                assert result_path == expected_path
                # Verify to_excel was called
                mock_iam_df.to_excel.assert_called_once()

    def test_write_output_timeseries_creates_folder_and_per_year_files(
        self, mock_config_file: Path, tmp_path: Path
    ):
        """Test that write_output with aggregate_per_year=False creates one file per year."""
        with patch(
            "pypsa_validation_processing.class_definitions.pypsa.NetworkCollection"
        ):
            with patch(
                "pypsa_validation_processing.class_definitions.nomenclature.DataStructureDefinition"
            ):
                processor = Network_Processor(config_path=mock_config_file)
                processor.aggregate_per_year = False

                mock_iam_2020 = MagicMock()
                mock_iam_2030 = MagicMock()
                processor.dsd_with_values = [
                    (2020, mock_iam_2020),
                    (2030, mock_iam_2030),
                ]

                result_path = processor.write_output_to_xlsx()

                expected_folder = (
                    processor.path_dsd_with_values
                    / "PYPSA_timeseries_AT_KN2040_test_scenario_country_AT"
                )
                assert result_path == expected_folder
                assert result_path.is_dir()
                mock_iam_2020.to_excel.assert_called_once_with(
                    expected_folder / "PYPSA_AT_KN2040_test_scenario_country_AT_2020.xlsx"
                )
                mock_iam_2030.to_excel.assert_called_once_with(
                    expected_folder / "PYPSA_AT_KN2040_test_scenario_country_AT_2030.xlsx"
                )

    def test_write_output_sanitizes_whitespace_in_aggregate_filename(
        self, tmp_path: Path
    ):
        """Output filename must not contain whitespace when model/scenario contain it."""
        defs_path = tmp_path / "definitions"
        defs_path.mkdir(exist_ok=True)
        nw_path = tmp_path / "networks"
        nw_path.mkdir(parents=True, exist_ok=True)
        (nw_path / "dummy.nc").touch()

        config_content = f"""
country: AT
model_name: "  My\\t  Model   Name  "
scenario_name: " Scenario\\t Name "
definitions_path: {defs_path}
network_results_path: {tmp_path}
output_path: {tmp_path / 'output'}
"""
        config_file = tmp_path / "config.yaml"
        config_file.write_text(config_content)

        with patch(
            "pypsa_validation_processing.class_definitions.pypsa.NetworkCollection"
        ):
            with patch(
                "pypsa_validation_processing.class_definitions.nomenclature.DataStructureDefinition"
            ):
                processor = Network_Processor(config_path=config_file)
                processor.dsd_with_values = MagicMock()

                result_path = processor.write_output_to_xlsx()

                assert result_path.name == "PYPSA_My_Model_Name_Scenario_Name_country_AT.xlsx"
                assert re.search(r"\s", str(result_path)) is None

    def test_write_output_sanitizes_whitespace_in_timeseries_naming(
        self, tmp_path: Path
    ):
        """Timeseries folder and per-year filenames must not contain whitespace."""
        defs_path = tmp_path / "definitions"
        defs_path.mkdir(exist_ok=True)
        nw_path = tmp_path / "networks"
        nw_path.mkdir(parents=True, exist_ok=True)
        (nw_path / "dummy.nc").touch()

        config_content = f"""
country: all
model_name: " Model\\t  Name "
scenario_name: "  Scenario   Name\\t "
definitions_path: {defs_path}
network_results_path: {tmp_path}
output_path: {tmp_path / 'output'}
"""
        config_file = tmp_path / "config.yaml"
        config_file.write_text(config_content)

        with patch(
            "pypsa_validation_processing.class_definitions.pypsa.NetworkCollection"
        ):
            with patch(
                "pypsa_validation_processing.class_definitions.nomenclature.DataStructureDefinition"
            ):
                processor = Network_Processor(config_path=config_file)
                processor.aggregate_per_year = False
                mock_iam_2020 = MagicMock()
                processor.dsd_with_values = [(2020, mock_iam_2020)]

                result_path = processor.write_output_to_xlsx()

                assert result_path.name == "PYPSA_timeseries_Model_Name_Scenario_Name_country"
                mock_iam_2020.to_excel.assert_called_once_with(
                    result_path / "PYPSA_Model_Name_Scenario_Name_country_2020.xlsx"
                )
                assert re.search(r"\s", str(result_path)) is None

    def test_timeseries_column_year_matches_investment_year(
        self, mock_config_file: Path, tmp_path: Path
    ):
        """calculate_variables_values rewrites snapshot years to the investment year."""
        investment_year = 2050

        with patch(
            "pypsa_validation_processing.class_definitions.pypsa.NetworkCollection"
        ):
            with patch(
                "pypsa_validation_processing.class_definitions.nomenclature.DataStructureDefinition"
            ):
                processor = Network_Processor(config_path=mock_config_file)
                processor.aggregate_per_year = False
                processor.aggregation_level = "region"

                network = MockPyPSANetwork()
                network.meta["wildcards"]["planning_horizons"] = investment_year
                processor.network_collection = MockNetworkCollection([network])
                processor.network_inputs = processor._collect_network_inputs()

                processor.dsd = MagicMock()
                processor.dsd.variable.to_pandas.return_value = pd.DataFrame(
                    {"variable": ["Test Variable"]}
                )

                ts_2019 = pd.date_range(
                    "2019-01-01", periods=4, freq="6h", name="snapshot"
                )
                raw_df = pd.DataFrame(
                    {ts: [1.0] for ts in ts_2019},
                    index=pd.MultiIndex.from_tuples(
                        [("AT1", "MWh_el")], names=["location", "unit"]
                    ),
                    dtype=float,
                )

                with patch.object(
                    processor,
                    "_execute_function_for_variable",
                    return_value=raw_df,
                ):
                    with patch.object(
                        processor,
                        "structure_pyam_from_pandas",
                        side_effect=lambda df: df,
                    ):
                        processor.calculate_variables_values()

                assert len(processor.dsd_with_values) == 1
                year, timeseries_df = processor.dsd_with_values[0]
                assert year == investment_year
                assert all(ts.year == investment_year for ts in timeseries_df.columns)
                assert list(timeseries_df.columns) == [
                    ts.replace(year=investment_year) for ts in ts_2019
                ]


# ---------------------------------------------------------------------------
# Tests for aggregation configuration
# ---------------------------------------------------------------------------


class TestNetworkProcessorAggregation:
    """Test aggregation configuration and execution."""

    def _make_config_file(self, tmp_path: Path, extra: str = "") -> Path:
        defs_path = tmp_path / "definitions"
        defs_path.mkdir(exist_ok=True)
        nw_path = tmp_path / "networks"
        nw_path.mkdir(parents=True, exist_ok=True)
        (nw_path / "dummy.nc").touch()
        config_content = f"""
country: AT
model_name: AT_KN2040
scenario_name: test_scenario
definitions_path: {defs_path}
network_results_path: {tmp_path}
output_path: {tmp_path / 'output.xlsx'}
{extra}
"""
        config_file = tmp_path / "config.yaml"
        config_file.write_text(config_content)
        return config_file

    def test_aggregation_level_defaults_to_country(self, tmp_path: Path):
        """Test that aggregation_level defaults to 'country' if not specified."""
        config_file = self._make_config_file(tmp_path)
        with patch(
            "pypsa_validation_processing.class_definitions.pypsa.NetworkCollection"
        ):
            with patch(
                "pypsa_validation_processing.class_definitions.nomenclature.DataStructureDefinition"
            ):
                processor = Network_Processor(config_path=config_file)
                assert processor.aggregation_level == "country"

    def test_aggregation_level_from_config_country(self, tmp_path: Path):
        """Test that aggregation_level='country' is read from config."""
        config_file = self._make_config_file(
            tmp_path, extra='aggregation_level: "country"'
        )
        with patch(
            "pypsa_validation_processing.class_definitions.pypsa.NetworkCollection"
        ):
            with patch(
                "pypsa_validation_processing.class_definitions.nomenclature.DataStructureDefinition"
            ):
                processor = Network_Processor(config_path=config_file)
                assert processor.aggregation_level == "country"

    def test_aggregation_level_from_config_locationwise(self, tmp_path: Path):
        """Test that aggregation_level='region' is read from config."""
        config_file = self._make_config_file(
            tmp_path, extra='aggregation_level: "region"'
        )
        with patch(
            "pypsa_validation_processing.class_definitions.pypsa.NetworkCollection"
        ):
            with patch(
                "pypsa_validation_processing.class_definitions.nomenclature.DataStructureDefinition"
            ):
                processor = Network_Processor(config_path=config_file)
                assert processor.aggregation_level == "region"

    def test_aggregation_level_validation_invalid(self, tmp_path: Path):
        """Test that invalid aggregation_level raises ValueError."""
        config_file = self._make_config_file(
            tmp_path, extra='aggregation_level: "invalid"'
        )
        with patch(
            "pypsa_validation_processing.class_definitions.pypsa.NetworkCollection"
        ):
            with patch(
                "pypsa_validation_processing.class_definitions.nomenclature.DataStructureDefinition"
            ):
                with pytest.raises(ValueError, match="Invalid aggregation_level"):
                    Network_Processor(config_path=config_file)

    def test_map_country_codes_to_names_defaults_to_false(self, tmp_path: Path):
        """C1-AC6: map_country_codes_to_names defaults to False (SC-2)."""
        config_file = self._make_config_file(tmp_path)
        with patch(
            "pypsa_validation_processing.class_definitions.pypsa.NetworkCollection"
        ):
            with patch(
                "pypsa_validation_processing.class_definitions.nomenclature.DataStructureDefinition"
            ):
                processor = Network_Processor(config_path=config_file)
                assert processor.map_country_codes_to_names is False

    def test_map_country_codes_to_names_from_config_true(self, tmp_path: Path):
        """Test that map_country_codes_to_names=true is read from config."""
        config_file = self._make_config_file(
            tmp_path, extra="map_country_codes_to_names: true"
        )
        with patch(
            "pypsa_validation_processing.class_definitions.pypsa.NetworkCollection"
        ):
            with patch(
                "pypsa_validation_processing.class_definitions.nomenclature.DataStructureDefinition"
            ):
                processor = Network_Processor(config_path=config_file)
                assert processor.map_country_codes_to_names is True

    def test_map_country_codes_to_names_validation_non_bool(self, tmp_path: Path):
        """Test that non-boolean map_country_codes_to_names raises ValueError."""
        config_file = self._make_config_file(
            tmp_path, extra='map_country_codes_to_names: "yes"'
        )
        with patch(
            "pypsa_validation_processing.class_definitions.pypsa.NetworkCollection"
        ):
            with patch(
                "pypsa_validation_processing.class_definitions.nomenclature.DataStructureDefinition"
            ):
                with pytest.raises(
                    ValueError, match="Invalid map_country_codes_to_names"
                ):
                    Network_Processor(config_path=config_file)


# ---------------------------------------------------------------------------
# Tests for country="all" initialization
# ---------------------------------------------------------------------------


class TestNetworkProcessorCountryAll:
    """Tests for Network_Processor with country='all'."""

    def _make_config_file(
        self, tmp_path: Path, country: str = "all", extra: str = ""
    ) -> Path:
        defs_path = tmp_path / "definitions"
        defs_path.mkdir(exist_ok=True)
        nw_path = tmp_path / "networks"
        nw_path.mkdir(parents=True, exist_ok=True)
        (nw_path / "dummy.nc").touch()
        config_content = f"""
country: {country}
model_name: test_model
scenario_name: test_scenario
definitions_path: {defs_path}
network_results_path: {tmp_path}
output_path: {tmp_path / 'output.xlsx'}
{extra}
"""
        config_file = tmp_path / "config.yaml"
        config_file.write_text(config_content)
        return config_file

    def test_country_all_accepted(self, tmp_path: Path):
        """country='all' must be accepted without raising ValueError."""
        config_file = self._make_config_file(tmp_path, country="all")
        with patch(
            "pypsa_validation_processing.class_definitions.pypsa.NetworkCollection"
        ):
            with patch(
                "pypsa_validation_processing.class_definitions.nomenclature.DataStructureDefinition"
            ):
                processor = Network_Processor(config_path=config_file)
                assert processor.country == "all"

    def test_country_invalid_code_raises(self, tmp_path: Path):
        """An unrecognised country code must raise ValueError."""
        config_file = self._make_config_file(tmp_path, country="XX")
        with patch(
            "pypsa_validation_processing.class_definitions.pypsa.NetworkCollection"
        ):
            with patch(
                "pypsa_validation_processing.class_definitions.nomenclature.DataStructureDefinition"
            ):
                with pytest.raises(ValueError, match="Invalid country"):
                    Network_Processor(config_path=config_file)

    def test_repr_includes_aggregation_level(self, tmp_path: Path):
        """__repr__ must include the aggregation_level field."""
        config_file = self._make_config_file(
            tmp_path, country="AT", extra='aggregation_level: "region"'
        )
        with patch(
            "pypsa_validation_processing.class_definitions.pypsa.NetworkCollection"
        ):
            with patch(
                "pypsa_validation_processing.class_definitions.nomenclature.DataStructureDefinition"
            ):
                processor = Network_Processor(config_path=config_file)
                repr_str = repr(processor)
                assert "aggregation_level" in repr_str
                assert "region" in repr_str


# ---------------------------------------------------------------------------
# Tests for aggregation and filtering
# ---------------------------------------------------------------------------


class TestNetworkProcessorAggregationAndFiltering:
    """Test aggregation and filtering methods."""

    def _setup_processor(
        self, tmp_path: Path, country: str = "AT"
    ) -> Network_Processor:
        """Create a configured Network_Processor for testing."""
        defs_path = tmp_path / "definitions"
        defs_path.mkdir(exist_ok=True)
        nw_path = tmp_path / "networks"
        nw_path.mkdir(parents=True, exist_ok=True)
        (nw_path / "dummy.nc").touch()
        config_content = f"""
country: {country}
model_name: test_model
scenario_name: test_scenario
definitions_path: {defs_path}
network_results_path: {tmp_path}
output_path: {tmp_path / 'output.xlsx'}
"""
        config_file = tmp_path / "config.yaml"
        config_file.write_text(config_content)

        with patch(
            "pypsa_validation_processing.class_definitions.pypsa.NetworkCollection"
        ):
            with patch(
                "pypsa_validation_processing.class_definitions.nomenclature.DataStructureDefinition"
            ):
                return Network_Processor(config_path=config_file)

    def test_aggregate_to_country_specific_country(self, tmp_path: Path):
        """Test _aggregate_to_country with specific country code."""
        processor = self._setup_processor(tmp_path, country="AT")

        # Create test data with locations starting with "AT"
        data = pd.Series(
            [100.0, 200.0, 150.0],
            index=pd.MultiIndex.from_tuples(
                [("AT1", "MWh_el"), ("AT2", "MWh_el"), ("AT1", "MWh_th")],
                names=["location", "unit"],
            ),
        ).to_frame(name="value")

        result = processor._aggregate_to_country(data)

        # Should aggregate AT1 and AT2 rows by unit
        assert "location" not in result.index.names
        assert "unit" in result.index.names
        assert result.index.get_level_values("unit").tolist() == ["MWh_el", "MWh_th"]
        assert result.loc[("MWh_el",), "value"].item() == 300.0  # 100 + 200

    def test_aggregate_to_country_xk(self, tmp_path: Path):
        """C1-AC2: country XK sums the XK locations into one row."""
        processor = self._setup_processor(tmp_path, country="XK")
        data = pd.Series(
            [1.0, 2.0, 4.0],
            index=pd.MultiIndex.from_tuples(
                [("XK1", "MWh"), ("XK2", "MWh"), ("AT1", "MWh")],
                names=["location", "unit"],
            ),
        ).to_frame(name="value")
        result = processor._aggregate_to_country(data)
        assert result["value"].tolist() == [3.0]

    def test_aggregate_to_country_all_countries(self, tmp_path: Path):
        """Test _aggregate_to_country with country='all'."""
        processor = self._setup_processor(tmp_path, country="all")

        # Create test data with multiple country prefixes
        data = pd.Series(
            [100.0, 200.0, 50.0, 75.0],
            index=pd.MultiIndex.from_tuples(
                [
                    ("AT1", "MWh_el"),
                    ("AT2", "MWh_el"),
                    ("DE1", "MWh_el"),
                    ("AT1", "MWh_th"),
                ],
                names=["location", "unit"],
            ),
        ).to_frame(name="value")

        result = processor._aggregate_to_country(data)

        # Should create country index from location prefixes
        assert "country" in result.index.names
        assert "unit" in result.index.names
        assert ("AT", "MWh_el") in result.index
        assert ("DE", "MWh_el") in result.index

    def test_filter_to_regions_specific_country(self, tmp_path: Path):
        """Test _filter_to_regions filters to country prefix."""
        processor = self._setup_processor(tmp_path, country="AT")

        # Create test data with mixed country prefixes
        data = pd.Series(
            [100.0, 200.0, 150.0, 75.0],
            index=pd.MultiIndex.from_tuples(
                [
                    ("AT1", "MWh_el"),
                    ("AT2", "MWh_el"),
                    ("DE1", "MWh_el"),
                    ("AT1", "MWh_th"),
                ],
                names=["location", "unit"],
            ),
        )

        result = processor._filter_to_regions(data)

        # Should filter to only AT regions
        locations = result.index.get_level_values("location")
        assert all(loc.startswith("AT") for loc in locations)
        assert "DE1" not in locations

    def test_filter_to_regions_country_all(self, tmp_path: Path):
        """Test _filter_to_regions doesn't filter when country='all'."""
        processor = self._setup_processor(tmp_path, country="all")

        # Create test data with mixed country prefixes
        data = pd.Series(
            [100.0, 200.0, 150.0],
            index=pd.MultiIndex.from_tuples(
                [("AT1", "MWh_el"), ("DE1", "MWh_el"), ("AT2", "MWh_th")],
                names=["location", "unit"],
            ),
        )

        result = processor._filter_to_regions(data)

        # Should return all regions unchanaged
        assert len(result) == len(data)
        assert result.index.equals(data.index)

    def test_select_aggregation_result_country_mode(self, tmp_path: Path):
        """Test _select_aggregation_result aggregates in country mode."""
        processor = self._setup_processor(tmp_path, country="AT")
        processor.aggregation_level = "country"

        data = pd.Series(
            [100.0, 200.0],
            index=pd.MultiIndex.from_tuples(
                [("AT1", "MWh_el"), ("AT2", "MWh_el")],
                names=["location", "unit"],
            ),
        ).to_frame(name="value")

        result = processor._select_aggregation_result(data)

        assert "location" not in result.index.names
        assert "unit" in result.index.names

    def test_select_aggregation_result_region_mode(self, tmp_path: Path):
        """Test _select_aggregation_result preserves regions in region mode."""
        processor = self._setup_processor(tmp_path, country="AT")
        processor.aggregation_level = "region"

        data = pd.Series(
            [100.0, 200.0],
            index=pd.MultiIndex.from_tuples(
                [("AT1", "MWh_el"), ("AT2", "MWh_el")],
                names=["location", "unit"],
            ),
        ).to_frame(name="value")

        result = processor._select_aggregation_result(data)

        assert "location" in result.index.names
        assert "unit" in result.index.names

    def test_map_unit_level_with_multiindex(self, tmp_path: Path):
        """Test _map_unit_level maps unit column with MultiIndex."""
        processor = self._setup_processor(tmp_path)

        # Create data with units that should be mapped
        data = pd.DataFrame(
            {"value": [100.0, 200.0]},
            index=pd.MultiIndex.from_tuples(
                [("AT1", "MWh_el"), ("AT2", "MWh_th")],
                names=["location", "unit"],
            ),
        )

        result = processor._map_unit_level(data, "Var")

        assert result.index.get_level_values("unit").tolist() == ["MWh", "MWh"]

    def test_postprocess_group_levels_country_mode_specific_country(
        self, tmp_path: Path
    ):
        """Test _postprocess_group_levels returns correct levels for country mode."""
        processor = self._setup_processor(tmp_path, country="AT")
        processor.aggregation_level = "country"

        levels = processor._postprocess_group_levels()

        assert levels == ["variable", "unit"]

    def test_postprocess_group_levels_country_mode_all_countries(self, tmp_path: Path):
        """Test _postprocess_group_levels includes country for country='all'."""
        processor = self._setup_processor(tmp_path, country="all")
        processor.aggregation_level = "country"

        levels = processor._postprocess_group_levels()

        assert levels == ["variable", "country", "unit"]

    def test_postprocess_group_levels_region_mode(self, tmp_path: Path):
        """Test _postprocess_group_levels includes location for region mode."""
        processor = self._setup_processor(tmp_path, country="AT")
        processor.aggregation_level = "region"

        levels = processor._postprocess_group_levels()

        assert levels == ["variable", "location", "unit"]


# ---------------------------------------------------------------------------
# Tests for data postprocessing
# ---------------------------------------------------------------------------


class TestNetworkProcessorDataPostprocessing:
    """Test data postprocessing methods."""

    def _setup_processor(self, tmp_path: Path) -> Network_Processor:
        """Create a configured Network_Processor."""
        defs_path = tmp_path / "definitions"
        defs_path.mkdir(exist_ok=True)
        nw_path = tmp_path / "networks"
        nw_path.mkdir(parents=True, exist_ok=True)
        (nw_path / "dummy.nc").touch()
        config_content = f"""
country: AT
model_name: test_model
scenario_name: test_scenario
definitions_path: {defs_path}
network_results_path: {tmp_path}
output_path: {tmp_path / 'output.xlsx'}
"""
        config_file = tmp_path / "config.yaml"
        config_file.write_text(config_content)

        with patch(
            "pypsa_validation_processing.class_definitions.pypsa.NetworkCollection"
        ):
            with patch(
                "pypsa_validation_processing.class_definitions.nomenclature.DataStructureDefinition"
            ):
                return Network_Processor(config_path=config_file)

    def test_postprocess_statistics_result_series_to_dataframe(self, tmp_path: Path):
        """Test _postprocess_statistics_result converts Series to DataFrame."""
        processor = self._setup_processor(tmp_path)
        processor.aggregation_level = "country"
        processor.aggregate_per_year = True

        # Create a Series result as would be returned by a statistics function
        result = pd.Series(
            [100.0],
            index=pd.MultiIndex.from_tuples(
                [("AT1", "MWh_el")],
                names=["location", "unit"],
            ),
        )

        with patch.object(
            processor,
            "_select_aggregation_result",
            return_value=result.to_frame(name="value"),
        ):
            with patch.object(
                processor, "_map_unit_level", return_value=result.to_frame(name="value")
            ):
                output = processor._postprocess_statistics_result(
                    "Final Energy|Electricity", result
                )

        assert isinstance(output, pd.DataFrame)
        assert "variable" in output.index.names

    def test_postprocess_statistics_result_with_region_aggregation(
        self, tmp_path: Path
    ):
        """Test _postprocess_statistics_result preserves regions."""
        processor = self._setup_processor(tmp_path)
        processor.aggregation_level = "region"

        result = pd.Series(
            [100.0, 200.0],
            index=pd.MultiIndex.from_tuples(
                [("AT1", "MWh_el"), ("AT2", "MWh_el")],
                names=["location", "unit"],
            ),
        )

        output = processor._postprocess_statistics_result("Test|Variable", result)

        assert "location" in output.index.names
        assert "variable" in output.index.names

    def test_structure_pyam_from_pandas_country_specific(self, tmp_path: Path):
        """Test structure_pyam_from_pandas with specific country."""
        processor = self._setup_processor(tmp_path)
        processor.aggregation_level = "country"
        processor.country = "AT"
        processor.common_dsd = None

        df = pd.DataFrame(
            {
                "variable": ["Final Energy|Electricity"],
                "unit": ["MWh_el"],
                "value": [1000.0],
                "year": [2020],
            }
        )

        with patch(
            "pypsa_validation_processing.class_definitions.pyam.IamDataFrame"
        ) as mock_iam:
            mock_iam.return_value = MagicMock()
            with pytest.raises(AttributeError, match="to_pydatetime"):
                processor.structure_pyam_from_pandas(df)
            mock_iam.assert_not_called()

    def test_structure_pyam_from_pandas_country_all(self, tmp_path: Path):
        """Test structure_pyam_from_pandas with country='all'."""
        processor = self._setup_processor(tmp_path)
        processor.aggregation_level = "country"
        processor.country = "all"
        processor.common_dsd = None

        df = pd.DataFrame(
            {
                "variable": ["Final Energy|Electricity", "Final Energy|Electricity"],
                "country": ["AT", "DE"],
                "unit": ["MWh_el", "MWh_el"],
                "value": [1000.0, 2000.0],
                "year": [2020, 2020],
            }
        )

        with patch(
            "pypsa_validation_processing.class_definitions.pyam.IamDataFrame"
        ) as mock_iam:
            mock_iam.return_value = MagicMock()
            with pytest.raises(AttributeError, match="to_pydatetime"):
                processor.structure_pyam_from_pandas(df)
            mock_iam.assert_not_called()

    def test_structure_pyam_from_pandas_region_mode(self, tmp_path: Path):
        """Test structure_pyam_from_pandas with region aggregation level."""
        processor = self._setup_processor(tmp_path)
        processor.aggregation_level = "region"
        processor.common_dsd = None

        df = pd.DataFrame(
            {
                "variable": ["Final Energy|Electricity"],
                "location": ["AT1"],
                "unit": ["MWh_el"],
                "value": [1000.0],
                "year": [2020],
            }
        )

        with patch(
            "pypsa_validation_processing.class_definitions.pyam.IamDataFrame"
        ) as mock_iam:
            mock_iam.return_value = MagicMock()
            with pytest.raises(AttributeError, match="to_pydatetime"):
                processor.structure_pyam_from_pandas(df)
            mock_iam.assert_not_called()

    def test_structure_pyam_preserves_original_model_and_scenario_metadata(
        self, tmp_path: Path
    ):
        """IAMC metadata must keep original model/scenario strings (incl. spaces)."""
        processor = self._setup_processor(tmp_path)
        processor.model_name = "  Model  Name  "
        processor.scenario_name = " Scenario\tName "
        processor.aggregation_level = "country"
        processor.country = "AT"
        processor.common_dsd = None

        df = pd.DataFrame(
            {pd.Timestamp("2020-01-01"): [1000.0]},
            index=pd.MultiIndex.from_tuples(
                [("Final Energy|Electricity", "MWh_el")],
                names=["variable", "unit"],
            ),
        )

        with patch(
            "pypsa_validation_processing.class_definitions.pyam.IamDataFrame"
        ) as mock_iam:
            mock_iam_df = MagicMock()
            mock_iam.return_value = mock_iam_df

            result = processor.structure_pyam_from_pandas(df)

            assert result is mock_iam_df
            assert mock_iam.call_args.kwargs["model"] == "  Model  Name  "
            assert mock_iam.call_args.kwargs["scenario"] == " Scenario\tName "


# ---------------------------------------------------------------------------
# Tests for file I/O and network loading
# ---------------------------------------------------------------------------


class TestNetworkProcessorFileIO:
    """Test file I/O and configuration loading methods."""

    def test_read_definitions_returns_datastructuredefinition(self):
        """Test read_definitions returns a DataStructureDefinition."""
        with patch(
            "pypsa_validation_processing.class_definitions.nomenclature.DataStructureDefinition"
        ) as mock_dsd_class:
            mock_dsd = MagicMock()
            mock_dsd_class.return_value = mock_dsd

            with patch(
                "pypsa_validation_processing.class_definitions.pypsa.NetworkCollection"
            ):
                with patch(
                    "pypsa_validation_processing.class_definitions.Network_Processor._read_config"
                ):
                    with patch(
                        "pypsa_validation_processing.class_definitions.Path.exists",
                        return_value=True,
                    ):
                        processor = MagicMock(spec=["definitions_path"])
                        processor.definitions_path = Path("/tmp/definitions")

                        result = Network_Processor.read_definitions(processor)

                        assert result == mock_dsd

    def test_read_mappings_missing_file(self, tmp_path: Path):
        """Test _read_mappings raises FileNotFoundError if file missing."""
        with patch(
            "pypsa_validation_processing.class_definitions.pypsa.NetworkCollection"
        ):
            with patch(
                "pypsa_validation_processing.class_definitions.nomenclature.DataStructureDefinition"
            ):
                config_content = """
country: AT
model_name: test_model
scenario_name: test_scenario
definitions_path: /tmp/definitions
network_results_path: /tmp/networks
mapping_path: /nonexistent/mapping.yaml
"""
                config_file = tmp_path / "config.yaml"
                config_file.write_text(config_content)

                # Create minimal required directories
                defs_path = tmp_path / "definitions"
                defs_path.mkdir(exist_ok=True)
                nw_path = tmp_path / "networks"
                nw_path.mkdir(parents=True, exist_ok=True)
                (nw_path / "dummy.nc").touch()

                # Update config with valid paths
                config_content = f"""
country: AT
model_name: test_model
scenario_name: test_scenario
definitions_path: {defs_path}
network_results_path: {tmp_path}
mapping_path: /nonexistent/mapping.yaml
"""
                config_file.write_text(config_content)

                with pytest.raises(FileNotFoundError, match="Mapping file not found"):
                    Network_Processor(config_path=config_file)

    def test_aggregate_per_year_defaults_to_true(self, tmp_path: Path):
        """Test aggregate_per_year defaults to True."""
        defs_path = tmp_path / "definitions"
        defs_path.mkdir(exist_ok=True)
        nw_path = tmp_path / "networks"
        nw_path.mkdir(parents=True, exist_ok=True)
        (nw_path / "dummy.nc").touch()

        config_content = f"""
country: AT
model_name: test_model
scenario_name: test_scenario
definitions_path: {defs_path}
network_results_path: {tmp_path}
"""
        config_file = tmp_path / "config.yaml"
        config_file.write_text(config_content)

        with patch(
            "pypsa_validation_processing.class_definitions.pypsa.NetworkCollection"
        ):
            with patch(
                "pypsa_validation_processing.class_definitions.nomenclature.DataStructureDefinition"
            ):
                processor = Network_Processor(config_path=config_file)
                assert processor.aggregate_per_year is True

    def test_aggregate_per_year_validation_non_bool(self, tmp_path: Path):
        """Test aggregate_per_year validation rejects non-bool values."""
        defs_path = tmp_path / "definitions"
        defs_path.mkdir(exist_ok=True)
        nw_path = tmp_path / "networks"
        nw_path.mkdir(parents=True, exist_ok=True)
        (nw_path / "dummy.nc").touch()

        config_content = f"""
country: AT
model_name: test_model
scenario_name: test_scenario
definitions_path: {defs_path}
network_results_path: {tmp_path}
aggregate_per_year: "not_a_bool"
"""
        config_file = tmp_path / "config.yaml"
        config_file.write_text(config_content)

        with patch(
            "pypsa_validation_processing.class_definitions.pypsa.NetworkCollection"
        ):
            with patch(
                "pypsa_validation_processing.class_definitions.nomenclature.DataStructureDefinition"
            ):
                with pytest.raises(ValueError, match="Invalid aggregate_per_year"):
                    Network_Processor(config_path=config_file)

    def test_write_output_creates_parent_directory(self, tmp_path: Path):
        """Test write_output_to_xlsx creates parent directories."""
        defs_path = tmp_path / "definitions"
        defs_path.mkdir(exist_ok=True)
        nw_path = tmp_path / "networks"
        nw_path.mkdir(parents=True, exist_ok=True)
        (nw_path / "dummy.nc").touch()

        deep_output_path = tmp_path / "deep" / "nested" / "folder"

        config_content = f"""
country: AT
model_name: test_model
scenario_name: test_scenario
definitions_path: {defs_path}
network_results_path: {tmp_path}
output_path: {deep_output_path / 'output.xlsx'}
"""
        config_file = tmp_path / "config.yaml"
        config_file.write_text(config_content)

        with patch(
            "pypsa_validation_processing.class_definitions.pypsa.NetworkCollection"
        ):
            with patch(
                "pypsa_validation_processing.class_definitions.nomenclature.DataStructureDefinition"
            ):
                processor = Network_Processor(config_path=config_file)
                mock_iam_df = MagicMock()
                processor.dsd_with_values = mock_iam_df

                processor.write_output_to_xlsx()

                assert deep_output_path.exists()

    def test_write_output_country_all_with_aggregation(self, tmp_path: Path):
        """Test write_output with country='all' has correct filename."""
        defs_path = tmp_path / "definitions"
        defs_path.mkdir(exist_ok=True)
        nw_path = tmp_path / "networks"
        nw_path.mkdir(parents=True, exist_ok=True)
        (nw_path / "dummy.nc").touch()

        config_content = f"""
country: all
model_name: MyModel
scenario_name: MyScenario
definitions_path: {defs_path}
network_results_path: {tmp_path}
output_path: {tmp_path / 'output.xlsx'}
"""
        config_file = tmp_path / "config.yaml"
        config_file.write_text(config_content)

        with patch(
            "pypsa_validation_processing.class_definitions.pypsa.NetworkCollection"
        ):
            with patch(
                "pypsa_validation_processing.class_definitions.nomenclature.DataStructureDefinition"
            ):
                processor = Network_Processor(config_path=config_file)
                mock_iam_df = MagicMock()
                processor.dsd_with_values = mock_iam_df

                result_path = processor.write_output_to_xlsx()

                # For country="all", filename should not include country suffix
                assert "PYPSA_MyModel_MyScenario_country.xlsx" in str(result_path)
                assert "PYPSA_MyModel_MyScenario_country_all.xlsx" not in str(result_path)

    def test_default_output_path_is_resources_directory(self, tmp_path: Path):
        """C1-AC6: without output_path, the output directory is the relative path 'resources' (SC-1)."""
        defs_path = tmp_path / "definitions"
        defs_path.mkdir(exist_ok=True)
        nw_path = tmp_path / "networks"
        nw_path.mkdir(parents=True, exist_ok=True)
        (nw_path / "dummy.nc").touch()

        config_content = f"""
country: AT
model_name: "  Model\\t Name  "
scenario_name: "  Scenario   Name "
definitions_path: {defs_path}
network_results_path: {tmp_path}
"""
        config_file = tmp_path / "config.yaml"
        config_file.write_text(config_content)

        with patch(
            "pypsa_validation_processing.class_definitions.pypsa.NetworkCollection"
        ):
            with patch(
                "pypsa_validation_processing.class_definitions.nomenclature.DataStructureDefinition"
            ):
                processor = Network_Processor(config_path=config_file)
                assert processor.path_dsd_with_values == Path("resources")

    def test_sanitize_path_token_collapses_mixed_whitespace(self):
        """Path token sanitization should trim and collapse mixed whitespace."""
        assert (
            Network_Processor._sanitize_path_token(" \tMy   Model\t Name  \n")
            == "My_Model_Name"
        )

    def test_sanitize_path_token_edge_cases(self):
        """Path token sanitization should handle edge cases consistently."""
        assert Network_Processor._sanitize_path_token("") == ""
        assert Network_Processor._sanitize_path_token("   ") == ""
        assert Network_Processor._sanitize_path_token("NoWhitespace") == "NoWhitespace"


# ---------------------------------------------------------------------------
# Tests for _get_network_config
# ---------------------------------------------------------------------------


class TestGetNetworkConfig:
    """Test _get_network_config() config-file discovery and loading."""

    def _setup_processor(self, tmp_path: Path) -> Network_Processor:
        defs_path = tmp_path / "definitions"
        defs_path.mkdir(exist_ok=True)
        nw_path = tmp_path / "networks"
        nw_path.mkdir(parents=True, exist_ok=True)
        (nw_path / "dummy.nc").touch()
        config_content = f"""
country: AT
model_name: test_model
scenario_name: test_scenario
definitions_path: {defs_path}
network_results_path: {tmp_path}
output_path: {tmp_path / 'output.xlsx'}
"""
        config_file = tmp_path / "config.yaml"
        config_file.write_text(config_content)

        with patch(
            "pypsa_validation_processing.class_definitions.pypsa.NetworkCollection"
        ):
            with patch(
                "pypsa_validation_processing.class_definitions.nomenclature.DataStructureDefinition"
            ):
                return Network_Processor(config_path=config_file)

    def test_warns_and_uses_first_of_multiple_matching_config_files(
        self, tmp_path: Path, caplog
    ):
        """Test that multiple matching config files trigger a WARNING and use the first."""
        processor = self._setup_processor(tmp_path)
        configs_dir = processor.network_results_path / "configs"
        configs_dir.mkdir(parents=True, exist_ok=True)
        (configs_dir / "config_a_2020.yaml").write_text("foo: bar\n")
        (configs_dir / "config_b_2020.yaml").write_text("foo: baz\n")

        with caplog.at_level(logging.WARNING):
            result = processor._get_network_config(MockPyPSANetwork(meta={}), 2020)

        assert any(
            record.levelno == logging.WARNING
            and "Multiple config files found" in record.message
            for record in caplog.records
        )
        assert result == {"foo": "bar"}

    def test_warns_and_returns_none_on_malformed_yaml(self, tmp_path: Path, caplog):
        """Test that malformed YAML in the matched config file triggers a WARNING."""
        processor = self._setup_processor(tmp_path)
        configs_dir = processor.network_results_path / "configs"
        configs_dir.mkdir(parents=True, exist_ok=True)
        (configs_dir / "config_2020.yaml").write_text("foo: [unclosed\n")

        with caplog.at_level(logging.WARNING):
            result = processor._get_network_config(MockPyPSANetwork(meta={}), 2020)

        assert any(
            "Could not load config file" in record.message for record in caplog.records
        )
        assert result is None

    def test_warns_and_returns_none_when_no_config_file_found(
        self, tmp_path: Path, caplog
    ):
        """Test that no matching config file triggers a WARNING and returns None."""
        processor = self._setup_processor(tmp_path)

        with caplog.at_level(logging.WARNING):
            result = processor._get_network_config(MockPyPSANetwork(meta={}), 2020)

        assert any(
            "No config file found" in record.message for record in caplog.records
        )
        assert result is None


# ---------------------------------------------------------------------------
# Tests for calculate_variables_values aggregation branches
# ---------------------------------------------------------------------------


class TestCalculateVariablesValuesAggregation:
    """Test calculate_variables_values() for aggregate_per_year branches."""

    def _setup_processor(self, tmp_path: Path) -> Network_Processor:
        defs_path = tmp_path / "definitions"
        defs_path.mkdir(exist_ok=True)
        nw_path = tmp_path / "networks"
        nw_path.mkdir(parents=True, exist_ok=True)
        (nw_path / "dummy.nc").touch()
        config_content = f"""
country: AT
model_name: test_model
scenario_name: test_scenario
definitions_path: {defs_path}
network_results_path: {tmp_path}
output_path: {tmp_path / 'output.xlsx'}
"""
        config_file = tmp_path / "config.yaml"
        config_file.write_text(config_content)

        with patch(
            "pypsa_validation_processing.class_definitions.pypsa.NetworkCollection"
        ):
            with patch(
                "pypsa_validation_processing.class_definitions.nomenclature.DataStructureDefinition"
            ):
                return Network_Processor(config_path=config_file)

    def test_raises_value_error_when_result_not_dataframe_and_not_aggregated(
        self, tmp_path: Path
    ):
        """Test ValueError when aggregate_per_year=False and result isn't a DataFrame."""
        processor = self._setup_processor(tmp_path)
        processor.aggregate_per_year = False
        processor.aggregation_level = "region"

        network = MockPyPSANetwork()
        processor.network_collection = MockNetworkCollection([network])
        processor.network_inputs = processor._collect_network_inputs()

        processor.dsd = MagicMock()
        processor.dsd.variable.to_pandas.return_value = pd.DataFrame(
            {"variable": ["Test Variable"]}
        )

        not_a_dataframe = pd.Series(
            [1.0],
            index=pd.MultiIndex.from_tuples(
                [("AT1", "MWh_el")], names=["location", "unit"]
            ),
        )

        processor.functions_dict = {"Test Variable": "f"}
        with patch(
            "pypsa_validation_processing.class_definitions.importlib.import_module",
            return_value=MagicMock(
                f=lambda n, aggregate_per_year=True: not_a_dataframe
            ),
        ):
            with pytest.raises(ValueError, match="Test Variable.*pd.DataFrame"):
                processor.calculate_variables_values()

    def test_merges_multiple_investment_years_when_aggregated(self, tmp_path: Path):
        """calculate_variables_values merges per-year results into one wide table."""
        processor = self._setup_processor(tmp_path)
        processor.aggregate_per_year = True
        processor.aggregation_level = "region"

        network_2020 = MockPyPSANetwork(name="network_2020")
        network_2020.meta["wildcards"]["planning_horizons"] = 2020
        network_2030 = MockPyPSANetwork(name="network_2030")
        network_2030.meta["wildcards"]["planning_horizons"] = 2030
        processor.network_collection = MockNetworkCollection(
            [network_2020, network_2030]
        )
        processor.network_inputs = processor._collect_network_inputs()

        processor.dsd = MagicMock()
        processor.dsd.variable.to_pandas.return_value = pd.DataFrame(
            {"variable": ["Test Variable"]}
        )

        def fake_execute(variable, n, **kwargs):
            year = n.meta["wildcards"]["planning_horizons"]
            return pd.Series(
                [float(year)],
                index=pd.MultiIndex.from_tuples(
                    [("AT1", "MWh_el")], names=["location", "unit"]
                ),
            )

        with patch.object(
            processor, "_execute_function_for_variable", side_effect=fake_execute
        ):
            with patch.object(
                processor, "structure_pyam_from_pandas", side_effect=lambda df: df
            ):
                processor.calculate_variables_values()

        result = processor.dsd_with_values
        assert isinstance(result, pd.DataFrame)
        assert "2020" in result.columns
        assert "2030" in result.columns
        assert len(result) == 1

    def test_iterates_mapping_variables_when_definitions_disabled(self, tmp_path: Path):
        """With use_definitions=False, iterate over functions_dict keys, not self.dsd."""
        processor = self._setup_processor(tmp_path)
        processor.aggregate_per_year = True
        processor.aggregation_level = "region"
        processor.use_definitions = False
        processor.dsd = None
        processor.functions_dict = {
            "Variable One": "calc_one",
            "Variable Two": "calc_two",
        }

        network = MockPyPSANetwork()
        processor.network_collection = MockNetworkCollection([network])
        processor.network_inputs = processor._collect_network_inputs()

        def fake_execute(variable, n, **kwargs):
            return pd.Series(
                [1.0],
                index=pd.MultiIndex.from_tuples(
                    [("AT1", "MWh_el")], names=["location", "unit"]
                ),
            )

        with patch.object(
            processor, "_execute_function_for_variable", side_effect=fake_execute
        ) as mock_execute:
            with patch.object(
                processor, "structure_pyam_from_pandas", side_effect=lambda df: df
            ):
                processor.calculate_variables_values()

        assert mock_execute.call_count == 2
        called_variables = {call.args[0] for call in mock_execute.call_args_list}
        assert called_variables == {"Variable One", "Variable Two"}


# ---------------------------------------------------------------------------
# Tests for per-network inputs: investment year, config, energy totals (C2)
# ---------------------------------------------------------------------------


def _series_result(location: str = "AT1") -> pd.Series:
    return pd.Series(
        [1.0],
        index=pd.MultiIndex.from_tuples(
            [(location, "MWh_el")], names=["location", "unit"]
        ),
    )


def _valid_result(
    n: MockPyPSANetwork, aggregate_per_year: bool
) -> pd.Series | pd.DataFrame:
    """Structurally valid result for *n* (C6.1, C6.2)."""
    series = _series_result()
    if aggregate_per_year:
        return series
    return pd.DataFrame(1.0, index=series.index, columns=n.snapshots)


_ENERGY_TOTALS_SHARE_COLUMNS = [
    "total domestic aviation",
    "total international aviation",
    "total domestic navigation",
    "total international navigation",
]


def _energy_totals_meta(columns: list[str] = _ENERGY_TOTALS_SHARE_COLUMNS) -> dict:
    """Energy totals in ``split`` orientation for AT and DE (C2.4)."""
    return {
        "index": ["AT", "DE"],
        "columns": columns,
        "data": [[1.0] * len(columns), [2.0] * len(columns)],
        "index_names": ["country"],
        "column_names": [None],
    }


def _write_energy_totals_csv(tmp_path: Path, **overrides: list) -> None:
    """Write ``resources/energy_totals.csv`` for AT with years 2018–2020."""
    (tmp_path / "resources").mkdir(exist_ok=True)
    columns = {c: [1.0, 2.0, 3.0] for c in _ENERGY_TOTALS_SHARE_COLUMNS}
    data = {"country": ["AT"] * 3, "year": [2018, 2019, 2020], **columns}
    data.update(overrides)
    pd.DataFrame({k: v for k, v in data.items() if v is not None}).to_csv(
        tmp_path / "resources" / "energy_totals.csv", index=False
    )


class TestNetworkInputs:
    """Test C2.1–C2.4: networks folder, investment year, config, energy totals."""

    def _make_processor(
        self,
        tmp_path: Path,
        networks: list[MockPyPSANetwork],
        file_names: list[str],
    ) -> Network_Processor:
        nw_path = tmp_path / "networks"
        nw_path.mkdir(parents=True, exist_ok=True)
        for file_name in file_names:
            (nw_path / file_name).touch()
        config_file = tmp_path / "config.yaml"
        config_file.write_text(f"""
country: AT
model_name: test_model
scenario_name: test_scenario
definitions_path: false
network_results_path: {tmp_path}
output_path: {tmp_path / 'out'}
""")
        with patch(
            "pypsa_validation_processing.class_definitions.pypsa.NetworkCollection",
            return_value=MockNetworkCollection(networks),
        ):
            return Network_Processor(config_path=config_file)

    def test_missing_networks_folder_raises(self, tmp_path: Path):
        config_file = tmp_path / "config.yaml"
        config_file.write_text(f"""
country: AT
model_name: m
scenario_name: s
definitions_path: false
network_results_path: {tmp_path}
""")
        with pytest.raises(FileNotFoundError, match="Networks folder"):
            Network_Processor(config_path=config_file)

    def test_empty_networks_folder_raises(self, tmp_path: Path):
        with pytest.raises(FileNotFoundError, match="No .nc files"):
            self._make_processor(tmp_path, [], [])

    def test_year_from_planning_horizons_beats_file_name(self, tmp_path: Path, caplog):
        network = MockPyPSANetwork(meta={"wildcards": {"planning_horizons": 2040}})
        with caplog.at_level(logging.WARNING):
            processor = self._make_processor(
                tmp_path, [network], ["base_s_adm__none_2030.nc"]
            )
        assert processor.network_inputs[0]["investment_year"] == 2040
        assert not any("file name" in r.message for r in caplog.records)

    def test_year_from_horizon(self, tmp_path: Path):
        network = MockPyPSANetwork(meta={"wildcards": {"horizon": "2040"}})
        processor = self._make_processor(tmp_path, [network], ["solved_2030.nc"])
        assert processor.network_inputs[0]["investment_year"] == 2040

    def test_year_from_file_name_with_warning(self, tmp_path: Path, caplog):
        network = MockPyPSANetwork(meta={})
        with caplog.at_level(logging.WARNING):
            processor = self._make_processor(
                tmp_path, [network], ["base_s_adm__none_2040_1H.nc"]
            )
        assert processor.network_inputs[0]["investment_year"] == 2040
        assert any(
            r.levelno == logging.WARNING and "base_s_adm__none_2040_1H.nc" in r.message
            for r in caplog.records
        )

    def test_no_year_raises(self, tmp_path: Path):
        with pytest.raises(ValueError, match="network.nc"):
            self._make_processor(tmp_path, [MockPyPSANetwork(meta={})], ["network.nc"])

    def test_duplicate_years_raise(self, tmp_path: Path):
        networks = [
            MockPyPSANetwork(meta={"wildcards": {"planning_horizons": 2030}}),
            MockPyPSANetwork(meta={}),
        ]
        with pytest.raises(ValueError, match="same investment year"):
            self._make_processor(tmp_path, networks, ["a.nc", "b_2030.nc"])

    def test_config_from_meta_without_wildcards_and_resources(self, tmp_path: Path):
        meta = {
            "wildcards": {"planning_horizons": 2030},
            "resources": {"x": 1},
            "sector": {"district_heating": {"district_heating_loss": 0.15}},
            "co2_budget": {"2030": 0.45},
        }
        configs_dir = tmp_path / "configs"
        configs_dir.mkdir()
        (configs_dir / "config_2030.yaml").write_text("co2_budget: {2030: 0.9}\n")
        processor = self._make_processor(
            tmp_path, [MockPyPSANetwork(meta=meta)], ["n_2030.nc"]
        )
        assert processor.network_inputs[0]["config"] == {
            "sector": {"district_heating": {"district_heating_loss": 0.15}},
            "co2_budget": {"2030": 0.45},
        }

    def test_config_keys_missing_from_meta_taken_from_file(self, tmp_path: Path):
        meta = {
            "wildcards": {"planning_horizons": 2030},
            "sector": {"district_heating": {"potential": 0.6}},
        }
        configs_dir = tmp_path / "configs"
        configs_dir.mkdir()
        (configs_dir / "config_2030.yaml").write_text(
            "sector: {district_heating: {potential: 0.3, district_heating_loss: 0.15}}\n"
            "energy: {energy_totals_year: 2019}\n"
        )
        processor = self._make_processor(
            tmp_path, [MockPyPSANetwork(meta=meta)], ["n_2030.nc"]
        )
        assert processor.network_inputs[0]["config"] == {
            "sector": {
                "district_heating": {"potential": 0.6, "district_heating_loss": 0.15}
            },
            "energy": {"energy_totals_year": 2019},
        }

    def test_config_from_file_if_meta_has_only_wildcards(self, tmp_path: Path):
        configs_dir = tmp_path / "configs"
        configs_dir.mkdir()
        (configs_dir / "config_2030.yaml").write_text("co2_budget: {2030: 0.9}\n")
        meta = {"wildcards": {"planning_horizons": 2030}, "resources": {"x": 1}}
        processor = self._make_processor(
            tmp_path, [MockPyPSANetwork(meta=meta)], ["n_2030.nc"]
        )
        assert processor.network_inputs[0]["config"] == {"co2_budget": {"2030": 0.9}}

    def test_config_from_file_has_str_keys(self, tmp_path: Path):
        configs_dir = tmp_path / "configs"
        configs_dir.mkdir()
        (configs_dir / "config_2030.yaml").write_text("co2_budget: {2030: 0.9}\n")
        processor = self._make_processor(
            tmp_path, [MockPyPSANetwork(meta={})], ["n_2030.nc"]
        )
        assert processor.network_inputs[0]["config"] == {"co2_budget": {"2030": 0.9}}

    def test_energy_totals_from_meta(self, tmp_path: Path):
        meta = {
            "wildcards": {"planning_horizons": 2030},
            "resources": {"energy_totals": _energy_totals_meta()},
        }
        processor = self._make_processor(
            tmp_path, [MockPyPSANetwork(meta=meta)], ["n_2030.nc"]
        )
        energy_totals = processor.network_inputs[0]["energy_totals"]
        assert energy_totals.index.name == "country"
        assert energy_totals.loc["DE", "total domestic aviation"] == 2.0

    def test_energy_totals_from_csv_for_configured_year(self, tmp_path: Path):
        _write_energy_totals_csv(tmp_path)
        meta = {
            "wildcards": {"planning_horizons": 2030},
            "energy": {"energy_totals_year": 2019},
        }
        processor = self._make_processor(
            tmp_path, [MockPyPSANetwork(meta=meta)], ["n_2030.nc"]
        )
        energy_totals = processor.network_inputs[0]["energy_totals"]
        assert list(energy_totals.index) == ["AT"]
        assert energy_totals.index.name == "country"
        assert energy_totals.loc["AT", "total domestic aviation"] == 2.0

    def test_energy_totals_nan_countries_dropped(self, tmp_path: Path, caplog):
        """C2.4: a country with NaN in a D4 column is dropped, one WARNING names it."""
        table = _energy_totals_meta()
        table["index"].append("XK")
        table["data"].append([None, 0.196, None, None])
        meta = {
            "wildcards": {"planning_horizons": 2030},
            "resources": {"energy_totals": table},
        }
        with caplog.at_level(logging.WARNING):
            processor = self._make_processor(
                tmp_path, [MockPyPSANetwork(meta=meta)], ["n_2030.nc"]
            )
        energy_totals = processor.network_inputs[0]["energy_totals"]
        assert list(energy_totals.index) == ["AT", "DE"]
        warnings = [r.message for r in caplog.records if "NaN" in r.message]
        assert len(warnings) == 1 and "XK" in warnings[0]
        assert "skipped" not in warnings[0]

    def test_config_file_not_a_mapping_is_unavailable(self, tmp_path: Path, caplog):
        configs_dir = tmp_path / "configs"
        configs_dir.mkdir()
        (configs_dir / "config_2030.yaml").write_text("- a\n- b\n")
        with caplog.at_level(logging.WARNING):
            processor = self._make_processor(
                tmp_path, [MockPyPSANetwork(meta={})], ["n_2030.nc"]
            )
        assert processor.network_inputs[0]["config"] is None
        assert any("not a mapping" in r.message for r in caplog.records)

    def test_unreadable_energy_totals_csv_is_unavailable(self, tmp_path: Path, caplog):
        (tmp_path / "resources").mkdir()
        (tmp_path / "resources" / "energy_totals.csv").write_text("foo,bar\n1,2\n")
        meta = {
            "wildcards": {"planning_horizons": 2030},
            "energy": {"energy_totals_year": 2019},
        }
        with caplog.at_level(logging.WARNING):
            processor = self._make_processor(
                tmp_path, [MockPyPSANetwork(meta=meta)], ["n_2030.nc"]
            )
        assert processor.network_inputs[0]["energy_totals"] is None
        assert any("no energy totals available" in r.message for r in caplog.records)

    @pytest.mark.parametrize(
        "overrides, expected",
        [
            ({"year": None}, "year"),
            ({"country": None}, "country"),
            ({"total international aviation": None}, "total international aviation"),
        ],
    )
    def test_incomplete_energy_totals_csv_is_unavailable(
        self, tmp_path: Path, caplog, overrides: dict, expected: str
    ):
        """C2-AC6c: a CSV without `year`, `country` or a D4 column is unavailable, one WARNING."""
        _write_energy_totals_csv(tmp_path, **overrides)
        meta = {
            "wildcards": {"planning_horizons": 2030},
            "energy": {"energy_totals_year": 2019},
        }
        with caplog.at_level(logging.WARNING):
            processor = self._make_processor(
                tmp_path, [MockPyPSANetwork(meta=meta)], ["n_2030.nc"]
            )
        assert processor.network_inputs[0]["energy_totals"] is None
        warnings = [
            r.message for r in caplog.records if "no energy totals" in r.message
        ]
        assert len(warnings) == 1
        assert "n_2030.nc" in warnings[0] and expected in warnings[0]

    def test_incomplete_meta_energy_totals_no_csv_fallback(
        self, tmp_path: Path, caplog
    ):
        """C2-AC6b: an n.meta table without a D4 column is unavailable, no fallback to the CSV."""
        _write_energy_totals_csv(tmp_path)
        columns = [
            c for c in _ENERGY_TOTALS_SHARE_COLUMNS if c != "total domestic navigation"
        ]
        meta = {
            "wildcards": {"planning_horizons": 2030},
            "energy": {"energy_totals_year": 2019},
            "resources": {"energy_totals": _energy_totals_meta(columns)},
        }
        with caplog.at_level(logging.WARNING):
            processor = self._make_processor(
                tmp_path, [MockPyPSANetwork(meta=meta)], ["n_2030.nc"]
            )
        assert processor.network_inputs[0]["energy_totals"] is None
        warnings = [
            r.message for r in caplog.records if "no energy totals" in r.message
        ]
        assert len(warnings) == 1
        assert "n_2030.nc" in warnings[0]
        assert "total domestic navigation" in warnings[0]

    def test_no_values_for_any_network_raises(self, tmp_path: Path):
        processor = self._make_processor(
            tmp_path, [MockPyPSANetwork(meta={})], ["n_2030.nc"]
        )
        processor.use_definitions = False
        processor.functions_dict = {"Var Config": "with_config"}

        def with_config(n, aggregate_per_year=True, config=None):
            return _series_result()

        with patch(
            "pypsa_validation_processing.class_definitions.importlib.import_module",
            return_value=MagicMock(with_config=with_config),
        ):
            with pytest.raises(RuntimeError, match="No variable produced values"):
                processor.calculate_variables_values()

    def test_missing_inputs_skip_only_declaring_functions(self, tmp_path: Path, caplog):
        """C2-AC5, C2-AC6: missing config/energy totals skip declaring functions only."""
        with caplog.at_level(logging.WARNING):
            processor = self._make_processor(
                tmp_path, [MockPyPSANetwork(meta={})], ["n_2030.nc"]
            )
        assert processor.network_inputs[0]["config"] is None
        assert processor.network_inputs[0]["energy_totals"] is None
        assert any("no energy totals available" in r.message for r in caplog.records)

        called = []

        def with_config(n, aggregate_per_year=True, config=None):
            called.append("with_config")
            return _series_result()

        def with_energy_totals(n, aggregate_per_year=True, energy_totals=None):
            called.append("with_energy_totals")
            return _series_result()

        def plain(n, aggregate_per_year=True):
            called.append("plain")
            return _series_result()

        processor.use_definitions = False
        processor.aggregation_level = "region"
        processor.functions_dict = {
            "Var Config": "with_config",
            "Var Totals": "with_energy_totals",
            "Var Plain": "plain",
        }
        module = MagicMock(
            with_config=with_config, with_energy_totals=with_energy_totals, plain=plain
        )
        with (
            patch(
                "pypsa_validation_processing.class_definitions.importlib.import_module",
                return_value=module,
            ),
            patch.object(
                processor, "structure_pyam_from_pandas", side_effect=lambda df: df
            ),
        ):
            caplog.clear()
            with caplog.at_level(logging.WARNING):
                processor.calculate_variables_values()

        assert called == ["plain"]
        assert set(processor.dsd_with_values.index.get_level_values("variable")) == {
            "Var Plain"
        }
        messages = [r.message for r in caplog.records]
        assert any("Var Config" in m and "with_config" in m for m in messages)
        assert any("Var Totals" in m and "with_energy_totals" in m for m in messages)

    def test_missing_input_error_skips_variable(self, tmp_path: Path, caplog):
        """C2-AC5c: MissingInputError skips the variable, KeyError aborts."""
        from pypsa_validation_processing.utils import MissingInputError

        processor = self._make_processor(
            tmp_path,
            [MockPyPSANetwork(meta={"wildcards": {"planning_horizons": 2030}})],
            ["n_2030.nc"],
        )

        def needs_key(n, aggregate_per_year=True, config=None):
            raise MissingInputError("sector.district_heating.district_heating_loss")

        def raises_key_error(n, aggregate_per_year=True, config=None):
            raise KeyError("sector")

        processor.functions_dict = {"A": "needs_key", "B": "raises_key_error"}
        module = MagicMock(needs_key=needs_key, raises_key_error=raises_key_error)
        with patch(
            "pypsa_validation_processing.class_definitions.importlib.import_module",
            return_value=module,
        ):
            with caplog.at_level(logging.WARNING):
                result = processor._execute_function_for_variable(
                    "A", processor.network_collection[0], config={}
                )
            assert result is None
            assert any(
                "district_heating_loss" in r.message and "A" in r.message
                for r in caplog.records
            )
            with pytest.raises(KeyError):
                processor._execute_function_for_variable(
                    "B", processor.network_collection[0], config={}
                )


# ---------------------------------------------------------------------------
# Tests for mapping and statistics function interface checks (C4.2, C4.4, C5)
# ---------------------------------------------------------------------------


class TestStatisticsFunctionInterface:
    """Test C5: signature check at initialisation and keyword passing."""

    def _make_config(self, tmp_path: Path, mapping: str) -> Path:
        nw_path = tmp_path / "networks"
        nw_path.mkdir(parents=True, exist_ok=True)
        (nw_path / "n_2030.nc").touch()
        mapping_file = tmp_path / "mapping.yaml"
        mapping_file.write_text(mapping)
        config_file = tmp_path / "config.yaml"
        config_file.write_text(f"""
country: AT
model_name: m
scenario_name: s
definitions_path: false
network_results_path: {tmp_path}
mapping_path: {mapping_file}
""")
        return config_file

    def _init(self, config_file: Path, module: object | None = None):
        network = MockPyPSANetwork(meta={"wildcards": {"planning_horizons": 2030}})
        with patch(
            "pypsa_validation_processing.class_definitions.pypsa.NetworkCollection",
            return_value=MockNetworkCollection([network]),
        ) as mock_collection:
            if module is None:
                return Network_Processor(config_path=config_file), mock_collection
            with patch(
                "pypsa_validation_processing.class_definitions.importlib.import_module",
                return_value=module,
            ):
                return Network_Processor(config_path=config_file), mock_collection

    @pytest.mark.parametrize("content", ["", "[a, b]\n"])
    def test_empty_or_non_mapping_file_raises(self, tmp_path: Path, content: str):
        with pytest.raises(ValueError, match="empty or not a mapping"):
            self._init(self._make_config(tmp_path, content))

    def test_short_and_long_form_give_aggregation_class(self, tmp_path: Path):
        """C4-AC4."""

        def f(n, aggregate_per_year=True):
            return _series_result()

        mapping = "A: f\nB: {function: f}\nC: {function: f, aggregation: intensive}\n"
        processor, _ = self._init(self._make_config(tmp_path, mapping), MagicMock(f=f))
        assert processor.functions_dict == {"A": "f", "B": "f", "C": "f"}
        assert processor.aggregation_classes == {
            "A": "flow",
            "B": "flow",
            "C": "intensive",
        }

    @pytest.mark.parametrize(
        "entry",
        [
            "{aggregation: flow}",
            "{function: f, aggregation: mean}",
            "{function: f, weight: g}",
            "[f]",
        ],
    )
    def test_invalid_mapping_entry_raises_before_networks_are_read(
        self, tmp_path: Path, entry: str
    ):
        """C4-AC5."""
        config_file = self._make_config(tmp_path, f"X: {entry}\n")
        with patch(
            "pypsa_validation_processing.class_definitions.pypsa.NetworkCollection",
        ) as mock_collection:
            with pytest.raises(ValueError, match="'X'.*invalid mapping entry"):
                Network_Processor(config_path=config_file)
        mock_collection.assert_not_called()

    def test_missing_function_raises_before_networks_are_read(self, tmp_path: Path):
        config_file = self._make_config(tmp_path, "X: does_not_exist\n")
        network = MockPyPSANetwork()
        with patch(
            "pypsa_validation_processing.class_definitions.pypsa.NetworkCollection",
            return_value=MockNetworkCollection([network]),
        ) as mock_collection:
            with pytest.raises(ValueError, match="X.*does_not_exist"):
                Network_Processor(config_path=config_file)
        mock_collection.assert_not_called()

    def test_without_aggregate_per_year_raises(self, tmp_path: Path):
        def f(n):
            return None

        with pytest.raises(ValueError, match="'X'.*'f'"):
            self._init(self._make_config(tmp_path, "X: f\n"), MagicMock(f=f))

    def test_parameter_without_default_raises(self, tmp_path: Path):
        def f(n, aggregate_per_year=True, *, x):
            return None

        with pytest.raises(ValueError, match="'X'.*'f'"):
            self._init(self._make_config(tmp_path, "X: f\n"), MagicMock(f=f))

    @pytest.mark.parametrize("aggregate_per_year", [True, False])
    def test_passes_only_aggregate_per_year(self, tmp_path: Path, aggregate_per_year):
        received = {}

        def f(n, aggregate_per_year=True, **unused):
            received.update(aggregate_per_year=aggregate_per_year, **unused)
            return _valid_result(n, aggregate_per_year)

        module = MagicMock(f=f)
        processor, _ = self._init(self._make_config(tmp_path, "X: f\n"), module)
        processor.aggregate_per_year = aggregate_per_year
        with patch(
            "pypsa_validation_processing.class_definitions.importlib.import_module",
            return_value=module,
        ):
            processor._execute_function_for_variable(
                "X",
                MockPyPSANetwork(),
                config={"a": 1},
                energy_totals=pd.DataFrame(),
                industry_non_energy_shares=pd.DataFrame(),
            )
        assert received == {"aggregate_per_year": aggregate_per_year}

    def test_passes_industry_non_energy_shares_when_declared(self, tmp_path: Path):
        received = {}

        def f(n, aggregate_per_year=True, industry_non_energy_shares=None):
            received["shares"] = industry_non_energy_shares
            return _series_result()

        module = MagicMock(f=f)
        processor, _ = self._init(self._make_config(tmp_path, "X: f\n"), module)
        shares = pd.DataFrame({"non_energy_share": [0.1]})
        with patch(
            "pypsa_validation_processing.class_definitions.importlib.import_module",
            return_value=module,
        ):
            processor._execute_function_for_variable(
                "X", MockPyPSANetwork(), industry_non_energy_shares=shares
            )
        assert received["shares"] is shares


def _index(rows: list[tuple], names: list[str] | None = None) -> pd.MultiIndex:
    return pd.MultiIndex.from_tuples(rows, names=names or ["location", "unit"])


class TestResultValidation:
    """Test C6.8–C6.9 (C6-AC4, C6-AC5): structural validation of every result."""

    def _processor(
        self, tmp_path: Path, aggregate_per_year: bool = True
    ) -> Network_Processor:
        (tmp_path / "networks").mkdir()
        (tmp_path / "networks" / "n_2030.nc").touch()
        config_file = tmp_path / "config.yaml"
        config_file.write_text(f"""
country: AT
model_name: m
scenario_name: s
definitions_path: false
network_results_path: {tmp_path}
aggregate_per_year: {str(aggregate_per_year).lower()}
""")
        with patch(
            "pypsa_validation_processing.class_definitions.pypsa.NetworkCollection",
            return_value=MockNetworkCollection([MockPyPSANetwork()]),
        ):
            processor = Network_Processor(config_path=config_file)
        processor.functions_dict = {"Var X": "f"}
        return processor

    @staticmethod
    def _network() -> MockPyPSANetwork:
        return MockPyPSANetwork(carriers=pd.DataFrame(index=["land transport", "AC"]))

    @pytest.mark.parametrize(
        "result, violation",
        [
            (pd.Series([], dtype=float, index=_index([])), "zero rows"),
            (pd.Series([1.0], index=pd.Index(["AT1"], name="location")), "MultiIndex"),
            (pd.Series([1.0], index=_index([("AT1", "x")], ["location", "u"])), "unit"),
            (
                pd.Series([1.0], index=_index([("MWh_el", "x")], ["unit", "carrier"])),
                "location",
            ),
            (pd.Series(["a"], index=_index([("AT1", "MWh_el")])), "numeric"),
            (pd.Series([1.0], index=_index([("AT1", "")])), "units"),
            (pd.Series([1.0], index=_index([("AT1", "foo")])), "units"),
            (pd.Series([1.0], index=_index([("", "MWh_el")])), "locations"),
            (pd.Series([1.0], index=_index([("XX9", "MWh_el")])), "XX9"),
            (
                pd.DataFrame({"value": [1.0]}, index=_index([("AT1", "MWh_el")])),
                "pd.Series",
            ),
            (None, "NoneType"),
            (
                pd.Series(
                    [1.0],
                    index=_index(
                        [("AT1", "MWh_el", "value")], ["location", "unit", "quantity"]
                    ),
                ),
                "quantity",
            ),
        ],
    )
    def test_invalid_yearly_result_raises(
        self, tmp_path: Path, result: object, violation: str
    ):
        """C6-AC4: each invalid yearly result raises ValueError naming the variable and the violation."""
        processor = self._processor(tmp_path)
        with pytest.raises(ValueError, match=f"Var X.*{re.escape(violation)}"):
            processor._validate_result("Var X", result, self._network())

    def test_unit_named_like_carrier_is_valid(self, tmp_path: Path):
        """C9-AC2b: unit land transport is valid although n has a carrier land transport, and maps to MWh."""
        processor = self._processor(tmp_path)
        result = pd.Series([1.0], index=_index([("AT1", "land transport")]))
        processor._validate_result("Var X", result, self._network())
        mapped = processor._map_unit_level(result.to_frame("value"), "Var X")
        assert mapped.index.get_level_values("unit").tolist() == ["MWh"]

    @pytest.mark.parametrize(
        "rows, violation",
        [
            ([("AT1", "MWh_el")], "needs a level 'quantity'"),
            ([("AT1", "MWh_el", "value"), ("AT1", "MWh_el", "mean")], "mean"),
            (
                [("AT1", "MWh_el", "value"), ("AT2", "MWh_el", "weight")],
                "without matching",
            ),
            (
                [("AT1", "MWh_el", "value"), ("AT1", "MWh_el", "weight", -1.0)],
                "negative",
            ),
            (
                [
                    ("AT1", "MWh_el", "value"),
                    ("AT1", "MWh_el", "value"),
                    ("AT1", "MWh_el", "weight"),
                ],
                "duplicate",
            ),
        ],
    )
    @pytest.mark.parametrize("aggregate_per_year", [True, False])
    def test_invalid_intensive_result_raises(
        self,
        tmp_path: Path,
        rows: list[tuple],
        violation: str,
        aggregate_per_year: bool,
    ):
        """C6-AC4: an intensive result (Series or time series) with a missing or invalid quantity level, unpaired or duplicate rows or a negative weight raises."""
        processor = self._processor(tmp_path, aggregate_per_year=aggregate_per_year)
        processor.aggregation_classes = {"Var X": "intensive"}
        n = self._network()
        values = [row[3] if len(row) > 3 else 1.0 for row in rows]
        names = ["location", "unit", "quantity"][: len(rows[0][:3])]
        result = pd.Series(values, index=_index([row[:3] for row in rows], names))
        if not aggregate_per_year:
            result = pd.DataFrame({ts: result for ts in n.snapshots[:2]})
        with pytest.raises(ValueError, match=f"Var X.*{violation}"):
            processor._validate_result("Var X", result, n)

    def test_valid_intensive_result(self, tmp_path: Path):
        """C6.12: paired value and weight rows with a zero weight are valid."""
        processor = self._processor(tmp_path)
        processor.aggregation_classes = {"Var X": "intensive"}
        index = _index(
            [("AT1", "MWh_el", "value"), ("AT1", "MWh_el", "weight")],
            ["location", "unit", "quantity"],
        )
        processor._validate_result(
            "Var X", pd.Series([30.0, 0.0], index=index), self._network()
        )

    def test_invalid_timeseries_result_raises(self, tmp_path: Path):
        """C6-AC4: each invalid time series result raises ValueError naming the variable and the violation."""
        processor = self._processor(tmp_path, aggregate_per_year=False)
        n = self._network()
        index = _index([("AT1", "MWh_el")])
        cases = [
            (pd.Series([1.0], index=index), "pd.DataFrame"),
            (
                pd.DataFrame(
                    1.0, index=pd.Index(["MWh_el"], name="unit"), columns=n.snapshots
                ),
                "MultiIndex",
            ),
            (
                pd.DataFrame(
                    1.0, index=index, columns=pd.date_range("2030", periods=2)
                ),
                "not snapshots",
            ),
            (pd.DataFrame({n.snapshots[0]: ["a"]}, index=index), "numeric"),
        ]
        for result, violation in cases:
            with pytest.raises(ValueError, match=f"Var X.*{violation}"):
                processor._validate_result("Var X", result, n)

    @pytest.mark.parametrize("value", [0.0, float("nan")])
    def test_all_zero_or_nan_is_valid(self, tmp_path: Path, value: float):
        """C6-AC5: a result whose values are all zero or all NaN is valid."""
        processor = self._processor(tmp_path)
        result = pd.Series(
            [value, value], index=_index([("AT1", "MWh_el"), ("DE1", "MWh_th")])
        )
        processor._validate_result("Var X", result, self._network())

    def test_valid_timeseries_with_extra_level(self, tmp_path: Path):
        """C6.2, C6.3: a time series with an extra index level and a subset of snapshots is valid."""
        processor = self._processor(tmp_path, aggregate_per_year=False)
        n = self._network()
        index = _index([("AT1", "MWh_el", "gas")], ["location", "unit", "carrier"])
        processor._validate_result(
            "Var X", pd.DataFrame(0.0, index=index, columns=n.snapshots[:2]), n
        )

    def test_copperplate_eu_location_is_valid(self, tmp_path: Path):
        """C6.13, C8.7: the copperplate location EU passes validation; it is dropped later."""
        processor = self._processor(tmp_path)
        n = self._network()
        n.buses = pd.DataFrame({"location": ["AT1", "EU"]}, index=["AT1 bus", "EU oil"])
        result = pd.Series(
            [1.0, 2.0], index=_index([("AT1", "MWh_el"), ("EU", "MWh_el")])
        )
        processor._validate_result("Var X", result, n)

    def test_network_without_location_column_raises(self, tmp_path: Path):
        """C6.6: a network without n.buses.location raises ValueError, not AttributeError."""
        processor = self._processor(tmp_path)
        n = self._network()
        n.buses = pd.DataFrame(index=["AT1 bus"])
        with pytest.raises(ValueError, match="Var X.*no column 'location'"):
            processor._validate_result(
                "Var X", pd.Series([1.0], index=_index([("AT1", "MWh_el")])), n
            )

    def test_function_returning_none_aborts_run(self, tmp_path: Path):
        """SC-25: a function returning None aborts calculate_variables_values."""
        processor = self._processor(tmp_path)
        with patch(
            "pypsa_validation_processing.class_definitions.importlib.import_module",
            return_value=MagicMock(f=lambda n, aggregate_per_year=True: None),
        ):
            with pytest.raises(ValueError, match="Var X.*'f'.*NoneType"):
                processor.calculate_variables_values()


def test_default_mapping_names_existing_functions():
    """C4-AC3: every entry of mapping.default.yaml names an existing function."""
    import yaml
    from pypsa_validation_processing import statistics_functions

    mapping_path = (
        Path(statistics_functions.__file__).parent / "configs" / "mapping.default.yaml"
    )
    mapping = yaml.safe_load(mapping_path.read_text())
    # long form {function: …, aggregation: …} (C4.1)
    functions = [e["function"] if isinstance(e, dict) else e for e in mapping.values()]
    missing = [
        f for f in functions if not callable(getattr(statistics_functions, f, None))
    ]
    assert missing == []


def test_statistics_functions_follow_signature_contract():
    """C5-AC3: public statistics functions start with n, aggregate_per_year; defaults set."""
    import inspect
    from pypsa_validation_processing import statistics_functions

    functions = [
        f
        for name, f in inspect.getmembers(statistics_functions, inspect.isfunction)
        if f.__module__ == statistics_functions.__name__ and not name.startswith("_")
    ]
    assert functions
    for func in functions:
        params = list(inspect.signature(func).parameters.values())
        assert [p.name for p in params[:2]] == ["n", "aggregate_per_year"], func
        assert all(p.default is not p.empty for p in params[1:]), func


# ---------------------------------------------------------------------------
# Tests for the Eurostat industry non-energy shares (C2.5)
# ---------------------------------------------------------------------------


def _shares_rows(rows: list[tuple]) -> pd.DataFrame:
    """Build a shares CSV table from (country, carrier, year, share) tuples."""
    return pd.DataFrame(
        [
            {
                "country": country,
                "carrier": carrier,
                "siec": "X",
                "year": year,
                "unit": "GWH",
                "energy_use": 1.0,
                "non_energy_use": 0.0,
                "non_energy_share": share,
            }
            for country, carrier, year, share in rows
        ]
    )


def _complete_shares(year: int) -> list[tuple]:
    return [("DE", carrier, year, 0.2) for carrier in ["Natural Gas", "Oil", "Coal"]]


class TestIndustryNonEnergyShares:
    """Test C2.5: reading, selecting and passing the shares table."""

    def _make_processor(
        self,
        tmp_path: Path,
        shares: pd.DataFrame | None = None,
        extra: str = "",
        networks: list[MockPyPSANetwork] | None = None,
    ) -> Network_Processor:
        nw_path = tmp_path / "networks"
        nw_path.mkdir(parents=True, exist_ok=True)
        networks = networks or [
            MockPyPSANetwork(meta={"wildcards": {"planning_horizons": 2030}})
        ]
        for i in range(len(networks)):
            (nw_path / f"n_{i}.nc").touch()
        shares_path = tmp_path / "shares.csv"
        if shares is not None:
            shares.to_csv(shares_path, index=False)
            extra = f"industry_non_energy_shares_path: {shares_path}\n{extra}"
        config_file = tmp_path / "config.yaml"
        config_file.write_text(f"""
country: AT
model_name: m
scenario_name: s
definitions_path: false
network_results_path: {tmp_path}
{extra}
""")
        with patch(
            "pypsa_validation_processing.class_definitions.pypsa.NetworkCollection",
            return_value=MockNetworkCollection(networks),
        ):
            return Network_Processor(config_path=config_file)

    def _base_rows(self) -> list[tuple]:
        return [
            ("AT", "Natural Gas", 2023, 0.12),
            ("AT", "Natural Gas", 2024, 0.10),
            ("EU27_2020", "Natural Gas", 2024, 0.5),
            *_complete_shares(2023),
            *_complete_shares(2024),
        ]

    def test_latest_year_is_default(self, tmp_path: Path):
        processor = self._make_processor(tmp_path, _shares_rows(self._base_rows()))
        table = processor.industry_non_energy_shares
        assert table.index.names == ["country", "carrier"]
        assert list(table.columns) == ["non_energy_share"]
        assert table.loc[("AT", "Natural Gas"), "non_energy_share"] == 0.10
        assert "EU27_2020" not in table.index.get_level_values("country")
        assert processor.network_inputs[0]["industry_non_energy_shares"] is table

    def test_fixed_year(self, tmp_path: Path):
        processor = self._make_processor(
            tmp_path,
            _shares_rows(self._base_rows()),
            extra="industry_non_energy_shares_year: 2023",
        )
        table = processor.industry_non_energy_shares
        assert table.loc[("AT", "Natural Gas"), "non_energy_share"] == 0.12

    def test_year_not_in_file_raises(self, tmp_path: Path):
        with pytest.raises(ValueError, match="shares.csv.*2019"):
            self._make_processor(
                tmp_path,
                _shares_rows(self._base_rows()),
                extra="industry_non_energy_shares_year: 2019",
            )

    @pytest.mark.parametrize("value", ['"2020"', "true", "[2020]"])
    def test_invalid_year_type_raises(self, tmp_path: Path, value: str):
        with pytest.raises(ValueError, match="industry_non_energy_shares_year"):
            self._make_processor(
                tmp_path,
                _shares_rows(self._base_rows()),
                extra=f"industry_non_energy_shares_year: {value}",
            )

    def test_invalid_path_type_raises(self, tmp_path: Path):
        with pytest.raises(ValueError, match="industry_non_energy_shares_path"):
            self._make_processor(tmp_path, extra="industry_non_energy_shares_path: 5")

    @pytest.mark.parametrize("value", ['""', '"  "'])
    def test_empty_path_string_is_not_set(self, tmp_path: Path, value: str):
        """C2-AC8c: an empty or whitespace-only shares path behaves like a missing key."""
        processor = self._make_processor(
            tmp_path, extra=f"industry_non_energy_shares_path: {value}"
        )
        assert processor.industry_non_energy_shares is None
        assert processor.industry_non_energy_shares_error is None

    @pytest.mark.parametrize("value", ["abc", ""])
    def test_year_ignored_without_path(self, tmp_path: Path, value: str):
        """C2-AC8c: without a shares path, an invalid or empty year is ignored."""
        processor = self._make_processor(
            tmp_path, extra=f"industry_non_energy_shares_year: {value}"
        )
        assert processor.industry_non_energy_shares is None

    def test_empty_year_means_latest(self, tmp_path: Path):
        """C2-AC8c: an empty year selects the same table as `latest`."""
        processor = self._make_processor(
            tmp_path,
            _shares_rows(self._base_rows()),
            extra="industry_non_energy_shares_year:",
        )
        table = processor.industry_non_energy_shares
        assert table.loc[("AT", "Natural Gas"), "non_energy_share"] == 0.10

    def test_unreadable_file_skips_declaring_function(self, tmp_path: Path, caplog):
        """C2-AC8: a 0-byte shares file gives one WARNING with the read error and a skip."""
        shares_path = tmp_path / "shares.csv"
        shares_path.write_bytes(b"")
        with (
            caplog.at_level(logging.WARNING),
            patch.object(
                Network_Processor, "_selected_functions_declare", return_value=True
            ),
        ):
            processor = self._make_processor(
                tmp_path,
                extra=(
                    f"industry_non_energy_shares_path: {shares_path}\n"
                    "industry_non_energy_shares_year: abc"
                ),
            )
        assert processor.industry_non_energy_shares is None
        init_warnings = [
            r.message
            for r in caplog.records
            if "No industry non-energy shares" in r.message
        ]
        assert len(init_warnings) == 1
        assert "shares.csv" in init_warnings[0] and "not readable" in init_warnings[0]
        assert processor.industry_non_energy_shares_error in init_warnings[0]
        assert "No columns to parse" in init_warnings[0]

        with caplog.at_level(logging.WARNING):
            called = self._run_with_shares_function(processor)
        assert called == ["plain"]

    def test_eurostat_codes_raise(self, tmp_path: Path):
        rows = [*self._base_rows(), ("EL", "Oil", 2024, 0.36)]
        with pytest.raises(ValueError, match="Regenerate"):
            self._make_processor(tmp_path, _shares_rows(rows))

    def test_missing_carrier_in_selected_year_raises(self, tmp_path: Path):
        rows = [r for r in self._base_rows() if not (r[1] == "Coal" and r[2] == 2024)]
        with pytest.raises(ValueError, match="Coal.*2024"):
            self._make_processor(
                tmp_path,
                _shares_rows(rows),
                extra="industry_non_energy_shares_year: 2024",
            )

    @pytest.mark.parametrize("share", [1.2, None, "abc", float("inf")])
    def test_invalid_share_raises(self, tmp_path: Path, share):
        rows = [*_complete_shares(2024), ("AT", "Oil", 2024, share)]
        with pytest.raises(ValueError, match="shares.csv"):
            self._make_processor(tmp_path, _shares_rows(rows))

    def test_missing_column_raises(self, tmp_path: Path):
        shares = _shares_rows(self._base_rows()).drop(columns="non_energy_share")
        with pytest.raises(ValueError, match="shares.csv.*non_energy_share"):
            self._make_processor(tmp_path, shares)

    def _run_with_shares_function(self, processor: Network_Processor) -> list:
        called = []

        def needs_shares(n, aggregate_per_year=True, industry_non_energy_shares=None):
            called.append(
                (n.meta["wildcards"]["planning_horizons"], industry_non_energy_shares)
            )
            return _series_result()

        def plain(n, aggregate_per_year=True):
            called.append("plain")
            return _series_result()

        processor.aggregation_level = "region"
        processor.functions_dict = {"Var Shares": "needs_shares", "Var Plain": "plain"}
        module = MagicMock(needs_shares=needs_shares, plain=plain)
        with (
            patch(
                "pypsa_validation_processing.class_definitions.importlib.import_module",
                return_value=module,
            ),
            patch.object(
                processor, "structure_pyam_from_pandas", side_effect=lambda df: df
            ),
        ):
            processor.calculate_variables_values()
        return called

    @pytest.mark.parametrize("configured", [False, True])
    def test_missing_file_skips_declaring_function(
        self, tmp_path: Path, caplog, configured: bool
    ):
        extra = (
            f"industry_non_energy_shares_path: {tmp_path / 'missing.csv'}"
            if configured
            else ""
        )
        with (
            caplog.at_level(logging.WARNING),
            patch.object(
                Network_Processor, "_selected_functions_declare", return_value=True
            ),
        ):
            processor = self._make_processor(tmp_path, extra=extra)
        assert processor.industry_non_energy_shares is None
        init_warnings = [
            r for r in caplog.records if "No industry non-energy shares" in r.message
        ]
        assert len(init_warnings) == 1

        caplog.clear()
        with caplog.at_level(logging.WARNING):
            called = self._run_with_shares_function(processor)
        assert called == ["plain"]
        assert any(
            "Var Shares" in r.message
            and "needs_shares" in r.message
            and "2030" in r.message
            for r in caplog.records
        )

    def test_no_init_warning_if_no_function_declares_shares(
        self, tmp_path: Path, caplog
    ):
        mapping = tmp_path / "mapping.yaml"
        mapping.write_text(
            "Final Energy [by Carrier]|Electricity: "
            "Final_Energy_by_Carrier__Electricity\n"
        )
        with caplog.at_level(logging.WARNING):
            processor = self._make_processor(
                tmp_path, extra=f"mapping_path: {mapping}"
            )
        assert not processor._selected_functions_declare("industry_non_energy_shares")
        assert not any(
            "No industry non-energy shares" in r.message for r in caplog.records
        )

    def test_physical_method_calls_function_without_file(self, tmp_path: Path, caplog):
        networks = [
            MockPyPSANetwork(meta={"wildcards": {"planning_horizons": 2030}}),
            MockPyPSANetwork(meta={"wildcards": {"planning_horizons": 2040}}),
        ]
        with patch.object(
            Network_Processor,
            "_has_physical_non_energy_method",
            side_effect=lambda n: n.meta["wildcards"]["planning_horizons"] == 2030,
        ):
            processor = self._make_processor(tmp_path, networks=networks)
        with caplog.at_level(logging.WARNING):
            called = self._run_with_shares_function(processor)
        assert (2030, None) in called
        assert not any(c[0] == 2040 for c in called if isinstance(c, tuple))
        skip_messages = [r.message for r in caplog.records if "Var Shares" in r.message]
        assert len(skip_messages) == 1 and "2040" in skip_messages[0]


# ---------------------------------------------------------------------------
# Tests for output names (C10)
# ---------------------------------------------------------------------------


class TestOutputNames:
    """Test output file and folder names with the aggregation level (C10.3–C10.5)."""

    @staticmethod
    def _processor(
        tmp_path: Path, mock_network_results_path: Path, **config: object
    ) -> Network_Processor:
        config = {
            "network_results_path": str(mock_network_results_path),
            "definitions_path": False,
            "country": "AT",
            "model_name": "Pypsa-AT v1.0",
            "scenario_name": "KN 2040",
            **config,
        }
        config_file = tmp_path / "config.yaml"
        config_file.write_text(yaml.safe_dump(config))
        with patch(
            "pypsa_validation_processing.class_definitions.pypsa.NetworkCollection"
        ):
            processor = Network_Processor(config_path=config_file)
        iam_df = MagicMock()
        iam_df.to_excel.side_effect = lambda path: Path(path).write_text(
            processor.aggregation_level
        )
        processor.dsd_with_values = iam_df
        return processor

    def test_default_output_directory(
        self, tmp_path: Path, mock_network_results_path: Path, monkeypatch
    ):
        """C10-AC1: without output_path and aggregation_level, the file is <cwd>/resources/PYPSA_<model>_<scenario>_country_<country>.xlsx."""
        monkeypatch.chdir(tmp_path)
        processor = self._processor(tmp_path, mock_network_results_path)
        path = processor.write_output_to_xlsx()
        assert path.resolve() == (
            tmp_path / "resources" / "PYPSA_Pypsa-AT_v1.0_KN_2040_country_AT.xlsx"
        )
        assert path.exists()

    @pytest.mark.parametrize(
        ("level", "country", "expected"),
        [
            ("country", "AT", "PYPSA_Pypsa-AT_v1.0_KN_2040_country_AT.xlsx"),
            ("country", "all", "PYPSA_Pypsa-AT_v1.0_KN_2040_country.xlsx"),
            ("region", "AT", "PYPSA_Pypsa-AT_v1.0_KN_2040_region_AT.xlsx"),
        ],
    )
    def test_file_name_contains_level(
        self,
        tmp_path: Path,
        mock_network_results_path: Path,
        level: str,
        country: str,
        expected: str,
    ):
        """C10-AC3: the file name is PYPSA_<model>_<scenario>_<level>[_<country>].xlsx."""
        processor = self._processor(
            tmp_path,
            mock_network_results_path,
            aggregation_level=level,
            country=country,
            output_path=str(tmp_path / "out"),
        )
        assert processor.write_output_to_xlsx().name == expected

    @pytest.mark.parametrize("aggregate_per_year", [True, False])
    def test_country_and_region_runs_do_not_overwrite(
        self, tmp_path: Path, mock_network_results_path: Path, aggregate_per_year: bool
    ):
        """C10-AC8: a country and a region run into one output_path leave two outputs, the first unchanged."""
        paths = []
        for level in ("country", "region"):
            processor = self._processor(
                tmp_path,
                mock_network_results_path,
                aggregation_level=level,
                aggregate_per_year=aggregate_per_year,
                output_path=str(tmp_path / "out"),
            )
            if not aggregate_per_year:
                processor.dsd_with_values = [(2030, processor.dsd_with_values)]
            paths.append(processor.write_output_to_xlsx())
        assert paths[0] != paths[1]
        first = paths[0] if aggregate_per_year else next(paths[0].iterdir())
        assert first.read_text() == "country"
