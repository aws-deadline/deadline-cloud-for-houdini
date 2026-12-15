# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.

"""Guards the dependency floor that AWS Console sign-in depends on.

Console sign-in is not exercised by the integration tests: CI authenticates by assuming a
role, so the console path is never taken there. What can break silently is the dependency
declaration, which is what this test pins.

Reads ``pyproject.toml`` directly rather than installed distribution metadata, since
``importlib.metadata`` would not see an edit until the environment is reinstalled.
"""

import subprocess
import sys
from pathlib import Path

import pytest
from packaging.requirements import Requirement
from packaging.version import Version

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover - exercised on Python 3.9 and 3.10 only
    import tomli as tomllib

SCRIPTS_DIR = Path(__file__).parents[3] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    # Appended, not prepended: scripts/ holds generically named modules (common.py) that
    # would otherwise shadow same-named imports for the rest of the session.
    sys.path.append(str(SCRIPTS_DIR))

import deps_bundle  # noqa: E402

PYPROJECT = Path(__file__).parents[3] / "pyproject.toml"

# 0.60.1-0.60.3 have no AWS_CONSOLE_LOGIN credentials source and declare no `console`
# extra; 0.60.3 is the highest version that must stay excluded.
HIGHEST_DEADLINE_WITHOUT_CONSOLE_SIGNIN = "0.60.3"


class _StopBuild(Exception):
    """Cuts build_deps_bundle short once the assertion's subject has been captured."""


def _raw_dependencies() -> list[str]:
    node = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))
    assert "project" in node, "pyproject.toml has no project table"
    assert "dependencies" in node["project"], "pyproject.toml has no project.dependencies"
    return node["project"]["dependencies"]


def _base_dependencies() -> list[Requirement]:
    return [Requirement(r) for r in _raw_dependencies()]


def test_deadline_floor_excludes_releases_without_console_signin():
    """Pins the declared deadline floor, independent of whatever a resolver selects."""
    deadline_reqs = [r for r in _base_dependencies() if r.name == "deadline"]
    assert deadline_reqs, "pyproject.toml declares no requirement on deadline"
    for req in deadline_reqs:
        assert not req.specifier.contains(HIGHEST_DEADLINE_WITHOUT_CONSOLE_SIGNIN), (
            f"allows deadline {HIGHEST_DEADLINE_WITHOUT_CONSOLE_SIGNIN}, which has no "
            f"console sign-in support: {req}"
        )


@pytest.mark.parametrize(
    "requirement, expected",
    [
        ("deadline>=0.60.4,<0.61", "deadline[console]>=0.60.4,<0.61"),
        ("deadline[gui]>=0.60.4", "deadline[gui,console]>=0.60.4"),
        ("deadline[console]>=0.60.4", "deadline[console]>=0.60.4"),
        ("openjd-adaptor-runtime>=0.7,<0.10", "openjd-adaptor-runtime>=0.7,<0.10"),
        # Extra names normalize per PEP 685, so a re-spelling is still recognised as present
        # rather than duplicated.
        ("deadline[Console]>=0.60.4", "deadline[console]>=0.60.4"),
        ("deadline[CONSOLE]>=0.60.4", "deadline[console]>=0.60.4"),
        ("deadline[Gui]>=0.60.4", "deadline[gui,console]>=0.60.4"),
        ("Deadline>=0.60.4", "Deadline[console]>=0.60.4"),
    ],
)
def test_add_console_extra_pins_behavior(requirement, expected):
    """Pins _add_console_extra's contract: preserve extras, be idempotent, ignore others."""
    assert deps_bundle._add_console_extra(requirement) == expected


@pytest.mark.parametrize(
    "requirement",
    ["deadline[console]>=0.60.4", "deadline[Console]>=0.60.4", "Deadline[CONSOLE]>=0.60.4"],
)
def test_requests_console_extra_ignores_spelling(requirement):
    """The guard reads normalized extras, so a re-spelling still counts as requesting it."""
    assert deps_bundle._requests_console_extra(requirement)


def test_parse_requirement_rejects_detached_extras():
    """Extras that do not directly follow the name would rebuild into an invalid requirement."""
    assert deps_bundle._parse_requirement("deadline [gui]>=1") is None
    assert deps_bundle._add_console_extra("deadline [gui]>=1") == "deadline [gui]>=1"


def test_add_console_extra_changes_the_real_base_dependencies():
    """Pins that the injection reaches pyproject.toml's real dependencies.

    _add_console_extra no-ops on anything it does not recognise as `deadline`, so a rename or
    a re-spelling would leave the bundle with no console extra while the parametrized test
    above kept passing.
    """
    dependencies_for_pip = [
        deps_bundle._add_console_extra(deps_bundle.Dependency(dep).for_pip())
        for dep in _raw_dependencies()
    ]
    assert any(deps_bundle._requests_console_extra(dep) for dep in dependencies_for_pip), (
        "no dependency requests deadline's `console` extra after _add_console_extra: "
        f"{dependencies_for_pip}"
    )


def test_build_base_environment_requires_something_to_request_the_console_extra(
    tmp_path, monkeypatch
):
    """The postcondition fails the build when nothing requests the extra, and names what it
    rejected.
    """
    monkeypatch.setattr(deps_bundle.subprocess, "run", lambda args, **kwargs: None)

    with pytest.raises(Exception, match="console") as raised:
        deps_bundle._build_base_environment(tmp_path, [deps_bundle.Dependency("not-deadline>=1")])

    assert "not-deadline>=1" in str(raised.value)


def test_build_deps_bundle_passes_a_reiterable_dependency_collection(monkeypatch):
    """The dependencies handed to _build_base_environment must survive a second pass.

    They were a lazy `filter`, which anything reading them twice would see as empty.
    """
    monkeypatch.setattr(deps_bundle, "get_project_dict", lambda: {"project": {}})
    monkeypatch.setattr(
        deps_bundle,
        "get_dependencies",
        lambda project_dict: [
            deps_bundle.Dependency("deadline[console] >= 0.60.4,< 0.61"),
            deps_bundle.Dependency("openjd-adaptor-runtime >= 0.7,< 0.10"),
        ],
    )

    captured: list = []

    def capture(working_directory, dependencies, *args):
        captured.append(dependencies)
        raise _StopBuild

    monkeypatch.setattr(deps_bundle, "_build_base_environment", capture)

    with pytest.raises(_StopBuild):
        deps_bundle.build_deps_bundle()

    dependencies = captured[0]
    first_pass = [dep.for_pip() for dep in dependencies]
    second_pass = [dep.for_pip() for dep in dependencies]

    assert first_pass == ["deadline[console]>=0.60.4,<0.61"], "openjd must be filtered out"
    assert second_pass == first_pass, "the collection is one-shot; a second reader sees nothing"


def _pip_list_output(*packages: str) -> bytes:
    rows = "".join(f"{package}   1.2.3\n" for package in packages)
    return f"Package  Version\n-------- -------\n{rows}".encode()


def test_build_base_environment_accepts_an_already_declared_console_extra(tmp_path, monkeypatch):
    """_add_console_extra is idempotent, so a declared `deadline[console]` is valid input.

    Only the process boundary is stubbed, so the verification step runs for real against the
    reported closure.
    """
    recorded: list[list[str]] = []

    def record(args, **kwargs):
        recorded.append(args)
        return subprocess.CompletedProcess(args, 0, stdout=_pip_list_output("awscrt"))

    monkeypatch.setattr(deps_bundle.subprocess, "run", record)

    deps_bundle._build_base_environment(
        tmp_path, [deps_bundle.Dependency("deadline[console]>=0.60.4,<0.61")]
    )

    assert any("deadline[console]>=0.60.4,<0.61" in args for args in recorded)
    assert [
        args for args in recorded if args[:2] == ["pip", "list"]
    ], "the build must verify the resolved closure"
    assert any(
        str(tmp_path / "base_env" / deps_bundle.ROOT_ENVIRONMENT.name) in args
        for args in recorded
        if args[:2] == ["pip", "list"]
    ), "the verification must read the base environment it just built"


def test_build_base_environment_injects_the_console_extra_into_the_pip_call(tmp_path, monkeypatch):
    """The extra has to reach pip from a bare `deadline` requirement.

    Asserted at the call site: every other test of the injection either calls
    _add_console_extra directly or passes a requirement that already declares the extra, so
    dropping the call from the build would not fail them.
    """
    recorded: list[list[str]] = []

    def record(args, **kwargs):
        recorded.append(args)
        return subprocess.CompletedProcess(args, 0, stdout=_pip_list_output("awscrt"))

    monkeypatch.setattr(deps_bundle.subprocess, "run", record)

    deps_bundle._build_base_environment(
        tmp_path, [deps_bundle.Dependency("deadline >= 0.60.4,< 0.61")]
    )

    installs = [args for args in recorded if args[1:3] == ["pip", "install"]]
    assert installs, "the build must install the base environment"
    assert any("deadline[console]>=0.60.4,<0.61" in args for args in installs)


def test_build_base_environment_verifies_the_resolved_closure(tmp_path, monkeypatch):
    """The guard has to run as a build step, not only when called directly.

    Pip exits 0 on a closure that lost the extra, so if the call site goes away the build
    stops checking for awscrt and nothing else fails.
    """
    monkeypatch.setattr(
        deps_bundle.subprocess,
        "run",
        lambda args, **kwargs: subprocess.CompletedProcess(
            args, 0, stdout=_pip_list_output("boto3", "botocore")
        ),
    )

    with pytest.raises(Exception, match="console") as raised:
        deps_bundle._build_base_environment(
            tmp_path, [deps_bundle.Dependency("deadline[console]>=0.60.4,<0.61")]
        )

    assert "awscrt" in str(raised.value)


def _only_awscrt_present(package, install_path):
    """A _get_package_version stub in which awscrt is the only package that resolves.

    The mirror of _only_awscrt_missing: a guard that looks something else up fails here rather
    than passing on an unrelated lookup.
    """
    if package == "awscrt":
        return "0.31.2"
    raise deps_bundle._PackageNotInstalled(f"Could not find version for package {package}")


def test_verify_console_resolution_accepts_a_resolution_carrying_awscrt(tmp_path, monkeypatch):
    """awscrt resolved, so the closure carries the console extra and the build proceeds."""
    monkeypatch.setattr(deps_bundle, "_get_package_version", _only_awscrt_present)

    deps_bundle._verify_console_resolution(tmp_path)


def _only_awscrt_missing(package, install_path):
    """A _get_package_version stub in which every package but awscrt resolves.

    Discriminating on the name is what makes a guard that looks up something else -- or that
    derives the name from NATIVE_DEPENDENCIES -- fail rather than raise for the wrong reason.
    """
    if package != "awscrt":
        return "1.2.3"
    raise deps_bundle._PackageNotInstalled(f"Could not find version for package {package}")


def test_verify_console_resolution_requires_awscrt(tmp_path, monkeypatch):
    """awscrt reaches the bundle only through the extra, so its absence fails the build.

    Asserts on the explanation, not just the package name: a bare presence check raises the
    same generic "could not find version" that _download_native_dependencies already would.
    """
    monkeypatch.setattr(deps_bundle, "_get_package_version", _only_awscrt_missing)

    with pytest.raises(Exception, match="console") as raised:
        deps_bundle._verify_console_resolution(tmp_path)

    message = str(raised.value)
    assert "awscrt" in message
    assert "botocore" in message, "the message must name the extra awscrt arrives through"
    assert isinstance(
        raised.value.__cause__, deps_bundle._PackageNotInstalled
    ), "the original lookup must be chained"


def test_verify_console_resolution_propagates_a_failed_pip_list(tmp_path, monkeypatch):
    """A `pip list` that could not run is not evidence about the extra.

    Reporting it as a lost console extra would send a maintainer to audit the extra and the
    botocore cap when nothing was ever resolved to inspect.
    """

    def version(package, install_path):
        raise subprocess.CalledProcessError(1, ["pip", "list"], stderr=b"pip: not found")

    monkeypatch.setattr(deps_bundle, "_get_package_version", version)

    with pytest.raises(subprocess.CalledProcessError):
        deps_bundle._verify_console_resolution(tmp_path)


def test_verify_console_resolution_does_not_read_native_dependencies(tmp_path, monkeypatch):
    """The guard must not derive its lookup from NATIVE_DEPENDENCIES.

    That list is what _download_native_dependencies checks awscrt through, so a guard sharing
    it would disappear along with it.
    """
    monkeypatch.setattr(deps_bundle, "NATIVE_DEPENDENCIES", ["xxhash", "psutil", "pyyaml"])
    monkeypatch.setattr(deps_bundle, "_get_package_version", _only_awscrt_missing)

    with pytest.raises(Exception, match="console"):
        deps_bundle._verify_console_resolution(tmp_path)


def test_build_base_environment_removes_the_uv_lock_file(tmp_path, monkeypatch):
    """uv writes a 0666 .lock into --target, which the installer must not ship."""

    def record(args, **kwargs):
        if args[1:3] == ["pip", "install"]:
            (Path(args[args.index("--target") + 1]) / ".lock").touch()
        return subprocess.CompletedProcess(args, 0, stdout=_pip_list_output("awscrt"))

    monkeypatch.setattr(deps_bundle.subprocess, "run", record)

    base_env = deps_bundle._build_base_environment(
        tmp_path, [deps_bundle.Dependency("deadline >= 0.60.4,< 0.61")]
    )

    assert not (base_env / ".lock").exists()


# Resolving the bundle for Python 3.9 is what keeps its boto3 and botocore on 1.42.x: 1.43 and
# later require Python 3.10. A 1.42 botocore never learns the fields the service adds to a
# queue's job attachment settings, so the bundled deadline never sees them. Once the bundle
# resolves for Python 3.10 or later it gets a current botocore, and deadline releases up to
# 0.60.12 fail with a TypeError on those fields.
HIGHEST_DEADLINE_WITHOUT_QUEUE_SETTINGS_FIX = "0.60.12"
LOWEST_PYTHON_WITHOUT_BOTOCORE_1_42 = Version("3.10")


def _queue_settings_fix_problems(
    resolve_python: "str | None", deadline_reqs: list[Requirement], constraints: list[str]
) -> list[str]:
    """Why a bundle resolved this way could ship a deadline without the queue-settings fix.

    ``resolve_python`` is the ``--python-version`` the base environment is resolved for, or
    None when the build host's Python is used (which is always 3.10 or later).
    """
    if resolve_python is not None and Version(resolve_python) < LOWEST_PYTHON_WITHOUT_BOTOCORE_1_42:
        return []
    problems = []
    for req in deadline_reqs:
        if req.specifier.contains(HIGHEST_DEADLINE_WITHOUT_QUEUE_SETTINGS_FIX):
            problems.append(
                f"pyproject.toml allows deadline {HIGHEST_DEADLINE_WITHOUT_QUEUE_SETTINGS_FIX}: {req}"
            )
    for line in constraints:
        constraint = Requirement(line)
        if constraint.name == "deadline" and not constraint.specifier.contains("0.61.0"):
            problems.append(f"the bundle constraint excludes deadline 0.61.0: {line}")
    return problems


def _base_environment_resolution(tmp_path, monkeypatch) -> "tuple[str | None, list[str]]":
    """The --python-version and constraint lines the real base-environment install uses."""
    installs: list[list[str]] = []
    constraints: list[str] = []

    def record(args, **kwargs):
        if args[1:3] == ["pip", "install"]:
            installs.append(args)
            if "--constraint" in args:
                path = Path(args[args.index("--constraint") + 1])
                constraints.extend(
                    line.strip() for line in path.read_text().splitlines() if line.strip()
                )
        return subprocess.CompletedProcess(args, 0, stdout=_pip_list_output("awscrt"))

    monkeypatch.setattr(deps_bundle.subprocess, "run", record)
    deps_bundle._build_base_environment(
        tmp_path, [deps_bundle.Dependency(r) for r in _raw_dependencies()]
    )
    assert installs, "the build must install the base environment"
    args = installs[0]
    resolve_python = (
        args[args.index("--python-version") + 1] if "--python-version" in args else None
    )
    return resolve_python, constraints


def test_bundle_resolved_past_python_3_9_requires_the_queue_settings_fix(tmp_path, monkeypatch):
    """Fails the day the bundle stops resolving for Python 3.9 without raising the floor.

    While the bundle resolves for 3.9 it is held on botocore 1.42.x and needs nothing more. Drop
    3.9 from SUPPORTED_PYTHON_VERSIONS (or resolve for the build host's Python) and the bundle
    picks up a current botocore; the same change must then raise the deadline floor to 0.61.0
    and remove the `deadline<0.60.12` bundle constraint.
    """
    resolve_python, constraints = _base_environment_resolution(tmp_path, monkeypatch)
    deadline_reqs = [r for r in _base_dependencies() if r.name == "deadline"]
    problems = _queue_settings_fix_problems(resolve_python, deadline_reqs, constraints)
    assert not problems, (
        f"The bundle is resolved for Python {resolve_python or 'of the build host'}, so it gets a "
        "botocore that knows the new queue job attachment settings fields, and deadline "
        f"{HIGHEST_DEADLINE_WITHOUT_QUEUE_SETTINGS_FIX} and earlier fail with a TypeError on "
        "them. Raise the deadline floor to 0.61.0 and remove the `deadline<0.60.12` constraint "
        "in scripts/deps_bundle.py: " + "; ".join(problems)
    )


@pytest.mark.parametrize(
    ("resolve_python", "requirement", "constraints", "expected"),
    [
        # Today: resolved for 3.9, held on botocore 1.42.x, so the old floor is fine.
        ("3.9", "deadline >= 0.60.4,< 0.62", ["deadline<0.60.12"], 0),
        # 3.9 dropped but nothing else changed: both the floor and the constraint are flagged.
        ("3.10", "deadline >= 0.60.4,< 0.62", ["urllib3<2", "deadline<0.60.12"], 2),
        # 3.9 dropped and the constraint removed, but the floor left alone.
        ("3.10", "deadline >= 0.60.4,< 0.62", ["urllib3<2"], 1),
        # Resolved with the build host's Python: same rule as 3.10.
        (None, "deadline >= 0.60.4,< 0.62", [], 1),
        # 3.9 dropped done right.
        ("3.10", "deadline >= 0.61.0,< 0.62", ["urllib3<2"], 0),
    ],
)
def test_queue_settings_fix_problems(resolve_python, requirement, constraints, expected):
    assert (
        len(_queue_settings_fix_problems(resolve_python, [Requirement(requirement)], constraints))
        == expected
    )


def _recorded_install(tmp_path, monkeypatch, environment) -> list[str]:
    installs: list[list[str]] = []

    def record(args, **kwargs):
        if args[1:3] == ["pip", "install"]:
            installs.append(args)
        return subprocess.CompletedProcess(args, 0, stdout=_pip_list_output("awscrt"))

    monkeypatch.setattr(deps_bundle.subprocess, "run", record)
    deps_bundle._build_base_environment(
        tmp_path, [deps_bundle.Dependency(r) for r in _raw_dependencies()], environment
    )
    (install,) = installs
    return install


@pytest.mark.parametrize(
    ("environment", "python_version"),
    [(deps_bundle.ROOT_ENVIRONMENT, "3.10"), (deps_bundle.PY39_ENVIRONMENT, "3.9")],
    ids=["root", "py3.9"],
)
def test_each_tree_resolves_for_its_own_oldest_python(
    tmp_path, monkeypatch, environment, python_version
):
    """Markers must be evaluated for the tree's Python, never the build host's."""
    install = _recorded_install(tmp_path, monkeypatch, environment)
    assert install[install.index("--python-version") + 1] == python_version
    constraints = Path(install[install.index("--constraint") + 1]).read_text().split()
    assert constraints == list(environment.constraints)


def test_the_root_tree_takes_current_botocore():
    """Capping boto3 or botocore in the 3.10+ tree would freeze Houdini 20+ on 1.42 again."""
    assert not any(
        c.startswith(("boto3", "botocore", "deadline"))
        for c in deps_bundle.ROOT_ENVIRONMENT.constraints
    )


def test_trees_cover_every_supported_python_once():
    covered = [
        *deps_bundle.ROOT_ENVIRONMENT.python_versions,
        *deps_bundle.PY39_ENVIRONMENT.python_versions,
    ]
    assert sorted(covered) == sorted(deps_bundle.SUPPORTED_PYTHON_VERSIONS)
    assert len(covered) == len(set(covered))


def test_only_entries_that_differ_stay_in_the_python_3_9_tree(tmp_path):
    root, py39 = tmp_path / "root", tmp_path / "py39"
    for tree, botocore_version in ((root, "1.44"), (py39, "1.42")):
        (tree / "jmespath").mkdir(parents=True)
        (tree / "jmespath" / "__init__.py").write_text("same")
        (tree / "botocore").mkdir()
        (tree / "botocore" / "__init__.py").write_text(botocore_version)
        (tree / "six.py").write_text("same")
    (py39 / "jmespath" / "__pycache__").mkdir()
    (py39 / "jmespath" / "__pycache__" / "x.pyc").write_text("ignored")
    (py39 / "_awscrt.cpython-39-x86_64-linux-gnu.so").write_text("only in 3.9")

    deps_bundle._remove_entries_shared_with(py39, root)

    assert sorted(p.name for p in py39.iterdir()) == [
        "_awscrt.cpython-39-x86_64-linux-gnu.so",
        "botocore",
    ]


def test_build_deps_bundle_writes_a_root_zip_and_a_python_3_9_zip(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(deps_bundle, "get_project_dict", lambda: {"project": {"name": "x-y"}})
    monkeypatch.setattr(
        deps_bundle,
        "get_dependencies",
        lambda project_dict: [deps_bundle.Dependency("deadline >= 0.61.0,< 0.62")],
    )

    def fake_build(working_directory, dependencies, environment):
        env = working_directory / "base_env" / environment.name
        (env / f"only_{environment.name}").mkdir(parents=True)
        (env / "shared.py").write_text("same")
        return env

    monkeypatch.setattr(deps_bundle, "_build_base_environment", fake_build)
    monkeypatch.setattr(deps_bundle, "_download_native_dependencies", lambda *args: [])

    deps_bundle.build_deps_bundle()

    import zipfile

    bundle = tmp_path / "dependency_bundle"
    with zipfile.ZipFile(bundle / "x_y_submitter-deps.zip") as root_zip:
        assert {n.rstrip("/") for n in root_zip.namelist()} == {"only_py3_10_plus", "shared.py"}
    with zipfile.ZipFile(bundle / "x_y_submitter-deps-py3.9.zip") as py39_zip:
        assert {n.rstrip("/") for n in py39_zip.namelist()} == {"only_py3_9"}


def test_package_file_puts_the_python_3_9_tree_first_only_on_python_3_9():
    import json

    package = json.loads(
        (PYPROJECT.parent / "packages" / "deadline_submitter_for_houdini.json").read_text()
    )
    entries = [entry["PYTHONPATH"] for entry in package["env"] if "PYTHONPATH" in entry]
    # Houdini prepends each entry, so the later one is searched first.
    assert entries == [
        "$DEADLINE_CLOUD_FOR_HOUDINI/python",
        {
            "houdini_python == 'python3.9'": (
                f"$DEADLINE_CLOUD_FOR_HOUDINI/python/{deps_bundle.PY39_DIRECTORY}"
            )
        },
    ]


def test_installer_unpacks_the_python_3_9_tree_only_for_houdini_19_5_or_20_0():
    xml = (PYPROJECT.parent / "install_builder" / "deadline-cloud-for-houdini.xml").read_text()
    unzip = xml[xml.index("submitter-deps-py3.9.zip") :].split("</unzip>")[0]
    assert "<ruleEvaluationLogic>or</ruleEvaluationLogic>" in unzip
    for component in ("houdini_19_5", "houdini_20_0"):
        assert f'<componentTest name="{component}" logic="selected"/>' in unzip
    assert xml.index(f'python/{deps_bundle.PY39_DIRECTORY}"/>') < xml.index("submitter-deps.zip")
