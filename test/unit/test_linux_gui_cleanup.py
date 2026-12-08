# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
"""Failure cleanup must include a detached GUI descendant."""

import importlib.util
from pathlib import Path
import subprocess
import sys
import time

import psutil
import pytest

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Linux process supervision")


def test_failed_supervisor_reaps_detached_grandchild(tmp_path):
    helper = Path(__file__).parents[1] / "houdini_submitter_ui/_linux_process.py"
    spec = importlib.util.spec_from_file_location("linux_process", helper)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    pid_file = tmp_path / "pid"
    command = (
        "import subprocess, sys; from pathlib import Path; "
        "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(300)'], "
        "start_new_session=True); Path(sys.argv[1]).write_text(str(p.pid))"
    )
    try:
        with module.owned_children():
            parent = module.launch([sys.executable, "-c", command, str(pid_file)])
            parent.wait(timeout=10)
            deadline = time.monotonic() + 5
            while not pid_file.exists():
                assert time.monotonic() < deadline
                time.sleep(0.1)
            pid = int(pid_file.read_text())
            assert psutil.pid_exists(pid)
            raise RuntimeError("forced failure")
    except RuntimeError as exc:
        assert str(exc) == "forced failure"
    assert not psutil.pid_exists(pid)


def test_process_group_refuses_callers_session():
    helper = Path(__file__).parents[1] / "houdini_submitter_ui/_linux_process.py"
    spec = importlib.util.spec_from_file_location("linux_process", helper)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(300)"])
    try:
        with pytest.raises(RuntimeError, match="own session"):
            module.LinuxProcessGroup(process)
    finally:
        process.kill()
        process.wait(timeout=10)
