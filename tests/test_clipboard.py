import subprocess
from types import SimpleNamespace

import pytest

from repoclue import clipboard


@pytest.fixture
def ran(monkeypatch):
    """Record what would have run, instead of touching the real clipboard."""
    calls = []

    def fake_run(command, **options):
        calls.append((command, options["input"]))
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr(clipboard.shutil, "which", lambda name: name)
    monkeypatch.delenv("SSH_CONNECTION", raising=False)
    return calls


def test_windows_uses_the_full_path(monkeypatch, ran):
    monkeypatch.setattr(clipboard.sys, "platform", "win32")
    monkeypatch.setenv("SYSTEMROOT", r"C:\Windows")
    assert clipboard.copy("git clone x")
    command, sent = ran[0]
    assert command[0].startswith(r"C:\Windows") and command[0].endswith("clip.exe")
    assert sent == b"git clone x"


def test_macos(monkeypatch, ran):
    monkeypatch.setattr(clipboard.sys, "platform", "darwin")
    assert clipboard.copy("x") and ran[0][0] == ["/usr/bin/pbcopy"]


def test_linux_without_a_desktop_or_over_ssh_says_no(monkeypatch, ran):
    monkeypatch.setattr(clipboard.sys, "platform", "linux")
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    assert not clipboard.copy("x")
    monkeypatch.setenv("DISPLAY", ":0")
    assert clipboard.copy("x")
    monkeypatch.setenv("SSH_CONNECTION", "1")
    assert not clipboard.copy("x")


def test_a_program_that_hangs_or_fails_says_no(monkeypatch, ran):
    monkeypatch.setattr(clipboard, "_program", lambda: ["copier"])

    def hang(*_, **__):
        raise subprocess.TimeoutExpired("copier", 3)

    monkeypatch.setattr(subprocess, "run", hang)
    assert not clipboard.copy("x")
