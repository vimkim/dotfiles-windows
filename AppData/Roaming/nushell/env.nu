# env.nu runs before config.nu is parsed, so parser-time modules can always
# point at an existing file.
use std/util "path add"
let local_appdata = ($env.LOCALAPPDATA? | default ($nu.home-dir | path join "AppData" "Local"))
let winget_packages = ($local_appdata | path join "Microsoft" "WinGet" "Packages")
if ($winget_packages | path exists) {
  for directory in (ls $winget_packages | where type == "dir" | get name | where {|path|
    let name = ($path | path basename)
    ($name | str starts-with "ajeetdsouza.zoxide_") or ($name | str starts-with "Casey.Just_")
  }) { path add $directory }
}

let mise_path = ($nu.default-config-dir | path join "mise.nu")
let mise_init = if (which mise | is-not-empty) {
  let result = (do { ^mise activate nu } | complete)
  if $result.exit_code == 0 {
    # Nushell 0.118+ keeps `from csv` fields as strings by default and
    # deprecates `--no-infer`; drop it until mise ships the 0.118 fix.
    let ver = (version)
    if (($ver.major? | default 0) > 0) or (($ver.minor? | default 0) >= 118) {
      $result.stdout | str replace --all "from csv --noheaders --no-infer" "from csv --noheaders"
    } else {
      $result.stdout
    }
  } else { "" }
} else { "" }
$mise_init | save --force $mise_path

# Generate before config.nu is parsed. Keep an empty module when zoxide is
# absent or initialization fails, so optional tools cannot break startup.
let zoxide_path = ($nu.default-config-dir | path join "zoxide.nu")
let zoxide_init = if (which zoxide | is-not-empty) {
  let result = (do { ^zoxide init nushell } | complete)
  if $result.exit_code == 0 { $result.stdout } else { "" }
} else { "" }
$zoxide_init | save --force $zoxide_path
