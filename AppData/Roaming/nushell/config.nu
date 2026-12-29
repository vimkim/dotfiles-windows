use std/util "path add"

$env.HOME = ($env.USERPROFILE? | default $nu.home-dir)
$env.EDITOR = if (which nvim | is-not-empty) { "nvim" } else { "notepad.exe" }
$env.VISUAL = $env.EDITOR
$env.CMAKE_EXPORT_COMPILE_COMMANDS = "ON"

$env.config.show_banner = false
$env.config.rm.always_trash = true
$env.config.buffer_editor = $env.EDITOR
$env.config.completions = {
  case_sensitive: false
  algorithm: "fuzzy"
  external: { enable: true }
}

const carapace_init = if (($nu.default-config-dir | path join "carapace.nu") | path exists) {
  ($nu.default-config-dir | path join "carapace.nu")
} else { null }
source $carapace_init

$env.config.hooks = ($env.config.hooks? | default {})
$env.config.hooks.env_change = ($env.config.hooks.env_change? | default {})
$env.config.hooks.env_change.PWD = (
  $env.config.hooks.env_change.PWD? | default []
)

const eza_init = if (($nu.default-config-dir | path join "eza.nu") | path exists) {
  ($nu.default-config-dir | path join "eza.nu")
} else { null }
source $eza_init

# Inherited OS env vars arrive as strings; clear an ancestor shell's exported
# `__zoxide_hooked` string so zoxide.nu installs hooks cleanly in nested shells
# while keeping in-session boolean guards intact.
if ("__zoxide_hooked" in $env) and (($env.__zoxide_hooked | describe) == "string") {
  hide-env __zoxide_hooked
}
const zoxide_init = if (($nu.default-config-dir | path join "zoxide.nu") | path exists) {
  ($nu.default-config-dir | path join "zoxide.nu")
} else { null }
source $zoxide_init

const alias_init = if (($nu.default-config-dir | path join "alias.nu") | path exists) {
  ($nu.default-config-dir | path join "alias.nu")
} else { null }
source $alias_init

const clip_init = if (($nu.default-config-dir | path join "clip.nu") | path exists) {
  ($nu.default-config-dir | path join "clip.nu")
} else { null }
source $clip_init

const history_init = if (($nu.default-config-dir | path join "dir-history.nu") | path exists) {
  ($nu.default-config-dir | path join "dir-history.nu")
} else { null }
source $history_init

const bookmark_init = if (($nu.default-config-dir | path join "bookmark.nu") | path exists) {
  ($nu.default-config-dir | path join "bookmark.nu")
} else { null }
source $bookmark_init

const zellij_init = if (($nu.default-config-dir | path join "zellij.nu") | path exists) {
  ($nu.default-config-dir | path join "zellij.nu")
} else { null }
source $zellij_init

# Derive the profile root from $nu.default-config-dir when running under
# AppData\Roaming\nushell so isolated APPDATA environments do not read the host
# user's %USERPROFILE%\.local\share\atuin\init.nu via Windows `~` expansion.
const atuin_home = if (
  (($nu.default-config-dir | path dirname | path basename | str lowercase) == "roaming")
  and (($nu.default-config-dir | path dirname | path dirname | path basename | str lowercase) == "appdata")
) {
  ($nu.default-config-dir | path dirname | path dirname | path dirname)
} else {
  $nu.home-dir
}
const atuin_init = if (($atuin_home | path join ".local" "share" "atuin" "init.nu") | path exists) {
  ($atuin_home | path join ".local" "share" "atuin" "init.nu")
} else { null }
source $atuin_init

const mise_module = if (($nu.default-config-dir | path join "mise.nu") | path exists) {
  ($nu.default-config-dir | path join "mise.nu")
} else { null }
use $mise_module

# Prefer the native tools to obsolete mise shims left by older installations.
let local_appdata = ($env.LOCALAPPDATA? | default ($nu.home-dir | path join "AppData" "Local"))
let winget_packages = ($local_appdata | path join "Microsoft" "WinGet" "Packages")
if ($winget_packages | path exists) {
  for directory in (ls $winget_packages | where type == "dir" | get name | where {|path|
    let name = ($path | path basename)
    ($name | str starts-with "ajeetdsouza.zoxide_") or ($name | str starts-with "Casey.Just_")
  }) { path add $directory }
}

if (which sccache | is-not-empty) {
  $env.RUSTC_WRAPPER = "sccache"
}

let msys_bin = 'C:\msys64\mingw64\bin'
if ($msys_bin | path exists) { path add $msys_bin }

let local_bin = ($env.HOME | path join ".local" "bin")
if ($local_bin | path exists) { path add $local_bin }

const herdr_init = if (($nu.default-config-dir | path join "herdr.nu") | path exists) {
  ($nu.default-config-dir | path join "herdr.nu")
} else { null }
source $herdr_init

$env.config.hooks.env_change.PWD = (
  $env.config.hooks.env_change.PWD
    | append {|before after| zellij-update-tabname-git }
)

let starship_autoload = ($nu.data-dir | path join "vendor" "autoload" "starship.nu")
let starship_found = (which starship | where type == "external")
if ($starship_found | is-not-empty) {
  let starship_exe = ($starship_found | first | get path)
  let starship_meta = (try { ls --all $starship_exe | first } catch { null })
  let starship_stamp = if $starship_meta == null {
    $starship_exe
  } else {
    $"($starship_exe)|($starship_meta.size | into int)|($starship_meta.modified | format date '%Y%m%d%H%M%S%f')"
  }
  let starship_header = $"# nu-init-cache: ($starship_stamp)|nu=(version | get version)|"
  let starship_refresh = (($env.NU_REFRESH_INIT_CACHE? | default "") != "")
  let starship_cached = if ($starship_autoload | path exists) {
    try { open --raw $starship_autoload | lines | get 0? | default "" } catch { "" }
  } else {
    ""
  }
  if $starship_refresh or ($starship_cached != $starship_header) {
    let starship_res = (do { ^starship init nu } | complete)
    if $starship_res.exit_code == 0 {
      mkdir ($starship_autoload | path dirname)
      let starship_tmp = $"($starship_autoload).tmp.(random chars -l 8)"
      $"($starship_header)(char nl)($starship_res.stdout)" | save --force $starship_tmp
      try {
        mv --force $starship_tmp $starship_autoload
      } catch {
        try { rm --force $starship_tmp } catch {}
        $"($starship_header)(char nl)($starship_res.stdout)" | save --force $starship_autoload
      }
    } else if ($starship_autoload | path exists) {
      rm $starship_autoload
    }
  }
} else if ($starship_autoload | path exists) {
  rm $starship_autoload
}

let agent_session = (
  ("CLAUDE" in $env)
  or ("CODEX_HOME" in $env)
  or (($env.CI? | default "") != "")
)
if $nu.is-interactive and (not $agent_session) and (which fastfetch | is-not-empty) {
  fastfetch
}
