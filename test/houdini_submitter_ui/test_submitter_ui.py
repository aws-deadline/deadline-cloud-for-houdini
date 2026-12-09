# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
"""Real submitter export smoke; selectors must be verified on the live desktop."""

import pytest
from deadline_test_fixtures.xa11y import SharedSubmitterDialog
from deadline_test_fixtures.xa11y.controls import (
    TAB_JOB_SPECIFIC,
    set_checkbox,
    set_job_name,
    set_max_failed_tasks,
    set_max_retries,
    set_priority,
    switch_to_tab,
)
from _verification import verify_export_and_render


@pytest.mark.parametrize("custom", [False, True], ids=["defaults", "edited-settings"])
def test_submitter_exports_and_renders_minimal_scene(gui_session, custom):
    app, export, backend, work, env = gui_session
    # Preserve the unmodified tree before selecting a production UI control.
    (work / "accessibility-before.txt").write_text(app.dump(max_depth=15), encoding="utf-8")
    root = app.locator('dialog[name^="Deadline Cloud Houdini Submitter"]')
    root.wait_visible(timeout=60)
    if custom:
        set_job_name(root, "GUI edited scene")
        set_priority(root, 51)
        set_max_failed_tasks(root, 7)
        set_max_retries(root, 2)
        switch_to_tab(root, TAB_JOB_SPECIFIC)
        for name, checked in (
            ("Submit Dependencies as Separate Steps", False),
            ("Automatically unlock ROPs", True),
            ("Automatically parse scene (.hip) references", True),
            ("Automatically save scene (.hip) file", True),
        ):
            set_checkbox(root, name, checked)
        (work / "accessibility-edited.txt").write_text(app.dump(max_depth=15), encoding="utf-8")
    dialog = SharedSubmitterDialog(app)
    dialog.save_bundle_locally(timeout=90)
    verify_export_and_render(gui_session, custom)
