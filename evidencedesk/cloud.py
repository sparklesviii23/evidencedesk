"""Operator-only CLI. All storage traffic originates on the host running EvidenceDesk."""
from __future__ import annotations

import getpass
import hashlib
import io
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tarfile
import tempfile


def _remote(value):
    name, sep, folder = value.partition(":")
    if (not sep or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]+", name)
            or any(not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_. -]*", part)
                   for part in folder.split("/") if folder)):
        raise ValueError("use a named rclone remote and relative folder, e.g. drive:EvidenceDesk")
    return value


def _transfer(src, dest):
    try:
        # Keep provider errors (which may contain account URLs) out of job logs.
        subprocess.run(["rclone", "copyto", "--immutable", "--retries", "2", src, dest],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=1800)
    except FileNotFoundError:
        raise ValueError("install rclone on the execution host") from None
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
        raise ValueError("rclone transfer failed. Check the named remote, permissions and path.") from None


def _password(confirm=False):
    secret = os.environ.get("EVIDENCEDESK_BACKUP_PASSWORD")
    if not secret:
        secret = getpass.getpass("Project password: ")
        if confirm and secret != getpass.getpass("Again: "):
            raise ValueError("passwords differ")
    if not secret:
        raise ValueError("empty password")
    return secret


def _digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def backup(review, destination, texts="open", plain=False):
    from . import service
    folder = _remote(destination)
    folder += "EvidenceDesk/" if folder.endswith(":") else "/"
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "project.evidence"
        result = service.export_project(review, str(path), None if plain else _password(True), texts)
        key = _digest(path)
        remote = folder + key + ".evidence"
        _transfer(str(path), remote)
        return {k: result[k] for k in ("bytes", "texts", "texts_left_out", "encrypted")} | {"remote": remote}


def restore(remote):
    from . import service
    name = _remote(remote).split(":")[1].split("/")[-1]
    if not re.fullmatch("[0-9a-f]{64}[.]evidence", name):
        raise ValueError("use the full path printed by backup")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / name
        _transfer(remote, str(path))
        if _digest(path) != name[:-9]:
            raise ValueError("download failed checksum verification")
        with path.open("rb") as f:
            encrypted = f.read(9) == b"EVIDENCE1"
        return service.import_project(path=str(path), password=_password() if encrypted else None)


def _package():
    """Only committed package files and the Python distribution's own pip wheel."""
    root = Path(__file__).resolve().parents[1]
    if not (root / "pyproject.toml").exists() or not (root / ".git").exists():
        raise ValueError("run vm install from an editable EvidenceDesk Git checkout")
    payload = io.BytesIO(subprocess.check_output(
        ["git", "-C", str(root), "archive", "--format=tar", "HEAD", "pyproject.toml", "evidencedesk"]))
    try:
        import ensurepip
    except ImportError:
        return payload.getvalue()
    wheel = next((Path(ensurepip.__file__).parent / "_bundled").glob("pip-*.whl"), None)
    if wheel:
        with tarfile.open(fileobj=payload, mode="a") as tar:
            tar.add(wheel, arcname="pip.whl")
    return payload.getvalue()


def vm(profile, args, folder, config=None):
    """Use a verified OpenSSH profile. Stdio stays usable for a remote MCP client."""
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", profile):
        raise ValueError("expected an SSH profile name")
    if not re.fullmatch(r"/[a-zA-Z0-9_./-]+", folder) or ".." in folder.split("/"):
        raise ValueError("use an absolute VM directory")
    prompt = args and args[0] in {"open", "backup", "restore", "pack", "set-credential"} and sys.stdin.isatty()
    ssh = ["ssh", "-tt" if prompt else "-T", "-o", "BatchMode=yes", "-o", "ForwardAgent=no", "-o", "StrictHostKeyChecking=yes"]
    if config:
        ssh += ["-F", config]
    ssh.append(profile)
    install = args == ["install"]
    if install:
        cmd = f"""set -eu
umask 077
mkdir -p {folder}
cd {folder}
mkdir -p private
tar -xf -
if [ -f pip.whl ]; then
    python3 -m venv --without-pip .venv
    PYTHONPATH="$PWD/pip.whl" .venv/bin/python -m pip install -e .
else
    python3 -m venv .venv
    .venv/bin/python -m pip install -e .
fi"""
        return subprocess.run([*ssh, cmd], input=_package()).returncode
    if not args or args[0] == "vm":
        raise ValueError("provide install or an EvidenceDesk command")
    cmd = f"""set -eu
umask 077
cd {folder}
export EVIDENCEDESK_HOME="$PWD/private/home"
if [ -f private/rclone.conf ]; then export RCLONE_CONFIG="$PWD/private/rclone.conf"; fi
exec .venv/bin/evidencedesk {shlex.join(args)}"""
    return subprocess.run([*ssh, cmd]).returncode
