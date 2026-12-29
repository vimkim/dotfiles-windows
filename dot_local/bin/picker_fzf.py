#!/usr/bin/env python3
"""Run fzf with a managed temp JSON preview index and guaranteed Ctrl-C cleanup."""

import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile


STATUS_CONTROL_C_EXIT = 0xC000013A


def main():
    fzf = shutil.which("fzf")
    if not fzf:
        print("picker-fzf: fzf is required; install fzf and retry.", file=sys.stderr)
        return 127

    payload = json.load(sys.stdin)
    records = payload["records"]
    rows = payload["rows"]
    nu_exe = payload["nu_exe"]
    preview_script = payload["preview_script"]
    fzf_args = payload["fzf_args"]

    interrupted = False

    def handle_sigint(_signum, _frame):
        nonlocal interrupted
        interrupted = True

    previous_handler = signal.signal(signal.SIGINT, handle_sigint)
    descriptor, index_file = tempfile.mkstemp(prefix="picker-", suffix=".json")
    result = None
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(records, stream, ensure_ascii=False)
        # Generated indices enter cmd.exe. Ref names and paths remain JSON data.
        preview = f'"{nu_exe}" --no-config-file "{preview_script}" "{index_file}" {{1}}'
        # Keep stderr attached to the console so Windows fzf honors --height instead of falling back to fullscreen.
        result = subprocess.run(
            [fzf, *fzf_args, "--preview", preview],
            input=rows.encode("utf-8"),
            stdout=subprocess.PIPE,
            env={**os.environ, "SHELL": "cmd.exe"},
        )
    except KeyboardInterrupt:
        return 130
    finally:
        Path(index_file).unlink(missing_ok=True)
        signal.signal(signal.SIGINT, previous_handler)

    if interrupted or result.returncode == STATUS_CONTROL_C_EXIT or (result.returncode == 130 and sys.stderr.isatty()):
        return 130
    if result.returncode in (1, 130):
        return 0
    if result.returncode != 0:
        print(f"fzf exited with status {result.returncode}", file=sys.stderr)
        return result.returncode

    sys.stdout.buffer.write(result.stdout)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
