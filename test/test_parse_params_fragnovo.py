import io
from pathlib import Path

import pandas as pd
import pytest

import proteobench.io.params.fragnovo as fragnovo_params
from proteobench.modules.denovo.denovo_base import DeNovoModule

FRAGNOVO_DIR = Path(__file__).parent / "params" / "denovo" / "fragnovo"
WORKFLOW = FRAGNOVO_DIR / "fragpipe_v25_FragNovo.workflow"


def _replace_settings(content, **settings):
    lines = content.decode("utf-8").splitlines()
    for key, value in settings.items():
        key = key.replace("_", "-")
        lines = [f"fragnovo.{key}={value}" if line.startswith(f"fragnovo.{key}=") else line for line in lines]
    return "\n".join(lines).encode("utf-8")


def test_extract_params():
    expected = pd.read_csv(FRAGNOVO_DIR / "fragpipe_v25_FragNovo_extracted_params.csv", index_col=0).squeeze("columns")
    actual = pd.Series(fragnovo_params.extract_params(WORKFLOW).__dict__)
    actual = pd.read_csv(io.StringIO(actual.to_csv()), index_col=0).squeeze("columns")
    assert expected.loc[actual.index].equals(actual)


def test_extract_params_values():
    params = fragnovo_params.extract_params(io.BytesIO(WORKFLOW.read_bytes()))
    assert params.software_name == "FragPipe (FragNovo)"
    assert params.software_version == "25.0"
    assert params.checkpoint == "FragNovo 0.10.0 (DDA model, built-in weights)"
    assert params.precursor_mass_tolerance == 20
    assert params.isotope_error_range == "[0, 1]"
    # FragPipe passes MSFragger's digest length range to FragNovo (min_length/max_length).
    assert (params.min_peptide_length, params.max_peptide_length) == (7, 50)
    for field in ("n_beams", "n_peaks", "tokens", "decoding_strategy", "max_precursor_charge", "min_mz"):
        assert pd.isna(getattr(params, field))


def test_peptide_length_follows_the_msfragger_digest_range():
    lines = WORKFLOW.read_text().splitlines()
    lines = [
        {
            "msfragger.digest_min_length": "msfragger.digest_min_length=6",
            "msfragger.digest_max_length": "msfragger.digest_max_length=40",
        }.get(line.partition("=")[0], line)
        for line in lines
    ]
    params = fragnovo_params.extract_params("\n".join(lines).encode("utf-8"))
    assert (params.min_peptide_length, params.max_peptide_length) == (6, 40)


def test_peptide_length_is_missing_without_the_msfragger_range():
    lines = [line for line in WORKFLOW.read_text().splitlines() if not line.startswith("msfragger.digest_m")]
    params = fragnovo_params.extract_params("\n".join(lines).encode("utf-8"))
    assert pd.isna(params.min_peptide_length) and pd.isna(params.max_peptide_length)


@pytest.mark.parametrize(
    "settings,checkpoint",
    [
        (
            {"source_built_in": "false", "source_fine_tuning": "true", "model": "diaPASEF"},
            "FragNovo 0.10.0 (diaPASEF model, LoRA weights fine-tuned on this run's PSMs)",
        ),
        (
            {
                "source_built_in": "false",
                "source_lora_weights": "true",
                "lora_weights_path": "C\\:\\\\runs\\\\tuning\\\\lora_weights.tar",
            },
            "FragNovo 0.10.0 (DDA model, LoRA weights from an earlier fine-tuning run (lora_weights.tar))",
        ),
        (
            {"source_built_in": "false", "source_fine_tuning_only": "true"},
            "FragNovo 0.10.0 (DDA model, LoRA fine-tuning only, no prediction)",
        ),
    ],
)
def test_checkpoint_names_the_weights(settings, checkpoint):
    content = _replace_settings(WORKFLOW.read_bytes(), **settings)
    assert fragnovo_params.extract_params(content).checkpoint == checkpoint


def test_precursor_tolerance_and_isotope_range():
    content = _replace_settings(
        WORKFLOW.read_bytes(), precursor_mass_tol="12.5", isotope_error_min="-1", isotope_error_max="2"
    )
    params = fragnovo_params.extract_params(content)
    assert params.precursor_mass_tolerance == 12.5
    assert params.isotope_error_range == "[-1, 2]"


def test_version_falls_back_to_saved_with_ver():
    lines = [line for line in WORKFLOW.read_text().splitlines() if not line.startswith("# FragPipe version")]
    lines.append("workflow.saved-with-ver=25.0")
    params = fragnovo_params.extract_params("\n".join(lines).encode("utf-8"))
    assert params.software_version == "25.0"


def test_workflow_without_fragnovo_settings_names_the_missing_key():
    """A FragPipe 24 workflow has no FragNovo settings; the KeyError names the one missing."""
    with pytest.raises(KeyError, match="fragnovo"):
        fragnovo_params.extract_params(Path(__file__).parent / "params" / "fragpipe_diann.workflow")


def test_load_params_file_dispatch():
    assert DeNovoModule.EXTRACT_PARAMS_DICT["FragPipe (FragNovo)"] is fragnovo_params.extract_params
    module = object.__new__(DeNovoModule)  # skips __init__, which clones the results repositories
    with open(WORKFLOW, "rb") as f:
        # The submission tab passes the module's JSON too; the de novo module ignores it.
        params = module.load_params_file([f], "FragPipe (FragNovo)", json_file="ignored.json")
    assert params.software_name == "FragPipe (FragNovo)"
    assert params.checkpoint == "FragNovo 0.10.0 (DDA model, built-in weights)"
