from pathlib import Path

import pandas as pd
import yaml

import proteobench.io.params.instanovo as instanovo_params

TESTDATA_DIR = Path(__file__).parent


def test_extract_params_v1_2_2_config():
    actual = instanovo_params.extract_params(TESTDATA_DIR / "params/denovo/instanovo/config_v1_2_2.yaml")

    assert actual.software_name == "InstaNovo"
    assert actual.software_version == "1.2.2"
    assert actual.checkpoint == "instanovo-v1.2.0; instanovoplus-v1.1.0"
    assert actual.n_beams == 5
    assert actual.max_peptide_length == 40
    assert actual.max_precursor_charge == 10
    assert actual.isotope_error_range == "[0, 1]"
    assert actual.decoding_strategy == "beam search"
    assert pd.isna(actual.n_peaks)
    # `filter_precursor_ppm: 20` is the v1.2.2 spelling; the unit is kept because the key
    # names it, so the submitted value is not an ambiguous bare number.
    assert actual.precursor_mass_tolerance == "20 ppm"


def test_extract_params_legacy_flat_config():
    actual = instanovo_params.extract_params(TESTDATA_DIR / "params/denovo/instanovo/config.yaml")

    assert actual.software_name == "InstaNovo"
    assert actual.n_beams == 5
    assert actual.n_peaks == 200
    assert actual.precursor_mass_tolerance == 50
    assert actual.max_peptide_length == 50
    assert actual.max_precursor_charge == 8
    assert "M(ox)" in actual.tokens


def test_precursor_mass_tolerance_prefers_explicit_keys_over_filter_precursor_ppm():
    """A config carrying both keys reports the explicitly named one, unit-less as before."""
    assert (
        instanovo_params._extract_precursor_mass_tolerance({"precursor_mass_tol": 50, "filter_precursor_ppm": 20}) == 50
    )


def test_precursor_mass_tolerance_from_filter_precursor_ppm_carries_the_unit():
    """`filter_precursor_ppm` names its unit, so it is preserved in the value."""
    assert instanovo_params._extract_precursor_mass_tolerance({"filter_precursor_ppm": 20}) == "20 ppm"
    assert instanovo_params._extract_precursor_mass_tolerance({"filter_precursor_ppm": 12.5}) == "12.5 ppm"


def test_precursor_mass_tolerance_absent():
    """Neither key present leaves the field unset rather than guessing a unit."""
    assert instanovo_params._extract_precursor_mass_tolerance({}) is None
    assert instanovo_params._extract_precursor_mass_tolerance({"max_charge": 10}) is None


def test_extract_params_diffusion_only_is_not_reported_as_beam_search():
    """InstaNovo+ run alone is diffusion sampling, whatever `num_beams` the config carries.

    `instanovo diffusion predict --no-refinement` starts the reverse process from a uniform
    sample; no transformer beam search runs. Such a config names only the InstaNovo+
    checkpoint, which is what distinguishes it.
    """
    actual = instanovo_params.extract_params(TESTDATA_DIR / "params/denovo/instanovo/config_v1_2_2_diffusion_only.yaml")

    assert actual.decoding_strategy == "diffusion sampling"
    assert actual.checkpoint == "instanovoplus-v1.1.0"
    assert pd.isna(actual.n_beams)


def test_diffusion_is_detected_before_the_beam_branches():
    """A stray default `num_beams` must not turn a diffusion run into a beam search."""
    config = yaml.dump({"instanovo_plus_model": "instanovoplus-v1.1.0", "num_beams": 5})
    assert instanovo_params.extract_params(config).decoding_strategy == "diffusion sampling"


def test_explicit_diffusion_only_flag_is_honoured():
    """`diffusion_only: true` is respected even when a transformer checkpoint is named."""
    config = yaml.dump(
        {
            "diffusion_only": True,
            "instanovo_model": "instanovo-v1.2.0",
            "instanovo_plus_model": "instanovoplus-v1.1.0",
            "num_beams": 10,
        }
    )
    assert instanovo_params.extract_params(config).decoding_strategy == "diffusion sampling"


def test_combined_transformer_and_refinement_is_still_a_beam_search():
    """Naming both checkpoints is refinement, not diffusion-only."""
    config = yaml.dump(
        {
            "instanovo_model": "instanovo-v1.2.0",
            "instanovo_plus_model": "instanovoplus-v1.1.0",
            "refine": True,
            "num_beams": 10,
        }
    )
    actual = instanovo_params.extract_params(config)
    assert actual.decoding_strategy == "beam search"
    assert actual.checkpoint == "instanovo-v1.2.0; instanovoplus-v1.1.0"


def test_refinement_of_transformer_predictions_is_postprocessing():
    """InstaNovo+ refining the transformer's output is a step after decoding."""
    actual = instanovo_params.extract_params(TESTDATA_DIR / "params/denovo/instanovo/config_v1_2_2.yaml")

    assert actual.postprocessing_performed is True
    assert actual.postprocessing_description == (
        "InstaNovo+ (instanovoplus-v1.1.0) refinement of the InstaNovo transformer predictions"
    )


def test_diffusion_only_is_not_postprocessing():
    """InstaNovo+ run on its own is the decoder, not a step applied to another one."""
    actual = instanovo_params.extract_params(TESTDATA_DIR / "params/denovo/instanovo/config_v1_2_2_diffusion_only.yaml")

    assert actual.postprocessing_performed is False
    assert pd.isna(actual.postprocessing_description)


def test_explicit_diffusion_only_with_refine_flag_is_not_postprocessing():
    """`diffusion_only` wins even when the config also carries `refine: true` and a transformer checkpoint."""
    config = yaml.dump(
        {
            "diffusion_only": True,
            "instanovo_model": "instanovo-v1.2.0",
            "instanovo_plus_model": "instanovoplus-v1.1.0",
            "refine": True,
        }
    )
    assert instanovo_params.extract_params(config).postprocessing_performed is False


def test_unrefined_transformer_run_is_not_postprocessing():
    """A transformer run without refinement reports no postprocessing, whether or not InstaNovo+ is named."""
    for config in (
        {"instanovo_model": "instanovo-v1.2.0", "num_beams": 1},
        {"instanovo_model": "instanovo-v1.2.0", "instanovo_plus_model": "instanovoplus-v1.1.0", "refine": False},
    ):
        actual = instanovo_params.extract_params(yaml.dump(config))
        assert actual.postprocessing_performed is False
        assert pd.isna(actual.postprocessing_description)


def test_refinement_without_a_named_refiner_is_still_postprocessing():
    """`refine: true` with the default InstaNovo+ checkpoint still refines the predictions."""
    actual = instanovo_params.extract_params(yaml.dump({"instanovo_model": "instanovo-v1.2.0", "refine": True}))

    assert actual.postprocessing_performed is True
    assert actual.postprocessing_description == "InstaNovo+ refinement of the InstaNovo transformer predictions"


def test_tokens_come_from_residues_not_the_remapping():
    """`residue_remapping` keys are input spellings that get rewritten, not model tokens."""
    remapping_only = yaml.dump({"residue_remapping": {"M(ox)": "M[UNIMOD:35]", "(+42.01)": "[UNIMOD:1]"}})
    assert pd.isna(instanovo_params.extract_params(remapping_only).tokens)

    with_residues = yaml.dump(
        {
            "residues": {"G": 57.021464, "M[UNIMOD:35]": 147.0354},
            "residue_remapping": {"M(ox)": "M[UNIMOD:35]"},
        }
    )
    tokens = instanovo_params.extract_params(with_residues).tokens
    assert tokens == "G; M[UNIMOD:35]"
    assert "M(ox)" not in tokens


# The v1.3.0 ensemble as the InstaNovo docs show it: the first model plus two further seeds.
V1_3_0_ENSEMBLE = {
    "instanovo_model": "instanovo-v1.3.0",
    "ensemble_models": ["instanovo-v1.3.0-seed101", "instanovo-v1.3.0-seed103"],
    "instanovo_plus_model": "instanovoplus-v1.3.0-alpha",
    "num_beams": 10,
}


def test_an_ensemble_records_every_checkpoint():
    """An ensemble run names all its checkpoints, so it is not recorded as the first model alone."""
    actual = instanovo_params.extract_params(yaml.dump(V1_3_0_ENSEMBLE))
    assert actual.checkpoint == "instanovo-v1.3.0 + instanovo-v1.3.0-seed101 + instanovo-v1.3.0-seed103"
    assert actual.decoding_strategy == "beam search"
    assert actual.n_beams == 10


def test_a_refined_ensemble_keeps_the_refinement_after_the_ensemble():
    """The ensemble takes the base model's place, and the refinement still follows after "; "."""
    actual = instanovo_params.extract_params(yaml.dump({**V1_3_0_ENSEMBLE, "refine": True}))
    assert actual.checkpoint == (
        "instanovo-v1.3.0 + instanovo-v1.3.0-seed101 + instanovo-v1.3.0-seed103; instanovoplus-v1.3.0-alpha"
    )
    assert actual.decoding_strategy == "beam search"


def test_an_empty_ensemble_is_a_single_model():
    """`ensemble_models: []` is the default in every v1.3.0 config and means one model."""
    single = {**V1_3_0_ENSEMBLE, "ensemble_models": []}
    assert instanovo_params.extract_params(yaml.dump(single)).checkpoint == "instanovo-v1.3.0"

    refined = {**single, "refine": True}
    assert instanovo_params.extract_params(yaml.dump(refined)).checkpoint == (
        "instanovo-v1.3.0; instanovoplus-v1.3.0-alpha"
    )


def test_a_config_without_the_ensemble_key_is_unchanged():
    """Configs from before v1.3.0 carry no `ensemble_models` and parse as before."""
    config = {key: value for key, value in V1_3_0_ENSEMBLE.items() if key != "ensemble_models"}
    assert instanovo_params.extract_params(yaml.dump(config)).checkpoint == "instanovo-v1.3.0"


def test_diffusion_only_ignores_the_ensemble_default():
    """InstaNovo+ run on its own names only its checkpoint, whatever `ensemble_models` holds."""
    config = yaml.dump({"instanovo_plus_model": "instanovoplus-v1.3.0-alpha", "ensemble_models": [], "num_beams": 5})
    actual = instanovo_params.extract_params(config)
    assert actual.checkpoint == "instanovoplus-v1.3.0-alpha"
    assert actual.decoding_strategy == "diffusion sampling"
