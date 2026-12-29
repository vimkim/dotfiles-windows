# Shared Windows profile. PowerShell 7 is primary; Windows PowerShell loads this
# file from its small compatibility profile.
# Keep this file pure 7-bit ASCII and compatible with PowerShell 5.1+.

$env:EDITOR = if (Get-Command nvim -ErrorAction SilentlyContinue) { 'nvim' } else { 'notepad.exe' }
$env:VISUAL = $env:EDITOR
$env:EZA_COLORS = 'da=35;'
$env:CMAKE_EXPORT_COMPILE_COMMANDS = 'ON'
if (Get-Command sccache -ErrorAction SilentlyContinue) {
    $env:RUSTC_WRAPPER = 'sccache'
}

function Get-UserHome {
    if ($env:HOME) { return $env:HOME }
    if ($env:USERPROFILE) { return $env:USERPROFILE }
    return $HOME
}

function Add-ProcessPath {
    param([Parameter(Mandatory = $true)][string]$Path)

    if (-not (Test-Path -LiteralPath $Path)) { return }
    $normalized = $Path.TrimEnd('\', '/')
    $entries = @($env:Path -split ';' | Where-Object {
        $_ -and ($_.TrimEnd('\', '/') -ine $normalized)
    })
    $env:Path = (@($Path) + $entries) -join ';'
}

$userHome = Get-UserHome
Add-ProcessPath (Join-Path $userHome '.local\bin')
Add-ProcessPath 'C:\msys64\mingw64\bin'
Add-ProcessPath (Join-Path $env:LOCALAPPDATA 'mise\shims')
$wingetPackages = Join-Path $env:LOCALAPPDATA 'Microsoft\WinGet\Packages'
Get-ChildItem -LiteralPath $wingetPackages -Directory -ErrorAction SilentlyContinue |
    Where-Object { $_.Name -match '^(ajeetdsouza\.zoxide_|Casey\.Just_|Atuinsh\.Atuin_)' } |
    ForEach-Object { Add-ProcessPath $_.FullName }

foreach ($name in @('gl', 'gcm', 'gp', 'gps', 'h', 'ii', 'ni', 'sl')) {
    Remove-Item -Path "Alias:$name" -Force -ErrorAction SilentlyContinue
}

function Read-Utf8Text {
    param([Parameter(Mandatory = $true)][string]$Path)
    $utf8 = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::ReadAllText($Path, $utf8)
}

function Write-Utf8Text {
    param(
        [Parameter(Mandatory = $true)][string]$Path,
        [Parameter(Mandatory = $true)][string]$Content
    )
    $parent = [IO.Path]::GetDirectoryName($Path)
    if ($parent -and -not (Test-Path -LiteralPath $parent)) {
        New-Item -ItemType Directory -Path $parent -Force | Out-Null
    }
    $utf8 = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($Path, $Content, $utf8)
}

function Invoke-WithUtf8Encoding {
    param([Parameter(Mandatory = $true)][scriptblock]$ScriptBlock)

    $utf8 = New-Object System.Text.UTF8Encoding($false)
    $prevOutput = $global:OutputEncoding
    $prevConsole = [Console]::OutputEncoding
    $global:OutputEncoding = $utf8
    [Console]::OutputEncoding = $utf8
    try {
        & $ScriptBlock
    } finally {
        $global:OutputEncoding = $prevOutput
        [Console]::OutputEncoding = $prevConsole
    }
}

function Invoke-ProfileFzf {
    param(
        [string[]]$InputLines = @(),
        [string[]]$Arguments = @()
    )

    if (-not (Get-Command fzf -ErrorAction SilentlyContinue)) {
        Write-Warning 'This picker requires fzf.'
        return @()
    }

    $raw = Invoke-WithUtf8Encoding {
        @($InputLines) | & fzf @Arguments
    }
    if ($LASTEXITCODE -ne 0 -or -not $raw) {
        return @()
    }

    $ansiPattern = ([string][char]27) + '\[[0-9;]*[A-Za-z]'
    $cleaned = @()
    foreach ($line in @($raw)) {
        $stripped = [regex]::Replace([string]$line, $ansiPattern, '').Trim()
        if ($stripped -ne '') {
            $cleaned += $stripped
        }
    }
    return $cleaned
}

function Find-HelperScript {
    param([Parameter(Mandatory = $true)][string]$Name)

    foreach ($entry in ($env:Path -split ';' | Where-Object { $_ })) {
        $candidate = Join-Path $entry $Name
        if (Test-Path -LiteralPath $candidate -PathType Leaf) {
            return $candidate
        }
    }
    $fallback = Join-Path (Join-Path (Get-UserHome) '.local\bin') $Name
    if (Test-Path -LiteralPath $fallback -PathType Leaf) {
        return $fallback
    }
    return $null
}

function Invoke-NuHelper {
    param(
        [Parameter(Mandatory = $true)][string]$Script,
        [string[]]$Arguments = @()
    )

    if (-not (Get-Command nu -ErrorAction SilentlyContinue)) {
        Write-Warning "$Script requires Nushell (nu)."
        return ''
    }
    $scriptPath = Find-HelperScript -Name $Script
    if (-not $scriptPath) {
        Write-Warning "Helper script not found: $Script"
        return ''
    }

    $output = Invoke-WithUtf8Encoding {
        & nu --no-config-file $scriptPath @Arguments
    }
    if ($LASTEXITCODE -ne 0) {
        return ''
    }
    if ($null -eq $output) { return '' }
    return ((@($output) -join "`n").Trim())
}

function Invoke-HelperPaste {
    param([string]$Command)

    if ([string]::IsNullOrWhiteSpace($Command)) { return }
    $isInteractive = ($Host.Name -eq 'ConsoleHost' -and -not [Console]::IsInputRedirected)
    if ($isInteractive -and ('Microsoft.PowerShell.PSConsoleReadLine' -as [type])) {
        try {
            [Microsoft.PowerShell.PSConsoleReadLine]::AddToHistory($Command)
        } catch {
            Write-Verbose "PSReadLine history skipped: $($_.Exception.Message)"
        }
    }
    Write-Output $Command
}

###############################################################################
# Interactive tools (PSReadLine, PSFzf, Atuin, Carapace, Prompt, Zoxide)
###############################################################################

if (Get-Module -ListAvailable -Name PSReadLine) {
    try {
        Import-Module PSReadLine -ErrorAction Stop
        Set-PSReadLineOption -EditMode Emacs
        Set-PSReadLineKeyHandler -Key Tab -Function MenuComplete
        Set-PSReadLineKeyHandler -Chord 'Ctrl+y' -ScriptBlock {
            [Microsoft.PowerShell.PSConsoleReadLine]::RevertLine()
            [Microsoft.PowerShell.PSConsoleReadLine]::Insert('y')
            [Microsoft.PowerShell.PSConsoleReadLine]::AcceptLine()
        }
    } catch {
        Write-Verbose "PSReadLine initialization skipped: $($_.Exception.Message)"
    }
}

if (Get-Module -ListAvailable -Name PSFzf) {
    try { Import-Module PSFzf -ErrorAction Stop } catch {
        Write-Verbose "PSFzf import skipped: $($_.Exception.Message)"
    }
}
if (Get-Command Set-PSFzfOption -ErrorAction SilentlyContinue) {
    Set-PSFzfOption -PSReadLineChordProvider 'ctrl+t' -PSReadLineChordReverseHistory 'ctrl+r'
}

if ($env:TERM -ne 'dumb' -and
    (Get-Command atuin -ErrorAction SilentlyContinue) -and
    (Get-Module -Name PSReadLine -ErrorAction SilentlyContinue)) {
    try {
        if (-not (Get-Module -Name Atuin -ErrorAction SilentlyContinue)) {
            $atuinInit = (& atuin init powershell 2>$null | Out-String)
            if ($LASTEXITCODE -eq 0 -and -not [string]::IsNullOrWhiteSpace($atuinInit)) {
                Invoke-Expression $atuinInit
            }
        } elseif (Get-Command Enable-AtuinSearchKeys -ErrorAction SilentlyContinue) {
            Enable-AtuinSearchKeys -CtrlR $true -UpArrow $true
        }
    } catch {
        Write-Verbose "Atuin initialization skipped: $($_.Exception.Message)"
    }
}

if ($PSVersionTable.PSVersion.Major -ge 6 -and
    $env:TERM -ne 'dumb' -and
    (Get-Command carapace -ErrorAction SilentlyContinue)) {
    try {
        if (-not $global:__carapace_initialized) {
            $carapaceInit = (& carapace _carapace powershell 2>$null | Out-String)
            if ($LASTEXITCODE -eq 0 -and -not [string]::IsNullOrWhiteSpace($carapaceInit)) {
                Invoke-Expression $carapaceInit
                $global:__carapace_initialized = $true
            }
        }
        if ($global:__carapace_initialized -and
            (Get-Module -Name PSReadLine -ErrorAction SilentlyContinue)) {
            Set-PSReadLineOption -Colors @{ Selection = ([char]27 + '[7m') }
        }
    } catch {
        Write-Verbose "Carapace initialization skipped: $($_.Exception.Message)"
    }
}

if ($env:TERM -ne 'dumb' -and (Get-Command starship -ErrorAction SilentlyContinue)) {
    try { Invoke-Expression (&starship init powershell) } catch {
        Write-Verbose "Starship initialization skipped: $($_.Exception.Message)"
    }
} elseif ($env:TERM -ne 'dumb' -and (Get-Command oh-my-posh -ErrorAction SilentlyContinue)) {
    try { (&oh-my-posh init pwsh | Out-String) | Invoke-Expression } catch {
        Write-Verbose "oh-my-posh initialization skipped: $($_.Exception.Message)"
    }
}

if (Get-Command zoxide -ErrorAction SilentlyContinue) {
    try {
        $hook = if ($PSVersionTable.PSVersion.Major -lt 6) { 'prompt' } else { 'pwd' }
        (&zoxide init --hook $hook powershell | Out-String) | Invoke-Expression
    } catch {
        Write-Verbose "zoxide initialization skipped: $($_.Exception.Message)"
    }
}

###############################################################################
# Directory History (shared with Nushell dirlog.json)
###############################################################################

function Get-DirHistoryFile {
    Join-Path (Get-UserHome) '.local\share\nu\dirlog.json'
}

function Initialize-DirHistory {
    $file = Get-DirHistoryFile
    if (-not (Test-Path -LiteralPath $file -PathType Leaf)) {
        Write-Utf8Text -Path $file -Content '[]'
    }
}

function Get-DirHistory {
    $file = Get-DirHistoryFile
    if (-not (Test-Path -LiteralPath $file -PathType Leaf)) { return @() }
    try {
        $text = Read-Utf8Text -Path $file
        if ([string]::IsNullOrWhiteSpace($text)) { return @() }
        $parsed = $text | ConvertFrom-Json
        $dirs = @()
        foreach ($entry in @($parsed)) {
            if ($entry -is [string] -and -not [string]::IsNullOrWhiteSpace($entry)) {
                $dirs += $entry
            }
        }
        return $dirs
    } catch {
        return @()
    }
}

function Save-DirHistory {
    param([string[]]$Dirs = @())

    $seen = @{}
    $kept = New-Object 'System.Collections.Generic.List[string]'
    foreach ($dir in @($Dirs)) {
        if (-not ($dir -is [string]) -or [string]::IsNullOrWhiteSpace($dir)) { continue }
        if (-not $seen.ContainsKey($dir)) {
            $seen[$dir] = $true
            $kept.Add($dir)
            if ($kept.Count -ge 150) { break }
        }
    }
    $json = ConvertTo-Json -InputObject @($kept.ToArray())
    Write-Utf8Text -Path (Get-DirHistoryFile) -Content $json
}

function Normalize-DirPath {
    param([Parameter(Mandatory = $true)][string]$Path)
    $full = [IO.Path]::GetFullPath($Path)
    $root = [IO.Path]::GetPathRoot($full)
    if ($full.Length -gt $root.Length) {
        return $full.TrimEnd('\', '/')
    }
    return $full
}

function Remove-DirHistoryEntries {
    param([string[]]$Paths = @())
    if (-not $Paths -or $Paths.Count -eq 0) { return }

    $doomed = @{}
    foreach ($p in @($Paths)) {
        if ([string]::IsNullOrWhiteSpace($p)) { continue }
        try {
            $doomed[(Normalize-DirPath -Path $p)] = $true
        } catch {
            $doomed[$p.Trim()] = $true
        }
    }

    $kept = @()
    foreach ($dir in @(Get-DirHistory)) {
        $norm = try { Normalize-DirPath -Path $dir } catch { $dir.Trim() }
        if (-not $doomed.ContainsKey($norm)) {
            $kept += $dir
        }
    }
    Save-DirHistory -Dirs $kept
}

function Select-DirHistory {
    param(
        [switch]$Multi,
        [string]$Header = 'Directory history (Enter=cd, Ctrl-C=cancel)'
    )

    $dirs = @(Get-DirHistory)
    if ($dirs.Count -eq 0) { return @() }

    $esc = [char]27
    $colored = @($dirs | ForEach-Object { "$esc[34m$_$esc[0m" })
    $fzfArgs = @('--height', '60%', '--reverse', '--ansi', '--header', $Header)
    if ($Multi) { $fzfArgs += '--multi' }

    return @(Invoke-ProfileFzf -InputLines $colored -Arguments $fzfArgs)
}

function Clear-StaleDirHistory {
    $before = @(Get-DirHistory)
    $kept = @($before | Where-Object { Test-Path -LiteralPath $_ -PathType Container })
    Save-DirHistory -Dirs $kept
    $removed = $before.Count - $kept.Count
    Write-Output "Pruned $removed stale path(s)."
}

function Remove-DirHistoryTargets {
    param([string[]]$Dirs = @())
    if (-not $Dirs -or $Dirs.Count -eq 0) { return }

    Write-Output 'Selected for trash:'
    foreach ($dir in $Dirs) {
        Write-Output "  $dir"
    }

    $answer = Read-Host "Trash $($Dirs.Count) selected path(s)? [y/N]"
    if ($null -eq $answer -or $answer.Trim().ToLowerInvariant() -ne 'y') {
        Write-Output 'Delete cancelled.'
        return
    }

    $cwdFull = Normalize-DirPath -Path (Get-Location).ProviderPath
    $homeFull = Normalize-DirPath -Path (Get-UserHome)
    $trashed = @()
    $forgotten = @()
    $skipped = @()

    Add-Type -AssemblyName Microsoft.VisualBasic -ErrorAction SilentlyContinue

    foreach ($dir in $Dirs) {
        if (-not (Test-Path -LiteralPath $dir -PathType Container)) {
            $forgotten += $dir
            continue
        }

        $full = Normalize-DirPath -Path $dir
        $driveRoot = Normalize-DirPath -Path ([IO.Path]::GetPathRoot($full))
        $fullPrefix = if ($full.EndsWith('\')) { $full } else { "$full\" }
        $containsCwd = ($cwdFull.Equals($full, [System.StringComparison]::OrdinalIgnoreCase)) -or
                       ($cwdFull.StartsWith($fullPrefix, [System.StringComparison]::OrdinalIgnoreCase))

        if ($full.Equals($homeFull, [System.StringComparison]::OrdinalIgnoreCase) -or
            $full.Equals($driveRoot, [System.StringComparison]::OrdinalIgnoreCase) -or
            $containsCwd) {
            Write-Output "Skipping protected/current path: $dir"
            $skipped += $dir
            continue
        }

        try {
            [Microsoft.VisualBasic.FileIO.FileSystem]::DeleteDirectory(
                $dir,
                [Microsoft.VisualBasic.FileIO.UIOption]::OnlyErrorDialogs,
                [Microsoft.VisualBasic.FileIO.RecycleOption]::SendToRecycleBin
            )
            $trashed += $dir
        } catch {
            Write-Output "Failed to trash: $dir"
            Write-Output $_.Exception.Message
            $skipped += $dir
        }
    }

    $toRemove = @($trashed) + @($forgotten)
    if ($toRemove.Count -gt 0) {
        Remove-DirHistoryEntries -Paths $toRemove
    }
    Write-Output "Trashed $($trashed.Count); forgot $($forgotten.Count) stale; skipped $($skipped.Count)."
}

function global:Record-DirHistory {
    $loc = Microsoft.PowerShell.Management\Get-Location
    if ($null -eq $loc -or $loc.Provider.Name -ne 'FileSystem') { return }
    $current = $loc.ProviderPath
    if ([string]::IsNullOrWhiteSpace($current)) { return }
    if ($current -ceq $global:__dir_history_last) { return }

    $global:__dir_history_last = $current
    Initialize-DirHistory
    $existing = @(Get-DirHistory)
    Save-DirHistory -Dirs (@($current) + $existing)
}

if (-not $global:__dir_history_hooked) {
    $global:__dir_history_hooked = $true
    if ($PSVersionTable.PSVersion.Major -ge 6) {
        $prevAction = $ExecutionContext.InvokeCommand.LocationChangedAction
        if ($null -ne $prevAction) {
            $ExecutionContext.InvokeCommand.LocationChangedAction = [scriptblock]::Create(
                $prevAction.ToString() + "`ntry { `$null = Record-DirHistory } catch { }"
            )
        } else {
            $ExecutionContext.InvokeCommand.LocationChangedAction = { try { $null = Record-DirHistory } catch { } }
        }
    } else {
        $global:__dir_history_prompt_old = $function:prompt
        function global:prompt {
            if ($null -ne $global:__dir_history_prompt_old) {
                & $global:__dir_history_prompt_old
            }
            try { $null = Record-DirHistory } catch { }
        }
    }
}

function view-dir-history {
    Get-DirHistory
}
Set-Alias -Name vh -Value view-dir-history

function cd-dir-history {
    param(
        [Alias('f')][switch]$Forget,
        [Alias('d')][switch]$Delete,
        [Alias('p')][switch]$Prune
    )

    Initialize-DirHistory
    $modeCount = @($Forget, $Delete, $Prune | Where-Object { $_ }).Count
    if ($modeCount -gt 1) {
        Write-Output 'Use only one of -Forget, -Delete, or -Prune.'
        return
    }
    if ($Prune) {
        Clear-StaleDirHistory
        return
    }

    $selected = @(if ($Forget) {
        Select-DirHistory -Multi -Header 'TAB=multi, Enter=forget selected'
    } elseif ($Delete) {
        Select-DirHistory -Multi -Header 'TAB=multi, Enter=trash selected'
    } else {
        Select-DirHistory
    })

    if ($selected.Count -eq 0) {
        Write-Output 'No directory selected.'
        return
    }
    if ($Forget) {
        Remove-DirHistoryEntries -Paths $selected
        return
    }
    if ($Delete) {
        Remove-DirHistoryTargets -Dirs $selected
        return
    }

    $dir = $selected[0]
    if (Test-Path -LiteralPath $dir -PathType Container) {
        Microsoft.PowerShell.Management\Set-Location -LiteralPath $dir
        Record-DirHistory
    } else {
        Remove-DirHistoryEntries -Paths @($dir)
        Write-Output "Removed missing path from history: $dir"
    }
}
Set-Alias -Name ch -Value cd-dir-history
function chf { cd-dir-history -Forget }
function chd { cd-dir-history -Delete }
function chp { cd-dir-history -Prune }

###############################################################################
# Directory Bookmarks (shared with Nushell .bookmarks.nuon)
###############################################################################

function Get-BookmarkFile {
    Join-Path (Get-UserHome) '.bookmarks.nuon'
}

function Get-Bookmarks {
    $file = Get-BookmarkFile
    if (-not (Test-Path -LiteralPath $file -PathType Leaf)) { return @() }
    $text = Read-Utf8Text -Path $file
    if ([string]::IsNullOrWhiteSpace($text)) { return @() }

    $parsed = $null
    try {
        $parsed = $text | ConvertFrom-Json
    } catch {
        if (Get-Command nu -ErrorAction SilentlyContinue) {
            $prevBm = $env:__BM_FILE
            $env:__BM_FILE = $file
            try {
                $json = Invoke-WithUtf8Encoding {
                    & nu --no-config-file -c 'open $env.__BM_FILE | to json'
                }
                if ($LASTEXITCODE -eq 0 -and $json) {
                    $parsed = (@($json) -join "`n") | ConvertFrom-Json
                }
            } finally {
                if ($null -eq $prevBm) {
                    Remove-Item Env:__BM_FILE -ErrorAction SilentlyContinue
                } else {
                    $env:__BM_FILE = $prevBm
                }
            }
        }
    }

    if ($null -eq $parsed) { return @() }
    $items = @()
    foreach ($row in @($parsed)) {
        if ($null -ne $row -and $row.path) {
            $items += [PSCustomObject]@{
                name = [string]$row.name
                path = [string]$row.path
            }
        }
    }
    return $items
}

function Save-Bookmarks {
    param([object[]]$Bookmarks = @())

    $normalized = @()
    foreach ($bm in @($Bookmarks)) {
        if ($null -ne $bm -and $bm.path) {
            $normalized += [PSCustomObject]@{
                name = [string]$bm.name
                path = [string]$bm.path
            }
        }
    }
    $json = ConvertTo-Json -InputObject @($normalized)
    Write-Utf8Text -Path (Get-BookmarkFile) -Content $json
}

function Format-BookmarkLines {
    param([object[]]$Bookmarks = @())

    $maxLen = 0
    foreach ($b in $Bookmarks) {
        $len = ([string]$b.name).Length
        if ($len -gt $maxLen) { $maxLen = $len }
    }
    $lines = @()
    foreach ($b in $Bookmarks) {
        $lines += (([string]$b.name).PadRight($maxLen) + '  ' + [string]$b.path)
    }
    return $lines
}

function Parse-BookmarkLine {
    param([Parameter(Mandatory = $true)][string]$Line)
    $parts = $Line.Trim() -split '\s{2,}', 2
    if ($parts.Count -ge 2) { return $parts[1].Trim() }
    return ''
}

function Invoke-BookmarkAdd {
    param([string]$Name)

    $dir = (Get-Location).ProviderPath
    $label = if (-not [string]::IsNullOrWhiteSpace($Name)) { $Name } else { [IO.Path]::GetFileName($dir.TrimEnd('\', '/')) }
    if ([string]::IsNullOrWhiteSpace($label)) { $label = $dir }

    $bookmarks = @(Get-Bookmarks)
    foreach ($b in $bookmarks) {
        if ($b.path.Equals($dir, [System.StringComparison]::OrdinalIgnoreCase)) {
            Write-Output "Already bookmarked: $dir"
            return
        }
    }

    $bookmarks += [PSCustomObject]@{ name = $label; path = $dir }
    Save-Bookmarks -Bookmarks $bookmarks
    Write-Output "Bookmarked: $label -> $dir"
}

function Invoke-BookmarkDelete {
    $bookmarks = @(Get-Bookmarks)
    if ($bookmarks.Count -eq 0) {
        Write-Output 'No bookmarks.'
        return
    }

    $lines = @(Format-BookmarkLines -Bookmarks $bookmarks)
    $selected = @(Invoke-ProfileFzf -InputLines $lines -Arguments @(
        '--height', '60%', '--reverse', '--multi',
        '--header', 'Select bookmark(s) to delete (TAB to multi-select)'
    ))
    if ($selected.Count -eq 0) { return }

    $toDel = @{}
    foreach ($line in $selected) {
        $path = Parse-BookmarkLine -Line $line
        if ($path) { $toDel[$path] = $true }
    }

    $remaining = @($bookmarks | Where-Object { -not $toDel.ContainsKey($_.path) })
    Save-Bookmarks -Bookmarks $remaining
    Write-Output "Deleted $($toDel.Count) bookmark(s)."
}

function Invoke-BookmarkList {
    $bookmarks = @(Get-Bookmarks)
    if ($bookmarks.Count -eq 0) {
        Write-Output 'No bookmarks.'
        return
    }
    $bookmarks
}

function bm {
    param(
        [Alias('a')][switch]$Add,
        [Alias('d')][switch]$Del,
        [Parameter(Position = 0)][string]$Subcommand,
        [Parameter(Position = 1)][string]$Name
    )

    if ($Add) { Invoke-BookmarkAdd -Name $Subcommand; return }
    if ($Del) { Invoke-BookmarkDelete; return }

    if ($Subcommand) {
        switch ($Subcommand.ToLowerInvariant()) {
            'add'  { Invoke-BookmarkAdd -Name $Name; return }
            'a'    { Invoke-BookmarkAdd -Name $Name; return }
            'del'  { Invoke-BookmarkDelete; return }
            'd'    { Invoke-BookmarkDelete; return }
            'list' { Invoke-BookmarkList; return }
            'l'    { Invoke-BookmarkList; return }
        }
    }

    $bookmarks = @(Get-Bookmarks)
    if ($bookmarks.Count -eq 0) {
        Write-Output "No bookmarks. Use 'bm add [name]' or 'bm -a' to add one."
        return
    }

    $lines = @(Format-BookmarkLines -Bookmarks $bookmarks)
    $selected = @(Invoke-ProfileFzf -InputLines $lines -Arguments @(
        '--height', '60%', '--reverse',
        '--header', 'Bookmarks (Enter=cd, Ctrl-C=cancel)'
    ))
    if ($selected.Count -eq 0) { return }

    $dir = Parse-BookmarkLine -Line $selected[0]
    if (-not $dir) { return }

    if (Test-Path -LiteralPath $dir -PathType Container) {
        cl $dir
    } else {
        Write-Output "Path no longer exists: $dir"
        Write-Output 'Removing stale bookmark...'
        $remaining = @($bookmarks | Where-Object { -not $_.path.Equals($dir, [System.StringComparison]::OrdinalIgnoreCase) })
        Save-Bookmarks -Bookmarks $remaining
    }
}

function ba { param([string]$Name) Invoke-BookmarkAdd -Name $Name }
function bd { Invoke-BookmarkDelete }
function bl { Invoke-BookmarkList }

###############################################################################
# Listings (eza.nu & alias.nu parity)
###############################################################################

function Invoke-DetailedList {
    if ((Get-Command ls-by-time -ErrorAction SilentlyContinue) -and
        (Get-Command python -ErrorAction SilentlyContinue) -and
        (Get-Command eza -ErrorAction SilentlyContinue)) {
        ls-by-time --no-user --no-permissions --icons=auto @args
    } elseif (Get-Command eza -ErrorAction SilentlyContinue) {
        eza --all --long --sort=modified --reverse --icons=auto @args
    } else {
        Get-ChildItem -Force @args
    }
}

function Invoke-List {
    if ((Get-Command ls-one-page -ErrorAction SilentlyContinue) -and
        ((Get-Command py -ErrorAction SilentlyContinue) -or
         (Get-Command python -ErrorAction SilentlyContinue)) -and
        (Get-Command eza -ErrorAction SilentlyContinue)) {
        ls-one-page @args
    } else {
        Invoke-DetailedList @args
    }
}
Set-Alias -Name l -Value Invoke-List
Set-Alias -Name sl -Value Invoke-List
function ll { Invoke-DetailedList @args }
function ezam { Invoke-DetailedList @args }
function ezaml { Invoke-DetailedList @args }
function lf {
    if (Get-Command eza -ErrorAction SilentlyContinue) {
        Invoke-List --only-files @args
    } else {
        Get-ChildItem -File @args
    }
}

###############################################################################
# Navigation, Pickers, Yazi & Shortcuts
###############################################################################

function Invoke-Editor { & $env:EDITOR @args }
Set-Alias -Name v -Value Invoke-Editor

function Get-PickedFile {
    param([string]$Query = '', [int]$MaxDepth = 0, [switch]$NoIgnore, [switch]$NoHidden)
    if (-not (Get-Command file-picker -ErrorAction SilentlyContinue) -or
        -not (Get-Command python -ErrorAction SilentlyContinue)) {
        Write-Warning 'The file picker requires the managed helper and Python 3.'
        return
    }
    $pickerArgs = @('--json', "--query=$Query")
    if ($MaxDepth -gt 0) { $pickerArgs += @('--max-depth', "$MaxDepth") }
    if ($NoIgnore) { $pickerArgs += '--no-ignore' }
    if ($NoHidden) { $pickerArgs += '--no-hidden' }
    $selection = Invoke-WithUtf8Encoding { & file-picker @pickerArgs }
    if ($LASTEXITCODE -eq 0 -and $selection) { $selection | ConvertFrom-Json }
}

Set-Alias -Name vv -Value vc

function cf {
    param([string]$Query = '', [int]$MaxDepth = 0, [switch]$NoIgnore, [switch]$NoHidden)
    $selected = Get-PickedFile -Query $Query -MaxDepth $MaxDepth -NoIgnore:$NoIgnore -NoHidden:$NoHidden
    if ($selected) { cl ([IO.Path]::GetDirectoryName($selected)) }
}

function cl {
    param([Parameter(ValueFromPipeline = $true)][string]$Path, [string]$Query = '')
    process {
        if ($Path -and -not $PSBoundParameters.ContainsKey('Query')) {
            Microsoft.PowerShell.Management\Set-Location -LiteralPath $Path
        } else {
            if (-not (Get-Command dir-picker -ErrorAction SilentlyContinue) -or
                -not (Get-Command python -ErrorAction SilentlyContinue)) {
                Write-Warning 'The directory picker requires the managed helper and Python 3.'
                return
            }
            $pickerArgs = @('--json', "--query=$Query")
            if ($Path) { $pickerArgs += @('--', $Path) }
            $selection = Invoke-WithUtf8Encoding { & dir-picker @pickerArgs }
            if ($LASTEXITCODE -ne 0 -or -not $selection) { return }
            Microsoft.PowerShell.Management\Set-Location -LiteralPath ($selection | ConvertFrom-Json)
        }
        Record-DirHistory
        Invoke-List
    }
}
Set-Alias -Name c -Value cl
Set-Alias -Name cv -Value cl
Set-Alias -Name i -Value cl

function cz {
    if (-not (Get-Command zi -ErrorAction SilentlyContinue)) {
        Write-Warning 'cz requires zoxide.'
        return
    }
    zi @args
    Record-DirHistory
    Invoke-List
}

function h { cl .. }
function mc {
    param([Parameter(Mandatory = $true)][string]$Path)
    New-Item -ItemType Directory -Path $Path -Force | Out-Null
    cl $Path
}

function chezd { cl (Join-Path (Get-UserHome) '.local\share\chezmoi') }
function conf { cl (Join-Path (Get-UserHome) '.config') }
Set-Alias -Name confd -Value conf
function nvimh { cl (Join-Path $env:LOCALAPPDATA 'nvim') }
function mycub { cl (Join-Path (Get-UserHome) 'my-cubrid') }
function temp {
    Microsoft.PowerShell.Management\Set-Location -LiteralPath (Join-Path (Get-UserHome) 'temp')
    Record-DirHistory
}
Set-Alias -Name tmp -Value temp

function fp {
    param(
        [Alias('d')][int]$Depth = 3,
        [Parameter(ValueFromRemainingArguments = $true)][string[]]$Query = @()
    )
    $helperArgs = @('--json', '--depth', "$Depth")
    if ($Query) { $helperArgs += $Query }
    $output = Invoke-NuHelper -Script 'find-project.nu' -Arguments $helperArgs
    if ($output) {
        cl ($output | ConvertFrom-Json)
    }
}

function y {
    if (-not (Get-Command yazi -ErrorAction SilentlyContinue)) {
        Write-Warning 'y requires yazi.'
        return
    }
    $tmp = [IO.Path]::GetTempFileName()
    try {
        & yazi @args --cwd-file $tmp
        $cwd = (Read-Utf8Text -Path $tmp).Trim()
        $current = (Get-Location).ProviderPath
        if ($cwd -and -not $cwd.Equals($current, [System.StringComparison]::OrdinalIgnoreCase) -and
            (Test-Path -LiteralPath $cwd -PathType Container)) {
            Microsoft.PowerShell.Management\Set-Location -LiteralPath $cwd
            Record-DirHistory
        }
    } finally {
        Remove-Item -LiteralPath $tmp -Force -ErrorAction SilentlyContinue
    }
}

function nvimrc { & $env:EDITOR (Join-Path $env:LOCALAPPDATA 'nvim\init.lua') }
function Edit-Profile { & $env:EDITOR $PROFILE }
function ali { & $env:EDITOR (Join-Path (Get-UserHome) 'Documents\PowerShell\Microsoft.PowerShell_profile.ps1') }
function prof { & $env:EDITOR (Join-Path (Get-UserHome) '.local\share\chezmoi\Documents\PowerShell\Microsoft.PowerShell_profile.ps1') }

###############################################################################
# Git, Diffs & Rerun
###############################################################################

function gst { git status @args }
function gd { git diff @args }
function gb { git branch @args }
function gl { git log --graph --decorate --oneline @args }
function gloga { git log --graph --decorate --oneline --all @args }
function ga { git add @args }
function gcm { git commit -m @args }
function gp { git pull @args }
function gps { git push @args }
function gf { git fetch @args }
function gfpa { git fetch --all --prune @args }
function gsw { git switch @args }
function gw { git worktree @args }
function ghpr { gh pr view --json url -q .url @args }
function lz { lazygit @args }

function gcd {
    $root = git rev-parse --show-toplevel 2>$null
    if ($LASTEXITCODE -ne 0 -or -not $root) {
        Write-Warning 'Not inside a Git repository.'
        return
    }
    Microsoft.PowerShell.Management\Set-Location -LiteralPath $root
    Record-DirHistory
}
Set-Alias -Name gr -Value gcd

function dv {
    $cmd = Invoke-NuHelper -Script 'git-diffview.nu' -Arguments (@('-p') + @($args))
    Invoke-HelperPaste -Command $cmd
}

function dn {
    $cmd = Invoke-NuHelper -Script 'git-diffnav.nu' -Arguments (@('-p') + @($args))
    if ($cmd) {
        $cmd = $cmd -replace ' \| \^"', ' | & "'
    }
    Invoke-HelperPaste -Command $cmd
}

function re { rerun-on-enter @args }

###############################################################################
# Just
###############################################################################

function ji {
    if ($args.Count -gt 0) {
        & just -f ./justfile -d . @args
        return
    }
    $recipe = Invoke-NuHelper -Script 'just-pick-and-print.nu' -Arguments @('-f', './justfile', '-d', '.')
    if ($recipe) {
        Invoke-HelperPaste -Command ('just ' + ($recipe | ConvertTo-Json))
    }
}
Set-Alias -Name n -Value ji
Set-Alias -Name j -Value just
Set-Alias -Name jj -Value ji
Set-Alias -Name nn -Value ji
Set-Alias -Name jc -Value ji

Register-ArgumentCompleter -CommandName @('ji', 'n', 'jj', 'nn', 'jc') -ScriptBlock {
    param($commandName, $wordToComplete, $commandAst, $fakeBoundParameters)
    if (-not (Test-Path -LiteralPath './justfile' -PathType Leaf)) { return }
    if (-not (Get-Command just -ErrorAction SilentlyContinue)) { return }
    $summary = & just -f ./justfile -d . --summary 2>$null
    if (-not $summary) { return }
    foreach ($recipe in ($summary -split '\s+' | Where-Object { $_ -and $_ -like "$wordToComplete*" })) {
        [System.Management.Automation.CompletionResult]::new($recipe, $recipe, 'ParameterValue', $recipe)
    }
}

function je { & $env:EDITOR './justfile' }
Set-Alias -Name ne -Value je

function ni {
    $file = './.just/justfile'
    $recipe = Invoke-NuHelper -Script 'just-pick-and-print.nu' -Arguments @('-f', $file, '-d', '.')
    if ($recipe) {
        Invoke-HelperPaste -Command ('just -f "./.just/justfile" -d . ' + ($recipe | ConvertTo-Json))
    }
}
function nie { & $env:EDITOR './.just/justfile' }

function Get-MyRemotesJustfile {
    $root = if ($env:MY_REMOTES) { $env:MY_REMOTES } else { Join-Path (Get-UserHome) 'gh\my-remotes' }
    Join-Path $root 'justfile'
}

function Resolve-MyRemotesSshArgs {
    param(
        [Parameter(Mandatory = $true)][string]$File,
        [Parameter(Mandatory = $true)][string[]]$RecipeArgs
    )

    if ($RecipeArgs.Count -eq 0) { return $null }
    $first = [string]$RecipeArgs[0]
    if ($first.StartsWith('-') -or $first.Contains('=')) { return $null }
    if (-not (Test-Path -LiteralPath $File -PathType Leaf)) { return $null }
    if (-not (Get-Command just -ErrorAction SilentlyContinue)) { return $null }

    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $raw = Invoke-WithUtf8Encoding {
            & just -f $File -d . --dry-run @RecipeArgs 2>&1
        }
        $exitCode = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $prevEap
    }
    if ($exitCode -ne 0) { return $null }

    $lines = @($raw | ForEach-Object {
        if ($_ -is [System.Management.Automation.ErrorRecord]) { $_.Exception.Message } else { [string]$_ }
    } | ForEach-Object { $_.Trim() } | Where-Object { $_ -ne '' })
    if ($lines.Count -ne 1) { return $null }
    $cmd = $lines[0]
    if ($cmd -notmatch '^ssh\s+') { return $null }
    if ($cmd.Contains("'") -or ($cmd -match '[|&;><`$()"]')) { return $null }

    $tokens = @($cmd -split '\s+' | Where-Object { $_ -ne '' })
    if ($tokens.Count -lt 2) { return $null }
    return ,($tokens[1..($tokens.Count - 1)])
}

function nr {
    $file = Get-MyRemotesJustfile
    if ($args.Count -gt 0) {
        $sshArgs = Resolve-MyRemotesSshArgs -File $file -RecipeArgs @($args | ForEach-Object { [string]$_ })
        if ($null -ne $sshArgs) {
            & ssh @sshArgs
            return
        }
        & just -f $file -d . @args
        return
    }
    $recipe = Invoke-NuHelper -Script 'just-pick-and-print.nu' -Arguments @('-f', $file, '-d', '.')
    if ($recipe) {
        $sshArgs = Resolve-MyRemotesSshArgs -File $file -RecipeArgs @($recipe)
        if ($null -ne $sshArgs) {
            Invoke-HelperPaste -Command ('ssh ' + ($sshArgs -join ' '))
        } else {
            $quotedFile = "'" + $file.Replace("'", "''") + "'"
            Invoke-HelperPaste -Command ('just -f ' + $quotedFile + ' -d . ' + ($recipe | ConvertTo-Json))
        }
    }
}

Register-ArgumentCompleter -CommandName @('nr') -ScriptBlock {
    param($commandName, $wordToComplete, $commandAst, $fakeBoundParameters)
    $file = Get-MyRemotesJustfile
    if (-not (Test-Path -LiteralPath $file -PathType Leaf)) { return }
    if (-not (Get-Command just -ErrorAction SilentlyContinue)) { return }
    $summary = & just -f $file -d . --summary 2>$null
    if (-not $summary) { return }
    foreach ($recipe in ($summary -split '\s+' | Where-Object { $_ -and $_ -like "$wordToComplete*" })) {
        [System.Management.Automation.CompletionResult]::new($recipe, $recipe, 'ParameterValue', $recipe)
    }
}
function nre { & $env:EDITOR (Get-MyRemotesJustfile) }

function n1 { just n1 @args }
function n2 { just n2 @args }
function n3 { just n3 @args }
function n4 { just n4 @args }
function n5 { just n5 @args }
function n6 { just n6 @args }
function n7 { just n7 @args }
function n8 { just n8 @args }
function n9 { just n9 @args }
function nb { just nb @args }
function nbr { just build-run @args }
function nc { just nc @args }
function nd { just nd @args }
function ns { just ns @args }
function np { just np @args }
function nt { just nt @args }
function nl { just nl @args }
function t { just default @args }

###############################################################################
# Zellij
###############################################################################

function Get-ZellijLayouts {
    $layoutDir = Join-Path $env:APPDATA 'zellij\config\layouts'
    if (-not (Test-Path -LiteralPath $layoutDir -PathType Container)) { return @() }
    @(Get-ChildItem -LiteralPath $layoutDir -Filter '*.kdl' -File -ErrorAction SilentlyContinue |
        ForEach-Object { $_.BaseName } |
        Sort-Object)
}

function Select-ZellijLayout {
    $layouts = @(Get-ZellijLayouts)
    if ($layouts.Count -eq 0) {
        Write-Output 'No Zellij layouts found.'
        return $null
    }
    $selected = @(Invoke-ProfileFzf -InputLines $layouts -Arguments @(
        '--height', '60%', '--reverse', '--header', 'Select layout for new Zellij session'
    ))
    if ($selected.Count -eq 0) { return $null }
    return $selected[0]
}

function zellij-new {
    param([string]$Name)
    if (-not (Get-Command zellij -ErrorAction SilentlyContinue)) {
        Write-Warning 'zellij is not installed.'
        return
    }
    $chosen = Select-ZellijLayout
    if (-not $chosen) {
        Write-Output 'No layout selected.'
        return
    }
    if ($Name) {
        & zellij -s $Name --new-session-with-layout $chosen
    } else {
        & zellij --new-session-with-layout $chosen
    }
}
function zs { param([string]$Name) zellij-new -Name $Name }
function zn { param([string]$Name) zellij-new -Name $Name }

function za {
    param([string]$Layout)
    if (-not (Get-Command zellij -ErrorAction SilentlyContinue)) {
        Write-Warning 'zellij is not installed.'
        return
    }
    if ($env:ZELLIJ) {
        Write-Output 'Already inside Zellij.'
        return
    }

    $sessions = @()
    $rawSessions = & zellij list-sessions --short 2>$null
    if ($LASTEXITCODE -eq 0 -and $rawSessions) {
        $sessions = @($rawSessions | ForEach-Object { ([string]$_).Trim() } | Where-Object { $_ })
    }

    if ($sessions.Count -gt 0) {
        $selected = @(Invoke-ProfileFzf -InputLines $sessions -Arguments @(
            '--height', '60%', '--reverse', '--header', 'Attach to Zellij session'
        ))
        if ($selected.Count -eq 0) {
            Write-Output 'No session selected.'
            return
        }
        & zellij attach $selected[0]
        return
    }

    $chosenLayout = if ($Layout) { $Layout } else { Select-ZellijLayout }
    if (-not $chosenLayout) {
        Write-Output 'No layout selected.'
        return
    }
    $hostName = [System.Net.Dns]::GetHostName()
    $sessionName = $hostName.Substring(0, [Math]::Min(4, $hostName.Length)).ToLowerInvariant()
    & zellij -s $sessionName --new-session-with-layout $chosenLayout
}

function zv { za -Layout 'vtabs' }
function ze { zellij @args }

###############################################################################
# Misc & Agent Aliases
###############################################################################

function Get-CommandInfo {
    Get-Command -All @args | Select-Object Name, Definition, CommandType, Source | Format-List
}
Set-Alias -Name which -Value Get-CommandInfo
Set-Alias -Name w -Value Get-CommandInfo
Set-Alias -Name wa -Value Get-CommandInfo

function ai {
    if (-not (Get-Command claude -ErrorAction SilentlyContinue)) {
        Write-Warning 'ai requires claude.'
        return
    }
    claude --dangerously-skip-permissions @args
}

function cc { claude @args }
function cla { claude @args }
function co { claude @args }

function cx {
    if (-not (Get-Command codex -ErrorAction SilentlyContinue)) {
        Write-Warning 'cx requires codex.'
        return
    }
    codex --dangerously-bypass-approvals-and-sandbox @args
}

function cxx {
    param([string]$Query = '')
    if (-not (Get-Command fd -ErrorAction SilentlyContinue) -or
        -not (Get-Command fzf -ErrorAction SilentlyContinue)) {
        Write-Warning 'cxx requires fd and fzf.'
        return
    }
    $selected = Invoke-WithUtf8Encoding {
        fd --type d --hidden --no-ignore --exclude .git | fzf --height 60% --reverse "--query=$Query"
    }
    if ($LASTEXITCODE -eq 0 -and $selected) { cl $selected }
}

function activate {
    $script = Join-Path (Get-Location).ProviderPath '.venv\Scripts\Activate.ps1'
    if (-not (Test-Path -LiteralPath $script -PathType Leaf)) {
        Write-Warning "Virtual environment script not found: $script"
        return
    }
    . $script
}

function dea {
    if (Get-Command deactivate -ErrorAction SilentlyContinue) {
        deactivate
    } else {
        Write-Warning 'No active virtual environment deactivate function found.'
    }
}

Set-Alias -Name chez -Value chezmoi
function fzfm { fzf --height 60% --reverse @args }
function fda { fd -H -I @args }
function ff { fastfetch @args }
function fmake { fzf-make @args }
function fm { fzf-make @args }

function he {
    param(
        [Parameter(Position = 0)][string]$Cmd,
        [Parameter(ValueFromPipeline = $true)]$InputObject
    )
    begin {
        $piped = New-Object 'System.Collections.Generic.List[string]'
    }
    process {
        if ($null -ne $InputObject) {
            $piped.Add([string]$InputObject)
        }
    }
    end {
        $hasBat = [bool](Get-Command bat -ErrorAction SilentlyContinue)
        if ([string]::IsNullOrWhiteSpace($Cmd)) {
            if ($piped.Count -eq 0) { return }
            if ($hasBat) {
                Invoke-WithUtf8Encoding { $piped.ToArray() | & bat -p -l help }
            } else {
                $piped.ToArray()
            }
            return
        }

        if (-not $hasBat) {
            & $Cmd --help
            return
        }

        $helpOutput = Invoke-WithUtf8Encoding { & $Cmd --help 2>&1 }
        $text = (@($helpOutput) -join "`n").Trim()
        if ([string]::IsNullOrWhiteSpace($text)) {
            Write-Output "No help available for: $Cmd"
        } else {
            Invoke-WithUtf8Encoding { $text | & bat -p -l help }
        }
    }
}

function hg { hgrep @args }
function ii { explorer.exe @args }
function rga { rg --hidden --no-ignore @args }
function rgall { rg --hidden --no-ignore @args }
function ts { tspin @args }
function todo { & $env:EDITOR (Join-Path (Get-UserHome) '.todo.md') }
function ppath { $env:Path -split ';' }

$isInteractiveTopLevel = (
    $Host.Name -eq 'ConsoleHost' -and
    [Environment]::UserInteractive -and
    -not [Console]::IsInputRedirected -and
    -not [Console]::IsOutputRedirected -and
    -not $env:CI -and
    -not $env:CLAUDE -and
    -not $env:CODEX_HOME
)
if ($isInteractiveTopLevel -and (Get-Command fastfetch -ErrorAction SilentlyContinue)) {
    fastfetch
}
