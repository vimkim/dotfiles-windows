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

def patch-mise-init [script: string] {
  # Nushell 0.118+ keeps `from csv` fields as strings by default and
  # deprecates `--no-infer`; drop it until mise ships the 0.118 fix.
  let ver = (version)
  let script = if (($ver.major? | default 0) > 0) or (($ver.minor? | default 0) >= 118) {
    $script | str replace --all "from csv --noheaders --no-infer" "from csv --noheaders"
  } else {
    $script
  }

  # Avoid baking a stale PATH snapshot into cached mise.nu: compute
  # __MISE_ORIG_PATH and any prepended mise directories (e.g. shims) from the
  # live shell PATH at `use` time instead.
  let path_pair_pattern = r##'(?m)^[ \t]*\$env\.__MISE_ORIG_PATH = r#+'([^']*)'#+\r?\n[ \t]*\$env\.(?:PATH|Path) = \(r#+'([^']*)'#+ \| split row \(char esep\)\)'##
  let pair = ($script | parse --regex $path_pair_pattern | get 0?)
  let script = if $pair != null {
    let orig_lower = ($pair.capture0 | split row (char esep) | each {|p| $p | str lowercase })
    let added = (
      $pair.capture1
      | split row (char esep)
      | where {|p|
        if ($p | is-empty) {
          false
        } else {
          let low = ($p | str lowercase)
          (not ($orig_lower | any {|o| $o == $low })) or ($low | str ends-with '\mise\shims') or ($low | str ends-with '/mise/shims')
        }
      }
      | uniq
    )
    let dynamic_block = if ($added | is-empty) {
      '  $$env.__MISE_ORIG_PATH = ($$env.PATH? | default [] | str join (char esep))'
    } else {
      let added_lit = ($added | to json -r | str replace --all '$' '$$')
      [
        '  let current_path = ($$env.PATH? | default [])'
        '  $$env.__MISE_ORIG_PATH = ($$current_path | str join (char esep))'
        $'  let mise_prepend = ($added_lit)'
        '  let mise_prepend_lower = ($$mise_prepend | each {|p| $$p | str lowercase })'
        '  $$env.PATH = ($$mise_prepend | append ($$current_path | where {|p| ($$p | str lowercase) not-in $$mise_prepend_lower }))'
      ] | str join (char nl)
    }
    $script | str replace --regex $path_pair_pattern $dynamic_block
  } else {
    let orig_only_pattern = r##'(?m)^[ \t]*\$env\.__MISE_ORIG_PATH = r#+'[^']*'#+'##
    $script | str replace --regex $orig_only_pattern '  $$env.__MISE_ORIG_PATH = ($$env.PATH? | default [] | str join (char esep))'
  }

  let hook_pattern = r#'(?s)def --env mise_hook \[\] \{\r?\n(.*?)\r?\n\}'#
  let hook_body = ($script | parse --regex $hook_pattern | get 0?.capture0?)
  if $hook_body == null {
    return $script
  }
  let hook_exe = (
    $hook_body
    | parse --regex r#'\^("[^"]+"|'[^']+')\s+hook-env\b'#
    | get 0?.capture0?
  )
  if $hook_exe == null {
    return $script
  }

  let hardcoded = $"^($hook_exe)"
  let helper = ([
    'def mise-resolve-exe [] {'
    $'  let preferred = ($hook_exe)'
    '  if ($preferred | path exists) {'
    '    $preferred'
    '  } else {'
    '    which -a mise | where type == "external" | get 0?.path?'
    '  }'
    '}'
    ''
  ] | str join (char nl))
  let hook_replacement = ([
    'def --env mise_hook [] {'
    '  let exe = (mise-resolve-exe)'
    '  if $$exe == null { return }'
    '  try {'
    '$1'
    '  }'
    '}'
  ] | str join (char nl))
  let patched = (
    $script
    | str replace --regex $hook_pattern $hook_replacement
    | str replace --all $"($hardcoded) hook-env" '^$exe hook-env'
    | str replace --all $hardcoded '^(mise-resolve-exe | default "mise")'
  )
  $"($helper)(char nl)($patched)"
}

let mise_path = ($nu.default-config-dir | path join "mise.nu")
sync-init-cache "mise" $mise_path --extra "safe-hook-v2" {||
  let result = (do {
    hide-env -i __MISE_DIFF __MISE_SESSION __MISE_ORIG_PATH MISE_SHELL
    ^mise activate nu
  } | complete)
  if $result.exit_code == 0 {
    patch-mise-init $result.stdout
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
