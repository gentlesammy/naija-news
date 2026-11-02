"""The backend must be installed, not imported by accident from the working directory."""

import importlib.metadata
import subprocess
import sys
from pathlib import Path


def test_backend_is_installed_and_importable_outside_checkout(tmp_path: Path) -> None:
    assert importlib.metadata.version("naijanews-backend") == "0.1.0"
    result = subprocess.run(
        [sys.executable, "-I", "-c", "import app; from app import create_app"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
