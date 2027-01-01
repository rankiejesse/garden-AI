"""Require the isolated test runner before collecting Garden tests."""

import os
from pathlib import Path
import tempfile

import pytest

from flower_garden.credential_logging import install as install_logging
from flower_garden.test_isolation import install


root = os.getenv("GARDEN_TEST_ROOT")
if (
    not root or os.getenv("FLOWER_GARDEN_RUN_PROFILE") != "automated-test"
    or Path(tempfile.gettempdir()).resolve() != Path(root).resolve()
):
    pytest.exit("Run Garden tests with python scripts/run-safe-tests.py.", returncode=2)

install_logging()
install(Path(root))
