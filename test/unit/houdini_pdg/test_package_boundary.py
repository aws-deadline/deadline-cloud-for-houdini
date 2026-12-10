# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.

"""The worker half of the PDG scheduler imports nothing from the submitter half.

The worker conda package drops every ``deadline/*_submitter`` folder. A worker module that
imported the submitter half would fail the farm cook with ImportError, while CI, which tests
the full wheel, stays green.
"""

from __future__ import annotations

import ast
import importlib
from pathlib import Path
from typing import List, Set

import pytest

_CORE: Path = Path(__file__).resolve().parents[3] / "src" / "deadline" / "houdini_pdg"

# The modules workers run, by file name. Every other module here is a shim for an old path.
_WORKER_MODULES: Set[str] = {
    "__init__.py",
    "_version.py",
    "errors.py",
    "graph.py",
    "ports.py",
    "scene_reads.py",
    "task_storage.py",
    "validation.py",
}

# The submitter half and what only the workstation has: the ROP submitter, and the shims
# at the old paths, which import the submitter half.
_WORKSTATION_ONLY: List[str] = [
    "deadline.houdini_pdg_submitter",
    "deadline.houdini_submitter",
    "deadline_cloud_for_houdini",
    "deadline.houdini_pdg.cook",
    "deadline.houdini_pdg.diagnostics",
    "deadline.houdini_pdg.farm_job",
    "deadline.houdini_pdg.submitter",
    "deadline.houdini_pdg.houdini",
]

# The old paths and the modules they now are.
_MOVED: List[str] = [
    "cook",
    "diagnostics",
    "farm_job",
    "submitter",
    "houdini.host",
    "houdini.readers",
    "houdini.settings",
]


def workstation_imports(source: str, module: str) -> List[str]:
    """The names ``source`` imports that only the workstation has, relative imports resolved.

    ``module`` is the importing module's dotted name, which a relative import starts from.
    """
    package: List[str] = module.split(".")[:-1]
    found: List[str] = []
    for node in ast.walk(ast.parse(source)):
        names: List[str] = []
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            base: List[str] = package[: len(package) - node.level + 1] if node.level else []
            target: str = ".".join(base + ([node.module] if node.module else []))
            names = [target] + [f"{target}.{alias.name}" for alias in node.names]
        found += [
            name
            for name in names
            if any(name == bad or name.startswith(bad + ".") for bad in _WORKSTATION_ONLY)
        ]
    return found


def test_the_worker_modules_import_nothing_only_the_workstation_has() -> None:
    """Each module workers run imports only itself, other worker modules and third parties."""
    worker_files: List[Path] = [path for path in _CORE.glob("*.py") if path.name in _WORKER_MODULES]
    # If a file were renamed, the test would pass without reading it.
    assert {path.name for path in worker_files} == _WORKER_MODULES
    offenders: List[str] = [
        f"{path.name}: {name}"
        for path in worker_files
        for name in workstation_imports(
            path.read_text(encoding="utf8"), f"deadline.houdini_pdg.{path.stem}"
        )
    ]
    assert offenders == []


@pytest.mark.parametrize(
    "source, module",
    [
        ("from deadline.houdini_pdg_submitter.cook import Cook", "deadline.houdini_pdg.graph"),
        ("import deadline_cloud_for_houdini", "deadline.houdini_pdg.graph"),
        ("from .houdini.host import submit", "deadline.houdini_pdg.graph"),
        ("from . import cook", "deadline.houdini_pdg.graph"),
        ("    from deadline.houdini_pdg import submitter", "deadline.houdini_pdg.graph"),
    ],
)
def test_a_workstation_import_is_found_however_it_is_written(source: str, module: str) -> None:
    """The boundary check finds an absolute, relative or function-level import of the submitter half."""
    assert workstation_imports(source.strip(), module)


def test_imports_of_the_worker_half_are_allowed() -> None:
    """Imports between worker modules, written either way, are not reported."""
    source: str = "from .graph import NodeInfo\nfrom deadline.houdini_pdg.ports import TaskAddress"
    assert workstation_imports(source, "deadline.houdini_pdg.validation") == []


@pytest.mark.parametrize("moved", _MOVED)
def test_each_old_import_path_is_the_moved_module(moved: str) -> None:
    """A scene or installed file from 0.7.15 that imports the old path gets the moved module itself."""
    old = importlib.import_module(f"deadline.houdini_pdg.{moved}")
    new = importlib.import_module(f"deadline.houdini_pdg_submitter.{moved}")
    assert old is new


def test_an_old_from_import_finds_the_moved_names() -> None:
    """The embedded HDA's ``from deadline.houdini_pdg.houdini.host import ...`` keeps working."""
    from deadline.houdini_pdg.houdini.host import farm_and_queue_menus  # type: ignore

    moved = importlib.import_module("deadline.houdini_pdg_submitter.houdini.host")
    assert farm_and_queue_menus is moved.farm_and_queue_menus
