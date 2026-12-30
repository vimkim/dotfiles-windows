<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="./assets/readme/hero-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="./assets/readme/hero-light.svg">
    <img src="./assets/readme/hero-light.svg" width="100%" alt="vimkim/dotfiles-windows: chezmoi로 관리하는 네이티브 Windows dotfiles">
  </picture>
</p>

<p align="center"><a href="./README.md">English</a> · <strong>한국어</strong></p>

[chezmoi](https://www.chezmoi.io/)로 관리하는 Windows 네이티브 dotfiles 저장소입니다. Bash나 WSL 없이 Windows 경로, 셸 도우미, 자격 증명, 터미널 동작을 그대로 유지하며, Linux 자매 저장소 [vimkim/dotfiles](https://github.com/vimkim/dotfiles)는 설계 참고용으로만 둡니다.

## 동작 방식

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="./assets/readme/how-it-works-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="./assets/readme/how-it-works-light.svg">
    <img src="./assets/readme/how-it-works-light.svg" width="100%" alt="vimkim/dotfiles-windows 구조도: chezmoi modify 템플릿, ignore 가드, Windows 셸 대상, .cmd·Python 도우미, Herdr 네임드 파이프, dotfiles-doctor">
  </picture>
</p>

`.chezmoi.toml.tmpl`이 POSIX `cat` 페이저를 비활성화하므로 `chezmoi diff`와 `chezmoi apply`가 Windows에서 바로 동작합니다. `modify_dot_gitconfig`와 `modify_*settings.json` 템플릿은 머신별 키와 도우미를 보존한 채 공용 기본값만 병합하고, `.chezmoiignore`는 문서, 테스트, Zellij 런타임 락 파일을 제외합니다. Python과 `.cmd` 도우미는 Nushell·PowerShell에서 직접 실행되며, `dotfiles-doctor`와 글꼴 검사 훅이 DirectWrite 글꼴과 설치된 CLI를 확인합니다.

## 빠른 시작

전체 부트스트랩과 문제 해결 절차는 [docs/installation.md](docs/installation.md)에 있습니다. 새 Windows PC에서는 아래 순서로 시작합니다.

```powershell
Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned -Force
chezmoi init https://github.com/vimkim/dotfiles-windows.git
dotfiles-doctor --tools
```

초기화 전에 확인해야 할 항목:

1. **Smart App Control**: `HKLM:\SYSTEM\CurrentControlSet\Control\CI\Policy\VerifiedAndReputablePolicyState` 값이 `0`인지 확인합니다. `1`이면 Windows가 서명되지 않은 `chezmoi.exe`와 `nu.exe` 실행을 막습니다.
2. **기존 Linux 복제본**: `%USERPROFILE%\.local\share\chezmoi`가 이미 `vimkim/dotfiles`를 가리키면 해당 복제본과 `%USERPROFILE%\.config\chezmoi\chezmoistate.boltdb`를 먼저 백업합니다.
3. **페이저 재정의**: 이전 `chezmoi.toml`이 `.chezmoi.toml.tmpl` 설정을 덮어쓰면 `chezmoi diff`와 `chezmoi apply --verbose`에 `--use-builtin-diff --no-pager`를 넘깁니다.

## 안전한 적용 흐름과 매핑

`chezmoi apply --force`, 전체 적용, 디렉터리·글롭 대상 적용을 피하고 항상 정확한 단일 파일만 비교·검증·적용합니다. 관련 없는 기존 드리프트는 보존하고 보고합니다.

```powershell
$sourceCheckout = (Get-Location).Path
chezmoi --source $sourceCheckout diff -- "$env:APPDATA\nushell\config.nu"
nu --no-config-file -c "nu-check .\AppData\Roaming\nushell\config.nu"
chezmoi --source $sourceCheckout apply -- "$env:APPDATA\nushell\config.nu"
nu --login -c "exit"
chezmoi --source $sourceCheckout diff -- "$env:APPDATA\nushell\config.nu"
```

주요 소스-대상 매핑:

| 소스 | 대상 |
| --- | --- |
| `AppData/Roaming/nushell` | `%APPDATA%\nushell` |
| `AppData/Roaming/herdr/config.toml` | `%APPDATA%\herdr\config.toml` |
| `AppData/Roaming/zellij/config` | `%APPDATA%\zellij\config` |
| `Documents/PowerShell` | `%USERPROFILE%\Documents\PowerShell` |
| `dot_config` | `%USERPROFILE%\.config` |
| `modify_dot_gitconfig` | `%USERPROFILE%\.gitconfig` (Windows `gh auth setup-git` 도우미 보존) |
| `dot_wezterm.lua` | `%USERPROFILE%\.wezterm.lua` |

## 에이전트 지침과 Antigravity CLI

Windows 지침은 네이티브 경로, PowerShell·Nushell 문법, 선택형 스킬·도구, 숨김 백그라운드 도우미를 기준으로 작성합니다. Nushell 임포트는 파싱 시점에 실제 존재하는 파일이나 `null`을 골라야 합니다. 루트 `AGENTS.md`와 `CLAUDE.md`는 저장소 전용 지침이고, `docs/agents/` 문서는 홈 디렉터리에 배포하지 않습니다.

| 소스 | 대상 |
| --- | --- |
| `dot_codex/AGENTS.md` | `%USERPROFILE%\.codex\AGENTS.md` |
| `dot_claude/CLAUDE.md.tmpl` | `%USERPROFILE%\.claude\CLAUDE.md` |
| `dot_gemini/AGENTS.md.tmpl` | `%USERPROFILE%\.gemini\AGENTS.md` |
| `AppData/Roaming/nushell/AGENTS.md` | `%APPDATA%\nushell\AGENTS.md` |
| `AppData/Roaming/nushell/CLAUDE.md.tmpl` | `%APPDATA%\nushell\CLAUDE.md` |

지침을 바꾼 뒤에는 `chezmoi --source <checkout> cat -- <target>`으로 결과를 확인하고, `chezmoi --source <checkout> managed --path-style absolute`로 목록을 점검한 다음 파일별로 적용해 빈 diff를 확인합니다. 전역 지침 수정 후에는 Codex 세션을 새로 엽니다. `CODEX_HOME`을 별도로 지정하면 `%USERPROFILE%\.codex` 대신 해당 경로를 씁니다.

공용 Antigravity CLI(`agy`) 설정:

| 소스 | 대상 | 용도 |
| --- | --- | --- |
| `dot_gemini/AGENTS.md.tmpl` | `%USERPROFILE%\.gemini\AGENTS.md` | 전역 에이전트 지침 |
| `dot_gemini/antigravity-cli/modify_private_settings.json` | `%USERPROFILE%\.gemini\antigravity-cli\settings.json` | 머신별 키(`trustedWorkspaces`, `gcp`)는 유지하고 공용 기본값(`altScreenMode`, `effort`, `model`, `statusLine`, `toolPermission`)만 병합 |
| `dot_gemini/antigravity-cli/statusline.py`, `statusline.cmd` | `%USERPROFILE%\.gemini\antigravity-cli\statusline.*` | 네이티브 Python 상태 줄(모델, cwd·브랜치·캐시된 PR, 컨텍스트 막대, 쿼터 카운트다운, 활성 서브에이전트·작업) |
| `dot_gemini/config/rules/pstack-models.md` | `%USERPROFILE%\.gemini\config\rules\pstack-models.md` | Antigravity 하이브리드 pstack 모델 규칙 |
| `dot_gemini/config/skills.json.tmpl` | `%USERPROFILE%\.gemini\config\skills.json` | 공용 `~/.agents/skills` 항목 |
| `dot_local/bin/ay.py`, `ay.cmd` | `%USERPROFILE%\.local\bin\ay.*` | `agy --dangerously-skip-permissions` 래퍼(`--help`, `--version`, `--`) |

## Herdr와 셸 도우미

### Herdr 연동

새 Windows 환경은 이전 `herdr` TUI 대신 **`herdr-core` (`hc`)**를 씁니다. Windows x64에서 관리자 권한 없이 `powershell -ExecutionPolicy Bypass -c "irm https://releases.herdr.dev/core/install.ps1 | iex"`로 `%LOCALAPPDATA%\Programs\herdr-core`에 설치하고 `hc update`로 갱신합니다. `AppData/Roaming/herdr/config.toml`과 `herdr_*.py`, `herdr.nu`는 Python 표준 라이브러리와 Windows 네임드 파이프를 쓰는 기존 `herdr` TUI 세션용으로 유지합니다. 로그와 저널은 `%LOCALAPPDATA%\herdr-tab-status\<socket-hash>`에 쌓입니다.

| 동작 | 단축키 |
| --- | --- |
| 워크스페이스 선택 / 이동 / 생성 | `Alt+w` / `Alt+g` (`Ctrl+a g`) / `Alt+c` |
| 이전 / 다음 워크스페이스 | `Alt+p` / `Alt+n`, 또는 `Alt+Up` / `Alt+Down` |
| 주의가 필요한 이전 / 다음 워크스페이스 | `Alt+u` / `Alt+o` |
| 워크스페이스 번호 선택 | `Alt+1..9` |
| 워크스페이스 위 / 아래 이동 | `Alt+Shift+p` / `Alt+Shift+n`, 또는 `Alt+Shift+Up` / `Alt+Shift+Down` |
| 워크스페이스 / 탭 / 패널 닫기 | `Ctrl+a Shift+d` / `Ctrl+a Shift+x` / `Ctrl+a x` |
| 새 탭 / 탭 이름 변경 | `Alt+t` / `Alt+Shift+t` |
| 이전 / 다음 탭 | `Alt+h` / `Alt+i`, 또는 `Alt+Left` / `Alt+Right` |
| 탭 번호 선택 | `Alt+Shift+1..9` |
| 탭 왼쪽 / 오른쪽 이동 | `Alt+Shift+h` / `Alt+Shift+i` |
| 현재 위치 복사 팝업 | `Ctrl+a y` |
| 분할 / 확대 | `Alt+v` / `Alt+f` |
| 클라이언트 설정 다시 읽기 | `Ctrl+a` 다음 `Shift+r` |

기존 Herdr Nushell 패널 내부 명령:

```nu
herdr-tab-status preview
herdr-tab-status start
herdr-tab-status stop
herdr-attention list
herdr-location
herdr-label-agents
```

도우미(`herdr_api.py`, `herdr_move_workspace.py`, `herdr_tab_status.py`, `herdr_attention.py`, `herdr_location.py`, `herdr_label_agents.py` 및 `.cmd` 래퍼)를 교체할 때는 실행 중인 리포터를 먼저 멈춘 뒤 각 파일과 `herdr.nu`, `config.nu`, `config.toml`을 하나씩 적용합니다.

### 셸 도우미

`dot_local/bin`의 `.cmd` 진입점은 Microsoft Store `python` 별칭을 피하려고 `py` 런처를 우선 사용해 Python을 호출하거나 `nu --no-config-file`을 직접 실행합니다. 공백과 유니코드 경로가 깨지지 않도록 JSON 또는 NUL 구분 레코드로 경로를 넘깁니다.

| 명령 | 동작 |
| --- | --- |
| `c`, `cv`, `cl` | 바로 아래 디렉터리를 골라 이동한 뒤 나열합니다. 경로를 직접 주면 곧바로 이동합니다. |
| `ai [ARGS...]` | 바이패스 모드로 Claude Code 실행(`claude --dangerously-skip-permissions`). |
| `cx [ARGS...]` | 바이패스 모드로 Codex 실행(`codex --dangerously-bypass-approvals-and-sandbox`). |
| `cz QUERY`, `cxx QUERY` | zoxide 대화형 선택기 또는 현재 트리 재귀 디렉터리 선택기. |
| `vc`, `vv` | Nu, `pwsh`, `powershell` 공용 Python 파일 선택기(`vc.cmd`/`vc.py`). 기본으로 숨김·gitignored 파일 포함(`-d 1`). |
| `cf QUERY` | 파일을 재귀적으로 골라 해당 파일의 디렉터리로 이동합니다. |
| `l`, `sl`, `ls-one-page` | 숨김 파일 포함, 최신 수정순 상세 그리드를 터미널 높이 70% 안에 표시합니다. |
| `ls-full`, `lsf`, `ll`, `ezam` | 제한 없는 전체 그리드(`ls-full`/`lsf`) 또는 자동 페이징 상세 목록(`ll`/`ezam`). |
| `ls-by-name`, `ls-by-size`, `ls-by-time`, `ls-by-extension` | 정렬된 상세 목록(`-r` 역순, `--no-pager` 직접 출력). |
| `ls-tree`, `ls-dirs`, `ls-files` | 2단계 트리, 디렉터리 전용, 파일 전용 프리셋. |
| `ji`, `n`, `jj`, `nn`, `jc`, `ni` | Just 레시피를 골라 Nu 프롬프트에 `just <recipe>`를 붙여 넣습니다(`ni`는 `./.just/justfile`). |
| `find-project`, Nu의 `fp` | `~/gh`, `~/temp`, `~/tmp` 아래 프로젝트 검색(`--depth`, `FIND_PROJECT_ROOTS`). |
| Nu의 `dv`, `dn` | Git 리비전을 골라 Diffview(`-w`, `-3 BASE TARGET`) 또는 diffnav/less(`GIT_DIFFNAV_PAGER`) 실행. |
| `re`, `rerun-on-enter` | Enter를 누를 때마다 명령을 다시 실행합니다(`q` 종료). |
| `dotfiles-doctor` | DirectWrite로 Windows Terminal 글꼴(`--fonts`)과 CLI 도구(`--tools`, `--json`, `--warn-only`, `--quiet-ok`)를 점검합니다. |
| Nu의 `exec-nu` | Windows 레지스트리에서 최신 Machine·User `Path`를 다시 읽어 Nushell을 재시작합니다. |

Nu에서는 `cl --query NAME`, `cf --no-ignore --no-hidden`으로 검색 옵션을 바꾸며, PowerShell은 `-Query`, `-MaxDepth`, `-NoIgnore`, `-NoHidden`을 씁니다. `vc`는 `-d`/`--max-depth`, `--no-hidden`, `--no-ignore`, `--respect-ignore`를 지원합니다. 생성된 `mise.nu`, `zoxide.nu`, `carapace.nu`는 머신별 로컬 파일로 유지합니다.

## 의존성

패키지 ID는 `winget install --id <ID> --exact` 기준입니다. 권장·선택 도구가 없어도 관련 기능만 비활성화됩니다.

| 등급 | 도구 | 권장 winget ID | 사용처 | 점검 명령 |
| --- | --- | --- | --- | --- |
| 필수 | chezmoi | `twpayne.chezmoi` | 배포 | `chezmoi doctor` |
| 필수 | Git | `Git.Git` | 셸 도우미, 프롬프트 | `git --version` |
| 필수 | Nushell | `Nushell.Nushell` | 기본 셸 | `nu -c "version"` |
| 필수 | Zellij | `Zellij.Zellij` | 터미널 워크스페이스 | `zellij --version` |
| 필수 | fzf | `junegunn.fzf` | 대화형 선택기 | `fzf --version` |
| 필수 | Starship | `Starship.Starship` | 프롬프트 | `starship --version` |
| 필수 | Python 3 | `Python.Python.3.12` | 공용 선택기, 목록, Herdr 도우미 | `py -3 --version` |
| 권장 | mise | `jdx.mise` | 런타임 버전(Go, Node, Python; Rust는 `rustup` 사용) | `mise doctor` |
| 권장 | Atuin | `Atuinsh.Atuin` | 셸 히스토리 | `atuin --version` |
| 권장 | eza | `eza-community.eza` | 목록 출력 | `eza --version` |
| 권장 | Just | `Casey.Just` | 레시피 도우미 | `just --version` |
| 권장 | fd | `sharkdp.fd` | 파일 선택기 | `fd --version` |
| 권장 | ripgrep | `BurntSushi.ripgrep.MSVC` | 검색 | `rg --version` |
| 권장 | Fastfetch | `Fastfetch-cli.Fastfetch` | 대화형 배너 | `fastfetch --version` |
| 권장 | lazygit | `JesseDuffield.lazygit` | Git UI | `lazygit --version` |
| 권장 | Neovim | `Neovim.Neovim` | 기본 `EDITOR` | `nvim --version` |
| 선택 | Delta | `dandavison.delta` | Git 페이저 | `delta --version` |
| 선택 | bat | `sharkdp.bat` | 구문 강조 미리보기 | `bat --version` |
| 선택 | GitHub CLI | `GitHub.cli` | GitHub 도우미 | `gh --version` |
| 선택 | Carapace | `rsteube.Carapace` | 자동완성 | `carapace --version` |
| 선택 | Yazi | `sxyazi.yazi` | 파일 매니저 | `yazi --version` |
| 선택 | zoxide | `ajeetdsouza.zoxide` | 디렉터리 이동 | `zoxide --version` |
| 선택 | herdr-core (`hc`) | `irm https://releases.herdr.dev/core/install.ps1 \| iex` | 터미널 런타임(이전 `herdr` 대체) | `herdr-core --version` |
| 선택 | PSFzf | PowerShell Gallery | PowerShell 퍼지 바인딩 | `Get-Module -ListAvailable PSFzf` |
| 선택 | oh-my-posh | `JanDeDobbeleer.OhMyPosh` | 대체 PowerShell 프롬프트 | `oh-my-posh version` |

Zellij 설정 디렉터리를 적용할 때 받는 고정 버전 WebAssembly 플러그인 2개를 빼면, 이 저장소는 적용 과정에서 패키지나 글꼴을 설치하지 않습니다. `.chezmoiscripts/run_onchange_after_check-wt-fonts.ps1.tmpl`은 누락된 Windows Terminal 글꼴이 있으면 적용을 실패시키지 않고 경고만 남기며, `dotfiles-doctor --fonts`로 언제든 다시 검사할 수 있습니다. Claude Zellij 레이아웃은 `claude` 명령을 선택 사항으로 취급합니다.

## 개발과 라이선스

PowerShell에서 단위 테스트와 Herdr 설정 검사를 실행합니다.

```powershell
python -X utf8 -m unittest tests.test_herdr_tab_status tests.test_herdr_move_workspace tests.test_herdr_helpers tests.test_agy_settings tests.test_windows_helpers tests.test_dotfiles_doctor -q
$env:HERDR_CONFIG_PATH = "$PWD\AppData\Roaming\herdr\config.toml"
herdr config check
```

`동작 방식` 다이어그램은 `assets/readme/source/how-it-works.json`에서 Archify로 생성합니다.

```powershell
node "$env:USERPROFILE\.agents\skills\archify\bin\archify.mjs" finalize architecture assets/readme/source/how-it-works.json "$env:TEMP\how-it-works.html" --repo-root . --quality showcase --json
Remove-Item -Force -ErrorAction SilentlyContinue assets/readme/how-it-works-light.svg, assets/readme/how-it-works-dark.svg
node "$env:USERPROFILE\.agents\skills\archify\bin\export-svg.mjs" "$env:TEMP\how-it-works.html" assets/readme/how-it-works-light.svg light
node "$env:USERPROFILE\.agents\skills\archify\bin\export-svg.mjs" "$env:TEMP\how-it-works.html" assets/readme/how-it-works-dark.svg dark
```

이 저장소에는 별도 `LICENSE` 파일이 없으며, 모든 권리는 저장소 작성자에게 있습니다.
