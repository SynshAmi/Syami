"""Regression (E19 run, 2026-12-06): current_user_sid() raised `ctypes.ArgumentError: OverflowError` because
OpenProcessToken had no argtypes, so the 64-bit current-process pseudo-handle was passed as a 32-bit int."""
from __future__ import annotations

import ctypes
import re

from syami.infrastructure.filesystem import recycle_bin as rb


def test_current_user_sid_reads_the_real_token(monkeypatch):
    monkeypatch.setattr(rb, "_SID", [])  # bypass the cache: exercise the ctypes calls
    sid = rb.current_user_sid()
    assert re.fullmatch(r"S-1-5-\d+(?:-\d+)+", sid), sid
    assert rb.bin_folder("C:\\").endswith("\\$Recycle.Bin\\" + sid)


def test_token_calls_have_full_signatures():
    advapi32, kernel32 = rb._token_api()
    assert kernel32.GetCurrentProcess.restype is ctypes.wintypes.HANDLE
    assert advapi32.OpenProcessToken.argtypes[0] is ctypes.wintypes.HANDLE
    assert all(f.argtypes is not None for f in (advapi32.OpenProcessToken, advapi32.GetTokenInformation,
                                                 advapi32.ConvertSidToStringSidW, kernel32.LocalFree,
                                                 kernel32.CloseHandle))
    # the pseudo-handle survives the round trip at its full 64-bit width
    assert kernel32.GetCurrentProcess() == ctypes.c_void_p(-1).value
