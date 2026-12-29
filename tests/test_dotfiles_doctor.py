"""Unit tests for dotfiles_doctor.py and the WT font check chezmoi hook."""

from __future__ import annotations

import hashlib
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
if str(BIN) not in sys.path:
    sys.path.insert(0, str(BIN))

import dotfiles_doctor  # noqa: E402


class DotfilesDoctorTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="dotfiles_doctor_")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def write_settings(self, content: str, name: str = "settings.json") -> Path:
        path = self.root / name
        path.write_text(content, encoding="utf-8")
        return path

    def test_load_jsonc_handles_comments_and_trailing_commas(self):
        path = self.write_settings(
            """{
                // Line comment
                "profiles": {
                    "defaults": {
                        "font": {
                            /* Block comment */
                            "face": "Maple Mono NF, Flog Symbols",
                            "note": "keep // inside string /* ok */",
                        },
                    },
                    "list": [
                        {"name": "Custom", "font": {"face": "Jetendard, Flog Symbols"},},
                    ],
                },
            }"""
        )
        data = dotfiles_doctor.load_jsonc(path)
        self.assertEqual(
            data["profiles"]["defaults"]["font"]["face"],
            "Maple Mono NF, Flog Symbols",
        )
        self.assertEqual(
            data["profiles"]["defaults"]["font"]["note"],
            "keep // inside string /* ok */",
        )

    def test_extract_wt_fonts_deduplicates_case_insensitively(self):
        data = {
            "profiles": {
                "defaults": {
                    "font": {"face": "Maple Mono NF, Flog Symbols, maple mono nf"}
                },
                "list": [
                    {"name": "NoFont"},
                    {"name": "Override", "font": {"face": "Jetendard, flog symbols"}},
                ],
            }
        }
        families, uses_fallback = dotfiles_doctor.extract_wt_fonts(data)
        self.assertEqual(families, ["Maple Mono NF", "Flog Symbols", "Jetendard"])
        self.assertTrue(uses_fallback)

    def test_missing_flog_symbols_and_spacing_hints(self):
        path = self.write_settings(
            json.dumps(
                {
                    "profiles": {
                        "defaults": {
                            "font": {"face": "Maple Mono NF, Flog Symbols, FlogSymbols"}
                        }
                    }
                }
            )
        )
        checks = dotfiles_doctor.check_fonts(
            path,
            has_font=lambda name: name == "Maple Mono NF",
            wt_version_fn=lambda: (1, 25, 3551, 0),
        )
        by_name = {c["name"]: c for c in checks}
        self.assertEqual(by_name["windows-terminal-version"]["status"], "ok")
        self.assertEqual(by_name["Maple Mono NF"]["status"], "ok")
        self.assertEqual(by_name["Flog Symbols"]["status"], "warn")
        self.assertIn("rbong/flog-symbols", by_name["Flog Symbols"]["hint"])
        self.assertEqual(by_name["FlogSymbols"]["status"], "warn")
        self.assertIn("requires a space", by_name["FlogSymbols"]["hint"])

    def test_wt_version_below_1_21_warns_with_fallbacks(self):
        path = self.write_settings(
            json.dumps(
                {
                    "profiles": {
                        "defaults": {"font": {"face": "Maple Mono NF, Flog Symbols"}}
                    }
                }
            )
        )
        checks = dotfiles_doctor.check_fonts(
            path,
            has_font=lambda _name: True,
            wt_version_fn=lambda: (1, 20, 11781, 0),
        )
        ver = next(c for c in checks if c["name"] == "windows-terminal-version")
        self.assertEqual(ver["status"], "warn")
        self.assertIn("1.21", ver["message"])

        ok_checks = dotfiles_doctor.check_fonts(
            path,
            has_font=lambda _name: True,
            wt_version_fn=lambda: (1, 21, 0, 0),
        )
        ok_ver = next(c for c in ok_checks if c["name"] == "windows-terminal-version")
        self.assertEqual(ok_ver["status"], "ok")

    def test_cli_exit_codes_warn_only_and_quiet_ok(self):
        missing = self.write_settings(
            json.dumps(
                {
                    "profiles": {
                        "defaults": {"font": {"face": "DefinitelyMissingFontXYZ"}}
                    }
                }
            ),
            "missing.json",
        )
        res = subprocess.run(
            [sys.executable, "-X", "utf8", str(BIN / "dotfiles_doctor.py"), "--fonts", "--settings", str(missing)],
            capture_output=True,
            encoding="utf-8",
            timeout=15,
        )
        self.assertEqual(res.returncode, 1)
        self.assertIn("[WARN]", res.stdout)
        self.assertIn("DefinitelyMissingFontXYZ", res.stdout)

        warn_only = subprocess.run(
            [
                sys.executable,
                "-X",
                "utf8",
                str(BIN / "dotfiles_doctor.py"),
                "--fonts",
                "--warn-only",
                "--quiet-ok",
                "--settings",
                str(missing),
            ],
            capture_output=True,
            encoding="utf-8",
            timeout=15,
        )
        self.assertEqual(warn_only.returncode, 0)
        self.assertIn("DefinitelyMissingFontXYZ", warn_only.stdout)
        self.assertNotIn("[OK]", warn_only.stdout)

        present = self.write_settings(
            json.dumps({"profiles": {"defaults": {"font": {"face": "Flog Symbols"}}}}),
            "present.json",
        )
        quiet = subprocess.run(
            [
                sys.executable,
                "-X",
                "utf8",
                str(BIN / "dotfiles_doctor.py"),
                "--fonts",
                "--quiet-ok",
                "--settings",
                str(present),
            ],
            capture_output=True,
            encoding="utf-8",
            timeout=15,
        )
        self.assertEqual(quiet.returncode, 0, quiet.stderr)
        self.assertEqual(quiet.stdout, "")

    def test_check_tools_tiers_and_optional_missing(self):
        required_present = {"chezmoi", "git", "nu", "zellij", "fzf", "starship"}
        recommended_present = {"mise", "atuin", "eza", "just", "fd", "rg", "fastfetch", "lazygit"}
        all_present = required_present | recommended_present

        checks = dotfiles_doctor.check_tools(
            which_fn=lambda name: f"C:\\bin\\{name}.exe" if name in all_present else None,
            find_python_fn=lambda: "C:\\Python\\python.exe",
        )
        by_name = {c["name"]: c for c in checks}
        self.assertEqual(by_name["chezmoi"]["status"], "ok")
        self.assertEqual(by_name["python"]["status"], "ok")
        self.assertEqual(by_name["lazygit"]["status"], "ok")
        self.assertEqual(by_name["delta"]["status"], "info")
        summary = dotfiles_doctor.summarize(checks)
        self.assertEqual(summary["warn"], 0)
        self.assertEqual(summary["err"], 0)

        missing_req_rec = dotfiles_doctor.check_tools(
            which_fn=lambda _name: None,
            find_python_fn=lambda: None,
        )
        by_name_missing = {c["name"]: c for c in missing_req_rec}
        self.assertEqual(by_name_missing["chezmoi"]["status"], "err")
        self.assertEqual(by_name_missing["python"]["status"], "err")
        self.assertEqual(by_name_missing["lazygit"]["status"], "warn")
        self.assertEqual(by_name_missing["bat"]["status"], "info")
        self.assertIn("releases.herdr.dev/core/install.ps1", by_name_missing["herdr-core"]["hint"])

        hc_only = dotfiles_doctor.check_tools(
            which_fn=lambda name: "C:\\bin\\hc.exe" if name == "hc" else None,
            find_python_fn=lambda: None,
        )
        hc_check = next(c for c in hc_only if c["name"] == "herdr-core")
        self.assertEqual(hc_check["status"], "ok")

    @unittest.skipUnless(sys.platform == "win32", "Windows DirectWrite only")
    def test_directwrite_live_query(self):
        with dotfiles_doctor.DirectWriteFontChecker() as dw:
            self.assertTrue(dw.available, dw.error)
            self.assertTrue(dw.has_family("Segoe UI"))
            self.assertTrue(dw.has_family("Flog Symbols"))
            self.assertTrue(
                dw.has_family("D2KodingLigature Nerd Font Propo")
                or dw.has_family("D2CodingLigature Nerd Font Propo")
            )
            self.assertFalse(dw.has_family("FlogSymbols"))
            self.assertFalse(dw.has_family("NonexistentFontFamilyXYZ123"))

    @unittest.skipUnless(
        sys.platform == "win32" and shutil.which("chezmoi") and shutil.which("pwsh"),
        "Requires Windows, chezmoi, and pwsh",
    )
    def test_run_onchange_hook_template_and_execution(self):
        template_path = REPO / ".chezmoiscripts/run_onchange_after_check-wt-fonts.ps1.tmpl"
        wt_settings_src = (
            REPO
            / "AppData/Local/Packages/Microsoft.WindowsTerminal_8wekyb3d8bbwe/LocalState/settings.json"
        )
        expected_sha = hashlib.sha256(wt_settings_src.read_bytes()).hexdigest()

        rendered = subprocess.run(
            ["chezmoi", "--source", str(REPO), "execute-template"],
            input=template_path.read_text(encoding="utf-8"),
            capture_output=True,
            encoding="utf-8",
            timeout=15,
        )
        self.assertEqual(rendered.returncode, 0, rendered.stderr)
        self.assertIn(f"# wt-settings-sha256: {expected_sha}", rendered.stdout)

        hook_ps1 = self.root / "check-wt-fonts.ps1"
        hook_ps1.write_text(rendered.stdout, encoding="utf-8")

        missing_wt = self.write_settings(
            json.dumps(
                {
                    "profiles": {
                        "defaults": {"font": {"face": "Maple Mono NF, DefinitelyMissingFontXYZ"}}
                    }
                }
            ),
            "missing_wt.json",
        )
        present_wt = self.write_settings(
            json.dumps({"profiles": {"defaults": {"font": {"face": "Flog Symbols"}}}}),
            "present_wt.json",
        )

        for label, extra_env in (
            ("python-path", {"DOTFILES_DOCTOR_NO_PYTHON": ""}),
            ("powershell-fallback", {"DOTFILES_DOCTOR_NO_PYTHON": "1"}),
        ):
            with self.subTest(mode=label):
                env_missing = {
                    **os.environ,
                    "DOTFILES_WT_SETTINGS_PATH": str(missing_wt),
                    **extra_env,
                }
                res_missing = subprocess.run(
                    ["pwsh", "-NoLogo", "-NoProfile", "-File", str(hook_ps1)],
                    env=env_missing,
                    capture_output=True,
                    encoding="utf-8",
                    timeout=20,
                )
                self.assertEqual(res_missing.returncode, 0, res_missing.stderr)
                self.assertIn("[WARN]", res_missing.stdout)
                self.assertIn("DefinitelyMissingFontXYZ", res_missing.stdout)

                env_present = {
                    **os.environ,
                    "DOTFILES_WT_SETTINGS_PATH": str(present_wt),
                    **extra_env,
                }
                res_present = subprocess.run(
                    ["pwsh", "-NoLogo", "-NoProfile", "-File", str(hook_ps1)],
                    env=env_present,
                    capture_output=True,
                    encoding="utf-8",
                    timeout=20,
                )
                self.assertEqual(res_present.returncode, 0, res_present.stderr)
                self.assertEqual(res_present.stdout.strip(), "")


if __name__ == "__main__":
    unittest.main()
