"""Reject ambient PYTHONPATH contamination instead of testing unpinned packages."""

import sys
from pathlib import Path

import cryptography
import msal
import msal_extensions
import pydantic


def test_dependencies_are_from_isolated_environment():
    for module in [cryptography, msal, msal_extensions, pydantic]:
        assert Path(module.__file__).is_relative_to(Path(sys.prefix)), (
            "Unset PYTHONPATH/PYTHONHOME before running offline checks"
        )
    assert msal.__version__ == "1.39.0"
    assert msal_extensions.__version__ == "1.3.1"
    assert pydantic.__version__ == "2.13.4"
    assert cryptography.__version__ == "50.0.1"
