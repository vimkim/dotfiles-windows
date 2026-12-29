# Windows dotfiles

Windows-native configuration managed by
[chezmoi](https://www.chezmoi.io/). The Linux dotfiles repository is
a reference only; paths, shell commands, credentials, and terminal behavior
remain Windows-specific here.

## Fresh installation

Setting up a new Windows PC (or migrating from the Linux `vimkim/dotfiles`
repo)? See [docs/installation.md](docs/installation.md) for the full bootstrap
and troubleshooting guide. Quick pre-flight summary:

1. **Smart App Control**: Verify `HKLM:\SYSTEM\CurrentControlSet\Control\CI\Policy\VerifiedAndReputablePolicyState` is `0`; when `1`, Windows blocks unsigned CLIs such as `chezmoi.exe` and `nu.exe`.
2. **PowerShell ExecutionPolicy**: Run `Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned -Force` so the Windows PowerShell profile and `.chezmoiscripts/run_onchange_after_check-wt-fonts.ps1.tmpl` can run.
3. **Linux repo check**: If `%USERPROFILE%\.local\share\chezmoi` already points to `vimkim/dotfiles`, back up that clone and `%USERPROFILE%\.config\chezmoi\chezmoistate.boltdb` before running `chezmoi init https://github.com/vimkim/dotfiles-windows.git`.
4. **Windows diff/pager**: `.chezmoi.toml.tmpl` sets `pager = ""` and `[diff] pager = ""` on `chezmoi init` so Windows never invokes POSIX `cat`. If an older `chezmoi.toml` overrides this, pass `--use-builtin-diff --no-pager` to `chezmoi diff` and `chezmoi apply --verbose`.

## Safe workflow

Use the task checkout selected by the agent Git workflow. Edit its sources,
inspect one exact target, and validate it. After merge approval, apply from the
merged source checkout; an explicit deployment request also permits the task
checkout. For example, from the authorized checkout:

```powershell
$sourceCheckout = (Get-Location).Path
chezmoi --source $sourceCheckout diff -- "$env:APPDATA\nushell\config.nu"
nu --no-config-file -c "nu-check .\AppData\Roaming\nushell\config.nu"
chezmoi --source $sourceCheckout apply -- "$env:APPDATA\nushell\config.nu"
nu --login -c "exit"
chezmoi --source $sourceCheckout diff -- "$env:APPDATA\nushell\config.nu"
```

Never use `chezmoi apply --force`, a broad apply, or directory/glob targets.
Preserve and report unrelated target drift.

Common source-to-target mappings:

| Source | Target |
| --- | --- |
| `AppData/Roaming/nushell` | `%APPDATA%\nushell` |
| `AppData/Roaming/herdr/config.toml` | `%APPDATA%\herdr\config.toml` |
| `AppData/Roaming/zellij/config` | `%APPDATA%\zellij\config` |
| `Documents/PowerShell` | `%USERPROFILE%\Documents\PowerShell` |
| `dot_config` | `%USERPROFILE%\.config` |
| `modify_dot_gitconfig` | `%USERPROFILE%\.gitconfig` (preserves Windows `gh auth setup-git` helpers) |
| `dot_wezterm.lua` | `%USERPROFILE%\.wezterm.lua` |

## Agent guidance

The shared Linux workflow is adapted for native Windows:
task worktrees from `main`, `develop`, and `feature/*`; focused checks and local
commits before review; one approval for rebase and fast-forward merge with a
squash fallback; deployment of each affected target after that approval; and
safe worktree/branch cleanup. After a squash, preserve and report a task branch
if safe deletion refuses it.
An explicit deployment request also authorizes exact-target apply from a task
checkout. An approved merge into `main` also authorizes pushing `main` to its
configured remote after required deployment and verification. Pushes to other
branches require a separate explicit request.

Ordinary next-step questions stay focused on the session goal and project-local
work (`work-tracker list --here` when available). Only "what to do next today"
authorizes an unscoped task listing. Optional skills fall back to existing
project task notes.

| Source | Target |
| --- | --- |
| `dot_codex/AGENTS.md` | `%USERPROFILE%\.codex\AGENTS.md` |
| `dot_claude/CLAUDE.md.tmpl` (includes global guidance) | `%USERPROFILE%\.claude\CLAUDE.md` |
| `dot_gemini/AGENTS.md.tmpl` (includes global guidance) | `%USERPROFILE%\.gemini\AGENTS.md` |
| `AppData/Roaming/nushell/AGENTS.md` | `%APPDATA%\nushell\AGENTS.md` |
| `AppData/Roaming/nushell/CLAUDE.md.tmpl` (includes Nushell guidance) | `%APPDATA%\nushell\CLAUDE.md` |

Root `AGENTS.md` and `CLAUDE.md` are identical repository-only instructions.
`docs/agents/` holds domain, issue-tracker, and triage context for this Windows
repository; these files are not deployed into the home directory. Codex runtime
state remains excluded from both Git and chezmoi.

The Windows guidance uses native paths and shell syntax, optional skills/tools,
hidden background helpers, and Nushell's actual default configuration directory.
Nushell imports must select an existing file or `null` at parse time.

Validate instruction changes by rendering the four exact targets with
`chezmoi --source <absolute-task-checkout> cat -- <absolute-target>`, comparing
the shared copies, and inspecting `chezmoi --source <absolute-task-checkout>
managed --path-style absolute`. Apply each file separately and verify
its exact-target diff is empty. Start a new Codex session after updating global
guidance so its instruction chain is rebuilt. A customized `CODEX_HOME` uses
that directory for global instructions instead of `%USERPROFILE%\.codex`.
If a configured diff command or pager needs an unavailable executable (such as
POSIX `cat`), use `chezmoi --source <absolute-checkout> --use-builtin-diff
--no-pager diff -- <absolute-target>`.

## Antigravity CLI (`agy`)

Shared Antigravity CLI configuration is managed natively on Windows:

| Source | Target | Purpose |
| --- | --- | --- |
| `dot_gemini/AGENTS.md.tmpl` | `%USERPROFILE%\.gemini\AGENTS.md` | Global agent guidance |
| `dot_gemini/antigravity-cli/modify_private_settings.json` | `%USERPROFILE%\.gemini\antigravity-cli\settings.json` | Chezmoi `modify-template` that merges shared defaults (`altScreenMode`, `effort`, `model`, `statusLine`, `toolPermission`) while preserving machine-local keys (`trustedWorkspaces`, `gcp`, etc.) |
| `dot_gemini/antigravity-cli/statusline.py`, `statusline.cmd` | `%USERPROFILE%\.gemini\antigravity-cli\statusline.*` | Native Python status line (model, cwd/branch/cached PR, context bar, quota countdown, active subagents/tasks) |
| `dot_gemini/config/rules/pstack-models.md` | `%USERPROFILE%\.gemini\config\rules\pstack-models.md` | Antigravity hybrid pstack model rules |
| `dot_gemini/config/skills.json.tmpl` | `%USERPROFILE%\.gemini\config\skills.json` | Shared `~/.agents/skills` entry |
| `dot_local/bin/ay.py`, `ay.cmd` | `%USERPROFILE%\.local\bin\ay.*` | `agy --dangerously-skip-permissions` wrapper (`--help`, `--version`, `--`) |

## Herdr

> New Windows setups now use **`herdr-core` (`hc`)** instead of the legacy
> `herdr` TUI: install natively on Windows x64 with
> `powershell -ExecutionPolicy Bypass -c "irm https://releases.herdr.dev/core/install.ps1 | iex"`
> (no admin needed; installs `herdr-core.exe`, bundled `conpty.dll`, and `hc.exe`
> into `%LOCALAPPDATA%\Programs\herdr-core`; update with `hc update`). The
> `AppData/Roaming/herdr/config.toml` and `herdr_*.py` / `herdr.nu` integration
> below is retained for legacy `herdr` TUI sessions.

The Linux Herdr keybindings, Catppuccin theme, default sidebar (`sidebar_max_width = 48`),
in-app toasts (`[ui.toast] delivery = "herdr"`), attention navigation, location copy popup,
and event-driven tab agent indicators are ported to native Windows. New panes still use
`nu.exe`; cursor selection uses Herdr's Windows `auto` policy. Nushell starts one hidden
event-driven tab-status worker per session when Python is available. The helpers use Python's
standard library and Windows named pipes, with no Bash, WSL, or extra Python packages.

Python 3 must be available as `python` (or via `py`) for tab indicators and Herdr helpers.
The Nushell startup integration skips the Windows App Installer alias when no
actual Python is installed. Journals and logs live under
`%LOCALAPPDATA%\herdr-tab-status\<socket-hash>` (or `XDG_CACHE_HOME` when set).

Common shortcuts:

| Action | Shortcut |
| --- | --- |
| Workspace picker / goto / new workspace | `Alt+w` / `Alt+g` (or `Ctrl+a g`) / `Alt+c` |
| Previous / next workspace | `Alt+p` / `Alt+n`, or `Alt+Up` / `Alt+Down` |
| Previous / next workspace needing attention | `Alt+u` / `Alt+o` |
| Select workspace | `Alt+1..9` |
| Move workspace up / down | `Alt+Shift+p` / `Alt+Shift+n`, or `Alt+Shift+Up` / `Alt+Shift+Down` |
| Close workspace / tab / pane | `Ctrl+a Shift+d` / `Ctrl+a Shift+x` / `Ctrl+a x` |
| New tab / rename tab | `Alt+t` / `Alt+Shift+t` |
| Previous / next tab | `Alt+h` / `Alt+i`, or `Alt+Left` / `Alt+Right` |
| Select tab | `Alt+Shift+1..9` |
| Move tab left / right | `Alt+Shift+h` / `Alt+Shift+i` |
| Copy current location popup | `Ctrl+a y` |
| Split / zoom | `Alt+v` / `Alt+f` |
| Reload client config | `Ctrl+a`, then `Shift+r` |

Tab labels retain their original names and show current position, short tab ID,
agent state, and observed elapsed time, such as `2 review [t2 ! Claude 3m]`.
The worker subscribes to `events.subscribe` (no idle polling), publishes `$pane_id`
and workspace summary metadata, and `stop` wakes immediately to restore owned names
and clear only its own metadata.

Inside an existing Herdr Nushell pane:

```nu
herdr-tab-status preview
herdr-tab-status start
herdr-tab-status stop
herdr-attention list
herdr-location
herdr-label-agents
```

New panes start the reporter automatically. Reload the client config with the
shortcut above to pick up the updated config without restarting the server.
When replacing a running reporter, stop it and wait for original names before
applying the changed helpers, then start it again.

Apply each helper separately, then `herdr.nu`, `config.nu`, and Herdr's
`config.toml`, using the exact deployed file targets. The helper sources are
`dot_local/bin/herdr_api.py`, `herdr_move_workspace.py`, `herdr_tab_status.py`,
`herdr_attention.py`, `herdr_location.py`, `herdr_label_agents.py`, and their
`.cmd` wrappers. Tests stay in the repository:

```powershell
python -X utf8 -m unittest tests.test_herdr_tab_status tests.test_herdr_move_workspace tests.test_herdr_helpers tests.test_agy_settings -q
$env:HERDR_CONFIG_PATH = "$PWD\AppData\Roaming\herdr\config.toml"
herdr config check
```

## Shell helpers

The shared directory picker is parent-first, then newest modification time first.
Its search matches directory names while size/time/link information stays visible.
Paths travel as JSON or NUL-delimited records so spaces, Unicode, and shell
characters survive selection. Cancelling a picker leaves the current directory
and editor unchanged.

| Command | Behavior |
| --- | --- |
| `c`, `cv`, `cl` | Pick an immediate child directory, then list it; an explicit path navigates directly. |
| `ai [ARGS...]` | Launch Claude Code in bypass mode (`claude --dangerously-skip-permissions`). |
| `cx [ARGS...]` | Launch Codex in bypass mode (`codex --dangerously-bypass-approvals-and-sandbox`). |
| `cz QUERY` | Use zoxide's interactive picker. Nu and both PowerShell profiles initialize zoxide when installed. |
| `cxx QUERY` | Recursively pick a directory in the current tree. |
| `vc`, `vv` | Shared Python file picker (`vc.cmd`/`vc.py`) across Nu, `pwsh`, and `powershell`; shows relative paths, includes hidden/gitignored files such as `.env` by default (`-d 1`), and opens the selection in `EDITOR`. |
| `cf QUERY` | Recursively pick a file, then navigate to its containing directory. |
| `l`, `sl`, `ls-one-page` | Detailed newest-first grid, including hidden entries, within 70% of the terminal height. |
| `ls-full`, `lsf` | Complete newest-first listing, using a grid in terminals, without a pager or height limit. |
| `ll`, `ezam` | Detailed newest-first listing, automatically paged in a terminal when needed. |
| `ls-by-name`, `ls-by-size`, `ls-by-time`, `ls-by-extension` | Sorted detailed listings, including hidden entries. `-r` reverses each preset; `--no-pager` prints directly. |
| `ls-tree`, `ls-dirs`, `ls-files` | Two-level tree, directory-only, and file-only listing presets. |
| `ji`, `n`, `jj`, `nn`, `jc` | Pick a Just recipe and paste `just <recipe>` onto Nu's editable prompt. `ji`/`n` with arguments execute Just directly. |
| `ni` | Pick from `./.just/justfile` and paste the full Just command. |
| `find-project`, Nu's `fp` | Pick a project under `~/gh`, `~/temp`, or `~/tmp`; `fp` also navigates and lists. |
| Nu's `dv`, `dn` | Pick Git revisions and paste a Diffview or diff-pager command onto the prompt. |
| `git-diffview`, `git-diffnav` | Run the revision helpers directly; `-p` prints a runnable Nu command. |
| `re`, `rerun-on-enter` | Run a command again after Enter; `q` quits. |
| `dotfiles-doctor` | Check Windows Terminal version & configured fonts via DirectWrite (`--fonts`), plus CLI dependencies (`--tools`, `--json`, `--warn-only`, `--quiet-ok`). |
| Nu's `exec-nu` | Restart Nushell with refreshed Machine and User `Path` from the Windows registry. |

In Nu, `cl --query NAME` and `cf --no-ignore --no-hidden` customize directory
and `cf` pickers; PowerShell uses `-Query`, `-MaxDepth`, `-NoIgnore`, and
`-NoHidden`. `vc` runs directly via `vc.cmd` / `vc.py` in Nu, `pwsh`, and
Windows PowerShell with `-d`/`--max-depth`, `--no-hidden`, `--no-ignore`, and
`--respect-ignore`, using the configured `EDITOR` (or `VISUAL`).
File previews use bat when available, with a bounded plain-text fallback.

The listing preview uses eza and Python 3. The new standalone wrappers and Nu's
`l` prefer the Windows `py` launcher, avoiding the Microsoft Store `python` alias.
In a terminal, `l` arranges entries down columns, accounting for wrapped names,
Unicode, colors, and links. An overflow notice reports the exact number of
skipped entries and points to `ls-full` / `lsf`. Files and directories share one
modification-time order. Pipes, redirection, and `l --no-pager` receive every
entry. Paths and eza options are accepted by all three commands. Nu falls back
to eza or its built-in listing when the Python helper is unavailable.

Project search defaults to depth 3 and skips hidden/ignored directories.
`find-project --depth 5 QUERY` searches deeper. Set `FIND_PROJECT_ROOTS` to a
semicolon-separated list of absolute Windows paths to choose other roots.

Diffview requires Neovim's Diffview plugin. `dv -w` selects uncommitted changes;
`dv -3 BASE TARGET` uses the merge-base comparison. Revision names resolve to
commit IDs before becoming editor commands. `dn` uses diffnav when installed,
otherwise less; `GIT_DIFFNAV_PAGER` overrides the pager executable.

`exec-nu` runs `powershell.exe -NoProfile` to read and expand the current
Windows registry Machine and User `Path` values before starting a new `nu`
process, because Windows child processes otherwise inherit the parent shell's
stale `Path`. Since Windows lacks POSIX `exec(2)`, Nushell's `exec` waits for
the child shell and exits with its status, so repeating `exec-nu` nests wrapper
processes. Session-only `Path` additions are reset, and other environment
variables are not refreshed.

Python 3 is required for the shared pickers and listing presets. fd/fzf support
the pickers, eza/less support listings, and Just supports recipes. Startup remains
valid when optional tools are absent. The profiles prefer installed native
WinGet zoxide/Just packages to obsolete mise shims, changing only process PATH.
Generated `mise.nu`, `zoxide.nu`, and `carapace.nu` remain machine-local.

The `.cmd` entry points make helpers available in both shells. They call Python
or `nu --no-config-file` and require no Bash or WSL. In noninteractive Nu,
command-editing wrappers print the command instead of editing a prompt.

```powershell
python -X utf8 -m unittest tests.test_windows_helpers tests.test_dotfiles_doctor -q
```

## Dependencies

Package IDs are for `winget install --id <ID> --exact`. A missing recommended
or optional tool disables only the related integration.

| Tier | Tool | Preferred winget ID | Used by | Smoke test |
| --- | --- | --- | --- | --- |
| Required | chezmoi | `twpayne.chezmoi` | deployment | `chezmoi doctor` |
| Required | Git | `Git.Git` | shell helpers, prompt | `git --version` |
| Required | Nushell | `Nushell.Nushell` | primary shell | `nu -c "version"` |
| Required | Zellij | `Zellij.Zellij` | terminal workspace | `zellij --version` |
| Required | fzf | `junegunn.fzf` | interactive pickers | `fzf --version` |
| Required | Starship | `Starship.Starship` | prompt | `starship --version` |
| Required | Python 3 | `Python.Python.3.12` | shared pickers, listings, Herdr helpers | `py -3 --version` |
| Recommended | mise | `jdx.mise` | runtime versions | `mise doctor` |
| Recommended | Atuin | `Atuinsh.Atuin` | shell history | `atuin --version` |
| Recommended | eza | `eza-community.eza` | listings | `eza --version` |
| Recommended | Just | `Casey.Just` | recipe helpers | `just --version` |
| Recommended | fd | `sharkdp.fd` | file pickers | `fd --version` |
| Recommended | ripgrep | `BurntSushi.ripgrep.MSVC` | search | `rg --version` |
| Recommended | Fastfetch | `Fastfetch-cli.Fastfetch` | interactive banner | `fastfetch --version` |
| Recommended | lazygit | `JesseDuffield.lazygit` | Git UI | `lazygit --version` |
| Recommended | Neovim | `Neovim.Neovim` | default `EDITOR` (`modify_dot_gitconfig`, `config.nu`) | `nvim --version` |
| Optional | Delta | `dandavison.delta` | enhanced Git pager | `delta --version` |
| Optional | bat | `sharkdp.bat` | highlighted previews | `bat --version` |
| Optional | GitHub CLI | `GitHub.cli` | GitHub helpers | `gh --version` |
| Optional | Carapace | `rsteube.Carapace` | enhanced completion | `carapace --version` |
| Optional | Yazi | `sxyazi.yazi` | file manager | `yazi --version` |
| Optional | zoxide | `ajeetdsouza.zoxide` | directory jumping | `zoxide --version` |
| Optional | herdr-core (`hc`) | `irm https://releases.herdr.dev/core/install.ps1 \| iex` | terminal runtime (replaces legacy `herdr`) | `herdr-core --version` |
| Optional | PSFzf | PowerShell Gallery | PowerShell fuzzy bindings | `Get-Module -ListAvailable PSFzf` |
| Optional | oh-my-posh | `JanDeDobbeleer.OhMyPosh` | alternate PowerShell prompt | `oh-my-posh version` |

The repository does not install packages or fonts during apply. Install only the
features you want, then use exact-target applies (or follow
[docs/installation.md](docs/installation.md) for initial machine bootstrap and
Windows Terminal font sources). Zellij's two pinned WebAssembly
plugins are the exception: chezmoi downloads them from their versioned release
URLs when the Zellij config directory is applied.

`.chezmoiscripts/run_onchange_after_check-wt-fonts.ps1.tmpl` runs on initial
full apply and whenever Windows Terminal `settings.json` changes, warning
(without failing apply) if any configured font family such as `Flog Symbols` is
not installed. Run `dotfiles-doctor --fonts` anytime to re-check manually.

The retained Claude Zellij layouts treat the `claude` command as optional. If
Claude Code is absent, each Claude pane opens Nushell without emitting a
command-not-found error.
