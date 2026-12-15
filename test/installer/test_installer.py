# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
import getpass
import glob
import json
import os
import platform
import re
import shutil
import stat
import subprocess
import sys
import time
from collections import defaultdict
from pathlib import Path

import pytest


def _is_admin() -> bool:
    """Platform independent utility to determine if the tests are running with
    elevated privileges"""
    # sys.platform helps mypy type checking ignore other platforms
    if sys.platform != "win32":
        return os.getuid() == 0

    import ctypes

    try:
        return ctypes.windll.shell32.IsUserAnAdmin() == 1
    except Exception:
        return False


@pytest.fixture(scope="session")
def installer_path():
    path = "DeadlineCloudForHoudiniSubmitter-{platform}-installer.{ext}"

    if platform.system() == "Darwin":
        path = os.path.join(
            path.format(platform="osx", ext="app"),
            "Contents",
            "MacOS",
            "installbuilder.sh",
        )
    elif platform.system() == "Windows":
        path = path.format(platform="windows-x64", ext="exe")
    elif platform.system() == "Linux":
        path = path.format(platform="linux-x64", ext="run")

    if not os.path.isfile(path):
        raise FileNotFoundError(f"Installer not found at '{path}'")

    if not os.access(path, os.X_OK) and not platform.system() == "Darwin":
        raise PermissionError(f"Installer at '{path}' is not executable")

    yield Path(path).absolute()


ALL_HOUDINI_VERSIONS = ("19.5", "20.0", "20.5", "21.0", "22.0")


def _run_installer(
    installer_path, install_scope, installation_path, houdini_versions=ALL_HOUDINI_VERSIONS
) -> Path:
    # use a path that does not exist
    installation_path = installation_path / "dne"
    components = ["deadline_cloud_for_houdini"]
    package_dir_args = []
    for version in houdini_versions:
        components.append(f"houdini_{version.replace('.', '_')}")
        package_dir_args += [
            f"--houdini-{version.replace('.', '-')}-package-dir",
            installation_path / f"houdini{version}" / "packages",
        ]
    args = [
        installer_path,
        "--mode",
        "unattended",
        "--installscope",
        install_scope,
        "--prefix",
        installation_path,
        "--enable-components",
        ",".join(components),
        *package_dir_args,
    ]
    subprocess.run(args, check=True)

    return Path(installation_path)


def _validate_files(installation_path: Path) -> None:
    if platform.system() == "Darwin":
        uninstaller = "uninstall.app"
    elif platform.system() == "Windows":
        uninstaller = "uninstall.exe"
    else:
        uninstaller = "uninstall"
    python_dir = installation_path / "python"

    # THEN
    top_level_dir = [f.name for f in installation_path.iterdir()]
    assert "python" in top_level_dir
    assert "installer_version.txt" in top_level_dir
    assert uninstaller in top_level_dir

    # Just check that we have dependencies in this folder
    module_dir = [f.name for f in python_dir.iterdir()]
    assert "deadline" in module_dir
    assert "qtpy" in module_dir
    assert "xxhash" in module_dir
    assert "psutil" in module_dir

    # Check the Houdini module is here and there's a version file
    submitter_module_dir = [f.name for f in (python_dir / "deadline_cloud_for_houdini").iterdir()]
    assert "_version.py" in submitter_module_dir

    # Check the PDG scheduler's files are installed, and its package file ships turned off.
    pdg_dir = installation_path / "pdg_scheduler"
    assert (pdg_dir / "pdg" / "types" / "deadlinecloud" / "__init__.py").is_file()
    assert (pdg_dir / "otls" / "deadline_cloud_scheduler.hda" / "INDEX__SECTION").is_file()
    assert (python_dir / "deadline" / "houdini_pdg" / "_version.py").is_file()
    assert (python_dir / "deadline" / "houdini_pdg_submitter" / "cook.py").is_file()
    assert not (python_dir / "deadline" / "houdini_pdg_submitter" / "houdini_plugin").exists()
    package_dir = installation_path / "deadline_package"
    pdg_package = package_dir / "pdg_scheduler" / "deadline_cloud_pdg_scheduler.json"
    assert json.loads(pdg_package.read_text()) == {
        "enable": False,
        "hpath": f"{installation_path.as_posix()}/pdg_scheduler",
    }
    submitter_package = json.loads(
        (package_dir / "deadline_submitter_for_houdini.json").read_text()
    )
    assert (
        submitter_package["package_path"]
        == f"{installation_path.as_posix()}/deadline_package/pdg_scheduler"
    )


# TODO: Add a similar test to above for valiating the HOUDINI_PACKAGE_DIR env variable is set by the installer


PY39_DIRECTORY = "deps-py3.9"


@pytest.mark.parametrize(
    ("houdini_versions", "expect_py39_tree"),
    [
        (("19.5",), True),
        (("20.0",), True),
        (("21.0",), False),
        (("19.5", "22.0"), True),
        (ALL_HOUDINI_VERSIONS, True),
    ],
    ids=["19.5-only", "20.0-only", "21.0-only", "19.5-and-22.0", "all"],
)
def test_python_3_9_tree_only_with_houdini_19_5_or_20_0(
    installer_path, tmp_path, houdini_versions, expect_py39_tree
):
    """Houdini 19.5 and 20.0, which have Python 3.9 builds, get the 3.9 folder; newer ones don't."""
    installation_path = _run_installer(installer_path, "user", tmp_path, houdini_versions)

    py39_tree = installation_path / "python" / PY39_DIRECTORY
    assert py39_tree.is_dir() == expect_py39_tree
    if expect_py39_tree:
        # Only packages that differ from the 3.10+ tree are in it; botocore always does.
        assert (py39_tree / "botocore").is_dir()
    if platform.system() != "Windows":  # Windows registers HOUDINI_PACKAGE_DIR instead
        for version in houdini_versions:
            package_file = (
                installation_path
                / f"houdini{version}"
                / "packages"
                / "deadline_submitter_for_houdini.json"
            )
            assert package_file.is_file()


@pytest.fixture(scope="session")
def user_installation(installer_path, tmp_path_factory):
    """Used for tests that just want to assert some facts around the install but do not modify"""
    tmp_path = tmp_path_factory.mktemp("install")
    yield _run_installer(installer_path, "user", tmp_path)


@pytest.fixture(scope="session")
def system_installation(installer_path, tmp_path_factory):
    """Used for tests that just want to assert some facts around the install but do not modify"""
    tmp_path = tmp_path_factory.mktemp("install")
    yield _run_installer(installer_path, "system", tmp_path)


@pytest.fixture(scope="function")
def per_test_user_installation(installer_path, tmp_path):
    """Used for tests that modify the installation"""
    yield _run_installer(installer_path, "user", tmp_path)


@pytest.fixture(scope="function")
def per_test_system_installation(installer_path, tmp_path):
    """Used for tests that modify the installation"""
    yield _run_installer(installer_path, "system", tmp_path)


@pytest.fixture(scope="function")
def uninstaller_path():
    uninstaller_path = Path("uninstall")
    if platform.system() == "Darwin":
        uninstaller_path = Path("uninstall.app", "Contents", "MacOS", "installbuilder.sh")
    elif platform.system() == "Windows":
        uninstaller_path = uninstaller_path.with_suffix(".exe")

    yield uninstaller_path


def test_default_location(installer_path: Path):
    """Ensures that the default output location reported by the installer is accurate.
       The help text will only show it for the default scope (user). Example help output:

    --prefix <prefix>                           Installation Directory
                                                Default: /home/<user>/DeadlineCloudForHoudiniSubmitter
    """
    # GIVEN
    default_install_location = Path("~/DeadlineCloudForHoudiniSubmitter").expanduser()
    default_pattern = r"Default: (.*)"
    location = None

    # WHEN
    text_mode = [] if sys.platform == "win32" else ["--mode", "text"]
    # Since windows doesn't have text mode, it'll pop-up a gui. We use the timeout to ensure it stops
    try:
        help_result = subprocess.run(
            [installer_path, *text_mode, "--help"], capture_output=True, text=True, timeout=7
        )
        assert (
            help_result.returncode == 0
        ), f"Installer exited with non-zero code: {help_result.returncode}"
        assert help_result.stdout is not None, "No stdout from --help"
        help_output = iter(help_result.stdout.splitlines())
    except subprocess.TimeoutExpired as e:
        assert e.stdout is not None, "No stdout from --help"
        # mypy/docs say this should be bytes, but was str?
        assert isinstance(e.stdout, str)
        help_output = iter(e.stdout.splitlines())

    # THEN
    while (line := next(help_output, None)) is not None:
        if line.strip().startswith("--prefix"):
            location = re.match(default_pattern, next(help_output, "").strip(), flags=re.IGNORECASE)
            break

    assert (
        location is not None
    ), f"Could not find default install location in help output:\n{help_result.stdout}"
    if platform.system() != "Windows":
        assert location.group(1) == default_install_location.as_posix()
    else:
        assert str(Path(location.group(1))) == str(default_install_location)


@pytest.mark.parametrize("install_type", ["user_installation", "system_installation"])
def test_tmp_directory_removed(install_type, request):
    """Test that the temporary directory used during installation is removed."""
    # GIVEN / WHEN / THEN
    install_path = request.getfixturevalue(install_type)
    tmp_dir = install_path / "tmp"
    assert not tmp_dir.exists(), f"Temporary directory {tmp_dir} was not removed after installation"


@pytest.mark.skipif(
    os.getenv("CODEBUILD_SRC_DIR") is None or os.getenv("IS_DEV_BUILD", "false").lower() == "true",
    reason="Only installers built with a license will not be evaluation mode",
)
@pytest.mark.skipif(
    sys.platform == "win32", reason="CLI usage for Windows does not make the eval text available"
)
def test_did_not_build_with_evaluation_mode(installer_path: Path, tmp_path: Path):
    """Tests to see if there's an evaluation version header from installbuilder.

    This is done by launching the installer, exiting before it completes, and checking the output
    does NOT contain a specific line entry. Unfortunately this is makes the test pretty fragile, but
    the behaviour has existed for years. If it exists it's expected to be the second line, but we check
    the top few lines that we're guaranteed to have in case it shifts a tiny bit.

    note: tmp_path is leveraged to ensure that the user's install is not messed with if the test does not
    behave correctly."""
    # GIVEN
    eval_text = r"Created with an evaluation version of InstallBuilder"
    output = []

    # WHEN
    proc = subprocess.Popen(
        [installer_path, "--mode", "text", "--prefix", tmp_path],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )

    try:
        # We want to fail the installer fast so that it doesn't proceed to install with the defaults
        proc.wait(0.5)
    except subprocess.TimeoutExpired:
        # expected behaviour due to the above wait happening before the installer finishes
        pass
    finally:
        proc.terminate()
        proc.kill()

    # THEN
    assert proc.stdout is not None
    # Example header from installbuilder
    """----------------------------------------------------------------------------
    Created with an evaluation version of InstallBuilder

    Welcome to the AWS Deadline Cloud for ... Submitter Setup Wizard.

    ----------------------------------------------------------------------------
    """
    output = [proc.stdout.readline().strip() for _ in range(6)]
    assert output

    for line in output:
        assert (
            eval_text not in line
        ), "Installer was detected to have been built with Evaluation mode"


@pytest.mark.skipif(platform.system() == "Windows", reason="Only run on Linux and MacOS")
class TestLinuxAndMacOS:
    def test_user_permissions(self, user_installation: Path):
        # GIVEN / WHEN / THEN
        self._validate_posix_permissions(user_installation)

    @pytest.mark.skipif(not _is_admin(), reason="Tests requires admin privileges")
    def test_system_permissions(self, system_installation):
        # GIVEN / WHEN / THEN
        self._validate_posix_permissions(system_installation)

    def _has_group_other_write(self, mode: int) -> bool:
        return bool(mode & (stat.S_IWGRP | stat.S_IWOTH))

    def _has_user_read_write(self, mode: int) -> bool:
        return bool(mode & (stat.S_IRUSR | stat.S_IWUSR))

    def _has_user_group_other_execute(self, mode: int) -> bool:
        return bool(mode & (stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH))

    def _validate_posix_permissions(self, installation_path: Path):
        # assists mypy type checking to ignore this on Windows
        assert sys.platform != "win32"
        # pwd is not available on Windows
        import pwd

        # GIVEN
        current_user = pwd.getpwuid(os.getuid())[0]  # type: ignore

        # WHEN
        bad_perms: defaultdict[Path, list[str]] = defaultdict(list)
        for entry in [installation_path, *installation_path.rglob("*")]:
            mode = stat.S_IMODE(entry.stat().st_mode)
            if self._has_group_other_write(mode):
                bad_perms[entry].append("should not have group/other write permissions")
            if not self._has_user_read_write(mode):
                bad_perms[entry].append("should have user read/write permissions")
            if entry.is_dir() and not self._has_user_group_other_execute(mode):
                bad_perms[entry].append("is a directory and should have execute permissions")
            if entry.owner() != current_user:  # type: ignore
                bad_perms[entry].append(f"is not owned by the '{current_user}'")

        error_message = [f"Found {len(bad_perms)} instance(s) of incorrect permissions"]
        for i, entry in enumerate(bad_perms):
            fmted_reasons = "\n  - ".join(reason for reason in bad_perms[entry])
            error_message.append(
                f"{i+1}. ({stat.S_IMODE(entry.stat().st_mode):o}) '{Path(*entry.parts[len(installation_path.parts):])!s:>3}'\n"
                f"  - {fmted_reasons}"
            )

        # THEN
        assert len(bad_perms) == 0, "\n".join(error_message)


@pytest.mark.skipif(platform.system() != "Windows", reason="Only run on Windows")
class TestWindows:
    def test_user_permissions(self, user_installation):
        # GIVEN / WHEN / THEN
        self._verify_windows_least_privilege(user_installation)

    def _running_in_container(self) -> bool:
        """
        Check to see if the cexecsvc service exists and is running
        to determine if we're running on a container.
        """
        # assists mypy type checking to ignore this on non-Windows
        assert sys.platform == "win32"
        import win32service
        import win32serviceutil

        try:
            service_status = win32serviceutil.QueryServiceStatus("cexecsvc")
            return service_status[1] == win32service.SERVICE_RUNNING
        except win32service.error:
            # Service doesn't exist, not on a container
            return False

    @pytest.mark.skipif(not _is_admin(), reason="Tests requires admin privileges")
    def test_system_permissions(self, system_installation):
        # GIVEN / WHEN / THEN
        self._verify_windows_least_privilege(system_installation)

    def _verify_windows_least_privilege(self, installation_path: Path):
        # assists mypy type checking to ignore this on non-Windows
        assert sys.platform == "win32"
        import ntsecuritycon
        import win32con
        import win32file
        import win32security

        # GIVEN
        windows_user = getpass.getuser()

        if self._running_in_container():
            # The admin group is different wehen running
            # in a container.
            admin_group = "ContainerAdministrator"
        else:
            admin_group = "Administrators"

        builtin_admin_group_sid, _, _ = win32security.LookupAccountName(None, admin_group)
        user_sid, _, _ = win32security.LookupAccountName(None, windows_user)

        # WHEN
        bad_perms: defaultdict[Path, list[str]] = defaultdict(list)
        for path in [installation_path, *installation_path.rglob("*")]:
            sd = win32security.GetFileSecurity(
                str(path),
                win32con.DACL_SECURITY_INFORMATION | win32con.OWNER_SECURITY_INFORMATION,
            )

            # Verify ownership
            owner_sid = sd.GetSecurityDescriptorOwner()
            if _is_admin():
                if builtin_admin_group_sid != owner_sid:
                    bad_perms[path].append(
                        f"Expected to be owned by '{admin_group}' but got '{win32security.LookupAccountSid(None, owner_sid)}'"
                    )
            elif user_sid != owner_sid:
                bad_perms[path].append(
                    f"Expected to be owned by '{win32security.LookupAccountSid(None, user_sid)}' but got '{win32security.LookupAccountSid(None, owner_sid)}'"
                )

            # Verify all ACEs
            dacl = sd.GetSecurityDescriptorDacl()
            if dacl.GetAceCount() != 3:
                bad_perms[path].append(f"Expected 3 ACEs, but was {dacl.GetAceCount()}")

            for ace in [dacl.GetAce(i) for i in range(dacl.GetAceCount())]:
                _ace_info, mask, sid = ace
                ace_type, ace_flags = _ace_info

                if sid not in [builtin_admin_group_sid, user_sid]:
                    continue
                if ace_type != ntsecuritycon.ACCESS_ALLOWED_ACE_TYPE:
                    bad_perms[path].append(
                        f"Expected ACE type {ntsecuritycon.ACCESS_ALLOWED_ACE_TYPE} but got {ace_type}"
                    )
                if (
                    path.is_dir()
                    and ace_flags
                    != ntsecuritycon.OBJECT_INHERIT_ACE | ntsecuritycon.CONTAINER_INHERIT_ACE
                ):
                    bad_perms[path].append(
                        f"Expected inheritance in ACE to be {ntsecuritycon.OBJECT_INHERIT_ACE | ntsecuritycon.CONTAINER_INHERIT_ACE} but got {ace_flags}"
                    )
                if mask != win32file.FILE_ALL_ACCESS:
                    bad_perms[path].append(
                        f"Expected only FILE_ALL_ACCESS ({win32file.FILE_ALL_ACCESS}) ACEs but got {mask}"
                    )

        error_message = [f"Found {len(bad_perms)} instance(s) of incorrect permissions"]
        for i, path in enumerate(bad_perms):
            fmted_reasons = "\n  - ".join(reason for reason in bad_perms[path])
            error_message.append(
                f"{i+1}. '{Path(*path.parts[len(installation_path.parts):])!s:>3}'\n"
                f"  - {fmted_reasons}"
            )

        # THEN
        assert len(bad_perms) == 0, "\n".join(error_message)


class TestUserInstall:
    def test_install(self, user_installation: Path):
        # GIVEN / WHEN / THEN
        _validate_files(user_installation)

    def test_uninstall(self, per_test_user_installation: Path, uninstaller_path: Path):
        # GIVEN / WHEN
        result = subprocess.run(
            [per_test_user_installation / uninstaller_path, "--mode", "unattended"]
        )

        # THEN
        assert result.returncode == 0

        # On Windows, the uninstall process will return before the uninstallation is complete.
        # If necessary, wait for up to 1 minute 40 seconds before timing out.
        if platform.system() == "Windows":
            for _ in range(10):
                if not per_test_user_installation.exists():
                    break
                time.sleep(10)
        assert not per_test_user_installation.exists()


@pytest.mark.skipif(not _is_admin(), reason="Tests requires admin privileges")
class TestSystemInstall:
    def test_install(self, system_installation: Path):
        # GIVEN / WHEN / THEN
        _validate_files(system_installation)

    def test_uninstall(self, per_test_system_installation: Path, uninstaller_path: Path):
        # GIVEN / WHEN
        result = subprocess.run(
            [per_test_system_installation / uninstaller_path, "--mode", "unattended"],
            capture_output=True,
            text=True,
        )

        # THEN
        assert result.returncode == 0

        # On Windows, the uninstall process will return before the uninstallation is complete.
        # If necessary, wait for up to 1 minute 40 seconds before timing out.
        if platform.system() == "Windows":
            for _ in range(10):
                if not per_test_system_installation.exists():
                    break
                time.sleep(10)
        assert not per_test_system_installation.exists()


@pytest.mark.skipif(
    os.getenv("CODEBUILD_SRC_DIR") is None or os.getenv("IS_DEV_BUILD", "false").lower() == "true",
    reason="Only installers built internally will be signed",
)
class TestVerifySigning:
    @pytest.mark.skipif(platform.system() != "Windows", reason="Only run on Windows")
    def test_windows_signing(self, installer_path):
        r"""Assumes that the Windows SDK is installed so we can find signtool:
            C:/Program Files*/Windows Kits/*/bin/*/x64/signtool.exe
        Example success:

            Index  Algorithm  Timestamp
            ========================================
            0      sha256     Authenticode

            Successfully verified: C:\*.exe

        Example failure:

            Index  Algorithm  Timestamp
            ========================================
            SignTool Error: No signature found.

            Number of errors: 1
        """
        # GIVEN
        # Check PATH, then SDK installation location
        signtool = shutil.which("signtool")
        if not signtool:
            signtool = next(
                glob.iglob("C:/Program Files*/Windows Kits/*/bin/*/x64/signtool.exe"), None
            )
        assert signtool, "signtool not found in expected location"

        # WHEN
        result = subprocess.run(
            [signtool, "verify", "/pa", installer_path], capture_output=True, text=True
        )

        # THEN
        assert "SignTool Error:" not in result.stderr, "signtool did not succeed"
        assert result.returncode == 0
        assert "Successfully verified:" in result.stdout

    @pytest.mark.skipif(platform.system() != "Linux", reason="Only run on Linux")
    def test_linux_signing(self, installer_path):
        """Assumes that gpg is on the PATH, and that the public key has already been imported"""
        # GIVEN
        gpg = shutil.which("gpg")
        assert gpg, "gpg not found in PATH"

        # WHEN
        result = subprocess.run(
            [gpg, "--verify", f"{installer_path}.sig", installer_path],
            capture_output=True,
            text=True,
        )

        # THEN
        assert (
            "Can't check signature: No public key" not in result.stderr
        ), "Missing Public Key in keyring"
        assert result.returncode == 0, "Code signing validation failed"
        # gpg shoves the success message into stderr for some reason
        # This matches what customers are told to do via the public docs:
        #   https://docs.aws.amazon.com/deadline-cloud/latest/userguide/submitter.html#verify-installer
        assert (
            'Good signature from "AWS Deadline Cloud <aws-deadline@amazon.com>"' in result.stderr
        ), "Signing succeeded, but did not match docs instructions"

    @pytest.mark.skipif(platform.system() != "Darwin", reason="Only run on MacOS")
    def test_macos_signing(self, installer_path):
        """Tests that the relevant files are signed on MacOS. Assumes codesign and spectl are on the PATH

        Leverages codesign to check signing, and spctl to verify that MacOS does not complain about running it
        """
        # GIVEN
        codesign = shutil.which("codesign")
        spctl = shutil.which("spctl")
        assert codesign, "codesign not found in PATH"
        assert spctl, "spctl not found in PATH"

        # WHEN / THEN
        codesign_result = subprocess.run(
            [codesign, "--verify", "--deep", "--verbose", installer_path],
            capture_output=True,
            text=True,
        )
        assert (
            "code object is not signed at all" not in codesign_result.stdout
        ), "The file is not signed"
        assert codesign_result.returncode == 0

        # WHEN / THEN
        spctl_result = subprocess.run(
            [spctl, "--verbose", "--assess", "--type", "execute", installer_path],
            capture_output=True,
            text=True,
        )
        assert (
            "rejected" not in spctl_result.stderr
        ), "MacOS will not allow this file to be executed"
        assert spctl_result.returncode == 0
        # success message is sent to stderr
        assert "accepted" in spctl_result.stderr, "File was not accepted by MacOS"


# A Houdini build number no real install uses, so the fake installs below can't be real ones.
_FAKE_BUILDS = ("19.5.990", "19.5.991")


def _fake_houdini_packages_dir(build: str) -> Path:
    """Where a SideFX install of ``build`` keeps its packages folder on this OS."""
    if platform.system() == "Darwin":
        return Path(
            f"/Applications/Houdini/Houdini{build}/Frameworks/Houdini.framework"
            "/Versions/Current/Resources/packages"
        )
    return Path(f"/opt/hfs{build}/packages")


def _fake_houdini_install_root(build: str) -> Path:
    """The top folder of a fake install of ``build``, which the test deletes afterwards."""
    if platform.system() == "Darwin":
        return Path(f"/Applications/Houdini/Houdini{build}")
    return Path(f"/opt/hfs{build}")


@pytest.fixture
def fake_houdini_19_5_installs():
    """Two side-by-side Houdini 19.5 installs, with no /opt/hfs19.5 link, removed afterwards."""
    dirs = [_fake_houdini_packages_dir(build) for build in _FAKE_BUILDS]
    for packages_dir in dirs:
        packages_dir.mkdir(parents=True)
    yield dirs
    for build in _FAKE_BUILDS:
        shutil.rmtree(_fake_houdini_install_root(build), ignore_errors=True)


@pytest.mark.skipif(not _is_admin(), reason="Tests requires admin privileges")
@pytest.mark.skipif(platform.system() == "Windows", reason="Only run on Linux and MacOS")
def test_system_install_copies_the_package_file_into_every_houdini_install_found(
    installer_path: Path, tmp_path: Path, fake_houdini_19_5_installs
):
    """A system install with no package folder given finds each real Houdini 19.5 install.

    The /opt/hfs19.5 link SideFX doesn't always create is missing, and two builds are installed
    side by side. Each gets the package file, and no packages folder is made where no install is.
    """
    # GIVEN
    unlinked_dir = Path("/opt/hfs19.5/packages")
    had_unlinked_dir = unlinked_dir.exists()

    # WHEN
    subprocess.run(
        [
            installer_path,
            "--mode",
            "unattended",
            "--installscope",
            "system",
            "--prefix",
            tmp_path / "dne",
            "--enable-components",
            "deadline_cloud_for_houdini,houdini_19_5",
        ],
        check=True,
    )

    # THEN
    for packages_dir in fake_houdini_19_5_installs:
        assert (packages_dir / "deadline_submitter_for_houdini.json").is_file()
    if platform.system() == "Linux" and not had_unlinked_dir:
        assert not unlinked_dir.exists()


@pytest.mark.skipif(platform.system() == "Windows", reason="Only run on Linux and MacOS")
@pytest.mark.parametrize(
    "package_dir_given",
    [False, True],
    ids=["no_package_folder_given", "package_folder_given_as_the_gui_does"],
)
def test_user_install_warns_for_a_houdini_version_that_is_not_installed_and_still_writes_it(
    installer_path: Path, tmp_path: Path, package_dir_given: bool
):
    """A user install of a Houdini version that isn't installed warns, and still writes its copy.

    The copy goes in the given package folder, or the user preferences folder when none is given,
    so the version loads the submitter once it is installed. The GUI always fills the package
    folder in, so a given folder must warn too. A fresh HOME holds no earlier install that could
    hide a failed one.
    """
    # GIVEN: a new HOME, no HOUDINI_USER_PREF_DIR, and a Houdini build no machine has
    home = tmp_path / "home"
    home.mkdir()
    env = {k: v for k, v in os.environ.items() if k != "HOUDINI_USER_PREF_DIR"}
    env["HOME"] = str(home)
    if package_dir_given:
        packages_dir = tmp_path / "given_packages"
        package_dir_args = ["--houdini-19-5-package-dir", str(packages_dir)]
    elif platform.system() == "Darwin":
        packages_dir = home / "Library" / "Preferences" / "houdini" / "19.5" / "packages"
        package_dir_args = []
    else:
        packages_dir = home / "houdini19.5" / "packages"
        package_dir_args = []
    assert not any(Path("/opt").glob("hfs19.5*")) and not any(
        Path("/Applications/Houdini").glob("Houdini19.5*")
    ), "This test needs a machine with no Houdini 19.5 installed"

    # WHEN
    result = subprocess.run(
        [
            installer_path,
            "--mode",
            "unattended",
            "--installscope",
            "user",
            "--prefix",
            tmp_path / "dne",
            "--enable-components",
            "deadline_cloud_for_houdini,houdini_19_5",
            *package_dir_args,
        ],
        env=env,
        capture_output=True,
        text=True,
    )

    # THEN
    assert result.returncode == 0, result.stdout + result.stderr
    assert (packages_dir / "deadline_submitter_for_houdini.json").is_file()
    assert "Houdini 19.5 wasn't found in" in result.stdout + result.stderr
