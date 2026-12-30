"""Native Windows checks with real fd, fzf, eza, Just, Git, Nu, and PowerShell."""

import base64
import ctypes
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest


REPO = Path(__file__).resolve().parents[1]
BIN = REPO / "dot_local/bin"
NU = shutil.which("nu")
PLAIN = ["--no-user", "--no-permissions", "--no-filesize", "--no-time", "--color=never", "--icons=never"]


class WindowsHelperTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="windows helpers 한글 ")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.data = self.root / "data"
        self.data.mkdir()
        self.mock_bin = self.root / "bin"
        self.mock_bin.mkdir()
        packages = Path(os.environ["LOCALAPPDATA"]) / "Microsoft/WinGet/Packages"
        native = [str(path) for pattern in ["Casey.Just_*", "ajeetdsouza.zoxide_*"] for path in packages.glob(pattern)]
        self.env = {
            **os.environ, "PATH": os.pathsep.join([str(self.mock_bin), str(BIN), *native, os.environ["PATH"]]),
            "FZF_DEFAULT_OPTS": "", "_ZO_DATA_DIR": str(self.root / "zoxide"),
            "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
        }
        self.env.pop("FZF_DEFAULT_OPTS_FILE", None)
        self.env.pop("GIT_DIFFNAV_PAGER", None)
        self.env.pop("FIND_PROJECT_ROOTS", None)

    def run_command(self, args, *, cwd=None, extra=None, stdin=None):
        environment = {**self.env, **(extra or {})}
        # Windows CreateProcess searches the parent's PATH before applying the
        # child's environment. Resolve test executables against the test PATH.
        args = [shutil.which(str(args[0]), path=environment["PATH"]) or args[0], *args[1:]]
        return subprocess.run(args, cwd=cwd or self.data, env=environment, input=stdin,
                              capture_output=True, encoding="utf-8", timeout=15)

    def python(self, name, *args, **kwargs):
        return self.run_command([sys.executable, "-X", "utf8", str(BIN / name), *map(str, args)], **kwargs)

    def nu(self, name, *args, **kwargs):
        return self.run_command([NU, "--no-config-file", str(BIN / name), *map(str, args)], **kwargs)

    def success(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def file(self, name, size=1, modified=100):
        path = self.data / name
        path.write_text("x" * size, encoding="utf-8")
        os.utime(path, (modified, modified))
        return path

    def directory(self, name, modified):
        path = self.data / name
        path.mkdir()
        os.utime(path, (modified, modified))
        return path

    def aliases(self, expression, *, extra=None):
        source = (REPO / "AppData/Roaming/nushell/alias.nu").read_text(encoding="utf-8")
        source = source.replace('const helper_bin = ($nu.home-dir | path join ".local" "bin")',
                                "const helper_bin = " + json.dumps(str(BIN), ensure_ascii=False))
        alias_file = self.root / "alias.nu"
        alias_file.write_text(source, encoding="utf-8")
        zoxide_init = self.root / "zoxide.nu"
        if shutil.which("zoxide", path=self.env["PATH"]):
            result = self.run_command(["zoxide", "init", "nushell"])
            zoxide_init.write_text(self.success(result), encoding="utf-8")
        else:
            zoxide_init.write_text("", encoding="utf-8")
        code = f"source {json.dumps(str(zoxide_init), ensure_ascii=False)}; source {json.dumps(str(alias_file), ensure_ascii=False)}; {expression}"
        return self.run_command([NU, "--no-config-file", "-c", code], extra=extra)

    def git_repository(self):
        for args in [["init", "-q"], ["config", "user.name", "Helper Test"], ["config", "user.email", "test@example.invalid"]]:
            self.success(self.run_command(["git", *args]))
        self.file("tracked.txt", modified=100)
        self.success(self.run_command(["git", "add", "."]))
        self.success(self.run_command(["git", "commit", "-qm", "first"]))
        self.file("tracked.txt", size=2, modified=200)
        self.success(self.run_command(["git", "add", "."]))
        self.success(self.run_command(["git", "commit", "-qm", "second"]))

    def justfile(self):
        path = self.data / "justfile"
        path.write_text('set shell := ["cmd.exe", "/d", "/c"]\n\n[default]\nbuild:\n    @echo BUILD_EXECUTED\n\ntest-it:\n    @echo TEST_EXECUTED\n', encoding="utf-8")
        return path

    def test_directory_parent_first_then_modification_time(self):
        older = self.directory("older", 100)
        newer = self.directory("newer", 300)
        hidden = self.directory(".hidden", 200)
        paths = json.loads(self.success(self.python("dir_picker.py", "--list", "--json")))
        self.assertEqual(paths, [str(self.root), str(newer), str(hidden), str(older)])

    def test_directory_picker_searches_name_and_preserves_spaces_unicode(self):
        selected = self.directory("Target space & 한글", 100)
        result = self.python("dir_picker.py", "--json", extra={"FZF_DEFAULT_OPTS": "--filter=Target"})
        self.assertEqual(json.loads(self.success(result)), str(selected))
        result = self.python("dir_picker.py", "--json", extra={"FZF_DEFAULT_OPTS": "--filter=helpers"})
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")

    def test_directory_cancel_changes_no_cwd(self):
        self.directory("target", 100)
        result = self.aliases('c; print $env.PWD', extra={"FZF_DEFAULT_OPTS": "--filter=ABSENT"})
        self.assertEqual(self.success(result), str(self.data))

    def test_c_cv_and_direct_path_navigation(self):
        target = self.directory("target 한글", 100)
        for command in ["c", "cv", "cl"]:
            with self.subTest(command=command):
                result = self.aliases(f'{command} {json.dumps(str(target), ensure_ascii=False)}; print $env.PWD')
                self.assertEqual(self.success(result).splitlines()[-1], str(target))

    def test_file_recency_depth_and_control_flags(self):
        old = self.file("old.txt", modified=100)
        new = self.file("new space & 한글.txt", modified=300)
        hidden = self.file(".hidden", modified=200)
        nested = self.data / "nested"
        nested.mkdir()
        (nested / "deep.txt").touch()
        (self.data / ".git").mkdir()
        (self.data / ".git/secret").touch()
        paths = json.loads(self.success(self.python("file_picker.py", "--list", "--json", "--max-depth=1")))
        self.assertEqual(paths, [str(new), str(hidden), str(old)])
        paths = json.loads(self.success(self.python("file_picker.py", "--list", "--json", "--no-hidden")))
        self.assertIn(str(nested / "deep.txt"), paths)
        self.assertNotIn(str(hidden), paths)
        self.assertFalse(any("secret" in path for path in paths))

    def test_file_selection_and_cancel(self):
        target = self.file("Target space & 한글.txt")
        result = self.python("file_picker.py", "--json", extra={"FZF_DEFAULT_OPTS": "--filter=Target"})
        self.assertEqual(json.loads(self.success(result)), str(target))
        result = self.python("file_picker.py", "--json", extra={"FZF_DEFAULT_OPTS": "--filter=ABSENT"})
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")

    def test_file_ignore_override(self):
        self.file("ignored.txt")
        (self.data / ".ignore").write_text("ignored.txt\n", encoding="utf-8")
        normal = json.loads(self.success(self.python("file_picker.py", "--list", "--json")))
        override = json.loads(self.success(self.python("file_picker.py", "--list", "--json", "--no-ignore")))
        self.assertNotIn(str(self.data / "ignored.txt"), normal)
        self.assertIn(str(self.data / "ignored.txt"), override)

    def test_cf_changes_to_selected_files_parent(self):
        nested = self.data / "nested"
        nested.mkdir()
        (nested / "UniqueTarget.txt").touch()
        result = self.aliases('cf; print $env.PWD', extra={"FZF_DEFAULT_OPTS": "--filter=UniqueTarget"})
        self.assertEqual(self.success(result).splitlines()[-1], str(nested))

    def test_preview_fallback_uses_index_not_shell_file_path(self):
        path = self.file("content & 한글.txt")
        path.write_text("Readable content\n", encoding="utf-8")
        index = self.root / "preview.json"
        index.write_text(json.dumps([str(path)]), encoding="utf-8")
        self.assertIn("Readable content", self.success(self.python("file_picker.py", "--preview", index, "0")))

    def test_file_picker_relative_display_and_fzf_preview(self):
        if str(BIN) not in sys.path:
            sys.path.insert(0, str(BIN))
        import file_picker

        env_file = self.file(".env")
        nested = self.data / "nested"
        nested.mkdir()
        deep = nested / "deep.txt"
        deep.write_text("Readable preview content\n", encoding="utf-8")
        target = self.file("Target space & 한글.txt")

        env_row = file_picker.candidate_row(0, str(env_file), env_file.stat(), root=self.data)
        deep_row = file_picker.candidate_row(1, str(deep), deep.stat(), root=self.data)
        self.assertTrue(env_row.endswith("\t.env"))
        self.assertTrue(deep_row.endswith("\tnested/deep.txt"))
        self.assertNotIn(str(self.data), env_row)
        self.assertNotIn("\\\\", deep_row)

        miss = self.python("file_picker.py", "--json", extra={"FZF_DEFAULT_OPTS": "--filter=helpers"})
        self.assertEqual(miss.returncode, 1)
        self.assertEqual(miss.stdout, "")
        hit = self.python("file_picker.py", "--json", extra={"FZF_DEFAULT_OPTS": "--filter=Target"})
        self.assertEqual(json.loads(self.success(hit)), str(target))

        preview_output = self.root / "file-preview.txt"
        fzf = shutil.which("fzf")
        probe = self.mock_bin / "fzf_file_probe.py"
        probe.write_text(
            "import subprocess, sys\n"
            "args = sys.argv[1:]\n"
            "preview = next(arg.split('=', 1)[1] for arg in args if arg.startswith('--preview='))\n"
            f"capture = {str(preview_output)!r}\n"
            "action = f'focus:execute-silent({preview} > \"{capture}\" 2>&1)+accept'\n"
            f"result = subprocess.run([{fzf!r}, *args, '--sync', '--query=deep', "
            "'--preview-window=hidden', '--bind', action], timeout=10)\n"
            "sys.exit(result.returncode)\n",
            encoding="utf-8",
        )
        (self.mock_bin / "fzf.cmd").write_text(
            f'@echo off\n"{sys.executable}" -X utf8 "{probe}" %*\n', encoding="utf-8"
        )
        selected = self.python("file_picker.py", "--json")
        self.assertEqual(json.loads(self.success(selected)), str(deep))
        self.assertTrue(preview_output.exists(), "fzf did not run the preview command")
        output = preview_output.read_text(encoding="utf-8", errors="replace")
        self.assertIn("Readable preview content", output)
        self.assertNotIn("is not recognized", output)

    def test_vc_discovers_hidden_gitignored_files_and_respects_flags(self):
        (self.data / ".git").mkdir()
        (self.data / ".gitignore").write_text(".env\n.env.*\n", encoding="utf-8")
        (self.data / ".ignore").write_text(".localenv\n", encoding="utf-8")
        (self.data / ".fdignore").write_text("fd_ignored/\n", encoding="utf-8")
        self.file(".env")
        self.file(".env.local")
        self.file(".localenv")
        self.file("normal.txt")
        winhidden = self.file("winhidden.txt")
        ctypes.windll.kernel32.SetFileAttributesW(str(winhidden), 0x02)
        sub = self.data / "sub"
        sub.mkdir()
        (sub / ".env").write_text("NESTED=1\n", encoding="utf-8")
        fd_ignored = self.data / "fd_ignored"
        fd_ignored.mkdir()
        (fd_ignored / "deep.txt").write_text("secret\n", encoding="utf-8")

        default_list = json.loads(self.success(self.python("vc.py", "--list", "--json")))
        for name in (".env", ".env.local", ".localenv", ".gitignore", "winhidden.txt", "normal.txt"):
            self.assertIn(name, default_list)
        self.assertNotIn("sub/.env", default_list)
        self.assertTrue(all(str(self.data) not in entry and "\\\\" not in entry for entry in default_list))

        depth2 = json.loads(self.success(self.python("vc.py", "--list", "--json", "-d", "2")))
        self.assertIn("sub/.env", depth2)
        self.assertNotIn("fd_ignored/deep.txt", depth2)
        self.assertNotIn(".localenv", depth2)

        depth2_all = json.loads(self.success(self.python("vc.py", "--list", "--json", "-d", "2", "--no-ignore")))
        self.assertIn("fd_ignored/deep.txt", depth2_all)
        self.assertIn(".localenv", depth2_all)

        respected = json.loads(self.success(self.python("vc.py", "--list", "--json", "--respect-ignore")))
        self.assertNotIn(".env", respected)
        self.assertIn("normal.txt", respected)

        no_hidden = json.loads(self.success(self.python("vc.py", "--list", "--json", "--no-hidden")))
        self.assertNotIn(".env", no_hidden)
        self.assertNotIn(".gitignore", no_hidden)
        self.assertIn("normal.txt", no_hidden)

        editor_out = self.root / "vc-no-launch.json"
        record_editor = self.mock_bin / "record_editor.py"
        record_editor.write_text(
            f"import json, pathlib, sys\npathlib.Path({str(editor_out)!r}).write_text(json.dumps(sys.argv[1:]), encoding='utf-8')\n",
            encoding="utf-8",
        )
        miss = self.python(
            "vc.py",
            extra={
                "EDITOR": f'"{sys.executable}" -X utf8 "{record_editor}"',
                "FZF_DEFAULT_OPTS": "--filter=helpers",
            },
        )
        self.assertEqual(miss.returncode, 0, miss.stderr)
        self.assertFalse(editor_out.exists())

    def test_vc_and_vv_work_in_nu_pwsh_and_windows_powershell(self):
        (self.data / ".git").mkdir()
        (self.data / ".gitignore").write_text(".env\n", encoding="utf-8")
        self.file(".env")
        self.file("Target space & 한글.txt")

        editor_out = self.root / "editor-args.json"
        record_editor = self.mock_bin / "record_editor.py"
        record_editor.write_text(
            "import json, pathlib, sys\n"
            f"pathlib.Path({str(editor_out)!r}).write_text("
            "json.dumps(sys.argv[1:], ensure_ascii=False), encoding='utf-8')\n",
            encoding="utf-8",
        )
        editor_env = f'"{sys.executable}" -X utf8 "{record_editor}"'

        # Nu: alias.nu no longer defines vc, so vc.cmd handles it.
        editor_out.unlink(missing_ok=True)
        nu_hit = self.aliases("vc", extra={"EDITOR": editor_env, "FZF_DEFAULT_OPTS": "--filter=.env"})
        self.assertEqual(nu_hit.returncode, 0, nu_hit.stderr)
        self.assertEqual(json.loads(editor_out.read_text(encoding="utf-8")), [".env"])

        editor_out.unlink(missing_ok=True)
        nu_cancel = self.aliases("vc", extra={"EDITOR": editor_env, "FZF_DEFAULT_OPTS": "--filter=ABSENT"})
        self.assertEqual(nu_cancel.returncode, 0, nu_cancel.stderr)
        self.assertFalse(editor_out.exists())

        profile = REPO / "Documents/PowerShell/Microsoft.PowerShell_profile.ps1"
        for shell in ("pwsh", "powershell.exe"):
            for cmd_name in ("vc", "vv"):
                with self.subTest(shell=shell, cmd=cmd_name):
                    editor_out.unlink(missing_ok=True)
                    code = f". '{profile}'; $env:Path = '{BIN};' + $env:Path; $env:EDITOR = '{editor_env}'; {cmd_name}"
                    res = self.run_command(
                        [shell, "-NoProfile", "-Command", code],
                        extra={"FZF_DEFAULT_OPTS": "--filter=.env"},
                    )
                    self.assertEqual(res.returncode, 0, res.stderr)
                    self.assertEqual(json.loads(editor_out.read_text(encoding="utf-8")), [".env"])

            with self.subTest(shell=shell, cmd="cancel"):
                editor_out.unlink(missing_ok=True)
                code = f". '{profile}'; $env:Path = '{BIN};' + $env:Path; $env:EDITOR = '{editor_env}'; vc"
                res = self.run_command(
                    [shell, "-NoProfile", "-Command", code],
                    extra={"FZF_DEFAULT_OPTS": "--filter=ABSENT"},
                )
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertFalse(editor_out.exists())

        # Windows PowerShell 5.1 with Unicode + spaces + '&' in filename.
        editor_out.unlink(missing_ok=True)
        code = f". '{profile}'; $env:Path = '{BIN};' + $env:Path; $env:EDITOR = '{editor_env}'; vc"
        winps_unicode = self.run_command(
            ["powershell.exe", "-NoProfile", "-Command", code],
            extra={"FZF_DEFAULT_OPTS": "--filter=Target"},
        )
        self.assertEqual(winps_unicode.returncode, 0, winps_unicode.stderr)
        self.assertEqual(json.loads(editor_out.read_text(encoding="utf-8")), ["Target space & 한글.txt"])

    def test_listing_sort_defaults_reverse_and_extension(self):
        self.file("a.txt", size=1, modified=300)
        self.file("z.py", size=100, modified=100)
        self.file(".hidden", size=10, modified=200)
        expected = {"ls-by-name": [".hidden", "a.txt", "z.py"], "ls-by-size": ["z.py", ".hidden", "a.txt"],
                    "ls-by-time": ["a.txt", ".hidden", "z.py"]}
        for name, names in expected.items():
            with self.subTest(name=name):
                normal = self.success(self.python("listing.py", name, *PLAIN)).splitlines()
                reverse = self.success(self.python("listing.py", name, *PLAIN, "-lr")).splitlines()
                self.assertEqual(normal, names)
                self.assertEqual(reverse, names[::-1])
        self.file("b.py")
        names = self.success(self.python("listing.py", "ls-by-extension", *PLAIN)).splitlines()
        self.assertLess(names.index("b.py"), names.index("z.py"))

    def test_listing_filters_tree_depth_and_no_truncation(self):
        nested = self.data / "one/two"
        nested.mkdir(parents=True)
        (nested / "deep").touch()
        self.file("file.txt")
        self.assertEqual(self.success(self.python("listing.py", "ls-dirs", *PLAIN)), "one")
        self.assertEqual(self.success(self.python("listing.py", "ls-files", *PLAIN)), "file.txt")
        self.assertNotIn("deep", self.success(self.python("listing.py", "ls-tree", *PLAIN)))
        self.assertIn("deep", self.success(self.python("listing.py", "ls-tree", *PLAIN, "--level=3")))
        for index in range(450):
            self.file(f"entry-{index:03}.txt")
        self.assertEqual(len(self.success(self.python("listing.py", "ls-by-name", *PLAIN)).splitlines()), 452)

    def test_listing_literal_option_filename(self):
        self.file("--no-pager")
        self.assertEqual(self.success(self.python("listing.py", "ls-by-name", *PLAIN, "--", "--no-pager")), "--no-pager")

    def test_just_selection_and_cancel_do_not_execute_recipe(self):
        file = self.justfile()
        selected = self.nu("just-pick-and-print.nu", "-f", file, "-d", self.data, extra={"FZF_DEFAULT_OPTS": "--filter=test-it"})
        self.assertEqual(self.success(selected), "test-it")
        cancelled = self.nu("just-pick-and-print.nu", "-f", file, "-d", self.data, extra={"FZF_DEFAULT_OPTS": "--filter=ABSENT"})
        self.assertEqual(self.success(cancelled), "")

    def test_just_preview_runs_through_fzf_windows_shell(self):
        file = self.justfile()
        preview_output = self.root / "preview output 한글.txt"
        fzf = shutil.which("fzf")
        probe = self.mock_bin / "fzf_probe.py"
        # Use fzf's own executor and placeholder expansion without manual input.
        # Filter mode skips previews and would miss Windows shell quoting bugs.
        probe.write_text(
            "import subprocess, sys\n"
            "args = sys.argv[1:]\n"
            "preview = args[args.index('--preview') + 1]\n"
            f"capture = {str(preview_output)!r}\n"
            "action = f'focus:execute-silent({preview} > \"{capture}\" 2>&1)+accept'\n"
            f"result = subprocess.run([{fzf!r}, *args, '--sync', "
            "'--preview-window=hidden', '--bind', action], timeout=10)\n"
            "sys.exit(result.returncode)\n",
            encoding="utf-8",
        )
        (self.mock_bin / "fzf.cmd").write_text(
            f'@echo off\n"{sys.executable}" -X utf8 "{probe}" %*\n', encoding="utf-8"
        )
        for extra in [{}, {"SHELL": "powershell.exe", "FZF_DEFAULT_OPTS": "--with-shell=powershell.exe"}]:
            with self.subTest(extra=extra):
                preview_output.unlink(missing_ok=True)
                selected = self.nu("just-pick-and-print.nu", "-f", file, "-d", self.data, extra=extra)
                self.assertEqual(self.success(selected), "build")
                self.assertTrue(preview_output.exists(), "fzf did not run the preview command")
                output = preview_output.read_text(encoding="utf-8", errors="replace")
                self.assertIn("build:", output)
                self.assertIn("@echo BUILD_EXECUTED", output)
                self.assertNotIn("is not recognized", output)

    def test_n_jj_and_ni_print_editable_actual_just_commands(self):
        self.justfile()
        for command in ["n", "jj", "ji"]:
            self.assertEqual(self.success(self.aliases(command, extra={"FZF_DEFAULT_OPTS": "--filter=test-it"})), 'just "test-it"')
        nested = self.data / ".just"
        nested.mkdir()
        shutil.copyfile(self.data / "justfile", nested / "justfile")
        self.assertEqual(self.success(self.aliases("ni", extra={"FZF_DEFAULT_OPTS": "--filter=test-it"})),
                         'just -f "./.just/justfile" -d . "test-it"')
        self.assertIn("TEST_EXECUTED", self.success(self.aliases("n test-it")))
        remotes = self.root / "my remotes dir"
        remotes.mkdir()
        remotes_justfile = remotes / "justfile"
        shutil.copyfile(self.data / "justfile", remotes_justfile)
        remotes_env = {"MY_REMOTES": str(remotes), "FZF_DEFAULT_OPTS": "--filter=test-it"}
        self.assertEqual(
            self.success(self.aliases("nr", extra=remotes_env)),
            f"just -f {json.dumps(str(remotes_justfile), ensure_ascii=False)} -d . \"test-it\"",
        )
        self.assertEqual(
            self.success(self.aliases("nr", extra={"MY_REMOTES": str(remotes), "FZF_DEFAULT_OPTS": "--filter=ABSENT"})),
            "",
        )
        self.assertIn("TEST_EXECUTED", self.success(self.aliases("nr test-it", extra={"MY_REMOTES": str(remotes)})))

    def test_nr_unwraps_ssh_recipes_in_nu_and_powershell(self):
        remotes = self.root / "nr remotes"
        remotes.mkdir()
        remotes_jf = remotes / "justfile"
        remotes_jf.write_text(
            'set shell := ["cmd.exe", "/d", "/c"]\n\n'
            "dev2-server:\n"
            "    ssh dev2-server\n\n"
            "tunnel:\n"
            "    ssh -L 9001:127.0.0.1:9001 dev2-server\n\n"
            "chained:\n"
            "    ssh dev2-server && echo done\n\n"
            "non-ssh:\n"
            "    @echo NON_SSH_OK\n",
            encoding="utf-8",
        )
        ssh_log = self.root / "ssh_call.json"
        mock_ssh_py = self.mock_bin / "mock_ssh.py"
        mock_ssh_py.write_text(
            "import ctypes, ctypes.wintypes as wt, json, os, pathlib, sys\n"
            "TH32CS_SNAPPROCESS = 0x2\n"
            "class PROCESSENTRY32W(ctypes.Structure):\n"
            "    _fields_ = [('dwSize', wt.DWORD), ('cntUsage', wt.DWORD), ('th32ProcessID', wt.DWORD),\n"
            "                ('th32DefaultHeapID', ctypes.c_size_t), ('th32ModuleID', wt.DWORD),\n"
            "                ('cntThreads', wt.DWORD), ('th32ParentProcessID', wt.DWORD),\n"
            "                ('pcPriClassBase', wt.LONG), ('dwFlags', wt.DWORD), ('szExeFile', wt.WCHAR * 260)]\n"
            "procs = {}\n"
            "snap = ctypes.windll.kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)\n"
            "pe = PROCESSENTRY32W(); pe.dwSize = ctypes.sizeof(pe)\n"
            "if ctypes.windll.kernel32.Process32FirstW(snap, ctypes.byref(pe)):\n"
            "    while True:\n"
            "        procs[pe.th32ProcessID] = (pe.th32ParentProcessID, pe.szExeFile)\n"
            "        if not ctypes.windll.kernel32.Process32NextW(snap, ctypes.byref(pe)): break\n"
            "ctypes.windll.kernel32.CloseHandle(snap)\n"
            "ancestors, pid, seen = [], os.getppid(), set()\n"
            "while pid and pid in procs and pid not in seen:\n"
            "    seen.add(pid); ppid, name = procs[pid]; ancestors.append(name); pid = ppid\n"
            f"pathlib.Path({str(ssh_log)!r}).write_text(json.dumps({{'args': sys.argv[1:], 'ancestors': ancestors}}), encoding='utf-8')\n",
            encoding="utf-8",
        )
        (self.mock_bin / "ssh.cmd").write_text(
            f'@echo off\n"{sys.executable}" -X utf8 "{mock_ssh_py}" %*\n',
            encoding="utf-8",
        )

        # Nushell
        nu_env = {"MY_REMOTES": str(remotes)}
        self.assertEqual(
            self.success(self.aliases("nr", extra={**nu_env, "FZF_DEFAULT_OPTS": "--filter=dev2-server"})),
            "ssh dev2-server",
        )
        self.assertEqual(
            self.success(self.aliases("nr", extra={**nu_env, "FZF_DEFAULT_OPTS": "--filter=tunnel"})),
            "ssh -L 9001:127.0.0.1:9001 dev2-server",
        )
        self.assertEqual(
            self.success(self.aliases("nr", extra={**nu_env, "FZF_DEFAULT_OPTS": "--filter=chained"})),
            f'just -f {json.dumps(str(remotes_jf), ensure_ascii=False)} -d . "chained"',
        )
        ssh_log.unlink(missing_ok=True)
        self.success(self.aliases("nr dev2-server", extra=nu_env))
        rec = json.loads(ssh_log.read_text(encoding="utf-8"))
        self.assertEqual(rec["args"], ["dev2-server"])
        self.assertNotIn("just.exe", [n.lower() for n in rec["ancestors"]])

        ssh_log.unlink(missing_ok=True)
        self.success(self.aliases("nr tunnel", extra=nu_env))
        rec = json.loads(ssh_log.read_text(encoding="utf-8"))
        self.assertEqual(rec["args"], ["-L", "9001:127.0.0.1:9001", "dev2-server"])
        self.assertNotIn("just.exe", [n.lower() for n in rec["ancestors"]])

        self.assertIn("NON_SSH_OK", self.success(self.aliases("nr non-ssh", extra=nu_env)))
        summary = self.success(self.aliases("nr --summary", extra=nu_env))
        self.assertIn("dev2-server", summary)

        # PowerShell 7 and Windows PowerShell 5.1
        quoted_jf = "'" + str(remotes_jf).replace("'", "''") + "'"
        for shell in ("pwsh", "powershell"):
            with self.subTest(shell=shell):
                self.assertEqual(
                    self.success(self.run_ps(shell, "nr", extra={**nu_env, "FZF_DEFAULT_OPTS": "--filter=dev2-server"})),
                    "ssh dev2-server",
                )
                self.assertEqual(
                    self.success(self.run_ps(shell, "nr", extra={**nu_env, "FZF_DEFAULT_OPTS": "--filter=tunnel"})),
                    "ssh -L 9001:127.0.0.1:9001 dev2-server",
                )
                self.assertEqual(
                    self.success(self.run_ps(shell, "nr", extra={**nu_env, "FZF_DEFAULT_OPTS": "--filter=chained"})),
                    f'just -f {quoted_jf} -d . "chained"',
                )
                ssh_log.unlink(missing_ok=True)
                self.success(self.run_ps(shell, "nr dev2-server", extra=nu_env))
                rec = json.loads(ssh_log.read_text(encoding="utf-8"))
                self.assertEqual(rec["args"], ["dev2-server"])
                self.assertNotIn("just.exe", [n.lower() for n in rec["ancestors"]])

                ssh_log.unlink(missing_ok=True)
                self.success(self.run_ps(shell, "nr tunnel", extra=nu_env))
                rec = json.loads(ssh_log.read_text(encoding="utf-8"))
                self.assertEqual(rec["args"], ["-L", "9001:127.0.0.1:9001", "dev2-server"])
                self.assertNotIn("just.exe", [n.lower() for n in rec["ancestors"]])

                self.assertIn("NON_SSH_OK", self.success(self.run_ps(shell, "nr non-ssh", extra=nu_env)))
                ps_summary = self.success(self.run_ps(shell, "nr --summary", extra=nu_env))
                self.assertIn("dev2-server", ps_summary)

    def test_project_roots_depth_names_and_cancel(self):
        target = self.directory("ProjectTarget", 100)
        (target / "deep").mkdir()
        extra = {"FIND_PROJECT_ROOTS": str(self.data), "FZF_DEFAULT_OPTS": "--filter=ProjectTarget"}
        selected = self.nu("find-project.nu", "--json", "--depth=1", extra=extra)
        self.assertEqual(json.loads(self.success(selected)), str(target))
        extra["FZF_DEFAULT_OPTS"] = "--filter=deep"
        self.assertEqual(self.success(self.nu("find-project.nu", "--json", "--depth=1", extra=extra)), "")
        extra["FZF_DEFAULT_OPTS"] = "--filter=data"
        self.assertEqual(self.success(self.nu("find-project.nu", "--json", extra=extra)), "")

    def test_invalid_project_roots_and_depth(self):
        for args, extra in [(["--depth=0"], {}), ([], {"FIND_PROJECT_ROOTS": "C:relative"}),
                            ([], {"FIND_PROJECT_ROOTS": str(self.data) + ";"})]:
            self.assertNotEqual(self.nu("find-project.nu", *args, extra=extra).returncode, 0)

    def test_git_diffview_ranges_working_and_cancel(self):
        self.git_repository()
        base = self.success(self.run_command(["git", "rev-parse", "HEAD~1"]))
        target = self.success(self.run_command(["git", "rev-parse", "HEAD"]))
        command = self.success(self.nu("git-diffview.nu", "-p", "-3", "HEAD~1", "HEAD"))
        self.assertEqual(command, f'nvim -c "DiffviewOpen {base}...{target}"')
        self.assertEqual(self.success(self.nu("git-diffview.nu", "-p", "-w")), 'nvim -c "DiffviewOpen"')
        self.assertEqual(self.success(self.nu("git-diffview.nu", "-p", extra={"FZF_DEFAULT_OPTS": "--filter=ABSENT"})), "")

    def test_git_diffnav_graph_selection_and_printed_command(self):
        self.git_repository()
        path_without_diffnav = os.pathsep.join(
            entry for entry in self.env["PATH"].split(os.pathsep)
            if not entry or shutil.which("diffnav", path=entry) is None
        )
        command = self.success(self.nu("git-diffnav.nu", "-p", "HEAD~1", "HEAD", extra={"PATH": path_without_diffnav}))
        self.assertEqual(command, 'git diff "HEAD~1" "HEAD" | ^"less" -FRX')
        (self.mock_bin / "diffnav.cmd").write_text("@echo off\n", encoding="utf-8")
        auto_result = self.nu("git-diffnav.nu", "-p", "HEAD~1", "HEAD")
        self.assertEqual(auto_result.returncode, 0, auto_result.stderr)
        self.assertEqual(auto_result.stdout.rstrip("\r\n"), 'git diff "HEAD~1" "HEAD" | ^"diffnav"')
        override = self.success(self.nu("git-diffnav.nu", "-p", "HEAD~1", "HEAD", extra={"GIT_DIFFNAV_PAGER": "less"}))
        self.assertEqual(override, 'git diff "HEAD~1" "HEAD" | ^"less" -FRX')
        selected = self.nu("git-diffnav.nu", "-p", extra={"FZF_DEFAULT_OPTS": "--filter=second"})
        self.assertIn("git diff", self.success(selected))
        self.assertNotEqual(self.nu("git-diffnav.nu", "-p", "ABSENT", "HEAD").returncode, 0)

    def test_rerun_help_and_missing_command(self):
        self.assertIn("command", self.success(self.nu("rerun-on-enter.nu", "--help")))
        self.assertNotEqual(self.nu("rerun-on-enter.nu").returncode, 0)

    def test_cz_uses_isolated_zoxide_database(self):
        if not shutil.which("zoxide", path=self.env["PATH"]):
            self.skipTest("zoxide not installed")
        target = self.directory("ZoxideTarget", 100)
        self.success(self.run_command(["zoxide", "add", str(target)]))
        result = self.aliases('cz ZoxideTarget; print $env.PWD', extra={"FZF_DEFAULT_OPTS": "--filter=ZoxideTarget"})
        self.assertEqual(self.success(result).splitlines()[-1], str(target))

    def run_ps(self, shell, code, *, profile=None, extra=None, stdin=None):
        ps_home = self.root / f"ps_home_{shell}"
        ps_home.mkdir(parents=True, exist_ok=True)
        env_extra = {"HOME": str(ps_home), "USERPROFILE": str(ps_home), "TERM": "dumb", **(extra or {})}
        script_profile = profile or (REPO / "Documents/PowerShell/Microsoft.PowerShell_profile.ps1")
        escaped_profile = str(script_profile).replace("'", "''")
        full_code = f". '{escaped_profile}'\n{code}"
        encoded = base64.b64encode(full_code.encode("utf-16-le")).decode("ascii")
        return self.run_command([shell, "-NoProfile", "-EncodedCommand", encoded], extra=env_extra, stdin=stdin)

    def test_powershell_c_cv_and_picker_cancel(self):
        target = self.directory("PowerShellTarget 한글", 100)
        for shell in ("pwsh", "powershell"):
            with self.subTest(shell=shell):
                for command in ["c", "cv", "cl"]:
                    code = f"{command} '{target}'; (Get-Location).Path"
                    self.assertEqual(self.success(self.run_ps(shell, code)).splitlines()[-1], str(target))
                code = "c; (Get-Location).Path"
                result = self.run_ps(shell, code, extra={"FZF_DEFAULT_OPTS": "--filter=ABSENT"})
                self.assertEqual(self.success(result).splitlines()[-1], str(self.data))

    def test_fresh_nushell_starts_without_optional_tools(self):
        task_home = self.root / "fresh home"
        config = task_home / "AppData/Roaming/nushell"
        config.mkdir(parents=True)
        for name in ["env.nu", "config.nu", "alias.nu", "eza.nu"]:
            shutil.copyfile(REPO / "AppData/Roaming/nushell" / name, config / name)
        extra = {"USERPROFILE": str(task_home), "HOME": str(task_home), "APPDATA": str(task_home / "AppData/Roaming"),
                 "LOCALAPPDATA": str(task_home / "AppData/Local"), "HERDR_ENV": "",
                 "PATH": str(Path(NU).parent) + os.pathsep + str(Path(os.environ["WINDIR"]) / "System32")}
        result = self.run_command([NU, "--env-config", str(config / "env.nu"), "--config", str(config / "config.nu"),
                                   "-c", 'print "STARTUP_OK"'], extra=extra)
        self.assertEqual(self.success(result), "STARTUP_OK")
        self.assertEqual(result.stderr, "")
        self.assertEqual((config / "mise.nu").read_text(encoding="utf-8"), "")
        self.assertEqual((config / "zoxide.nu").read_text(encoding="utf-8"), "")
        self.assertEqual((config / "carapace.nu").read_text(encoding="utf-8"), "")

    def test_nushell_atuin_init_isolates_from_host_profile(self):
        task_home = self.root / "atuin isolated home"
        config = task_home / "AppData/Roaming/nushell"
        config.mkdir(parents=True)
        for name in ["env.nu", "config.nu", "alias.nu", "eza.nu"]:
            shutil.copyfile(REPO / "AppData/Roaming/nushell" / name, config / name)
        extra = {
            "USERPROFILE": str(task_home),
            "HOME": str(task_home),
            "APPDATA": str(task_home / "AppData/Roaming"),
            "LOCALAPPDATA": str(task_home / "AppData/Local"),
            "HERDR_ENV": "",
            "PATH": str(Path(NU).parent) + os.pathsep + str(Path(os.environ["WINDIR"]) / "System32"),
        }
        # Without a local init.nu under task_home, host ~/.local/share/atuin/init.nu must NOT load.
        without_local = self.run_command(
            [
                NU,
                "--env-config",
                str(config / "env.nu"),
                "--config",
                str(config / "config.nu"),
                "-c",
                'print ($env.ATUIN_ISOLATION_MARKER? | default "NONE")',
            ],
            extra=extra,
        )
        self.assertEqual(self.success(without_local), "NONE")
        self.assertEqual(without_local.stderr, "")

        # With an init.nu under task_home, config.nu loads that isolated file.
        local_atuin = task_home / ".local/share/atuin/init.nu"
        local_atuin.parent.mkdir(parents=True)
        local_atuin.write_text('$env.ATUIN_ISOLATION_MARKER = "ISOLATED_OK"\n', encoding="utf-8")
        with_local = self.run_command(
            [
                NU,
                "--env-config",
                str(config / "env.nu"),
                "--config",
                str(config / "config.nu"),
                "-c",
                'print ($env.ATUIN_ISOLATION_MARKER? | default "NONE")',
            ],
            extra=extra,
        )
        self.assertEqual(self.success(with_local), "ISOLATED_OK")
        self.assertEqual(with_local.stderr, "")

    def test_nushell_strips_deprecated_mise_no_infer_flag(self):
        task_home = self.root / "mise home"
        config = task_home / "AppData/Roaming/nushell"
        config.mkdir(parents=True)
        for name in ["env.nu", "config.nu", "alias.nu", "eza.nu"]:
            shutil.copyfile(REPO / "AppData/Roaming/nushell" / name, config / name)
        mise_bin = self.root / "mise_bin"
        mise_bin.mkdir()
        mock_script = mise_bin / "mock_mise.py"
        mock_script.write_text(
            "import os, sys\n"
            "if os.environ.get('MOCK_MISE_FAIL'):\n"
            "    sys.exit(1)\n"
            "print(\n"
            "    'def \"parse vars\" [] {\\n'\n"
            "    '  $in | from csv --noheaders --no-infer | rename \\'op\\' \\'name\\' \\'value\\'\\n'\n"
            "    '}\\n'\n"
            "    'export-env {\\n'\n"
            "    '  \\'\\' | parse vars | ignore\\n'\n"
            "    '}'\n"
            ")\n",
            encoding="utf-8",
        )
        (mise_bin / "mise.cmd").write_text(
            f'@echo off\n"{sys.executable}" -X utf8 "{mock_script}" %*\n',
            encoding="utf-8",
        )
        extra = {
            "USERPROFILE": str(task_home),
            "HOME": str(task_home),
            "APPDATA": str(task_home / "AppData/Roaming"),
            "LOCALAPPDATA": str(task_home / "AppData/Local"),
            "HERDR_ENV": "",
            "PATH": os.pathsep.join([str(mise_bin), str(Path(NU).parent), str(Path(os.environ["WINDIR"]) / "System32")]),
        }
        result = self.run_command(
            [NU, "--env-config", str(config / "env.nu"), "--config", str(config / "config.nu"), "-c", 'print "STARTUP_OK"'],
            extra=extra,
        )
        self.assertEqual(self.success(result), "STARTUP_OK")
        self.assertEqual(result.stderr, "")
        mise_nu = (config / "mise.nu").read_text(encoding="utf-8")
        self.assertIn("from csv --noheaders", mise_nu)
        self.assertNotIn("--no-infer", mise_nu)

        failed = self.run_command(
            [NU, "--env-config", str(config / "env.nu"), "--config", str(config / "config.nu"), "-c", 'print "STARTUP_OK"'],
            extra={**extra, "MOCK_MISE_FAIL": "1", "NU_REFRESH_INIT_CACHE": "1"},
        )
        self.assertEqual(self.success(failed), "STARTUP_OK")
        self.assertEqual(failed.stderr, "")
        self.assertEqual((config / "mise.nu").read_text(encoding="utf-8"), "")

    def test_nushell_mise_hook_handles_moved_or_missing_binary(self):
        task_home = self.root / "mise move home"
        config = task_home / "AppData/Roaming/nushell"
        config.mkdir(parents=True)
        for name in ["env.nu", "config.nu", "alias.nu", "eza.nu"]:
            shutil.copyfile(REPO / "AppData/Roaming/nushell" / name, config / name)

        old_mise_bin = self.root / "old_mise_bin"
        new_mise_bin = self.root / "new_mise_bin"
        old_mise_bin.mkdir()
        new_mise_bin.mkdir()

        old_cmd = old_mise_bin / "mise.cmd"
        old_cmd_escaped = str(old_cmd).replace("\\", "\\\\")
        mock_script = self.root / "mock_mise_hook.py"
        mock_script.write_text(
            "import sys\n"
            "label = sys.argv[1]\n"
            "args = sys.argv[2:]\n"
            "exe = sys.argv[0]\n"
            "if args == ['activate', 'nu']:\n"
            f"    hardcoded = {old_cmd_escaped!r}\n"
            "    print(\n"
            "        'def \"parse vars\" [] {\\n'\n"
            "        '  $in | from csv --noheaders --no-infer | rename \\'op\\' \\'name\\' \\'value\\'\\n'\n"
            "        '}\\n'\n"
            "        'def --env \"update-env\" [] {\\n'\n"
            "        '  for $var in $in {\\n'\n"
            "        '    if $var.op == \"set\" {\\n'\n"
            "        '      load-env {($var.name): $var.value}\\n'\n"
            "        '    }\\n'\n"
            "        '  }\\n'\n"
            "        '}\\n'\n"
            "        'def --env add-hook [field: cell-path new_hook: any] {\\n'\n"
            "        '  let field = $field | split cell-path | update optional true | into cell-path\\n'\n"
            "        '  let old_config = $env.config? | default {}\\n'\n"
            "        '  let old_hooks = $old_config | get $field | default []\\n'\n"
            "        '  $env.config = ($old_config | upsert $field ($old_hooks ++ [$new_hook]))\\n'\n"
            "        '}\\n'\n"
            "        'export-env {\\n'\n"
            "        '  $env.MISE_SHELL = \"nu\"\\n'\n"
            "        '  let mise_hook = { condition: { \"MISE_SHELL\" in $env }, code: { mise_hook } }\\n'\n"
            "        '  add-hook hooks.pre_prompt $mise_hook\\n'\n"
            "        '}\\n'\n"
            "        'export def --env --wrapped main [command?: string, ...rest: string] {\\n'\n"
            "        '  if ($command == null) {\\n'\n"
            "        f'    ^\"{hardcoded}\"\\n'\n"
            "        '  } else {\\n'\n"
            "        f'    ^\"{hardcoded}\" $command ...$rest\\n'\n"
            "        '  }\\n'\n"
            "        '}\\n'\n"
            "        'def --env mise_hook [] {\\n'\n"
            "        f'  ^\"{hardcoded}\" hook-env -s nu\\n'\n"
            "        '    | parse vars\\n'\n"
            "        '    | update-env\\n'\n"
            "        '}'\n"
            "    )\n"
            "elif args == ['hook-env', '-s', 'nu']:\n"
            "    print(f'set,MOCK_MISE_SOURCE,{label}')\n"
            "elif args == ['--version']:\n"
            "    print(f'{label}_MISE')\n"
            "else:\n"
            "    sys.exit(2)\n",
            encoding="utf-8",
        )
        old_cmd.write_text(
            f'@echo off\n"{sys.executable}" -X utf8 "{mock_script}" OLD %*\n',
            encoding="utf-8",
        )
        (new_mise_bin / "mise.cmd").write_text(
            f'@echo off\n"{sys.executable}" -X utf8 "{mock_script}" NEW %*\n',
            encoding="utf-8",
        )

        base_extra = {
            "USERPROFILE": str(task_home),
            "HOME": str(task_home),
            "APPDATA": str(task_home / "AppData/Roaming"),
            "LOCALAPPDATA": str(task_home / "AppData/Local"),
            "HERDR_ENV": "",
        }
        old_path = os.pathsep.join([str(old_mise_bin), str(Path(NU).parent), str(Path(os.environ["WINDIR"]) / "System32")])
        cmd = [
            NU,
            "--env-config", str(config / "env.nu"),
            "--config", str(config / "config.nu"),
        ]

        # Generate mise.nu while old_mise_bin is present, then verify initial hook and command.
        initial_code = (
            "let hook = ($env.config.hooks.pre_prompt | last); "
            "do --env $hook.code; "
            "print $'SOURCE=($env.MOCK_MISE_SOURCE?)'; "
            "print $'VER=(mise --version)'"
        )
        initial = self.run_command([*cmd, "-c", initial_code], extra={**base_extra, "PATH": old_path})
        initial_out = self.success(initial)
        self.assertEqual(initial.stderr, "")
        self.assertIn("SOURCE=OLD", initial_out)
        self.assertIn("VER=OLD_MISE", initial_out)

        mise_nu = (config / "mise.nu").read_text(encoding="utf-8")
        self.assertIn("safe-hook-v2", mise_nu)
        self.assertIn("def mise-resolve-exe []", mise_nu)
        self.assertIn("which -a mise", mise_nu)
        self.assertIn("if $exe == null { return }", mise_nu)

        # Case A: old binary removed mid-session while a replacement exists on PATH.
        # `use` loads the already-generated mise.nu into memory (without re-running env.nu).
        moved_path = os.pathsep.join([str(new_mise_bin), str(Path(NU).parent), str(Path(os.environ["WINDIR"]) / "System32")])
        moved_code = (
            f"use {str(config / 'mise.nu')!r}; "
            f"rm --force {str(old_cmd)!r}; "
            "let hook = ($env.config.hooks.pre_prompt | last); "
            "do --env $hook.code; "
            "print $'SOURCE=($env.MOCK_MISE_SOURCE?)'; "
            "print $'VER=(mise --version)'"
        )
        moved = self.run_command([NU, "--no-config-file", "-c", moved_code], extra={**base_extra, "PATH": moved_path})
        moved_out = self.success(moved)
        self.assertEqual(moved.stderr, "")
        self.assertIn("SOURCE=NEW", moved_out)
        self.assertIn("VER=NEW_MISE", moved_out)

        # Case B: old binary removed mid-session with no replacement on PATH.
        # Verify the hook exits quietly with no error.
        missing_path = os.pathsep.join([str(Path(NU).parent), str(Path(os.environ["WINDIR"]) / "System32")])
        missing_code = (
            f"use {str(config / 'mise.nu')!r}; "
            "let hook = ($env.config.hooks.pre_prompt | last); "
            "do --env $hook.code; "
            "print 'HOOK_OK'"
        )
        missing = self.run_command([NU, "--no-config-file", "-c", missing_code], extra={**base_extra, "PATH": missing_path})
        self.assertEqual(self.success(missing), "HOOK_OK")
        self.assertEqual(missing.stderr, "")

    def test_nushell_mise_cache_preserves_live_path_and_isolates_activation(self):
        task_home = self.root / "mise path home"
        config = task_home / "AppData/Roaming/nushell"
        config.mkdir(parents=True)
        for name in ["env.nu", "config.nu", "alias.nu", "eza.nu"]:
            shutil.copyfile(REPO / "AppData/Roaming/nushell" / name, config / name)

        mise_bin = self.root / "mise_path_bin"
        initial_dir = self.root / "initial_only_dir"
        later_dir = self.root / "later_only_dir"
        fake_shims = self.root / "mise" / "shims"
        for d in (mise_bin, initial_dir, later_dir, fake_shims):
            d.mkdir(parents=True)

        mise_cmd = mise_bin / "mise.cmd"
        mise_cmd_escaped = str(mise_cmd).replace("\\", "\\\\")
        mock_script = self.root / "mock_mise_path.py"
        mock_script.write_text(
            "import os, sys\n"
            "args = sys.argv[1:]\n"
            "if args == ['activate', 'nu']:\n"
            "    leaked = [k for k in ('__MISE_DIFF', '__MISE_SESSION', '__MISE_ORIG_PATH', 'MISE_SHELL') if k in os.environ]\n"
            "    if leaked:\n"
            "        sys.stderr.write('LEAKED=' + ','.join(leaked) + '\\n')\n"
            "        sys.exit(9)\n"
            "    cur_path = os.environ.get('PATH', '')\n"
            f"    shims = {str(fake_shims)!r}\n"
            f"    hardcoded = {mise_cmd_escaped!r}\n"
            "    print('def \"parse vars\" [] {')\n"
            "    print('  $in | from csv --noheaders --no-infer | rename \\'op\\' \\'name\\' \\'value\\'')\n"
            "    print('}')\n"
            "    print('export-env {')\n"
            "    print(f\"  $env.__MISE_ORIG_PATH = r#'{cur_path}'#\")\n"
            "    print(f\"$env.Path = (r#'{shims};{cur_path}'# | split row (char esep))\")\n"
            "    print('}')\n"
            "    print('def --env mise_hook [] {')\n"
            "    print(f'  ^\"{hardcoded}\" hook-env -s nu')\n"
            "    print('    | parse vars')\n"
            "    print('}')\n"
            "else:\n"
            "    sys.exit(0)\n",
            encoding="utf-8",
        )
        mise_cmd.write_text(
            f'@echo off\n"{sys.executable}" -X utf8 "{mock_script}" %*\n',
            encoding="utf-8",
        )

        base_extra = {
            "USERPROFILE": str(task_home),
            "HOME": str(task_home),
            "APPDATA": str(task_home / "AppData/Roaming"),
            "LOCALAPPDATA": str(task_home / "AppData/Local"),
            "HERDR_ENV": "",
        }
        cmd = [
            NU,
            "--env-config", str(config / "env.nu"),
            "--config", str(config / "config.nu"),
        ]

        # Cold run with stale inherited __MISE_* vars and initial_dir on PATH.
        cold_path = os.pathsep.join([str(mise_bin), str(initial_dir), str(Path(NU).parent), str(Path(os.environ["WINDIR"]) / "System32")])
        cold = self.run_command(
            [*cmd, "-c", 'print "COLD_OK"'],
            extra={**base_extra, "PATH": cold_path, "__MISE_DIFF": "stale", "__MISE_SESSION": "stale"},
        )
        self.assertEqual(self.success(cold), "COLD_OK")
        self.assertEqual(cold.stderr, "")

        mise_nu = (config / "mise.nu").read_text(encoding="utf-8")
        self.assertIn("safe-hook-v2", mise_nu)
        self.assertNotIn(str(initial_dir), mise_nu)
        self.assertIn("$env.__MISE_ORIG_PATH = ($current_path | str join (char esep))", mise_nu)
        self.assertIn(json.dumps(str(fake_shims), ensure_ascii=False), mise_nu)

        # Warm cache-hit run with a different PATH (later_dir present, initial_dir absent).
        warm_path = os.pathsep.join([str(mise_bin), str(later_dir), str(Path(NU).parent), str(Path(os.environ["WINDIR"]) / "System32")])
        later_lit = json.dumps(str(later_dir), ensure_ascii=False)
        initial_lit = json.dumps(str(initial_dir), ensure_ascii=False)
        shims_lit = json.dumps(str(fake_shims), ensure_ascii=False)
        inspect_code = (
            f"let has_later = ($env.PATH | any {{|p| ($p | str lowercase) == ({later_lit} | str lowercase) }}); "
            f"let has_initial = ($env.PATH | any {{|p| ($p | str lowercase) == ({initial_lit} | str lowercase) }}); "
            f"let shims_count = ($env.PATH | where {{|p| ($p | str lowercase) == ({shims_lit} | str lowercase) }} | length); "
            f"let orig_has_later = (($env.__MISE_ORIG_PATH? | default '' | str lowercase) | str contains ({later_lit} | str lowercase)); "
            "print $'later=($has_later) initial=($has_initial) shims=($shims_count) orig_later=($orig_has_later)'"
        )
        warm = self.run_command([*cmd, "-c", inspect_code], extra={**base_extra, "PATH": warm_path})
        self.assertEqual(self.success(warm), "later=true initial=false shims=1 orig_later=true")
        self.assertEqual(warm.stderr, "")

    def test_nushell_init_cache_skips_regeneration_and_invalidates(self):
        task_home = self.root / "cache home"
        config = task_home / "AppData/Roaming/nushell"
        config.mkdir(parents=True)
        for name in ["env.nu", "config.nu", "alias.nu", "eza.nu"]:
            shutil.copyfile(REPO / "AppData/Roaming/nushell" / name, config / name)

        cache_bin = self.root / "cache_bin"
        cache_bin.mkdir()
        counts = self.root / "cache_counts"
        counts.mkdir()
        mock_py = cache_bin / "mock_init.py"
        mock_py.write_text(
            "import pathlib, sys\n"
            "tool = sys.argv[1]\n"
            "counter = pathlib.Path(sys.argv[2])\n"
            "n = int(counter.read_text(encoding='utf-8')) if counter.exists() else 0\n"
            "counter.write_text(str(n + 1), encoding='utf-8')\n"
            "print(f'# generated {tool} #{n + 1}')\n",
            encoding="utf-8",
        )
        tools = ("mise", "zoxide", "carapace", "starship")
        for tool in tools:
            (cache_bin / f"{tool}.cmd").write_text(
                f'@echo off\n"{sys.executable}" -X utf8 "{mock_py}" {tool} "{counts / tool}"\n',
                encoding="utf-8",
            )

        extra = {
            "USERPROFILE": str(task_home),
            "HOME": str(task_home),
            "APPDATA": str(task_home / "AppData/Roaming"),
            "LOCALAPPDATA": str(task_home / "AppData/Local"),
            "XDG_DATA_HOME": str(task_home / "AppData/Roaming"),
            "HERDR_ENV": "",
            "PATH": os.pathsep.join([str(cache_bin), str(Path(NU).parent), str(Path(os.environ["WINDIR"]) / "System32")]),
        }
        cmd = [
            NU,
            "--env-config", str(config / "env.nu"),
            "--config", str(config / "config.nu"),
            "-c", 'print "STARTUP_OK"',
        ]

        # 1. Cold run: each tool runs once and writes a cache header.
        cold = self.run_command(cmd, extra=extra)
        self.assertEqual(self.success(cold), "STARTUP_OK")
        self.assertEqual(cold.stderr, "")
        for tool in tools:
            self.assertEqual((counts / tool).read_text(encoding="utf-8").strip(), "1", tool)
        for init_file in [config / "mise.nu", config / "zoxide.nu", config / "carapace.nu", config / "vendor/autoload/starship.nu"]:
            self.assertTrue(init_file.read_text(encoding="utf-8").startswith("# nu-init-cache: "), init_file)

        # 2. Warm run: cache hit skips all external generators.
        warm = self.run_command(cmd, extra=extra)
        self.assertEqual(self.success(warm), "STARTUP_OK")
        self.assertEqual(warm.stderr, "")
        for tool in tools:
            self.assertEqual((counts / tool).read_text(encoding="utf-8").strip(), "1", tool)

        # 3. Forced refresh: every generator runs a second time.
        forced = self.run_command(cmd, extra={**extra, "NU_REFRESH_INIT_CACHE": "1"})
        self.assertEqual(self.success(forced), "STARTUP_OK")
        self.assertEqual(forced.stderr, "")
        for tool in tools:
            self.assertEqual((counts / tool).read_text(encoding="utf-8").strip(), "2", tool)

        # 4. Modified binary: only the changed tool regenerates.
        target_cmd = cache_bin / "zoxide.cmd"
        target_cmd.write_text(target_cmd.read_text(encoding="utf-8") + "rem bump\n", encoding="utf-8")
        bumped = self.run_command(cmd, extra=extra)
        self.assertEqual(self.success(bumped), "STARTUP_OK")
        self.assertEqual(bumped.stderr, "")
        self.assertEqual((counts / "zoxide").read_text(encoding="utf-8").strip(), "3")
        for tool in ("mise", "carapace", "starship"):
            self.assertEqual((counts / tool).read_text(encoding="utf-8").strip(), "2", tool)

    def test_nushell_carapace_integration(self):
        carapace = shutil.which("carapace", path=self.env["PATH"])
        if carapace is None:
            self.skipTest("carapace not installed")
        task_home = self.root / "carapace home"
        config = task_home / "AppData/Roaming/nushell"
        config.mkdir(parents=True)
        for name in ["env.nu", "config.nu", "alias.nu", "eza.nu"]:
            shutil.copyfile(REPO / "AppData/Roaming/nushell" / name, config / name)
        extra = {
            "USERPROFILE": str(task_home),
            "HOME": str(task_home),
            "APPDATA": str(task_home / "AppData/Roaming"),
            "LOCALAPPDATA": str(task_home / "AppData/Local"),
            "HERDR_ENV": "",
            "PATH": os.pathsep.join([str(Path(carapace).parent), str(Path(NU).parent), str(Path(os.environ["WINDIR"]) / "System32")]),
        }
        code = (
            "print ({ completer: ($env.config.completions.external.completer | describe), "
            "case_sensitive: $env.config.completions.case_sensitive, "
            "algorithm: $env.config.completions.algorithm } | to json -r)"
        )
        result = self.run_command(
            [NU, "--env-config", str(config / "env.nu"), "--config", str(config / "config.nu"), "-c", code],
            extra=extra,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        payload = json.loads(result.stdout.strip())
        self.assertEqual(payload, {"completer": "closure", "case_sensitive": False, "algorithm": "fuzzy"})
        carapace_nu = (config / "carapace.nu").read_text(encoding="utf-8")
        self.assertTrue(carapace_nu.startswith("# nu-init-cache: "))

    def test_nushell_handles_inherited_zoxide_hooked_string(self):
        zoxide = shutil.which("zoxide", path=self.env["PATH"])
        if not zoxide:
            self.skipTest("zoxide not installed")
        task_home = self.root / "zoxide home"
        config = task_home / "AppData/Roaming/nushell"
        config.mkdir(parents=True)
        for name in ["env.nu", "config.nu", "alias.nu", "eza.nu"]:
            shutil.copyfile(REPO / "AppData/Roaming/nushell" / name, config / name)
        extra = {
            "USERPROFILE": str(task_home),
            "HOME": str(task_home),
            "APPDATA": str(task_home / "AppData/Roaming"),
            "LOCALAPPDATA": str(task_home / "AppData/Local"),
            "HERDR_ENV": "",
            "__zoxide_hooked": "true",
            "PATH": os.pathsep.join([str(Path(zoxide).parent), str(Path(NU).parent), str(Path(os.environ["WINDIR"]) / "System32")]),
        }
        zoxide_path = json.dumps(str(config / "zoxide.nu"), ensure_ascii=False)
        code = (
            "let before = ($env.config.hooks.env_change.PWD | length); "
            f"source {zoxide_path}; "
            "let after = ($env.config.hooks.env_change.PWD | length); "
            'print $"($env.__zoxide_hooked? | describe),($before),($after)"'
        )
        result = self.run_command(
            [NU, "--env-config", str(config / "env.nu"), "--config", str(config / "config.nu"), "-c", code],
            extra=extra,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        kind, before, after = result.stdout.strip().split(",")
        self.assertIn(kind, ("bool", "nothing"))
        self.assertGreaterEqual(int(before), 2)
        self.assertEqual(int(after), int(before))

    def install_agent_mocks(self):
        echo_script = self.mock_bin / "echo_args.py"
        echo_script.write_text("import json, sys\nprint(json.dumps(sys.argv[1:]))\n", encoding="utf-8")
        for tool in ("claude", "codex"):
            (self.mock_bin / f"{tool}.cmd").write_text(
                f'@echo off\n"{sys.executable}" -X utf8 "{echo_script}" %*\n', encoding="utf-8"
            )

    def test_nushell_ai_cx_bypass_and_cxx(self):
        self.install_agent_mocks()
        self.assertEqual(
            json.loads(self.success(self.aliases('ai --resume "hello world"'))),
            ["--dangerously-skip-permissions", "--resume", "hello world"],
        )
        self.assertEqual(
            json.loads(self.success(self.aliases('cx exec "check status"'))),
            ["--dangerously-bypass-approvals-and-sandbox", "exec", "check status"],
        )
        nested = self.data / "sub/DeepTarget"
        nested.mkdir(parents=True)
        result = self.aliases("cxx; print $env.PWD", extra={"FZF_DEFAULT_OPTS": "--filter=DeepTarget"})
        self.assertEqual(self.success(result).splitlines()[-1], str(nested))

    def test_powershell_ai_cx_bypass_and_cxx(self):
        self.install_agent_mocks()
        nested = self.data / "sub/DeepTarget 한글"
        nested.mkdir(parents=True)
        for shell in ("pwsh", "powershell"):
            with self.subTest(shell=shell):
                self.assertEqual(
                    json.loads(self.success(self.run_ps(shell, "ai --resume 'hello world'"))),
                    ["--dangerously-skip-permissions", "--resume", "hello world"],
                )
                self.assertEqual(
                    json.loads(self.success(self.run_ps(shell, "cx exec 'check status'"))),
                    ["--dangerously-bypass-approvals-and-sandbox", "exec", "check status"],
                )
                result = self.run_ps(
                    shell,
                    "cxx; (Get-Location).Path",
                    extra={"FZF_DEFAULT_OPTS": "--filter=DeepTarget"},
                )
                self.assertEqual(self.success(result).splitlines()[-1], str(nested))

    def test_powershell_dir_history_ch_vh_chf_chp_chd(self):
        dir_a = self.directory("한글 dirA", 100)
        (Path(dir_a) / "listed_marker.txt").write_text("ok", encoding="utf-8")
        dir_b = self.directory("dir UniqueB", 200)
        dir_c = self.directory("stale dirC", 300)
        dir_auto = self.directory("auto_stale_dir", 350)
        dir_bare = self.directory("bare_cd_dir", 400)
        for shell in ("pwsh", "powershell"):
            with self.subTest(shell=shell):
                dir_c.mkdir(exist_ok=True)
                dir_auto.mkdir(exist_ok=True)
                ps_home = self.root / f"hist_home_{shell}"
                ps_state = self.root / f"hist_state_{shell}"
                extra = {
                    "HOME": str(ps_home),
                    "USERPROFILE": str(ps_home),
                    "XDG_STATE_HOME": str(ps_state),
                }
                self.success(self.run_ps(shell, f"cl '{dir_a}'; cl '{dir_b}'; cl '{dir_c}'; cl '{dir_auto}'", extra=extra))
                db_path = ps_state / "dir-history/history.sqlite3"
                self.assertTrue(db_path.is_file())
                entries = json.loads(self.success(self.python("dir_history.py", "list", "--json", extra=extra)))
                self.assertEqual(entries[:4], [str(dir_auto), str(dir_c), str(dir_b), str(dir_a)])

                bare_cmd = f"Set-Location -LiteralPath '{dir_bare}'"
                if shell == "powershell":
                    bare_cmd += "; $null = prompt"
                self.success(self.run_ps(shell, bare_cmd, extra=extra))
                entries = json.loads(self.success(self.python("dir_history.py", "list", "--json", extra=extra)))
                self.assertEqual(entries[0], str(dir_bare))

                nu_loaded = json.loads(self.success(self.run_command([
                    NU, "--no-config-file", "-c",
                    f"source {json.dumps(str(REPO / 'AppData/Roaming/nushell/dir-history.nu'), ensure_ascii=False)}; vh | to json",
                ], extra=extra)))
                self.assertEqual(nu_loaded[:5], [str(dir_bare), str(dir_auto), str(dir_c), str(dir_b), str(dir_a)])

                vh_out = self.success(self.run_ps(shell, "vh", extra=extra))
                self.assertIn(str(dir_a), vh_out)

                # First ch of the day silently auto-prunes dir_auto, navigates via cl, and lists contents.
                shutil.rmtree(dir_auto)
                ch_out = self.success(self.run_ps(
                    shell,
                    "ch; (Get-Location).Path",
                    extra={**extra, "FZF_DEFAULT_OPTS": "--filter=dirA"},
                ))
                self.assertIn("listed_marker.txt", ch_out)
                self.assertEqual(ch_out.splitlines()[-1], str(dir_a))
                entries = json.loads(self.success(self.python("dir_history.py", "list", "--json", extra=extra)))
                self.assertNotIn(str(dir_auto), entries)

                # Same-day prune already ran; selecting a newly deleted path removes that entry.
                shutil.rmtree(dir_c)
                stale_res = self.run_ps(
                    shell,
                    "ch",
                    extra={**extra, "FZF_DEFAULT_OPTS": "--filter=dirC"},
                )
                self.assertEqual(stale_res.returncode, 0, stale_res.stderr)
                self.assertIn("Removed missing path from history:", stale_res.stderr)
                entries = json.loads(self.success(self.python("dir_history.py", "list", "--json", extra=extra)))
                self.assertNotIn(str(dir_c), entries)

                self.success(self.run_ps(
                    shell,
                    "chf",
                    extra={**extra, "FZF_DEFAULT_OPTS": "--filter=UniqueB"},
                ))
                entries = json.loads(self.success(self.python("dir_history.py", "list", "--json", extra=extra)))
                self.assertNotIn(str(dir_b), entries)

                missing = self.directory(f"missing_entry_{shell}", 500)
                self.success(self.python("dir_history.py", "record", "--", str(missing), extra=extra))
                shutil.rmtree(missing)
                prune_res = self.run_ps(shell, "chp", extra=extra)
                self.assertEqual(prune_res.returncode, 0, prune_res.stderr)
                self.assertIn("Pruned 1 stale path(s).", prune_res.stderr + prune_res.stdout)
                entries = json.loads(self.success(self.python("dir_history.py", "list", "--json", extra=extra)))
                self.assertNotIn(str(missing), entries)

                cancel_res = self.run_ps(
                    shell,
                    "chd",
                    extra={**extra, "FZF_DEFAULT_OPTS": "--filter=dirA"},
                    stdin="n\n",
                )
                self.assertEqual(cancel_res.returncode, 0, cancel_res.stderr)
                self.assertIn("Delete cancelled.", cancel_res.stderr + cancel_res.stdout)
                self.assertTrue(dir_a.exists())

                skip_res = self.run_ps(
                    shell,
                    f"Set-Location -LiteralPath '{dir_a}'; chd",
                    extra={**extra, "FZF_DEFAULT_OPTS": "--filter=dirA"},
                    stdin="y\n",
                )
                self.assertEqual(skip_res.returncode, 0, skip_res.stderr)
                skip_combined = skip_res.stderr + skip_res.stdout
                self.assertIn("Skipping protected/current path:", skip_combined)
                self.assertIn("skipped 1.", skip_combined)
                self.assertTrue(dir_a.exists())

    def test_powershell_bookmarks_and_nushell_interop(self):
        dir_a = self.directory("북마크 한글", 100)
        dir_b = self.directory("nu-bookmark", 200)
        for shell in ("pwsh", "powershell"):
            with self.subTest(shell=shell):
                ps_home = self.root / f"bm_home_{shell}"
                extra = {"HOME": str(ps_home), "USERPROFILE": str(ps_home)}
                add_out = self.success(self.run_ps(
                    shell,
                    f"Set-Location -LiteralPath '{dir_a}'; ba '한글 이름'",
                    extra=extra,
                ))
                self.assertIn("Bookmarked: 한글 이름 ->", add_out)

                bm_file = ps_home / ".bookmarks.nuon"
                self.assertFalse(bm_file.read_bytes().startswith(b"\xef\xbb\xbf"))
                nu_loaded = json.loads(self.success(self.run_command([
                    NU, "--no-config-file", "-c", f"open {json.dumps(str(bm_file), ensure_ascii=False)} | to json"
                ])))
                self.assertEqual(nu_loaded, [{"name": "한글 이름", "path": str(dir_a)}])

                bl_out = self.success(self.run_ps(shell, "bl | Out-String", extra=extra))
                self.assertIn("한글 이름", bl_out)
                self.assertIn(str(dir_a), bl_out)

                jumped = self.success(self.run_ps(
                    shell,
                    "bm; (Get-Location).Path",
                    extra={**extra, "FZF_DEFAULT_OPTS": "--filter=한글"},
                )).splitlines()[-1]
                self.assertEqual(jumped, str(dir_a))

                del_out = self.success(self.run_ps(
                    shell,
                    "bd",
                    extra={**extra, "FZF_DEFAULT_OPTS": "--filter=한글"},
                ))
                self.assertIn("Deleted 1 bookmark(s).", del_out)

                self.success(self.run_command([
                    NU, "--no-config-file", "-c",
                    f"[{{name: 'nu-bm', path: {json.dumps(str(dir_b), ensure_ascii=False)}}}] | to nuon | save --force {json.dumps(str(bm_file), ensure_ascii=False)}",
                ]))
                nu_bm_out = self.success(self.run_ps(
                    shell,
                    "bm; (Get-Location).Path",
                    extra={**extra, "FZF_DEFAULT_OPTS": "--filter=nu-bm"},
                )).splitlines()[-1]
                self.assertEqual(nu_bm_out, str(dir_b))

    def test_powershell_alias_collision_overrides(self):
        self.git_repository()
        nested = self.data / "sub"
        nested.mkdir()
        built_in_defs = {
            "Get-Location", "Get-Command", "Get-ItemProperty", "Get-Process",
            "Get-History", "Invoke-Item", "New-Item", "Set-Location",
        }
        check = "; ".join(
            f"$c = Get-Command {name}; $d = ($c.Definition -replace '[\\r\\n]+', ' ').Trim(); Write-Output ('{name}:' + $c.CommandType + ':' + $d)"
            for name in ("gl", "gcm", "gp", "gps", "h", "ii", "ni", "sl")
        )
        for shell in ("pwsh", "powershell"):
            with self.subTest(shell=shell):
                out = self.success(self.run_ps(shell, check))
                for line in out.splitlines():
                    _, cmd_type, definition = line.split(":", 2)
                    self.assertNotIn(definition.strip(), built_in_defs, line)
                    if line.startswith("sl:"):
                        self.assertEqual(cmd_type, "Alias")
                        self.assertEqual(definition.strip(), "Invoke-List")
                    else:
                        self.assertEqual(cmd_type, "Function")

                parent = self.success(self.run_ps(
                    shell,
                    f"Set-Location -LiteralPath '{nested}'; h; (Get-Location).Path",
                )).splitlines()[-1]
                self.assertEqual(parent, str(self.data))

                root = self.success(self.run_ps(
                    shell,
                    f"Set-Location -LiteralPath '{nested}'; gr; (Get-Location).Path",
                )).splitlines()[-1]
                self.assertEqual(root, str(self.data))

    def test_powershell_nu_parity_aliases_and_helpers(self):
        self.git_repository()
        self.justfile()
        nested_just = self.data / ".just"
        nested_just.mkdir()
        shutil.copyfile(self.data / "justfile", nested_just / "justfile")
        proj = self.directory("ProjectTarget", 100)
        (self.data / "only_file.txt").write_text("hello", encoding="utf-8")
        mock_help = self.mock_bin / "mockhelp.cmd"
        mock_help.write_text("@echo off\necho MOCK_HELP_LINE\n", encoding="utf-8")

        for shell in ("pwsh", "powershell"):
            with self.subTest(shell=shell):
                mc_path = self.success(self.run_ps(shell, f"mc 'mc_dir_{shell}'; (Get-Location).Path")).splitlines()[-1]
                self.assertEqual(mc_path, str(self.data / f"mc_dir_{shell}"))

                fp_path = self.success(self.run_ps(
                    shell,
                    "fp; (Get-Location).Path",
                    extra={"FIND_PROJECT_ROOTS": str(self.data), "FZF_DEFAULT_OPTS": "--filter=ProjectTarget"},
                )).splitlines()[-1]
                self.assertEqual(fp_path, str(proj))

                self.assertEqual(
                    self.success(self.run_ps(shell, "n", extra={"FZF_DEFAULT_OPTS": "--filter=test-it"})),
                    'just "test-it"',
                )
                self.assertEqual(
                    self.success(self.run_ps(shell, "ni", extra={"FZF_DEFAULT_OPTS": "--filter=test-it"})),
                    'just -f "./.just/justfile" -d . "test-it"',
                )
                remotes = self.root / f"my remotes {shell}"
                remotes.mkdir()
                remotes_justfile = remotes / "justfile"
                shutil.copyfile(self.data / "justfile", remotes_justfile)
                quoted_remotes_jf = "'" + str(remotes_justfile).replace("'", "''") + "'"
                self.assertEqual(
                    self.success(self.run_ps(
                        shell,
                        "nr",
                        extra={"MY_REMOTES": str(remotes), "FZF_DEFAULT_OPTS": "--filter=test-it"},
                    )),
                    f'just -f {quoted_remotes_jf} -d . "test-it"',
                )
                self.assertIn(
                    "TEST_EXECUTED",
                    self.success(self.run_ps(shell, "nr test-it", extra={"MY_REMOTES": str(remotes)})),
                )
                self.assertIn("TEST_EXECUTED", self.success(self.run_ps(shell, "n test-it")))
                self.assertEqual(self.success(self.run_ps(shell, "dv -w")), 'nvim -c "DiffviewOpen"')
                dn_cmd = self.success(self.run_ps(shell, "dn HEAD~1 HEAD"))
                self.assertIn('git diff "HEAD~1" "HEAD"', dn_cmd)
                self.assertIn(' | & "', dn_cmd)
                self.assertNotIn(' | ^"', dn_cmd)

                self.assertIn("MOCK_HELP_LINE", self.success(self.run_ps(shell, "he mockhelp")))
                self.assertIn("PIPE_HELP_LINE", self.success(self.run_ps(shell, "'PIPE_HELP_LINE' | he")))

                lf_out = self.success(self.run_ps(shell, "lf --color=never --icons=never"))
                self.assertIn("only_file.txt", lf_out)
                self.assertNotIn("ProjectTarget", lf_out)

    def test_code_remote_follows_ssh_includes_and_skips_missing(self):
        fake_home = self.root / "ssh_home"
        ssh_dir = fake_home / ".ssh"
        remotes_dir = fake_home / "gh" / "my-remotes"
        ssh_dir.mkdir(parents=True)
        remotes_dir.mkdir(parents=True)
        (remotes_dir / "ssh_config").write_text(
            "Host dev2-server dev2-alias\n"
            "    HostName 192.168.4.2\n"
            "Host *.internal\n"
            "    User test\n"
            "Host dev2-container-1\n"
            "    HostName 192.168.4.151\n",
            encoding="utf-8",
        )
        (ssh_dir / "config").write_text(
            "Include ~/gh/my-remotes/ssh_config ~/gh/my-remotes/missing_config\n"
            "Include config\n"
            "Host *\n"
            "    ServerAliveInterval 60\n"
            "Host local-only\n"
            "    HostName 127.0.0.1\n",
            encoding="utf-8",
        )
        code_log = self.root / "code_args.txt"
        mock_code = self.mock_bin / "code.cmd"
        mock_code.write_text(
            f'@echo off\n"{sys.executable}" -c "import pathlib,sys; '
            f'pathlib.Path({str(code_log)!r}).write_text(\' \'.join(sys.argv[1:]), encoding=\'utf-8\')" %*\n',
            encoding="utf-8",
        )
        script = REPO / "dot_local" / "bin" / "code-remote.ps1"
        for shell in ("pwsh", "powershell"):
            with self.subTest(shell=shell):
                code_log.unlink(missing_ok=True)
                self.success(self.run_command(
                    [shell, "-NoProfile", "-File", str(script), "/work"],
                    extra={
                        "USERPROFILE": str(fake_home),
                        "FZF_DEFAULT_OPTS": "--filter=dev2-container-1",
                        "PATH": os.pathsep.join([str(self.mock_bin), os.environ.get("PATH", "")]),
                    },
                ))
                self.assertEqual(
                    code_log.read_text(encoding="utf-8"),
                    "--remote ssh-remote+dev2-container-1 /work",
                )

    def test_powershell_fresh_startup_and_ps5_wrapper(self):
        task_home = self.root / "fresh ps home"
        ps7_dir = task_home / "Documents/PowerShell"
        ps5_dir = task_home / "Documents/WindowsPowerShell"
        ps7_dir.mkdir(parents=True)
        ps5_dir.mkdir(parents=True)
        shutil.copyfile(REPO / "Documents/PowerShell/Microsoft.PowerShell_profile.ps1", ps7_dir / "Microsoft.PowerShell_profile.ps1")
        shutil.copyfile(REPO / "Documents/WindowsPowerShell/Microsoft.PowerShell_profile.ps1", ps5_dir / "Microsoft.PowerShell_profile.ps1")

        sys32 = str(Path(os.environ["WINDIR"]) / "System32")
        for shell, prof in [("pwsh", ps7_dir / "Microsoft.PowerShell_profile.ps1"),
                            ("powershell", ps5_dir / "Microsoft.PowerShell_profile.ps1")]:
            with self.subTest(shell=shell):
                shell_dir = str(Path(shutil.which(shell)).parent)
                extra = {
                    "USERPROFILE": str(task_home),
                    "HOME": str(task_home),
                    "APPDATA": str(task_home / "AppData/Roaming"),
                    "LOCALAPPDATA": str(task_home / "AppData/Local"),
                    "PATH": os.pathsep.join([shell_dir, sys32]),
                }
                result = self.run_command([
                    shell, "-NoProfile", "-Command",
                    f". '{prof}'; Write-Output ('STARTUP_OK:' + (Get-Command gl).CommandType + ':' + (Get-Command sl).Definition)"
                ], extra=extra)
                self.assertEqual(self.success(result), "STARTUP_OK:Function:Invoke-List")
                self.assertEqual(result.stderr, "")

    def test_powershell_add_process_path_prepends_and_deduplicates(self):
        task_home = self.root / "path_precedence_home"
        local_appdata = task_home / "AppData/Local"
        mise_shims = local_appdata / "mise/shims"
        windows_apps = local_appdata / "Microsoft/WindowsApps"
        mise_shims.mkdir(parents=True)
        windows_apps.mkdir(parents=True)

        profile = REPO / "Documents/PowerShell/Microsoft.PowerShell_profile.ps1"
        sys32 = str(Path(os.environ["WINDIR"]) / "System32")
        mise_norm = str(mise_shims).rstrip("\\/").lower()
        winapps_norm = str(windows_apps).rstrip("\\/").lower()

        for shell in ("pwsh", "powershell"):
            with self.subTest(shell=shell):
                shell_dir = str(Path(shutil.which(shell)).parent)
                extra = {
                    "USERPROFILE": str(task_home),
                    "HOME": str(task_home),
                    "APPDATA": str(task_home / "AppData/Roaming"),
                    "LOCALAPPDATA": str(local_appdata),
                    "PATH": os.pathsep.join([
                        shell_dir,
                        sys32,
                        str(windows_apps),
                        str(mise_shims),
                        f"{mise_shims}\\",
                    ]),
                }
                result = self.run_command([
                    shell, "-NoProfile", "-Command",
                    f". '{profile}'; $env:Path"
                ], extra=extra)
                entries = [
                    entry.rstrip("\\/").lower()
                    for entry in self.success(result).split(";")
                    if entry
                ]
                self.assertEqual(entries.count(mise_norm), 1, entries)
                self.assertLess(entries.index(mise_norm), entries.index(winapps_norm), entries)

    def test_windows_terminal_ghostty_theme(self):
        settings_path = REPO / "AppData/Local/Packages/Microsoft.WindowsTerminal_8wekyb3d8bbwe/LocalState/settings.json"
        settings = json.loads(settings_path.read_text(encoding="utf-8"))
        defaults = settings["profiles"]["defaults"]
        self.assertEqual(defaults["colorScheme"], "Ghostty Default")
        self.assertNotIn("background", defaults)
        self.assertTrue(defaults["font"]["face"].startswith("Maple Mono NF, Jetendard"))
        schemes = {scheme["name"]: scheme for scheme in settings["schemes"]}
        self.assertIn("Ghostty Default", schemes)
        self.assertEqual(
            schemes["Ghostty Default"],
            {
                "name": "Ghostty Default",
                "background": "#282C34",
                "foreground": "#FFFFFF",
                "cursorColor": "#FFFFFF",
                "selectionBackground": "#FFFFFF",
                "black": "#1D1F21",
                "red": "#CC6666",
                "green": "#B5BD68",
                "yellow": "#F0C674",
                "blue": "#81A2BE",
                "purple": "#B294BB",
                "cyan": "#8ABEB7",
                "white": "#C5C8C6",
                "brightBlack": "#666666",
                "brightRed": "#D54E53",
                "brightGreen": "#B9CA4A",
                "brightYellow": "#E7C547",
                "brightBlue": "#7AA6DA",
                "brightPurple": "#C397D8",
                "brightCyan": "#70C0B1",
                "brightWhite": "#EAEAEA",
            },
        )

    def test_windows_terminal_stable_ubuntu_profile(self):
        settings_path = REPO / "AppData/Local/Packages/Microsoft.WindowsTerminal_8wekyb3d8bbwe/LocalState/settings.json"
        settings = json.loads(settings_path.read_text(encoding="utf-8"))
        self.assertEqual(settings["defaultProfile"], "{47302f9c-1ac4-566c-aa3e-8cf29889d6ab}")
        profiles = {profile["guid"]: profile for profile in settings["profiles"]["list"]}
        self.assertIs(profiles["{47302f9c-1ac4-566c-aa3e-8cf29889d6ab}"]["hidden"], False)
        self.assertIs(profiles["{574e775e-4f2a-5b96-ac1e-a2962a402336}"]["hidden"], False)
        self.assertEqual(settings["newTabMenu"][0]["profile"], "{47302f9c-1ac4-566c-aa3e-8cf29889d6ab}")
        self.assertEqual(settings["newTabMenu"][1]["profile"], "{574e775e-4f2a-5b96-ac1e-a2962a402336}")
        self.assertIn("{854b6d96-6669-4162-af3a-51ae4ab06379}", profiles)
        ubuntu = profiles["{854b6d96-6669-4162-af3a-51ae4ab06379}"]
        self.assertEqual(ubuntu["name"], "Ubuntu")
        self.assertIs(ubuntu["hidden"], False)
        self.assertEqual(ubuntu["commandline"], r"C:\WINDOWS\system32\wsl.exe -d Ubuntu")
        self.assertEqual(ubuntu["pathTranslationStyle"], "wsl")
        self.assertEqual(ubuntu["startingDirectory"], "~")
        self.assertIs(ubuntu["suppressApplicationTitle"], True)
        self.assertIs(profiles["{51855cb2-8cce-5362-8f54-464b92b32386}"]["hidden"], True)
        self.assertIs(profiles["{2c4de342-38b7-51cf-b940-2309a097f518}"]["hidden"], True)
        self.assertIn(
            {
                "icon": None,
                "profile": "{854b6d96-6669-4162-af3a-51ae4ab06379}",
                "type": "profile",
            },
            settings["newTabMenu"],
        )

    def test_nushell_fzf_pickers_preserve_stderr_for_windows_height(self):
        target_dir = self.directory("target_dir", 200)
        target_file = self.file("target_file.txt", modified=300)
        self.justfile()

        probe_file = self.root / "fzf-stderr-type.txt"
        mock_fzf_py = self.mock_bin / "mock_fzf.py"
        mock_fzf_py.write_text(
            "import ctypes, os, pathlib, sys\n"
            "k32 = ctypes.windll.kernel32\n"
            "ft = k32.GetFileType(k32.GetStdHandle(-12))\n"
            "pathlib.Path(os.environ['MOCK_FZF_PROBE']).write_text(str(ft), encoding='utf-8')\n"
            "data = sys.stdin.buffer.read()\n"
            "code = int(os.environ.get('MOCK_FZF_EXIT', '0'))\n"
            "if code != 0:\n"
            "    sys.exit(code)\n"
            "args = sys.argv[1:]\n"
            "sep = b'\\0' if '--print0' in args else b'\\n'\n"
            "if '--accept-nth=1' in args:\n"
            "    sys.stdout.buffer.write(b'0' + sep)\n"
            "else:\n"
            "    items = data.split(b'\\0') if '--read0' in args else data.splitlines()\n"
            "    first = next((item for item in items if item.strip()), b'')\n"
            "    sys.stdout.buffer.write(first + sep)\n",
            encoding="utf-8",
        )
        (self.mock_bin / "fzf.cmd").write_text(
            f'@echo off\n"{sys.executable}" -X utf8 "{mock_fzf_py}" %*\n',
            encoding="utf-8",
        )

        mock_zellij_py = self.mock_bin / "mock_zellij.py"
        mock_zellij_py.write_text(
            "import sys\n"
            "if sys.argv[1:] == ['list-sessions', '--short']:\n"
            "    print('main-session')\n",
            encoding="utf-8",
        )
        (self.mock_bin / "zellij.cmd").write_text(
            f'@echo off\n"{sys.executable}" -X utf8 "{mock_zellij_py}" %*\n',
            encoding="utf-8",
        )

        nu_home = self.root / "nu_home"
        dirlog = nu_home / ".local/share/nu/dirlog.json"
        dirlog.parent.mkdir(parents=True)
        dirlog.write_text(json.dumps([str(target_dir)], ensure_ascii=False), encoding="utf-8")

        appdata = self.root / "appdata"
        layout_dir = appdata / "zellij/config/layouts"
        layout_dir.mkdir(parents=True)
        (layout_dir / "dev.kdl").write_text("layout {}\n", encoding="utf-8")

        alias_source = (REPO / "AppData/Roaming/nushell/alias.nu").read_text(encoding="utf-8")
        alias_source = alias_source.replace(
            'const helper_bin = ($nu.home-dir | path join ".local" "bin")',
            "const helper_bin = " + json.dumps(str(BIN), ensure_ascii=False),
        )
        alias_file = self.root / "alias_height.nu"
        alias_file.write_text(alias_source, encoding="utf-8")
        dir_history_file = REPO / "AppData/Roaming/nushell/dir-history.nu"
        zellij_file = REPO / "AppData/Roaming/nushell/zellij.nu"

        def run_with_disk_stderr(expr, extra=None):
            env = {
                **self.env,
                "HOME": str(nu_home),
                "USERPROFILE": str(nu_home),
                "APPDATA": str(appdata),
                "MOCK_FZF_PROBE": str(probe_file),
                **(extra or {}),
            }
            env.pop("ZELLIJ", None)
            nu_exe = shutil.which(NU, path=env["PATH"]) or NU
            probe_file.unlink(missing_ok=True)
            with tempfile.TemporaryFile("w+b") as err_stream:
                proc = subprocess.run(
                    [nu_exe, "--no-config-file", "-c", expr],
                    cwd=self.data,
                    env=env,
                    stdout=subprocess.PIPE,
                    stderr=err_stream,
                    encoding="utf-8",
                    timeout=15,
                )
                err_stream.seek(0)
                stderr_text = err_stream.read().decode("utf-8", errors="replace")
            return proc, stderr_text

        src_alias = f"source {json.dumps(str(alias_file), ensure_ascii=False)}; "
        src_hist = f"source {json.dumps(str(dir_history_file), ensure_ascii=False)}; "
        src_zellij = f"source {json.dumps(str(zellij_file), ensure_ascii=False)}; "

        cases = [
            ("ch", src_hist + "ch; print $env.PWD", str(target_dir)),
            ("c", src_alias + "c; print $env.PWD", str(self.root)),
            ("cf", src_alias + "cf; print $env.PWD", str(target_file.parent)),
            ("n", src_alias + "n", 'just "build"'),
            ("cxx", src_alias + "cxx; print $env.PWD", str(target_dir)),
            ("_zellij-pick-layout", src_zellij + "print (_zellij-pick-layout)", "dev"),
            ("za", src_zellij + "za", None),
        ]
        for label, expr, expected_tail in cases:
            with self.subTest(case=label):
                proc, stderr_text = run_with_disk_stderr(expr)
                self.assertEqual(proc.returncode, 0, stderr_text)
                self.assertTrue(probe_file.exists(), f"{label} did not invoke fzf")
                self.assertEqual(probe_file.read_text(encoding="utf-8").strip(), "1", f"{label} piped fzf stderr")
                if expected_tail is not None:
                    self.assertEqual(proc.stdout.strip().splitlines()[-1], expected_tail)

        picker_tmp = self.root / "picker_tmp"
        picker_tmp.mkdir()
        cancel_cases = [
            ("ch", src_hist + "ch; print $env.PWD", str(self.data)),
            ("cxx", src_alias + "cxx; print $env.PWD", str(self.data)),
            ("c", src_alias + "c; print $env.PWD", str(self.data)),
            ("n", src_alias + "n", None),
        ]
        for label, expr, expected_pwd in cancel_cases:
            with self.subTest(cancel=label):
                extra = {"MOCK_FZF_EXIT": "130", "TEMP": str(picker_tmp), "TMP": str(picker_tmp)}
                proc, stderr_text = run_with_disk_stderr(expr, extra=extra)
                self.assertEqual(proc.returncode, 0, stderr_text)
                self.assertEqual(probe_file.read_text(encoding="utf-8").strip(), "1")
                if expected_pwd is not None:
                    self.assertEqual(proc.stdout.strip().splitlines()[-1], expected_pwd)
        self.assertEqual(list(picker_tmp.iterdir()), [])

    def test_nushell_interactive_fzf_ctrl_c_suppresses_operation_interrupted(self):
        if os.name != "nt" or shutil.which("fzf") is None or shutil.which("fd") is None:
            self.skipTest("requires Windows with fzf and fd")

        from ctypes import wintypes

        class COORD(ctypes.Structure):
            _fields_ = [("X", ctypes.c_short), ("Y", ctypes.c_short)]

        class STARTUPINFOEXW(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD), ("lpReserved", wintypes.LPWSTR),
                ("lpDesktop", wintypes.LPWSTR), ("lpTitle", wintypes.LPWSTR),
                ("dwX", wintypes.DWORD), ("dwY", wintypes.DWORD),
                ("dwXSize", wintypes.DWORD), ("dwYSize", wintypes.DWORD),
                ("dwXCountChars", wintypes.DWORD), ("dwYCountChars", wintypes.DWORD),
                ("dwFillAttribute", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
                ("wShowWindow", wintypes.WORD), ("cbReserved2", wintypes.WORD),
                ("lpReserved2", ctypes.POINTER(wintypes.BYTE)),
                ("hStdInput", wintypes.HANDLE), ("hStdOutput", wintypes.HANDLE),
                ("hStdError", wintypes.HANDLE),
                ("lpAttributeList", ctypes.c_void_p),
            ]

        class PROCESS_INFORMATION(ctypes.Structure):
            _fields_ = [
                ("hProcess", wintypes.HANDLE), ("hThread", wintypes.HANDLE),
                ("dwProcessId", wintypes.DWORD), ("dwThreadId", wintypes.DWORD),
            ]

        k32 = ctypes.windll.kernel32
        k32.CreatePseudoConsole.argtypes = [
            COORD, wintypes.HANDLE, wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p)
        ]
        k32.CreatePseudoConsole.restype = ctypes.c_long

        target_dir = self.directory("target_dir", 100)
        self.justfile()
        picker_tmp = self.root / "picker_tmp"
        picker_tmp.mkdir()
        nu_home = self.root / "nu_home"
        dirlog = nu_home / ".local/share/nu/dirlog.json"
        dirlog.parent.mkdir(parents=True)
        dirlog.write_text(json.dumps([str(target_dir)], ensure_ascii=False), encoding="utf-8")

        alias_source = (REPO / "AppData/Roaming/nushell/alias.nu").read_text(encoding="utf-8")
        alias_source = alias_source.replace(
            'const helper_bin = ($nu.home-dir | path join ".local" "bin")',
            "const helper_bin = " + json.dumps(str(BIN), ensure_ascii=False),
        )
        alias_file = self.root / "alias_ctrlc.nu"
        alias_file.write_text(alias_source, encoding="utf-8")
        dir_history_file = REPO / "AppData/Roaming/nushell/dir-history.nu"

        env = {
            **self.env,
            "HOME": str(nu_home),
            "USERPROFILE": str(nu_home),
            "TEMP": str(picker_tmp),
            "TMP": str(picker_tmp),
        }
        nu_exe = shutil.which(NU, path=env["PATH"]) or NU
        env_block = ctypes.create_string_buffer(
            ("".join(f"{k}={v}\0" for k, v in env.items()) + "\0").encode("utf-16le")
        )
        ansi_re = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|\x1b\][^\x07\x1b]*(\x07|\x1b\\)")

        def run_case(setup_cmd, run_cmd, marker, wait_text):
            in_r, in_w = wintypes.HANDLE(), wintypes.HANDLE()
            out_r, out_w = wintypes.HANDLE(), wintypes.HANDLE()
            hpc = ctypes.c_void_p()
            attr_buf = None
            attr_initialized = False
            pi = PROCESS_INFORMATION()
            chunks = []
            reader_thread = None
            try:
                self.assertTrue(k32.CreatePipe(ctypes.byref(in_r), ctypes.byref(in_w), None, 0))
                self.assertTrue(k32.CreatePipe(ctypes.byref(out_r), ctypes.byref(out_w), None, 0))
                self.assertEqual(k32.CreatePseudoConsole(COORD(100, 30), in_r, out_w, 0, ctypes.byref(hpc)), 0)
                k32.CloseHandle(in_r)
                in_r = wintypes.HANDLE()
                k32.CloseHandle(out_w)
                out_w = wintypes.HANDLE()

                size = ctypes.c_size_t(0)
                k32.InitializeProcThreadAttributeList(None, 1, 0, ctypes.byref(size))
                attr_buf = ctypes.create_string_buffer(size.value)
                self.assertTrue(k32.InitializeProcThreadAttributeList(attr_buf, 1, 0, ctypes.byref(size)))
                attr_initialized = True
                PROC_THREAD_ATTRIBUTE_PSEUDOCONSOLE = 0x00020016
                self.assertTrue(
                    k32.UpdateProcThreadAttribute(
                        attr_buf, 0, PROC_THREAD_ATTRIBUTE_PSEUDOCONSOLE, hpc, ctypes.sizeof(ctypes.c_void_p), None, None
                    )
                )

                si = STARTUPINFOEXW()
                si.cb = ctypes.sizeof(STARTUPINFOEXW)
                si.lpAttributeList = ctypes.addressof(attr_buf)
                # STARTF_USESTDHANDLES with NULL handles ensures nu attaches to ConPTY instead of inheriting piped stdin.
                si.dwFlags = 0x00000100
                EXTENDED_STARTUPINFO_PRESENT = 0x00080000
                CREATE_UNICODE_ENVIRONMENT = 0x00000400
                cmd = f'"{nu_exe}" --no-config-file'
                self.assertTrue(
                    k32.CreateProcessW(
                        None, cmd, None, None, False,
                        EXTENDED_STARTUPINFO_PRESENT | CREATE_UNICODE_ENVIRONMENT,
                        env_block, str(self.data), ctypes.byref(si), ctypes.byref(pi),
                    )
                )

                chunks_lock = threading.Lock()

                def reader():
                    buf = ctypes.create_string_buffer(4096)
                    read = wintypes.DWORD()
                    while k32.ReadFile(out_r, buf, 4096, ctypes.byref(read), None) and read.value > 0:
                        with chunks_lock:
                            chunks.append(buf.raw[:read.value])

                reader_thread = threading.Thread(target=reader, daemon=True)
                reader_thread.start()

                def current_text():
                    with chunks_lock:
                        raw_now = b"".join(chunks).decode("utf-8", errors="replace")
                    return ansi_re.sub("", raw_now)

                def wait_for(needle, timeout_s=4.0):
                    deadline = time.monotonic() + timeout_s
                    while time.monotonic() < deadline:
                        if needle in current_text():
                            return True
                        time.sleep(0.05)
                    return False

                def send(data):
                    written = wintypes.DWORD()
                    k32.WriteFile(in_w, data, len(data), ctypes.byref(written), None)

                time.sleep(0.8)
                send(setup_cmd.encode("utf-8") + b"\r")
                time.sleep(0.6)
                send(run_cmd.encode("utf-8") + b"\r")
                wait_for(wait_text, timeout_s=4.0)
                time.sleep(0.2)
                send(b"\x03")
                time.sleep(0.8)
                send(f'print "{marker}"\r'.encode("utf-8"))
                wait_for(marker, timeout_s=3.0)
                send(b"exit\r")

                WAIT_TIMEOUT = 0x00000102
                if k32.WaitForSingleObject(pi.hProcess, 5000) == WAIT_TIMEOUT:
                    k32.TerminateProcess(pi.hProcess, 1)
                    k32.WaitForSingleObject(pi.hProcess, 2000)
            finally:
                if hpc:
                    k32.ClosePseudoConsole(hpc)
                if reader_thread is not None:
                    reader_thread.join(timeout=2)
                for handle in (in_r, in_w, out_r, out_w, pi.hProcess, pi.hThread):
                    if handle:
                        k32.CloseHandle(handle)
                if attr_initialized and attr_buf is not None:
                    k32.DeleteProcThreadAttributeList(attr_buf)

            raw = b"".join(chunks).decode("utf-8", errors="replace")
            return ansi_re.sub("", raw)

        cases = [
            ("ch", f"source {json.dumps(str(dir_history_file), ensure_ascii=False)}", "ch", "Directory history"),
            ("c", f"source {json.dumps(str(alias_file), ensure_ascii=False)}", "c", "Modified"),
            ("cxx", f"source {json.dumps(str(alias_file), ensure_ascii=False)}", "cxx", "target_dir"),
        ]
        if shutil.which("just") is not None:
            cases.append(("n", f"source {json.dumps(str(alias_file), ensure_ascii=False)}", "n", "just>"))
        for label, setup_cmd, run_cmd, wait_text in cases:
            marker = f"AFTER_{label.upper()}"
            with self.subTest(case=label):
                output = run_case(setup_cmd, run_cmd, marker, wait_text)
                self.assertNotIn("Operation interrupted", output, f"{label} printed Operation interrupted:\n{output}")
                self.assertIn(marker, output, f"{label} did not recover prompt:\n{output}")
                if label == "n":
                    self.assertEqual(list(picker_tmp.glob("picker-*.json")), [])

    def test_powershell_atuin_ctrl_r_and_idempotency(self):
        if shutil.which("atuin") is None:
            self.skipTest("atuin not installed")

        profile = REPO / "Documents/PowerShell/Microsoft.PowerShell_profile.ps1"
        profile.read_bytes().decode("ascii")
        escaped_profile = str(profile).replace("'", "''")

        code = (
            "$ProgressPreference = 'SilentlyContinue'\n"
            f". '{escaped_profile}'\n"
            f". '{escaped_profile}'\n"
            "$handlers = @{}\n"
            "Get-PSReadLineKeyHandler -Bound | Where-Object { $_.Key -in @('Ctrl+r', 'UpArrow', 'Ctrl+t') } | "
            "ForEach-Object { $handlers[$_.Key] = $_.Function }\n"
            "[PSCustomObject]@{\n"
            "    module = if (Get-Module -Name Atuin -ErrorAction SilentlyContinue) { 'Atuin' } else { '' }\n"
            "    has_session = -not [string]::IsNullOrWhiteSpace($env:ATUIN_SESSION)\n"
            "    has_psfzf = [bool](Get-Module -Name PSFzf -ErrorAction SilentlyContinue)\n"
            "    handlers = $handlers\n"
            "} | ConvertTo-Json -Compress\n"
        )
        encoded = base64.b64encode(code.encode("utf-16-le")).decode("ascii")

        for shell in ("pwsh", "powershell"):
            with self.subTest(shell=shell):
                result = self.run_command(
                    [shell, "-NoProfile", "-EncodedCommand", encoded],
                    extra={"TERM": "", "CI": "1"},
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stderr, "")
                payload = json.loads(result.stdout.strip().splitlines()[-1])
                self.assertEqual(payload["module"], "Atuin")
                self.assertTrue(payload["has_session"])
                self.assertEqual(payload["handlers"].get("Ctrl+r"), "Runs Atuin search")
                self.assertEqual(payload["handlers"].get("UpArrow"), "Runs Atuin search")
                if payload["has_psfzf"]:
                    self.assertEqual(payload["handlers"].get("Ctrl+t"), "Fzf Provider Select")

    def test_powershell_carapace_integration(self):
        if shutil.which("carapace", path=self.env["PATH"]) is None:
            self.skipTest("carapace not installed")

        profile = REPO / "Documents/PowerShell/Microsoft.PowerShell_profile.ps1"
        profile.read_bytes().decode("ascii")
        escaped_profile = str(profile).replace("'", "''")

        pwsh_code = (
            "$ProgressPreference = 'SilentlyContinue'\n"
            f". '{escaped_profile}'\n"
            f". '{escaped_profile}'\n"
            "$hasPsReadLine = [bool](Get-Module -Name PSReadLine -ErrorAction SilentlyContinue)\n"
            "$selectionColor = if ($hasPsReadLine) { (Get-PSReadLineOption).SelectionColor } else { '' }\n"
            "$carapaceBinCount = @(($env:Path -split ';') | Where-Object { $_ -imatch 'carapace[/\\\\]bin' }).Count\n"
            "$matches = @((TabExpansion2 -inputScript 'git sw' -cursorColumn 6).CompletionMatches | "
            "ForEach-Object { @{ text = $_.CompletionText.Trim(); list_item = $_.ListItemText } })\n"
            "[PSCustomObject]@{\n"
            "    initialized = [bool]$global:__carapace_initialized\n"
            "    has_psreadline = $hasPsReadLine\n"
            "    selection_color = $selectionColor\n"
            "    carapace_bin_count = $carapaceBinCount\n"
            "    matches = $matches\n"
            "} | ConvertTo-Json -Depth 4 -Compress\n"
        )
        pwsh_encoded = base64.b64encode(pwsh_code.encode("utf-16-le")).decode("ascii")
        pwsh_result = self.run_command(
            ["pwsh", "-NoProfile", "-EncodedCommand", pwsh_encoded],
            extra={"TERM": "", "CI": "1"},
        )
        self.assertEqual(pwsh_result.returncode, 0, pwsh_result.stderr)
        self.assertEqual(pwsh_result.stderr, "")
        pwsh_payload = json.loads(pwsh_result.stdout.strip().splitlines()[-1])
        self.assertTrue(pwsh_payload["initialized"])
        self.assertEqual(pwsh_payload["carapace_bin_count"], 1)
        if pwsh_payload["has_psreadline"]:
            self.assertEqual(pwsh_payload["selection_color"], "\x1b[7m")
        matches = pwsh_payload["matches"]
        if isinstance(matches, dict):
            matches = [matches]
        self.assertTrue(
            any(m["text"] == "switch" and "Switch branches" in m["list_item"] for m in matches),
            matches,
        )

        # Windows PowerShell 5.1 skips carapace cleanly.
        ps5_code = (
            "$ProgressPreference = 'SilentlyContinue'\n"
            f". '{escaped_profile}'\n"
            "[PSCustomObject]@{ initialized = [bool]$global:__carapace_initialized } | ConvertTo-Json -Compress\n"
        )
        ps5_encoded = base64.b64encode(ps5_code.encode("utf-16-le")).decode("ascii")
        ps5_result = self.run_command(
            ["powershell", "-NoProfile", "-EncodedCommand", ps5_encoded],
            extra={"TERM": "", "CI": "1"},
        )
        self.assertEqual(ps5_result.returncode, 0, ps5_result.stderr)
        self.assertEqual(ps5_result.stderr, "")
        ps5_payload = json.loads(ps5_result.stdout.strip().splitlines()[-1])
        self.assertFalse(ps5_payload["initialized"])

        # Failing carapace does not break pwsh startup.
        (self.mock_bin / "carapace.cmd").write_text("@echo off\r\nexit /b 1\r\n", encoding="utf-8")
        fail_result = self.run_command(
            ["pwsh", "-NoProfile", "-EncodedCommand", ps5_encoded],
            extra={"TERM": "", "CI": "1"},
        )
        self.assertEqual(fail_result.returncode, 0, fail_result.stderr)
        self.assertEqual(fail_result.stderr, "")
        fail_payload = json.loads(fail_result.stdout.strip().splitlines()[-1])
        self.assertFalse(fail_payload["initialized"])

    def test_powershell_profile_fzf_pickers_do_not_collide_with_psfzf(self):
        hist_dir = self.directory("HistoryTarget 한글", 100)
        bm_dir = self.directory("BookmarkTarget 한글", 200)

        modules_dir = self.root / "modules"
        mock_psfzf = modules_dir / "PSFzf"
        mock_psfzf.mkdir(parents=True)
        (mock_psfzf / "PSFzf.psm1").write_text(
            "function Invoke-Fzf { throw 'PSFzf Invoke-Fzf should not be called by profile pickers' }\n"
            "function Set-PsFzfOption { param([string]$PSReadLineChordProvider, [string]$PSReadLineChordReverseHistory) }\n"
            "Export-ModuleMember -Function Invoke-Fzf, Set-PsFzfOption\n",
            encoding="utf-8",
        )

        appdata = self.root / "psfzf_appdata"
        layout_dir = appdata / "zellij/config/layouts"
        layout_dir.mkdir(parents=True)
        (layout_dir / "dev.kdl").write_text("layout {}\n", encoding="utf-8")

        base_ps_module_path = os.environ.get("PSModulePath", "")
        ps_module_path = os.pathsep.join(
            [str(modules_dir), base_ps_module_path] if base_ps_module_path else [str(modules_dir)]
        )

        for shell in ("pwsh", "powershell"):
            with self.subTest(shell=shell):
                ps_home = self.root / f"psfzf_home_{shell}"
                dirlog = ps_home / ".local/share/nu/dirlog.json"
                dirlog.parent.mkdir(parents=True)
                dirlog.write_text(json.dumps([str(hist_dir)], ensure_ascii=False), encoding="utf-8")
                bm_file = ps_home / ".bookmarks.nuon"
                bm_file.write_text(
                    json.dumps([{"name": "bm-target", "path": str(bm_dir)}], ensure_ascii=False),
                    encoding="utf-8",
                )

                extra = {
                    "HOME": str(ps_home),
                    "USERPROFILE": str(ps_home),
                    "APPDATA": str(appdata),
                    "PSModulePath": ps_module_path,
                }

                # 1. Profile must not shadow PSFzf\Invoke-Fzf
                src_out = self.success(self.run_ps(
                    shell,
                    "(Get-Command Invoke-Fzf).Source",
                    extra=extra,
                ))
                self.assertEqual(src_out.splitlines()[-1], "PSFzf")

                # 2. ch navigates via Invoke-ProfileFzf without InputLines error
                ch_result = self.run_ps(
                    shell,
                    "ch; (Get-Location).Path",
                    extra={**extra, "FZF_DEFAULT_OPTS": "--filter=HistoryTarget"},
                )
                self.assertNotIn("InputLines", ch_result.stderr)
                self.assertEqual(self.success(ch_result).splitlines()[-1], str(hist_dir))

                # 3. bm navigates via Invoke-ProfileFzf
                bm_result = self.run_ps(
                    shell,
                    "bm; (Get-Location).Path",
                    extra={**extra, "FZF_DEFAULT_OPTS": "--filter=bm-target"},
                )
                self.assertNotIn("InputLines", bm_result.stderr)
                self.assertEqual(self.success(bm_result).splitlines()[-1], str(bm_dir))

                # 4. Select-ZellijLayout returns 'dev' via Invoke-ProfileFzf
                layout_result = self.run_ps(
                    shell,
                    "Select-ZellijLayout",
                    extra={**extra, "FZF_DEFAULT_OPTS": "--filter=dev"},
                )
                self.assertNotIn("InputLines", layout_result.stderr)
                self.assertEqual(self.success(layout_result).splitlines()[-1], "dev")

    def test_nvimh_resolves_localappdata_xdg_and_appname(self):
        tmp_local = self.root / "nvim_local"
        tmp_xdg = self.root / "nvim_xdg"
        missing_local = self.root / "nvim_missing"
        local_nvim = tmp_local / "nvim"
        xdg_nvim = tmp_xdg / "nvim"
        xdg_custom = tmp_xdg / "custom-nvim"
        local_custom = tmp_local / "custom-nvim"
        for path in (local_nvim, xdg_nvim, xdg_custom, local_custom, missing_local):
            path.mkdir(parents=True)

        cases = [
            ("localappdata", {"LOCALAPPDATA": str(tmp_local), "XDG_CONFIG_HOME": "", "NVIM_APPNAME": ""}, local_nvim),
            ("xdg_config_home", {"LOCALAPPDATA": str(tmp_local), "XDG_CONFIG_HOME": str(tmp_xdg), "NVIM_APPNAME": ""}, xdg_nvim),
            ("xdg_appname", {"LOCALAPPDATA": str(tmp_local), "XDG_CONFIG_HOME": str(tmp_xdg), "NVIM_APPNAME": "custom-nvim"}, xdg_custom),
            ("local_appname", {"LOCALAPPDATA": str(tmp_local), "XDG_CONFIG_HOME": "", "NVIM_APPNAME": "custom-nvim"}, local_custom),
        ]
        for label, extra, expected in cases:
            with self.subTest(shell="nu", case=label):
                result = self.aliases("nvimh | ignore; print $env.PWD", extra=extra)
                self.assertEqual(self.success(result).splitlines()[-1], str(expected))
            for shell in ("pwsh", "powershell"):
                with self.subTest(shell=shell, case=label):
                    result = self.run_ps(shell, "nvimh | Out-Null; (Get-Location).Path", extra=extra)
                    self.assertEqual(self.success(result).splitlines()[-1], str(expected))

        marker = self.file("should_not_list.txt")
        missing_env = {"LOCALAPPDATA": str(missing_local), "XDG_CONFIG_HOME": "", "NVIM_APPNAME": ""}
        expected_missing = str(missing_local / "nvim")
        with self.subTest(shell="nu", case="missing"):
            result = self.aliases("nvimh", extra=missing_env)
            self.assertNotEqual(result.returncode, 0)
            normalized_stderr = re.sub(r"\s+", " ", result.stderr)
            self.assertIn(expected_missing, normalized_stderr)
            self.assertNotIn("~/AppData/Local/nvim/", normalized_stderr)
        for shell in ("pwsh", "powershell"):
            with self.subTest(shell=shell, case="missing"):
                result = self.run_ps(shell, "nvimh; (Get-Location).Path", extra=missing_env)
                self.assertEqual(result.stdout.strip().splitlines()[-1], str(self.data))
                self.assertNotIn(marker.name, result.stdout)


if __name__ == "__main__":
    unittest.main()
