"""Which folders belong to a program: an installed or unpacked one, an installer's files, or a code project.

Taking single files out of such a folder can break the program ("move all .exe files" took 16 out of an installer,
2026-12-28), and its many identical files are there on purpose. So changes that describe files ("all .exe files",
"everything"), duplicates and the hint about large folders treat these folders apart. Read from the disk now, names only.
"""
from __future__ import annotations

from collections.abc import Iterable
import os
import re

# A file or folder with this name lies in the top folder of a code project or a program's installation.
_MARKS = frozenset({".git", "package.json", "pyproject.toml", "cargo.toml", "go.mod", "pom.xml", "build.gradle", "build.gradle.kts",
                    "cmakelists.txt", "composer.json", "gemfile", "node_modules", "pyvenv.cfg", "unins000.exe", "androidmanifest.xml"})
_MARK_ENDINGS = (".sln", ".csproj", ".vcxproj", ".xcodeproj")
_STARTS = (".exe", ".msi")
_PARTS = (".dll", ".pyd", ".sys", ".ocx", ".pak")
# Folders a program keeps beside its .exe. With an .exe they make a program; alone they say nothing.
_INSIDE = frozenset({"bin", "lib", "libs", "resources", "locales", "platforms", "plugins", "redist", "win64", "x64", "x86", "jre", "_internal"})
_ENTRIES = 5000  # names looked at in one folder


class Programs:
    """Answers for one plan or list; what a folder holds is looked up once."""

    def __init__(self, roots: Iterable[str]):
        home = os.path.expanduser("~")
        own = (home, *(os.path.join(home, name) for name in ("Downloads", "Desktop", "Documents", "Pictures", "Videos", "Music", "OneDrive")))
        self._stops = {_key(path) for path in (*roots, *own)}  # the user's own folders are never a program's
        self._known: dict[str, bool] = {}
        self._top: dict[str, str | None] = {}

    def folder_of(self, path: str) -> str | None:
        """The program folder this file or folder lies in (the outermost), or None."""
        return self._outermost(os.path.dirname(path))

    def _outermost(self, folder: str) -> str | None:
        key = _key(folder)
        if key not in self._top:
            parent = os.path.dirname(folder)
            own = key in self._stops or _key(parent) == key  # a drive is no program: Windows keeps pagefile.sys and others right on it
            self._top[key] = None if own else self._outermost(parent) or (folder if self.is_program(folder) else None)
        return self._top[key]

    def is_program(self, folder: str) -> bool:
        key = _key(folder)
        if key not in self._known:
            self._known[key] = _looks_like_one(folder)
        return self._known[key]


# Said at the end of a request, or by the button "Include them": files inside programs count as well.
_INCLUDING = re.compile(r"[\s,]*\b(?:and\s+)?(?:including|include)\s+(?:the\s+)?(?:(?:files|ones)\s+(?:in|of|inside)\s+)?(?:the\s+)?"
                        r"programs?(?:['’]s?)?(?:\s+(?:files|folders?))?[\s.!]*$", re.I)
INCLUDING = "including program folders"


def without_including(text: str) -> tuple[str, bool]:
    """(the request, whether it said that files inside programs count too)."""
    plain = _INCLUDING.sub("", text)
    return (plain, True) if plain.strip() and plain != text else (text, False)


def _key(path: str) -> str:
    return os.path.normcase(os.path.normpath(path))


def _looks_like_one(folder: str) -> bool:
    starts = parts = 0
    inside = False
    try:
        with os.scandir(folder) as entries:
            for count, entry in enumerate(entries):
                name = entry.name.lower()
                if name in _MARKS or name.endswith(_MARK_ENDINGS):
                    return True
                starts += name.endswith(_STARTS)
                parts += name.endswith(_PARTS)
                inside = inside or name in _INSIDE
                if parts >= 3 or starts and (parts or inside):
                    return True
                if count >= _ENTRIES:
                    break
    except OSError:
        return False  # gone or not readable: the change's own checks say so
    return False
