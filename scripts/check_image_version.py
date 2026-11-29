"""Fail if the installed os-institutions differs from pyproject.toml.

The dvc image installs the project once, and runs record the installed
version (runs.package_versions), so after a version bump a stale image would
stamp new datasets with the previous version. Run it in the image:
  uv run python scripts/check_image_version.py
"""

import sys
from importlib import metadata
from pathlib import Path

import tomllib

pyproject = Path(__file__).resolve().parent.parent / 'pyproject.toml'
wanted = tomllib.loads(pyproject.read_text())['project']['version']
installed = metadata.version('os-institutions')
if installed != wanted:
    sys.exit(
        f'The image has os-institutions {installed} but pyproject.toml says '
        f'{wanted}; rebuild it with `task docker:build:dvc`.'
    )
