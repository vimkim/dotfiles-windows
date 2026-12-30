#!/usr/bin/env python3
"""Tests for Antigravity CLI (agy) dotfiles, modify template, statusline, and ay wrapper."""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
CHEZMOI = shutil.which("chezmoi")

sys.path.insert(0, str(ROOT / "dot_gemini/antigravity-cli"))
sys.path.insert(0, str(ROOT / "dot_local/bin"))

import agyr as agyr_mod  # noqa: E402
import ay as ay_mod  # noqa: E402
import statusline as statusline_mod  # noqa: E402

ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


def strip_ansi(text: str) -> str:
    return ANSI_RE.sub("", text)


class AgyPstackModelsTest(unittest.TestCase):
    RULE_FILE = ROOT / "dot_gemini/config/rules/pstack-models.md"

    EXPECTED_ROLES = {
        "feature, refactoring": "inherit-parent",
        "bug-fix": "inherit-parent",
        "perf-issue": "inherit-parent",
        "hillclimb": "inherit-parent",
        "judgment and prose": "inherit-parent",
        "arena runners": "gemini-4-neon-high, claude-opus-5-5-high",
        "arena cross-judge pool": "claude-opus-5-5-high, gemini-4-neon-high",
        "swarm workers": "gemini-4-hydrogen-high",
        "interrogate reviewers": "gemini-4-neon-high, claude-opus-5-5-high",
    }

    def test_frontmatter_and_roles(self) -> None:
        lines = self.RULE_FILE.read_text(encoding="utf-8").splitlines()
        self.assertEqual(lines[0], "---")
        end_idx = lines.index("---", 1)
        frontmatter = dict(
            (line.partition(":")[0].strip(), line.partition(":")[2].strip())
            for line in lines[1:end_idx]
            if line.strip()
        )
        self.assertEqual(frontmatter.get("trigger"), "always_on")
        self.assertTrue(frontmatter.get("description"))

        roles = {}
        for line in lines[end_idx + 1 :]:
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            role, sep, val = stripped.partition(":")
            self.assertTrue(sep)
            roles[role.strip()] = val.strip()
        self.assertEqual(roles, self.EXPECTED_ROLES)


class AgyContextEconomyRuleTest(unittest.TestCase):
    RULE_FILE = ROOT / "dot_gemini/config/rules/context-economy.md"

    def test_frontmatter_and_body(self) -> None:
        lines = self.RULE_FILE.read_text(encoding="utf-8").splitlines()
        self.assertEqual(lines[0], "---")
        end_idx = lines.index("---", 1)
        frontmatter = dict(
            (line.partition(":")[0].strip(), line.partition(":")[2].strip())
            for line in lines[1:end_idx]
            if line.strip()
        )
        self.assertEqual(frontmatter.get("trigger"), "always_on")
        self.assertTrue(frontmatter.get("description"))
        body = "\n".join(lines[end_idx + 1 :]).strip()
        self.assertIn("Keep context small", body)


@unittest.skipUnless(CHEZMOI, "chezmoi required")
class ChezmoiModifyAgySettingsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="chezmoi-agy-")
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
        for rel in (
            "dot_claude/CLAUDE.md.tmpl",
            "dot_codex/AGENTS.md",
            "dot_gemini/AGENTS.md.tmpl",
            "dot_gemini/config/skills.json.tmpl",
            "dot_gemini/antigravity-cli/modify_private_settings.json",
        ):
            dst = self.source / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / rel, dst)

        self.base = [
            CHEZMOI,
            "--source",
            str(self.source),
            "--config",
            str(self.config),
            "--use-builtin-diff",
            "--no-pager",
        ]
        self.target = self.dest / ".gemini/antigravity-cli/settings.json"

    def run_chezmoi(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [*self.base, *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )

    def test_fresh_install_writes_shared_settings(self) -> None:
        res = self.run_chezmoi("apply")
        self.assertEqual(res.returncode, 0, res.stderr)
        data = json.loads(self.target.read_text(encoding="utf-8"))
        self.assertEqual(data["altScreenMode"], "always")
        self.assertEqual(data["effort"], "high")
        self.assertEqual(data["model"], "Orchestrator (Neon)")
        self.assertEqual(data["toolPermission"], "always-proceed")
        self.assertEqual(data["statusLine"]["type"], "command")
        self.assertTrue(data["statusLine"]["command"].endswith(r"\.gemini\antigravity-cli\statusline.cmd"))
        self.assertNotIn("trustedWorkspaces", data)
        diff = self.run_chezmoi("diff", "--", str(self.target))
        self.assertEqual(diff.returncode, 0, diff.stderr)
        self.assertEqual(diff.stdout, "")

    def test_merges_shared_settings_while_preserving_local_keys(self) -> None:
        self.target.parent.mkdir(parents=True, exist_ok=True)
        self.target.write_text(
            json.dumps(
                {
                    "trustedWorkspaces": [r"C:\Users\dhkim"],
                    "gcp": {"project": "demo"},
                    "effort": "low",
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        res = self.run_chezmoi("apply", "--", str(self.target))
        self.assertEqual(res.returncode, 0, res.stderr)
        merged = json.loads(self.target.read_text(encoding="utf-8"))
        self.assertEqual(merged["trustedWorkspaces"], [r"C:\Users\dhkim"])
        self.assertEqual(merged["gcp"], {"project": "demo"})
        self.assertEqual(merged["effort"], "high")
        self.assertEqual(merged["model"], "Orchestrator (Neon)")
        diff = self.run_chezmoi("diff", "--", str(self.target))
        self.assertEqual(diff.stdout, "")

    def test_invalid_or_non_object_json_fails_safely(self) -> None:
        self.target.parent.mkdir(parents=True, exist_ok=True)
        for bad in ("{broken json", "[]", '"scalar"'):
            with self.subTest(bad=bad):
                self.target.write_text(bad, encoding="utf-8")
                res = self.run_chezmoi("diff", "--", str(self.target))
                self.assertNotEqual(res.returncode, 0)

    def test_agents_and_skills_templates_render(self) -> None:
        expected_agents = (ROOT / "dot_codex/AGENTS.md").read_text(encoding="utf-8")
        claude_target = self.dest / ".claude/CLAUDE.md"
        agents_target = self.dest / ".gemini/AGENTS.md"
        skills_target = self.dest / ".gemini/config/skills.json"
        res_claude = self.run_chezmoi("cat", "--", str(claude_target))
        self.assertEqual(res_claude.returncode, 0, res_claude.stderr)
        self.assertEqual(res_claude.stdout, expected_agents)

        res_agents = self.run_chezmoi("cat", "--", str(agents_target))
        self.assertEqual(res_agents.returncode, 0, res_agents.stderr)
        self.assertEqual(res_agents.stdout, expected_agents)

        res_skills = self.run_chezmoi("cat", "--", str(skills_target))
        self.assertEqual(res_skills.returncode, 0, res_skills.stderr)
        skills = json.loads(res_skills.stdout)
        self.assertEqual(len(skills["entries"]), 1)
        self.assertTrue(skills["entries"][0]["path"].endswith(r"\.agents\skills"))


class AgyStatuslineTest(unittest.TestCase):
    def test_renders_model_context_quota_and_activity(self) -> None:
        payload = {
            "workspace": {"current_dir": r"C:\Users\example\gh\demo"},
            "model": {"display_name": "Gemini 4 Neon", "effort": "high"},
            "cycle_mode": "auto",
            "context_window": {
                "context_window_size": 512_000,
                "total_input_tokens": 64_000,
                "used_percentage": 25.0,
            },
            "quota": {
                "five_hour": {"remaining_fraction": 0.08, "reset_in_seconds": 3900},
                "weekly": {"remaining_fraction": 0.72, "reset_in_seconds": 90000},
                "3p-5h": {"remaining_fraction": 0.5, "reset_in_seconds": 1000},
                "3p-weekly": {"remaining_fraction": 0.5, "reset_in_seconds": 2000},
                "ignored": {"disabled": True, "remaining_fraction": 0.0},
            },
            "subagents": [{"status": "running"}, {"status": "completed"}],
            "task_count": 2,
        }
        env_without_bypass = {"USERPROFILE": r"C:\Users\example"}
        with (
            mock.patch.dict(os.environ, env_without_bypass, clear=False),
            mock.patch.object(statusline_mod, "run_git", return_value="feat/test"),
            mock.patch.object(statusline_mod, "lookup_pr_number", return_value="42"),
        ):
            os.environ.pop("AY_BYPASS", None)
            rendered = strip_ansi(statusline_mod.render_statusline(payload, r"C:\fallback"))
        self.assertIn("ctx ███░░░░░░░ 25% 64k/256k", rendered)
        self.assertIn("Gemini 4 Neon (high) [auto]", rendered)
        self.assertLess(rendered.index("ctx "), rendered.index("Gemini 4 Neon"))
        self.assertNotIn("[bypass]", rendered)
        self.assertNotIn("3p-5h", rendered)
        self.assertNotIn("3p-7d", rendered)
        self.assertIn(r"~\gh\demo (feat/test #42)", rendered)
        self.assertIn("5h 8% ·1h5m", rendered)
        self.assertIn("7d 72% ·1d1h", rendered)
        self.assertIn("Low quota (<10%)", rendered)
        self.assertIn("1ag 2bg", rendered)

    def test_bypass_indicator_and_missing_total_input_tokens(self) -> None:
        payload = {
            "workspace": {"current_dir": r"C:\Users\example\gh\demo"},
            "model": {"display_name": "Gemini 4 Neon", "effort": "high"},
            "context_window": {
                "context_window_size": 512_000,
                "used_percentage": 25.0,
            },
        }
        with (
            mock.patch.dict(
                os.environ,
                {"USERPROFILE": r"C:\Users\example", "AY_BYPASS": "1"},
                clear=False,
            ),
            mock.patch.object(statusline_mod, "run_git", return_value="main"),
            mock.patch.object(statusline_mod, "lookup_pr_number", return_value=""),
        ):
            rendered = strip_ansi(statusline_mod.render_statusline(payload, r"C:\fallback"))
        self.assertIn("[bypass]", rendered)
        self.assertIn("ctx ███░░░░░░░ 25%", rendered)
        self.assertNotIn("/512k", rendered)
        self.assertNotIn("/128k", rendered)

    def test_invalid_payload_falls_back_to_dir_and_branch(self) -> None:
        with (
            mock.patch.dict(os.environ, {"USERPROFILE": r"C:\Users\example"}, clear=False),
            mock.patch.object(statusline_mod, "run_git", return_value="main"),
            mock.patch.object(statusline_mod, "lookup_pr_number", return_value=""),
        ):
            rendered = statusline_mod.render_statusline(None, r"C:\Users\example")
        self.assertEqual(rendered, "~ (main)")


class AyWrapperTest(unittest.TestCase):
    def test_help_and_version_and_passthrough(self) -> None:
        with mock.patch("sys.stdout") as fake_out:
            rc = ay_mod.main(["--help"])
        self.assertEqual(rc, 0)
        written = "".join(call.args[0] for call in fake_out.write.call_args_list)
        self.assertIn("agy --dangerously-skip-permissions", written)

        with (
            mock.patch.object(ay_mod, "find_agy", return_value=r"C:\bin\agy.exe"),
            mock.patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0, "1.5.15\n", "")),
            mock.patch("builtins.print") as fake_print,
        ):
            self.assertEqual(ay_mod.main(["--version"]), 0)
            fake_print.assert_called_once_with(
                "ay: exec wrapper for agy --dangerously-skip-permissions (agy 1.5.15)"
            )

        with (
            mock.patch.dict(os.environ, {"AY_TRUST_CWD": ""}, clear=False),
            mock.patch.object(ay_mod, "find_agy", return_value=r"C:\bin\agy.exe"),
            mock.patch("subprocess.run", return_value=subprocess.CompletedProcess([], 7)) as run_mock,
        ):
            self.assertEqual(ay_mod.main(["--", "--help"]), 7)
            args, kwargs = run_mock.call_args
            self.assertEqual(args[0], [r"C:\bin\agy.exe", "--dangerously-skip-permissions", "--help"])
            self.assertEqual(kwargs["check"], False)
            self.assertEqual(kwargs["env"]["AY_BYPASS"], "1")
            self.assertNotIn("AY_TRUST_CWD", kwargs["env"])

        with (
            mock.patch.dict(os.environ, {}, clear=False),
            mock.patch.object(ay_mod, "find_agy", return_value=r"C:\bin\agy.exe"),
            mock.patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0)) as run_mock,
        ):
            os.environ.pop("AY_TRUST_CWD", None)
            self.assertEqual(ay_mod.main(["models", "--help"]), 0)
            args, kwargs = run_mock.call_args
            self.assertEqual(
                args[0],
                [r"C:\bin\agy.exe", "--dangerously-skip-permissions", "models", "--help"],
            )
            self.assertEqual(kwargs["check"], False)
            self.assertEqual(kwargs["env"]["AY_BYPASS"], "1")
            self.assertNotIn("AY_TRUST_CWD", kwargs["env"])

    def test_ay_trust_cwd_injection_and_suppression(self) -> None:
        with tempfile.TemporaryDirectory(prefix="ay-trust-") as tmp:
            cwd = os.path.realpath(tmp)
            other = os.path.dirname(cwd)
            alt_case = (cwd[0].lower() + cwd[1:]) if os.name == "nt" and len(cwd) > 1 and cwd[1] == ":" else cwd

            with (
                mock.patch.dict(os.environ, {"AY_TRUST_CWD": alt_case}, clear=False),
                mock.patch("os.getcwd", return_value=cwd),
                mock.patch.object(ay_mod, "find_agy", return_value=r"C:\bin\agy.exe"),
                mock.patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0)) as run_mock,
            ):
                self.assertEqual(ay_mod.main([]), 0)
                args, kwargs = run_mock.call_args
                self.assertEqual(args[0][:3], [r"C:\bin\agy.exe", "--dangerously-skip-permissions", "--settings"])
                payload = json.loads(args[0][3])
                self.assertEqual(payload["trustedWorkspaces"], [cwd])
                self.assertEqual(kwargs["env"]["AY_BYPASS"], "1")
                self.assertNotIn("AY_TRUST_CWD", kwargs["env"])

            with (
                mock.patch.dict(os.environ, {"AY_TRUST_CWD": other}, clear=False),
                mock.patch("os.getcwd", return_value=cwd),
                mock.patch.object(ay_mod, "find_agy", return_value=r"C:\bin\agy.exe"),
                mock.patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0)) as run_mock,
            ):
                self.assertEqual(ay_mod.main([]), 0)
                args, kwargs = run_mock.call_args
                self.assertEqual(args[0], [r"C:\bin\agy.exe", "--dangerously-skip-permissions"])
                self.assertNotIn("AY_TRUST_CWD", kwargs["env"])

            for explicit in (["--settings", "{}"], ["--settings={}"]):
                with self.subTest(explicit=explicit):
                    with (
                        mock.patch.dict(os.environ, {"AY_TRUST_CWD": cwd}, clear=False),
                        mock.patch("os.getcwd", return_value=cwd),
                        mock.patch.object(ay_mod, "find_agy", return_value=r"C:\bin\agy.exe"),
                        mock.patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0)) as run_mock,
                    ):
                        self.assertEqual(ay_mod.main(explicit), 0)
                        args, kwargs = run_mock.call_args
                        self.assertEqual(
                            args[0],
                            [r"C:\bin\agy.exe", "--dangerously-skip-permissions", *explicit],
                        )
                        self.assertNotIn("AY_TRUST_CWD", kwargs["env"])


class AgyrTest(unittest.TestCase):
    def test_decode_workspace_uri(self) -> None:
        self.assertEqual(
            os.path.normcase(
                agyr_mod.decode_workspace_uri('["file:///C:/Users/dhkim/.local/share/chezmoi"]')
            ),
            os.path.normcase(os.path.normpath("C:/Users/dhkim/.local/share/chezmoi")),
        )
        self.assertEqual(
            os.path.normcase(
                agyr_mod.decode_workspace_uri('["file:///C:/Users/dhkim/My%20Docs"]')
            ),
            os.path.normcase(os.path.normpath("C:/Users/dhkim/My Docs")),
        )
        self.assertEqual(agyr_mod.decode_workspace_uri(""), "")
        self.assertEqual(agyr_mod.decode_workspace_uri("not-json"), "")
        self.assertEqual(agyr_mod.decode_workspace_uri("[]"), "")

    def test_list_mode_filters_db_rows(self) -> None:
        with tempfile.TemporaryDirectory(prefix="agyr-db-") as tmp:
            db_path = Path(tmp) / "conversation_summaries.db"
            conn = sqlite3.connect(db_path)
            conn.execute(
                """
                CREATE TABLE conversation_summaries (
                    conversation_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL DEFAULT "",
                    last_modified_time TEXT NOT NULL,
                    workspace_uris TEXT NOT NULL
                )
                """
            )
            home = Path(tmp) / "home"
            repo = home / "gh" / "demo"
            subdir = repo / "sub"
            batch = home / ".local" / "state" / "herdr-commander" / "batches" / "job1"
            other = home / "notes"

            def uri_json(p: Path) -> str:
                return json.dumps([p.resolve().as_uri()])

            rows = [
                ("id-sub", "Sub task\nline2", "2026-12-30 12:00:00+00:00", uri_json(subdir)),
                ("id-repo", "Repo\ttask", "2026-12-30 11:00:00+00:00", uri_json(repo)),
                ("id-batch", "Batch task", "2026-12-30 10:00:00+00:00", uri_json(batch)),
                ("id-other", "Other task", "2026-12-30 09:00:00+00:00", uri_json(other)),
            ]
            conn.executemany(
                "INSERT INTO conversation_summaries (conversation_id, title, last_modified_time, workspace_uris) VALUES (?, ?, ?, ?)",
                rows,
            )
            conn.commit()
            conn.close()

            common = {
                "db_path": db_path,
                "cwd": str(subdir),
                "root": str(repo),
                "batch_dir": str(home / ".local" / "state" / "herdr-commander" / "batches"),
                "home": str(home),
            }
            dir_ids = [line.split("\t", 1)[0] for line in agyr_mod.list_mode("dir", **common)]
            repo_ids = [line.split("\t", 1)[0] for line in agyr_mod.list_mode("repo", **common)]
            global_lines = agyr_mod.list_mode("global", **common)
            global_ids = [line.split("\t", 1)[0] for line in global_lines]
            all_ids = [line.split("\t", 1)[0] for line in agyr_mod.list_mode("all", **common)]

            self.assertEqual(dir_ids, ["id-sub"])
            self.assertEqual(repo_ids, ["id-sub", "id-repo"])
            self.assertEqual(global_ids, ["id-sub", "id-repo", "id-other"])
            self.assertEqual(all_ids, ["id-sub", "id-repo", "id-batch", "id-other"])
            self.assertIn("Sub task line2", global_lines[0])
            self.assertIn("Repo task", global_lines[1])

    def test_next_action_rotation_and_env(self) -> None:
        self.assertEqual(
            agyr_mod.next_action("agy [dir]> ", has_repo=True, cmd_prefix="AGYR"),
            "change-prompt(agy [repo]> )+reload(AGYR --agyr-list repo)+first",
        )
        self.assertEqual(
            agyr_mod.next_action("agy [dir]> ", has_repo=False, cmd_prefix="AGYR"),
            "change-prompt(agy [global]> )+reload(AGYR --agyr-list global)+first",
        )
        self.assertEqual(
            agyr_mod.next_action("agy [all]> ", has_repo=True, cmd_prefix="AGYR"),
            "change-prompt(agy [dir]> )+reload(AGYR --agyr-list dir)+first",
        )
        with mock.patch.dict(os.environ, {"FZF_PROMPT": "agy [repo]> "}, clear=False):
            self.assertEqual(
                agyr_mod.next_action(None, has_repo=True, cmd_prefix="AGYR"),
                "change-prompt(agy [global]> )+reload(AGYR --agyr-list global)+first",
            )

    @unittest.skipUnless(os.name == "nt", "Windows cmd.exe quoting test")
    def test_cmd_exe_agyr_next_quoting(self) -> None:
        env = {**os.environ, "FZF_PROMPT": "agy [dir]> "}
        res = subprocess.run(
            f"cmd.exe /c {agyr_mod.self_cmd()} --agyr-next",
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=env,
            check=False,
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertTrue(res.stdout.startswith("change-prompt(agy ["))
        self.assertIn("reload(call ", res.stdout)
        self.assertIn("--agyr-list ", res.stdout)
        self.assertTrue(res.stdout.endswith(")+first"))

        list_res = subprocess.run(
            f"cmd.exe /c {agyr_mod.self_cmd()} --agyr-list global",
            capture_output=True,
            text=True,
            encoding="utf-8",
            env={**os.environ, "AGYR_DB": str(Path(tempfile.gettempdir()) / "nonexistent-agyr-test.db")},
            check=False,
        )
        self.assertEqual(list_res.returncode, 0, list_res.stderr)


if __name__ == "__main__":
    unittest.main()
