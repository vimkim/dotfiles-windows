"""Windows dotfiles diagnostic CLI (fonts via DirectWrite + tool dependencies)."""

from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import re
import shutil
import sys
from typing import Callable

try:
    import winreg
except ImportError:  # pragma: no cover - non-Windows fallback
    winreg = None  # type: ignore[assignment]


WT_FALLBACK_MIN_VERSION = (1, 21, 0, 0)
WT_STORE_SETTINGS_REL = Path(
    "Packages/Microsoft.WindowsTerminal_8wekyb3d8bbwe/LocalState/settings.json"
)
WT_UNPACKAGED_SETTINGS_REL = Path("Microsoft/Windows Terminal/settings.json")
WT_APPMODEL_PACKAGES_KEY = (
    r"Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion"
    r"\AppModel\Repository\Packages"
)
WT_PACKAGE_RE = re.compile(
    r"^Microsoft\.WindowsTerminal(?:Preview)?_(\d+\.\d+\.\d+\.\d+)_",
    re.IGNORECASE,
)

FONT_HINTS: dict[str, str] = {
    "Flog Symbols": (
        "Download FlogSymbols.ttf from https://github.com/rbong/flog-symbols "
        "(required for lazygit detailed commit graph PUA U+F5D0..U+F60D) and "
        "install it for the current user, then restart Windows Terminal."
    ),
    "FlogSymbols": (
        "DirectWrite family name requires a space: use 'Flog Symbols' "
        "(not 'FlogSymbols') in font.face, and install FlogSymbols.ttf from "
        "https://github.com/rbong/flog-symbols."
    ),
    "Maple Mono NF": (
        "Install Maple Mono Nerd Font (e.g. from "
        "https://github.com/subframe7536/maple-font releases) and restart "
        "Windows Terminal."
    ),
    "Jetendard": (
        "Install Jetendard font (e.g. Jetendard-TTF.zip from "
        "https://github.com/kuskhan/jetendard/releases) and restart "
        "Windows Terminal."
    ),
    "D2KodingLigature Nerd Font Propo": (
        "Install D2Coding.zip from Nerd Fonts v3.5+ releases "
        "(https://github.com/ryanoasis/nerd-fonts/releases) and restart "
        "Windows Terminal."
    ),
    "D2CodingLigature Nerd Font Propo": (
        "Install D2Coding.zip from Nerd Fonts v3.4.0 releases "
        "(https://github.com/ryanoasis/nerd-fonts/releases; Nerd Fonts v3.5+ "
        "renamed this family to 'D2KodingLigature Nerd Font Propo') and "
        "restart Windows Terminal."
    ),
}

DEFAULT_FONT_HINT = (
    "Install the missing font family for the current user (or remove it from "
    "Windows Terminal font.face) and restart Windows Terminal."
)

# Tool specs aligned with README.md: (name, tier, winget_id, purpose)
TOOL_SPECS: tuple[tuple[str, str, str, str], ...] = (
    # Required
    ("chezmoi", "required", "twpayne.chezmoi", "deployment"),
    ("git", "required", "Git.Git", "shell helpers, prompt"),
    ("nu", "required", "Nushell.Nushell", "primary shell"),
    ("zellij", "required", "Zellij.Zellij", "terminal workspace"),
    ("fzf", "required", "junegunn.fzf", "interactive pickers"),
    ("starship", "required", "Starship.Starship", "prompt"),
    ("python", "required", "Python.Python.3.12", "shared pickers, listings, Herdr helpers"),
    # Recommended
    ("mise", "recommended", "jdx.mise", "runtime versions"),
    ("atuin", "recommended", "Atuinsh.Atuin", "shell history"),
    ("eza", "recommended", "eza-community.eza", "listings"),
    ("just", "recommended", "Casey.Just", "recipe helpers"),
    ("fd", "recommended", "sharkdp.fd", "file pickers"),
    ("rg", "recommended", "BurntSushi.ripgrep.MSVC", "search"),
    ("fastfetch", "recommended", "Fastfetch-cli.Fastfetch", "interactive banner"),
    ("lazygit", "recommended", "JesseDuffield.lazygit", "Git UI"),
    # Optional
    ("delta", "optional", "dandavison.delta", "enhanced Git pager"),
    ("bat", "optional", "sharkdp.bat", "highlighted previews"),
    ("gh", "optional", "GitHub.cli", "GitHub helpers"),
    ("carapace", "optional", "rsteube.Carapace", "enhanced completion"),
    ("yazi", "optional", "sxyazi.yazi", "file manager"),
    ("zoxide", "optional", "ajeetdsouza.zoxide", "directory jumping"),
    ("herdr-core", "optional", "", "terminal runtime (hc)"),
)

CUSTOM_TOOL_ALIASES: dict[str, tuple[str, ...]] = {
    "herdr-core": ("herdr-core", "hc"),
}

CUSTOM_TOOL_HINTS: dict[str, str] = {
    "herdr-core": (
        'powershell -ExecutionPolicy Bypass -c "irm https://releases.herdr.dev/core/install.ps1 | iex" '
        '(or Desktop App: powershell -ExecutionPolicy Bypass -c "irm https://releases.herdr.dev/app/install.ps1 | iex")'
    ),
}

TIER_TO_STATUS = {
    "required": "err",
    "recommended": "warn",
    "optional": "info",
}

STATUS_LABELS = {
    "ok": "OK",
    "info": "INFO",
    "warn": "WARN",
    "err": "ERR",
}


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


# IID_IDWriteFactory = {b859ee5a-d838-4b5b-a2e8-1adc7d93db48}
_IID_IDWRITE_FACTORY = _GUID(
    0xB859EE5A,
    0xD838,
    0x4B5B,
    (ctypes.c_ubyte * 8)(0xA2, 0xE8, 0x1A, 0xDC, 0x7D, 0x93, 0xDB, 0x48),
)


def _com_call(
    obj_ptr: ctypes.c_void_p,
    vtable_index: int,
    restype: object,
    argtypes: list[object],
    *args: object,
) -> object:
    vtbl = ctypes.cast(
        obj_ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))
    ).contents
    fn_type = ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)
    fn = fn_type(vtbl[vtable_index])
    return fn(obj_ptr, *args)


class DirectWriteFontChecker:
    """Query Windows DirectWrite system font collection for exact family names.

    Avoids GDI EnumFontFamiliesExW's 31-character LF_FACESIZE truncation so
    names like 'D2CodingLigature Nerd Font Propo' resolve accurately.
    """

    def __init__(self) -> None:
        self._factory: ctypes.c_void_p | None = None
        self._collection: ctypes.c_void_p | None = None
        self.available = False
        self.error: str | None = None

        if sys.platform != "win32":
            self.error = "DirectWrite is only available on Windows"
            return

        try:
            dwrite = ctypes.windll.dwrite
            create_factory = dwrite.DWriteCreateFactory
            create_factory.argtypes = [
                ctypes.c_uint,
                ctypes.POINTER(_GUID),
                ctypes.POINTER(ctypes.c_void_p),
            ]
            create_factory.restype = ctypes.c_long

            factory = ctypes.c_void_p()
            # DWRITE_FACTORY_TYPE_SHARED = 0
            hr = create_factory(
                0, ctypes.byref(_IID_IDWRITE_FACTORY), ctypes.byref(factory)
            )
            if hr != 0 or not factory.value:
                self.error = f"DWriteCreateFactory failed (HRESULT {hr:#x})"
                return
            self._factory = factory

            # IDWriteFactory::GetSystemFontCollection (vtable 3)
            collection = ctypes.c_void_p()
            hr = _com_call(
                self._factory,
                3,
                ctypes.c_long,
                [ctypes.POINTER(ctypes.c_void_p), wintypes.BOOL],
                ctypes.byref(collection),
                True,  # checkForUpdates
            )
            if hr != 0 or not collection.value:
                self.error = f"GetSystemFontCollection failed (HRESULT {hr:#x})"
                self.close()
                return
            self._collection = collection
            self.available = True
        except Exception as exc:  # pragma: no cover - defensive runtime guard
            self.error = str(exc)
            self.close()

    def has_family(self, name: str) -> bool:
        if not self.available or self._collection is None:
            raise RuntimeError(self.error or "DirectWrite unavailable")
        idx = wintypes.UINT()
        exists = wintypes.BOOL()
        # IDWriteFontCollection::FindFamilyName (vtable 5)
        hr = _com_call(
            self._collection,
            5,
            ctypes.c_long,
            [
                wintypes.LPCWSTR,
                ctypes.POINTER(wintypes.UINT),
                ctypes.POINTER(wintypes.BOOL),
            ],
            name,
            ctypes.byref(idx),
            ctypes.byref(exists),
        )
        if hr != 0:
            raise RuntimeError(f"FindFamilyName({name!r}) failed (HRESULT {hr:#x})")
        return bool(exists.value)

    def close(self) -> None:
        if self._collection is not None and self._collection.value:
            _com_call(self._collection, 2, wintypes.ULONG, [])
        self._collection = None
        if self._factory is not None and self._factory.value:
            _com_call(self._factory, 2, wintypes.ULONG, [])
        self._factory = None
        self.available = False

    def __enter__(self) -> DirectWriteFontChecker:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


def _strip_jsonc(text: str) -> str:
    """Strip // and /* */ comments and trailing commas while preserving strings."""
    out: list[str] = []
    i = 0
    n = len(text)
    in_string = False
    escape = False

    while i < n:
        ch = text[i]
        if in_string:
            out.append(ch)
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_string = False
            i += 1
            continue

        if ch == '"':
            in_string = True
            out.append(ch)
            i += 1
        elif ch == "/" and i + 1 < n and text[i + 1] == "/":
            i += 2
            while i < n and text[i] not in ("\r", "\n"):
                i += 1
        elif ch == "/" and i + 1 < n and text[i + 1] == "*":
            i += 2
            while i + 1 < n and not (text[i] == "*" and text[i + 1] == "/"):
                i += 1
            i += 2 if i + 1 < n else 1
        else:
            out.append(ch)
            i += 1

    no_comments = "".join(out)

    # Remove trailing commas before } or ] outside strings.
    cleaned: list[str] = []
    i = 0
    n = len(no_comments)
    in_string = False
    escape = False
    while i < n:
        ch = no_comments[i]
        if in_string:
            cleaned.append(ch)
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_string = False
            i += 1
            continue

        if ch == '"':
            in_string = True
            cleaned.append(ch)
            i += 1
        elif ch == ",":
            j = i + 1
            while j < n and no_comments[j] in " \t\r\n":
                j += 1
            if j < n and no_comments[j] in ("}", "]"):
                i += 1
                continue
            cleaned.append(ch)
            i += 1
        else:
            cleaned.append(ch)
            i += 1

    return "".join(cleaned)


def load_jsonc(path: Path) -> dict:
    raw = path.read_text(encoding="utf-8-sig")
    data = json.loads(_strip_jsonc(raw))
    if not isinstance(data, dict):
        raise ValueError(f"Expected JSON object in {path}")
    return data


def find_wt_settings(
    override: str | Path | None = None,
    localappdata: str | Path | None = None,
) -> Path | None:
    if override:
        return Path(override)

    env_override = os.environ.get("DOTFILES_WT_SETTINGS_PATH")
    if env_override:
        return Path(env_override)

    base_str = str(localappdata) if localappdata else os.environ.get("LOCALAPPDATA", "")
    if not base_str:
        return None
    base = Path(base_str)

    store = base / WT_STORE_SETTINGS_REL
    if store.is_file():
        return store

    packages = base / "Packages"
    if packages.is_dir():
        for pkg in sorted(packages.glob("Microsoft.WindowsTerminalPreview_*")):
            candidate = pkg / "LocalState/settings.json"
            if candidate.is_file():
                return candidate

    unpackaged = base / WT_UNPACKAGED_SETTINGS_REL
    if unpackaged.is_file():
        return unpackaged

    return None


def extract_wt_fonts(data: dict) -> tuple[list[str], bool]:
    """Return (ordered_unique_families, uses_fallback_syntax)."""
    profiles = data.get("profiles")
    if not isinstance(profiles, dict):
        return [], False

    raw_faces: list[str] = []
    defaults = profiles.get("defaults")
    if isinstance(defaults, dict):
        font = defaults.get("font")
        if isinstance(font, dict) and isinstance(font.get("face"), str):
            raw_faces.append(font["face"])

    profile_list = profiles.get("list")
    if isinstance(profile_list, list):
        for entry in profile_list:
            if isinstance(entry, dict):
                font = entry.get("font")
                if isinstance(font, dict) and isinstance(font.get("face"), str):
                    raw_faces.append(font["face"])

    seen: set[str] = set()
    families: list[str] = []
    uses_fallback = False

    for face in raw_faces:
        parts = [part.strip() for part in face.split(",") if part.strip()]
        if len(parts) > 1:
            uses_fallback = True
        for part in parts:
            key = part.lower()
            if key not in seen:
                seen.add(key)
                families.append(part)

    return families, uses_fallback


def detect_wt_version() -> tuple[int, int, int, int] | None:
    if winreg is None:
        return None
    best: tuple[int, int, int, int] | None = None
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, WT_APPMODEL_PACKAGES_KEY) as key:
            index = 0
            while True:
                try:
                    subkey = winreg.EnumKey(key, index)
                except OSError:
                    break
                index += 1
                match = WT_PACKAGE_RE.match(subkey)
                if match:
                    version = tuple(int(p) for p in match.group(1).split("."))
                    if len(version) == 4 and (best is None or version > best):
                        best = version  # type: ignore[assignment]
    except OSError:
        return None
    return best


def _is_windows_apps_stub(path: str | None) -> bool:
    if not path:
        return False
    norm = path.replace("/", "\\").lower()
    return "\\microsoft\\windowsapps\\" in norm


def _find_real_python() -> str | None:
    py_launcher = shutil.which("py")
    if py_launcher and not _is_windows_apps_stub(py_launcher):
        return py_launcher
    for name in ("python", "python3"):
        found = shutil.which(name)
        if found and not _is_windows_apps_stub(found):
            return found
    return None


def font_hint(family: str) -> str:
    for known, hint in FONT_HINTS.items():
        if family.lower() == known.lower():
            return hint
    return DEFAULT_FONT_HINT


def _make_check(
    category: str,
    name: str,
    status: str,
    message: str,
    hint: str | None = None,
) -> dict[str, str]:
    item: dict[str, str] = {
        "category": category,
        "name": name,
        "status": status,
        "message": message,
    }
    if hint:
        item["hint"] = hint
    return item


def check_fonts(
    settings_path: Path | None = None,
    *,
    has_font: Callable[[str], bool] | None = None,
    wt_version_fn: Callable[[], tuple[int, int, int, int] | None] | None = None,
) -> list[dict[str, str]]:
    checks: list[dict[str, str]] = []
    if settings_path is None:
        settings_path = find_wt_settings()

    if settings_path is None or not settings_path.is_file():
        checks.append(
            _make_check(
                "fonts",
                "windows-terminal-settings",
                "info",
                "Windows Terminal settings.json not found; skipping font checks.",
            )
        )
        return checks

    try:
        data = load_jsonc(settings_path)
    except Exception as exc:
        checks.append(
            _make_check(
                "fonts",
                "windows-terminal-settings",
                "warn",
                f"Failed to parse {settings_path}: {exc}",
            )
        )
        return checks

    families, uses_fallback = extract_wt_fonts(data)

    get_version = wt_version_fn if wt_version_fn is not None else detect_wt_version
    version = get_version()
    if version is not None:
        version_str = ".".join(str(part) for part in version)
        if uses_fallback and version < WT_FALLBACK_MIN_VERSION:
            checks.append(
                _make_check(
                    "fonts",
                    "windows-terminal-version",
                    "warn",
                    (
                        f"Windows Terminal {version_str} is below 1.21; "
                        "comma-separated fallback fonts in font.face require v1.21+."
                    ),
                    "Update Windows Terminal via Microsoft Store or winget (Microsoft.WindowsTerminal).",
                )
            )
        else:
            checks.append(
                _make_check(
                    "fonts",
                    "windows-terminal-version",
                    "ok",
                    f"Windows Terminal {version_str}",
                )
            )

    if not families:
        checks.append(
            _make_check(
                "fonts",
                "windows-terminal-fonts",
                "info",
                f"No font.face entries configured in {settings_path}.",
            )
        )
        return checks

    def _run_with_checker(checker_fn: Callable[[str], bool]) -> None:
        for family in families:
            if checker_fn(family):
                checks.append(
                    _make_check(
                        "fonts",
                        family,
                        "ok",
                        f"Installed ({family})",
                    )
                )
            else:
                checks.append(
                    _make_check(
                        "fonts",
                        family,
                        "warn",
                        f"Windows Terminal font not installed: {family}",
                        font_hint(family),
                    )
                )

    if has_font is not None:
        _run_with_checker(has_font)
        return checks

    with DirectWriteFontChecker() as dw:
        if not dw.available:
            checks.append(
                _make_check(
                    "fonts",
                    "directwrite",
                    "warn",
                    f"DirectWrite font check unavailable: {dw.error}",
                )
            )
            return checks
        _run_with_checker(dw.has_family)

    return checks


def check_tools(
    *,
    which_fn: Callable[[str], str | None] | None = None,
    find_python_fn: Callable[[], str | None] | None = None,
) -> list[dict[str, str]]:
    resolver = which_fn if which_fn is not None else shutil.which
    python_resolver = find_python_fn if find_python_fn is not None else _find_real_python
    checks: list[dict[str, str]] = []

    for name, tier, winget_id, purpose in TOOL_SPECS:
        if name == "python":
            resolved = python_resolver()
        elif name in CUSTOM_TOOL_ALIASES:
            resolved = None
            for candidate in CUSTOM_TOOL_ALIASES[name]:
                resolved = resolver(candidate)
                if resolved:
                    break
        else:
            resolved = resolver(name)
        if resolved:
            checks.append(
                _make_check(
                    "tools",
                    name,
                    "ok",
                    f"{tier}: found ({resolved})",
                )
            )
        else:
            status = TIER_TO_STATUS[tier]
            hint = (
                f"winget install --id {winget_id} --exact"
                if winget_id
                else CUSTOM_TOOL_HINTS.get(name, f"Install {name} ({purpose})")
            )
            checks.append(
                _make_check(
                    "tools",
                    name,
                    status,
                    f"{tier}: missing ({purpose})",
                    hint,
                )
            )

    return checks


def summarize(checks: list[dict[str, str]]) -> dict[str, int]:
    counts = {"ok": 0, "info": 0, "warn": 0, "err": 0}
    for item in checks:
        status = item.get("status", "info")
        if status in counts:
            counts[status] += 1
    return counts


def format_human(checks: list[dict[str, str]], *, quiet_ok: bool = False) -> str:
    lines: list[str] = []
    for item in checks:
        status = item["status"]
        if quiet_ok and status in ("ok", "info"):
            continue
        label = STATUS_LABELS.get(status, status.upper())
        lines.append(f"[{label}] {item['message']}")
        hint = item.get("hint")
        if hint and status in ("warn", "err", "info"):
            lines.append(f"       {hint}")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dotfiles-doctor",
        description="Check Windows Terminal fonts (DirectWrite) and dotfiles CLI dependencies.",
    )
    parser.add_argument(
        "--fonts",
        action="store_true",
        help="Run only Windows Terminal version and font checks.",
    )
    parser.add_argument(
        "--tools",
        action="store_true",
        help="Run only CLI tool dependency checks.",
    )
    parser.add_argument(
        "--settings",
        default=None,
        help="Override Windows Terminal settings.json path.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Output structured JSON report.",
    )
    parser.add_argument(
        "--warn-only",
        action="store_true",
        help="Always exit 0 even when warnings or errors are reported.",
    )
    parser.add_argument(
        "--quiet-ok",
        action="store_true",
        help="Suppress [OK] and [INFO] lines in human output.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    run_fonts = args.fonts or not args.tools
    run_tools = args.tools or not args.fonts

    checks: list[dict[str, str]] = []
    if run_fonts:
        settings_path = find_wt_settings(override=args.settings)
        checks.extend(check_fonts(settings_path))
    if run_tools:
        checks.extend(check_tools())

    summary = summarize(checks)
    has_issues = (summary["warn"] + summary["err"]) > 0
    overall = "err" if summary["err"] > 0 else ("warn" if summary["warn"] > 0 else "ok")

    if args.as_json:
        print(
            json.dumps(
                {"status": overall, "checks": checks, "summary": summary},
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        output = format_human(checks, quiet_ok=args.quiet_ok)
        if output:
            print(output)

    if args.warn_only:
        return 0
    return 1 if has_issues else 0


if __name__ == "__main__":
    raise SystemExit(main())
