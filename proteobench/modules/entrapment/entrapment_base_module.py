"""
Quant Base Module.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import tomllib
import uuid
import zipfile
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, Dict, List, Optional

import pandas as pd
from pandas import DataFrame

from proteobench.exceptions import DatasetAlreadyExistsOnServerError
from proteobench.github.gh import GithubProteobotRepo
from proteobench.io.params import ProteoBenchParameters
from proteobench.io.params.alphadia import extract_params as extract_params_alphadia
from proteobench.io.params.alphapept import extract_params as extract_params_alphapept
from proteobench.io.params.diann import extract_params as extract_params_diann
from proteobench.io.params.fragger import extract_params as extract_params_fragger
from proteobench.io.params.i2masschroq import (
    extract_params as extract_params_i2masschroq,
)
from proteobench.io.params.maxquant import extract_params as extract_params_maxquant
from proteobench.io.params.metamorpheus import (
    extract_params as extract_params_metamorpheus,
)
from proteobench.io.params.msaid import extract_params as extract_params_msaid
from proteobench.io.params.msangel import extract_params as extract_params_msangel
from proteobench.io.params.peaks import extract_params as extract_params_peaks
from proteobench.io.params.proline import extract_params as extract_params_proline
from proteobench.io.params.mumdia import extract_params as extract_params_mumdia
from proteobench.io.params.quantms import extract_params as extract_params_quantms
from proteobench.io.params.sage import extract_params as extract_params_sage
from proteobench.io.params.spectronaut import (
    read_spectronaut_settings as extract_params_spectronaut,
)
from proteobench.io.params.wombat import extract_params as extract_params_wombat
from proteobench.plotting.plot_generator_base import PlotGeneratorBase
from proteobench.plotting.plot_generator_entrapment import EntrapmentPlotGenerator


class EntrapmentModule:
    """
    Base Module for Entrapment.

    Parameters
    ----------
    token : Optional[str]
        The GitHub token.
    proteobench_repo_name : str
        The name of the ProteoBench repository.
    proteobot_repo_name : str
        The name of the ProteoBot repository.
    parse_settings_dir : str
        The directory containing parse settings.
    module_id : str
        The module identifier for configuration.
    """

    EXTRACT_PARAMS_DICT: Dict[str, Any] = {
        "MaxQuant": extract_params_maxquant,
        "ProlineStudio": extract_params_proline,
        "MSAngel": extract_params_msangel,
        "AlphaPept": extract_params_alphapept,
        "Sage": extract_params_sage,
        "FragPipe": extract_params_fragger,
        "i2MassChroQ": extract_params_i2masschroq,
        "DIA-NN": extract_params_diann,
        "AlphaDIA": extract_params_alphadia,
        "FragPipe (DIA-NN quant)": extract_params_fragger,
        "MSAID": extract_params_msaid,
        "Spectronaut": extract_params_spectronaut,
        "PEAKS": extract_params_peaks,
        "WOMBAT": extract_params_wombat,
        # TODO needs to be replace with parameter extraction function
        "Proteome Discoverer": extract_params_spectronaut,
        "quantms": extract_params_quantms,
        "MetaMorpheus": extract_params_metamorpheus,
        "MuMDIA": extract_params_mumdia,
    }

    def __init__(
        self,
        token: Optional[str],
        proteobench_repo_name: str,
        proteobot_repo_name: str,
        parse_settings_dir: str,
        module_id: str,
        branch: Optional[str] = None,
    ):
        """
        Initialize the Entrapment Module with GitHub repo and settings.

        Parameters
        ----------
        token : Optional[str]
            The GitHub token.
        proteobench_repo_name : str
            The name of the ProteoBench repository.
        proteobot_repo_name : str
            The name of the ProteoBot repository.
        parse_settings_dir : str
            The directory containing parse settings.
        module_id : str
            The module identifier for configuration.
        branch : Optional[str]
            If set, check out this branch of the Proteobench repo after cloning.
            Useful for previewing a PR branch without merging.
        """
        self.t_dir = TemporaryDirectory().name
        print(f"Cloning GitHub repo to temporary directory: {self.t_dir}")
        self.t_dir_pr = TemporaryDirectory().name
        self.github_repo = GithubProteobotRepo(
            token,
            proteobot_repo_name=proteobot_repo_name,
            proteobench_repo_name=proteobench_repo_name,
            clone_dir=self.t_dir,
            clone_dir_pr=self.t_dir_pr,
            branch=branch,
        )
        self.github_repo.clone_repo()
        self.parse_settings_dir = parse_settings_dir

        module_settings_path = Path(parse_settings_dir) / "module_settings.toml"
        with open(module_settings_path, "rb") as f:
            module_settings = tomllib.load(f)
        self.mapping_file: str = module_settings["general"]["mapping_file"]

        self.precursor_column_name = ""
        self.module_id = module_id

    def _apply_mapping(
        self,
        standard_format: pd.DataFrame,
        max_missing_fraction: float = 0.01,
    ) -> pd.DataFrame:
        """
        Filter unmapped peptides, assign target/entrapment labels, and merge pair index.

        Reads ``self.mapping_file`` (TSV with ``sequence``, ``peptide_pair_index``,
        and ``peptide_type`` columns). The mapping file may contain both bare peptide
        stems and modification-specific variants (methionine oxidation and/or cysteine
        carbamidomethylation, in any combination) that share their stem's identity but
        have their own ``sequence`` and ``peptide_pair_index`` values. Peptides absent
        from the mapping are removed; if more than ``max_missing_fraction`` of unique
        peptides are absent an ``EntrapmentError`` is raised.  The caller receives a
        DataFrame with two extra columns: ``"Target or Entrapment"`` (from
        ``peptide_type``) and ``"peptide_pair_index"``.

        Matching is done exactly against the modified ``"Sequence"`` column - there is
        no fallback to the stripped ``"Peptide"`` stem. ``"Sequence"`` is expected to
        already be standardized to ProForma-style bracket notation (e.g.
        ``"M[Oxidation]"``, ``"C[Carbamidomethyl]"``) by the parser's
        ``[modifications_parser]`` step (see ``ParseSettingsEntrapment._process_modifications``),
        which normalizes each tool's native notation (e.g. DIA-NN's ``"M(UniMod:35)"``)
        to that common form. Any modification other than methionine oxidation
        (``Oxidation``) and/or cysteine carbamidomethylation (``Carbamidomethyl``) is
        therefore not supported and raises an ``EntrapmentError`` up front, rather than
        silently collapsing to a mod-agnostic stem match.

        Parameters
        ----------
        standard_format : pd.DataFrame
            Standardised input DataFrame (output of ``convert_to_standard_format``).
            Must contain ``"Peptide"`` and ``"Sequence"`` columns.
        max_missing_fraction : float
            Maximum tolerated fraction of unmatched peptides. Defaults to 0.03.

        Returns
        -------
        pd.DataFrame
            Copy of ``standard_format`` filtered and augmented with mapping columns.

        Raises
        ------
        EntrapmentError
            If the fraction of unmatched peptides exceeds ``max_missing_fraction``, if
            any identified sequence carries a modification other than methionine
            oxidation or cysteine carbamidomethylation, or if a sequence built only from
            those two modifications is still absent from the mapping file.
        """
        import re

        from proteobench.exceptions import EntrapmentError

        allowed_modifications = {"carbamidomethyl", "oxidation"}
        modification_pattern = re.compile(r"\[([^\[\]]*)\]")

        def unsupported_modifications(sequence: str) -> List[str]:
            return [
                mod
                for mod in modification_pattern.findall(sequence)
                if mod.strip().lower() not in allowed_modifications
            ]

        mapping_df = pd.read_csv(self.mapping_file, sep="\t", index_col=False)
        mapping_df = mapping_df.drop_duplicates(subset=["sequence"], keep="first")
        all_peptides = set(standard_format["Peptide"])
        missing_peptides = all_peptides - set(mapping_df["sequence"])
        missing_fraction = len(missing_peptides) / len(all_peptides) if all_peptides else 0.0

        if missing_fraction > max_missing_fraction:
            n_total = len(all_peptides)
            n_missing = len(missing_peptides)
            examples = ", ".join(sorted(missing_peptides)[:5])
            raise EntrapmentError(
                f"{n_missing} of {n_total} identified peptides ({missing_fraction:.1%}) are absent from the "
                f"entrapment mapping file. The threshold is {max_missing_fraction:.0%}.\n\n"
                f"This usually means one of the following:\n"
                f"  - In-silico digestion was enabled in the search engine. The entrapment FASTA is "
                f"pre-digested and must be searched without enzymatic cleavage ('No enzyme' / '--cut ').\n"
                f"  - The wrong FASTA file was used. Use the ProteoBench entrapment FASTA "
                f"(ProteoBenchFASTA_Entrapment_Human_with_contaminants_entrapment_pep.txt).\n\n"
                f"First {min(5, n_missing)} missing peptides: {examples}"
            )

        df = standard_format.copy()
        if missing_peptides:
            df = df[~df["Peptide"].isin(missing_peptides)].reset_index(drop=True)

        sequences_with_unsupported_mods = {
            sequence: mods
            for sequence in df["Sequence"].unique()
            for mods in (unsupported_modifications(sequence),)
            if mods
        }
        if sequences_with_unsupported_mods:
            n_bad = len(sequences_with_unsupported_mods)
            examples = ", ".join(
                f"{seq} ({'/'.join(mods)})" for seq, mods in list(sequences_with_unsupported_mods.items())[:5]
            )
            raise EntrapmentError(
                f"{n_bad} identified sequence(s) carry a modification other than methionine oxidation "
                f"(Oxidation) and/or cysteine carbamidomethylation (Carbamidomethyl). The entrapment mapping "
                f"file only supports those two modifications.\n\n"
                f"First {min(5, n_bad)} examples: {examples}"
            )

        mapping_cols = mapping_df[["sequence", "peptide_pair_index", "peptide_type"]]

        df = df.merge(
            mapping_cols.rename(columns={"sequence": "_mapped_sequence"}),
            how="left",
            left_on="Sequence",
            right_on="_mapped_sequence",
        ).drop(columns=["_mapped_sequence"])

        unmatched = df["peptide_pair_index"].isna()
        if unmatched.any():
            n_unmatched = int(unmatched.sum())
            examples = ", ".join(sorted(df.loc[unmatched, "Sequence"].unique())[:5])
            raise EntrapmentError(
                f"{n_unmatched} identified sequence(s) use only methionine oxidation and/or cysteine "
                f"carbamidomethylation, but their exact modified form is absent from the entrapment "
                f"mapping file. This should not happen and likely indicates a gap in the mapping file "
                f"generation; please report this as a bug.\n\n"
                f"First {min(5, n_unmatched)} examples: {examples}"
            )

        df["peptide_pair_index"] = df["peptide_pair_index"].astype("Int64")

        df["Target or Entrapment"] = df["peptide_type"].replace("p_target", "entrapment")
        df = df.drop(columns=["peptide_type"])

        return df

    def is_implemented(self) -> bool:
        """
        Return whether the module is fully implemented.

        Returns
        -------
        bool
            Always returns True in this implementation.
        """
        return True

    def add_current_data_point(
        self, current_datapoint: pd.Series, all_datapoints: Optional[pd.DataFrame] = None
    ) -> pd.DataFrame:
        """
        Add current data point to previous data points. Load them from file if empty.

        Parameters
        ----------
        current_datapoint : pd.Series
            The current data point to add.
        all_datapoints : Optional[pd.DataFrame]
            Data points from previous runs. Loaded from GitHub repo if None.

        Returns
        -------
        pd.DataFrame
            A DataFrame with the current data point added.
        """
        if not isinstance(all_datapoints, pd.DataFrame):
            all_datapoints = self.github_repo.read_results_json_repo()

        all_datapoints = all_datapoints.T
        current_datapoint["old_new"] = "new"

        try:
            if current_datapoint["intermediate_hash"] not in all_datapoints.loc["intermediate_hash", :].values:
                all_datapoints.loc["old_new", :] = "old"
                all_datapoints_new = pd.concat([all_datapoints, current_datapoint], axis=1)
                all_datapoints_new = all_datapoints_new.T.reset_index(drop=True)
            else:
                all_datapoints_new = all_datapoints.T.reset_index(drop=True)
        except KeyError:  # if there is no intermediate_hash, because of local use
            all_datapoints_new = pd.concat([all_datapoints, current_datapoint], axis=1)
            all_datapoints_new = all_datapoints_new.T.reset_index(drop=True)

        return all_datapoints_new

    def obtain_all_data_points(self, all_datapoints: Optional[pd.DataFrame] = None) -> pd.DataFrame:
        """
        Load all data points, load from file if empty.

        Parameters
        ----------
        all_datapoints : Optional[pd.DataFrame])
            All data points. Loaded from the GitHub repo if None.

        Returns
        -------
        pd.DataFrame
            A DataFrame containing all data points.
        """
        if not isinstance(all_datapoints, pd.DataFrame):
            all_datapoints = self.github_repo.read_results_json_repo()

        all_datapoints["old_new"] = "old"

        return all_datapoints

    def benchmarking():
        pass

    def check_new_unique_hash(self, datapoints: pd.DataFrame) -> bool:
        """
        Check if the new data point has a unique hash.

        Parameters
        ----------
        datapoints : pd.DataFrame
            Data points.

        Returns
        -------
        bool
            True if the new data point has a unique hash.

        Raises
        ------
        DatasetAlreadyExistsOnServerError
            If the run was previously submitted (its hash overlaps an existing data point).
        """
        current_datapoint = datapoints[datapoints["old_new"] == "new"]
        all_datapoints_old = datapoints[datapoints["old_new"] == "old"]

        set_current_datapoint = set(list(current_datapoint["intermediate_hash"]))
        set_all_datapoints_old = set(list(all_datapoints_old["intermediate_hash"]))

        overlap = set_current_datapoint.intersection(set_all_datapoints_old)

        if len(overlap) > 0:
            overlap_name = all_datapoints_old.loc[all_datapoints_old["intermediate_hash"] == list(overlap)[0], "id"]
            raise DatasetAlreadyExistsOnServerError(
                f"The run you want to submit has been previously submitted under the identifier: {str(overlap_name)}"
            )
        return True

    def clone_pr(
        self,
        temporary_datapoints: pd.DataFrame,
        datapoint_params: Any,
        remote_git: str,
        submission_comments: str = "no comments",
        submission_source: str = "unknown",
    ) -> str:
        """
        Clone the repo and open a pull request with the new data points.

        Parameters
        ----------
        temporary_datapoints : pd.DataFrame
            Temporary data points.
        datapoint_params : Any
            Data point parameters.
        remote_git : str
            Remote Git repository URL.
        submission_comments : str, optional
            Comments to be included in the pull request. Defaults to "no comments".
        submission_source : str, optional
            Origin of the submission: 'web-server', 'local', or 'resubmission-script'.
            Defaults to 'unknown'.

        Returns
        -------
        str
            The URL of the created pull request.
        """
        repo = self.github_repo.clone_repo_pr()

        current_datapoint = temporary_datapoints.iloc[-1]
        current_datapoint["is_temporary"] = False
        for k, v in datapoint_params.__dict__.items():
            current_datapoint[k] = v

        # Generate the URL with the intermediate hash
        intermediate_hash = current_datapoint["intermediate_hash"]
        dataset_url = f"https://proteobench.cubimed.rub.de/datasets/{intermediate_hash}/"

        # Append the URL to the user comments
        submission_comments += f"\n\nDataset URL: {dataset_url}"
        current_datapoint["submission_comments"] = submission_comments
        all_datapoints = self.add_current_data_point(current_datapoint, all_datapoints=None)

        # Raises DatasetAlreadyExistsOnServerError if this run was already submitted.
        self.check_new_unique_hash(all_datapoints)

        # Create a new branch for the pull request with a unique branch name, this unique
        # branch name is important for batch resubmission to avoid clashes. We do guarentee
        # the same identifier name.
        hash_input = f"{datetime.now().isoformat()}_{uuid.uuid4()}".encode("utf-8")
        short_hash = hashlib.sha256(hash_input).hexdigest()[:10]  # First 10 hex characters

        branch_name = current_datapoint["id"].replace(" ", "_").replace("(", "").replace(")", "") + "_" + short_hash

        path_write_individual_point = os.path.join(self.t_dir_pr, current_datapoint["intermediate_hash"] + ".json")
        logging.info(f"Writing the json (single point) to: {path_write_individual_point}")
        datapoint_dict = current_datapoint.to_dict()
        for key in ("color", "hover_text", "scatter_size", "marker"):
            datapoint_dict.pop(key, None)
        with open(path_write_individual_point, "w") as f:
            json.dump(datapoint_dict, f, indent=2)

        commit_name = f"Added new run with id {branch_name}"
        commit_message = f"User comments: {submission_comments}"

        try:
            self.github_repo.create_branch(branch_name)
            self.github_repo.commit(commit_name, commit_message)
            pr_id = self.github_repo.create_pull_request(
                commit_name, commit_message, submission_source=submission_source
            )
        except Exception as e:
            logging.error(f"Error in PR: {e}")
            return "Unable to create PR. Please check the logs."

        return "https://" + remote_git.replace(".git", "") + "/pull/" + str(pr_id)

    def write_json_local_development(self, temporary_datapoints: pd.DataFrame, datapoint_params: dict) -> str:
        """
        Write the datapoints to a JSON file for local development.

        Parameters
        ----------
        temporary_datapoints : pd.DataFrame
            Temporary data points.
        datapoint_params : dict
            Data point parameters.

        Returns
        -------
        str
            The path to the written JSON file.
        """

        # TODO: need to test if this still works...

        os.mkdir(self.t_dir_pr)

        current_datapoint = temporary_datapoints.iloc[-1]

        # Update parameters based on parsed params
        for k, v in datapoint_params.__dict__.items():
            current_datapoint[k] = v

        current_datapoint["is_temporary"] = False
        all_datapoints = self.add_current_data_point(current_datapoint, all_datapoints=None)

        fname = os.path.join(self.t_dir_pr, "results.json")
        logging.info(f"Writing the json to: {fname}")

        cols_to_drop = [c for c in ("color", "hover_text", "scatter_size", "marker") if c in all_datapoints.columns]
        all_datapoints_clean = all_datapoints.drop(columns=cols_to_drop)

        f = open(os.path.join(self.t_dir_pr, "results.json"), "w")

        all_datapoints_clean.to_json(f, orient="records", indent=2)

        return os.path.join(self.t_dir_pr, "results.json")

    def write_intermediate_raw(
        self,
        directory: str,
        ident: str,
        input_file_obj: Any,
        result_performance: pd.DataFrame,
        param_loc: List[Any],
        comment: str,
        extension_input_file: str = ".txt",
        extension_input_parameter_file: str = ".txt",
        input_file_secondary_obj: Any = None,
    ) -> None:
        """
        Write intermediate and raw data to a directory in zipped form.

        Parameters
        ----------
        directory : str
            Directory to write to.
        ident : str
            Identifier to create a subdirectory for this submission.
        input_file_obj : Any
            File-like object representing the raw input file.
        result_performance : pd.DataFrame
            The result performance DataFrame (intermediate data).
        param_loc : List[Any]
            List of paths to parameter files that need to be copied.
        comment : str
            User comment for the submission.
        input_file_secondary_obj : Any, optional
            File-like object representing a secondary input file (e.g., for AlphaDIA).
        """
        # Create the target directory
        path_write = os.path.join(directory, ident)
        try:
            os.makedirs(path_write, exist_ok=True)
        except OSError as e:
            msg = f"Could not create directory: {path_write}. Error: {e}"
            logging.warning(msg)

        # Create a zip file for all outputs
        zip_file_path = os.path.join(path_write, f"{ident}_data.zip")
        try:
            with zipfile.ZipFile(zip_file_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                # Save the input file-like object content to the zip file
                input_file_obj.seek(0)
                zf.writestr(f"input_file{extension_input_file}", input_file_obj.read())

                # Save the secondary input file if provided
                if input_file_secondary_obj is not None:
                    input_file_secondary_obj.seek(0)
                    zf.writestr(f"input_file_secondary{extension_input_file}", input_file_secondary_obj.read())

                # Save the result performance DataFrame as a CSV in the zip file
                result_csv = result_performance.to_csv(index=False)
                zf.writestr("result_performance.csv", result_csv)

                # Save parameter files in the zip file
                for i, _file in enumerate(param_loc):
                    _file.seek(0)
                    param_filename = f"param_{i}.{extension_input_parameter_file}"  # Adjust the extension if needed
                    zf.writestr(param_filename, _file.read())

                # Save the user comment in the zip file
                zf.writestr("comment.txt", comment)

            logging.info(f"Data saved to {zip_file_path}")
        except Exception as e:
            logging.error(f"Failed to create zip file at {zip_file_path}. Error: {e}")

    def load_params_file(self, input_file: List[str], input_format: str, json_file: str) -> ProteoBenchParameters:
        """
        Load parameters from a metadata file depending on its format.

        Parameters
        ----------
        input_file : List[str]
            Path to the metadata file.
        input_format : str
            Format of the metadata file.
        json_file : str
            Path to the JSON file containing additional module specific parameters.

        Returns
        -------
        ProteoBenchParameters
            The parameters for the module.
        """
        params = self.EXTRACT_PARAMS_DICT[input_format](
            *input_file,
            json_file=json_file,
        )
        params.software_name = input_format
        return params

    def get_plot_generator(self, y_axis_title: str = None) -> PlotGeneratorBase:
        """
        Get the plot generator for entrapment plots.

        Parameters
        ----------
        y_axis_title : str, optional
            Unused by the entrapment plot generator; accepted for interface
            compatibility with other modules' ``get_plot_generator``.

        Returns
        -------
        PlotGeneratorBase
            The plot generator instance.
        """
        return EntrapmentPlotGenerator()
