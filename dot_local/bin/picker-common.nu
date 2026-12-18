const preview_script = path self picker-preview.nu

export def require [command: string] {
  if (which $command | is-empty) { error make {msg: $"($command) is required for this helper."} }
}

export def checked [args: list<string>] {
  let command = $args.0
  require $command
  let result = (do { ^$command ...($args | skip 1) } | complete)
  if $result.exit_code != 0 { error make {msg: ($result.stderr | str trim)} }
  $result.stdout
}

export def quote-nu [value: string] { $value | to json --raw }

export def pick-record [records: list<record>, query: string = "", prompt: string = "pick> ", --name-only] {
  require fzf
  if ($records | is-empty) { return null }
  let temporary = (mktemp --suffix .json)
  $records | save --force $temporary
  let rows = ($records | enumerate | each {|row|
    let label = ($row.item.label | str replace --all (char nl) " " | str replace --all (char cr) " ")
    $"($row.index)(char tab)($label)"
  } | str join (char nl))
  # Generated indices enter cmd.exe. Ref names and paths remain JSON data.
  let preview = $'"($nu.current-exe)" --no-config-file "($preview_script)" "($temporary)" {1}'
  # fzf recognizes CMD through SHELL; an explicit --with-shell value bypasses
  # its Windows command/placeholder quoting. Clear any inherited override.
  let args = ["--ansi" "--no-multi" "--no-print-query" "--no-expect" "--no-sort" "--height=60%" "--reverse"
    "--delimiter" (char tab) "--with-nth=2.." "--accept-nth=1" "--query" $query "--prompt" $prompt
    "--with-shell=" "--preview" $preview "--preview-window=right:60%,wrap" "--bind=ctrl-/:toggle-preview"]
  let args = if $name_only { $args | append "--nth=1" } else { $args }
  # Keep stderr attached to the console so Windows fzf honors --height instead of falling back to fullscreen.
  let result = try {
    let stdout = (with-env {SHELL: cmd.exe} { $rows | ^fzf ...$args })
    { exit_code: 0, stdout: $stdout, err_msg: "" }
  } catch {|error|
    { exit_code: $env.LAST_EXIT_CODE, stdout: "", err_msg: $error.msg }
  }
  rm --force --permanent $temporary
  if $result.exit_code in [1 130] { return null }
  if $result.exit_code != 0 {
    let msg = if ($result.err_msg | str trim | is-not-empty) { $result.err_msg } else { $"fzf exited with status ($result.exit_code)" }
    error make {msg: $msg}
  }
  if ($result.err_msg | str trim | is-not-empty) { error make {msg: $result.err_msg} }
  let index = ($result.stdout | str trim | into int)
  if $index < 0 or $index >= ($records | length) { error make {msg: "fzf returned an invalid selection."} }
  $records | get $index
}
