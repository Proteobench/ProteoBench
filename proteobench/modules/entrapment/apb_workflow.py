"""Score one Astral entrapment export and select its historical q-value source."""

from pathlib import Path

import numpy as np
import pandas as pd
from apb2.api import ParseRuleCompiler
from apb_fasta.api import FastaAnnotator
from apb_proteobench.api import EntrapmentAnalysisResult, EntrapmentAnalyzer, load_packaged_entrapment_module

from proteobench.io.parsing.apb_settings import ENTRAPMENT_CURVES, ENTRAPMENT_MODULE
from proteobench.modules.quant.apb_workflow import module_fasta, scored_point


def analyze_entrapment_upload(source: Path, tool: str, user_input: dict, parameters: tuple[Path, ...] = ()):
    """
    Score one entrapment upload and project a single anonymous result.

    Parameters
    ----------
    source : Path
        Original result table.
    tool : str
        Selected upload format.
    user_input : dict
        Reviewed metadata.
    parameters : tuple of Path, optional
        Vendor parameters in input order.

    Returns
    -------
    tuple
        Intermediate table, provisional point and scored APB analysis.
    """
    if tool not in ENTRAPMENT_CURVES:
        raise ValueError(f"Unsupported entrapment format: {tool}")
    if tool == "Custom" and parameters:
        raise ValueError("Custom entrapment takes no search parameters.")
    settings = load_packaged_entrapment_module("entrapment_dia_astral")
    if parameters or tool == "Custom":
        compiler = ParseRuleCompiler.detect(
            source,
            parameters or None,
            software="pb_custom_entrapment" if tool == "Custom" else tool,
            requested_levels=(settings.level,),
        )
    else:
        compiler = ParseRuleCompiler.from_software(source, tool, requested_levels=(settings.level,))
    parsed = compiler.compile().parse()
    fasta = FastaAnnotator.read([module_fasta(ENTRAPMENT_MODULE)])
    result = EntrapmentAnalyzer(settings, fasta).analyze(parsed)
    curve = ENTRAPMENT_CURVES[tool]
    if curve not in result.scores:
        raise ValueError(f"{tool} entrapment requires {curve}. Check the exported columns.")
    intermediate = _intermediate(result, tool)
    metrics = result.scores[curve].model_dump()
    point = scored_point(parsed, intermediate, {**metrics, "results": metrics}, tool, user_input)
    point = point.drop(["submitter_id", "submitter_name", "submitter_provider"])
    return intermediate, point, result


def _intermediate(result: EntrapmentAnalysisResult, tool: str) -> pd.DataFrame:
    """
    Align run and PEP evidence by precursor key after APB removes unknown peptides.

    Parameters
    ----------
    result : EntrapmentAnalysisResult
        Scored precursors and original evidence.
    tool : str
        Selected software.

    Returns
    -------
    pandas.DataFrame
        Nine-column intermediate with tied q-values sharing the minimum rank.
    """
    table = result.precursors.to_pandas()
    q = table[ENTRAPMENT_CURVES[tool]]
    frame = pd.DataFrame(
        {
            "Raw file": "",
            "Peptide": table.peptide,
            "Sequence": table.sequence,
            "Charge": table.charge,
            "Q-Value": q,
            "Score": q.rank(method="min").astype(int),
            "PEP": np.nan,
            "Target or Entrapment": table.label,
            "peptide_pair_index": table.pair,
        }
    )
    if tool != "Custom":
        level = result.parsed.levels[result.configuration.level]
        ion_ids = pd.Index(level.var.frame["ProForma_ion"].to_list())
        positions = ion_ids.get_indexer(table["ProForma_ion"])
        if (positions < 0).any():
            raise ValueError("Missing precursor evidence for labelled ions.")
        # For run-level q-values retain the winning run. Library q-values are
        # constant across runs, so choose the smallest available PEP.
        q_layer = {"AlphaDIA": ("precursor_qval", "qval"), "DIA-NN": ("Q_Value",), "Spectronaut": ("EG_Qvalue",)}[tool]
        key = next((k for k in q_layer if k in level.layers), level.primary_layer_name)
        evidence = level.layers[key].wide().to_numpy()[positions]
        pep_key = next((k for k in ("PEP", "pep", "precursor_pep", "EG_PEP") if k in level.layers), None)
        pep = level.layers[pep_key].wide().to_numpy()[positions] if pep_key else np.full(evidence.shape, np.nan)
        candidates = np.isfinite(evidence)
        if ENTRAPMENT_CURVES[tool] == "layers.q_value":
            candidates &= evidence == q.to_numpy()[:, None]
        if not candidates.any(axis=1).all():
            raise ValueError("No aligned run evidence for an entrapment precursor.")
        runs = np.where(candidates, np.nan_to_num(pep, nan=np.inf), np.inf).argmin(axis=1)
        rows = np.arange(len(table))
        runs = np.where(candidates[rows, runs], runs, candidates.argmax(axis=1))
        frame["Raw file"] = level.obs.frame[level.obs.key_columns[0]].to_numpy()[runs]
        frame["PEP"] = pep[rows, runs]
    return frame.sort_values("Score", kind="stable", ignore_index=True)
