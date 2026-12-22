import pandas as pd
import pytest

from proteobench.io.parsing.parse_settings import ParseSettingsBuilder
from proteobench.modules.constants import MODULE_SETTINGS_DIRS


@pytest.mark.parametrize("module_id", ["quant_lfq_DDA_ion_QExactive", "quant_lfq_DDA_ion_Astral"])
def test_quantms_precursor_ions_keep_modifications(module_id):
    parser = ParseSettingsBuilder(MODULE_SETTINGS_DIRS[module_id], module_id).build_parser("quantms")
    df = pd.DataFrame(
        {
            "Modified sequence": [
                "PEPM(Oxidation)K",
                "PEPMK",
                ".(Acetyl)PEPC(Carbamidomethyl)K",
                "PEPS(Label:13C(6))K",
            ],
            "Charge": 2,
        }
    )
    proforma = parser.modification_parser.convert_to_proforma(df, "ion")["precursor ion"].tolist()
    assert proforma == [
        "PEPM[Oxidation]K/2",
        "PEPMK/2",
        "[Acetyl]-PEPC[Carbamidomethyl]K/2",
        "PEPS[(label:13c(6))]K/2",
    ]
