# Shell adapter for the shared dir-history command and SQLite store.

def _dir_history_python [] {
  let py = (which py | where type == "external")
  if ($py | is-not-empty) {
    return [($py | first | get path) "-3" "-X" "utf8"]
  }
  let python = (
    which python --all
    | where type == "external"
    | where {|cmd| not (($cmd.path | str lowercase) | str contains '\microsoft\windowsapps\') }
  )
  if ($python | is-not-empty) {
    return [($python | first | get path) "-X" "utf8"]
  }
  []
}

def _dir_history_invocation [] {
  let wrapper = (which dir-history | where type == "external")
  let home = if ($env.HOME? | default "" | is-not-empty) {
    $env.HOME
  } else if ($env.USERPROFILE? | default "" | is-not-empty) {
    $env.USERPROFILE
  } else {
    $nu.home-dir
  }
  let sibling = if ($wrapper | is-not-empty) {
    (($wrapper | first | get path) | path dirname | path join "dir_history.py")
  } else {
    ""
  }
  let fallback = ($home | path join ".local" "bin" "dir_history.py")
  let script = if ($sibling != "") and ($sibling | path exists) {
    $sibling
  } else if ($fallback | path exists) {
    $fallback
  } else {
    ""
  }
  let py = (_dir_history_python)
  if ($script != "") and ($py | is-not-empty) {
    return ($py | append $script)
  }
  if ($wrapper | is-not-empty) {
    return [($wrapper | first | get path)]
  }
  error make {msg: "dir-history requires dir_history.py and Python 3."}
}

def _dir_history_record_now [directory: string] {
  try {
    let cmd = (_dir_history_invocation)
    let result = (^($cmd | first) ...($cmd | skip 1) "record" "--" $directory | complete)
    if $result.exit_code != 0 {
      let msg = ($result.stderr | str trim)
      if ($msg != "") { print -e $msg }
    }
  } catch {|error|
    print -e $error.msg
  }
}

# Record in a background job so a busy machine or slow disk never delays the prompt.
# Rapid changes may commit out of order; exiting the shell at once may drop the last visit.
def --env _dir_history_record [directory: string] {
  let previous_status = ($env.LAST_EXIT_CODE? | default 0)
  # --auto-kill: `exit` must not warn about an in-flight record.
  job spawn --auto-kill --description "dir-history record" { _dir_history_record_now $directory } | ignore
  $env.LAST_EXIT_CODE = $previous_status
}

# Replace this module's previous hook, including the legacy JSON writer, on reload.
$env.config.hooks.env_change.PWD = (
  ($env.config.hooks.env_change.PWD? | default [])
  | where {|hook|
    let source = (try { view source $hook } catch { "" })
    $source !~ '_dir_history_(init|record)'
  }
  | append {|before after| _dir_history_record $after }
)

def view-dir-history [] {
  let cmd = (_dir_history_invocation)
  let output = (^($cmd | first) ...($cmd | skip 1) "list" "--json")
  if ($output | str trim | is-empty) { return [] }
  $output | from json
}
alias vh = view-dir-history

def --env cd-dir-history [
  --forget (-f) # Remove selected paths from history only
  --delete (-d) # Confirm moving selected directories to trash
  --prune (-p)  # Remove missing directories from history
] {
  let mode_count = ([$forget $delete $prune] | where {|enabled| $enabled } | length)
  if $mode_count > 1 {
    error make {msg: "Use only one of --forget, --delete, or --prune."}
  }

  let cmd = (_dir_history_invocation)
  let exe = ($cmd | first)
  let base_args = ($cmd | skip 1)

  if $forget or $delete or $prune {
    let flag = if $forget { "--forget" } else if $delete { "--delete" } else { "--prune" }
    # Keep confirmation prompts and stderr connected to the console.
    if $nu.is-interactive {
      ^$exe ...$base_args "pick" $flag
    } else {
      try {
        ^$exe ...$base_args "pick" $flag
      } catch {
        if ($env.LAST_EXIT_CODE? | default 0) not-in [0 130] {
          error make {msg: $"Directory history command failed with status ($env.LAST_EXIT_CODE)."}
        }
      }
    }
    return
  }

  # Keep stderr attached to the console so Windows fzf honors --height instead of falling back to fullscreen.
  # In interactive mode, avoid try/catch around fzf: Windows Ctrl-C sets Nu's interrupt flag, so catching
  # exit 130 causes the next statement to print "Operation interrupted".
  let output = if $nu.is-interactive {
    ^$exe ...$base_args "pick" "--json"
  } else {
    let result = try {
      let out = (^$exe ...$base_args "pick" "--json")
      { exit_code: 0, stdout: $out }
    } catch {
      { exit_code: ($env.LAST_EXIT_CODE? | default 1), stdout: "" }
    }
    if $result.exit_code in [1 130] { return }
    if $result.exit_code != 0 {
      error make {msg: $"dir-history exited with status ($result.exit_code)"}
    }
    $result.stdout
  }

  if ($output | str trim | is-empty) { return }
  let selected = ($output | from json)
  if $selected != null {
    # Match only a Nushell command so Windows does not resolve MSVC cl.exe.
    if (which cl | where type == "custom" | is-not-empty) {
      cl $selected
    } else {
      cd $selected
    }
  }
}

alias ch = cd-dir-history
alias chf = cd-dir-history --forget
alias chd = cd-dir-history --delete
alias chp = cd-dir-history --prune
