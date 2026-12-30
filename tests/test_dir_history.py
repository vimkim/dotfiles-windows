"""Exercise shared Windows dir-history through its public CLI and Nushell adapter."""

import contextlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock


REPO = Path(__file__).resolve().parents[1]
SOURCE = REPO / "dot_local/bin/dir_history.py"
WRAPPER = REPO / "dot_local/bin/dir-history.cmd"
NU_ADAPTER = REPO / "AppData/Roaming/nushell/dir-history.nu"
NU = shutil.which("nu")


def load_module():
    spec = importlib.util.spec_from_file_location("dir_history_mod", SOURCE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class DirectoryHistoryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="dir-history test 한글 ")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.home = self.root / "home"
        self.appdata = self.home / "AppData/Roaming"
        self.appdata.mkdir(parents=True)
        self.state = self.root / "state"
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.command = self.bin / "dir_history.py"
        shutil.copyfile(SOURCE, self.command)
        shutil.copyfile(WRAPPER, self.bin / "dir-history.cmd")
        self.env = {
            **os.environ,
            "HOME": str(self.home),
            "USERPROFILE": str(self.home),
            "APPDATA": str(self.appdata),
            "XDG_STATE_HOME": str(self.state),
            "PATH": os.pathsep.join([str(self.bin), os.environ["PATH"]]),
            "FZF_DEFAULT_OPTS": "",
        }
        self.env.pop("FZF_DEFAULT_OPTS_FILE", None)
        self.database = self.state / "dir-history/history.sqlite3"
        self.legacy = self.home / ".local/share/nu/dirlog.json"

    def run_cli(self, *args, input=None, env=None):
        return subprocess.run(
            [sys.executable, "-X", "utf8", str(self.command), *map(str, args)],
            env=env or self.env,
            cwd=self.root,
            input=input,
            capture_output=True,
            timeout=15,
        )

    def ok(self, *args, **kwargs):
        result = self.run_cli(*args, **kwargs)
        self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", errors="replace"))
        return result

    def paths(self):
        return json.loads(self.ok("list", "--json").stdout.decode("utf-8"))

    def directory(self, name):
        path = self.root / name
        path.mkdir(parents=True, exist_ok=True)
        return str(path)

    def seed_legacy(self, paths):
        self.legacy.parent.mkdir(parents=True, exist_ok=True)
        self.legacy.write_text(json.dumps(paths, ensure_ascii=False), encoding="utf-8")

    def write_mock_fzf(self, script_body):
        script = self.bin / "mock_fzf.py"
        script.write_text(script_body, encoding="utf-8")
        wrapper = self.bin / "fzf.cmd"
        wrapper.write_text(
            f'@echo off\n"{sys.executable}" -X utf8 "{script}" %*\n',
            encoding="utf-8",
        )
        return wrapper

    def test_migration_retains_order_original_and_once_only_semantics(self):
        paths = [self.directory(name) for name in ("newest", "older", "oldest")]
        self.seed_legacy([
            paths[0] + "\\",
            paths[1],
            paths[0].upper(),
            None,
            "relative",
            "C:\\bad\0path",
            paths[2],
        ])
        original = self.legacy.read_bytes()
        self.ok("migrate")
        self.assertEqual(self.paths(), paths)
        self.assertEqual(self.legacy.read_bytes(), original)

        self.ok("forget", "--", paths[1])
        self.seed_legacy(paths)
        self.ok("migrate")
        self.assertEqual(self.paths(), [paths[0], paths[2]])

        self.ok("record", "--", paths[2])
        self.assertEqual(self.paths(), [paths[2], paths[0]])
        with contextlib.closing(sqlite3.connect(self.database)) as db:
            self.assertEqual(db.execute("PRAGMA journal_mode").fetchone()[0], "wal")

    def test_case_insensitive_dedup_and_casing_update(self):
        lower = self.directory("casecheck")
        upper = str(Path(lower).parent / "CaseCheck")
        self.ok("record", "--", lower)
        self.ok("record", "--", upper)
        self.assertEqual(self.paths(), [upper])

    def test_retention_is_part_of_recording(self):
        paths = [str(self.root / f"older-{number}") for number in range(5001)]
        self.seed_legacy(paths)
        self.assertEqual(self.paths(), paths[:5000])
        newest = self.directory("newest")
        self.ok("record", "--", newest)
        self.assertEqual(self.paths(), [newest, *paths[:4999]])

    def test_bad_legacy_and_database_errors_preserve_data(self):
        self.legacy.parent.mkdir(parents=True, exist_ok=True)
        self.legacy.write_text('["incomplete', encoding="utf-8")
        result = self.run_cli("migrate")
        self.assertEqual(result.returncode, 2)
        self.assertIn(b"cannot import", result.stderr)
        self.assertEqual(self.legacy.read_text(encoding="utf-8"), '["incomplete')

        path = self.directory("recovered")
        self.seed_legacy([path])
        self.assertEqual(self.paths(), [path])

        self.database.write_bytes(b"damaged history database")
        result = self.run_cli("list", "--json")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, b"")
        self.assertEqual(self.database.read_bytes(), b"damaged history database")

    def test_unknown_schema_is_not_reinitialized(self):
        self.database.parent.mkdir(parents=True, exist_ok=True)
        with contextlib.closing(sqlite3.connect(self.database)) as db:
            db.execute("CREATE TABLE unrelated(value TEXT)")
            db.execute("INSERT INTO unrelated VALUES ('preserve')")
            db.execute("PRAGMA user_version=99")
            db.commit()
        result = self.run_cli("list", "--json")
        self.assertEqual(result.returncode, 2)
        with contextlib.closing(sqlite3.connect(self.database)) as db:
            self.assertEqual(db.execute("SELECT value FROM unrelated").fetchone()[0], "preserve")
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 99)

    def test_simultaneous_cold_start_writers_preserve_every_path(self):
        paths = [self.directory(f"concurrent-{number}") for number in range(24)]
        processes = []
        try:
            for path in paths:
                code = (
                    "import runpy,sys; sys.stdin.readline(); "
                    'sys.argv=sys.argv[1:]; runpy.run_path(sys.argv[0],run_name="__main__")'
                )
                processes.append(
                    subprocess.Popen(
                        [sys.executable, "-B", "-c", code, str(self.command), "record", "--", path],
                        env=self.env,
                        stdin=subprocess.PIPE,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                    )
                )
            for process in processes:
                process.stdin.write(b"go\n")
                process.stdin.flush()
            for process in processes:
                output, error = process.communicate(timeout=15)
                self.assertEqual(process.returncode, 0, (output, error))
            self.assertEqual(set(self.paths()), set(paths))
            self.assertEqual(len(self.paths()), len(paths))
        finally:
            for process in processes:
                if process.poll() is None:
                    process.kill()
                process.communicate(timeout=5)

    def test_busy_writer_reports_error_and_can_retry_without_reset(self):
        path = self.directory("known")
        self.ok("record", "--", path)
        newer = self.directory("newer")
        db = sqlite3.connect(self.database, isolation_level=None)
        try:
            db.execute("BEGIN IMMEDIATE")
            result = self.run_cli("record", "--", newer)
            self.assertEqual(result.returncode, 2)
            self.assertIn(b"locked", result.stderr)
            # WAL readers can still see committed history during the write lock.
            self.assertEqual(self.paths(), [path])
        finally:
            db.rollback()
            db.close()
        self.ok("record", "--", newer)
        self.assertEqual(self.paths(), [newer, path])

    def test_stale_picker_cannot_remove_a_forgotten_then_revisited_path(self):
        path = self.directory("revisited")
        self.ok("record", "--", path)
        ready = self.root / "picker-ready"
        release = self.root / "release-picker"
        self.write_mock_fzf(
            "import os, pathlib, sys, time\n"
            "sys.stdin.buffer.read()\n"
            'pathlib.Path(os.environ["PICKER_READY"]).touch()\n'
            'while not pathlib.Path(os.environ["PICKER_RELEASE"]).exists():\n'
            "    time.sleep(0.01)\n"
            'sys.stdout.buffer.write(b"0\\0")\n'
        )
        process = subprocess.Popen(
            [sys.executable, "-X", "utf8", str(self.command), "pick"],
            env={**self.env, "PICKER_READY": str(ready), "PICKER_RELEASE": str(release)},
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        try:
            deadline = time.monotonic() + 5
            while not ready.exists() and time.monotonic() < deadline:
                time.sleep(0.01)
            self.assertTrue(ready.exists())
            self.ok("forget", "--", path)
            self.ok("record", "--", path)
            Path(path).rmdir()
            release.touch()
            output, error = process.communicate(timeout=10)
            self.assertEqual(process.returncode, 0, error)
            self.assertEqual(output, b"")
            self.assertEqual(self.paths(), [path])
        finally:
            if process.poll() is None:
                process.kill()
            process.communicate(timeout=5)

    def test_prune_removes_stale_directories_without_touching_existing_paths(self):
        kept = self.directory("kept")
        missing = self.directory("missing")
        self.ok("record", "--", kept)
        self.ok("record", "--", missing)
        Path(missing).rmdir()
        self.ok("prune")
        self.assertEqual(self.paths(), [kept])
        result = self.run_cli("record", "relative")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(self.paths(), [kept])

    def test_pick_auto_prunes_once_per_day_silently_and_skips_unc(self):
        today = time.strftime("%Y-%m-%d")
        fzf_input = self.root / "fzf-input"
        self.write_mock_fzf(
            "import os, pathlib, sys\n"
            'pathlib.Path(os.environ["FZF_INPUT"]).write_bytes(sys.stdin.buffer.read())\n'
            'sys.stdout.buffer.write(b"0\\0")\n'
        )
        env = {**self.env, "FZF_INPUT": str(fzf_input)}

        def last_prune_date():
            with contextlib.closing(sqlite3.connect(self.database)) as db:
                row = db.execute("SELECT value FROM metadata WHERE key='last_prune_date'").fetchone()
                return row[0] if row else None

        def set_last_prune_date(value):
            with contextlib.closing(sqlite3.connect(self.database)) as db:
                db.execute("UPDATE metadata SET value=? WHERE key='last_prune_date'", (value,))
                db.commit()

        # Case A: first pick of the day silently prunes missing local paths and preserves UNC paths.
        kept = self.directory("kept")
        stale1 = self.directory("stale1")
        unc = r"\\nonexistent-server\share\dir"
        self.seed_legacy([kept, stale1, unc])
        Path(stale1).rmdir()
        result = self.ok("pick", "--null", env=env)
        self.assertEqual(result.stderr, b"")
        self.assertEqual(result.stdout, kept.encode("utf-8") + b"\0")
        self.assertEqual(self.paths(), [kept, unc])
        self.assertNotIn(stale1.encode("utf-8"), fzf_input.read_bytes())
        self.assertEqual(last_prune_date(), today)

        # Case B: second pick on the same day does not re-prune.
        stale2 = self.directory("stale2")
        self.ok("record", "--", stale2)
        self.ok("record", "--", kept)
        Path(stale2).rmdir()
        result = self.ok("pick", "--null", env=env)
        self.assertEqual(result.stderr, b"")
        self.assertEqual(result.stdout, kept.encode("utf-8") + b"\0")
        self.assertEqual(self.paths(), [kept, stale2, unc])

        # Case C: on a new day, pick prunes stale2 silently and updates last_prune_date.
        set_last_prune_date("2000-01-01")
        result = self.ok("pick", "--null", env=env)
        self.assertEqual(result.stderr, b"")
        self.assertEqual(result.stdout, kept.encode("utf-8") + b"\0")
        self.assertEqual(self.paths(), [kept, unc])
        self.assertEqual(last_prune_date(), today)

        # Case D: manual prune also checks UNC paths and marks today's date.
        set_last_prune_date("2000-01-01")
        self.ok("prune")
        self.assertEqual(self.paths(), [kept])
        self.assertEqual(last_prune_date(), today)

        # Case E: if DB is write-locked, pick skips auto-prune without failing and retries next pick.
        set_last_prune_date("2000-01-01")
        stale3 = self.directory("stale3")
        self.ok("record", "--", stale3)
        self.ok("record", "--", kept)
        Path(stale3).rmdir()
        lock_db = sqlite3.connect(self.database, isolation_level=None)
        try:
            lock_db.execute("BEGIN IMMEDIATE")
            result = self.ok("pick", "--null", env=env)
            self.assertEqual(result.stderr, b"")
            self.assertEqual(result.stdout, kept.encode("utf-8") + b"\0")
            self.assertEqual(self.paths(), [kept, stale3])
            self.assertEqual(last_prune_date(), "2000-01-01")
        finally:
            lock_db.rollback()
            lock_db.close()
        result = self.ok("pick", "--null", env=env)
        self.assertEqual(result.stderr, b"")
        self.assertEqual(result.stdout, kept.encode("utf-8") + b"\0")
        self.assertEqual(self.paths(), [kept])
        self.assertEqual(last_prune_date(), today)

    @unittest.skipUnless(shutil.which("fzf"), "requires fzf")
    def test_picker_preserves_unicode_and_spaces_handles_cancel_and_forget(self):
        path = self.directory("한글 space dir")
        self.ok("record", "--", path)
        env = {**self.env, "FZF_DEFAULT_OPTS": "--filter=한글 --multi --print-query --tac"}
        result = self.ok("pick", "--null", env=env)
        self.assertEqual(result.stdout, path.encode("utf-8") + b"\0")
        self.assertEqual(json.loads(self.ok("pick", "--json", env=env).stdout.decode("utf-8")), path)

        result = self.ok("pick", env={**self.env, "FZF_DEFAULT_OPTS": "--filter=absent"})
        self.assertEqual(result.stdout, b"")
        self.assertEqual(self.paths(), [path])

        self.ok("pick", "--forget", env=env)
        self.assertEqual(self.paths(), [])

    def test_protected_path_handles_roots_home_cwd_and_cross_drive(self):
        mod = load_module()
        with mock.patch.dict(os.environ, {"HOME": str(self.home), "USERPROFILE": str(self.home)}):
            drive_root = os.path.splitdrive(str(self.root))[0] + os.sep
            self.assertTrue(mod.protected_path(drive_root))
            self.assertTrue(mod.protected_path(str(self.home)))
            with mock.patch("os.getcwd", return_value=str(self.root / "child")):
                self.assertTrue(mod.protected_path(str(self.root / "child")))
                self.assertTrue(mod.protected_path(str(self.root)))
                # Cross-drive path must not raise ValueError and must not be treated as ancestor.
                other_drive = "Z:\\some-other-folder" if drive_root.upper().startswith("C:") else "C:\\some-other-folder"
                self.assertFalse(mod.protected_path(other_drive))

    def test_trash_confirmation_protected_and_failure_retains_entry(self):
        mod = load_module()
        target = self.directory("trash-me")
        with mock.patch.dict(os.environ, self.env):
            history = mod.History()
            try:
                history.record(target)
                rows = history.rows()

                # Cancel leaves directory and entry intact.
                with mock.patch("sys.stdin", new=io_string("n\n")):
                    with mock.patch.object(mod, "move_to_trash") as trash_mock:
                        mod.trash_rows(history, rows)
                        trash_mock.assert_not_called()
                self.assertTrue(Path(target).is_dir())
                self.assertEqual([p for p, _ in history.rows()], [target])

                # Failure retains entry in history and raises RuntimeError.
                with mock.patch("sys.stdin", new=io_string("y\n")):
                    with mock.patch.object(mod, "move_to_trash", side_effect=OSError("boom")):
                        with self.assertRaises(RuntimeError):
                            mod.trash_rows(history, rows)
                self.assertEqual([p for p, _ in history.rows()], [target])

                # Success removes directory from history.
                def fake_trash(path):
                    Path(path).rmdir()

                with mock.patch("sys.stdin", new=io_string("y\n")):
                    with mock.patch.object(mod, "move_to_trash", side_effect=fake_trash):
                        mod.trash_rows(history, rows)
                self.assertFalse(Path(target).exists())
                self.assertEqual(history.rows(), [])
            finally:
                history.close()

    def test_shell_hot_paths_skip_heavy_imports_and_keep_wal(self):
        path = self.directory("light")
        for args in (["record", "--", path], ["list", "--json"]):
            result = subprocess.run(
                [sys.executable, "-X", "importtime", str(self.command), *args],
                env=self.env,
                cwd=self.root,
                capture_output=True,
                timeout=15,
            )
            self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", errors="replace"))
            imported = {
                line.rsplit("|", 1)[-1].strip()
                for line in result.stderr.decode("utf-8", errors="replace").splitlines()
            }
            self.assertFalse(
                imported & {"argparse", "subprocess", "shutil", "pathlib", "ctypes"},
                (args, sorted(imported & {"argparse", "subprocess", "shutil", "pathlib", "ctypes"})),
            )
        self.assertEqual(self.paths(), [path])
        # list checkpoints on close; record leaves the WAL for the next run when supported.
        self.ok("record", "--", path)
        wal = self.database.with_name(self.database.name + "-wal")
        if hasattr(sqlite3.Connection, "setconfig"):
            self.assertTrue(wal.exists())
        self.paths()
        self.assertFalse(wal.exists())

    def test_xdg_default_and_relative_value_follow_specification(self):
        self.ok("list", "--json", env={**self.env, "XDG_STATE_HOME": "relative-state"})
        self.assertTrue((self.home / ".local/state/dir-history/history.sqlite3").exists())
        self.assertFalse((self.root / "relative-state").exists())

    @unittest.skipUnless(NU and shutil.which("fzf"), "requires nu and fzf")
    def test_nushell_navigation_uses_cl_and_can_forget(self):
        path = self.directory("한글 dir")
        self.ok("record", "--", path)
        marker = self.root / "cl-called.txt"
        prefix = (
            f"def --env cl [directory: string] {{ $directory | save --force {json.dumps(str(marker), ensure_ascii=False)}; cd $directory }}; "
            f"source {json.dumps(str(NU_ADAPTER), ensure_ascii=False)}; "
        )
        env = {**self.env, "FZF_DEFAULT_OPTS": "--filter=한글"}
        result = subprocess.run(
            [NU, "--no-config-file", "-c", prefix + "ch; $env.PWD | to json --raw"],
            cwd=self.root,
            env=env,
            capture_output=True,
            timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", errors="replace"))
        self.assertEqual(json.loads(result.stdout.decode("utf-8")), path)
        self.assertEqual(marker.read_text(encoding="utf-8").strip(), path)

        result = subprocess.run(
            [NU, "--no-config-file", "-c", prefix + "chf; vh | to json --raw"],
            cwd=self.root,
            env=env,
            capture_output=True,
            timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", errors="replace"))
        self.assertEqual(json.loads(result.stdout.decode("utf-8")), [])

    @unittest.skipUnless(NU, "requires nu")
    def test_nushell_reload_replaces_legacy_hook_preserves_others_and_exit_status(self):
        target = self.directory("nu hook")
        code = (
            'def --env cl [directory: string] { cd $directory }; '
            'def _dir_history_init [] { error make {msg: "legacy hook still active"} }; '
            "$env.config.hooks.env_change.PWD = ["
            "{|before after| _dir_history_init }, "
            "{|before after| $env.UNRELATED_HOOK = $after }]; "
            f"source {json.dumps(str(NU_ADAPTER), ensure_ascii=False)}; source {json.dumps(str(NU_ADAPTER), ensure_ascii=False)}; "
            "$env.LAST_EXIT_CODE = 17; "
            "for hook in $env.config.hooks.env_change.PWD { do --env $hook 'before' $env.TARGET }; "
            "while (job list | is-not-empty) { sleep 10ms }; "
            "{count: ($env.config.hooks.env_change.PWD | length), "
            "status: $env.LAST_EXIT_CODE, unrelated: $env.UNRELATED_HOOK} | to json --raw"
        )
        result = subprocess.run(
            [NU, "--no-config-file", "-c", code],
            env={**self.env, "TARGET": target},
            cwd=self.root,
            capture_output=True,
            timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", errors="replace"))
        self.assertEqual(
            json.loads(result.stdout.decode("utf-8")),
            {"count": 2, "status": 17, "unrelated": target},
        )
        self.assertEqual(self.paths(), [target])

    @unittest.skipUnless(NU and shutil.which("fzf"), "requires nu and fzf")
    def test_nushell_trash_confirmation_is_visible_before_answering(self):
        target = self.directory("trash-confirmation")
        self.ok("record", "--", target)
        code = (
            "def --env cl [directory: string] { cd $directory }; "
            f"source {json.dumps(str(NU_ADAPTER), ensure_ascii=False)}; chd"
        )
        process = subprocess.Popen(
            [NU, "--no-config-file", "-c", code],
            cwd=self.root,
            env={**self.env, "FZF_DEFAULT_OPTS": "--filter=trash-confirmation"},
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        chunks = []
        lock = threading.Lock()

        def reader():
            while True:
                data = process.stderr.read(1)
                if not data:
                    break
                with lock:
                    chunks.append(data)

        thread = threading.Thread(target=reader, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 5
            seen = False
            while time.monotonic() < deadline:
                with lock:
                    if b"[y/N]" in b"".join(chunks):
                        seen = True
                        break
                time.sleep(0.02)
            self.assertTrue(seen, b"".join(chunks).decode("utf-8", errors="replace"))
            process.stdin.write(b"n\n")
            process.stdin.flush()
            process.communicate(timeout=10)
            self.assertEqual(process.returncode, 0)
        finally:
            if process.poll() is None:
                process.kill()
            process.communicate(timeout=5)
            thread.join(timeout=2)
        self.assertTrue(Path(target).is_dir())
        self.assertIn(target, self.paths())


def io_string(value):
    import io

    return io.StringIO(value)


if __name__ == "__main__":
    unittest.main()
