# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
"""Parent-side observation of the test-only Qt driver; no Qt import required."""

import json
import subprocess
import time


class QtSession:
    def __init__(self, process, work):
        self.process = process
        self.work = work
        self.pid = process.pid

    def wait(self, filename="qt-result.json", timeout=200):
        path = self.work / filename
        deadline = time.monotonic() + timeout
        while not path.is_file():
            assert self.process.poll() is None, f"Houdini exited: {self.process.returncode}"
            result = self.work / "qt-result.json"
            if result.is_file():
                state = json.loads(result.read_text())
                assert state["ok"], state
            assert time.monotonic() < deadline, f"Timed out waiting for {path}"
            time.sleep(0.1)
        result = json.loads(path.read_text())
        assert result.get("ok", True), result
        assert not result.get("error"), result
        return result

    def request_action(self, action):
        (self.work / "gui-action-result.json").unlink(missing_ok=True)
        pending = self.work / "gui-action.tmp"
        pending.write_text(json.dumps({"action": action}), encoding="utf-8")
        pending.replace(self.work / "gui-action.json")

    def native_warning(self, title, *, cancel=False):
        """Address only the native window belonging to this Houdini process."""
        deadline = time.monotonic() + 30
        while True:
            lookup = subprocess.run(
                # xdotool defaults to OR across search criteria. Require both
                # this process and the title before responding to a warning.
                [
                    "xdotool",
                    "search",
                    "--all",
                    "--onlyvisible",
                    "--pid",
                    str(self.pid),
                    "--name",
                    title,
                ],
                capture_output=True,
                text=True,
                timeout=10,
            )
            assert lookup.returncode in (0, 1), lookup.stderr
            windows = lookup.stdout.splitlines()
            if windows:
                assert len(windows) == 1, windows
                break
            assert self.process.poll() is None, "Houdini exited before its native warning"
            assert time.monotonic() < deadline, f"No owned native warning: {title}"
            time.sleep(0.1)
        if cancel:
            subprocess.run(
                ["xdotool", "windowactivate", "--sync", windows[0]],
                check=True,
                timeout=10,
            )
            geometry = subprocess.run(
                ["xdotool", "getwindowgeometry", "--shell", windows[0]],
                check=True,
                capture_output=True,
                text=True,
                timeout=10,
            )
            dimensions = dict(line.split("=", 1) for line in geometry.stdout.splitlines())
            width, height = int(dimensions["WIDTH"]), int(dimensions["HEIGHT"])
            assert width > 80 and height > 50, dimensions
            # SideFX's native warning has no Qt button to inspect. Cancel is
            # its rightmost bottom button; Escape is ignored unless the
            # production displayMessage call supplies a close_choice.
            x, y = width - 40, height - 25
            (self.work / "native-cancel-click.json").write_text(
                json.dumps({"window": windows[0], "geometry": dimensions, "x": x, "y": y}),
                encoding="utf-8",
            )
            subprocess.run(
                [
                    "xdotool",
                    "mousemove",
                    "--sync",
                    "--window",
                    windows[0],
                    str(x),
                    str(y),
                    "click",
                    "1",
                ],
                check=True,
                timeout=10,
            )
        return windows[0]
