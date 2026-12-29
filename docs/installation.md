# Fresh Windows Installation & Troubleshooting Guide

This guide covers bootstrapping `vimkim/dotfiles-windows` on a fresh Windows PC
(or migrating a PC that previously cloned the Linux `vimkim/dotfiles` repo),
including real-world blockers and decisions verified during fresh setup.

## 1. Pre-flight checks

Run these checks before installing packages or running `chezmoi`.

### 1.1 Windows Smart App Control (SAC)

Fresh Windows 11 installations may enable **Smart App Control**, which blocks
unsigned CLI executables installed via WinGet—including `chezmoi.exe`, `nu.exe`,
`zellij.exe`, `starship.exe`, `fzf.exe`, `eza.exe`, and `lazygit.exe`—with:

```text
Program 'chezmoi.exe' failed to run: An Application Control policy has blocked this file
```

Check the current policy state:

```powershell
(Get-ItemProperty -Path 'HKLM:\SYSTEM\CurrentControlSet\Control\CI\Policy' -Name VerifiedAndReputablePolicyState).VerifiedAndReputablePolicyState
```

- `0`: Off (safe to proceed)
- `1`: On / Enforced (blocks unsigned dotfiles CLIs)
- `2`: Evaluation mode

If the value is `1`, turn it off manually via Windows Security (cannot be
disabled safely without interactive UAC):

1. Press `Win + R`, run `windowsdefender://appbrowser` (or open **Windows Security** → **App & browser control**).
2. Click **Smart App Control settings**.
3. Select **Off** and approve the UAC prompt.
4. Re-run the registry check above to confirm `0` (reboot if it remains `1`).

> Note: On older Windows 11 builds (pre-24H2 updates), turning Smart App Control
> off displays a warning that it cannot be re-enabled without reinstalling
> Windows.

### 1.2 PowerShell ExecutionPolicy

Windows PowerShell 5.1 defaults to `Restricted`, which blocks both:

- `Documents\WindowsPowerShell\Microsoft.PowerShell_profile.ps1`
- `.chezmoiscripts/run_onchange_after_check-wt-fonts.ps1.tmpl` during `chezmoi apply`

Enable local scripts for the current user (no administrator privileges required):

```powershell
Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned -Force
```

### 1.3 Existing Linux `vimkim/dotfiles` checkout

If `%USERPROFILE%\.local\share\chezmoi` already exists, verify which remote it
points to before initializing:

```powershell
git -C "$env:USERPROFILE\.local\share\chezmoi" remote -v
```

If it points to `https://github.com/vimkim/dotfiles.git` (the Linux repo) or if
`~/.gitconfig` contains Linux-only entries such as
`!/home/linuxbrew/.linuxbrew/bin/gh auth git-credential`, back up the old clone,
chezmoi state database, and any machine-local configs before replacing it:

```powershell
$stamp = Get-Date -Format 'yyyyMMdd'
if (Test-Path -LiteralPath "$env:USERPROFILE\.local\share\chezmoi") {
    Move-Item -LiteralPath "$env:USERPROFILE\.local\share\chezmoi" `
              -Destination "$env:USERPROFILE\.local\share\chezmoi.linux-backup-$stamp"
}
if (Test-Path -LiteralPath "$env:USERPROFILE\.config\chezmoi\chezmoistate.boltdb") {
    Move-Item -LiteralPath "$env:USERPROFILE\.config\chezmoi\chezmoistate.boltdb" `
              -Destination "$env:USERPROFILE\.config\chezmoi\chezmoistate.boltdb.linux-backup-$stamp"
}
if (Test-Path -LiteralPath "$env:USERPROFILE\.ssh\config") {
    Copy-Item -LiteralPath "$env:USERPROFILE\.ssh\config" `
              -Destination "$env:USERPROFILE\.ssh\config.backup-$stamp" -Force
}
```

## 2. Install dependencies

Install the required and recommended native Windows tools via WinGet. Confirm
with the user whether to install only Required, Required + Recommended (+
Neovim), or Optional tools as well.

```powershell
# Required
$required = @(
    'twpayne.chezmoi',
    'Git.Git',
    'Nushell.Nushell',
    'Zellij.Zellij',
    'junegunn.fzf',
    'Starship.Starship',
    'Python.Python.3.12'
)

# Recommended (plus Neovim, referenced by dot_gitconfig and config.nu)
$recommended = @(
    'jdx.mise',
    'Atuinsh.Atuin',
    'eza-community.eza',
    'Casey.Just',
    'sharkdp.fd',
    'BurntSushi.ripgrep.MSVC',
    'Fastfetch-cli.Fastfetch',
    'JesseDuffield.lazygit',
    'Neovim.Neovim'
)

foreach ($id in ($required + $recommended)) {
    winget install --id $id --exact --source winget `
        --accept-package-agreements --accept-source-agreements --disable-interactivity
}
```

Notes:

- **UAC prompts**: Installers such as `Git.Git`, `Neovim.Neovim`, and
  `Nushell.Nushell` still display Windows UAC prompts even with
  `--disable-interactivity`.
- **Microsoft Store `python.exe` stub**: Windows ships a stub at
  `%LOCALAPPDATA%\Microsoft\WindowsApps\python.exe`. Installing
  `Python.Python.3.12` provides the real `py` launcher and `python.exe` required
  by shared pickers, listings, `dotfiles-doctor`, and Herdr helpers.
- **Refresh `PATH` after WinGet**: Existing shells (and agent subprocesses) keep
  the pre-install `PATH`. Reload it from the Windows registry before running
  newly installed tools:

  ```powershell
  $env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' +
              [Environment]::GetEnvironmentVariable('Path', 'User')
  ```

  Inside Nushell, run `exec-nu` or restart the terminal.
- **Tools outside WinGet or with extra steps**:
  - `herdr-core` (`hc`): Preferred optional terminal runtime (replaces legacy `herdr` TUI on new Windows setups). Supports Windows x64 natively—installs `herdr-core.exe`, bundled Microsoft `conpty\conpty.dll`, and links `hc.exe` into `%LOCALAPPDATA%\Programs\herdr-core` (added to user `PATH`, no admin required; live updates via `hc update`):

    ```powershell
    powershell -ExecutionPolicy Bypass -c "irm https://releases.herdr.dev/core/install.ps1 | iex"
    ```

    Optional Herdr Desktop App bundle (automatically installs/manages `herdr-core`):

    ```powershell
    powershell -ExecutionPolicy Bypass -c "irm https://releases.herdr.dev/app/install.ps1 | iex"
    ```

    *(Note: Templates or quoted shell commands inside `herdr-core` may need `sh` on `PATH`, such as from Git for Windows. The repository retains legacy `AppData/Roaming/herdr/config.toml` and `dot_local/bin/herdr_*.py` helpers for classic `herdr` TUI compatibility.)*

  - `diffnav`: Optional diff pager used by `dn`; falls back to `less` when absent.
  - `mise` runtimes: `dot_config/mise/config.toml` declares `go`, `node`,
    `python`, and `rust = "latest"`. Run `mise install` manually when needed.
  - `zoxide`: Optional for daily shell use (`config.nu` guards it, and
    `tests/test_windows_helpers.py` skips `zoxide`-specific tests when absent).

## 3. Initialize and apply `dotfiles-windows`

### Initial bootstrap vs. day-to-day workflow

- **Day-to-day changes** must follow `README.md` and `AGENTS.md`: edit sources
  in a task worktree and apply one exact absolute target file at a time (never
  `chezmoi apply --force` or broad apply).
- **Initial bootstrap / approved migration** on a fresh PC:
  1. Initialize the source directory (`.chezmoi.toml.tmpl` writes
     `pager = ""` and `[diff] pager = ""` to `%USERPROFILE%\.config\chezmoi\chezmoi.toml`
     so Windows does not invoke POSIX `cat`):

     ```powershell
     chezmoi init https://github.com/vimkim/dotfiles-windows.git
     chezmoi status
     ```

  2. Review diffs on any pre-existing files—especially `~/.gitconfig`,
     `~/.ssh/config`, Windows Terminal `settings.json`, and agent configs—using
     `--use-builtin-diff --no-pager`:

     ```powershell
     chezmoi --use-builtin-diff --no-pager diff -- "$env:USERPROFILE\.gitconfig"
     chezmoi --use-builtin-diff --no-pager diff -- "$env:USERPROFILE\.ssh\config"
     chezmoi --use-builtin-diff --no-pager diff -- "$env:USERPROFILE\.gemini\antigravity-cli\settings.json"
     ```

  3. Confirm with the user before overwriting machine-local defaults, then apply:

     ```powershell
     chezmoi --use-builtin-diff --no-pager apply
     ```

     (Use `--force` only when explicitly approved during an initial migration
     after inspecting diffs and backing up pre-existing files, e.g., when
     replacing a prior Linux dotfiles apply with an empty `chezmoistate.boltdb`.)

### Items requiring user awareness

- **Agent `modify_*` templates**:
  - `dot_gemini/antigravity-cli/modify_private_settings.json` merges shared
    defaults (`altScreenMode`, `effort`, `model`, `statusLine`,
    `toolPermission: "always-proceed"`) while preserving machine-local keys
    (`trustedWorkspaces`, `gcp`, etc.).
  - `dot_codex/modify_config.toml` merges shared Codex settings
    (`approval_policy`, `model`, `sandbox_mode = "danger-full-access"`, etc.)
    while preserving local sections.
  - `dot_claude/modify_settings.json` merges shared Claude Code permissions and
    defaults while preserving local keys.
  - **Linux migration cleanup**: Because `modify_*` preserves existing local
    keys, migrating from the Linux `vimkim/dotfiles` repo can leave Linux-only
    entries in `~/.claude/settings.json` (such as `bash .../statusline.sh` or
    `/home/vimkim/gh`) and `~/.codex/config.toml` (`[projects."/home/vimkim/..."]`).
    Remove those stale Linux entries after applying.
- **Git credential helpers (`modify_dot_gitconfig`)**:
  - `modify_dot_gitconfig` preserves native Windows `helper = ...` entries under
    `[credential "https://github.com"]` and `[credential "https://gist.github.com"]`
    (such as those written by `gh auth setup-git`) while automatically stripping
    legacy Linux `/home/linuxbrew/` credential helpers, preventing persistent
    `MM .gitconfig` drift.
- **Private SSH hosts**: `dot_ssh/config` contains
  `Include ~/gh/my-remotes/ssh_config` (private repo `vimkim/my-remotes`). Clone
  it into `%USERPROFILE%\gh\my-remotes` when SSH host aliases are needed:

  ```powershell
  gh repo clone vimkim/my-remotes "$env:USERPROFILE\gh\my-remotes"
  ```

- **Shared agent skills (`%USERPROFILE%\.agents\skills`)**:
  `dot_gemini/config/skills.json.tmpl` points Antigravity CLI to
  `%USERPROFILE%\.agents\skills`. That directory is maintained outside
  `dotfiles-windows`; sync or populate your personal skills repo there if you
  want shared skills (`close-gate`, `track-work`, `my-readme-preference`, etc.)
  available on a fresh PC.

- **Zellij plugins**: Applying `AppData\Roaming\zellij\config` automatically
  downloads the two pinned `.wasm` plugins declared in `.chezmoiexternal.toml`
  (`zellij-vertical-tabs.wasm` and `zjstatus.wasm`), requiring network access.

## 4. Windows Terminal fonts

The repository does not install fonts during `chezmoi apply`; the
`run_onchange_after_check-wt-fonts.ps1.tmpl` hook warns about missing families
without failing apply.

Configured families in Windows Terminal `settings.json`:

| DirectWrite family name | Source | Notes |
| --- | --- | --- |
| `Maple Mono NF` | [subframe7536/maple-font](https://github.com/subframe7536/maple-font/releases) (`MapleMono-NF.zip`) | Primary monospace + Nerd Font icons |
| `Jetendard` | [kuskhan/jetendard](https://github.com/kuskhan/jetendard/releases) (`Jetendard-TTF.zip`) | JetBrainsMono NF + Pretendard Korean glyphs |
| `D2KodingLigature Nerd Font Propo` | [ryanoasis/nerd-fonts](https://github.com/ryanoasis/nerd-fonts/releases) (`D2Coding.zip`, v3.5+) | Nerd Fonts v3.5+ renamed `D2CodingLigature Nerd Font Propo` to `D2KodingLigature Nerd Font Propo` (with `K`). Older v3.4.0 installs use `D2CodingLigature Nerd Font Propo`. |
| `Flog Symbols` | [rbong/flog-symbols](https://github.com/rbong/flog-symbols/raw/main/FlogSymbols.ttf) | Required for lazygit detailed commit graph (`U+F5D0..U+F60D`); DirectWrite family name includes a space (`Flog Symbols`, not `FlogSymbols`) |

Per-user installation without admin rights copies `.ttf` files into
`%LOCALAPPDATA%\Microsoft\Windows\Fonts`, registers them under
`HKCU:\Software\Microsoft\Windows NT\CurrentVersion\Fonts`, and notifies Windows
(or install interactively via File Explorer → right-click → **Install**).
Restart Windows Terminal after installing fonts, then re-verify with:

```powershell
dotfiles-doctor --fonts
```

## 5. Verification

Run after installation (with a refreshed `PATH` that includes
`%USERPROFILE%\.local\bin`):

```powershell
chezmoi status
dotfiles-doctor
nu --login -c "version; exit"
pwsh -Command "exit"
powershell -Command "exit"
```

Repository unit tests (from `%USERPROFILE%\.local\share\chezmoi`):

```powershell
python -X utf8 -m unittest tests.test_agy_settings tests.test_herdr_helpers tests.test_herdr_move_workspace tests.test_herdr_tab_status tests.test_listing_preview tests.test_settings_modify_templates -q
python -X utf8 -m unittest tests.test_dotfiles_doctor tests.test_windows_helpers -q
```

## 6. Known issues & troubleshooting

| Symptom | Cause | Resolution |
| --- | --- | --- |
| `Program 'chezmoi.exe' / 'nu.exe' failed to run: An Application Control policy has blocked this file` | Windows Smart App Control is On (`VerifiedAndReputablePolicyState = 1`) | Turn off Smart App Control in Windows Security (`windowsdefender://appbrowser`). |
| `chezmoi: ... exec: "cat": executable file not found in %PATH%` | Legacy `chezmoi.toml` (or missing `chezmoi init`) defaulted `pager` to POSIX `cat` | Run `chezmoi init` to render `.chezmoi.toml.tmpl` (`pager = ""`), or pass `--use-builtin-diff --no-pager`. |
| `... cannot be loaded because running scripts is disabled on this system` | Default Windows PowerShell 5.1 `ExecutionPolicy` is `Restricted` | Run `Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned -Force`. |
| `dotfiles-doctor` reports missing `python` even though `where python` finds a path | Windows App Installer stub at `...\Microsoft\WindowsApps\python.exe` | Install `Python.Python.3.12` via WinGet and refresh `PATH`. |
| `dotfiles-doctor --fonts` warns `D2KodingLigature Nerd Font Propo` is missing after installing older Nerd Fonts | Nerd Fonts v3.4.0 used `D2CodingLigature`; v3.5+ renamed it to `D2KodingLigature` | Install `D2Coding.zip` from Nerd Fonts v3.5+ releases. |
| `Warning: nu::shell::shared_keybindings_name` on Nushell 0.118+ startup | Stale `~/.local/share/atuin/init.nu` defines two `name: atuin` bindings | Apply `dot_local/share/atuin/init.nu` (which uses distinct `atuin` and `atuin_up_arrow` names). |
| `nu --version` stays on an older version after `winget upgrade Nushell.Nushell` | WinGet upgraded Nushell in per-user scope (`%LOCALAPPDATA%\Programs\nu\bin`) while an older machine-scope install (`C:\Program Files\nu\bin`) stays earlier in `PATH` | Check `winget list --id Nushell.Nushell --exact` and remove the old version with `winget uninstall --id Nushell.Nushell --exact --version <old>`. |
| `git push` authentication on a fresh PC | GitHub credentials not configured yet | Run `gh auth login` (with `GitHub.cli`) and `gh auth setup-git` (`modify_dot_gitconfig` preserves Windows helpers without drift), or sign in via Git Credential Manager bundled with `Git.Git`. |
