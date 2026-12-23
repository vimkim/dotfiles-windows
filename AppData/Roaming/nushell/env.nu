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

def init-cache-header [tool: string, extra: string = ""] {
  let found = (which $tool | where type == "external")
  if ($found | is-empty) {
    return null
  }
  let exe = ($found | first | get path)
  let meta = (try { ls --all $exe | first } catch { null })
  let stamp = if $meta == null {
    $exe
  } else {
    $"($exe)|($meta.size | into int)|($meta.modified | format date '%Y%m%d%H%M%S%f')"
  }
  $"# nu-init-cache: ($stamp)|nu=(version | get version)|($extra)"
}

def write-init-cache [target: path, content: string] {
  let tmp = $"($target).tmp.(random chars -l 8)"
  $content | save --force $tmp
  try {
    mv --force $tmp $target
  } catch {
    try { rm --force $tmp } catch {}
    $content | save --force $target
  }
}

def sync-init-cache [
  tool: string
  target: path
  generator: closure
  --extra: string = ""
] {
  let header = (init-cache-header $tool $extra)
  let refresh = (($env.NU_REFRESH_INIT_CACHE? | default "") != "")
  if $header == null {
    let needs_clear = (not ($target | path exists)) or (
      try { (open --raw $target | str length) > 0 } catch { true }
    )
    if $needs_clear {
      write-init-cache $target ""
    }
    return
  }

  let cached = if ($target | path exists) {
    try { open --raw $target | lines | get 0? | default "" } catch { "" }
  } else {
    ""
  }
  if (not $refresh) and ($cached == $header) {
    return
  }

  let generated = (do $generator)
  if $generated == null {
    write-init-cache $target ""
  } else {
    write-init-cache $target $"($header)(char nl)($generated)"
  }
}

let mise_path = ($nu.default-config-dir | path join "mise.nu")
sync-init-cache "mise" $mise_path {||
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
  } else { null }
}

# Generate before config.nu is parsed. Keep an empty module when zoxide is
# absent or initialization fails, so optional tools cannot break startup.
let zoxide_path = ($nu.default-config-dir | path join "zoxide.nu")
sync-init-cache "zoxide" $zoxide_path {||
  let result = (do { ^zoxide init nushell } | complete)
  if $result.exit_code == 0 { $result.stdout } else { null }
}

let carapace_path = ($nu.default-config-dir | path join "carapace.nu")
sync-init-cache "carapace" $carapace_path --extra ($env.CARAPACE_BRIDGES? | default "") {||
  let result = (do { ^carapace _carapace nushell } | complete)
  if $result.exit_code == 0 { $result.stdout } else { null }
}
