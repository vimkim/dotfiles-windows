const preview_script = path self picker-preview.nu
const fzf_runner = path self picker_fzf.py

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
  require python
  if ($records | is-empty) { return null }
  let rows = ($records | enumerate | each {|row|
    let label = ($row.item.label | str replace --all (char nl) " " | str replace --all (char cr) " ")
    $"($row.index)(char tab)($label)"
  } | str join (char nl))
  # fzf recognizes CMD through SHELL; an explicit --with-shell value bypasses
  # its Windows command/placeholder quoting. Clear any inherited override.
  let args = ["--ansi" "--no-multi" "--no-print-query" "--no-expect" "--no-sort" "--height=60%" "--reverse"
    "--delimiter" (char tab) "--with-nth=2.." "--accept-nth=1" "--query" $query "--prompt" $prompt
    "--with-shell=" "--preview-window=right:60%,wrap" "--bind=ctrl-/:toggle-preview"]
  let args = if $name_only { $args | append "--nth=1" } else { $args }
  let payload = ({
    records: $records
    rows: $rows
    nu_exe: $nu.current-exe
    preview_script: $preview_script
    fzf_args: $args
  } | to json --raw)
  # Keep stderr attached to the console so Windows fzf honors --height instead of falling back to fullscreen.
  # Delegate temp JSON cleanup to Python and avoid try/catch here so Ctrl-C unwinds cleanly without "Operation interrupted".
  let stdout = ($payload | ^python -X utf8 $fzf_runner)
  let trimmed = ($stdout | str trim)
  if ($trimmed | is-empty) { return null }
  let index = ($trimmed | into int)
  if $index < 0 or $index >= ($records | length) { error make {msg: "fzf returned an invalid selection."} }
  $records | get $index
}
