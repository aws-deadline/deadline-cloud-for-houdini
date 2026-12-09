# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
"""QtTest input on Houdini's real submitter widgets, using its bundled PySide6."""

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest


class QtSubmitter:
    def __init__(self, dialog):
        self.dialog = dialog

    @staticmethod
    def click(widget):
        assert widget.isVisible() and widget.isEnabled(), "Control is hidden or disabled"
        QTest.mouseClick(widget, Qt.MouseButton.LeftButton)

    @staticmethod
    def text(widget, value):
        assert widget.isVisible() and widget.isEnabled(), "Field is hidden or disabled"
        widget.setFocus()
        QTest.keyClick(widget, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
        QTest.keyClick(widget, Qt.Key.Key_Backspace)
        QTest.keyClicks(widget, str(value))
        QTest.keyClick(widget, Qt.Key.Key_Tab)
        actual = widget.value() if hasattr(widget, "value") else widget.text()
        assert actual == value, (actual, value)

    @staticmethod
    def check(widget, checked):
        assert widget.isVisible() and widget.isEnabled(), "Checkbox is hidden or disabled"
        if widget.isChecked() != checked:
            QTest.mouseClick(
                widget, Qt.MouseButton.LeftButton, pos=QPoint(10, widget.height() // 2)
            )
        assert widget.isChecked() == checked, "Checkbox did not toggle"

    def tab(self, title):
        tabs = self.dialog.tabs
        index = next(i for i in range(tabs.count()) if tabs.tabText(i) == title)
        bar = tabs.tabBar()
        QTest.mouseClick(bar, Qt.MouseButton.LeftButton, pos=bar.tabRect(index).center())
        assert tabs.currentIndex() == index, title

    def configure(self, scenario, custom):
        if custom:
            self.tab("Shared job settings")
            properties = self.dialog.shared_job_settings.shared_job_properties_box
            self.text(
                properties.sub_name_edit,
                "GUI edited scene" if scenario == "export" else "GUI mock submission",
            )
            self.text(properties.priority_box, 51)
            self.text(properties.max_failed_tasks_count_box, 7)
            self.text(properties.max_retries_per_task_box, 2)
            if scenario == "export":
                self.tab("Job-specific settings")
                settings = self.dialog.job_settings
                self.check(settings.separate_step_check, False)
                self.check(settings.auto_unlock_rops_check, True)
                self.check(settings.auto_parse_hip_check, True)
                self.check(settings.auto_save_hip_check, True)
        if scenario == "unsaved":
            self.tab("Job-specific settings")
            self.check(self.dialog.job_settings.auto_save_hip_check, False)
