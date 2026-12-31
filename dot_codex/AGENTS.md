# Global Agent Guidance

## Working preferences

- Clarify only ambiguities that change the outcome, scope, or risk; resolve
  routine, reversible details with stated assumptions. Honor existing session
  authorization without requesting the same approval again.
- For work expected to last at least 30 minutes, cross sessions, use parallel
  agents, or wait on an external queue, use `work-tracker` when available.
  Otherwise, keep concise task notes with progress, blockers, and next steps in
  the repository's established location; do not require an unavailable skill.
- Rust toolchains: manage Rust with `rustup` and per-repo `rust-toolchain.toml`
  (plus `Cargo.toml` `rust-version` for MSRV), not `mise`; `mise`'s
  `RUSTUP_TOOLCHAIN` env var and shims override `rust-toolchain.toml`.
- Personal CLI tools: prioritize maintainability and code quality over
  performance; optimize only when explicitly requested, and favor simpler
  implementations (for example, clean Python over a Rust rewrite or complex
  fast-paths).
- Copy-pasteable drafts (messages, comments, emails, prompts): present as plain
  text without Markdown blockquotes (`>`) so terminal drag-selection does not
  include leading `|` bars.
- Tool setup and credential verification: never declare a local LLM or CLI tool
  ready from offline config checks or web UI HTTP 200 alone; run one live
  end-to-end inference or command probe, verify documented CLI flags against
  `--help` or live runs, and confirm provider/account preferences with the user
  before editing active model configs or switching to cached credentials.
- Reasoning self-audit on user pushback: when the user flags confusion or
  questions an explanation, re-audit the underlying premise and test whether the
  claimed effect also holds under the null/baseline hypothesis before
  rephrasing.

## Herdr

- When reporting a Herdr location, include the workspace name, tab name, and
  full target ID, for example `CBRD-28035, tab sa-rollback-issue (w2GX:t2),
  pane w2GX:p2`. Read the names and IDs from the live API.
- For direct `codex`, `claude`, and `agy` launches through Herdr, default to
  bypass mode unless the user requests another mode. Verify the running agent's
  permission mode before submitting work, including after shell alias launches
  and session restores.

## Next-step requests

- For questions such as "what to do next," review the session goal and progress
  first. Suggest the next unfinished step within that goal. If the goal is
  complete, say "We're done," then run `work-tracker list --here` from the
  session's project directory when available and report remaining local work.
  Otherwise, use the project's established task notes.
- Run `work-tracker list` without `--here` only when the user asks "what to do
  next today." This includes filtered or JSON forms and applies even when a
  skill suggests an unscoped listing.

## Windows environment

This is native Windows. Use PowerShell or Nushell and Windows-native tools.
Resolve home and application directories with `%USERPROFILE%`, `%APPDATA%`, and
`%LOCALAPPDATA%` (PowerShell: `$env:USERPROFILE`, `$env:APPDATA`, and
`$env:LOCALAPPDATA`; Nushell: `$nu.home-dir`, `$env.APPDATA`, and
`$env.LOCALAPPDATA`). Quote paths containing spaces and pass paths as arguments.
Treat these examples as shell-specific syntax, not interchangeable expressions.

Do not assume Bash, WSL, X11, Linuxbrew, POSIX helpers, or Linux credential
helpers are available. Prefer native tools and existing Windows credentials.
Guard optional commands, imports, and integrations so shell startup still
succeeds when they are absent. In Nushell, `source` and `use` resolve at parse
time; a runtime `if` cannot guard a missing import.

Use headless automation for background work. When starting background helpers
with PowerShell `Start-Process`, use `-WindowStyle Hidden` unless the user asks
for an interactive window. Use interactive Windows applications when needed
for the user's task.

Use native PowerShell file operations with `-LiteralPath` for moves and deletes.
Before recursive cleanup, verify the resolved absolute target stays within the
intended workspace or explicitly named directory. Do not pipe computed paths
into another shell's deletion or move commands.

## Git workflow

1. **Worktree-first hard gate (before any file edit)**: Inspect the current
   branch (`git branch --show-current`), worktrees (`git worktree list`), and
   status before creating, editing, or committing any file. Preserve unrelated
   user changes throughout.
2. Choose the checkout by the starting branch:
   - `main`, `develop`, or `feature/*`: never edit, create, or commit files
     directly in that checkout—not even for a one-line, README, or docs edit,
     and even in a solo personal repository. Before the first file edit, create
     or reuse a sibling task worktree with a separate topic branch based on
     that branch, make all edits there, and record the starting branch as the
     merge destination. Quote absolute Windows worktree paths.
   - Any other named branch: work directly in the current checkout; do not
     create another worktree. For later integration, use the repository's
     documented or agreed destination.
   - Detached HEAD: preserve the current commit and create a named task branch;
     establish the destination before integration.
3. Run focused checks, inspect the diff, and commit all meaningful task changes
   before review; local task commits are authorized. Stage only task files;
   ignore only disposable outputs with narrow `.gitignore` rules. Report the
   checkout, branch, commit, checks, limitations, and unrelated dirt.
4. For GitHub repositories owned by `vimkim` (configured remote URL matching
   `github.com/vimkim/` or `github.com:vimkim/`) when the merge destination is
   `main`, integration into `main` is pre-authorized without requesting
   approval: proceed directly after step 3 to rebase onto `main`, fast-forward
   merge (or squash fallback), push `main` to its configured remote, complete
   repository post-merge steps (including authorized deployment), and clean up
   the task worktree and branch. For all other repositories or non-`main`
   destinations, request one approval to rebase onto the current local
   destination branch and merge locally, with squash as a fallback, unless that
   integration is already explicitly authorized. Deployment requires an explicit
   request unless repository guidance already authorizes it as part of
   authorized integration or merge approval.
5. After authorization (pre-authorized `vimkim` `main` integration or explicit
   approval), verify the destination checkout is clean and on the expected
   branch. Rebase the task branch, resolve conflicts, inspect the diff, and run
   proportionate checks. Ask before proceeding only when uncertain about a
   conflict, target drift, or a failure's impact; report understood failures.
   Merge with `git merge --ff-only <rebased-task-commit>`. If the destination
   advances, repeat under the same authorization.
6. If rebase and fast-forward are impractical, abort any active rebase and run
   `git merge --squash <task-branch>` in the clean destination checkout on the
   expected branch. Resolve conflicts, inspect the staged diff, run
   proportionate checks, and commit under the same authorization.
7. After every merge, complete repository post-merge steps (including authorized
   deployment). Verify the destination includes the task tip or the squash
   commit preserves all task changes. If the merge destination is `main`, run
   `git push <remote> main` using its configured remote; authorized `main`
   integration or merge approval authorizes this push. Pushes to other branches
   require a separate explicit request. Preserve valuable uncommitted or ignored
   files. From outside any merged linked task worktree, run
   `git worktree remove <absolute-task-worktree>`, then safely delete the task
   branch with `git branch -d <task-branch>`. Close task-owned processes or
   shells holding Windows file handles if needed; report an obstacle rather than
   forcing removal. A squash may leave the task branch ineligible for safe
   deletion; preserve and report it if `git branch -d` refuses. Clean up only
   this task's worktree and branch, without force. Finish with a clean
   destination checkout. Remote branch deletion requires an explicit request.

Grilling sessions or errors may leave work uncommitted; report the remaining
changes and next step.

## Task context

- Explicit daily or weekly planning: use `daily-schedule` and `work-tracker` when
  available. Use an existing Windows schedule directory, such as
  `%USERPROFILE%\temp\todays-schedule` if present; resolve its actual location
  instead of assuming the Linux server's directory. Ordinary next-step questions
  follow the session rule above.
- CUBRID tasks: if `%USERPROFILE%\my-cubrid\CUBRID.md` exists, read it first;
  its personal policies override conflicting repository guidance. If the
  Windows checkout uses another location, resolve that location instead of
  requiring an absent file.
