"""The upload tab's explanation when a DIA module rejects IonQuant's combined_ion.tsv as "FragPipe".

The DIA modules read only FragDIA's ``combined_precursor.tsv``. A ``combined_ion.tsv`` fails at column
validation because it lacks ``Global Precursor Q Value``; the upload tab should name the file to upload
instead of a generic format message.
"""

import os
import sys
from pathlib import Path

import pytest

pytest.importorskip("streamlit")

# Put webinterface/ on the import path (streamlit_utils).
WEB_DIR = Path(__file__).resolve().parent.parent / "webinterface"
if str(WEB_DIR) not in sys.path:
    sys.path.insert(0, str(WEB_DIR))

from streamlit_utils import get_error_suggestions  # noqa: E402

from proteobench.exceptions import ConvertStandardFormatError  # noqa: E402
from proteobench.modules.quant.quant_lfq_ion_DIA_AIF import DIAQuantIonModuleAIF  # noqa: E402

COMBINED_ION = os.path.join(
    os.path.dirname(__file__), "data", "quant", "quant_lfq_ion_DIA_AIF", "Fragpipe_combined_ion.tsv"
)


@pytest.fixture(scope="module")
def rejection():
    """The error the AIF module raises for a combined_ion.tsv uploaded as "FragPipe"."""
    with pytest.raises(ConvertStandardFormatError) as caught:
        DIAQuantIonModuleAIF("").benchmarking(COMBINED_ION, "FragPipe", {}, None)
    assert "Global Precursor Q Value" in str(caught.value)
    return caught.value


def test_fragpipe_upload_names_the_file_to_upload(rejection):
    friendly, suggestions = get_error_suggestions(rejection, {"input_format": "FragPipe"})
    assert "combined_precursor.tsv" in friendly and "combined_ion.tsv" in friendly
    assert any("dia-quant-output" in suggestion for suggestion in suggestions)
    assert any("FragPipe (DIA-NN quant)" in suggestion for suggestion in suggestions)


def test_other_tools_keep_the_generic_message(rejection):
    friendly, _ = get_error_suggestions(rejection, {"input_format": "DIA-NN"})
    assert friendly == "The file format doesn't match the selected software tool"
