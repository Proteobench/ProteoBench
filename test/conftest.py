"""Shared reference for local, offline quantification tests."""

from pathlib import Path

import pytest


@pytest.fixture(scope="session")
def quant_fasta_dir(tmp_path_factory):
    """Provide the existing miniature FASTA under the module's reference name."""
    directory = tmp_path_factory.mktemp("quant-references")
    source = Path(__file__).parent / "data/validation/ProteoBench_validation_reference.fasta"
    # One reference peptide per AIF fixture. Without these, both vendor files yield empty tables.
    aif = (
        ">sp|Q96S94|CCNL2_HUMAN\nAAAAAAAGAAGSAAPAAAAGAPGSGGAPSGSQGVLIGDR\n"
        ">sp|O75643|U520_HUMAN\nAIFEIVLNR\n"
        ">sp|Q86U42|PABP2_HUMAN\nAAAAAAAAAAGAAGGR\n"
    )
    (directory / "ProteoBenchFASTA_MixedSpecies_HYE.fasta").write_text(source.read_text() + "\n" + aif)
    (directory / "ProteoBenchFASTA_DDAQuantification_noecoli.fasta").write_text(
        source.read_text().split(">sp|P10005|")[0]
    )
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("PROTEOBENCH_FASTA_DIR", str(directory))
        yield directory


@pytest.fixture
def apb_store(monkeypatch, tmp_path, quant_fasta_dir):
    """Local storage and test-only destinations for the APB submission workflow."""
    import json
    from proteobench.modules.apb_submission import APB_MODULES

    import csv

    # Build a miniature matching reference for the local MaxQuant and Custom samples.
    folder = Path(__file__).parent / "data/quant/quant_lfq_ion_DDA_QExactive"
    proteins = {}
    for name in ("MaxQuant_evidence_sample.txt", "CustomFormat_DDA_quant_ions_test.txt"):
        with (folder / name).open() as stream:
            for row in csv.DictReader(stream, delimiter="\t"):
                for protein in row["Proteins"].split(";"):
                    if protein.startswith(("sp|", "tr|", "Biognosys|")):
                        proteins.setdefault(protein, set()).add(row["Sequence"])
    reference = tmp_path / "ProteoBenchFASTA_MixedSpecies_HYE.fasta"
    reference.write_text("".join(f">{key}\n{'K'.join(sorted(seq))}\n" for key, seq in proteins.items()))
    monkeypatch.setenv("PROTEOBENCH_FASTA_DIR", str(tmp_path))
    config = tmp_path / "targets.json"
    config.write_text(
        json.dumps(
            {
                module: {
                    "repository": f"proteobench-testing/test-{module}",
                    "base": "main",
                    "datasets": "https://test.example.org/data",
                }
                for module in APB_MODULES
            }
        )
    )
    monkeypatch.setenv("PROTEOBENCH_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("PROTEOBENCH_APB_TARGETS", str(config))
    monkeypatch.setenv("PROTEOBENCH_APB_TOKEN", "test-only")
    return tmp_path / "data"
