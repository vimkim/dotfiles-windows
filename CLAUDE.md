# Windows Chezmoi Dotfiles

Edit chezmoi sources in the checkout selected by `dot_codex/AGENTS.md`, not
their deployed copies under `%USERPROFILE%`. Preserve unrelated source changes
and intentional target drift.

## Workflow

1. Inspect the branch, worktrees, and status; follow the Git workflow in
   `dot_codex/AGENTS.md`. Use the absolute task checkout with every chezmoi command.
2. Map each affected source to one absolute deployed file path. Before editing,
   inspect both files and run `chezmoi --source <absolute-task-checkout> diff --
   <absolute-target>`. Preserve intentional target changes in the source.
   For a new target, verify it is absent or preserve its existing contents before
   adding the source; chezmoi reports unmanaged targets as `not managed`.
3. Edit only the sources. Run focused application validation, review each target
   diff, and commit the task changes. When integrating into `main` on this
   `vimkim`-owned repository, proceed automatically without requesting approval
   per `dot_codex/AGENTS.md` (stopping to ask only if uncertain about a
   conflict, unexpected target drift, or failure); otherwise request local merge
   approval.
4. After every authorized merge, apply every affected managed file from the
   merged source checkout: `chezmoi --source <absolute-merged-checkout> apply --
   <absolute-target>`, separately for each file. Authorized integration into
   `main` (or merge approval) authorizes this deployment. An explicit deployment
   request also authorizes exact-target apply from the task checkout; report
   which checkout was used.
5. Run the affected application's validation again and verify each target with
   `chezmoi --source <absolute-applied-checkout> diff -- <absolute-target>`.
   Inspect `chezmoi --source <absolute-applied-checkout> status`; resolve or report
   remaining differences while preserving unrelated drift.
6. Complete Git cleanup as specified in `dot_codex/AGENTS.md`. Report the checkout,
   branch, commit, checks, applied targets, and any remaining dirt or blockers.
   Completion requires all affected targets applied and verified, plus task cleanup.

Use one absolute file target per command. Never run `chezmoi apply --force`, a
broad apply, or an apply with directory/glob targets. Repository synchronization
requires an explicit request and does not authorize a broad apply. Authorized
integration into `main` (including pre-authorized integration on `vimkim`-owned
GitHub repositories) also authorizes pushing `main` to its configured remote and
applying the affected managed targets, as specified in the global Git workflow.
Pushes to other branches require a separate explicit request.

If the configured diff command or pager is unavailable, use
`chezmoi --source <absolute-task-checkout> --use-builtin-diff --no-pager diff --
<absolute-target>` for review and verification (and `--use-builtin-diff
--no-pager` with `chezmoi apply --verbose`). Do not depend on POSIX `cat`.

## Fresh Windows bootstrap

When asked to install this repository on a fresh Windows PC (or migrate a PC
that previously cloned the Linux `vimkim/dotfiles` repo), read
`docs/installation.md` first and check these blockers up front before installing
or applying:

1. **Smart App Control**: Check
   `HKLM:\SYSTEM\CurrentControlSet\Control\CI\Policy\VerifiedAndReputablePolicyState`.
   If it is `1`, Windows blocks unsigned CLIs (`chezmoi.exe`, `nu.exe`, etc.);
   stop and ask the user to turn Smart App Control off via Windows Security
   (`windowsdefender://appbrowser`)—never attempt to bypass Windows security
   controls.
2. **PowerShell ExecutionPolicy**: Default Windows PowerShell 5.1 `Restricted`
   policy blocks `Microsoft.PowerShell_profile.ps1` and
   `.chezmoiscripts/run_onchange_after_check-wt-fonts.ps1.tmpl`. Set
   `Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned -Force`.
3. **Existing `%USERPROFILE%\.local\share\chezmoi`**: Inspect `git remote -v`.
   If it points to `vimkim/dotfiles` (Linux) or has an existing
   `chezmoistate.boltdb`, ask before replacing and back up the old clone,
   `chezmoistate.boltdb`, and machine-local configs (`~/.ssh/config`, WT
   `settings.json`) first. After migrating from Linux dotfiles, remove any
   stale `/home/...` paths preserved in `~/.claude/settings.json` or
   `~/.codex/config.toml` by `modify_*` templates.
4. **Scope & approval**: Confirm package tier (Required / Recommended / Optional
   / `Neovim.Neovim`), whether to install downloadable Windows Terminal fonts,
   and whether to apply agent `modify_*` configs (`agy`, `codex`, `claude`). The
   single-file apply restriction governs day-to-day edits; an explicitly approved
   fresh bootstrap or migration may perform an initial full apply after
   reviewing pre-existing target diffs and creating backups. Running
   `chezmoi init` renders `.chezmoi.toml.tmpl` (`pager = ""` and
   `[diff] pager = ""`) so Windows does not depend on POSIX `cat`.
5. **Post-WinGet `PATH`**: Refresh `$env:Path` from the Machine and User
   registry values in subsequent commands so newly installed tools (`git`,
   `python`, `nu`, `chezmoi`, etc.) resolve immediately. Watch for UAC prompts
   on installers such as `Git.Git`, `Neovim.Neovim`, and `Nushell.Nushell`.

## Guidance sources

- Keep root `CLAUDE.md` identical to this file; both are repository-only guidance.
- Global guidance lives in `dot_codex/AGENTS.md`. Its targets are
  `%USERPROFILE%\.codex\AGENTS.md`, `%USERPROFILE%\.claude\CLAUDE.md`, and
  `%USERPROFILE%\.gemini\AGENTS.md`; validate and apply each separately.
  `dot_claude/CLAUDE.md.tmpl` and `dot_gemini/AGENTS.md.tmpl` include that
  source, so edit only `dot_codex/AGENTS.md` for global guidance.
- Nushell guidance lives in `AppData/Roaming/nushell/AGENTS.md` and deploys to
  `%APPDATA%\nushell\AGENTS.md`. Its sibling `CLAUDE.md.tmpl` includes it;
  validate and apply `%APPDATA%\nushell\CLAUDE.md` separately too.
- Keep root guidance, `README.md`, `docs/`, and tests out of the deployed home.

## Windows compatibility

Use native Windows paths, tools, and credentials. Do not import Linux absolute
paths, Linuxbrew commands, POSIX-only helpers, or Linux credential helpers.
Guard optional commands so their absence cannot prevent Nushell or PowerShell
from starting. Follow the local Nushell guidance for parser-time imports.

For Markdown instruction changes, validate template rendering, shared copies,
and managed/ignored paths. For shell changes, validate the source and deployed
startup behavior with the actual application.

## Context

- For fresh Windows installation, migration, font sources, and troubleshooting,
  read `docs/installation.md`.
- Before codebase exploration, read `docs/agents/domain.md`.
- For specs, tickets, or triage, use GitHub Issues in `vimkim/dotfiles-windows`;
  first read `docs/agents/issue-tracker.md`.
- When assigning triage roles, read `docs/agents/triage-labels.md`.
- Linux sibling repository: `vimkim/dotfiles`
  (`https://github.com/vimkim/dotfiles`; often cloned locally at
  `%USERPROFILE%\.local\share\dotfiles-linux`). When changing cross-platform
  preferences (fonts, WezTerm, Nushell, shared agent rules/settings), check
  whether `vimkim/dotfiles` should stay aligned while keeping OS-native
  implementations separate; never apply Linux dotfiles on Windows.
