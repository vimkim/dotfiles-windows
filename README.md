<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="./assets/readme/hero-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="./assets/readme/hero-light.svg">
    <img src="./assets/readme/hero-light.svg" width="100%" alt="vimkim/dotfiles-windows: Native Windows dotfiles managed by chezmoi">
  </picture>
</p>

<p align="center"><strong>English</strong> · <a href="./README.ko.md">한국어</a></p>

Windows-native dotfiles managed with [chezmoi](https://www.chezmoi.io/). The repository keeps paths, shell helpers, credentials, and terminal behavior native to Windows without requiring Bash or WSL, while treating the Linux sibling repo [vimkim/dotfiles](https://github.com/vimkim/dotfiles) as a design reference only.

## How it works

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="./assets/readme/how-it-works-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="./assets/readme/how-it-works-light.svg">
    <img src="./assets/readme/how-it-works-light.svg" width="100%" alt="Architecture of vimkim/dotfiles-windows showing chezmoi modify templates, ignore guards, Windows shell targets, .cmd/Python helpers, Herdr named-pipe integration, and dotfiles-doctor">
  </picture>
</p>

`.chezmoi.toml.tmpl` disables the POSIX `cat` pager so `chezmoi diff` and `chezmoi apply` work directly on Windows. `modify_dot_gitconfig` and the `modify_*settings.json` templates merge shared defaults while keeping machine-local helpers and keys intact, and `.chezmoiignore` excludes docs, tests, and Zellij runtime locks. Python and `.cmd` helpers run natively across Nushell and PowerShell, while `dotfiles-doctor` and the font-check hook verify DirectWrite fonts and installed CLI tools.

## Quickstart

See [docs/installation.md](docs/installation.md) for the full bootstrap and troubleshooting guide. On a new Windows PC:

```powershell
Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned -Force
chezmoi init https://github.com/vimkim/dotfiles-windows.git
dotfiles-doctor --tools
```

Pre-flight checks before initializing:

1. **Smart App Control**: confirm `HKLM:\SYSTEM\CurrentControlSet\Control\CI\Policy\VerifiedAndReputablePolicyState` is `0`; when `1`, Windows blocks unsigned CLIs such as `chezmoi.exe` and `nu.exe`.
2. **Existing Linux clone**: if `%USERPROFILE%\.local\share\chezmoi` already points to `vimkim/dotfiles`, back up that clone and `%USERPROFILE%\.config\chezmoi\chezmoistate.boltdb` first.
3. **Pager override**: if an older `chezmoi.toml` overrides `.chezmoi.toml.tmpl`, pass `--use-builtin-diff --no-pager` to `chezmoi diff` and `chezmoi apply --verbose`.

## Safe workflow and mappings

Always inspect and apply one exact file target rather than running `chezmoi apply --force`, a broad apply, or directory/glob targets. Preserve and report unrelated target drift:

```powershell
$sourceCheckout = (Get-Location).Path
chezmoi --source $sourceCheckout diff -- "$env:APPDATA\nushell\config.nu"
nu --no-config-file -c "nu-check .\AppData\Roaming\nushell\config.nu"
chezmoi --source $sourceCheckout apply -- "$env:APPDATA\nushell\config.nu"
nu --login -c "exit"
chezmoi --source $sourceCheckout diff -- "$env:APPDATA\nushell\config.nu"
```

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

## Agent guidance and Antigravity CLI

Windows guidance uses native paths, PowerShell/Nushell syntax, optional skills/tools, and hidden background helpers. Nushell imports must select an existing file or `null` at parse time. Root `AGENTS.md` and `CLAUDE.md` are repository-only instructions; `docs/agents/` holds repo domain and issue-tracker notes and is never deployed.

| Source | Target |
| --- | --- |
| `dot_codex/AGENTS.md` | `%USERPROFILE%\.codex\AGENTS.md` |
| `dot_claude/CLAUDE.md.tmpl` | `%USERPROFILE%\.claude\CLAUDE.md` |
| `dot_gemini/AGENTS.md.tmpl` | `%USERPROFILE%\.gemini\AGENTS.md` |
| `AppData/Roaming/nushell/AGENTS.md` | `%APPDATA%\nushell\AGENTS.md` |
| `AppData/Roaming/nushell/CLAUDE.md.tmpl` | `%APPDATA%\nushell\CLAUDE.md` |

Validate instruction changes by rendering each target with `chezmoi --source <checkout> cat -- <target>`, checking `chezmoi --source <checkout> managed --path-style absolute`, applying each file individually, and confirming its diff is empty. Start a new Codex session after updating global guidance. A custom `CODEX_HOME` replaces `%USERPROFILE%\.codex`.

Shared Antigravity CLI (`agy`) configuration:

| Source | Target | Purpose |
| --- | --- | --- |
| `dot_gemini/AGENTS.md.tmpl` | `%USERPROFILE%\.gemini\AGENTS.md` | Global agent guidance |
| `dot_gemini/antigravity-cli/modify_private_settings.json` | `%USERPROFILE%\.gemini\antigravity-cli\settings.json` | Merges shared defaults (`altScreenMode`, `effort`, `model`, `statusLine`, `toolPermission`) while preserving machine-local keys (`trustedWorkspaces`, `gcp`) |
| `dot_gemini/antigravity-cli/statusline.py`, `statusline.cmd` | `%USERPROFILE%\.gemini\antigravity-cli\statusline.*` | Native Python status line (model, cwd/branch/cached PR, context bar, quota countdown, active subagents/tasks) |
| `dot_gemini/config/rules/pstack-models.md` | `%USERPROFILE%\.gemini\config\rules\pstack-models.md` | Antigravity hybrid pstack model rules |
| `dot_gemini/config/skills.json.tmpl` | `%USERPROFILE%\.gemini\config\skills.json` | Shared `~/.agents/skills` entry |
| `dot_local/bin/ay.py`, `ay.cmd` | `%USERPROFILE%\.local\bin\ay.*` | `agy --dangerously-skip-permissions` wrapper (`--help`, `--version`, `--`) |

## Herdr and shell helpers

### Herdr integration

New Windows setups use **`herdr-core` (`hc`)** instead of legacy `herdr` TUI: install natively on Windows x64 with `powershell -ExecutionPolicy Bypass -c "irm https://releases.herdr.dev/core/install.ps1 | iex"` (no admin needed; installs into `%LOCALAPPDATA%\Programs\herdr-core`; update with `hc update`). `AppData/Roaming/herdr/config.toml` and `herdr_*.py` / `herdr.nu` remain for legacy `herdr` TUI sessions using Python stdlib over Windows named pipes (no Bash, WSL, or extra packages). Logs and journals live under `%LOCALAPPDATA%\herdr-tab-status\<socket-hash>`.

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

Inside a legacy Herdr Nushell pane:

```nu
herdr-tab-status preview
herdr-tab-status start
herdr-tab-status stop
herdr-attention list
herdr-location
herdr-label-agents
```

Stop a running reporter before applying changed helpers (`herdr_api.py`, `herdr_move_workspace.py`, `herdr_tab_status.py`, `herdr_attention.py`, `herdr_location.py`, `herdr_label_agents.py`, and their `.cmd` wrappers), then apply `herdr.nu`, `config.nu`, and `config.toml` individually.

### Shell helpers

The `.cmd` entry points in `dot_local/bin` call Python (preferring the `py` launcher to skip the Microsoft Store `python` alias) or `nu --no-config-file` directly. Paths travel as JSON or NUL-delimited records so spaces and Unicode survive selection.

| Command | Behavior |
| --- | --- |
| `c`, `cv`, `cl` | Pick an immediate child directory and list it; an explicit path navigates directly. |
| `ai [ARGS...]` | Launch Claude Code in bypass mode (`claude --dangerously-skip-permissions`). |
| `cx [ARGS...]` | Launch Codex in bypass mode (`codex --dangerously-bypass-approvals-and-sandbox`). |
| `cz QUERY`, `cxx QUERY` | Zoxide interactive picker, or recursive directory picker in the current tree. |
| `vc`, `vv` | Shared Python file picker (`vc.cmd`/`vc.py`) across Nu, `pwsh`, and `powershell`; includes hidden/gitignored files by default (`-d 1`). |
| `cf QUERY` | Recursively pick a file and enter its containing directory. |
| `l`, `sl`, `ls-one-page` | Detailed newest-first grid (hidden included) within 70% of terminal height. |
| `ls-full`, `lsf`, `ll`, `ezam` | Complete grid without limit (`ls-full`/`lsf`), or auto-paged detailed listing (`ll`/`ezam`). |
| `ls-by-name`, `ls-by-size`, `ls-by-time`, `ls-by-extension` | Sorted detailed listings (`-r` reverses; `--no-pager` prints directly). |
| `ls-tree`, `ls-dirs`, `ls-files` | Two-level tree, directory-only, and file-only presets. |
| `ji`, `n`, `jj`, `nn`, `jc`, `ni` | Pick a Just recipe and paste `just <recipe>` onto Nu's prompt (`ni` reads `./.just/justfile`). |
| `find-project`, Nu's `fp` | Pick a project under `~/gh`, `~/temp`, or `~/tmp` (`--depth`, `FIND_PROJECT_ROOTS`). |
| Nu's `dv`, `dn` | Pick Git revisions for Diffview (`-w`, `-3 BASE TARGET`) or diffnav/less (`GIT_DIFFNAV_PAGER`). |
| `re`, `rerun-on-enter` | Rerun a command on Enter; `q` quits. |
| `dotfiles-doctor` | Check Windows Terminal fonts via DirectWrite (`--fonts`) and CLI tools (`--tools`, `--json`, `--warn-only`, `--quiet-ok`). |
| Nu's `exec-nu` | Restart Nushell with refreshed Machine and User `Path` from the Windows registry. |

In Nu, `cl --query NAME` and `cf --no-ignore --no-hidden` tune pickers; PowerShell uses `-Query`, `-MaxDepth`, `-NoIgnore`, and `-NoHidden`. `vc` accepts `-d`/`--max-depth`, `--no-hidden`, `--no-ignore`, and `--respect-ignore`. Generated `mise.nu`, `zoxide.nu`, and `carapace.nu` stay machine-local.

## Dependencies

Package IDs are for `winget install --id <ID> --exact`. Missing recommended or optional tools disable only their own integration.

| Tier | Tool | Preferred winget ID | Used by | Smoke test |
| --- | --- | --- | --- | --- |
| Required | chezmoi | `twpayne.chezmoi` | deployment | `chezmoi doctor` |
| Required | Git | `Git.Git` | shell helpers, prompt | `git --version` |
| Required | Nushell | `Nushell.Nushell` | primary shell | `nu -c "version"` |
| Required | Zellij | `Zellij.Zellij` | terminal workspace | `zellij --version` |
| Required | fzf | `junegunn.fzf` | interactive pickers | `fzf --version` |
| Required | Starship | `Starship.Starship` | prompt | `starship --version` |
| Required | Python 3 | `Python.Python.3.12` | shared pickers, listings, Herdr helpers | `py -3 --version` |
| Recommended | mise | `jdx.mise` | runtime versions (Go, Node, Python; use `rustup` for Rust) | `mise doctor` |
| Recommended | Atuin | `Atuinsh.Atuin` | shell history | `atuin --version` |
| Recommended | eza | `eza-community.eza` | listings | `eza --version` |
| Recommended | Just | `Casey.Just` | recipe helpers | `just --version` |
| Recommended | fd | `sharkdp.fd` | file pickers | `fd --version` |
| Recommended | ripgrep | `BurntSushi.ripgrep.MSVC` | search | `rg --version` |
| Recommended | Fastfetch | `Fastfetch-cli.Fastfetch` | interactive banner | `fastfetch --version` |
| Recommended | lazygit | `JesseDuffield.lazygit` | Git UI | `lazygit --version` |
| Recommended | Neovim | `Neovim.Neovim` | default `EDITOR` | `nvim --version` |
| Optional | Delta | `dandavison.delta` | enhanced Git pager | `delta --version` |
| Optional | bat | `sharkdp.bat` | highlighted previews | `bat --version` |
| Optional | GitHub CLI | `GitHub.cli` | GitHub helpers | `gh --version` |
| Optional | Carapace | `rsteube.Carapace` | enhanced completion | `carapace --version` |
| Optional | Yazi | `sxyazi.yazi` | file manager | `yazi --version` |
| Optional | zoxide | `ajeetdsouza.zoxide` | directory jumping | `zoxide --version` |
| Optional | herdr-core (`hc`) | `irm https://releases.herdr.dev/core/install.ps1 \| iex` | terminal runtime (replaces legacy `herdr`) | `herdr-core --version` |
| Optional | PSFzf | PowerShell Gallery | PowerShell fuzzy bindings | `Get-Module -ListAvailable PSFzf` |
| Optional | oh-my-posh | `JanDeDobbeleer.OhMyPosh` | alternate PowerShell prompt | `oh-my-posh version` |

This repository does not install packages or fonts during apply, except Zellij's two pinned WebAssembly plugins downloaded when the Zellij config directory is applied. `.chezmoiscripts/run_onchange_after_check-wt-fonts.ps1.tmpl` warns (without failing apply) if any Windows Terminal font family is missing; rerun manually with `dotfiles-doctor --fonts`. Retained Claude Zellij layouts treat `claude` as optional.

## Development and license

Run the unit tests and Herdr config check in PowerShell:

```powershell
python -X utf8 -m unittest tests.test_herdr_tab_status tests.test_herdr_move_workspace tests.test_herdr_helpers tests.test_agy_settings tests.test_windows_helpers tests.test_dotfiles_doctor -q
$env:HERDR_CONFIG_PATH = "$PWD\AppData\Roaming\herdr\config.toml"
herdr config check
```

The `How it works` diagram is generated from `assets/readme/source/how-it-works.json` with Archify:

```powershell
node "$env:USERPROFILE\.agents\skills\archify\bin\archify.mjs" finalize architecture assets/readme/source/how-it-works.json "$env:TEMP\how-it-works.html" --repo-root . --quality showcase --json
Remove-Item -Force -ErrorAction SilentlyContinue assets/readme/how-it-works-light.svg, assets/readme/how-it-works-dark.svg
node "$env:USERPROFILE\.agents\skills\archify\bin\export-svg.mjs" "$env:TEMP\how-it-works.html" assets/readme/how-it-works-light.svg light
node "$env:USERPROFILE\.agents\skills\archify\bin\export-svg.mjs" "$env:TEMP\how-it-works.html" assets/readme/how-it-works-dark.svg dark
```

This repository has no `LICENSE` file; all rights remain with the repository author.
