import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from resubmit_datapoints import _parse_param_corrections  # noqa: E402


def test_pr_diff_noise_is_not_a_correction():
    # Lines as written by older de novo PRs: none of them are user edits.
    body = (
        "\n ### Parameter changes detected:\n"
        "- **enzyme**: `nan` → `[MISSING]`\n"
        "- **checkpoint**: `[MISSING]` → ``\n"
        "- **min_precursor_charge**: `nan` → ``\n"
        "- **software_name**: `PepNet` → ``\n"
        "- **software_version**: `1.0` → `4.0`\n"
        "- **postprocessing_performed**: `[MISSING]` → `False`\n"
    )
    assert _parse_param_corrections(body) == {
        "software_version": ("1.0", "4.0"),
        "postprocessing_performed": ("[MISSING]", "False"),
    }
