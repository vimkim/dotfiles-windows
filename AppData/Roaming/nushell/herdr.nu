# New Herdr panes share one background reporter per session. Python is optional;
# skip Windows' App Installer alias when no actual Python is installed.
if (($env.HERDR_ENV? | default "") == "1") and (($env.HERDR_SOCKET_PATH? | default "") != "") {
  let python = (which python | where {|cmd| not ($cmd.path | str contains '\Microsoft\WindowsApps\') })
  let reporter = ($nu.home-dir | path join ".local" "bin" "herdr_tab_status.py")
  if ($python | is-not-empty) and ($reporter | path exists) {
    let executable = ($python | first | get path)
    try { do { ^$executable -X utf8 $reporter start } | complete | ignore } catch { }
  }
}

# Launch hc-tui with its dedicated config (%APPDATA%\hc-tui\config.toml)
# while preserving an explicit caller-supplied HERDR_CONFIG_PATH.
def --wrapped hc-tui [...args] {
  let appdata = ($env.APPDATA? | default ($nu.home-dir | path join "AppData" "Roaming"))
  let cfg = ($appdata | path join "hc-tui" "config.toml")
  let local_exe = ($nu.home-dir | path join ".local" "bin" "hc-tui.exe")
  let exe = if ($local_exe | path exists) { $local_exe } else { "hc-tui.exe" }
  if (($env.HERDR_CONFIG_PATH? | default "") == "") and ($cfg | path exists) {
    with-env { HERDR_CONFIG_PATH: $cfg } { ^$exe ...$args }
  } else {
    ^$exe ...$args
  }
}
