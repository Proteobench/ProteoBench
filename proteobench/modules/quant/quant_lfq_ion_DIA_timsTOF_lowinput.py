"""
DIA Quantification Module for precursor level Quantification for timsTOF (low input).
"""

from __future__ import annotations

from typing import Optional


from proteobench.modules.constants import MODULE_SETTINGS_DIRS
from proteobench.modules.quant.quant_base_module import QuantModule
from proteobench.plotting.plot_generator_lfq_lowinput import LFQLowInputPlotGenerator


class DIAQuantIonModuletimsTOFLowInput(QuantModule):
    """
    DIA Quantification Module for precursor level Quantification for timsTOF (Low input).

    Parameters
    ----------
    token : str
        GitHub token for the user.
    proteobot_repo_name : str, optional
        Name of the repository for pull requests and where new points are added, by default
        "Proteobot/Results_quant_ion_DIA_timsTOF_lowinput".
    proteobench_repo_name : str, optional
        Name of the repository where the benchmarking results will be stored, by default
        "Proteobench/Results_quant_ion_DIA_timsTOF_lowinput".

    Attributes
    ----------
    module_id : str
        Module identifier for configuration.
    precursor_column_name: str
        Level of quantification.
    """

    module_id: str = "quant_lfq_DIA_ion_timsTOF_lowinput"

    def __init__(
        self,
        token: str,
        proteobot_repo_name: str = "Proteobot/Results_quant_ion_DIA_timsTOF_lowinput",
        proteobench_repo_name: str = "Proteobench/Results_quant_ion_DIA_timsTOF_lowinput",
        branch: Optional[str] = None,
    ):
        """
        Initialize the DIA Quantification Module for precursor level Quantification for timsTOF (low input).

        Parameters
        ----------
        token : str
            GitHub token for the user.
        proteobot_repo_name : str, optional
            Name of the repository for pull requests and where new points are added, by default
            "Proteobot/Results_quant_ion_DIA_timsTOF_lowinput".
        proteobench_repo_name : str, optional
            Name of the repository where the benchmarking results will be stored, by default
            "Proteobench/Results_quant_ion_DIA_timsTOF_lowinput".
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

    def get_plot_generator(self, y_axis_title: str = None) -> LFQLowInputPlotGenerator:
        """
        Get the plot generator for the module.

        Low-input modules use the HYE plots plus the cross-workflow accuracy-vs-abundance
        comparison plot, so they use ``LFQLowInputPlotGenerator`` instead of the HYE generator
        returned by ``QuantModule``.

        Parameters
        ----------
        y_axis_title : str, optional
            Override the default y-axis title. If None, the class default is used.

        Returns
        -------
        LFQLowInputPlotGenerator
            The plot generator instance.
        """
        title = y_axis_title if y_axis_title is not None else self.y_axis_title
        return LFQLowInputPlotGenerator(y_axis_title=title)
