#!/usr/bin/env python3
"""Tests for chezmoi modify templates managing Codex and Claude settings."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import tomllib
import unittest

ROOT = Path(__file__).resolve().parents[1]
CHEZMOI = shutil.which("chezmoi")


@unittest.skipUnless(CHEZMOI, "chezmoi required")
class _ChezmoiModifyTestBase(unittest.TestCase):
    """Shared isolated chezmoi harness for testing a single modify template."""

    source_rel: str
    target_rel: str

    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="chezmoi-modify-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / "source"
        self.dest = self.root / "dest"
        self.source.mkdir()
        self.dest.mkdir()
        self.config = self.root / "chezmoi.json"
        self.config.write_text(
            json.dumps(
                {
                    "destDir": str(self.dest),
                    "persistentState": str(self.root / "state.boltdb"),
                    "cacheDir": str(self.root / "cache"),
                }
            ),
            encoding="utf-8",
        )
        dst = self.source / self.source_rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / self.source_rel, dst)
        self.base = [
            CHEZMOI,
            "--source",
            str(self.source),
            "--config",
            str(self.config),
            "--use-builtin-diff",
            "--no-pager",
        ]
        self.target = self.dest / self.target_rel

    def run_chezmoi(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [*self.base, *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )


class ChezmoiModifyCodexConfigTest(_ChezmoiModifyTestBase):
    source_rel = "dot_codex/modify_config.toml"
    target_rel = ".codex/config.toml"

    def test_fresh_install_writes_shared_toml(self) -> None:
        res = self.run_chezmoi("apply")
        self.assertEqual(res.returncode, 0, res.stderr)
        data = tomllib.loads(self.target.read_text(encoding="utf-8"))
        self.assertEqual(data["model"], "gpt-6.1-sol")
        self.assertEqual(data["approval_policy"], "never")
        self.assertEqual(data["sandbox_mode"], "danger-full-access")
        self.assertEqual(data["desktop"]["followUpQueueMode"], "steer")
        self.assertEqual(
            data["tui"]["status_line"],
            ["context-remaining", "five-hour-limit", "weekly-limit", "model-with-reasoning"],
        )
        self.assertTrue(data["features"]["hooks"])
        self.assertEqual(data["windows"]["sandbox"], "unelevated")
        diff = self.run_chezmoi("diff", "--", str(self.target))
        self.assertEqual(diff.returncode, 0, diff.stderr)
        self.assertEqual(diff.stdout, "")

    def test_merges_shared_settings_while_preserving_machine_local_keys(self) -> None:
        self.target.parent.mkdir(parents=True, exist_ok=True)
        existing_toml = (
            'model = "old-model"\n'
            'notify = [ "C:\\\\Program Files\\\\Codex\\\\codex-computer-use.exe", "turn-ended" ]\n\n'
            "[projects.'c:\\users\\dhkim\\repo']\n"
            'trust_level = "trusted"\n\n'
            "[tui.model_availability_nux]\n"
            '"gpt-6.1-sol" = 4\n\n'
            '[plugins."browser@openai-bundled"]\n'
            "enabled = true\n\n"
            "[mcp_servers.node_repl]\n"
            'command = "node_repl.exe"\n'
        )
        self.target.write_text(existing_toml, encoding="utf-8")

        res = self.run_chezmoi("apply", "--", str(self.target))
        self.assertEqual(res.returncode, 0, res.stderr)
        merged = tomllib.loads(self.target.read_text(encoding="utf-8"))
        self.assertEqual(merged["model"], "gpt-6.1-sol")
        self.assertEqual(merged["desktop"]["followUpQueueMode"], "steer")
        self.assertEqual(merged["notify"], ["C:\\Program Files\\Codex\\codex-computer-use.exe", "turn-ended"])
        self.assertEqual(merged["projects"]["c:\\users\\dhkim\\repo"]["trust_level"], "trusted")
        self.assertEqual(merged["tui"]["model_availability_nux"]["gpt-6.1-sol"], 4)
        self.assertTrue(merged["plugins"]["browser@openai-bundled"]["enabled"])
        self.assertEqual(merged["mcp_servers"]["node_repl"]["command"], "node_repl.exe")

        # Re-checking diff and re-applying must be idempotent and preserve formatting ($raw).
        diff = self.run_chezmoi("diff", "--", str(self.target))
        self.assertEqual(diff.returncode, 0, diff.stderr)
        self.assertEqual(diff.stdout, "")
        custom_formatted = "# keep comment\n" + self.target.read_text(encoding="utf-8")
        self.target.write_text(custom_formatted, encoding="utf-8")
        self.assertEqual(self.run_chezmoi("diff", "--", str(self.target)).stdout, "")
        self.assertEqual(self.run_chezmoi("apply", "--", str(self.target)).returncode, 0)
        self.assertEqual(self.target.read_text(encoding="utf-8"), custom_formatted)


class ChezmoiModifyClaudeSettingsTest(_ChezmoiModifyTestBase):
    source_rel = "dot_claude/modify_settings.json"
    target_rel = ".claude/settings.json"

    def test_fresh_install_writes_shared_json(self) -> None:
        res = self.run_chezmoi("apply")
        self.assertEqual(res.returncode, 0, res.stderr)
        data = json.loads(self.target.read_text(encoding="utf-8"))
        self.assertEqual(data["autoUpdatesChannel"], "latest")
        self.assertEqual(data["permissions"]["defaultMode"], "auto")
        self.assertIs(data["promptSuggestionEnabled"], False)
        self.assertIs(data["skipAutoPermissionPrompt"], True)
        diff = self.run_chezmoi("diff", "--", str(self.target))
        self.assertEqual(diff.returncode, 0, diff.stderr)
        self.assertEqual(diff.stdout, "")

    def test_preserves_herdr_hooks_and_raw_formatting_when_synced(self) -> None:
        self.target.parent.mkdir(parents=True, exist_ok=True)
        hooks = {
            "SessionStart": [
                {
                    "hooks": [
                        {
                            "command": r'powershell -NoProfile -ExecutionPolicy Bypass -File "C:\Users\dhkim\.claude\hooks\herdr-agent-state.ps1" session',
                            "timeout": 10,
                            "type": "command",
                        }
                    ],
                    "matcher": "*",
                }
            ]
        }
        self.target.write_text(
            json.dumps(
                {
                    "autoUpdatesChannel": "latest",
                    "hooks": hooks,
                    "permissions": {"allow": ["Read"], "defaultMode": "auto"},
                    "skipAutoPermissionPrompt": True,
                },
                indent=2,
            ),
            encoding="utf-8",
        )

        res = self.run_chezmoi("apply", "--", str(self.target))
        self.assertEqual(res.returncode, 0, res.stderr)
        merged = json.loads(self.target.read_text(encoding="utf-8"))
        self.assertEqual(merged["hooks"], hooks)
        self.assertIs(merged["promptSuggestionEnabled"], False)
        self.assertEqual(self.run_chezmoi("diff", "--", str(self.target)).stdout, "")

        # Compact formatting should stay untouched once shared keys match.
        compact = json.dumps(merged, separators=(",", ":"))
        self.target.write_text(compact, encoding="utf-8")
        self.assertEqual(self.run_chezmoi("diff", "--", str(self.target)).stdout, "")
        self.assertEqual(self.run_chezmoi("apply", "--", str(self.target)).returncode, 0)
        self.assertEqual(self.target.read_text(encoding="utf-8"), compact)


class ChezmoiModifyGitconfigTest(_ChezmoiModifyTestBase):
    source_rel = "modify_dot_gitconfig"
    target_rel = ".gitconfig"

    def test_fresh_install_writes_base_gitconfig(self) -> None:
        res = self.run_chezmoi("apply")
        self.assertEqual(res.returncode, 0, res.stderr)
        content = self.target.read_text(encoding="utf-8")
        self.assertIn("username = vimkim", content)
        self.assertIn("autocrlf = input", content)
        self.assertNotIn("helper =", content)
        diff = self.run_chezmoi("diff", "--", str(self.target))
        self.assertEqual(diff.returncode, 0, diff.stderr)
        self.assertEqual(diff.stdout, "")

    def test_preserves_windows_gh_credential_helpers_without_drift(self) -> None:
        existing = (
            "[user]\n"
            "\temail = kimdhyungg@gmail.com\n"
            "\tname = Daehyun Kim\n"
            '[credential "https://github.com"]\n'
            "\tusername = vimkim\n"
            "\thelper = \n"
            "\thelper = !'C:\\Program Files\\GitHub CLI\\gh.exe' auth git-credential\n"
            '[credential "https://gist.github.com"]\n'
            "\thelper = \n"
            "\thelper = !'C:\\Program Files\\GitHub CLI\\gh.exe' auth git-credential\n"
        )
        self.target.write_text(existing, encoding="utf-8")
        res = self.run_chezmoi("apply", "--", str(self.target))
        self.assertEqual(res.returncode, 0, res.stderr)
        updated = self.target.read_text(encoding="utf-8")
        self.assertIn("!'C:\\Program Files\\GitHub CLI\\gh.exe' auth git-credential", updated)
        self.assertIn('[credential "https://gist.github.com"]', updated)
        diff = self.run_chezmoi("diff", "--", str(self.target))
        self.assertEqual(diff.returncode, 0, diff.stderr)
        self.assertEqual(diff.stdout, "")

    def test_strips_legacy_linuxbrew_credential_helpers(self) -> None:
        existing = (
            '[credential "https://github.com"]\n'
            "\thelper = \n"
            "\thelper = !/home/linuxbrew/.linuxbrew/bin/gh auth git-credential\n"
            '[credential "https://gist.github.com"]\n'
            "\thelper = \n"
            "\thelper = !/home/linuxbrew/.linuxbrew/bin/gh auth git-credential\n"
        )
        self.target.write_text(existing, encoding="utf-8")
        res = self.run_chezmoi("apply", "--", str(self.target))
        self.assertEqual(res.returncode, 0, res.stderr)
        updated = self.target.read_text(encoding="utf-8")
        self.assertNotIn("linuxbrew", updated)
        self.assertNotIn("helper =", updated)
        self.assertNotIn('[credential "https://gist.github.com"]', updated)


@unittest.skipUnless(CHEZMOI, "chezmoi required")
class ChezmoiConfigTemplateTest(unittest.TestCase):
    def test_init_renders_windows_pager_config_without_cat(self) -> None:
        with tempfile.TemporaryDirectory(prefix="chezmoi-cfg-") as tmp:
            root = Path(tmp)
            source = root / "source"
            dest = root / "dest"
            source.mkdir()
            dest.mkdir()
            shutil.copy2(ROOT / ".chezmoi.toml.tmpl", source / ".chezmoi.toml.tmpl")
            cfg_path = root / "chezmoi.toml"
            res = subprocess.run(
                [
                    CHEZMOI,
                    "--source",
                    str(source),
                    "--destination",
                    str(dest),
                    "--config",
                    str(cfg_path),
                    "--persistent-state",
                    str(root / "state.boltdb"),
                    "--cache",
                    str(root / "cache"),
                    "init",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            parsed = tomllib.loads(cfg_path.read_text(encoding="utf-8"))
            self.assertEqual(parsed["pager"], "")
            self.assertEqual(parsed["diff"]["pager"], "")


if __name__ == "__main__":
    unittest.main()
