# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
"""All eight Linux GUI cases; real QtTest events with independent output checks."""

import json

import pytest

from _verification import verify_export_and_render, verify_submission


@pytest.mark.parametrize("custom", [False, True], ids=["defaults", "edited-settings"])
def test_export_and_render(gui_session, custom):
    session, _, _, _, _ = gui_session
    result = session.wait()
    assert result["phase"] == "export completed", result
    assert result["backend"] == "qt-test"
    verify_export_and_render(gui_session, custom)


def _verify_completed_submission(gui_session, custom=False):
    session, _, _, _, _ = gui_session
    result = session.wait()
    assert result["phase"] == "submission completed", result
    job = verify_submission(gui_session, custom)
    assert job["jobId"] in result["submission_log"], result


@pytest.mark.parametrize("gui_session", ["submit"], indirect=True)
@pytest.mark.parametrize("custom", [False, True], ids=["defaults", "edited-settings"])
def test_submit_creates_mock_job_and_history(gui_session, custom):
    _verify_completed_submission(gui_session, custom)


@pytest.mark.parametrize("gui_session", ["unsaved"], indirect=True)
def test_unsaved_scene_cancel_then_retry(gui_session):
    session, _, backend, work, _ = gui_session
    assert json.loads((work / "startup.json").read_text())["unsaved_changes"]
    session.native_warning("^Warning$", cancel=True)
    assert session.wait("qt-cancelled.json")["choice"] == 3
    prompts = json.loads((work / "native-prompts.json").read_text())
    assert prompts[-1]["text"] == "Hip file has unsaved changes", prompts
    assert prompts[-1]["buttons"] == ["Save", "Always save", "Ignore", "Cancel"], prompts
    assert prompts[-1]["active_qt_modal_title"] is None, prompts
    assert prompts[-1]["choice"] == 3, prompts
    assert backend.call_counts.get("CreateJob", 0) == 0
    assert not list((work / "history").rglob("template.yaml"))
    (work / "qt-retry").touch()
    _verify_completed_submission(gui_session)


@pytest.mark.parametrize("gui_session", ["missing-input"], indirect=True)
def test_missing_input_blocks_submitter(gui_session):
    session, _, backend, work, _ = gui_session
    session.native_warning("^Missing Input Render Node$")
    assert session.wait()["submitter_absent"]
    prompts = json.loads((work / "native-prompts.json").read_text())
    assert prompts[-1]["title"] == "Missing Input Render Node", prompts
    assert "must have an input ROP" in prompts[-1]["text"], prompts
    assert backend.call_counts.get("CreateJob", 0) == 0
    assert not list((work / "history").rglob("template.yaml"))


@pytest.mark.parametrize("gui_session", ["lifecycle"], indirect=True)
def test_reopening_and_deleting_rop_releases_dialog(gui_session):
    session, _, backend, _, _ = gui_session
    assert session.wait()["phase"] == "ready"
    session.request_action("reuse")
    reused = session.wait("gui-action-result.json")
    assert reused == {"same_dialog": True, "dialog_count": 1}, reused
    session.request_action("delete")
    deleted = session.wait("gui-action-result.json")
    assert deleted["dialog_released"] and deleted["dialog_hidden"], deleted
    assert backend.call_counts.get("CreateJob", 0) == 0


@pytest.mark.parametrize("gui_session", ["login"], indirect=True)
def test_modeless_login_delivers_background_success(gui_session):
    session, _, backend, work, _ = gui_session
    session.wait("qt-ready.json")
    session.request_action("login")
    assert session.wait("qt-login-visible.json")["visible"]
    (work / "complete-mock-login").touch()
    completed = session.wait("gui-action-result.json")
    assert completed["login_returned"] and completed["worker_finished"], completed
    assert completed["settings_refresh"] >= 1 and completed["auth_refresh"] >= 1, completed
    assert session.wait()["phase"] == "login completed"
    assert backend.call_counts.get("CreateJob", 0) == 0
