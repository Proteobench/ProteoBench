import io
import json
from pathlib import Path

import pandas as pd
import pytest

import proteobench.io.params.mumdia as mumdia_params

TESTDATA_DIR = Path(__file__).parent / "params"
MANIFEST = TESTDATA_DIR / "mumdia_experiment_manifest.json"


def test_read_mumdia_manifest():
    expected = pd.read_csv(MANIFEST.with_suffix(".csv"), index_col=0).squeeze("columns")
    actual = pd.Series(mumdia_params.extract_params(MANIFEST).__dict__)
    actual = pd.read_csv(io.StringIO(actual.to_csv()), index_col=0).squeeze("columns")
    expected = expected.loc[actual.index]
    print(pd.concat([expected, actual], axis=1))
    assert expected.equals(actual)


def test_read_mumdia_manifest_from_upload():
    """The web interface hands over a file object, not a path."""
    params = mumdia_params.extract_params(io.BytesIO(MANIFEST.read_bytes()))
    assert params.software_name == "MuMDIA"
    assert params.software_version == "0.17.0"


def test_fasta_search_reports_digest_settings(tmp_path):
    """A search that digests a FASTA knows its library settings; an imported library does not."""
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    assert pd.isna(mumdia_params.extract_params(MANIFEST).enzyme)

    manifest["model_identities"]["fragment_predictor"] = "ms2pip-HCDch2"
    config = json.loads(manifest["config_json"])
    config["digest"].update(enzyme="trypsin_p", missed_cleavages=1, min_len=7, max_len=30)
    config["peptidoforms"]["variable_mods"] = [
        {"residue": "M", "name": "Oxidation"},
        {"residue": "*", "name": "Acetyl", "position": "protein_n_term"},
    ]
    manifest["config_json"] = json.dumps(config)
    path = tmp_path / "experiment_manifest.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")

    params = mumdia_params.extract_params(path)
    assert params.enzyme == "Trypsin/P"
    assert params.allowed_miscleavages == 1
    assert (params.min_peptide_length, params.max_peptide_length) == (7, 30)
    assert params.fixed_mods == "C[Carbamidomethyl]"
    assert params.variable_mods == "M[Oxidation], Protein N-term[Acetyl]"
    assert (params.min_precursor_charge, params.max_precursor_charge) == (2, 3)


def test_other_json_is_refused(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"extract": {"gate_min_score": 0.6}}), encoding="utf-8")
    with pytest.raises(ValueError, match="Not a MuMDIA manifest"):
        mumdia_params.extract_params(path)
