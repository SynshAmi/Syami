"""M1 round 3: where do CJK and emoji characters get lost between Windows Terminal and Syami's REPL?

Windows Terminal talks to console programs through ConPTY: it writes the user's keystrokes and
pastes into the pseudoconsole's input pipe as UTF-8 (VT sequences), and renders the UTF-8 VT stream
the pseudoconsole writes back. This probe creates its own pseudoconsole (no window, no settings
changed), runs a child inside it, and checks each stage separately:

  I1  raw console input: KEY_EVENT records the child receives (ReadConsoleInputW), with and without
      ENABLE_VIRTUAL_TERMINAL_INPUT (prompt_toolkit enables it on Windows 10+)
  I2  prompt_toolkit 3.0.53: the string PromptSession.prompt() returns (typed text, and bracketed paste)
  I3  Python input(): the string the standard library returns
  O1  Python print() to the console: the bytes the pseudoconsole emits to the terminal
  O2  Rich Console.print(): same
  O3  prompt_toolkit's own echo of the typed text while editing: same

Text sent: "A東京B📄CΩ" (CJK U+6771 U+4EAC, emoji U+1F4C4 outside the BMP, Greek U+03A9).

    .venv\\Scripts\\python spikes\\m1\\cli\\conpty_unicode_probe.py
Writes spikes/m1/results/conpty_unicode_probe.json. Needs prompt_toolkit in
%LOCALAPPDATA%\\Syami-M1-spike\\pt (round 2's isolated install).
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
RESULTS = HERE.parent / "results" / "conpty_unicode_probe.json"
PT = Path(os.environ["LOCALAPPDATA"]) / "Syami-M1-spike" / "pt"
TEXT = "A東京B📄CΩ"

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
HPCON = wt.HANDLE


class COORD(ctypes.Structure):
    _fields_ = [("X", wt.SHORT), ("Y", wt.SHORT)]


class STARTUPINFOW(ctypes.Structure):
    _fields_ = [("cb", wt.DWORD), ("lpReserved", wt.LPWSTR), ("lpDesktop", wt.LPWSTR), ("lpTitle", wt.LPWSTR),
                ("dwX", wt.DWORD), ("dwY", wt.DWORD), ("dwXSize", wt.DWORD), ("dwYSize", wt.DWORD),
                ("dwXCountChars", wt.DWORD), ("dwYCountChars", wt.DWORD), ("dwFillAttribute", wt.DWORD),
                ("dwFlags", wt.DWORD), ("wShowWindow", wt.WORD), ("cbReserved2", wt.WORD),
                ("lpReserved2", ctypes.c_void_p), ("hStdInput", wt.HANDLE), ("hStdOutput", wt.HANDLE),
                ("hStdError", wt.HANDLE)]


class STARTUPINFOEXW(ctypes.Structure):
    _fields_ = [("StartupInfo", STARTUPINFOW), ("lpAttributeList", ctypes.c_void_p)]


class PROCESS_INFORMATION(ctypes.Structure):
    _fields_ = [("hProcess", wt.HANDLE), ("hThread", wt.HANDLE), ("dwProcessId", wt.DWORD), ("dwThreadId", wt.DWORD)]


k32.CreatePseudoConsole.argtypes = [COORD, wt.HANDLE, wt.HANDLE, wt.DWORD, ctypes.POINTER(HPCON)]
k32.ClosePseudoConsole.argtypes = [HPCON]
k32.CreatePipe.argtypes = [ctypes.POINTER(wt.HANDLE), ctypes.POINTER(wt.HANDLE), ctypes.c_void_p, wt.DWORD]
k32.ReadFile.argtypes = [wt.HANDLE, ctypes.c_void_p, wt.DWORD, ctypes.POINTER(wt.DWORD), ctypes.c_void_p]
k32.WriteFile.argtypes = [wt.HANDLE, ctypes.c_void_p, wt.DWORD, ctypes.POINTER(wt.DWORD), ctypes.c_void_p]
k32.InitializeProcThreadAttributeList.argtypes = [ctypes.c_void_p, wt.DWORD, wt.DWORD, ctypes.POINTER(ctypes.c_size_t)]
k32.UpdateProcThreadAttribute.argtypes = [ctypes.c_void_p, wt.DWORD, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t,
                                          ctypes.c_void_p, ctypes.c_void_p]
k32.CreateProcessW.argtypes = [wt.LPCWSTR, wt.LPWSTR, ctypes.c_void_p, ctypes.c_void_p, wt.BOOL, wt.DWORD,
                               ctypes.c_void_p, wt.LPCWSTR, ctypes.POINTER(STARTUPINFOEXW),
                               ctypes.POINTER(PROCESS_INFORMATION)]
k32.WaitForSingleObject.argtypes = [wt.HANDLE, wt.DWORD]
k32.CloseHandle.argtypes = [wt.HANDLE]
k32.TerminateProcess.argtypes = [wt.HANDLE, wt.UINT]
PROC_THREAD_ATTRIBUTE_PSEUDOCONSOLE = 0x00020016
EXTENDED_STARTUPINFO_PRESENT = 0x00080000


def run_in_pseudoconsole(cmdline: str, send: list[tuple[float, bytes]], wait: float) -> bytes:
    """Run cmdline in a new pseudoconsole, write `send` chunks (after the given delays) to its input
    as a terminal would, and return everything the pseudoconsole emitted (UTF-8 VT)."""
    in_read, in_write, out_read, out_write = wt.HANDLE(), wt.HANDLE(), wt.HANDLE(), wt.HANDLE()
    k32.CreatePipe(ctypes.byref(in_read), ctypes.byref(in_write), None, 0)
    k32.CreatePipe(ctypes.byref(out_read), ctypes.byref(out_write), None, 0)
    hpc = HPCON()
    hr = k32.CreatePseudoConsole(COORD(120, 30), in_read, out_write, 0, ctypes.byref(hpc))
    if hr != 0:
        raise OSError(f"CreatePseudoConsole 0x{hr & 0xFFFFFFFF:08x}")
    k32.CloseHandle(in_read)
    k32.CloseHandle(out_write)
    size = ctypes.c_size_t()
    k32.InitializeProcThreadAttributeList(None, 1, 0, ctypes.byref(size))
    attrs = ctypes.create_string_buffer(size.value)
    k32.InitializeProcThreadAttributeList(attrs, 1, 0, ctypes.byref(size))
    k32.UpdateProcThreadAttribute(attrs, 0, PROC_THREAD_ATTRIBUTE_PSEUDOCONSOLE, hpc, ctypes.sizeof(hpc), None, None)
    si = STARTUPINFOEXW()
    si.StartupInfo.cb = ctypes.sizeof(si)
    # Explicit NULL std handles: otherwise a child of a process whose stdio is redirected (as here)
    # inherits those pipes instead of the pseudoconsole's console handles.
    si.StartupInfo.dwFlags = 0x00000100  # STARTF_USESTDHANDLES
    si.lpAttributeList = ctypes.cast(attrs, ctypes.c_void_p)
    pi = PROCESS_INFORMATION()
    if not k32.CreateProcessW(None, ctypes.create_unicode_buffer(cmdline), None, None, False,
                              EXTENDED_STARTUPINFO_PRESENT, None, None, ctypes.byref(si), ctypes.byref(pi)):
        raise OSError(ctypes.get_last_error())
    out = bytearray()

    def reader() -> None:
        buf = ctypes.create_string_buffer(4096)
        n = wt.DWORD()
        while k32.ReadFile(out_read, buf, 4096, ctypes.byref(n), None) and n.value:
            out.extend(buf.raw[:n.value])
    th = threading.Thread(target=reader, daemon=True)
    th.start()
    for delay, chunk in send:
        time.sleep(delay)
        written = wt.DWORD()
        k32.WriteFile(in_write, chunk, len(chunk), ctypes.byref(written), None)
    if k32.WaitForSingleObject(pi.hProcess, int(wait * 1000)) != 0:
        k32.TerminateProcess(pi.hProcess, 1)
    time.sleep(0.3)
    k32.ClosePseudoConsole(hpc)
    th.join(3)
    for h in (pi.hProcess, pi.hThread, in_write, out_read):
        k32.CloseHandle(h)
    return bytes(out)


CHILD_KEYS = r"""
import ctypes, ctypes.wintypes as wt, json, sys, time
k = ctypes.WinDLL("kernel32")
h = k.GetStdHandle(-10)
mode = wt.DWORD(); k.GetConsoleMode(h, ctypes.byref(mode))
vt = sys.argv[2] == "vt"
k.SetConsoleMode(h, (mode.value | 0x0200) if vt else (mode.value & ~0x0200))
class KEY(ctypes.Structure):
    _fields_ = [("bKeyDown", wt.BOOL), ("wRepeatCount", wt.WORD), ("wVirtualKeyCode", wt.WORD),
                ("wVirtualScanCode", wt.WORD), ("UnicodeChar", wt.WCHAR), ("dwControlKeyState", wt.DWORD)]
class REC(ctypes.Structure):
    _fields_ = [("EventType", wt.WORD), ("_pad", wt.WORD), ("Key", KEY)]  # INPUT_RECORD: 20 bytes
units = []
end = time.time() + 4
while time.time() < end:
    n = wt.DWORD()
    k.GetNumberOfConsoleInputEvents(h, ctypes.byref(n))
    if not n.value:
        time.sleep(0.05); continue
    recs = (REC * 64)(); got = wt.DWORD()
    k.ReadConsoleInputW(h, recs, 64, ctypes.byref(got))
    for r in recs[:got.value]:
        if r.EventType == 1 and r.Key.bKeyDown and r.Key.UnicodeChar != "\x00":
            units.append(ord(r.Key.UnicodeChar))
open(sys.argv[1], "w", encoding="utf-8").write(json.dumps({"input_cp": k.GetConsoleCP(), "output_cp": k.GetConsoleOutputCP(),
     "units": [hex(u) for u in units], "text": "".join(map(chr, units)).encode("utf-16", "surrogatepass").decode("utf-16", "replace")}))
"""

CHILD_ALLKEYS = r"""
import ctypes, ctypes.wintypes as wt, json, sys, time
k = ctypes.WinDLL("kernel32")
h = k.GetStdHandle(-10)
mode = wt.DWORD(); k.GetConsoleMode(h, ctypes.byref(mode))
k.SetConsoleMode(h, mode.value | 0x0200)
class KEY(ctypes.Structure):
    _fields_ = [("bKeyDown", wt.BOOL), ("wRepeatCount", wt.WORD), ("wVirtualKeyCode", wt.WORD),
                ("wVirtualScanCode", wt.WORD), ("UnicodeChar", wt.WCHAR), ("dwControlKeyState", wt.DWORD)]
class REC(ctypes.Structure):
    _fields_ = [("EventType", wt.WORD), ("_pad", wt.WORD), ("Key", KEY)]
events = []
end = time.time() + 4
while time.time() < end:
    n = wt.DWORD(); k.GetNumberOfConsoleInputEvents(h, ctypes.byref(n))
    if not n.value:
        time.sleep(0.05); continue
    recs = (REC * 64)(); got = wt.DWORD()
    k.ReadConsoleInputW(h, recs, 64, ctypes.byref(got))
    for r in recs[:got.value]:
        if r.EventType == 1:
            events.append({"down": bool(r.Key.bKeyDown), "vk": hex(r.Key.wVirtualKeyCode), "char": hex(ord(r.Key.UnicodeChar))})
open(sys.argv[1], "w", encoding="utf-8").write(json.dumps(events))
"""

CHILD_PTK = r"""
import sys, json
sys.path.insert(0, sys.argv[2])
from prompt_toolkit import PromptSession
try:
    s = PromptSession().prompt("> ")
    open(sys.argv[1], "w", encoding="utf-8").write(json.dumps({"text": s, "codepoints": [hex(ord(c)) for c in s]}))
except Exception as e:
    open(sys.argv[1], "w", encoding="utf-8").write(json.dumps({"error": repr(e)}))
"""

CHILD_INPUT = r"""
import sys, json
s = input("> ")
open(sys.argv[1], "w", encoding="utf-8").write(json.dumps({"text": s, "codepoints": [hex(ord(c)) for c in s], "stdin_encoding": sys.stdin.encoding}))
"""

CHILD_PRINT = r"""
import sys
print("PRINT[" + sys.argv[1] + "]", flush=True)
from rich.console import Console
Console().print("RICH[" + sys.argv[1] + "]")
"""


TEMP_DIRS: list[Path] = []


def py(code: str, *args: str) -> str:
    folder = Path(tempfile.mkdtemp(prefix="syami_m1_conpty_"))
    TEMP_DIRS.append(folder)
    script = folder / "child.py"
    script.write_text(code, encoding="utf-8")
    return subprocess.list2cmdline([sys.executable, str(script), *args])


ANSI = re.compile(r"\x1b(\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(\x07|\x1b\\)|[@-_])")


def stream_summary(raw: bytes) -> dict:
    text = ANSI.sub("", raw.decode("utf-8", "replace"))
    return {"contains_CJK": "東京" in text, "contains_emoji": "📄" in text, "contains_Greek": "Ω" in text,
            "question_marks_outside_escape_sequences": text.count("?"), "replacement_chars": text.count("�")}


def main() -> None:
    os.environ.pop("TERM", None)  # set by Git Bash; a Windows Terminal session has no TERM
    utf8 = TEXT.encode("utf-8")
    results: dict = {"text_sent": TEXT, "codepoints_sent": [hex(ord(c)) for c in TEXT], "python": sys.version.split()[0]}
    tmp = Path(tempfile.mkdtemp(prefix="syami_m1_conpty_out_"))
    TEMP_DIRS.append(tmp)
    for mode in ("vt", "legacy"):
        f = tmp / f"keys_{mode}.json"
        run_in_pseudoconsole(py(CHILD_KEYS, str(f), mode), [(1.0, utf8)], 6)
        results[f"I1_raw_key_events_{mode}_input_mode"] = json.loads(f.read_text(encoding="utf-8"))
    f = tmp / "allkeys.json"
    run_in_pseudoconsole(py(CHILD_ALLKEYS, str(f)), [(1.0, "B📄C".encode("utf-8"))], 6)
    events = json.loads(f.read_text(encoding="utf-8"))
    results["I1b_all_key_events_for_B_emoji_C"] = {
        "events": events,
        "characters_on_key_down": [e["char"] for e in events if e["down"] and e["char"] != "0x0"],
        "characters_on_key_up_only": [e["char"] for e in events if not e["down"] and e["char"] != "0x0"
                                      and not any(x["down"] and x["char"] == e["char"] for x in events)]}
    for label, payload in (("typed", utf8 + b"\r"), ("bracketed_paste", b"\x1b[200~" + utf8 + b"\x1b[201~\r")):
        f = tmp / f"ptk_{label}.json"
        raw = run_in_pseudoconsole(py(CHILD_PTK, str(f), str(PT)), [(2.5, payload)], 10)
        results[f"I2_prompt_toolkit_{label}"] = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {"error": "no result"}
        results[f"O3_prompt_toolkit_echo_{label}"] = stream_summary(raw)
    f = tmp / "input.json"
    run_in_pseudoconsole(py(CHILD_INPUT, str(f)), [(1.5, utf8 + b"\r")], 6)
    results["I3_python_input"] = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {"error": "no result"}
    raw = run_in_pseudoconsole(py(CHILD_PRINT, TEXT), [], 15)
    text = ANSI.sub("", raw.decode("utf-8", "replace"))
    results["O1_O2_output_stream"] = {"print_line_ok": f"PRINT[{TEXT}]" in text, "rich_line_ok": f"RICH[{TEXT}]" in text,
                                      **stream_summary(raw),
                                      "print_segment": text[text.find("PRINT["):text.find("PRINT[") + 20] if "PRINT[" in text else None,
                                      "rich_segment": text[text.find("RICH["):text.find("RICH[") + 20] if "RICH[" in text else None}
    RESULTS.write_text(json.dumps(results, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    import shutil
    for folder in TEMP_DIRS:
        shutil.rmtree(folder, ignore_errors=True)
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    print(json.dumps(results, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
