"""
Module for parsing results data from various de novo sequencing engines.
"""

import re
from typing import Any

import numpy as np
import pandas as pd
from pyteomics.mztab import MzTab

from proteobench.io.parsing.parse_settings import parse_score_string

# NovoB's Prediction.py writes each predicted sequence as the text "['" + sequence + "']" (string
# concatenation, not a serialised list), using uppercase residues plus lowercase m/n/q/s/t/y for
# modified residues.
_NOVOB_SEQUENCE_RE = re.compile(r"\['([A-Za-z]*)'\]")

# FragNovo (FragPipe 25 and later) writes its own columns after FragPipe's PSM columns (the default
# output format), or alone (--output-format native). Only these are read, so both formats load and
# the default output, about 1 GB for the module's MGF, stays small in memory.
_FRAGNOVO_COLUMNS = ("spectrum_id", "prediction", "score", "candidate_rank", "AA_post_score")
_FRAGNOVO_REQUIRED_COLUMNS = ("spectrum_id", "prediction", "score")
_FRAGNOVO_MODIFICATION_RE = re.compile(r"\[[^\]]*\]")
_FRAGNOVO_CHUNK_ROWS = 250_000


def load_input_file(input_path: str, input_format: str, input_secondary: str = None) -> pd.DataFrame:
    try:
        load_function = _LOAD_FUNCTIONS[input_format]
    except KeyError as e:
        raise ValueError(f"Invalid input format: {input_format}") from e

    if input_format == "SMSNet" and input_secondary:
        return load_function(input_path, input_secondary)

    return load_function(input_path)


def _load_adanovo(input_mztab: str) -> pd.DataFrame:
    """
    Load an AdaNovo output file.

    Parameters
    ----------
    input_mztab: str
        The path to the AdaNovo output file.

    Returns
    -------
    pd.DataFrame
        The loaded dataframe.
    """
    input_data_frame = MzTab(input_mztab, encoding="utf-8")
    input_data_frame = input_data_frame.spectrum_match_table
    return input_data_frame


def _load_casanovo(input_mztab: str) -> pd.DataFrame:
    """
    Load a Casanovo output file.

    Parameters
    ----------
    input_mztab: str
        The path to the Casanovo output file.

    Returns
    -------
    pd.DataFrame
        The loaded dataframe.
    """
    input_data_frame = MzTab(input_mztab)
    input_data_frame = input_data_frame.spectrum_match_table
    return input_data_frame


def _load_instanovo(input_csv: str) -> pd.DataFrame:
    """
    Load an InstaNovo output file.

    Parameters
    ----------
    input_csv: str
        The path to the InstaNovo output file.

    Returns
    -------
    pd.DataFrame
        The loaded dataframe.
    """
    return pd.read_csv(input_csv, low_memory=False)


def _load_pepnet(input_csv: str) -> pd.DataFrame:
    """
    Load a PepNet output file.

    Parameters
    ----------
    input_path: str
        The path to the PepNet output file.

    Returns
    -------
    pd.DataFrame
        The loaded dataframe.
    """
    return pd.read_csv(input_csv, sep="\t", low_memory=False)


def _load_pihelixnovo(input_path: str) -> pd.DataFrame:
    """
    Load a Pi-HelixNovo output file.

    Parameters
    ----------
    input_path: str
        The path to the Pi-HelixNovo output file.

    Returns
    -------
    pd.DataFrame
        The loaded dataframe.
    """
    input_data_frame = pd.read_csv(input_path, sep="\t", low_memory=False, header=None)
    return input_data_frame.rename(columns={0: "0", 1: "1", 2: "2"})


def _load_piprimenovo(input_path: str) -> pd.DataFrame:
    """
    Load a Pi-PrimeNovo output file.

    Parameters
    ----------
    input_path: str
        The path to the Pi-PrimeNovo output file.

    Returns
    -------
    pd.DataFrame
        The loaded dataframe.
    """
    return pd.read_csv(input_path, sep="\t", low_memory=False).dropna()


def _load_deepnovo(input_csv: str) -> pd.DataFrame:
    """
    Load a DeepNovo output file.

    Parameters
    ----------
    input_csv : str
        The path to the DeepNovo output file (.tab).

    Returns
    -------
    pd.DataFrame
        The loaded dataframe.
    """
    df = pd.read_csv(input_csv, sep="\t", header=0, low_memory=False)
    df["scan"] = df["scan"].apply(lambda x: int(x) - 1)
    return df


def _load_pointnovo(input_csv: str) -> pd.DataFrame:
    """
    Load a PointNovo output file.

    Parameters
    ----------
    input_csv : str
        The path to the PointNovo output file.

    Returns
    -------
    pd.DataFrame
        The loaded dataframe.
    """
    df = pd.read_csv(input_csv, sep="\t", header=0, low_memory=False)
    df["feature_id"] = df["feature_id"].apply(lambda x: int(x) - 1)
    return df


def _load_smsnet(input_csv: str, input_csv_secondary: str) -> pd.DataFrame:
    """
    Load SMSNet output files.

    Parameters
    ----------
    input_csv : str
        The path to the SMSNet peptide predictions file.
    input_csv_secondary : str
        The path to the SMSNet per-AA probability file (_prob suffix).

    Returns
    -------
    pd.DataFrame
        The loaded dataframe.
    """
    with open(input_csv) as f:
        peptides = [line.rstrip().split() for line in f]

    with open(input_csv_secondary) as g:
        aa_scores = [line.rstrip().split() for line in g]

    peptide_list, aa_score_list = [], []
    for peptide, aa_score in zip(peptides, aa_scores):
        peptide = [i for i in peptide if i not in ["<s>"]]
        peptide_list.append(peptide)
        aa_score_list.append([float(i) for i in aa_score[: len(peptide)]])

    df = pd.DataFrame(
        {
            "sequence_list": peptide_list,
            "aa_scores": aa_score_list,
        }
    )
    df.index = range(0, len(df))
    df = df.reset_index()

    df = df[df["sequence_list"].apply(lambda x: "<unk>" not in x)]
    df["sequence"] = df["sequence_list"].apply(lambda x: "".join(x))
    df["peptide_score"] = df["aa_scores"].apply(np.mean)
    return df


def _load_contranovo(input_mztab: str) -> pd.DataFrame:
    """
    Load a ContraNovo output file.

    Parameters
    ----------
    input_mztab : str
        The path to the ContraNovo mztab output file.

    Returns
    -------
    pd.DataFrame
        The loaded dataframe, with invalid N-terminal modifications filtered out.
    """
    VALID_NTERM = {"+42.011", "+43.006", "-17.027", "+43.006-17.027"}
    VALID_DOUBLE_NTERM = {("+43.006", "-17.027"), ("-17.027", "+43.006")}

    def tokenize(sequence: str):
        """Tokenize sequence into N-term tokens and AA tokens."""
        sequence = str(sequence)
        nterm_tokens = []
        remaining = sequence
        while True:
            match = re.match(r"^(\+43\.006-17\.027|[+-]\d+\.\d+)", remaining)
            if not match:
                break
            nterm_tokens.append(match.group(1))
            remaining = remaining[match.end() :]
        aa_tokens = re.findall(r"[A-Z](?:[+-]\d+\.\d+)?", remaining)
        return nterm_tokens, aa_tokens

    def _is_invalid(sequence: str) -> bool:
        nterm_tokens, aa_tokens = tokenize(sequence)

        # N-term mod on non-N-terminal site
        for token in aa_tokens:
            match = re.search(r"[+-]\d+\.\d+", token)
            if match and match.group() in {"+42.011", "+43.006", "-17.027"}:
                return True

        if len(nterm_tokens) == 0:
            return False
        if len(nterm_tokens) == 1:
            return nterm_tokens[0] not in VALID_NTERM
        if len(nterm_tokens) == 2:
            return tuple(nterm_tokens) not in VALID_DOUBLE_NTERM
        return True  # 3+ always invalid

    df = _load_casanovo(input_mztab=input_mztab)
    df = df[df["sequence"].apply(len) != 0]
    df = df[~df["sequence"].apply(_is_invalid)]

    return df


def _unwrap_novob_sequence(value: str) -> str:
    """
    Extract the peptide sequence from NovoB's ``['SEQUENCE']`` text wrapper.

    Parameters
    ----------
    value : str
        A ``sequence_forward`` or ``sequence_reverse`` cell from a NovoB result file.

    Returns
    -------
    str
        The bare sequence, e.g. ``"PEPmTIDE"`` for ``"['PEPmTIDE']"``.

    Raises
    ------
    ValueError
        If the cell is not in NovoB's format.
    """
    match = _NOVOB_SEQUENCE_RE.fullmatch(value.strip()) if isinstance(value, str) else None
    if match is None:
        raise ValueError(f"Unexpected NovoB sequence {value!r:.60}; expected a value such as ['PEPTIDE'].")
    return match.group(1)


def _load_novob(input_csv: str) -> pd.DataFrame:
    """
    Load a NovoB output file.

    Parameters
    ----------
    input_csv : str
        The path to the NovoB output file (.tsv).

    Returns
    -------
    pd.DataFrame
        The loaded dataframe with one row per spectrum, selecting the best
        scoring prediction between forward and reverse inference.
    """
    # TODO: Still to be tested
    df = pd.read_csv(input_csv, sep="\t", header=None).rename(
        columns={
            0: "Mcount",
            1: "charge",
            2: "peptide_mass",
            3: "sequence_forward",
            4: "mass_forward",
            5: "probability_forward",
            6: "sequence_reverse",
            7: "mass_reverse",
            8: "probability_reverse",
            9: "spectrum_id",
        }
    )

    # These cells come from an uploaded file and are handled as plain text; never evaluate them as
    # Python. spectrum_id is written as b'5280' (a bytes tensor formatted as text) and is left
    # as-is: the [spectrum_id_mapper] pattern in parse_settings_novob.toml extracts the scan number.
    df["sequence_forward"] = df["sequence_forward"].apply(_unwrap_novob_sequence)
    df["sequence_reverse"] = df["sequence_reverse"].apply(_unwrap_novob_sequence)

    # Select best prediction between forward and reverse
    def select_best(row):
        if row["probability_forward"] > row["probability_reverse"]:
            return row["sequence_forward"], row["probability_forward"]
        elif row["probability_forward"] < row["probability_reverse"]:
            return row["sequence_reverse"], row["probability_reverse"]
        elif abs(row["mass_forward"]) < abs(row["mass_reverse"]):
            return row["sequence_forward"], row["probability_forward"]
        else:
            return row["sequence_reverse"], row["probability_reverse"]

    df[["sequence", "score"]] = df.apply(lambda x: pd.Series(select_best(x)), axis=1)

    return df


def _load_custom(input_path: str) -> pd.DataFrame:
    """
    Load a de novo output file in custom (generic) format.

    Parameters
    ----------
    input_path: str
        The path to the output file

    Returns
    -------
    pd.DataFrame
        The loaded dataframe
    """
    return pd.read_csv(input_path, low_memory=False)


def _load_peaks(input_path: str) -> pd.DataFrame:
    """
    Load a de novo output file in PEAKS format.

    Parameters
    ----------
    input_path: str
        The path to the output file

    Returns
    -------
    pd.DataFrame
        The loaded dataframe
    """
    df = pd.read_csv(input_path, low_memory=False)
    # Drop unmappable entries
    df = df[df["Scan"] != "-"]

    df["local confidence (%)"] = df["local confidence (%)"].apply(lambda x: [float(i) for i in x.split()])
    df["ALC (%)"] = df["ALC (%)"].astype(float)
    df["Scan"] = df["Scan"].astype(int)
    return df


def _fragnovo_position_scores(prediction: Any, aa_post_score: Any) -> Any:
    """
    Convert a FragNovo ``AA_post_score`` cell into one score per ProteoBench scored position.

    FragNovo writes one posterior per residue and none for an N-terminal modification
    (``n[43.0058]``), which sits on the first residue. ProteoBench scores a modified N-terminus as
    a position of its own (`ParseSettingsDeNovo.get_length_peptidoform_with_nterm`), so that
    position takes the score of the residue the modification sits on. Scores that do not line up
    with the residues are returned as written, for `ParseSettingsDeNovo.drop_unscorable_rows` to
    count.

    Parameters
    ----------
    prediction : Any
        The ``prediction`` cell, e.g. ``"n[42.0106]AHQRPC[57.0215]FR"``.
    aa_post_score : Any
        The ``AA_post_score`` cell: comma-separated numbers, or NaN when FragNovo wrote none.

    Returns
    -------
    Any
        The list of position scores, or NaN for an empty cell; the peptide score is then spread
        over the positions by `ParseSettingsDeNovo.fill_missing_aa_scores`.

    Raises
    ------
    ValueError
        If the cell holds anything but comma-separated numbers (see `parse_score_string`).
    """
    if not isinstance(aa_post_score, str) or not aa_post_score.strip():
        return np.nan

    scores = parse_score_string(aa_post_score)
    if scores and isinstance(prediction, str) and prediction.startswith("n["):
        n_residues = sum(1 for char in _FRAGNOVO_MODIFICATION_RE.sub("", prediction) if char.isupper())
        if len(scores) == n_residues:
            scores = [scores[0]] + scores
    return scores


def _load_fragnovo(input_tsv: Any) -> pd.DataFrame:
    """
    Load a FragNovo ``<run>.denovo.tsv`` written by FragPipe 25 or later.

    FragNovo writes up to five candidates per spectrum, ranked by ``candidate_rank``; only the
    top-ranked candidate is kept. A spectrum none of whose candidates matches the precursor mass
    is not written at all and counts as unpredicted. ``scan_number`` is not used: with an MGF input
    it can keep a trailing quote, while ``spectrum_id`` always carries the spectrum title.

    Parameters
    ----------
    input_tsv : Any
        The path to the FragNovo output file, or a file-like object holding it.

    Returns
    -------
    pd.DataFrame
        One row per predicted spectrum with the columns ``spectrum_id``, ``prediction``,
        ``score``, ``candidate_rank`` (when written) and ``AA_post_score``, the latter as a list
        of floats per row (see `_fragnovo_position_scores`).

    Raises
    ------
    ValueError
        If FragNovo's ``spectrum_id``, ``prediction`` or ``score`` column is missing, or an
        ``AA_post_score`` cell holds anything but comma-separated numbers.
    """
    chunks = []
    with pd.read_csv(
        input_tsv,
        sep="\t",
        usecols=lambda column: column in _FRAGNOVO_COLUMNS,
        dtype={"spectrum_id": str, "prediction": str, "AA_post_score": str},
        # Only an empty field is missing: a residue string is never read as NaN.
        keep_default_na=False,
        na_values=[""],
        chunksize=_FRAGNOVO_CHUNK_ROWS,
    ) as reader:
        for chunk in reader:
            if "candidate_rank" in chunk.columns:
                chunk = chunk[pd.to_numeric(chunk["candidate_rank"], errors="coerce") == 1]
            chunks.append(chunk)

    df = pd.concat(chunks, ignore_index=True) if chunks else pd.DataFrame()
    missing = [column for column in _FRAGNOVO_REQUIRED_COLUMNS if column not in df.columns]
    if missing:
        raise ValueError(
            f"FragNovo column(s) {missing} not found. Please upload the <run>.denovo.tsv file from the "
            "FragNovo folder of the FragPipe results."
        )
    if "AA_post_score" not in df.columns:
        df["AA_post_score"] = np.nan

    # One prediction per spectrum, the first written, should a spectrum still have several (a file
    # without candidate_rank); the ground truth is joined on the spectrum.
    df = df.dropna(subset=["spectrum_id"]).drop_duplicates(subset="spectrum_id", keep="first")
    df = df.reset_index(drop=True)
    df["score"] = pd.to_numeric(df["score"], errors="coerce")
    df["AA_post_score"] = pd.Series(
        [_fragnovo_position_scores(p, s) for p, s in zip(df["prediction"], df["AA_post_score"])],
        index=df.index,
        dtype=object,
    )
    return df


_LOAD_FUNCTIONS = {
    "AdaNovo": _load_adanovo,
    "Casanovo": _load_casanovo,
    "ContraNovo": _load_contranovo,
    "NovoB": _load_novob,
    "DeepNovo": _load_deepnovo,
    "FragPipe (FragNovo)": _load_fragnovo,
    "InstaNovo": _load_instanovo,
    "PepNet": _load_pepnet,
    "Pi-HelixNovo": _load_pihelixnovo,
    "Pi-PrimeNovo": _load_piprimenovo,
    "PointNovo": _load_pointnovo,
    "SMSNet": _load_smsnet,
    "Custom": _load_custom,
    "PEAKS": _load_peaks,
}
