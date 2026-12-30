# Shared directory history (Windows)

`dir-history` (`dot_local/bin/dir_history.py` + `dot_local/bin/dir-history.cmd`)
owns directory history for Nushell and PowerShell (7 and Windows PowerShell 5.1).
It is a Python 3 command using the standard `sqlite3` module. Shell adapters
record visits and perform navigation (`cl` / `cd`) in the calling shell.

## Commands

| Command | Behavior |
| --- | --- |
| `ch` | Pick a visited directory with fzf (silently auto-pruning missing local entries once per local day), then navigate with `cl` (`cd` + directory listing). |
| `ch --forget`, `chf` | Pick one or more paths to remove from history only. |
| `ch --delete`, `chd` | Pick directories, confirm, then move them to the Windows Recycle Bin. |
| `ch --prune`, `chp` | Remove missing directories from history (including UNC paths). |
| `vh` | View history (newest first). |

The shared command also exposes:

```powershell
dir-history record -- "$PWD"
dir-history pick --json
dir-history pick --null
dir-history list --json
dir-history list --null
dir-history forget -- "C:\absolute\path"
dir-history prune
dir-history migrate
```

Paths passed to `record` and `forget` must be absolute and contain no NUL bytes.
Recording requires an existing directory. Separators and trailing slashes are
normalized without resolving symlinks (`os.path.normpath`). Matching uses NTFS
case-insensitive primary keys (`COLLATE NOCASE`) and updates stored casing on
revisit.

## Recording, storage, and auto-prune

The database lives at:

```text
${XDG_STATE_HOME:-%USERPROFILE%\.local\state}\dir-history\history.sqlite3
```

A relative `XDG_STATE_HOME` is ignored. History holds at most 5,000 unique paths
ordered by a monotonic database counter (`visit_order`) computed under the write
lock.

- **SQLite WAL**: Readers see committed history while writers hold locks. Lock
  waits are bounded to 500 ms per operation, with transient startup retries.
- **Hot-path performance**: `record`, `list`, and plain `pick` skip `argparse`
  and import only standard modules they need. Connections use
  `synchronous=NORMAL`; `record` and plain `pick` keep the WAL on close (Python
  3.12+) so frequent `cd` hooks avoid checkpoint fsync overhead.
- **Async shell recording**:
  - Nushell spawns a background job (`job spawn --auto-kill`) in its `PWD` hook
    and preserves `$env.LAST_EXIT_CODE`.
  - PowerShell launches `dir_history.py record -- <path>` detached with
    `CreateNoWindow = $true` in interactive console sessions. Non-interactive
    sessions (and when `DIR_HISTORY_SYNC_RECORD` is set) record synchronously.
- **Daily silent auto-prune**: Normal `ch` (`dir-history pick`) checks
  `last_prune_date` (`YYYY-MM-DD`, local time) in the `metadata` table. On the
  first `ch` of the day it silently deletes missing entries (`ENOENT`, `ENOTDIR`,
  or non-directory) whose `visit_order` has not changed since scanning, and
  updates `last_prune_date`. If the database is temporarily write-locked,
  auto-prune skips quietly and retries on the next `ch`.
- **UNC paths**: Auto-prune skips UNC paths (`\\server\share\...`) so offline
  network shares do not stall `ch`. Manual `chp` (`dir-history prune`) checks
  UNC paths too and updates `last_prune_date`.

## Windows picker and Recycle Bin behavior

- `dir_history.py` keeps `stderr` attached to the console so Windows `fzf` honors
  `--height=60%` instead of falling back to fullscreen.
- A temporary `SIGINT` handler handles Windows Ctrl-C (`0xC000013A` / exit 130)
  cleanly without `"Operation interrupted"` noise in Nushell.
- `chd` moves directories to the Recycle Bin via Win32 `SHFileOperationW`
  (`FO_DELETE`, `FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI`)
  after interactive confirmation outside any database transaction.
- Drive roots, `%USERPROFILE%` / `HOME`, the current directory, and ancestors of
  the current directory are protected (cross-drive safe). Failed trash
  operations remain in history.

## Migration from `dirlog.json`

On first initialization, `dir-history` imports
`%USERPROFILE%\.local\share\nu\dirlog.json` inside the schema-creation
transaction (UTF-8 with optional BOM). It preserves newest-first order,
deduplicates case-insensitively, skips invalid entries, and keeps up to 5,000
entries. The original `dirlog.json` file is left byte-for-byte unchanged as a
backup, and migration never re-runs after initialization.

Malformed JSON, unreadable files, damaged databases, and unknown schema versions
fail with exit code 2 without modifying the files.

After deploying with `chezmoi`:

```powershell
& "$env:USERPROFILE\.local\bin\dir-history.cmd" migrate
```

## Verification

```powershell
python -B -m unittest discover -s tests -p test_dir_history.py -v
python -B -m unittest discover -s tests -p test_windows_helpers.py -v
```
