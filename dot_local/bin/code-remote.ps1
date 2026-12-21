param(
    [Parameter(Mandatory=$false)]
    [string]$Path
)

function Get-SshConfigHosts {
    param(
        [Parameter(Mandatory=$true)]
        [string]$ConfigPath
    )

    $sshDir = Join-Path $env:USERPROFILE '.ssh'
    $visited = New-Object 'System.Collections.Generic.HashSet[string]' ([System.StringComparer]::OrdinalIgnoreCase)
    $seenHosts = New-Object 'System.Collections.Generic.HashSet[string]' ([System.StringComparer]::OrdinalIgnoreCase)
    $hosts = New-Object 'System.Collections.Generic.List[string]'

    function Read-SshConfigFile {
        param([string]$FilePath)

        if (-not (Test-Path -LiteralPath $FilePath -PathType Leaf)) { return }
        $resolved = [System.IO.Path]::GetFullPath((Resolve-Path -LiteralPath $FilePath).ProviderPath)
        if (-not $visited.Add($resolved)) { return }

        foreach ($rawLine in (Get-Content -LiteralPath $resolved)) {
            $line = $rawLine.Trim()
            if (-not $line -or $line.StartsWith('#')) { continue }

            if ($line -match '^(?i)Include\s+(.+)$') {
                $value = $Matches[1].Trim()
                $tokens = [regex]::Matches($value, '"([^"]+)"|(\S+)')
                foreach ($token in $tokens) {
                    $pattern = if ($token.Groups[1].Success) { $token.Groups[1].Value } else { $token.Groups[2].Value }
                    if ($pattern.StartsWith('#')) { break }
                    if ($pattern -eq '~') {
                        $pattern = $env:USERPROFILE
                    } elseif ($pattern -match '^~[\\/]') {
                        $pattern = Join-Path $env:USERPROFILE $pattern.Substring(2)
                    }
                    if (-not [System.IO.Path]::IsPathRooted($pattern)) {
                        $pattern = Join-Path $sshDir $pattern
                    }
                    $matched = @(Resolve-Path -Path $pattern -ErrorAction SilentlyContinue |
                        Where-Object { Test-Path -LiteralPath $_.ProviderPath -PathType Leaf } |
                        Sort-Object -Property ProviderPath)
                    foreach ($item in $matched) {
                        Read-SshConfigFile -FilePath $item.ProviderPath
                    }
                }
            } elseif ($line -match '^(?i)Host\s+(.+)$') {
                $value = ($Matches[1] -replace '#.*$', '').Trim()
                if (-not $value) { continue }
                foreach ($alias in ($value -split '\s+')) {
                    if (-not $alias -or $alias -match '[\*\?]' -or $alias.StartsWith('!')) { continue }
                    if ($seenHosts.Add($alias)) {
                        $hosts.Add($alias)
                    }
                }
            }
        }
    }

    Read-SshConfigFile -FilePath $ConfigPath
    return @($hosts)
}

$configPath = Join-Path $env:USERPROFILE '.ssh\config'
$allHosts = @(Get-SshConfigHosts -ConfigPath $configPath)
if ($allHosts.Count -eq 0) { return }

$selectedHost = ($allHosts | fzf --height 40% --reverse | Out-String).Trim()

# If a host was selected, launch VS Code
if ($selectedHost) {
    Write-Host "Connecting to $selectedHost..."

    # Launch VS Code with remote SSH connection
    if ($Path) {
        # Append the path if provided
        code --remote ssh-remote+$selectedHost $Path
    } else {
        # No path provided, just connect to the host
        code --remote ssh-remote+$selectedHost
    }
}
