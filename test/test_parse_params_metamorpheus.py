import io
from pathlib import Path

import pandas as pd
import pytest

import proteobench.io.params.metamorpheus as metamorpheus_params

TESTDATA_DIR = Path(__file__).parent / "params"

fnames = [
    [
        TESTDATA_DIR / "metamorpheus_search_task_config.toml",
        TESTDATA_DIR / "metamorpheus_version_result.txt",
    ],
    # Reverse order
    [
        TESTDATA_DIR / "metamorpheus_version_result.txt",
        TESTDATA_DIR / "metamorpheus_search_task_config.toml",
    ],
]


@pytest.mark.parametrize("file1, file2", fnames)
def test_extract_params(file1, file2):
    print(f"Testing with files: {file1}, {file2}")
    params = metamorpheus_params.extract_params(file1, file2)
    expected = pd.read_csv(TESTDATA_DIR / "metamorpheus_parameters.csv", index_col=0).squeeze("columns")
    actual = pd.Series(params.__dict__)
    actual = pd.read_csv(io.StringIO(actual.to_csv()), index_col=0).squeeze("columns")
    expected = expected.loc[actual.index]
    assert expected.equals(actual)


FIXTURE_TOML = TESTDATA_DIR / "metamorpheus_search_task_config.toml"
VERSION_FILE = TESTDATA_DIR / "metamorpheus_version_result.txt"


def _extract_with_toml_text(tmp_path, toml_text):
    toml_path = tmp_path / "SearchTask.toml"
    toml_path.write_text(toml_text, encoding="utf-8")
    return metamorpheus_params.extract_params(toml_path, VERSION_FILE)


def test_charge_range_from_deconvolution_without_provided_precursor_info(tmp_path):
    """With UseProvidedPrecursorInfo off, only deconvolution charges are searched."""
    text = FIXTURE_TOML.read_text(encoding="utf-8")
    assert "UseProvidedPrecursorInfo = true" in text
    params = _extract_with_toml_text(
        tmp_path, text.replace("UseProvidedPrecursorInfo = true", "UseProvidedPrecursorInfo = false")
    )
    assert (params.min_precursor_charge, params.max_precursor_charge) == (1, 12)


def test_charge_range_not_parsed_when_provided_precursor_info_key_missing(tmp_path):
    """MetaMorpheus defaults UseProvidedPrecursorInfo to true when the key is absent."""
    text = FIXTURE_TOML.read_text(encoding="utf-8").replace("UseProvidedPrecursorInfo = true\n", "")
    params = _extract_with_toml_text(tmp_path, text)
    assert pd.isna(params.min_precursor_charge)
    assert pd.isna(params.max_precursor_charge)
