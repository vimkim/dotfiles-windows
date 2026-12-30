#!/usr/bin/env python3
"""Open the scrollback of the focused or specified hc terminal in an editor."""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import sys
import tempfile


def run_hc_read(target: str, lines: int, env: dict[str, str]) -> subprocess.CompletedProcess[bytes]:
    hc = shutil.which("hc") or "hc"
    return subprocess.run(
        [hc, "read", "--lines", str(lines), target],
        capture_output=True,
        env=env,
        check=False,
    )


def resolve_editor() -> list[str] | None:
    for var in ("VISUAL", "EDITOR"):
        raw = os.environ.get(var, "").strip()
        if not raw:
            continue
        try:
            parts = shlex.split(raw, posix=(os.name != "nt"))
        except ValueError:
            parts = [raw]
        if parts and shutil.which(parts[0]):
            return parts
    candidates = ("nvim", "vim", "vi", "notepad.exe") if os.name == "nt" else ("nvim", "vim", "vi", "less")
    for candidate in candidates:
        found = shutil.which(candidate)
        if found:
            return [found]
    return None


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    target = (args[0] if args else "").strip()
    if not target:
        focused = os.environ.get("HC_FOCUSED_TERMINAL", "").strip()
        if focused:
            machine = os.environ.get("HC_FOCUSED_MACHINE", "").strip()
            target = f"{machine}/{focused}" if (machine and "/" not in focused) else focused
        else:
            target = os.environ.get("HC_TERMINAL_ID", "").strip()
    if not target:
        print("hc-edit-scrollback: target terminal is not set", file=sys.stderr)
        return 1

    env = dict(os.environ)
    if not env.get("HC_SOCKET") and env.get("HC_TERMINAL_SOCKET"):
        env["HC_SOCKET"] = env["HC_TERMINAL_SOCKET"]

    result = run_hc_read(target, 5000, env)
    if result.returncode != 0:
        result = run_hc_read(target, 0, env)
    if result.returncode != 0:
        print(f"hc-edit-scrollback: failed to read {target}", file=sys.stderr)
        return 1

    editor = resolve_editor()
    if not editor:
        print("hc-edit-scrollback: no editor found", file=sys.stderr)
        return 1

    exe_name = os.path.basename(editor[0]).lower()
    fd, path = tempfile.mkstemp(prefix="hc-scrollback-", suffix=".txt")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(result.stdout)
        cmd = list(editor)
        if exe_name in ("nvim", "nvim.exe", "vim", "vim.exe", "vi", "vi.exe"):
            cmd.append("+")
        cmd.append(path)
        return subprocess.call(cmd)
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
