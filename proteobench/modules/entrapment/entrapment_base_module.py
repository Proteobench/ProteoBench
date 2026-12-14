"""
Astral entrapment module utilities.
"""

from __future__ import annotations

from tempfile import TemporaryDirectory
from typing import List, Optional

import pandas as pd

from proteobench.exceptions import DatasetAlreadyExistsOnServerError
from proteobench.modules.quant.apb_workflow import quant_parameters
from proteobench.github.apb import destination, targets, integration_token
from proteobench.github.gh import GithubProteobotRepo
from proteobench.io.params import ProteoBenchParameters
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
        if targets():
            target = destination(module_id)
            proteobot_repo_name = proteobench_repo_name = target["repository"]
            token = integration_token()
            branch = branch or target["base"]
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

        self.precursor_column_name = ""
        self.module_id = module_id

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
        return quant_parameters(input_file, input_format, self.module_id, json_file)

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
