# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
"""Bounded Qt event driver inside the licensed Houdini GUI.

Adapted from Nuke's Linux QtTest pattern. Timers continue during nested modal
loops; pytest independently checks bundles, renders, and mock service traffic.
This tests Qt widget behavior, not operating-system accessibility.
"""

import json
import os
from pathlib import Path
import time
import traceback
from typing import Any

from PySide6.QtCore import QTimer, qVersion
from PySide6.QtWidgets import QApplication, QComboBox, QDialogButtonBox, QLabel, QMessageBox
from shiboken6 import isValid

from deadline.client.ui.dialogs.export_bundle_dialog import ExportBundleDialog
from deadline.client.ui.dialogs.submit_job_progress_dialog import SubmitJobProgressDialog
from qt_pages import QtSubmitter


def write_json(path, value):
    pending = path.with_suffix(".pending")
    pending.write_text(json.dumps(value, indent=2), encoding="utf-8")
    pending.replace(path)


class QtDriver:
    def __init__(self, parent, get_dialog, result_file, scenario, custom, prompts):
        self.get_dialog = get_dialog
        self.result_file = Path(result_file)
        self.scenario = scenario
        self.custom = custom
        self.prompts = prompts
        self.phase = "waiting for submitter"
        self.deadline = time.monotonic() + 180
        self.dialog: Any = None
        self.progress: Any = None
        self.active_modal = None
        self.evidence = {"backend": "qt-test", "qt": qVersion(), "scenario": scenario}
        self.finished = False
        self.timer = QTimer(parent)
        self.timer.setInterval(100)
        self.timer.timeout.connect(self.tick)
        self.timer.start()

    def finish(self, error=None):
        if self.finished:
            return
        self.finished = True
        self.timer.stop()
        try:
            screen = QApplication.primaryScreen()
            if screen and not screen.grabWindow(0).save(str(self.result_file.with_suffix(".png"))):
                self.evidence["screenshot_error"] = "Qt screen capture failed"
        except Exception:
            self.evidence["screenshot_error"] = traceback.format_exc()
        write_json(
            self.result_file,
            {**self.evidence, "ok": error is None, "phase": self.phase, "error": error},
        )

    def click_next(self, phase, widget):
        # mouseClick can enter exec() in a production callback. Schedule it
        # outside this timer's slot, so the timer can drive that nested loop.
        self.phase = phase

        def click():
            try:
                if not self.finished:
                    QtSubmitter.click(widget)
            except Exception:
                self.finish(traceback.format_exc())

        QTimer.singleShot(0, click)

    def tick(self):
        try:
            if time.monotonic() >= self.deadline:
                raise TimeoutError("Qt driver timed out: " + self.phase)
            self.advance()
        except Exception:
            self.finish(traceback.format_exc())

    def advance(self):
        modal = QApplication.activeModalWidget()
        # Retain wrappers across deferred clicks. In particular, the temporary
        # wrapper returned for a static QMessageBox must outlive its button.
        self.active_modal = modal
        if self.scenario == "missing-input":
            if not self.prompts:
                return
            assert self.prompts[-1]["title"] == "Missing Input Render Node", self.prompts
            assert self.get_dialog() is None, "Inputless ROP opened a submitter"
            self.evidence["submitter_absent"] = True
            self.phase = "missing input blocked"
            self.finish()
        elif self.phase == "waiting for submitter":
            self.dialog = self.get_dialog()
            if self.dialog is None or not self.dialog.isVisible():
                return
            if not self.dialog.submit_button.isEnabled():
                return
            # Enabled Submit plus completed queue loading avoids exporting
            # stale/default queue parameters during asynchronous startup.
            state = self.dialog.shared_job_settings.queue_parameters_box.async_loading_state
            if state:
                return
            settings = self.dialog.shared_job_settings.deadline_cloud_settings_box
            names = [label.text() for label in settings.findChildren(QLabel)]
            names += [combo.currentText() for combo in settings.findChildren(QComboBox)]
            if not any(os.environ["HOUDINI_GUI_QT_FARM_NAME"] in name for name in names):
                return
            self.evidence["queue_state"] = state
            QtSubmitter(self.dialog).configure(self.scenario, self.custom)
            if self.scenario in ("lifecycle", "login"):
                self.phase = "ready"
                write_json(self.result_file.with_name("qt-ready.json"), self.evidence)
                if self.scenario == "lifecycle":
                    self.finish()
            elif self.scenario == "export":
                self.click_next("waiting for export dialog", self.dialog.export_bundle_button)
            else:
                self.click_next(
                    "waiting for native cancel" if self.scenario == "unsaved" else "submitting",
                    self.dialog.submit_button,
                )
        elif self.phase == "waiting for export dialog":
            if isinstance(modal, ExportBundleDialog):
                QtSubmitter.check(modal._radio_local, True)
                QtSubmitter.text(modal._name_edit, "qt-export")
                self.click_next("waiting for export confirmation", modal._export_button)
        elif self.phase == "waiting for export confirmation":
            if isinstance(modal, QMessageBox):
                assert "Bundle saved to:" in modal.text(), modal.text()
                self.evidence["export_confirmation"] = modal.text()
                self.click_next(
                    "closing export confirmation", modal.button(QMessageBox.StandardButton.Ok)
                )
        elif self.phase == "closing export confirmation":
            if modal is None:
                self.phase = "export completed"
                self.finish()
        elif self.phase == "waiting for native cancel":
            if not self.prompts or "choice" not in self.prompts[-1]:
                return
            assert self.prompts[-1]["choice"] == 3, self.prompts
            assert self.dialog.isVisible()
            # Parent checks zero CreateJob/history before allowing retry.
            self.phase = "waiting for retry"
            write_json(self.result_file.with_name("qt-cancelled.json"), {"choice": 3})
        elif self.phase == "waiting for retry":
            if self.result_file.with_name("qt-retry").exists():
                QtSubmitter(self.dialog).tab("Job-specific settings")
                QtSubmitter.check(self.dialog.job_settings.auto_save_hip_check, True)
                self.click_next("submitting", self.dialog.submit_button)
        elif self.phase == "submitting":
            if isinstance(modal, SubmitJobProgressDialog):
                label = modal.status_label.text()
                if label in ("Submission error", "Submission canceled"):
                    raise RuntimeError(label + ": " + modal.submission_log.toPlainText())
                if label != "Submission complete":
                    return
                # The visible log must contain the job ID; pytest compares it
                # to the mock's independently validated CreateJob request.
                self.evidence["submission_log"] = modal.submission_log.toPlainText()
                self.progress = modal
                self.click_next(
                    "closing submission",
                    modal.button_box.button(QDialogButtonBox.StandardButton.Ok),
                )
        elif self.phase == "closing submission":
            if (isValid(self.dialog) and self.dialog.isVisible()) or (
                isValid(self.progress) and self.progress.isVisible()
            ):
                return
            self.phase = "submission completed"
            self.finish()
        elif self.phase == "ready" and self.scenario == "login":
            if modal and modal.windowTitle() == "Log in to AWS Deadline Cloud":
                write_json(self.result_file.with_name("qt-login-visible.json"), {"visible": True})
                self.phase = "waiting for login completion"
        elif self.phase == "waiting for login completion":
            action_result = self.result_file.with_name("gui-action-result.json")
            if action_result.is_file() and modal is None:
                assert isValid(self.dialog) and self.dialog.isVisible()
                self.phase = "login completed"
                self.finish()
