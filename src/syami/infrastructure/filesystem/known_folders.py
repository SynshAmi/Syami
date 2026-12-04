"""The user's common folders and other fixed drives, for onboarding (D-094).

Known folders come from `SHGetKnownFolderPath`, which follows redirection (for example Documents moved
into OneDrive). Without it (another platform, an error), the profile's usual subfolder is used if it
exists. Nothing here reads a file.
"""
from __future__ import annotations

from dataclasses import dataclass
import os
import sys
import uuid

KNOWN_FOLDERS = (  # (label, FOLDERID, usual subfolder of the profile)
    ("Documents", "FDD39AD0-238F-46AF-ADB4-6C85480369C7", "Documents"),
    ("Downloads", "374DE290-123F-4565-9164-39C4925E467B", "Downloads"),
    ("Desktop", "B4BFCC3A-DB2C-424C-B029-7FE99A87C641", "Desktop"),
    ("Pictures", "33E28130-4E1E-4676-835A-98395C3BC3BB", "Pictures"),
    ("Music", "4BD8D571-6D19-48D3-BE97-422220080E43", "Music"),
    ("Videos", "18989B1D-99B5-455B-841C-AB7C74E4DDFC", "Videos"),
)
DRIVE_FIXED = 3


@dataclass(frozen=True)
class Location:
    label: str
    path: str


def user_folder() -> str | None:
    profile = os.environ.get("USERPROFILE") or os.path.expanduser("~")
    return profile if profile and os.path.isdir(profile) else None


def _known_folder(folder_id: str) -> str | None:
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    class GUID(ctypes.Structure):
        _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD), ("Data3", wintypes.WORD),
                    ("Data4", wintypes.BYTE * 8)]

    raw = uuid.UUID(folder_id).bytes_le
    guid = GUID.from_buffer_copy(raw)
    path = ctypes.c_wchar_p()
    shell32, ole32 = ctypes.windll.shell32, ctypes.windll.ole32
    shell32.SHGetKnownFolderPath.argtypes = [ctypes.POINTER(GUID), wintypes.DWORD, wintypes.HANDLE,
                                             ctypes.POINTER(ctypes.c_wchar_p)]
    try:
        if shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(path)) != 0:
            return None
        return path.value
    finally:
        ole32.CoTaskMemFree(path)


def common_locations() -> list[Location]:
    """The common folders that exist, in a fixed order, each once."""
    found: list[Location] = []
    profile = user_folder()
    for label, folder_id, usual in KNOWN_FOLDERS:
        path = _known_folder(folder_id) or (os.path.join(profile, usual) if profile else None)
        if path and os.path.isdir(path) and all(os.path.normcase(path) != os.path.normcase(l.path) for l in found):
            found.append(Location(label, path))
    return found


def other_fixed_drives() -> list[str]:
    """Fixed drives other than the system drive (D:\\, E:\\ ...), offered as optional additions."""
    if sys.platform != "win32":
        return []
    import ctypes

    kernel32 = ctypes.windll.kernel32
    system = os.environ.get("SystemDrive", "C:").rstrip("\\").upper()
    mask = kernel32.GetLogicalDrives()
    drives = []
    for index in range(26):
        if mask & (1 << index):
            root = f"{chr(65 + index)}:\\"
            if root.rstrip("\\") != system and kernel32.GetDriveTypeW(root) == DRIVE_FIXED:
                drives.append(root)
    return drives
