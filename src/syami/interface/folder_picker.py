"""The native folder picker (D-094): the Windows folder dialog, through tkinter (standard library).

On Windows, Tk 8.6's directory chooser is the Explorer-style "Select Folder" dialog. A hidden, topmost
Tk root makes the dialog appear above the terminal. `PickerUnavailable` means no dialog could be shown
(no tkinter, no desktop session); the caller then asks for a typed path instead.
"""
from __future__ import annotations

import os


class PickerUnavailable(RuntimeError):
    """No folder dialog could be shown here."""


def pick_folder(title: str = "Choose a folder for Syami to index", initial: str | None = None) -> str | None:
    """The folder the user chose, or None if they cancelled."""
    return _dialog("askdirectory", title, initial, mustexist=True)


def pick_file(title: str, initial: str | None = None) -> str | None:
    """The file the user chose (nothing is opened or read), or None if they cancelled."""
    return _dialog("askopenfilename", title, initial)


def _dialog(name: str, title: str, initial: str | None, **options) -> str | None:
    try:
        import tkinter
        from tkinter import filedialog
    except ImportError as error:
        raise PickerUnavailable("tkinter is not available") from error
    try:
        root = tkinter.Tk()
    except tkinter.TclError as error:
        raise PickerUnavailable("no desktop session") from error
    try:
        root.withdraw()
        root.attributes("-topmost", True)
        chosen = getattr(filedialog, name)(parent=root, title=title, initialdir=initial or os.path.expanduser("~"),
                                           **options)
    except tkinter.TclError as error:
        raise PickerUnavailable(str(error)) from error
    finally:
        try:
            root.destroy()
        except tkinter.TclError:
            pass
    return os.path.normpath(chosen) if chosen else None
