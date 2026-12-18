"""Native Windows checks with real fd, fzf, eza, Just, Git, Nu, and PowerShell."""

import base64
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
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
        result = self.run_command(["zoxide", "init", "nushell"])
        zoxide_init.write_text(self.success(result), encoding="utf-8")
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
        command = self.success(self.nu("git-diffnav.nu", "-p", "HEAD~1", "HEAD"))
        self.assertEqual(command, 'git diff "HEAD~1" "HEAD" | ^"less" -FRX')
        selected = self.nu("git-diffnav.nu", "-p", extra={"FZF_DEFAULT_OPTS": "--filter=second"})
        self.assertIn("git diff", self.success(selected))
        self.assertNotEqual(self.nu("git-diffnav.nu", "-p", "ABSENT", "HEAD").returncode, 0)

    def test_rerun_help_and_missing_command(self):
        self.assertIn("command", self.success(self.nu("rerun-on-enter.nu", "--help")))
        self.assertNotEqual(self.nu("rerun-on-enter.nu").returncode, 0)

    def test_cz_uses_isolated_zoxide_database(self):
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
        dir_b = self.directory("dir UniqueB", 200)
        dir_c = self.directory("stale dirC", 300)
        dir_bare = self.directory("bare_cd_dir", 400)
        for shell in ("pwsh", "powershell"):
            with self.subTest(shell=shell):
                ps_home = self.root / f"hist_home_{shell}"
                extra = {"HOME": str(ps_home), "USERPROFILE": str(ps_home)}
                self.success(self.run_ps(shell, f"cl '{dir_a}'; cl '{dir_b}'; cl '{dir_c}'", extra=extra))
                dirlog = ps_home / ".local/share/nu/dirlog.json"
                raw = dirlog.read_bytes()
                self.assertFalse(raw.startswith(b"\xef\xbb\xbf"))
                entries = json.loads(raw.decode("utf-8"))
                self.assertEqual(entries[:3], [str(dir_c), str(dir_b), str(dir_a)])

                bare_cmd = f"Set-Location -LiteralPath '{dir_bare}'"
                if shell == "powershell":
                    bare_cmd += "; $null = prompt"
                self.success(self.run_ps(shell, bare_cmd, extra=extra))
                self.assertEqual(json.loads(dirlog.read_text(encoding="utf-8"))[0], str(dir_bare))

                nu_loaded = json.loads(self.success(self.run_command([
                    NU, "--no-config-file", "-c", f"open {json.dumps(str(dirlog), ensure_ascii=False)} | to json"
                ])))
                self.assertEqual(nu_loaded[:4], [str(dir_bare), str(dir_c), str(dir_b), str(dir_a)])

                vh_out = self.success(self.run_ps(shell, "vh", extra=extra))
                self.assertIn(str(dir_a), vh_out)

                jumped = self.success(self.run_ps(
                    shell,
                    "ch; (Get-Location).Path",
                    extra={**extra, "FZF_DEFAULT_OPTS": "--filter=dirA"},
                )).splitlines()[-1]
                self.assertEqual(jumped, str(dir_a))

                shutil.rmtree(dir_c)
                stale_msg = self.success(self.run_ps(
                    shell,
                    "ch",
                    extra={**extra, "FZF_DEFAULT_OPTS": "--filter=dirC"},
                ))
                self.assertIn("Removed missing path from history:", stale_msg)
                self.assertNotIn(str(dir_c), json.loads(dirlog.read_text(encoding="utf-8")))

                self.success(self.run_ps(
                    shell,
                    "chf",
                    extra={**extra, "FZF_DEFAULT_OPTS": "--filter=UniqueB"},
                ))
                self.assertNotIn(str(dir_b), json.loads(dirlog.read_text(encoding="utf-8")))

                missing = self.data / "missing_entry"
                data = json.loads(dirlog.read_text(encoding="utf-8"))
                dirlog.write_text(json.dumps([str(missing), *data], ensure_ascii=False), encoding="utf-8")
                prune_out = self.success(self.run_ps(shell, "chp", extra=extra))
                self.assertIn("Pruned 1 stale path(s).", prune_out)
                self.assertNotIn(str(missing), json.loads(dirlog.read_text(encoding="utf-8")))

                cancel_out = self.success(self.run_ps(
                    shell,
                    "chd",
                    extra={**extra, "FZF_DEFAULT_OPTS": "--filter=dirA"},
                    stdin="n\n",
                ))
                self.assertIn("Delete cancelled.", cancel_out)
                self.assertTrue(dir_a.exists())

                skip_out = self.success(self.run_ps(
                    shell,
                    f"Set-Location -LiteralPath '{dir_a}'; chd",
                    extra={**extra, "FZF_DEFAULT_OPTS": "--filter=dirA"},
                    stdin="y\n",
                ))
                self.assertIn("Skipping protected/current path:", skip_out)
                self.assertIn("skipped 1.", skip_out)
                self.assertTrue(dir_a.exists())
                dir_c.mkdir(exist_ok=True)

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
        self.assertEqual(settings["defaultProfile"], "{854b6d96-6669-4162-af3a-51ae4ab06379}")
        profiles = {profile["guid"]: profile for profile in settings["profiles"]["list"]}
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


if __name__ == "__main__":
    unittest.main()
