"""M1 round 2 (disposable): positive identification of the test VHDX volumes.

`Guard(identity_json)` loads the identity written by vhd_setup.ps1. `guard(path)` must be called
before every destructive step (delete, recycle, restore, rename into place). It raises unless:
- the path is inside `<letter>:\\syami_m1_x\\` or that volume's `$Recycle.Bin\\<SID>\\` folder;
- the drive letter still resolves to the recorded volume GUID (GetVolumeNameForVolumeMountPointW);
- the volume still sits on the recorded disk number (IOCTL_STORAGE_GET_DEVICE_NUMBER), which is not 0.
So a reused or reassigned drive letter can never redirect a destructive step to another drive.
Standard library only; no elevation needed.
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import json
import os
from pathlib import Path

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.CreateFileW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, ctypes.c_void_p, wt.DWORD, wt.DWORD, wt.HANDLE]
kernel32.CreateFileW.restype = wt.HANDLE
kernel32.DeviceIoControl.argtypes = [wt.HANDLE, wt.DWORD, ctypes.c_void_p, wt.DWORD, ctypes.c_void_p, wt.DWORD,
                                     ctypes.POINTER(wt.DWORD), ctypes.c_void_p]
kernel32.DeviceIoControl.restype = wt.BOOL
kernel32.CloseHandle.argtypes = [wt.HANDLE]
kernel32.CloseHandle.restype = wt.BOOL
kernel32.GetVolumeNameForVolumeMountPointW.argtypes = [wt.LPCWSTR, wt.LPWSTR, wt.DWORD]
kernel32.GetVolumeNameForVolumeMountPointW.restype = wt.BOOL
IOCTL_STORAGE_GET_DEVICE_NUMBER = 0x2D1080
INVALID_HANDLE = wt.HANDLE(-1).value
TEST_DIR = "syami_m1_x"


class STORAGE_DEVICE_NUMBER(ctypes.Structure):
    _fields_ = [("DeviceType", wt.DWORD), ("DeviceNumber", wt.DWORD), ("PartitionNumber", wt.DWORD)]


class NotTestVolume(RuntimeError):
    pass


def volume_guid(letter: str) -> str:
    buf = ctypes.create_unicode_buffer(64)
    if not kernel32.GetVolumeNameForVolumeMountPointW(f"{letter}:\\", buf, 64):
        raise NotTestVolume(f"{letter}: has no volume (error {ctypes.get_last_error()})")
    return buf.value


def device_number(letter: str) -> tuple[int, int]:
    handle = kernel32.CreateFileW(f"\\\\.\\{letter}:", 0, 3, None, 3, 0, None)  # no access rights needed
    if handle == INVALID_HANDLE:
        raise NotTestVolume(f"cannot open {letter}: (error {ctypes.get_last_error()})")
    try:
        sdn = STORAGE_DEVICE_NUMBER()
        returned = wt.DWORD()
        if not kernel32.DeviceIoControl(handle, IOCTL_STORAGE_GET_DEVICE_NUMBER, None, 0, ctypes.byref(sdn),
                                        ctypes.sizeof(sdn), ctypes.byref(returned), None):
            raise NotTestVolume(f"IOCTL failed for {letter}: (error {ctypes.get_last_error()})")
        return sdn.DeviceNumber, sdn.PartitionNumber
    finally:
        kernel32.CloseHandle(handle)


class Guard:
    def __init__(self, identity_path: str | Path, sid: str, test_dir: str = TEST_DIR):
        self.test_dir = test_dir
        self.identity = json.loads(Path(identity_path).read_text(encoding="utf-8-sig"))
        self.disk_number = int(self.identity["disk"]["number"])
        if self.disk_number == 0:
            raise NotTestVolume("recorded disk number is 0 (the system disk); refusing")
        self.volumes = {v["role"]: v for v in self.identity["volumes"]}
        self.by_letter = {v["letter"].upper(): v for v in self.identity["volumes"]}
        self.sid = sid
        self.checks = 0

    def letter(self, role: str) -> str:
        return self.volumes[role]["letter"]

    def root(self, role: str) -> Path:
        return Path(f"{self.letter(role)}:\\{self.test_dir}")

    def verify_volume(self, letter: str) -> None:
        letter = letter.upper()
        vol = self.by_letter.get(letter)
        if vol is None:
            raise NotTestVolume(f"{letter}: is not a test volume")
        if volume_guid(letter).lower() != vol["volume_unique_id"].lower():
            raise NotTestVolume(f"{letter}: now resolves to a different volume")
        disk, part = device_number(letter)
        if disk != self.disk_number or disk == 0 or part != int(vol["partition_number"]):
            raise NotTestVolume(f"{letter}: is on disk {disk} partition {part}, not the test disk")

    def __call__(self, path: str | os.PathLike) -> None:
        text = os.fspath(path)
        if text.startswith("\\\\?\\"):
            text = text[4:]
        full = os.path.normcase(os.path.abspath(text))
        letter = full[0].upper()
        allowed = (os.path.normcase(f"{letter}:\\{self.test_dir}\\"), os.path.normcase(f"{letter}:\\$recycle.bin\\{self.sid}\\"))
        if not (full + "\\").startswith(allowed) or full.rstrip("\\") in {a.rstrip("\\") for a in allowed}:
            raise NotTestVolume(f"path outside the test area: {path}")
        self.verify_volume(letter)
        self.checks += 1
