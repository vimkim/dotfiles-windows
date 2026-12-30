#!/usr/bin/env python3
"""Shared directory history for Nushell and PowerShell."""

# Shell hooks run `record` on every directory change. Keep module-level imports to
# what that path needs; import argparse, ctypes, json, shutil, signal, and
# subprocess only where used.
import errno
import os
import sqlite3
import stat
import sys
import time


LIMIT = 5000
SCHEMA_VERSION = 1
STATUS_CONTROL_C_EXIT = 0xC000013A


def user_home():
    return os.environ.get("HOME") or os.environ.get("USERPROFILE") or os.path.expanduser("~")


def state_directory():
    configured = os.environ.get("XDG_STATE_HOME", "")
    base = configured if os.path.isabs(configured) else os.path.join(
        user_home(), ".local", "state"
    )
    return os.path.join(base, "dir-history")


def legacy_file():
    return os.path.join(user_home(), ".local", "share", "nu", "dirlog.json")


def absolute_path(value):
    if not os.path.isabs(value) or "\0" in value:
        raise ValueError("directory paths must be absolute and contain no NUL bytes")
    return os.path.normpath(value)


def is_sqlite_busy(error):
    code = getattr(error, "sqlite_errorcode", None)
    if code is None:  # Python < 3.11 exposes only the message.
        return str(error).startswith("database is locked")
    return code & 0xFF == getattr(sqlite3, "SQLITE_BUSY", 5)


class Transaction:
    """BEGIN IMMEDIATE ... COMMIT, rolling back on any error (avoids importing contextlib)."""

    def __init__(self, db):
        self.db = db

    def __enter__(self):
        self.db.execute("BEGIN IMMEDIATE")

    def __exit__(self, kind, value, traceback):
        if kind is None:
            try:
                self.db.commit()
            except BaseException:
                self.db.rollback()
                raise
        else:
            self.db.rollback()
        return False


class History:
    def __init__(self, keep_wal=False):
        directory = state_directory()
        os.makedirs(directory, mode=0o700, exist_ok=True)
        filename = os.path.join(directory, "history.sqlite3")
        try:
            descriptor = os.open(filename, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            pass
        else:
            os.close(descriptor)
        self.db = sqlite3.connect(filename, timeout=0.5, isolation_level=None)
        try:
            self.relax_durability(keep_wal)
            deadline = time.monotonic() + 0.5
            while True:
                try:
                    self.configure()
                    break
                except sqlite3.OperationalError as error:
                    # journal_mode can return BUSY immediately during concurrent startup.
                    if not is_sqlite_busy(error) or time.monotonic() >= deadline:
                        raise
                    time.sleep(0.01)
        except BaseException:
            self.close()
            raise

    def close(self):
        self.db.close()

    def relax_durability(self, keep_wal):
        """Avoid fsync on the hot paths; a power loss may drop recent visits, not data.

        In WAL mode, synchronous=NORMAL syncs only at checkpoints. Closing the last
        connection would still checkpoint, sync, and delete the WAL, so the next run
        recreates and syncs it again. Hot paths (keep_wal) leave the WAL in place;
        SQLite's automatic checkpoint and every other command fold it back.
        """
        self.db.execute("PRAGMA synchronous=NORMAL")
        option = getattr(sqlite3, "SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE", None)
        if keep_wal and option is not None and hasattr(self.db, "setconfig"):  # Python 3.12+
            self.db.setconfig(option, True)

    def configure(self):
        version = self.db.execute("PRAGMA user_version").fetchone()[0]
        if version not in (0, SCHEMA_VERSION):
            raise ValueError(f"unsupported directory history schema: {version}")
        if version == 0 and self.db.execute(
            "SELECT name FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'"
        ).fetchone():
            version = self.db.execute("PRAGMA user_version").fetchone()[0]
            if version != SCHEMA_VERSION:
                raise ValueError("unrecognized directory history database; left unchanged")
        if self.db.execute("PRAGMA journal_mode").fetchone()[0] != "wal":
            mode = self.db.execute("PRAGMA journal_mode=WAL").fetchone()[0]
            if mode != "wal":
                raise ValueError("could not enable SQLite WAL mode")
        if version == 0:
            self.initialize()
        # An incompatible or damaged database must fail instead of being reset.
        self.db.execute("SELECT path, visit_order FROM directories LIMIT 0")

    def transaction(self):
        return Transaction(self.db)

    def initialize(self):
        with self.transaction():
            # Another process may have initialized it while this one waited.
            version = self.db.execute("PRAGMA user_version").fetchone()[0]
            if version == SCHEMA_VERSION:
                return
            if version != 0 or self.db.execute(
                "SELECT name FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'"
            ).fetchone():
                raise ValueError("unrecognized directory history database; left unchanged")
            paths = self.legacy_paths()
            self.db.execute(
                "CREATE TABLE directories ("
                "path TEXT PRIMARY KEY COLLATE NOCASE, visit_order INTEGER NOT NULL UNIQUE)"
            )
            self.db.execute("CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            # Legacy JSON is newest first; integers retain that order without inventing dates.
            self.db.executemany(
                "INSERT INTO directories VALUES (?, ?)",
                [(path, -index) for index, path in enumerate(paths[:LIMIT])],
            )
            self.db.execute(
                "INSERT INTO metadata VALUES ('legacy_import_count', ?)",
                (str(min(len(paths), LIMIT)),),
            )
            self.db.execute("INSERT INTO metadata VALUES ('last_visit_order', '0')")
            self.db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")

    @staticmethod
    def legacy_paths():
        import json

        legacy = legacy_file()
        try:
            with open(legacy, encoding="utf-8-sig") as source:
                raw = source.read()
        except FileNotFoundError:
            return []
        try:
            values = json.loads(raw)
        except (ValueError, UnicodeError) as error:
            raise ValueError(f"cannot import {legacy}: {error}; original left unchanged") from error
        if not isinstance(values, list):
            raise ValueError(f"cannot import {legacy}: expected a JSON array")
        seen = set()
        result = []
        for value in values:
            if not isinstance(value, str) or not os.path.isabs(value) or "\0" in value:
                continue
            normalized = os.path.normpath(value)
            key = os.path.normcase(normalized)
            if key not in seen:
                seen.add(key)
                result.append(normalized)
        return result

    def rows(self):
        return self.db.execute(
            "SELECT path, visit_order FROM directories ORDER BY visit_order DESC"
        ).fetchall()

    def record(self, path):
        normalized = absolute_path(path)
        if not os.path.isdir(normalized):
            raise ValueError(f"not a directory: {display_text(normalized)}")
        with self.transaction():
            # Persist the counter even when every directory is forgotten, so a stale
            # picker/prune snapshot cannot match a later visit by accident.
            self.db.execute(
                "UPDATE metadata SET value=CAST(value AS INTEGER)+1 "
                "WHERE key='last_visit_order'"
            )
            order = self.db.execute(
                "SELECT value FROM metadata WHERE key='last_visit_order'"
            ).fetchone()[0]
            self.db.execute(
                "INSERT INTO directories(path, visit_order) VALUES (?, ?) "
                "ON CONFLICT(path) DO UPDATE SET path=excluded.path, visit_order=excluded.visit_order",
                (normalized, int(order)),
            )
            self.db.execute(
                "DELETE FROM directories WHERE path IN "
                "(SELECT path FROM directories ORDER BY visit_order DESC LIMIT -1 OFFSET ?)",
                (LIMIT,),
            )

    def forget(self, paths):
        if not paths:
            return 0
        normalized = [absolute_path(path) for path in paths]
        with self.transaction():
            before = self.db.total_changes
            self.db.executemany(
                "DELETE FROM directories WHERE path=?", [(path,) for path in normalized]
            )
            return self.db.total_changes - before

    def forget_rows(self, rows):
        # A visit recorded after the snapshot must survive pruning/trash cleanup.
        if not rows:
            return 0
        with self.transaction():
            before = self.db.total_changes
            self.db.executemany(
                "DELETE FROM directories WHERE path=? AND visit_order=?", rows
            )
            return self.db.total_changes - before

    def metadata_value(self, key):
        row = self.db.execute("SELECT value FROM metadata WHERE key=?", (key,)).fetchone()
        return row[0] if row else None

    def prune(self, mark_date=None, skip_unc=False):
        stale = [row for row in self.rows() if missing_directory(row[0], skip_unc=skip_unc)]
        if not stale and mark_date is None:
            return 0
        with self.transaction():
            removed = 0
            if stale:
                before = self.db.total_changes
                self.db.executemany(
                    "DELETE FROM directories WHERE path=? AND visit_order=?", stale
                )
                removed = self.db.total_changes - before
            if mark_date is not None:
                self.db.execute(
                    "INSERT INTO metadata(key, value) VALUES ('last_prune_date', ?) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (mark_date,),
                )
        return removed

    def auto_prune_daily(self):
        today = time.strftime("%Y-%m-%d")
        if self.metadata_value("last_prune_date") == today:
            return 0
        try:
            return self.prune(mark_date=today, skip_unc=True)
        except sqlite3.OperationalError as error:
            if is_sqlite_busy(error):
                return 0
            raise


def is_unc_path(path):
    return path.startswith("\\\\")


def display_text(value):
    """Escape terminal controls and separators; never decode display text into a path."""
    escapes = {"\\": "\\\\", "\t": "\\t", "\n": "\\n", "\r": "\\r"}
    return "".join(
        escapes.get(char, char if char.isprintable() else f"\\u{ord(char):04x}")
        for char in value
    )


def pick_rows(rows, multi=False, header="Directory history (Enter=cd, Ctrl-C=cancel)"):
    if not rows:
        print("No directory history found.", file=sys.stderr)
        return []
    import shutil
    import signal
    import subprocess

    fzf = shutil.which("fzf")
    if not fzf:
        raise FileNotFoundError("fzf is required for directory history selection")

    interrupted = False

    def handle_sigint(_signum, _frame):
        nonlocal interrupted
        interrupted = True

    previous_handler = signal.signal(signal.SIGINT, handle_sigint)
    payload = b"".join(
        f"{index}\t\033[34m{display_text(path)}\033[0m\0".encode("utf-8")
        for index, (path, _) in enumerate(rows)
    )
    try:
        # Keep stderr attached to the console so Windows fzf honors --height instead of falling back to fullscreen.
        result = subprocess.run(
            [
                fzf,
                "--read0",
                "--print0",
                "--no-print-query",
                "--no-expect",
                "--no-tac",
                "--no-sort",
                "--multi" if multi else "--no-multi",
                "--height=60%",
                "--reverse",
                "--ansi",
                "--delimiter=\t",
                "--with-nth=2..",
                "--nth=1..",
                "--accept-nth=1",
                "--header=" + header,
            ],
            input=payload,
            stdout=subprocess.PIPE,
        )
    finally:
        signal.signal(signal.SIGINT, previous_handler)

    if (
        interrupted
        or result.returncode == STATUS_CONTROL_C_EXIT
        or (result.returncode == 130 and sys.stderr.isatty())
    ):
        raise KeyboardInterrupt
    if result.returncode in (1, 130, -2):
        return []
    if result.returncode:
        raise RuntimeError(f"fzf failed with status {result.returncode}")
    if not result.stdout:
        return []
    indices = result.stdout.removesuffix(b"\0").split(b"\0")
    choices = {str(index).encode("ascii"): row for index, row in enumerate(rows)}
    if not indices or any(index not in choices for index in indices):
        raise ValueError("fzf returned an invalid history selection")
    return [choices[index] for index in dict.fromkeys(indices)]


def missing_directory(path, *, skip_unc=False):
    if skip_unc and is_unc_path(path):
        return False
    try:
        return not stat.S_ISDIR(os.stat(path).st_mode)
    except OSError as error:
        if error.errno in (errno.ENOENT, errno.ENOTDIR):
            return True
        return False


def protected_path(path):
    full = os.path.normcase(os.path.realpath(path))
    cwd = os.path.normcase(os.path.realpath(os.getcwd()))
    home = os.path.normcase(os.path.realpath(user_home()))
    if os.path.dirname(full) == full or full == home:
        return True
    try:
        return os.path.commonpath([full, cwd]) == full
    except ValueError:
        return False


def move_to_trash(path):
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        class SHFILEOPSTRUCTW(ctypes.Structure):
            if ctypes.sizeof(ctypes.c_void_p) == 4:
                _pack_ = 1
            _fields_ = [
                ("hwnd", wintypes.HWND),
                ("wFunc", wintypes.UINT),
                ("pFrom", wintypes.LPCWSTR),
                ("pTo", wintypes.LPCWSTR),
                ("fFlags", wintypes.WORD),
                ("fAnyOperationsAborted", wintypes.BOOL),
                ("hNameMappings", ctypes.c_void_p),
                ("lpszProgressTitle", wintypes.LPCWSTR),
            ]

        fo_delete = 3
        fof_silent = 0x0004
        fof_noconfirmation = 0x0010
        fof_allowundo = 0x0040
        fof_noerrorui = 0x0400

        target = os.path.abspath(path)
        op = SHFILEOPSTRUCTW()
        op.wFunc = fo_delete
        op.pFrom = target + "\0\0"
        op.fFlags = fof_silent | fof_noconfirmation | fof_allowundo | fof_noerrorui
        result = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
        if result != 0 or op.fAnyOperationsAborted or os.path.lexists(target):
            raise OSError(f"SHFileOperationW failed with code {result}")
        return

    import shutil
    import subprocess

    gio = shutil.which("gio")
    trash_put = shutil.which("trash-put")
    if gio:
        command = [gio, "trash", "--", path]
    elif trash_put:
        command = [trash_put, "--", path]
    else:
        raise FileNotFoundError("gio or trash-put is required to move directories to trash")
    result = subprocess.run(command, stdout=sys.stderr)
    if result.returncode != 0:
        raise OSError(f"{command[0]} failed with status {result.returncode}")


def trash_rows(history, rows):
    if not rows:
        return
    print("Selected for trash:", file=sys.stderr)
    for path, _ in rows:
        print("  " + display_text(path), file=sys.stderr)
    print(f"Trash {len(rows)} selected path(s)? [y/N] ", end="", file=sys.stderr, flush=True)
    if sys.stdin.readline().strip().lower() != "y":
        print("Delete cancelled.", file=sys.stderr)
        return

    trashed = 0
    forgotten = 0
    skipped = 0
    failures = []
    for row in rows:
        path, _ = row
        if protected_path(path):
            print("Skipping protected/current path: " + display_text(path), file=sys.stderr)
            skipped += 1
            continue
        if not os.path.lexists(path):
            history.forget_rows([row])
            forgotten += 1
            continue
        try:
            move_to_trash(path)
        except (OSError, RuntimeError, FileNotFoundError) as error:
            print("Failed to trash: " + display_text(path), file=sys.stderr)
            print(str(error), file=sys.stderr)
            failures.append(path)
            skipped += 1
        else:
            history.forget_rows([row])
            trashed += 1

    print(f"Trashed {trashed}; forgot {forgotten} stale; skipped {skipped}.", file=sys.stderr)
    if failures:
        raise RuntimeError(
            "could not trash: " + ", ".join(display_text(path) for path in failures)
        )


def emit(paths, args):
    if getattr(args, "output", None):
        with open(args.output, "wb") as output:
            output.write(os.fsencode(paths[0]) if paths else b"")
    elif args.json:
        import json

        print(json.dumps((paths[0] if paths else None) if args.command == "pick" else paths,
                         ensure_ascii=False))
    else:
        separator = b"\0" if args.null else b"\n"
        sys.stdout.buffer.write(
            b"".join((path.encode("utf-8") + separator) for path in paths)
        )


class Arguments:
    def __init__(self, **values):
        self.__dict__.update(values)


def adapter_arguments(argv):
    """Parse the shell adapters' frequent exact forms without building argparse.

    Anything else, including help and every error, goes through argparse.
    """
    if argv[:1] == ["record"] and (
        len(argv) == 3 and argv[1] == "--"
        or len(argv) == 2 and not argv[1].startswith("-")
    ):
        path = argv[-1]
        if os.path.isabs(path) and "\0" not in path:
            return Arguments(command="record", path=path)
    elif argv[:1] in (["list"], ["pick"]) and len(argv) <= 2:
        flag = argv[1] if len(argv) == 2 else None
        if flag in (None, "--json", "--null"):
            values = {"command": argv[0], "json": flag == "--json", "null": flag == "--null"}
            if argv[0] == "pick":
                values.update(forget=False, delete=False, prune=False, output=None)
            return Arguments(**values)
    return None


def parse_arguments():
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    record = commands.add_parser("record", help="record one directory visit")
    record.add_argument("path", type=absolute_path)
    listing = commands.add_parser("list", help="list newest directories first")
    picking = commands.add_parser("pick", help="pick a directory or maintain selected entries")
    actions = picking.add_mutually_exclusive_group()
    actions.add_argument("--forget", "-f", action="store_true")
    actions.add_argument("--delete", "-d", action="store_true")
    actions.add_argument("--prune", "-p", action="store_true")
    picking.add_argument("--output", help=argparse.SUPPRESS)
    for command in (listing, picking):
        output = command.add_mutually_exclusive_group()
        output.add_argument("--json", action="store_true")
        output.add_argument("--null", action="store_true")
    forget = commands.add_parser("forget", help="remove named directories from history only")
    forget.add_argument("paths", nargs="+", type=absolute_path)
    commands.add_parser("prune", help="remove missing directory entries")
    commands.add_parser(
        "migrate", help="initialize and import legacy JSON once, preserving the original"
    )
    return parser.parse_args()


def main():
    args = adapter_arguments(sys.argv[1:]) or parse_arguments()
    # Shell adapters run these on every directory change and every `ch`.
    history = History(
        keep_wal=args.command == "record"
        or (args.command == "pick" and not (args.forget or args.delete or args.prune))
    )
    try:
        if args.command == "record":
            history.record(args.path)
        elif args.command == "migrate":
            count = history.db.execute(
                "SELECT value FROM metadata WHERE key='legacy_import_count'"
            ).fetchone()[0]
            print(f"Legacy import completed once ({count} entries); JSON left unchanged.")
        elif args.command == "forget":
            print(f"Forgot {history.forget(args.paths)} path(s).", file=sys.stderr)
        elif args.command == "prune" or (args.command == "pick" and args.prune):
            removed = history.prune(mark_date=time.strftime("%Y-%m-%d"), skip_unc=False)
            print(f"Pruned {removed} stale path(s).", file=sys.stderr)
        elif args.command == "list":
            emit([path for path, _ in history.rows()], args)
        else:
            if args.forget:
                rows = history.rows()
                selected = pick_rows(
                    rows,
                    multi=True,
                    header="Directory history (TAB=multi, Enter=forget selected)",
                )
                print(
                    f"Forgot {history.forget([path for path, _ in selected])} path(s).",
                    file=sys.stderr,
                )
            elif args.delete:
                rows = history.rows()
                trash_rows(
                    history,
                    pick_rows(
                        rows,
                        multi=True,
                        header="Directory history (TAB=multi, Enter=trash selected dirs)",
                    ),
                )
            else:
                history.auto_prune_daily()
                rows = history.rows()
                selected = pick_rows(rows)
                if selected and missing_directory(selected[0][0]):
                    history.forget_rows(selected)
                    print(
                        "Removed missing path from history: " + display_text(selected[0][0]),
                        file=sys.stderr,
                    )
                    selected = []
                emit([path for path, _ in selected], args)
    finally:
        history.close()
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
    except (OSError, sqlite3.Error, ValueError, RuntimeError) as error:
        print(f"dir-history: {error}", file=sys.stderr)
        sys.exit(2)
