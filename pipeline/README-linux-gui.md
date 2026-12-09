# Houdini GUI tests on Linux

The Linux suite runs eight GUI scenarios in commercial Houdini FX 22.0.368:
default and edited bundle exports with local rendering, default and edited
mock submissions, unsaved-scene cancel/retry, missing-input validation, dialog
reuse/deletion, and background login completion.

QtTest drives real widgets inside Houdini's bundled Qt 6.8.3. SideFX's Linux Qt
build disables AT-SPI, so the Windows xa11y tests cannot discover its controls.
Both backends share independent bundle, rendered-image, mock CreateJob, and
submission-history assertions. Submission and login use local mocks; the
suite does not submit AWS render jobs.

## Runner setup

The [workflow](../.github/workflows/gui_linux.yml) uses the
`aws-deadline_ubuntu-24.04_gpu-t4-4-core` runner. It validates an installed NVIDIA
driver or installs the checksum-pinned Microsoft Azure T4 GRID package on a
disposable NCasT4_v3 runner. It starts an owned Xorg/Openbox desktop and checks
OpenGL and Vulkan in that desktop before launching Houdini.

The Houdini installer is downloaded through the existing private installer
configuration, checked against its SHA256 checksum, and unpacked into the
runner's temporary directory. The runtime keeps SideFX's own Qt libraries.
Client dependencies are staged separately for Houdini's Python 3.13, with
Deadline client 0.60.12 pinned in both the runner and DCC environments.

The workflow uses the existing repository secrets:

* `AWS_OIDC_ROLE_ARN`, `AWS_REGION`
* `INSTALLER_BUCKET`, `INSTALLER_BUCKET_EXPECTED_OWNER`
* `LICENSE_ROLE_ARN`, `BASTION_INSTANCE_TAG`, `LICENSE_PORT`,
  `LICENSE_SESSION_DOCUMENT`

Mainline pushes run automatically. Manual dispatch also supports the existing
`feature/ci-tests` development branch. Both the workflow guard and the AWS role
trust policy must allow the dispatch branch. `source_sha` must be a full commit
SHA in that branch's history; the workflow records source and harness SHAs
separately.

The runner owns a loopback SSM licensing tunnel and foreground `hserver`,
verifies the SideFX protocol and commercial license checkout, and terminates
them at teardown. Licensing connection details and raw tunnel output stay in
temporary private files. Real AWS credentials are removed from the environment
passed to Houdini and its test children.

## Local checks

Install the normal test requirements and the GUI requirements in an isolated
Python environment:

```sh
python -m pip install -e . -r requirements-testing.txt \
  -r requirements-integ-testing.txt -r requirements-gui-testing.txt
git lfs pull --include='test/integ/**'
```

The standalone Qt checks need no Houdini installation or license:

```sh
python -m pip install 'PySide6==6.8.3'
QT_QPA_PLATFORM=offscreen AWS_EC2_METADATA_DISABLED=true \
  python -m pytest test/gui_harness --no-cov --numprocesses=0 -vv
```

Run those separately from `test/unit`, which mocks Qt. They exercise actual
Qt widgets and client export/progress dialogs, including nested modal loops,
asynchronous readiness, and the cancel/retry handshake. Their results are
separate from the licensed Houdini GUI results.

For a locally configured Houdini installation and licensed X11 desktop, stage
the DCC dependencies into a new directory:

```sh
python pipeline/prepare-houdini-gui-dependencies.py \
  --directory /tmp/houdini-gui-dcc-dependencies
export HOUDINI_GUI_DEPENDENCIES=/tmp/houdini-gui-dcc-dependencies
export HOUDINI_EXECUTABLE=/opt/hfs22.0.368/bin/houdini
export HOUDINI_VERSION=22.0.368
python -m pytest test/houdini_submitter_ui --no-cov --numprocesses=0 -vv \
  --basetemp /tmp/houdini-gui-results
```

Use a fresh results directory and configure the installation's Houdini
environment and license route first. The CI orchestrator additionally owns
graphics and licensing setup:

```sh
dbus-run-session -- python pipeline/run-houdini-gui-linux.py \
  --graphics gpu --artifacts /tmp/houdini-gui-artifacts
```

The `software` graphics option is for compatibility diagnostics and does not
establish NVIDIA viewport coverage.

## Native warnings and diagnostics

Houdini-native warnings are outside Qt's widget tree. The parent test locates
only a visible X11 window matching both the owned Houdini PID and expected
title. For the unsaved-scene warning it clicks the rightmost bottom Cancel
button relative to that window's geometry. This position is specific to the
pinned Houdini version; `native-cancel-click.json` records the geometry and
coordinates. The independent prompt observation must return choice `3`, and
the test verifies zero CreateJob/history before permitting a retry.

Qt waits and subprocess waits are bounded. Failure diagnostics retain startup
and Qt result JSON, desktop/Qt screenshots, native prompt observations, mock
requests, bundles, viewport captures, and local render logs. Cleanup owns only
the process sessions created by the harness, including detached descendants.

The workflow uploads `houdini-linux-gui-<run-id>`, including:

* `junit.xml` and `pytest.log` for the eight GUI and ten non-GUI cases.
* `qt-harness-junit.xml` for the separate standalone Qt checks.
* `source-sha.txt`, `harness-sha.txt`, graphics and runtime observations.
* License protocol/checkout and tunnel/process/desktop cleanup records.

## Validated baseline

[Run 47944432181](https://github.com/aws-deadline/deadline-cloud-for-houdini/actions/runs/47944432181)
passed all **8 GUI + 10 non-GUI cases**, with no failures, errors, or skips, on
December 7, 2026. The separate Qt harness passed eight checks. The runtime was
commercial Houdini 22.0.368, Python 3.13.10, Qt 6.8.3, and an NVIDIA T4 with
driver 580.178.04. Native Cancel choice `3`, successful submission retry,
local rendering, mock requests, and all cleanup checks were verified.
