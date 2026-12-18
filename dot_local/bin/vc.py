#!/usr/bin/env python3
"""Pick a file with fd/fzf and open it in the configured editor."""

import argparse
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys

from file_picker import file_choices, pick_file, relative_display_path


def _strip_matching_quotes(token):
    if len(token) >= 2 and token[0] == token[-1] and token[0] in ('"', "'"):
        return token[1:-1]
    return token


def resolve_editor():
    """Return the editor command and initial arguments from EDITOR/VISUAL."""
    raw = (os.environ.get("EDITOR") or os.environ.get("VISUAL") or "").strip()
    if not raw:
        return [shutil.which("nvim") or "notepad.exe"]
    resolved = shutil.which(raw)
    if resolved:
        return [resolved]
    if Path(raw).is_file():
        return [raw]
    tokens = [_strip_matching_quotes(token) for token in shlex.split(raw, posix=False)]
    tokens = [token for token in tokens if token]
    if not tokens:
        return [shutil.which("nvim") or "notepad.exe"]
    executable = shutil.which(tokens[0]) or tokens[0]
    return [executable, *tokens[1:]]


def editor_target_path(selected):
    """Prefer a path relative to cwd when inside cwd, keeping flags safe."""
    try:
        rel = os.path.relpath(selected, os.path.abspath(os.getcwd()))
    except ValueError:
        return selected
    if rel == ".." or rel.startswith(".." + os.sep):
        return selected
    if rel.startswith("-"):
        return os.path.join(".", rel)
    return rel


def ignore_flags(max_depth, no_ignore, respect_ignore):
    """Return (no_ignore, no_ignore_vcs) for fd based on depth and flags."""
    if respect_ignore:
        return False, False
    if no_ignore:
        return True, False
    if max_depth == 1:
        return True, False
    return False, True


def main(argv=None):
    """Parse arguments, pick a file, and launch the editor."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query", nargs="*", default=[], help="initial fzf query")
    parser.add_argument("-d", "--max-depth", type=int, default=1, help="maximum search depth (default: 1)")
    parser.add_argument("--dir", default=".", help="directory to search (default: current)")
    parser.add_argument("--no-hidden", action="store_true", help="exclude hidden files")
    ignore_group = parser.add_mutually_exclusive_group()
    ignore_group.add_argument(
        "--no-ignore", action="store_true",
        help="bypass all ignore files (.gitignore, .ignore, .fdignore)",
    )
    ignore_group.add_argument(
        "--respect-ignore", action="store_true",
        help="respect .gitignore, .ignore, and .fdignore",
    )
    parser.add_argument("--list", action="store_true", help="list relative paths without opening fzf or editor")
    parser.add_argument("--json", action="store_true", help="emit JSON output with --list")
    args = parser.parse_args(argv)

    if args.max_depth < 1:
        parser.error("max-depth must be positive")

    no_ignore, no_ignore_vcs = ignore_flags(args.max_depth, args.no_ignore, args.respect_ignore)
    root = Path(os.path.abspath(os.path.expanduser(args.dir)))
    choices = file_choices(
        root,
        max_depth=args.max_depth,
        hidden=not args.no_hidden,
        no_ignore=no_ignore,
        no_ignore_vcs=no_ignore_vcs,
    )

    if args.list:
        shown = [relative_display_path(path, root) for path, _stat in choices]
        if args.json:
            print(json.dumps(shown))
        elif shown:
            print("\n".join(shown))
        return 0

    if not choices:
        return 0

    status, selected = pick_file(choices, " ".join(args.query), root=root)
    if status in (1, 130) or not selected:
        return 0
    if status:
        return status

    completed = subprocess.run([*resolve_editor(), editor_target_path(selected)], check=False)
    return completed.returncode


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        raise SystemExit(130)
    except (OSError, RuntimeError, ValueError) as error:
        print(f"vc: {error}", file=sys.stderr)
        raise SystemExit(2)
