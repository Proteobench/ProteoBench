"""FragPipe DIA quantification tables in the DIA ion modules.

FragPipe 25 quantifies DIA data with FragDIA and writes ``dia-quant-output/combined_precursor.tsv``,
uploaded as "FragPipe". It must parse in every DIA ion module, and IonQuant's ``combined_ion.tsv`` must
be rejected there. The DDA ion modules share the loader and keep reading ``combined_ion.tsv`` as before.
The FragDIA fixture is a trimmed copy of a real FragPipe 25.0 (FragDIA 0.13.0) search of the
ProteoBench DIA Astral data.
"""

import hashlib
import os

import numpy as np
import pandas as pd
import pytest
import toml

from proteobench.io.parsing.parse_ion import load_input_file
from proteobench.io.parsing.parse_settings import ParseSettingsBuilder
from proteobench.modules.constants import MODULE_SETTINGS_DIRS
from proteobench.modules.quant.quant_lfq_ion_DIA_Astral import DIAQuantIonModuleAstral
from proteobench.score.quantscoresHYE import QuantScoresHYE

TEST_DIR = os.path.dirname(__file__)
FRAGDIA_FIXTURE = os.path.join(
    TEST_DIR, "data", "quant", "quant_lfq_ion_DIA_Astral", "FragPipe_25_combined_precursor_sample.tsv"
)
# IonQuant's combined_ion.tsv of an AIF DIA run: the shared loader reads it, the DIA modules reject it.
IONQUANT_DIA_FIXTURE = os.path.join(TEST_DIR, "data", "quant", "quant_lfq_ion_DIA_AIF", "Fragpipe_combined_ion.tsv")
IONQUANT_DDA_FIXTURE = os.path.join(
    TEST_DIR, "data", "quant", "quant_lfq_ion_DDA_QExactive", "FragPipe_MSFragger_combined_ion.tsv"
)

DIA_ION_MODULES = (
    "quant_lfq_DIA_ion_AIF",
    "quant_lfq_DIA_ion_Astral",
    "quant_lfq_DIA_ion_diaPASEF",
    "quant_lfq_DIA_ion_ZenoTOF",
    "quant_lfq_DIA_ion_lowinput",
    "quant_lfq_DIA_ion_Astral_lowinput",
    "quant_lfq_DIA_ion_timsTOF_lowinput",
    "quant_lfq_DIA_ion_plasma",
)
# timsTOF modules: FragPipe can hand diaTracer-converted runs (<run>_diatracer.mzML) to the quantifier.
DIATRACER_MODULES = ("quant_lfq_DIA_ion_diaPASEF", "quant_lfq_DIA_ion_timsTOF_lowinput", "quant_lfq_DIA_ion_plasma")

USER_INPUT = {
    "software_name": "FragPipe",
    "software_version": "25.0",
    "search_engine_version": "0.13.0",
    "search_engine": "FragDIA",
    "ident_fdr_peptide": 0.01,
    "ident_fdr_psm": 0.01,
    "ident_fdr_protein": 0.01,
    "enable_match_between_runs": 0,
    "enzyme": "Trypsin",
    "allowed_miscleavages": 1,
    "min_peptide_length": 7,
    "max_peptide_length": 50,
    "precursor_mass_tolerance": None,
    "fragment_mass_tolerance": None,
}


def _parser(module_id, input_format="FragPipe"):
    return ParseSettingsBuilder(parse_settings_dir=MODULE_SETTINGS_DIRS[module_id], module_id=module_id).build_parser(
        input_format
    )


def _module_runs(module_id, toml_name="parse_settings_fragpipe_DIA.toml", suffix=" Intensity"):
    """Run names of a module per condition, read from its TOML condition_mapper."""
    mapper = toml.load(os.path.join(MODULE_SETTINGS_DIRS[module_id], toml_name))["condition_mapper"]
    runs = {"A": [], "B": []}
    for key, condition in mapper.items():
        runs[condition].append(key[: -len(suffix)] if suffix and key.endswith(suffix) else key)
    return runs


def _fixture_runs(df):
    """Run names of a FragPipe fixture per condition, read from its '<run> Intensity' columns."""
    runs = [c[: -len(" Intensity")] for c in df.columns if c.endswith(" Intensity")]
    return {"A": [r for r in runs if "Condition_A" in r], "B": [r for r in runs if "Condition_B" in r]}


def _retarget_runs(df, target_runs, run_suffix=""):
    """Rename the per-run column blocks of a FragPipe table to another module's run names.

    Runs are matched by condition and reused cyclically when the module has more runs than the table.
    """
    source_runs = _fixture_runs(df)
    all_sources = source_runs["A"] + source_runs["B"]
    per_run = {c for c in df.columns for r in all_sources if c.startswith(r + " ")}
    fields = sorted({c[len(r) + 1 :] for c in per_run for r in all_sources if c.startswith(r + " ")})
    out = df[[c for c in df.columns if c not in per_run]].copy()
    blocks = {}
    for condition, targets in target_runs.items():
        sources = source_runs[condition]
        for i, target in enumerate(targets):
            source = sources[i % len(sources)]
            for field in fields:
                if f"{source} {field}" in df.columns:
                    blocks[f"{target}{run_suffix} {field}"] = df[f"{source} {field}"].to_numpy()
    return pd.concat([out, pd.DataFrame(blocks, index=df.index)], axis=1)


def _legacy_load_fragpipe(path):
    """The FragPipe loader before FragDIA support, kept here as the regression reference."""
    df = pd.read_csv(path, low_memory=False, sep="\t")
    df["Protein"] = df["Protein"] + "," + df["Mapped Proteins"].fillna("")
    return df


def _assert_parsed(standard, replicate_to_raw, parser):
    assert not standard.empty
    assert set(standard["Raw file"]) == set(parser.condition_mapper)
    assert standard["replicate"].notna().all()
    assert standard["Intensity"].notna().all() and (standard["Intensity"] > 0).all()
    assert standard["precursor ion"].notna().all()
    assert sorted(replicate_to_raw) == ["A", "B"]


def _precursor_ions(module_id, sequences, input_format="FragPipe", column="Modified Sequence"):
    """Precursor ions (charge 2) that a module's TOML gives for modified sequences as a tool writes them."""
    df = pd.DataFrame({column: sequences, "Charge": [2] * len(sequences)})
    return _parser(module_id, input_format).modification_parser.convert_to_proforma(df, "ion")["precursor ion"].tolist()


class TestModificationParsing:
    """The DIA FragPipe TOMLs read FragDIA's modifications; the loader leaves them as FragDIA writes them."""

    @pytest.mark.parametrize("module_id", DIA_ION_MODULES)
    def test_same_names_as_diann(self, module_id):
        """FragDIA and DIA-NN write the same UniMod tags, so the TOMLs name them alike.

        The patterns differ only in that the FragPipe one also reads FragDIA's ``[+mass]`` tags.
        """
        settings = {
            name: toml.load(os.path.join(MODULE_SETTINGS_DIRS[module_id], name))["modifications_parser"]
            for name in ("parse_settings_fragpipe_DIA.toml", "parse_settings_diann.toml")
        }
        fragpipe, diann = settings.values()
        assert fragpipe.pop("parse_column") == "Modified Sequence"
        diann.pop("parse_column")
        assert fragpipe.pop("pattern") == diann.pop("pattern") + r"|(?<=\[)[^\[\]]+(?=\])"
        assert fragpipe == diann

    @pytest.mark.parametrize("module_id", DIA_ION_MODULES)
    @pytest.mark.parametrize(
        "fragdia,precursor_ion",
        [
            # FragDIA writes a modification without a UniMod accession (a custom variable modification)
            # as its mass in brackets, on a residue or the N-terminus.
            ("AADS[+100.0000]PSMASNIDEK", "AADS[+100.0000]PSMASNIDEK/2"),
            ("n[+100.0000]AADSPSMASNIDEK", "[+100.0000]-AADSPSMASNIDEK/2"),
            ("AADSPSMASNIDEK[+100.0000]", "AADSPSMASNIDEK[+100.0000]/2"),
            ("n(UniMod:1)AADS[+100.0000]PSM(UniMod:35)ASNIDEK", "[Acetyl]-AADS[+100.0000]PSM[Oxidation]ASNIDEK/2"),
        ],
    )
    def test_mass_tags_are_kept(self, module_id, fragdia, precursor_ion):
        assert _precursor_ions(module_id, [fragdia]) == [precursor_ion]

    @pytest.mark.parametrize("module_id", DIA_ION_MODULES)
    def test_modified_and_unmodified_precursors_stay_apart(self, module_id):
        forms = [
            "AADSPSMASNIDEK",
            "AADS[+100.0000]PSMASNIDEK",
            "n[+100.0000]AADSPSMASNIDEK",
            "AADS(UniMod:21)PSMASNIDEK",
        ]
        assert len(set(_precursor_ions(module_id, forms))) == len(forms)

    @pytest.mark.parametrize("module_id", DIA_ION_MODULES)
    @pytest.mark.parametrize(
        "fragdia,precursor_ion",
        [
            # Sequences as FragPipe 25 (FragDIA) writes them in combined_precursor.tsv.
            ("AAADTLQGPM(UniMod:35)QAAYR", "AAADTLQGPM[Oxidation]QAAYR/2"),
            ("AAAGEFADDPC(UniMod:4)SSVK", "AAAGEFADDPC[Carbamidomethyl]SSVK/2"),
            ("C(UniMod:4)AAAAAQAPR", "C[Carbamidomethyl]AAAAAQAPR/2"),
            ("n(UniMod:1)AAAAAAGAGPEM(UniMod:35)VR", "[Acetyl]-AAAAAAGAGPEM[Oxidation]VR/2"),
            # Earlier FragDIA builds wrote the N-terminal acetyl without the "n".
            ("(UniMod:1)AAAAGGPC(UniMod:4)VR", "[Acetyl]-AAAAGGPC[Carbamidomethyl]VR/2"),
            ("AAALEAM(UniMod:35)", "AAALEAM[Oxidation]/2"),
            ("PEPTIDEK", "PEPTIDEK/2"),
        ],
    )
    def test_unimod_tags_are_named(self, module_id, fragdia, precursor_ion):
        assert _precursor_ions(module_id, [fragdia]) == [precursor_ion]

    @pytest.mark.parametrize("module_id", DIA_ION_MODULES)
    @pytest.mark.parametrize(
        "fragdia,diann,precursor_ion",
        [
            (
                "n(UniMod:1)AAAAGGPC(UniMod:4)VR",
                "(UniMod:1)AAAAGGPC(UniMod:4)VR",
                "[Acetyl]-AAAAGGPC[Carbamidomethyl]VR/2",
            ),
            ("AAAM(UniMod:35)ANNLQK", "AAAM(UniMod:35)ANNLQK", "AAAM[Oxidation]ANNLQK/2"),
            # Modifications without a name in the TOMLs are kept as the tag, as for DIA-NN.
            ("PEPS(UniMod:21)K", "PEPS(UniMod:21)K", "PEPS[(unimod:21)]K/2"),
            ("Q(UniMod:28)TAPEK", "Q(UniMod:28)TAPEK", "Q[(unimod:28)]TAPEK/2"),
            ("n(UniMod:28)QTAPEK", "(UniMod:28)QTAPEK", "[(unimod:28)]-QTAPEK/2"),
        ],
    )
    def test_same_precursor_ion_as_diann(self, module_id, fragdia, diann, precursor_ion):
        """A FragDIA precursor and the same DIA-NN precursor give the same precursor ion in a module."""
        assert _precursor_ions(module_id, [fragdia]) == [precursor_ion]
        assert _precursor_ions(module_id, [diann], input_format="DIA-NN", column="Sequence") == [precursor_ion]

    @pytest.mark.parametrize(
        "fragdia,ionquant,proforma",
        [
            # Pairs observed for the same precursor in FragPipe 25 DIA (FragDIA) and DDA (IonQuant) output.
            (
                "n(UniMod:1)AAAAAAGAGPEM(UniMod:35)VR",
                "n[42.0106]AAAAAAGAGPEM[15.9949]VR",
                "[Acetyl]-AAAAAAGAGPEM[Oxidation]VR",
            ),
            (
                "n(UniMod:1)AAAAGGPC(UniMod:4)VR",
                "n[42.0106]AAAAGGPC[57.0215]VR",
                "[Acetyl]-AAAAGGPC[Carbamidomethyl]VR",
            ),
            ("AAAGEFADDPC(UniMod:4)SSVK", "AAAGEFADDPC[57.0215]SSVK", "AAAGEFADDPC[Carbamidomethyl]SSVK"),
            ("AAAM(UniMod:35)ANNLQK", "AAAM[15.9949]ANNLQK", "AAAM[Oxidation]ANNLQK"),
        ],
    )
    def test_same_proforma_as_ionquant_dda_path(self, fragdia, ionquant, proforma):
        """Named modifications give the same ProForma in FragPipe DIA (FragDIA) and DDA (IonQuant) results."""
        dia = _precursor_ions("quant_lfq_DIA_ion_Astral", [fragdia])
        dda = _precursor_ions("quant_lfq_DDA_ion_QExactive", [ionquant])
        assert dia == dda == [f"{proforma}/2"]


class TestFragDIALoading:
    def test_loaded_as_written(self):
        """Only Protein changes (Mapped Proteins appended); modifications and missing intensities stay as written."""
        raw = pd.read_csv(FRAGDIA_FIXTURE, sep="\t", low_memory=False)
        loaded = load_input_file(FRAGDIA_FIXTURE, "FragPipe")
        assert "Global Precursor Q Value" in loaded.columns
        assert raw["Modified Sequence"].str.contains("(UniMod:", regex=False).any()
        intensity_columns = [c for c in raw.columns if c.endswith(" Intensity")]
        assert raw[intensity_columns].isna().sum().sum() > 0
        pd.testing.assert_frame_equal(loaded.drop(columns="Protein"), raw.drop(columns="Protein"))
        assert loaded["Protein"].tolist() == (raw["Protein"] + "," + raw["Mapped Proteins"].fillna("")).tolist()

    def test_unknown_unimod_reaches_the_precursor_ion(self, tmp_path):
        raw = pd.read_csv(FRAGDIA_FIXTURE, sep="\t", low_memory=False)
        human = raw.index[raw["Protein"].str.endswith("_HUMAN") & raw["Mapped Proteins"].isna()]
        row = next(i for i in human if "S" in raw.at[i, "Modified Sequence"])
        sequence = raw.at[row, "Modified Sequence"]
        site = sequence.index("S") + 1
        raw.at[row, "Modified Sequence"] = sequence[:site] + "(UniMod:21)" + sequence[site:]
        path = tmp_path / "combined_precursor.tsv"
        raw.to_csv(path, sep="\t", index=False)

        standard, _ = _parser("quant_lfq_DIA_ion_Astral").convert_to_standard_format(
            load_input_file(str(path), "FragPipe")
        )
        # Kept as the tag, as for DIA-NN results.
        phospho = [p for p in standard["precursor ion"].unique() if "[(unimod:21)]" in p]
        assert len(phospho) == 1
        assert phospho[0].endswith(f"/{raw.at[row, 'Charge']}")


class TestFragDIAAstral:
    MODULE_ID = "quant_lfq_DIA_ion_Astral"

    def test_standard_format(self):
        parser = _parser(self.MODULE_ID)
        standard, replicate_to_raw = parser.convert_to_standard_format(load_input_file(FRAGDIA_FIXTURE, "FragPipe"))
        _assert_parsed(standard, replicate_to_raw, parser)
        assert not standard["Proteins"].str.contains("Cont_").any()
        precursors = standard["precursor ion"].unique()
        assert any(p.startswith("[Acetyl]-") for p in precursors)
        assert any("C[Carbamidomethyl]" in p for p in precursors)
        assert any("M[Oxidation]" in p for p in precursors)
        assert not any("UNIMOD" in p.upper() for p in precursors)
        # 1230 precursors - 40 with a contaminant - 30 from more than one species.
        assert len(precursors) == 1160

    def test_scores_all_species(self):
        parser = _parser(self.MODULE_ID)
        standard, replicate_to_raw = parser.convert_to_standard_format(load_input_file(FRAGDIA_FIXTURE, "FragPipe"))
        scores = QuantScoresHYE("precursor ion", parser.species_expected_ratio(), parser.species_dict())
        intermediate = scores.generate_intermediate(standard, replicate_to_raw)
        counts = intermediate["species"].value_counts()
        assert {"HUMAN", "YEAST", "ECOLI"} <= set(counts.index)
        assert (counts[["HUMAN", "YEAST", "ECOLI"]] > 100).all()
        # The yeast and E. coli ratios come out on the expected side of the human ones.
        medians = intermediate.groupby("species")["log2_A_vs_B"].median()
        assert medians["ECOLI"] < medians["HUMAN"] < medians["YEAST"]

    def test_module_benchmarking(self, monkeypatch):
        monkeypatch.setattr("proteobench.github.gh.GithubProteobotRepo.clone_repo", lambda *a, **k: None)
        monkeypatch.setattr(
            "proteobench.github.gh.GithubProteobotRepo.read_results_json_repo", lambda *a, **k: pd.DataFrame()
        )
        intermediate, all_datapoints, input_df = DIAQuantIonModuleAstral("").benchmarking(
            FRAGDIA_FIXTURE, "FragPipe", dict(USER_INPUT), None
        )
        results = all_datapoints["results"].iloc[-1]
        assert sorted(results) == [1, 2, 3, 4, 5, 6]
        assert results[1]["nr_feature"] == 1160
        assert results[3]["nr_feature"] > 0
        assert np.isfinite(results[3]["median_abs_epsilon_global"])
        assert np.isfinite(results[3]["median_abs_epsilon_eq_species"])


class TestEveryDIAModule:
    @pytest.mark.parametrize("module_id", DIA_ION_MODULES)
    def test_fragdia_combined_precursor(self, module_id, tmp_path):
        table = _retarget_runs(pd.read_csv(FRAGDIA_FIXTURE, sep="\t", low_memory=False), _module_runs(module_id))
        path = tmp_path / "combined_precursor.tsv"
        table.to_csv(path, sep="\t", index=False)
        parser = _parser(module_id)
        standard, replicate_to_raw = parser.convert_to_standard_format(load_input_file(str(path), "FragPipe"))
        _assert_parsed(standard, replicate_to_raw, parser)
        scores = QuantScoresHYE("precursor ion", parser.species_expected_ratio(), parser.species_dict())
        assert not scores.generate_intermediate(standard, replicate_to_raw).empty

    @pytest.mark.parametrize("module_id", DIA_ION_MODULES)
    def test_ionquant_combined_ion_is_rejected(self, module_id, tmp_path):
        """The DIA modules read only FragDIA's combined_precursor.tsv, even when the run names match."""
        table = _retarget_runs(pd.read_csv(IONQUANT_DIA_FIXTURE, sep="\t", low_memory=False), _module_runs(module_id))
        path = tmp_path / "combined_ion.tsv"
        table.to_csv(path, sep="\t", index=False)
        loaded = load_input_file(str(path), "FragPipe")
        with pytest.raises(ValueError, match="Global Precursor Q Value"):
            _parser(module_id).convert_to_standard_format(loaded)

    @pytest.mark.parametrize(
        "module_id,fixture",
        [(module_id, FRAGDIA_FIXTURE) for module_id in DIA_ION_MODULES]
        + [("quant_lfq_DDA_ion_QExactive", IONQUANT_DDA_FIXTURE)],
    )
    def test_pyro_glu_precursors_end_to_end(self, module_id, fixture, tmp_path):
        """Pyro-Glu reaches the precursor ion unnamed: as its UniMod tag in FragDIA (DIA) files, as for DIA-NN, and
        as IonQuant's four-decimal delta mass in DDA files (the DDA FragPipe TOML keys have six decimals)."""
        raw = pd.read_csv(fixture, sep="\t", low_memory=False)
        source = raw[
            ~raw["Modified Sequence"].str.contains(r"[\[(]")
            & raw["Protein"].str.endswith("_HUMAN")
            & raw["Mapped Proteins"].isna()
        ].iloc[0]
        fragdia = fixture == FRAGDIA_FIXTURE
        tags = (
            (("n(UniMod:28)", "Q"), ("n(UniMod:27)", "E")) if fragdia else (("n[-17.0265]", "Q"), ("n[-18.0106]", "E"))
        )
        rows = []
        for tag, residue in tags:
            row = source.copy()
            row["Peptide Sequence"] = residue + source["Peptide Sequence"][1:]
            row["Modified Sequence"] = tag + row["Peptide Sequence"]
            rows.append(row)
        table = pd.concat([raw, pd.DataFrame(rows)], ignore_index=True)
        if fragdia:
            table = _retarget_runs(table, _module_runs(module_id))
        path = tmp_path / ("combined_precursor.tsv" if fragdia else "combined_ion.tsv")
        table.to_csv(path, sep="\t", index=False)
        standard, _ = _parser(module_id).convert_to_standard_format(load_input_file(str(path), "FragPipe"))
        precursors = set(standard["precursor ion"])
        rest, charge = source["Peptide Sequence"][1:], source["Charge"]
        gln, glu = ("(unimod:28)", "(unimod:27)") if fragdia else ("-17.0265", "-18.0106")
        assert f"[{gln}]-Q{rest}/{charge}" in precursors
        assert f"[{glu}]-E{rest}/{charge}" in precursors
        assert not any("pyro" in precursor for precursor in precursors)

    @pytest.mark.parametrize("module_id", DIATRACER_MODULES)
    def test_fragdia_diatracer_run_names(self, module_id, tmp_path):
        table = _retarget_runs(
            pd.read_csv(FRAGDIA_FIXTURE, sep="\t", low_memory=False), _module_runs(module_id), run_suffix="_diatracer"
        )
        path = tmp_path / "combined_precursor.tsv"
        table.to_csv(path, sep="\t", index=False)
        parser = _parser(module_id)
        standard, replicate_to_raw = parser.convert_to_standard_format(load_input_file(str(path), "FragPipe"))
        _assert_parsed(standard, replicate_to_raw, parser)


class TestDiannDiaTracerRunNames:
    """FragPipe (DIA-NN quant) on diaPASEF data: DIA-NN reports the diaTracer mzML as the run."""

    @pytest.mark.parametrize("module_id", ["quant_lfq_DIA_ion_diaPASEF", "quant_lfq_DIA_ion_timsTOF_lowinput"])
    @pytest.mark.parametrize("suffix", ["_diatracer", "_diatracer_uncalibrated", "_diatracer.mzML", ""])
    def test_diatracer_runs_are_matched(self, module_id, suffix):
        df = load_input_file(
            os.path.join(TEST_DIR, "data", "quant", "quant_lfq_ion_DIA_AIF", "MSFraggerDIA_sample_test.tsv"),
            "FragPipe (DIA-NN quant)",
        )
        targets = _module_runs(module_id, toml_name="parse_settings_diann.toml", suffix="")
        sources = {"A": sorted(r for r in df["Run"].unique() if "Condition_A" in r)}
        sources["B"] = sorted(r for r in df["Run"].unique() if "Condition_B" in r)
        rename = {}
        for condition in ("A", "B"):
            for source, target in zip(sources[condition], targets[condition]):
                rename[source] = target + suffix
        df = df[df["Run"].isin(rename)].copy()
        df["Run"] = df["Run"].map(rename)
        parser = _parser(module_id, "FragPipe (DIA-NN quant)")
        standard, _ = parser.convert_to_standard_format(df)
        assert standard["replicate"].notna().all()
        assert set(standard["Raw file"]) == {r[: -len(suffix)] if suffix else r for r in rename.values()}


class TestIonQuantRegression:
    """IonQuant's combined_ion.tsv loads as before, and parses as before in the DDA QExactive module."""

    @pytest.mark.parametrize("module_id", ["quant_lfq_DDA_ion_QExactive", "quant_lfq_DDA_ion_Astral"])
    def test_dda_ion_modules_do_not_require_the_fragdia_column(self, module_id):
        """Only the DIA FragPipe TOMLs require Global Precursor Q Value; DDA keeps reading combined_ion.tsv."""
        assert "Global Precursor Q Value" not in _parser(module_id).mapper

    @pytest.mark.parametrize("path", [IONQUANT_DIA_FIXTURE, IONQUANT_DDA_FIXTURE])
    def test_loader_output_unchanged(self, path):
        pd.testing.assert_frame_equal(load_input_file(path, "FragPipe"), _legacy_load_fragpipe(path))

    @pytest.mark.parametrize(
        "module_id,path,n_rows,n_precursors,digest",
        [
            (
                "quant_lfq_DDA_ion_QExactive",
                IONQUANT_DDA_FIXTURE,
                1570,
                415,
                "1f08edb150ed150eabb76119125589c73d594e9a",
            ),
        ],
    )
    def test_standard_format_unchanged(self, module_id, path, n_rows, n_precursors, digest):
        standard, _ = _parser(module_id).convert_to_standard_format(load_input_file(path, "FragPipe"))
        assert len(standard) == n_rows
        assert standard["precursor ion"].nunique() == n_precursors
        # The digests are of the output before FragDIA support. A fixed line terminator keeps them the
        # same on every OS (to_csv defaults to os.linesep).
        key = (
            standard[["precursor ion", "Raw file", "Intensity", "Proteins"]]
            .sort_values(["precursor ion", "Raw file", "Intensity", "Proteins"])
            .to_csv(index=False, lineterminator="\n")
        )
        assert hashlib.sha1(key.encode()).hexdigest() == digest


def _add_decoys(df, n=40, flag_column=True):
    """Insert a pseudo-reversed decoy after each of the first ``n`` unmodified single-protein rows.

    The decoys are written the way FragDIA reports them with ``fragdia.report-decoys=true``: protein
    ``rev_<target protein>`` (keeping the species suffix), empty Prev AA/Next AA/Start/End, and an
    ``Is Decoy`` column (``true``/``false``) after ``Mapped Proteins``. Without ``flag_column`` they look
    like decoys in IonQuant's ``combined_ion.tsv`` when Philosopher reports decoys.
    """
    source = df[~df["Modified Sequence"].str.contains(r"[\[(]") & df["Mapped Proteins"].isna()].head(n)
    decoys = source.copy()
    decoys["Peptide Sequence"] = decoys["Peptide Sequence"].map(lambda seq: seq[-2::-1] + seq[-1])
    decoys["Modified Sequence"] = decoys["Peptide Sequence"]
    decoys["Protein"] = "rev_" + decoys["Protein"]
    decoys[["Prev AA", "Next AA", "Start", "End"]] = np.nan
    # Each decoy goes right after its target, so the targets keep their order.
    table = pd.concat([df.assign(_order=np.arange(len(df))), decoys.assign(_order=source.index + 0.5)])
    table = table.sort_values("_order", kind="mergesort").drop(columns="_order")
    if flag_column:
        flags = np.where(table["Protein"].str.startswith("rev_"), "true", "false")
        table.insert(table.columns.get_loc("Mapped Proteins") + 1, "Is Decoy", flags)
    return table, len(decoys)


class TestDecoyRemoval:
    """Decoy rows never reach scoring: their proteins carry the species suffix of their target."""

    def test_fragdia_decoys_are_removed(self, tmp_path):
        table, n_decoys = _add_decoys(pd.read_csv(FRAGDIA_FIXTURE, sep="\t", low_memory=False))
        path = tmp_path / "combined_precursor.tsv"
        table.to_csv(path, sep="\t", index=False)
        raw = pd.read_csv(path, sep="\t", low_memory=False)
        assert raw["Is Decoy"].dtype == bool and raw["Is Decoy"].sum() == n_decoys == 40
        loaded = load_input_file(str(path), "FragPipe")
        assert not loaded["Is Decoy"].any()
        # Start and End become float because the decoys leave them empty.
        pd.testing.assert_frame_equal(
            loaded.drop(columns="Is Decoy"), load_input_file(FRAGDIA_FIXTURE, "FragPipe"), check_dtype=False
        )

    def test_fragdia_decoys_do_not_reach_scoring(self, tmp_path, monkeypatch):
        table, _ = _add_decoys(pd.read_csv(FRAGDIA_FIXTURE, sep="\t", low_memory=False))
        path = tmp_path / "combined_precursor.tsv"
        table.to_csv(path, sep="\t", index=False)
        parser = _parser("quant_lfq_DIA_ion_Astral")
        scores = QuantScoresHYE("precursor ion", parser.species_expected_ratio(), parser.species_dict())

        standard, replicate_to_raw = parser.convert_to_standard_format(load_input_file(str(path), "FragPipe"))
        reference, _ = parser.convert_to_standard_format(load_input_file(FRAGDIA_FIXTURE, "FragPipe"))
        assert not standard["Proteins"].str.startswith("rev_").any()
        assert standard["precursor ion"].nunique() == 1160
        pd.testing.assert_frame_equal(
            scores.generate_intermediate(standard, replicate_to_raw),
            scores.generate_intermediate(reference, replicate_to_raw),
        )

        # Without the decoy filter the decoys would be scored under their target's species.
        monkeypatch.setattr(
            "proteobench.io.parsing.parse_ion._fragpipe_decoy_mask", lambda df: pd.Series(False, index=df.index)
        )
        unfiltered, _ = parser.convert_to_standard_format(load_input_file(str(path), "FragPipe"))
        leaked = unfiltered[unfiltered["Proteins"].str.startswith("rev_")]
        assert not leaked.empty
        assert leaked[["HUMAN", "YEAST", "ECOLI"]].any(axis=1).all()

    @pytest.mark.parametrize("fixture", [IONQUANT_DIA_FIXTURE, IONQUANT_DDA_FIXTURE])
    def test_ionquant_decoys_are_removed(self, fixture, tmp_path):
        """combined_ion.tsv holds decoys only with phi-report.print-decoys=true; they are dropped too."""
        table, n_decoys = _add_decoys(pd.read_csv(fixture, sep="\t", low_memory=False), flag_column=False)
        assert n_decoys > 0
        path = tmp_path / "combined_ion.tsv"
        table.to_csv(path, sep="\t", index=False)
        pd.testing.assert_frame_equal(
            load_input_file(str(path), "FragPipe"), _legacy_load_fragpipe(fixture), check_dtype=False
        )

    @pytest.mark.parametrize("fixture", [FRAGDIA_FIXTURE, IONQUANT_DIA_FIXTURE, IONQUANT_DDA_FIXTURE])
    def test_tables_without_decoys_keep_every_row(self, fixture):
        loaded = load_input_file(fixture, "FragPipe")
        assert len(loaded) == len(pd.read_csv(fixture, sep="\t", low_memory=False))
        assert loaded.index.equals(pd.RangeIndex(len(loaded)))
