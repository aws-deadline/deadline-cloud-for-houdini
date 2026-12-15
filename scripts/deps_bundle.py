# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.

from __future__ import annotations

import hashlib
import re
import shutil
import subprocess

from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, Iterable

from _project import get_project_dict, get_dependencies, Dependency
from uv import find_uv_bin

SUPPORTED_PYTHON_VERSIONS = ["3.9", "3.10", "3.11", "3.13"]


@dataclass(frozen=True)
class _BaseEnvironment:
    """One dependency tree in the bundle, resolved for the oldest Python it serves."""

    name: str
    # Ascending. The first is the version the tree is resolved for; all get native modules.
    python_versions: tuple[str, ...]
    constraints: tuple[str, ...]


# Houdini 19.5 embeds Python 3.9, which current botocore no longer supports. The bundle carries
# two trees so 20.0+ get current packages: the 3.10+ tree at the zip root, and a 3.9 tree that
# the installer unpacks into PY39_DIRECTORY only when the Houdini 19.5 component is selected.
# packages/deadline_submitter_for_houdini.json puts that folder first on PYTHONPATH on 3.9.
ROOT_ENVIRONMENT = _BaseEnvironment("py3_10_plus", ("3.10", "3.11", "3.13"), ())
# urllib3 2.x claims 3.9 support but uses `bytes | str` syntax.
PY39_ENVIRONMENT = _BaseEnvironment("py3_9", ("3.9",), ("urllib3<2",))
PY39_DIRECTORY = "deps-py3.9"
SUPPORTED_PLATFORMS = ["Windows", "Linux", "Darwin"]
# Packages with compiled extension modules, fetched once per version in
# SUPPORTED_PYTHON_VERSIONS so the bundle carries a loadable artifact for each.
#
# awscrt: wheels are not uniformly abi3 -- 3.9/3.10 get a version-specific
# _awscrt.cpython-<tag>-<platform>.so, 3.11+ get the shared _awscrt.abi3.so.
# pyyaml: ships a version-specific `_yaml` extension module and silently falls back to a
# pure-Python parser when the artifact doesn't match, masking the same failure mode.
#
# Each tree is resolved with uv for its own oldest Python, so the build host's Python never
# supplies compiled modules; 3.13 (Houdini 22.0) needs its own fetch.
NATIVE_DEPENDENCIES = ["xxhash", "psutil", "awscrt", "pyyaml"]


class _PackageNotInstalled(Exception):
    """`pip list` ran and the package was not in its output.

    Distinct from the invocation failing, so a caller can diagnose an absent package without
    also claiming that for a `pip list` that never reported anything.
    """


def _get_package_version_regex(package: str) -> re.Pattern:
    # Case-insensitive: `pip list` prints the distribution's own casing (`pyyaml` -> `PyYAML`).
    # The required whitespace keeps a prefix sibling like `pyyaml-env-tag` from matching.
    return re.compile(rf"^{re.escape(package)}\s+(\S+)\s*$", re.IGNORECASE)


def _get_package_version(package: str, install_path: Path) -> str:
    version_regex = _get_package_version_regex(package)
    pip_args = ["pip", "list", "--path", str(install_path)]
    output = subprocess.run(pip_args, check=True, capture_output=True).stdout.decode("utf-8")
    for line in output.split("\n"):
        match = version_regex.match(line)
        if match:
            return match.group(1)
    raise _PackageNotInstalled(f"Could not find version for package {package}")


# The specifier excludes brackets so that a requirement whose extras do not directly follow
# the name (`deadline [gui]>=1`) fails to match rather than parsing as a name plus a spec of
# " [gui]>=1", which would rebuild into the invalid `deadline[console] [gui]>=1`.
_REQUIREMENT_PATTERN = re.compile(
    r"(?P<name>[A-Za-z0-9._-]+)(?:\[(?P<extras>[^\]]*)\])?(?P<spec>[^\[\]]*)"
)


def _canonicalize(name: str) -> str:
    """The normalized form of a package or extra name, for comparison.

    PEP 503 and PEP 685 share one algorithm: fold runs of `-`, `_` and `.` to a single `-`
    and lowercase. Hand-rolled because packaging is a test dependency, and this script runs
    in the bare installer build environment where nothing pulls it in.
    """
    return re.sub(r"[-_.]+", "-", name.strip()).lower()


def _parse_requirement(requirement: str) -> tuple[str, list[str], str] | None:
    """Split a requirement into (name, canonicalized extras, specifier), or None if it doesn't
    match the `name[extras]spec` shape.
    """
    match = _REQUIREMENT_PATTERN.fullmatch(requirement)
    if not match:
        return None
    extras = [
        _canonicalize(extra) for extra in (match.group("extras") or "").split(",") if extra.strip()
    ]
    return match.group("name"), extras, match.group("spec")


def _add_console_extra(requirement: str) -> str:
    """Add deadline's `console` extra to a requirement string, preserving its specifier."""
    parsed = _parse_requirement(requirement)
    if not parsed or _canonicalize(parsed[0]) != "deadline":
        return requirement
    name, extras, spec = parsed
    if "console" not in extras:
        extras = [*extras, "console"]
    return f"{name}[{','.join(extras)}]{spec}"


def _requests_console_extra(requirement: str) -> bool:
    """Whether a requirement is a `deadline` requirement whose extras include `console`."""
    parsed = _parse_requirement(requirement)
    return parsed is not None and _canonicalize(parsed[0]) == "deadline" and "console" in parsed[1]


def _verify_console_resolution(base_env: Path) -> None:
    """Fail the build, naming the cause, if the resolved closure carries no awscrt.

    This is the one console-extra failure pip reports success for: awscrt arrives only
    through botocore's `crt` extra, which only deadline's `console` extra requests, so a
    closure that lost the extra installs cleanly and ships a bundle whose sign-in fails a
    pre-flight check. _download_native_dependencies looks awscrt up too, but only for as long
    as awscrt stays in NATIVE_DEPENDENCIES, and reports a missing package without a cause.
    """
    try:
        _get_package_version("awscrt", base_env)
    except _PackageNotInstalled as missing_awscrt:
        # Only this one failure means "pip resolved, and awscrt is not there". Anything else
        # -- a pip that could not run, output that would not decode -- propagates untouched
        # rather than being reported as a lost extra.
        raise Exception(
            "the resolved base environment carries no awscrt, so deadline's `console` extra "
            "(and through it botocore's `crt` extra) did not reach the closure; the bundle "
            "would ship with AWS Console sign-in silently broken"
        ) from missing_awscrt


def _build_base_environment(
    working_directory: Path,
    dependencies: list[Dependency],
    environment: _BaseEnvironment = ROOT_ENVIRONMENT,
) -> Path:
    base_env_path = working_directory / "base_env" / environment.name
    base_env_path.mkdir(parents=True)
    # Requested here (not in project.dependencies) because those also resolve into the
    # adaptor package under a platform tag with no usable awscrt wheel (see pyproject.toml).
    # Requesting the extra rather than pinning awscrt directly keeps the bundle on the
    # botocore floor the extra needs (the console login provider lives in botocore) and takes
    # awscrt from the exact version botocore's crt extra pins.
    dependencies_for_pip = [_add_console_extra(d.for_pip()) for d in dependencies]
    if not any(_requests_console_extra(d) for d in dependencies_for_pip):
        # Checks that something requests the extra, not that _add_console_extra changed
        # anything: it is idempotent, so a `deadline[console]` already in project.dependencies
        # is valid input this guard must accept.
        raise Exception(
            "no dependency requests deadline's `console` extra after _add_console_extra; "
            f"expected a requirement on `deadline` in: {dependencies_for_pip}"
        )

    # Resolved with uv for the tree's own oldest Python, not with pip for the build host's
    # Python: pip applies Requires-Python and markers for the Python running it.
    constraints_path = working_directory / f"constraints-{environment.name}.txt"
    constraints_path.write_text("".join(f"{line}\n" for line in environment.constraints))

    base_env_pip_args = [
        find_uv_bin(),
        "pip",
        "install",
        "--target",
        str(base_env_path),
        "--python-version",
        environment.python_versions[0],
        "--constraint",
        str(constraints_path),
        "--only-binary",
        ":all:",
        *dependencies_for_pip,
    ]
    subprocess.run(base_env_pip_args, check=True)
    # uv leaves its world-writable (0666) lock file in the --target directory, and the
    # installer would ship it into the user's install.
    (base_env_path / ".lock").unlink(missing_ok=True)
    _verify_console_resolution(base_env_path)
    return base_env_path


def _python_version_key(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def _download_native_dependencies(
    working_directory: Path, base_env: Path, python_versions: Iterable[str] | None = None
) -> list[Path]:
    versioned_native_dependencies = [
        f"{package_name}=={_get_package_version(package_name, base_env)}"
        for package_name in NATIVE_DEPENDENCIES
    ]
    native_dependency_paths = []
    # Ascending order is load-bearing: _copy_native_to_base_env resolves a filename
    # collision in favour of the tree it sees first.
    for version in sorted(python_versions or SUPPORTED_PYTHON_VERSIONS, key=_python_version_key):
        native_dependency_path = working_directory / "native" / f"{version.replace('.', '_')}"
        native_dependency_paths.append(native_dependency_path)
        native_dependency_path.mkdir(parents=True)
        native_dependency_pip_args = [
            "pip",
            "install",
            "--target",
            str(native_dependency_path),
            "--python-version",
            version,
            "--only-binary=:all:",
            # These trees exist only for their compiled artifacts and overwrite the base
            # environment during the merge; --no-deps keeps each tree from resolving (and
            # clobbering) full dependency closures independently.
            "--no-deps",
            *versioned_native_dependencies,
        ]
        subprocess.run(native_dependency_pip_args, check=True)
    return native_dependency_paths


def _copy_native_to_base_env(base_env: Path, native_dependency_paths: list[Path]) -> None:
    """Flatten the per-version native trees into the bundle, lowest version first.

    ``native_dependency_paths`` is ascending by Python version; the first tree to supply a
    path wins a filename collision, overwriting the base environment -- which resolved these
    packages for the build host's interpreter, not necessarily one the bundle targets.

    A version-specific name (xxhash's ``_xxhash.cpython-<tag>-*``, pyyaml's
    ``yaml/_yaml.cpython-<tag>-*``, awscrt's 3.9/3.10 wheels) is unique per version and never
    collides. An abi3 name is identical across versions and always collides: psutil's single
    abi3 wheel makes that a no-op, while awscrt publishes one abi3 wheel per Python from 3.11
    up. abi3 is forward-compatible only, so taking the first (lowest-version) tree is what
    keeps the one copy every supported interpreter can load.
    """
    copied: set[Path] = set()
    for native_dependency_path in native_dependency_paths:
        for file in native_dependency_path.rglob("*"):
            if file.is_file():
                relative = file.relative_to(native_dependency_path)
                if relative in copied:
                    continue
                in_base_env = base_env / relative
                in_base_env.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(str(file), str(in_base_env))
                copied.add(relative)


def _tree_digest(path: Path) -> str:
    """A hash of a file or directory's relative paths and bytes, ignoring __pycache__."""
    digest = hashlib.sha256()
    files = [path] if path.is_file() else sorted(p for p in path.rglob("*") if p.is_file())
    for file in files:
        if "__pycache__" in file.parts:
            continue
        digest.update(file.relative_to(path.parent).as_posix().encode())
        digest.update(file.read_bytes())
    return digest.hexdigest()


def _remove_entries_shared_with(tree: Path, root_tree: Path) -> None:
    """Delete each top-level entry of ``tree`` that is byte-identical in ``root_tree``.

    The 3.9 folder sits ahead of the root on PYTHONPATH, so Python falls back to the root for
    anything removed here. Comparing the resolved trees, not a list of names, means a shared
    package that later drops 3.9 stays in the 3.9 folder on its own.
    """
    for entry in sorted(tree.iterdir()):
        shared = root_tree / entry.name
        if shared.exists() and _tree_digest(entry) == _tree_digest(shared):
            if entry.is_dir():
                shutil.rmtree(entry)
            else:
                entry.unlink()


def _get_zip_path(working_directory: Path, project_dict: dict[str, Any], suffix: str = "") -> Path:
    if "project" not in project_dict:
        raise Exception("pyproject.toml is missing project section")
    if "name" not in project_dict["project"]:
        raise Exception("pyproject.toml is missing name section")
    transformed_project_name = (
        f"{project_dict['project']['name'].replace('-', '_')}_submitter-deps{suffix}.zip"
    )
    return working_directory / transformed_project_name


def _zip_bundle(base_env: Path, zip_path: Path) -> None:
    shutil.make_archive(str(zip_path.with_suffix("")), "zip", str(base_env))


def _copy_zip_to_destination(zip_path: Path) -> Path:
    dependency_bundle_dir = Path.cwd() / "dependency_bundle"
    dependency_bundle_dir.mkdir(exist_ok=True)
    zip_destination = dependency_bundle_dir / zip_path.name
    if zip_destination.exists():
        zip_destination.unlink()
    shutil.copy(str(zip_path), str(zip_destination))

    return zip_destination


def build_deps_bundle() -> None:
    with TemporaryDirectory() as temporary_directory:
        working_directory = Path(temporary_directory)
        project_dict = get_project_dict()
        dependencies: list[Dependency] = get_dependencies(project_dict)
        # A list, not a lazy filter: anything downstream that reads this twice -- the pip
        # argument list and the diagnostic naming it -- would see the second pass empty.
        deps_noopenjd: list[Dependency] = [
            dep for dep in dependencies if not dep.name.startswith("openjd")
        ]
        trees = {}
        for environment in (ROOT_ENVIRONMENT, PY39_ENVIRONMENT):
            base_env = _build_base_environment(working_directory, deps_noopenjd, environment)
            native_dependency_paths = _download_native_dependencies(
                working_directory, base_env, environment.python_versions
            )
            _copy_native_to_base_env(base_env, native_dependency_paths)
            trees[environment] = base_env
        _remove_entries_shared_with(trees[PY39_ENVIRONMENT], trees[ROOT_ENVIRONMENT])
        for environment, suffix in ((ROOT_ENVIRONMENT, ""), (PY39_ENVIRONMENT, "-py3.9")):
            zip_path = _get_zip_path(working_directory, project_dict, suffix)
            _zip_bundle(trees[environment], zip_path)
            _copy_zip_to_destination(zip_path)
        print(list(working_directory.glob("*")))


if __name__ == "__main__":
    build_deps_bundle()
