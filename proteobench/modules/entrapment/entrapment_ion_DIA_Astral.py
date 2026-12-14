"""
DIA Quantification Module for precursor level Quantification for Astral.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import pandas as pd
from apb_proteobench.api import EntrapmentAnalysisResult

from proteobench.modules.entrapment.apb_workflow import analyze_entrapment_upload
from proteobench.modules.constants import MODULE_SETTINGS_DIRS
from proteobench.modules.entrapment.entrapment_base_module import EntrapmentModule


class DIAEntrapmentIonModuleAstral(EntrapmentModule):
    """
    DIA Quantification Module for precursor level Quantification for Astral.

    Parameters
    ----------
    token : str
        GitHub token for the user.
    proteobot_repo_name : str, optional
        Name of the repository for pull requests and where new points are added, by default "Proteobot/Results_quant_ion_DIA_Astral".
    proteobench_repo_name : str, optional
        Name of the repository where the benchmarking results will be stored, by default "Proteobench/Results_quant_ion_DIA_Astral".

    Attributes
    ----------
    module_id : str
        Module identifier for configuration.
    precursor_column_name: str
        Level of quantification.
    """

    module_id: str = "entrapment_DIA_ion_Astral"

    def __init__(
        self,
        token: str,
        proteobot_repo_name: str = "Proteobot/Results_entrapment_ion_DIA_Astral",
        proteobench_repo_name: str = "Proteobot/Results_entrapment_ion_DIA_Astral",
        branch: Optional[str] = None,
    ):
        """
        Initialize the DIA Quantification Module for precursor level Quantification for Astral.

        Parameters
        ----------
        token : str
            GitHub token for the user.
        proteobot_repo_name : str, optional
            Name of the repository for pull requests and where new points are added, by default "Proteobot/Results_quant_ion_DIA_Astral".
        proteobench_repo_name : str, optional
            Name of the repository where the benchmarking results will be stored, by default "Proteobench/Results_quant_ion_DIA_Astral".
        branch : Optional[str], optional
            Branch of the Proteobench repo to check out for result display.
        """
        super().__init__(
            token,
            proteobot_repo_name=proteobot_repo_name,
            proteobench_repo_name=proteobench_repo_name,
            parse_settings_dir=MODULE_SETTINGS_DIRS[self.module_id],
            module_id=self.module_id,
            branch=branch,
        )
        self.precursor_column_name = "precursor ion"

    def is_implemented(self) -> bool:
        """
        Return whether the module is fully implemented.

        Returns
        -------
        bool
            Whether the module is fully implemented.
        """
        return False

    def benchmarking(
        self,
        input_file: str,
        input_format: str,
        user_input: dict,
        all_datapoints: Optional[pd.DataFrame],
        input_file_secondary: str = None,
        parameter_files: tuple[Path, ...] = (),
    ) -> tuple[pd.DataFrame, pd.DataFrame, EntrapmentAnalysisResult]:
        """
        Main workflow of the module for benchmarking workflow results.

        Parameters
        ----------
        input_file : str
            Path to the workflow output file.
        input_format : str
            Format of the workflow output file.
        user_input : dict
            User-provided parameters for plotting.
        all_datapoints : Optional[pd.DataFrame]
            DataFrame containing all data points from the repo.
        input_file_secondary : str, optional
            Unsupported for these single-table exports.
        parameter_files : tuple of Path, optional
            Original search parameter files in vendor order.

        Returns
        -------
        tuple
            Intermediate table, overview and scored APB result.
        """
        if input_file_secondary:
            raise ValueError("Astral entrapment requires one result table.")
        intermediate, point, result = analyze_entrapment_upload(
            Path(input_file), input_format, user_input, parameter_files
        )
        return intermediate, self.add_current_data_point(point, all_datapoints), result
