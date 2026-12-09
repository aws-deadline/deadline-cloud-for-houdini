# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
"""Exercise driver input and nested Qt loops without requiring a Houdini seat.

These are harness tests with real Qt widgets, not Houdini GUI baseline evidence.
Run this directory separately from unit tests that replace Qt modules with mocks.
"""

import json
from pathlib import Path
import sys
import time
from types import SimpleNamespace

import pytest

pytest.importorskip("PySide6", reason="Optional Qt harness validation needs PySide6")
from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QApplication,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

sys.path.insert(0, str(Path(__file__).parents[1] / "houdini_submitter_ui/_opener"))
from qt_driver import QtDriver  # noqa: E402
from qt_pages import QtSubmitter  # noqa: E402
from deadline.client.ui.dialogs.export_bundle_dialog import ExportBundleDialog  # noqa: E402
from deadline.client.ui.dialogs.submit_job_progress_dialog import (  # noqa: E402
    SubmitJobProgressDialog,
)


@pytest.fixture
def qt_app(monkeypatch):
    monkeypatch.setenv("HOUDINI_GUI_QT_FARM_NAME", "TestFarm")
    app = QApplication.instance() or QApplication([])
    assert isinstance(app, QApplication)
    # An assertion inside a nested production exec() must not hang pytest.
    watchdog = QTimer()
    watchdog.setSingleShot(True)
    watchdog.timeout.connect(lambda: [widget.close() for widget in app.topLevelWidgets()])
    watchdog.start(7000)
    yield app
    watchdog.stop()
    for widget in app.topLevelWidgets():
        widget.close()
    app.processEvents()


class SceneSettings(QWidget):
    separate_step_check: QCheckBox
    auto_unlock_rops_check: QCheckBox
    auto_parse_hip_check: QCheckBox
    auto_save_hip_check: QCheckBox


class Submitter(QDialog):
    """Only the shared controls needed to exercise the harness event flow."""

    def __init__(self):
        super().__init__()
        self.tabs = QTabWidget(self)
        shared = QWidget()
        layout = QVBoxLayout(shared)
        fields = SimpleNamespace(
            sub_name_edit=QLineEdit("test"),
            priority_box=QSpinBox(),
            max_failed_tasks_count_box=QSpinBox(),
            max_retries_per_task_box=QSpinBox(),
        )
        for control in vars(fields).values():
            layout.addWidget(control)
        fields.priority_box.setValue(50)
        farm = QLabel("TestFarm", shared)
        layout.addWidget(farm)
        self.shared_job_settings = SimpleNamespace(
            shared_job_properties_box=fields,
            queue_parameters_box=SimpleNamespace(async_loading_state=""),
            deadline_cloud_settings_box=shared,
        )
        self.tabs.addTab(shared, "Shared job settings")
        self.job_settings = SceneSettings()
        layout = QVBoxLayout(self.job_settings)
        for name in (
            "separate_step_check",
            "auto_unlock_rops_check",
            "auto_parse_hip_check",
            "auto_save_hip_check",
        ):
            control = QCheckBox(name, self.job_settings)
            setattr(self.job_settings, name, control)
            layout.addWidget(control)
        self.job_settings.separate_step_check.setChecked(True)
        self.job_settings.auto_save_hip_check.setChecked(True)
        self.tabs.addTab(self.job_settings, "Job-specific settings")
        layout = QVBoxLayout(self)
        layout.addWidget(self.tabs)
        self.submit_button = QPushButton("Submit")
        self.export_bundle_button = QPushButton("Save bundle as")
        layout.addWidget(self.submit_button)
        layout.addWidget(self.export_bundle_button)
        self.show()


def wait_for(qt_app, predicate, timeout=5):
    deadline = time.monotonic() + timeout
    while not predicate():
        assert time.monotonic() < deadline, "Harness Qt loop timed out"
        qt_app.processEvents()
        time.sleep(0.005)


def result(qt_app, driver):
    wait_for(qt_app, driver.result_file.is_file)
    data = json.loads(driver.result_file.read_text())
    assert data["ok"], data
    return data


@pytest.mark.parametrize("custom", [False, True])
def test_export_drives_nested_dialogs_and_edited_controls(qt_app, tmp_path, custom):
    dialog = Submitter()
    exported = []

    def export():
        modal = ExportBundleDialog(default_name="test", local_dir=str(tmp_path), parent=dialog)
        if modal.exec() == QDialog.DialogCode.Accepted:
            exported.append((modal.bundle_name, modal.export_to_queue, modal.local_directory))
            QMessageBox.information(dialog, "Save bundle as", "Bundle saved to:\n/tmp/qt-export")

    dialog.export_bundle_button.clicked.connect(export)
    driver = QtDriver(dialog, lambda: dialog, tmp_path / "result.json", "export", custom, [])
    assert result(qt_app, driver)["phase"] == "export completed"
    assert exported == [("qt-export", False, str(tmp_path))]
    fields = dialog.shared_job_settings.shared_job_properties_box
    assert fields.sub_name_edit.text() == ("GUI edited scene" if custom else "test")
    assert fields.priority_box.value() == (51 if custom else 50)
    assert fields.max_failed_tasks_count_box.value() == (7 if custom else 0)
    assert fields.max_retries_per_task_box.value() == (2 if custom else 0)
    assert dialog.job_settings.separate_step_check.isChecked() is (not custom)
    assert dialog.job_settings.auto_unlock_rops_check.isChecked() is custom
    assert dialog.job_settings.auto_parse_hip_check.isChecked() is custom


def connect_submission(dialog, submitted):
    def submit():
        submitted.append(True)
        modal = SubmitJobProgressDialog(dialog)
        modal.submission_log.append("Created job-123")
        modal.handle_create_job_thread_succeeded("job-123")
        modal.button_box.button(QDialogButtonBox.StandardButton.Ok).clicked.connect(modal.accept)
        modal.exec()
        dialog.close()

    dialog.submit_button.clicked.connect(submit)


def test_submit_waits_for_loading_then_clicks_actual_progress_ok(qt_app, tmp_path):
    dialog = Submitter()
    state = dialog.shared_job_settings.queue_parameters_box
    state.async_loading_state = "Loading Queue Environments..."
    submitted: list[bool] = []
    connect_submission(dialog, submitted)
    driver = QtDriver(dialog, lambda: dialog, tmp_path / "result.json", "submit", True, [])
    driver.tick()
    assert not submitted
    state.async_loading_state = ""
    assert result(qt_app, driver)["phase"] == "submission completed"
    assert submitted == [True]
    assert not dialog.isVisible()
    assert "job-123" in json.loads(driver.result_file.read_text())["submission_log"]


def test_unsaved_cancel_does_not_retry_until_parent_checks_traffic(qt_app, tmp_path):
    dialog = Submitter()
    prompts = []
    clicks = []
    completed: list[bool] = []

    def initial_submit():
        clicks.append(dialog.job_settings.auto_save_hip_check.isChecked())
        prompts.append({"choice": 3})
        dialog.submit_button.clicked.disconnect(initial_submit)
        connect_submission(dialog, completed)

    dialog.submit_button.clicked.connect(initial_submit)
    driver = QtDriver(dialog, lambda: dialog, tmp_path / "result.json", "unsaved", False, prompts)
    wait_for(qt_app, (tmp_path / "qt-cancelled.json").is_file)
    assert clicks == [False]
    assert not completed
    assert not driver.result_file.exists()
    (tmp_path / "qt-retry").touch()
    assert result(qt_app, driver)["phase"] == "submission completed"
    assert completed == [True]
    assert dialog.job_settings.auto_save_hip_check.isChecked()


def test_login_observation_survives_a_nested_modal_loop(qt_app, tmp_path):
    dialog = Submitter()
    driver = QtDriver(dialog, lambda: dialog, tmp_path / "result.json", "login", False, [])
    wait_for(qt_app, (tmp_path / "qt-ready.json").is_file)
    login = QDialog(dialog)
    login.setWindowTitle("Log in to AWS Deadline Cloud")

    def finish_login():
        if (tmp_path / "qt-login-visible.json").exists():
            (tmp_path / "gui-action-result.json").write_text("{}")
            login.accept()

    observer = QTimer(dialog)
    observer.timeout.connect(finish_login)
    observer.start(20)
    QTimer.singleShot(0, login.exec)
    assert result(qt_app, driver)["phase"] == "login completed"
    observer.stop()
    assert dialog.isVisible() and not login.isVisible()


def test_missing_input_requires_absent_submitter(qt_app, tmp_path):
    dialog = Submitter()
    driver = QtDriver(
        dialog,
        lambda: dialog,
        tmp_path / "result.json",
        "missing-input",
        False,
        [{"title": "Missing Input Render Node"}],
    )
    wait_for(qt_app, driver.result_file.is_file)
    data = json.loads(driver.result_file.read_text())
    assert not data["ok"]
    assert "Inputless ROP opened a submitter" in data["error"]


def test_timeout_is_published_as_failure(qt_app, tmp_path):
    parent = QWidget()
    driver = QtDriver(parent, lambda: None, tmp_path / "result.json", "submit", False, [])
    driver.deadline = time.monotonic() - 1
    wait_for(qt_app, driver.result_file.is_file)
    data = json.loads(driver.result_file.read_text())
    assert not data["ok"]
    assert data["phase"] == "waiting for submitter"
    assert "Qt driver timed out" in data["error"]


def test_page_refuses_hidden_or_disabled_controls(qt_app):
    button = QPushButton("Submit")
    with pytest.raises(AssertionError, match="hidden or disabled"):
        QtSubmitter.click(button)
    button.show()
    button.setEnabled(False)
    with pytest.raises(AssertionError, match="hidden or disabled"):
        QtSubmitter.click(button)
