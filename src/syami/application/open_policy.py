"""Opening files from results: normal, risky, blocked (D-083; ASSISTANT_TASKS_MODELS §5.5; D-099).

**D-099, reviewed by the owner on 2026-12-05.** Nothing here is a security guarantee, and confirming a risky
file never makes it "safe" (D-083).

Risky (opens only after an explicit yes typed right after the warning; Show in File Explorer is offered):
every extension in `RISKY_EXTENSIONS`. Each has its own warning (`WARNING_OF`): what opening it can lead to,
never a claim that opening it necessarily runs its contents.

Blocked (never launched; Show in File Explorer offered where it is safe to):
- the file is not provably the indexed document (checked by the session: volume serial + file index; a
  document with no recorded identity is refused, never assumed to match);
- a device path, or a folder;
- a name containing bidirectional or direction-control characters, **whatever its extension**;
- a risky extension right after a document-like suffix ("invoice.pdf.exe", "photo.jpg.svg"), ignoring spaces
  and dots padded between them;
- a risky file whose Mark of the Web is zone 3 (internet) or 4 (restricted), **or whose Mark of the Web
  stream exists but cannot be read or parsed** (fail closed). A volume that cannot hold the stream (FAT,
  exFAT) has no mark; a volume whose capabilities cannot be read is treated as unreadable.

Everything else is normal and opens with its registered default application through the Windows API
(`ShellExecuteExW`, default verb, the resolved path only). No shell command is generated.
"""
from __future__ import annotations

from dataclasses import dataclass
import os

# Warning meanings (consequences), plain enough for anyone. Each risky extension has exactly one.
WARNINGS = {
    "program": "it is a program or installer: opening it can run it and change your computer",
    "script": "it is a script: opening it can run commands",
    "shortcut": "it is a shortcut: it can point to and start any program",
    "macro": "it can contain macros that run when it opens",
    "disk_image": "opening it makes Windows mount it as a drive",
    "system_settings": "it can change system or internet settings",
    "certificate": "it can install a security certificate that changes what your computer trusts",
    "help": "it is a compiled help file that can run embedded scripts or programs",
    "database": "it is a database that can contain macros or code that run when it opens",
    "windows_update": "it can install Windows updates and change system components",
    "app_installer": "it can start installing an app",
    "diagnostic": "it can launch Windows diagnostic tools that may make system changes",
    "system_package": "it is a Windows package or image that can contain system components",
    "java": "it can launch a Java application",
    "web": "it can contain active web content, including scripts, that runs in your browser",
}

_GROUPS: dict[str, tuple[str, ...]] = {
    "program": (".exe", ".com", ".scr", ".pif", ".msi", ".msp", ".mst", ".msix", ".msixbundle", ".appx",
                ".appxbundle", ".application", ".appref-ms", ".gadget", ".jar", ".xbap", ".xll"),
    "script": (".bat", ".cmd", ".vb", ".vbs", ".vbe", ".js", ".jse", ".ws", ".wsf", ".wsc", ".wsh", ".ps1", ".ps1xml",
               ".ps2", ".ps2xml", ".psc1", ".psc2", ".psm1", ".psd1", ".msh", ".msh1", ".msh2", ".mshxml", ".msh1xml",
               ".msh2xml", ".hta", ".sct", ".shb", ".shs", ".py", ".pyw", ".pyz", ".rb", ".pl", ".sh"),
    "shortcut": (".lnk", ".url", ".scf", ".settingcontent-ms", ".library-ms", ".search-ms", ".website", ".grp"),
    "macro": (".docm", ".dotm", ".xlsm", ".xltm", ".xlam", ".pptm", ".potm", ".ppam", ".ppsm", ".sldm"),
    "disk_image": (".iso", ".img", ".vhd", ".vhdx"),
    "system_settings": (".reg", ".inf", ".cpl", ".msc", ".mmc", ".ins", ".isp"),
    "certificate": (".cer", ".crt", ".der"),
    "help": (".chm", ".hlp"),
    "database": (".mdb", ".accdb", ".mde", ".accde", ".ade", ".adp", ".mda", ".mdz"),
    # Added by the owner's D-099 review (2026-12-05).
    "windows_update": (".msu",),
    "app_installer": (".appinstaller",),
    "diagnostic": (".diagcab",),
    "system_package": (".cab", ".wim"),
    "java": (".jnlp",),
    "web": (".svg", ".html", ".htm"),
}
WARNING_OF: dict[str, str] = {ext: group for group, exts in _GROUPS.items() for ext in exts}
RISKY_EXTENSIONS = frozenset(WARNING_OF)
# Suffixes that make a name look like a harmless document. `.html` and `.htm` stay here although they are now
# risky themselves: "report.html.exe" is still a disguise.
DOCUMENT_LOOKING = frozenset({".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".txt", ".jpg", ".jpeg",
                              ".png", ".gif", ".mp3", ".mp4", ".zip", ".rtf", ".csv", ".htm", ".html"})
DIRECTION_CONTROLS = frozenset({"‪", "‫", "‬", "‭", "‮", "⁦", "⁧", "⁨",
                                "⁩", "‎", "‏"})
CONSEQUENCES = WARNINGS  # kept for readers of the earlier name


@dataclass(frozen=True)
class OpenDecision:
    category: str  # normal | risky | blocked
    extension: str
    reason: str | None = None  # risky: the potential consequence; blocked: why


@dataclass(frozen=True)
class MarkOfTheWeb:
    state: str  # absent | zone | unreadable
    zone: int | None = None


FILE_NAMED_STREAMS = 0x00040000


def _supports_named_streams(path: str) -> bool | None:
    """Whether the volume holding `path` can store a Mark of the Web stream; None if it cannot be read."""
    if os.name != "nt":
        return None
    import ctypes
    from ctypes import wintypes as wt

    from syami.infrastructure.filesystem.operations import volume_root

    try:
        root = volume_root(path)
    except OSError:
        return None
    flags = wt.DWORD()
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GetVolumeInformationW.argtypes = [wt.LPCWSTR, wt.LPWSTR, wt.DWORD, ctypes.POINTER(wt.DWORD),
                                               ctypes.POINTER(wt.DWORD), ctypes.POINTER(wt.DWORD), wt.LPWSTR, wt.DWORD]
    kernel32.GetVolumeInformationW.restype = wt.BOOL
    if not kernel32.GetVolumeInformationW(root, None, 0, None, None, ctypes.byref(flags), None, 0):
        return None
    return bool(flags.value & FILE_NAMED_STREAMS)


def mark_of_the_web(path: str) -> MarkOfTheWeb:
    """The file's Zone.Identifier stream: absent, a valid zone (0-4), or unreadable/malformed. Never reports
    an unreadable stream as absent."""
    try:
        with open(path + ":Zone.Identifier", "rb") as handle:
            raw = handle.read(64 * 1024)
    except FileNotFoundError:
        return MarkOfTheWeb("absent")
    except OSError:
        supports = _supports_named_streams(path)
        if supports is False:  # FAT, exFAT: no stream can exist, so there is no mark
            return MarkOfTheWeb("absent")
        return MarkOfTheWeb("unreadable")
    try:
        text = raw.decode("utf-16") if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return MarkOfTheWeb("unreadable")
    zones = []
    for line in text.splitlines():
        key, sep, value = line.strip().partition("=")
        if sep and key.strip().lower() == "zoneid":
            zones.append(value.strip())
    if len(zones) != 1 or not zones[0].isdigit() or not 0 <= int(zones[0]) <= 4:
        return MarkOfTheWeb("unreadable")  # no zone, several, or not a known zone: malformed
    return MarkOfTheWeb("zone", int(zones[0]))


def zone_of(path: str) -> int | None:
    """The valid zone, or None (absent or unreadable). Prefer `mark_of_the_web`, which tells them apart."""
    mark = mark_of_the_web(path)
    return mark.zone if mark.state == "zone" else None


def disguising_suffix(name: str) -> str | None:
    """The document-like suffix right before a risky extension ("invoice.pdf.exe" -> ".pdf"), ignoring spaces
    and dots padded between them ("invoice.pdf   .exe"). None when there is none."""
    stem, extension = os.path.splitext(name)
    if extension.lower() not in RISKY_EXTENSIONS:
        return None
    stem = stem.rstrip(" .\t ")
    inner = os.path.splitext(stem)[1].lower().strip()
    return inner if inner in DOCUMENT_LOOKING else None


def classify(path: str, *, is_indexed_document: bool = True) -> OpenDecision:
    name = os.path.basename(path)
    extension = os.path.splitext(name)[1].lower()
    if not is_indexed_document:
        return OpenDecision("blocked", extension, "it is no longer the file that was found (it moved, vanished or "
                                                  "was replaced)")
    if path.startswith("\\\\.\\") or path.lower().startswith("\\\\?\\globalroot"):
        return OpenDecision("blocked", extension, "it is a device path")
    if os.path.isdir(path):
        return OpenDecision("blocked", extension, "it is a folder; use Show in File Explorer")
    if any(ch in DIRECTION_CONTROLS for ch in name):  # any type: these characters disguise names
        return OpenDecision("blocked", extension, "its name contains characters that can disguise its real type")
    if extension not in RISKY_EXTENSIONS:
        return OpenDecision("normal", extension)
    inner = disguising_suffix(name)
    if inner is not None:
        return OpenDecision("blocked", extension, f"its name looks like a {inner} file but it is really a "
                                                  f"{extension} file")
    mark = mark_of_the_web(path)
    if mark.state == "unreadable":
        return OpenDecision("blocked", extension, "Windows' download mark on it cannot be read, so Syami can't tell "
                                                  "whether it came from the internet")
    if mark.state == "zone" and (mark.zone or 0) >= 3:
        return OpenDecision("blocked", extension, "Windows marked it as downloaded from the internet")
    return OpenDecision("risky", extension, WARNINGS[WARNING_OF[extension]])
