"""Cloud-only placeholders (OneDrive Files On-Demand and other cloud-file providers; D-094).

A placeholder's content lives in the cloud: reading it makes the provider download it. Syami records
such a file from directory metadata only and never opens it for reading, so indexing never downloads
anything. When the user makes the file local (opens it, or "Always keep on this device"), the next
scan sees it as an ordinary file and indexes its content.

`is_cloud_only` asks `GetFileAttributesW`, which answers from file-system metadata without opening the
file. Verified on OneDrive cloud-only files (D-094): attributes and allocated size were unchanged after
a full scan.
"""
from __future__ import annotations

import os
import sys

FILE_ATTRIBUTE_OFFLINE = 0x00001000
FILE_ATTRIBUTE_RECALL_ON_OPEN = 0x00040000
FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS = 0x00400000
CLOUD_ONLY_ATTRIBUTES = FILE_ATTRIBUTE_OFFLINE | FILE_ATTRIBUTE_RECALL_ON_OPEN | FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS
_INVALID_FILE_ATTRIBUTES = 0xFFFFFFFF


class CloudOnlyFile(OSError):
    """The file's content is only in the cloud; reading it would download it."""

    reason = "cloud_only"


def attributes_cloud_only(attributes: int) -> bool:
    """Whether Windows file attributes describe a file whose content is not on this device."""
    return bool(attributes & CLOUD_ONLY_ATTRIBUTES)


def _attributes(path: str) -> int | None:
    if sys.platform == "win32":
        import ctypes

        get_attributes = ctypes.windll.kernel32.GetFileAttributesW
        get_attributes.argtypes = [ctypes.c_wchar_p]
        get_attributes.restype = ctypes.c_uint32
        value = get_attributes(os.fspath(path))
        return None if value == _INVALID_FILE_ATTRIBUTES else int(value)
    return None  # no placeholders outside Windows in this cycle


def is_cloud_only(path: str) -> bool:
    """True for a cloud-only placeholder. Unknown (no such file, no access) is False: the caller's own
    open then fails in its usual way."""
    attributes = _attributes(path)
    return attributes is not None and attributes_cloud_only(attributes)


def ensure_local(path: str) -> None:
    """Raise CloudOnlyFile instead of letting a read download the file."""
    if is_cloud_only(path):
        raise CloudOnlyFile(f"cloud-only file not read: {os.path.basename(os.fspath(path))}")
