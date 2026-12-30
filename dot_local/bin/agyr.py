#!/usr/bin/env python3
"""Pick a saved agy conversation with fzf and resume it (agy -r <id>).

Ctrl-R rotates the filter, like atuin:
  dir    -> conversations started in the current directory
  repo   -> started anywhere under the current git repository root
  global -> everything except herdr-commander batch conversations
  all    -> everything
Opens in the first of dir, repo, global that has a match.
"""

from __future__ import annotations

import contextlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import urllib.parse

MODES = ("dir", "repo", "global", "all")
STATUS_CONTROL_C_EXIT = 0xC000013A
GIT_TIMEOUT_SECONDS = 1.0
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
UUID_LINE_RE = re.compile(
    r"^([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\s+(.+)$",
    re.IGNORECASE,
)
DRIVE_PREFIX_RE = re.compile(r"^/[A-Za-z]:")

USAGE = """usage: agyr [AGY_ARGS...]

Pick a saved Antigravity CLI conversation with fzf and resume it:
  agy -r <conversation_id> [AGY_ARGS...]

Ctrl-R rotates filter modes: dir -> repo -> global -> all.
Set AGYR_QUERY to prefill the fzf search query.
"""


def default_db_path() -> Path:
    override = os.environ.get("AGYR_DB", "").strip()
    if override:
        return Path(override)
    return Path.home() / ".gemini" / "antigravity-cli" / "conversation_summaries.db"


def default_batch_dir() -> Path:
    return Path.home() / ".local" / "state" / "herdr-commander" / "batches"


def decode_workspace_uri(raw_uris: str) -> str:
    if not raw_uris:
        return ""
    try:
        items = json.loads(raw_uris)
    except json.JSONDecodeError:
        return ""
    if not isinstance(items, list) or not items or not isinstance(items[0], str):
        return ""
    uri = items[0].strip()
    if not uri:
        return ""
    if uri.lower().startswith("file://"):
        parsed = urllib.parse.urlparse(uri)
        path = urllib.parse.unquote(parsed.path)
        if parsed.netloc:
            return os.path.normpath(f"//{parsed.netloc}{path}")
        if DRIVE_PREFIX_RE.match(path):
            path = path[1:]
        return os.path.normpath(path)
    return os.path.normpath(uri)


def query_db(db_path: Path | None = None) -> list[tuple[str, str, str, str]] | None:
    target = default_db_path() if db_path is None else db_path
    if not target.is_file():
        return None
    try:
        uri = f"{target.resolve().as_uri()}?mode=ro"
        with contextlib.closing(sqlite3.connect(uri, uri=True)) as conn:
            rows = conn.execute(
                """
                SELECT conversation_id,
                       strftime('%Y-%m-%d %H:%M', substr(last_modified_time, 1, 19), 'localtime'),
                       workspace_uris,
                       replace(replace(title, char(10), ' '), char(9), ' ')
                FROM conversation_summaries
                ORDER BY last_modified_time DESC
                """
            ).fetchall()
    except (sqlite3.Error, OSError, ValueError):
        return None

    return [
        (
            str(cid),
            str(when or ""),
            decode_workspace_uri(str(raw_uris or "")),
            str(title or ""),
        )
        for cid, when, raw_uris, title in rows
    ]


def norm_path(path: str) -> str:
    return os.path.normcase(os.path.normpath(path))


def is_under(path: str, base: str) -> bool:
    if not path or not base:
        return False
    p = norm_path(path)
    b = norm_path(base).rstrip("\\/")
    return p == b or p.startswith(b + os.sep)


def shorten_dir(path: str, home: str, max_len: int = 36) -> str:
    short = path
    if home:
        np = norm_path(path)
        nh = norm_path(home).rstrip("\\/")
        if np == nh:
            short = "~"
        elif np.startswith(nh + os.sep):
            normalized = os.path.normpath(path)
            home_len = len(os.path.normpath(home).rstrip("\\/"))
            short = "~" + normalized[home_len:]
    if len(short) > max_len:
        short = "…" + short[-(max_len - 1) :]
    return short


def repo_root(cwd: str | None = None) -> str:
    git_bin = shutil.which("git")
    if not git_bin:
        return ""
    try:
        res = subprocess.run(
            [git_bin, "rev-parse", "--show-toplevel"],
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=GIT_TIMEOUT_SECONDS,
            creationflags=NO_WINDOW,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    if res.returncode != 0:
        return ""
    top = res.stdout.strip()
    return os.path.normpath(top) if top else ""


def fallback_list_lines() -> list[str]:
    agy_bin = shutil.which("agy")
    if not agy_bin:
        return []
    try:
        res = subprocess.run(
            [agy_bin, "conversations", "list", "--sort", "age", "--limit", "0"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=NO_WINDOW,
            check=False,
        )
    except OSError:
        return []
    if res.returncode != 0:
        return []
    lines: list[str] = []
    for raw in res.stdout.splitlines():
        match = UUID_LINE_RE.match(raw.strip())
        if match:
            lines.append(f"{match.group(1)}\t{match.group(2)}")
    lines.reverse()
    return lines


def list_mode(
    mode: str,
    *,
    db_path: Path | None = None,
    cwd: str | None = None,
    root: str | None = None,
    batch_dir: str | None = None,
    home: str | None = None,
) -> list[str]:
    rows = query_db(db_path)
    if rows is None:
        return fallback_list_lines()

    cur_dir = os.getcwd() if cwd is None else cwd
    cur_norm = norm_path(cur_dir)
    git_root = repo_root(cur_dir) if root is None else root
    batches = str(default_batch_dir()) if batch_dir is None else batch_dir
    home_dir = str(Path.home()) if home is None else home

    out: list[str] = []
    for cid, when, workspace_dir, title in rows:
        if mode == "dir" and (not workspace_dir or norm_path(workspace_dir) != cur_norm):
            continue
        if mode == "repo" and not is_under(workspace_dir, git_root):
            continue
        if mode == "global" and is_under(workspace_dir, batches):
            continue
        short = shorten_dir(workspace_dir, home_dir) if workspace_dir else ""
        out.append(f"{cid}\t{when}  {short:<36}  {title}")
    return out


def self_cmd() -> str:
    return f'call "{sys.executable}" -X utf8 "{Path(__file__).resolve()}"'


def next_action(
    prompt: str | None = None,
    *,
    has_repo: bool | None = None,
    cmd_prefix: str | None = None,
) -> str:
    cur_prompt = os.environ.get("FZF_PROMPT", "") if prompt is None else prompt
    cur_mode = cur_prompt.removeprefix("agy [").split("]", 1)[0]
    try:
        idx = MODES.index(cur_mode)
    except ValueError:
        idx = 0
    repo_available = bool(repo_root()) if has_repo is None else has_repo
    next_mode = MODES[(idx + 1) % len(MODES)]
    if next_mode == "repo" and not repo_available:
        next_mode = MODES[(idx + 2) % len(MODES)]
    prefix = self_cmd() if cmd_prefix is None else cmd_prefix
    return f"change-prompt(agy [{next_mode}]> )+reload({prefix} --agyr-list {next_mode})+first"


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args:
        if args[0] in ("-h", "--help"):
            sys.stdout.write(USAGE)
            return 0
        if args[0] == "--agyr-list":
            mode = args[1] if len(args) > 1 else "global"
            lines = list_mode(mode)
            if lines:
                sys.stdout.write("\n".join(lines) + "\n")
            return 0
        if args[0] == "--agyr-next":
            prompt = args[1] if len(args) > 1 else None
            sys.stdout.write(next_action(prompt))
            return 0

    agy_bin = shutil.which("agy")
    if not agy_bin:
        print("agyr: agy not found in PATH", file=sys.stderr)
        return 127
    fzf_bin = shutil.which("fzf")
    if not fzf_bin:
        print("agyr: fzf not found in PATH", file=sys.stderr)
        return 127

    db_ok = query_db() is not None
    fzf_opts = [
        "--no-sort",
        "--delimiter=\t",
        "--with-nth=2..",
        f"--query={os.environ.get('AGYR_QUERY', '')}",
    ]

    if db_ok:
        git_root = repo_root()
        mode = "global"
        for candidate in ("dir", "repo"):
            if candidate == "repo" and not git_root:
                continue
            if list_mode(candidate, root=git_root):
                mode = candidate
                break
        fzf_opts.extend(
            [
                "--header=Ctrl-R: dir -> repo -> global -> all",
                "--with-shell=cmd.exe /c",
                f"--bind=ctrl-r:transform:{self_cmd()} --agyr-next",
            ]
        )
    else:
        mode = "all"
        fzf_opts.append("--header=agy summaries DB unreadable: no directory filter")

    lines = list_mode(mode)
    fzf_opts.append(f"--prompt=agy [{mode}]> ")

    try:
        # Keep stderr attached to the console so Windows fzf honors --height instead of falling back to fullscreen.
        result = subprocess.run(
            [fzf_bin, *fzf_opts],
            input="\n".join(lines).encode("utf-8"),
            stdout=subprocess.PIPE,
            env={**os.environ, "SHELL": "cmd.exe"},
            check=False,
        )
    except KeyboardInterrupt:
        return 0

    if result.returncode in (1, 130, STATUS_CONTROL_C_EXIT):
        return 0
    if result.returncode != 0:
        print(f"agyr: fzf exited with status {result.returncode}", file=sys.stderr)
        return result.returncode

    selected = result.stdout.decode("utf-8", errors="replace").strip()
    if not selected:
        return 0
    conv_id = selected.split("\t", 1)[0].strip()
    if not conv_id:
        return 0

    try:
        completed = subprocess.run([agy_bin, "-r", conv_id, *args], check=False)
        return completed.returncode
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
