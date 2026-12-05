"""Opening files from results: normal, risky, blocked (D-083; ASSISTANT_TASKS_MODELS §5.5).

**PROPOSED lists, awaiting the owner's review (docs/results.md D-099).** They are the working default so
that `open` is usable; nothing here is a security guarantee, and confirming a risky file never makes it
"safe" (D-083).

Risky (opens only after an explicit yes; Show in File Explorer is offered instead):
- Windows' own high-risk attachment types (Attachment Manager's default list: executables, scripts,
  shortcuts, installers, control panel items, help files that run script, registry files) plus modern
  equivalents it predates: app packages (.appx, .msix), ClickOnce (.application, .appref-ms), PowerShell
  modules and settings shortcuts, Java archives, Python scripts (they run with the interpreter), disk images
  that mount (.iso, .img, .vhd, .vhdx), and macro-enabled Office files (macros can run).
Blocked (never launched; Show in File Explorer offered):
- the file is not the indexed document any more (moved, vanished, or another file at that path);
- a risky type whose name hides its real extension (e.g. "invoice.pdf.exe"), or whose name contains
  bidirectional-override characters (used to disguise extensions);
- a risky type that Windows marked as downloaded from the internet (Mark of the Web, zone 3 or 4);
- a device or raw path (\\\\.\\, \\\\?\\GLOBALROOT), or a folder (results are files).
Everything else is normal and opens with its registered default application through the Windows API
(`ShellExecuteExW`, default verb, the resolved path only). No shell command is generated.
"""
from __future__ import annotations

from dataclasses import dataclass
import os

RISKY_EXTENSIONS = frozenset({
    # executables and installers
    ".exe", ".com", ".scr", ".pif", ".msi", ".msp", ".mst", ".msix", ".msixbundle", ".appx", ".appxbundle",
    ".application", ".appref-ms", ".gadget", ".cpl", ".msc", ".jar", ".xbap", ".xll",
    # scripts
    ".bat", ".cmd", ".vb", ".vbs", ".vbe", ".js", ".jse", ".ws", ".wsf", ".wsc", ".wsh", ".ps1", ".ps1xml",
    ".ps2", ".ps2xml", ".psc1", ".psc2", ".psm1", ".psd1", ".msh", ".msh1", ".msh2", ".mshxml", ".msh1xml",
    ".msh2xml", ".hta", ".sct", ".shb", ".shs", ".py", ".pyw", ".pyz", ".rb", ".pl", ".sh",
    # shortcuts and links that can point anywhere
    ".lnk", ".url", ".scf", ".settingcontent-ms", ".library-ms", ".search-ms", ".website",
    # system and configuration
    ".reg", ".inf", ".ins", ".isp", ".chm", ".hlp", ".cer", ".crt", ".der", ".grp", ".mmc",
    # disk images that mount
    ".iso", ".img", ".vhd", ".vhdx",
    # Office files whose macros can run, and legacy database/macro formats
    ".docm", ".dotm", ".xlsm", ".xltm", ".xlam", ".pptm", ".potm", ".ppam", ".ppsm", ".sldm", ".mdb", ".accdb",
    ".mde", ".accde", ".ade", ".adp", ".mda", ".mdz",
})
DOCUMENT_LOOKING = frozenset({".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".txt", ".jpg", ".jpeg",
                              ".png", ".gif", ".mp3", ".mp4", ".zip", ".rtf", ".csv", ".htm", ".html"})
_BIDI = {"‪", "‫", "‬", "‭", "‮", "⁦", "⁧", "⁨", "⁩", "‎", "‏"}

CONSEQUENCES = {
    "program": "it can run as a program and change your computer",
    "script": "it is a script: opening it can run commands",
    "shortcut": "it can point to and start any program",
    "macro": "it can contain macros that run when it opens",
    "image": "Windows mounts it as a drive",
    "system": "it can change system settings",
}


@dataclass(frozen=True)
class OpenDecision:
    category: str  # normal | risky | blocked
    extension: str
    reason: str | None = None  # risky: the potential consequence; blocked: why


def _consequence(extension: str) -> str:
    if extension in (".lnk", ".url", ".scf", ".settingcontent-ms", ".library-ms", ".search-ms", ".website"):
        return CONSEQUENCES["shortcut"]
    if extension in (".docm", ".dotm", ".xlsm", ".xltm", ".xlam", ".pptm", ".potm", ".ppam", ".ppsm", ".sldm"):
        return CONSEQUENCES["macro"]
    if extension in (".iso", ".img", ".vhd", ".vhdx"):
        return CONSEQUENCES["image"]
    if extension in (".reg", ".inf", ".cer", ".crt", ".der", ".cpl", ".msc", ".mmc"):
        return CONSEQUENCES["system"]
    if extension in (".exe", ".com", ".scr", ".pif", ".msi", ".msp", ".mst", ".msix", ".msixbundle", ".appx",
                     ".appxbundle", ".application", ".appref-ms", ".gadget", ".jar", ".xbap", ".xll"):
        return CONSEQUENCES["program"]
    return CONSEQUENCES["script"]


def zone_of(path: str) -> int | None:
    """The Mark of the Web zone (3 internet, 4 restricted), or None when there is none."""
    try:
        with open(path + ":Zone.Identifier", encoding="utf-8", errors="replace") as handle:
            for line in handle:
                if line.strip().lower().startswith("zoneid="):
                    return int(line.split("=", 1)[1].strip())
    except (OSError, ValueError):
        return None
    return None


def classify(path: str, *, is_indexed_document: bool = True) -> OpenDecision:
    name = os.path.basename(path)
    extension = os.path.splitext(name)[1].lower()
    if not is_indexed_document:
        return OpenDecision("blocked", extension, "it is no longer the file that was found (it moved, vanished or "
                                                  "was replaced)")
    if path.startswith(("\\\\.\\", "\\\\?\\GLOBALROOT")) or path.lower().startswith("\\\\?\\globalroot"):
        return OpenDecision("blocked", extension, "it is a device path")
    if os.path.isdir(path):
        return OpenDecision("blocked", extension, "it is a folder; use Show in File Explorer")
    risky = extension in RISKY_EXTENSIONS
    if any(ch in _BIDI for ch in name):
        return OpenDecision("blocked", extension, "its name contains characters that can disguise its real type")
    if risky:
        inner = os.path.splitext(os.path.splitext(name)[0])[1].lower()
        if inner in DOCUMENT_LOOKING:
            return OpenDecision("blocked", extension, f"its name looks like a {inner} file but it is really a "
                                                      f"{extension} file")
        zone = zone_of(path)
        if zone is not None and zone >= 3:
            return OpenDecision("blocked", extension, "it is a program or script that Windows marked as downloaded "
                                                      "from the internet")
        return OpenDecision("risky", extension, _consequence(extension))
    return OpenDecision("normal", extension)
