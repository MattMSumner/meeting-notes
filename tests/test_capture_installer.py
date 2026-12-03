import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

CAPTURE = Path(__file__).resolve().parents[1] / "capture"

# All external install commands run against scratch bundles, including the executable's check.
COMMAND = r"""
import json
import os
import signal
import subprocess
import sys
from pathlib import Path

name = Path(sys.argv[0]).name
args = sys.argv[1:]
root = Path(os.environ["INSTALL_TEST_ROOT"])
app = root / "build/NotesCapture.app"
version = app / "version"
with (root / "events").open("a") as log:
    log.write(json.dumps([name, args, version.read_text() if version.exists() else None]) + "\n")
failures = os.environ.get("INSTALL_TEST_FAIL", "").split(",")

def fail(point):
    if point in failures:
        print("synthetic failure: " + point, file=sys.stderr)
        sys.exit(17)

if name == "security":
    fail("identity")
    print('1) TEST "' + (os.environ.get("SIGN_IDENTITY") or "meeting-notes local signing") + '"')
elif name == "swift":
    if "--show-bin-path" in args:
        print(root / "release with spaces")
    fail("bin-path" if "--show-bin-path" in args else "build")
elif name == "codesign":
    bundle = Path(args[-1])
    assert bundle.name == "NotesCapture.app" and bundle != app
    assert (bundle / "Contents/Info.plist").is_file()
    assert (bundle / "Contents/MacOS/notes-capture").is_file()
    if "--verify" in args:
        assert (bundle / "signed").is_file()
        fail("verify")
    else:
        fail("sign")
        (bundle / "signed").write_text(args[args.index("--sign") + 1])
        (bundle / "version").write_text("new")
elif name == "register with spaces":
    assert args == ["-f", "build/NotesCapture.app"]
    if "terminate" in failures and version.read_text() == "new":
        os.kill(os.getppid(), signal.SIGTERM)
        sys.exit(0)
    fail("register" if version.read_text() == "new" else "register-old")
elif name == "check":
    assert args == ["check"]
    assert version.read_text() == "new" and (app / "signed").is_file()
    fail("check")
elif name == "cp":
    fail("copy-plist" if Path(args[0]).name == "Info.plist" else "copy-binary")
    sys.exit(subprocess.call(["/bin/cp", *args]))
elif name == "mv":
    source = Path(args[0])
    point = "backup" if source == Path("build/NotesCapture.app") else (
        "restore" if source.name == "previous.app" else "publish"
    )
    fail(point)
    result = subprocess.call(["/bin/mv", *args])
    fail(point + "-after-move")
    sys.exit(result)
elif name == "rm":
    if args[-1] == "build/NotesCapture.app":
        fail("remove-new")
    sys.exit(subprocess.call(["/bin/rm", *args]))
else:
    raise AssertionError(name)
"""


@dataclass
class Installer:
    root: Path
    env: dict[str, str]

    @property
    def app(self) -> Path:
        return self.root / "build/NotesCapture.app"

    def existing_app(self) -> None:
        (self.app / "Contents/MacOS").mkdir(parents=True)
        (self.app / "Contents/MacOS/notes-capture").write_text("previous executable")
        (self.app / "version").write_text("old")
        (self.app / "signed").write_text("previous signature")

    def run(self, *args: str, fail: str = "") -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["/bin/sh", str(self.root / "install.sh"), *args],
            cwd=self.root.parent,
            env={**self.env, "INSTALL_TEST_FAIL": fail},
            capture_output=True,
            text=True,
            timeout=20,
        )

    def events(self) -> list[tuple[str, list[str], str | None]]:
        return [tuple(json.loads(line)) for line in (self.root / "events").read_text().splitlines()]

    def assert_old_app(self) -> None:
        assert (self.app / "version").read_text() == "old"
        assert (self.app / "signed").read_text() == "previous signature"
        assert (self.app / "Contents/MacOS/notes-capture").read_text() == "previous executable"

    def assert_clean(self) -> None:
        assert list((self.root / "build").iterdir()) == ([self.app] if self.app.exists() else [])


@pytest.fixture
def installer(tmp_path: Path) -> Installer:
    root = tmp_path / "capture with spaces"
    root.mkdir()
    shutil.copyfile(CAPTURE / "install.sh", root / "install.sh")
    shutil.copyfile(CAPTURE / "Info.plist", root / "Info.plist")
    (root / "build").mkdir()
    release = root / "release with spaces"
    release.mkdir()
    executable = release / "notes-capture"
    executable.write_text('#!/bin/sh\nexec check "$@"\n')
    executable.chmod(0o700)
    commands = root / "fake tools"
    commands.mkdir()
    for name in [
        "security",
        "swift",
        "codesign",
        "register with spaces",
        "check",
        "cp",
        "mv",
        "rm",
    ]:
        command = commands / name
        command.write_text(f"#!{sys.executable}\n{COMMAND}")
        command.chmod(0o700)
    (root / "events").touch()
    return Installer(
        root,
        {
            **os.environ,
            "PATH": f"{commands}:/usr/bin:/bin",
            "CAPTURE_LSREGISTER": str(commands / "register with spaces"),
            "INSTALL_TEST_ROOT": str(root),
            "SIGN_IDENTITY": "synthetic local signing",
        },
    )


@pytest.mark.parametrize("existing", [False, True])
def test_installer_prepares_signed_app_before_replacing_it(installer: Installer, existing: bool):
    if existing:
        installer.existing_app()
    result = installer.run()
    assert result.returncode == 0, result.stderr
    assert (installer.app / "version").read_text() == "new"
    assert (installer.app / "signed").read_text() == "synthetic local signing"
    assert (installer.app / "Contents/Info.plist").read_bytes() == (
        CAPTURE / "Info.plist"
    ).read_bytes()
    events = installer.events()
    signing = [event for event in events if event[0] == "codesign"]
    assert len(signing) == 2 and "--verify" in signing[1][1]
    assert all(event[2] == ("old" if existing else None) for event in signing)
    assert [name for name, _, _ in events][-3:] == ["register with spaces", "check", "rm"]
    assert f"Installed {installer.app}" in result.stdout
    installer.assert_clean()


def test_skip_check_still_builds_verifies_and_registers(installer: Installer):
    installer.existing_app()
    result = installer.run("--skip-check", fail="check")
    assert result.returncode == 0, result.stderr
    names = [name for name, _, _ in installer.events()]
    assert names.count("swift") == 2 and names.count("codesign") == 2
    assert "register with spaces" in names and "check" not in names
    assert (installer.app / "version").read_text() == "new"
    installer.assert_clean()


@pytest.mark.parametrize(
    "failure", ["identity", "build", "bin-path", "copy-plist", "copy-binary", "sign", "verify"]
)
@pytest.mark.parametrize("existing", [False, True])
def test_preparation_failure_leaves_installation_untouched(
    installer: Installer, failure: str, existing: bool
):
    if existing:
        installer.existing_app()
    result = installer.run(fail=failure)
    assert result.returncode != 0
    if existing:
        installer.assert_old_app()
    else:
        assert not installer.app.exists()
    assert "check" not in [name for name, _, _ in installer.events()]
    installer.assert_clean()


@pytest.mark.parametrize("failure", ["backup", "backup-after-move"])
def test_failed_backup_move_preserves_previous_app(installer: Installer, failure: str):
    installer.existing_app()
    result = installer.run(fail=failure)
    assert result.returncode != 0
    installer.assert_old_app()
    installer.assert_clean()


@pytest.mark.parametrize("failure", ["publish", "publish-after-move", "register", "check"])
@pytest.mark.parametrize("existing", [False, True])
def test_failed_install_rolls_back_and_cleans_up(
    installer: Installer, failure: str, existing: bool
):
    if existing:
        installer.existing_app()
    result = installer.run(fail=failure)
    assert result.returncode != 0
    assert f"synthetic failure: {failure}" in result.stderr
    if existing:
        installer.assert_old_app()
        assert installer.events()[-2][0] == "register with spaces"
        assert installer.events()[-2][2] == "old"
        assert "restored" in result.stderr
    else:
        assert not installer.app.exists()
        assert "no previous installation" in result.stderr
    installer.assert_clean()


@pytest.mark.parametrize("failure", ["restore", "remove-new"])
def test_rollback_failure_retains_previous_app_and_reports_recovery_path(
    installer: Installer, failure: str
):
    installer.existing_app()
    result = installer.run(fail=f"register,{failure}")
    assert result.returncode != 0
    backups = list((installer.root / "build").glob("*/previous.app"))
    assert len(backups) == 1
    assert (backups[0] / "version").read_text() == "old"
    assert (backups[0] / "signed").read_text() == "previous signature"
    assert str(backups[0]) in result.stderr


def test_failed_registration_of_restored_app_keeps_previous_bytes(installer: Installer):
    installer.existing_app()
    result = installer.run(fail="check,register-old")
    assert result.returncode != 0
    installer.assert_old_app()
    assert "registration failed" in result.stderr
    installer.assert_clean()


@pytest.mark.parametrize("registration_failure", ["", ",register-old"])
def test_failed_restore_move_after_rename_registers_and_reports_restored_app(
    installer: Installer, registration_failure: str
):
    installer.existing_app()
    result = installer.run(fail=f"register,restore-after-move{registration_failure}")
    assert result.returncode == 17
    installer.assert_old_app()
    registrations = [event for event in installer.events() if event[0] == "register with spaces"]
    assert [event[2] for event in registrations] == ["new", "old"]
    assert f"Previous installation restored at {installer.app}." in result.stderr
    assert "previous.app" not in result.stderr
    if registration_failure:
        assert "registration failed" in result.stderr
    installer.assert_clean()


def test_termination_after_publication_restores_previous_app(installer: Installer):
    installer.existing_app()
    result = installer.run(fail="terminate")
    assert result.returncode == 143
    installer.assert_old_app()
    installer.assert_clean()


@pytest.mark.parametrize("identity", [None, "", "synthetic [signing] $(not-a-command)"])
def test_signing_identity_uses_existing_default_and_literal_override(
    installer: Installer, identity: str | None
):
    installer.env.pop("SIGN_IDENTITY")
    if identity is not None:
        installer.env["SIGN_IDENTITY"] = identity
    result = installer.run("--skip-check")
    assert result.returncode == 0, result.stderr
    assert (installer.app / "signed").read_text() == (identity or "meeting-notes local signing")
    installer.assert_clean()


@pytest.mark.parametrize("args", [("--unknown",), ("--skip-check", "extra")])
def test_unknown_arguments_fail_before_installing(installer: Installer, args: tuple[str, ...]):
    installer.existing_app()
    result = installer.run(*args)
    assert result.returncode == 2
    assert "Usage:" in result.stderr
    assert installer.events() == []
    installer.assert_old_app()
    installer.assert_clean()
