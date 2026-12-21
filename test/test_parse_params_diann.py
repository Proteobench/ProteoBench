import io
from pathlib import Path

import pandas as pd
import pytest

import proteobench.io.params.diann as diann_params

TESTDATA_DIR = Path(__file__).parent / "params"

# "DIANN_output_20240229_report.log.txt",
fnames = [
    "DIANN_output_20240229_report.log.txt",
    "DIANN_WU304578_report.log.txt",
    "Version1_9_Predicted_Library_report.log.txt",
]

fnames = [TESTDATA_DIR / f for f in fnames]


@pytest.mark.parametrize("file", fnames)
def test_read_diann_settings(file):
    expected = pd.read_csv(file.with_suffix(".csv"), index_col=0).squeeze("columns")
    actual = diann_params.extract_params(file)
    actual = pd.Series(actual.__dict__)
    actual = pd.read_csv(io.StringIO(actual.to_csv()), index_col=0).squeeze("columns")
    expected = expected.loc[actual.index]
    assert expected.equals(actual)


def test_no_digestion_enzyme():
    params = diann_params.extract_params(TESTDATA_DIR / "diann_nodigestion.txt")
    assert (
        params.enzyme == "No digestion"
    ), f"Expected 'No digestion' for empty --cut flag (no-digestion mode), got {repr(params.enzyme)}"


def test_log_without_scan_window(tmp_path):
    """DDA runs do not log a scan window; parsing must not fail on its absence (DDA modules)."""
    source = TESTDATA_DIR / "DIANN_output_20240229_report.log.txt"
    log = tmp_path / "no_scan_window.log.txt"
    log.write_text("".join(line for line in source.read_text().splitlines(True) if "Scan window" not in line))

    dda_json = Path(diann_params.__file__).parent / "json" / "Quant" / "quant_lfq_DDA_ion.json"
    params = diann_params.extract_params(log, json_file=str(dda_json))
    assert params.software_name == "DIA-NN"

    params = diann_params.extract_params(log)
    assert pd.isna(params.scan_window)


@pytest.mark.parametrize(
    "flags,expected",
    [
        ("", "RT-dependent normalization"),
        (" --no-norm", "No normalization"),
        (" --global-norm", "Global normalization"),
        (" --no-rt-norm", "No RT-dependent normalization"),
        (" --sig-norm", "RT & signal-dep. normalization"),
        (" --sig-norm --no-norm", "No normalization"),
    ],
)
def test_normalization_flags(tmp_path, flags, expected):
    """Normalization flags on the command line, alone and combined (--no-norm wins)."""
    source = (TESTDATA_DIR / "DIANN_output_20240229_report.log.txt").read_text()
    lines = source.splitlines(True)
    command = next(i for i, line in enumerate(lines) if line.startswith("diann.exe "))
    lines[command] = lines[command].rstrip("\n") + flags + "\n"
    log = tmp_path / "flags.log.txt"
    log.write_text("".join(lines))
    assert diann_params.extract_params(log).abundance_normalization_ions == expected
