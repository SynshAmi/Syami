"""What a scan leaves out (D-051, D-094): built-in rules plus the owner's own exclusions.

Two tiers of built-in rules, each named and with its reason, listed by `exclusion_rules`:
- **mandatory** safety exclusions (system folders, application data, Syami's own data, credentials,
  private keys and `.env` files) are always on: nothing switches them off, and a folder inside one
  cannot be indexed;
- **defaults** (development and generated files, caches) are on until the owner switches one off
  with `set_default_rule_enabled`.
Scans count what each rule skipped (`ScanReport.excluded`), so nothing is left out invisibly.

The owner's own exclusions are global, or belong to one workspace (D-094). A workspace's exclusion
hides matching files from that workspace's searches; a scan leaves a path out only when **every**
workspace covering it excludes it, so it never drops data another workspace needs.

A new rule takes effect at once: saving it also hides the indexed files no workspace needs any more
(`hide_excluded`, a tombstone in SQLite), in the same transaction. Every search, claim and publication
already ignores hidden files; the reconciler then deletes their index data. The rules carry a generation
number (`exclusion_generation`), so a scan running in another process notices a change before it commits.

Folder names that are not unambiguous are excluded only with evidence that the folder is generated
output: `build` and `dist` only next to a project file, `target` only next to Cargo.toml or
pom.xml, `bin` and `obj` only next to a .NET project, and virtual environments only when they
contain `pyvenv.cfg` or `conda-meta`. A user's own folder called `build` or `venv` is scanned.

Exclusions only narrow the folders the owner selected; nothing here adds a location to scan.
"""
from dataclasses import dataclass
import fnmatch
from functools import lru_cache
import os
import re
import time

from syami.infrastructure.database.db import get_connection


@dataclass(frozen=True)
class ExclusionRule:
    id: str
    category: str  # development | generated | secrets | system
    applies_to: str  # "directory" | "file"
    patterns: tuple[str, ...]  # case-insensitive names or globs
    description: str
    beside: tuple[str, ...] = ()  # excluded only if one of these (names or globs) is in the same folder
    inside: tuple[str, ...] = ()  # excluded only if one of these exists inside the folder
    parent_patterns: tuple[str, ...] = ()  # excluded only if the immediate parent folder name matches one of these
    mandatory: bool = False  # a safety exclusion: cannot be switched off (D-094)
    unless: tuple[str, ...] = ()  # names the patterns would match that stay indexable (.env.example)
    at_drive_root: bool = False  # matches only a folder directly under a drive root (C:\Windows)


DEFAULT_RULES: tuple[ExclusionRule, ...] = (
    # development
    ExclusionRule("version_control", "development", "directory", (".git", ".svn", ".hg", ".bzr"),
                  "Version-control metadata folders"),
    ExclusionRule("python_environments", "development", "directory", ("*",),
                  "Python virtual and conda environments (a folder containing pyvenv.cfg or conda-meta)",
                  inside=("pyvenv.cfg", "conda-meta")),
    ExclusionRule("python_caches", "development", "directory",
                  ("__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".tox", ".nox",
                   ".ipynb_checkpoints", ".hypothesis"),
                  "Python caches and test-tool working folders"),
    ExclusionRule("javascript_dependencies", "development", "directory",
                  ("node_modules", "bower_components", ".next", ".nuxt", ".parcel-cache"),
                  "JavaScript dependencies and framework build caches"),
    ExclusionRule("ide_metadata", "development", "directory", (".idea", ".vs", ".gradle"),
                  "IDE and build-tool working folders"),
    ExclusionRule("project_build_output", "generated", "directory", ("build", "dist"),
                  "build and dist folders next to a project file (package.json, pyproject.toml, setup.py, "
                  "CMakeLists.txt, build.gradle, ...)",
                  beside=("package.json", "pyproject.toml", "setup.py", "setup.cfg", "CMakeLists.txt",
                          "build.gradle", "build.gradle.kts", "meson.build")),
    ExclusionRule("rust_java_target", "generated", "directory", ("target",),
                  "target folders next to Cargo.toml or pom.xml", beside=("Cargo.toml", "pom.xml")),
    ExclusionRule("dotnet_build_output", "generated", "directory", ("bin", "obj"),
                  "bin and obj folders next to a .NET project or solution",
                  beside=("*.csproj", "*.vbproj", "*.fsproj", "*.sln")),
    ExclusionRule("package_caches", "development", "directory",
                  (".cache", ".npm", ".nuget", ".cargo", ".rustup", ".m2", ".pnpm-store", ".conda"),
                  "Package-manager and tool caches in your user folder (downloaded packages, not your files)"),
    ExclusionRule("tagged_cache_directories", "generated", "directory", ("*",),
                  "Cache directories marked with a standard CACHEDIR.TAG file",
                  inside=("CACHEDIR.TAG",)),
    ExclusionRule("hidden_tool_output", "generated", "directory", ("cache", "dist", "build"),
                  "Generated cache, dist and build folders inside a hidden tool directory that holds a config or "
                  "project file (e.g. .vitepress/cache alongside .vitepress/config.ts)",
                  beside=("config.*", "*.config.*", "package.json", "pyproject.toml"),
                  parent_patterns=(".*",)),
    ExclusionRule("game_libraries", "generated", "directory", ("steamapps",),
                  "Installed game content (Steam libraries)"),
    ExclusionRule("windows_shell_files", "generated", "file", ("Thumbs.db", "desktop.ini", "ehthumbs.db"),
                  "Thumbnail caches and folder-view settings that Windows writes"),
    ExclusionRule("lock_and_minified_files", "generated", "file",
                  ("package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock", "Pipfile.lock", "Cargo.lock",
                   "composer.lock", "uv.lock", "*.min.js", "*.min.css", "*.js.map", "*.css.map"),
                  "Dependency lock files and minified or source-map files"),
    # Office writes a small "owner" file next to a document while it is open (~$udget.xlsx: the
    # document's name with its first characters replaced by ~$); LibreOffice writes
    # .~lock.<name>#. They hold the editing user's name, not the document (S7b, D-058).
    ExclusionRule("office_lock_files", "generated", "file",
                  tuple(f"~$*.{extension}" for extension in (
                      "doc", "docx", "docm", "dot", "dotx", "dotm", "rtf", "xls", "xlsx", "xlsm", "xlsb", "xlt", "xltx",
                      "xltm", "ppt", "pptx", "pptm", "pps", "ppsx", "ppsm", "pot", "potx", "potm", "odt", "ods", "odp"))
                  + (".~lock.*#",),
                  "Office and LibreOffice lock files written while a document is open (~$name.docx, .~lock.name#)"),
    # secrets (mandatory, D-094)
    ExclusionRule("credential_folders", "secrets", "directory", (".ssh", ".gnupg", ".aws", ".azure", ".kube", ".docker"),
                  "Folders that hold keys and cloud or container credentials", mandatory=True),
    ExclusionRule("secret_files", "secrets", "file",
                  (".env", ".env.*", "id_rsa", "id_dsa", "id_ecdsa", "id_ed25519", "*.pem", "*.p12", "*.pfx",
                   "*.jks", "*.keystore", "*.kdbx", ".netrc", "_netrc", ".pgpass", ".npmrc", ".pypirc",
                   ".git-credentials", "credentials.json"),
                  "Environment files, private keys, certificates, password databases and credential files "
                  "(.env.example, .env.sample and .env.template stay indexable)",
                  mandatory=True, unless=(".env.example", ".env.sample", ".env.template")),
    # system (mandatory, D-094)
    ExclusionRule("system_folders", "system", "directory", ("$Recycle.Bin", "System Volume Information"),
                  "Windows system folders", mandatory=True),
    ExclusionRule("windows_and_programs", "system", "directory",
                  ("Windows", "Windows.old", "Program Files", "Program Files (x86)", "ProgramData", "$WINDOWS.~BT",
                   "$WINDOWS.~WS", "$SysReset", "Recovery", "Config.Msi", "PerfLogs", "MSOCache"),
                  "Windows, installed programs, upgrade and recovery folders at the top of a drive",
                  mandatory=True, at_drive_root=True),
    ExclusionRule("system_files", "system", "file", ("pagefile.sys", "hiberfil.sys", "swapfile.sys", "DumpStack.log*"),
                  "Windows paging, hibernation and crash-dump files", mandatory=True),
    ExclusionRule("application_data", "system", "directory", (),
                  "Application data, temporary files and browser caches (%APPDATA%, %LOCALAPPDATA%, "
                  "%PROGRAMDATA%), Windows and Program Files wherever they are, and Syami's own data folder",
                  mandatory=True),
)
_RULES_BY_ID = {rule.id: rule for rule in DEFAULT_RULES}

ENVIRONMENT_DIRECTORIES = ("APPDATA", "LOCALAPPDATA", "PROGRAMDATA", "WINDIR", "SYSTEMROOT", "PROGRAMFILES",
                           "PROGRAMFILES(X86)")


def _under(path: str, key: str) -> bool:
    """Whether the normalised `path` is `key` or lies inside it."""
    return path == key or path.startswith(key.rstrip(os.sep) + os.sep)


@lru_cache(maxsize=64)
def _any_name(disabled: frozenset[str], directories: bool) -> re.Pattern[str]:
    """Matches a lower-case name that some enabled built-in rule names: most files match none, so one test spares
    them every rule."""
    return re.compile("|".join(f"(?:{fnmatch.translate(pattern.lower())})" for rule in DEFAULT_RULES
                               if rule.id not in disabled and rule.id != "application_data"
                               and (rule.applies_to == "directory") == directories for pattern in rule.patterns))


def _is_drive_root(folder: str) -> bool:
    """`C:\\` (or a share's root): the folder has no parent of its own."""
    return bool(folder) and os.path.dirname(folder) == folder


def _protected_directories() -> set[str]:
    """Normalised folders that are always excluded wherever they appear: the Windows environment
    folders and Syami's own data folder (its index must never index itself)."""
    from syami.infrastructure.runtime.paths import resolve_home

    folders = {os.environ.get(variable) for variable in ENVIRONMENT_DIRECTORIES}
    try:
        folders.add(str(resolve_home()))  # SYAMI_HOME, or %LOCALAPPDATA%\Syami
    except RuntimeError:
        pass
    return {os.path.normcase(os.path.abspath(folder)) for folder in folders if folder}


def _matches(name: str, patterns: tuple[str, ...]) -> bool:
    lowered = name.lower()
    return any(fnmatch.fnmatchcase(lowered, pattern.lower()) for pattern in patterns)


@lru_cache(maxsize=4096)
def _folder_has(folder: str, patterns: tuple[str, ...]) -> bool:
    """Whether `folder` holds an entry matching one of `patterns` (cached for a scan's duration)."""
    if not any(ch in pattern for pattern in patterns for ch in "*?["):
        return any(os.path.lexists(os.path.join(folder, pattern)) for pattern in patterns)
    try:
        return any(_matches(entry, patterns) for entry in os.listdir(folder))
    except OSError:
        return False


def _disabled_rules(db_path) -> set[str]:
    connection = get_connection(db_path)
    try:
        return _disabled_rules_in(connection)
    finally:
        connection.close()


def _disabled_rules_in(connection) -> set[str]:
    return {row["rule_id"] for row in connection.execute(
        "SELECT rule_id FROM default_exclusion_settings WHERE enabled = 0")}


_GENERATION_KEY = "exclusion_generation"


def exclusion_generation(connection) -> int:
    """How many times the exclusion rules have changed (0: never since this was recorded)."""
    row = connection.execute("SELECT value FROM meta WHERE key = ?", (_GENERATION_KEY,)).fetchone()
    return int(row["value"]) if row is not None else 0


def rules_changed(connection) -> None:
    """Record a rule change; the caller commits it together with the change."""
    connection.execute("INSERT INTO meta (key, value) VALUES (?, '1') "
                       "ON CONFLICT(key) DO UPDATE SET value = CAST(value AS INTEGER) + 1", (_GENERATION_KEY,))


def hide_excluded(connection, policy: "ExclusionPolicy", where: str = "1", params: tuple = (), *,
                  defaults: bool = True) -> int:
    """Hide the indexed files `policy` leaves out of every workspace, as a removal does: a tombstone, which every
    reader ignores and the reconciler finishes (vectors, then the row). Files on disk are not touched. `where`
    narrows the documents looked at (alias `d`); the caller commits. Returns how many were hidden."""
    rows = connection.execute(
        "SELECT d.id, d.path, s.path AS root FROM documents d JOIN scan_scopes s ON s.id = d.scope_id "
        f"WHERE d.deleted_at IS NULL AND ({where})", params).fetchall()
    now = time.time()
    hidden = [(now, row["id"]) for row in rows
              if policy.covering_rule(row["path"], row["root"], defaults=defaults, normalized=True) is not None]
    connection.executemany("UPDATE documents SET deleted_at = ? WHERE id = ?", hidden)
    return len(hidden)


def apply_recorded_rules(db_path, page: int = 5000) -> int:
    """Once per database: hide files that a rule saved by an earlier Syami (before rules took effect at once) still
    leaves indexed. Committed page by page, so the write lock is never held for long."""
    connection = get_connection(db_path)
    try:
        if exclusion_generation(connection):
            return 0
        policy = ExclusionPolicy(db_path, connection=connection)
        last = connection.execute("SELECT COALESCE(MAX(id), 0) FROM documents").fetchone()[0]
        hidden = 0
        for low in range(0, last, page):
            hidden += hide_excluded(connection, policy, "d.id > ? AND d.id <= ?", (low, low + page))
            connection.commit()
        rules_changed(connection)
        connection.commit()
        return hidden
    finally:
        connection.close()


def exclusion_rules(db_path=None) -> list[dict]:
    """Every rule that can leave files out of a scan, with whether it is on: the defaults first,
    then the owner's own exclusions."""
    disabled = _disabled_rules(db_path)
    rules = [{"id": rule.id, "source": "default", "tier": "mandatory" if rule.mandatory else "default",
              "category": rule.category, "applies_to": rule.applies_to, "patterns": list(rule.patterns),
              "description": rule.description, "enabled": rule.mandatory or rule.id not in disabled}
             for rule in DEFAULT_RULES]
    connection = get_connection(db_path)
    try:
        for row in connection.execute(
                "SELECT x.id, x.pattern, x.match_type, x.enabled, x.workspace_id, w.name AS workspace "
                "FROM user_exclusions x LEFT JOIN workspaces w ON w.id = x.workspace_id ORDER BY x.id"):
            rules.append({"id": f"user:{row['id']}", "source": "user", "tier": "user", "category": "user",
                          "applies_to": row["match_type"], "patterns": [row["pattern"]],
                          "description": (f"Your exclusion in {row['workspace']}" if row["workspace_id"]
                                          else "Your exclusion (all workspaces)"),
                          "workspace_id": row["workspace_id"], "workspace": row["workspace"],
                          "enabled": bool(row["enabled"])})
    finally:
        connection.close()
    return rules


def set_default_rule_enabled(db_path, rule_id: str, enabled: bool) -> None:
    """The owner's choice for one default rule. Files it newly excludes leave the index at once; files it no
    longer excludes are added at the next scan. A mandatory safety rule cannot be switched (D-094)."""
    if rule_id not in _RULES_BY_ID:
        raise KeyError(f"unknown default exclusion rule: {rule_id}")
    if _RULES_BY_ID[rule_id].mandatory:
        raise ExclusionError(f"'{rule_id}' is a safety exclusion and is always on.")
    connection = get_connection(db_path)
    try:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute(
            "INSERT INTO default_exclusion_settings (rule_id, enabled, changed_at) VALUES (?, ?, ?) "
            "ON CONFLICT(rule_id) DO UPDATE SET enabled = excluded.enabled, changed_at = excluded.changed_at",
            (rule_id, int(enabled), time.time()))
        rules_changed(connection)
        if enabled:
            hide_excluded(connection, ExclusionPolicy(db_path, connection=connection))
        connection.commit()
    finally:
        connection.close()


class ExclusionError(ValueError):
    """An exclusion that cannot be added or removed; the message says why."""


def parse_exclusion(pattern: str) -> tuple[str, str]:
    """(match type, stored pattern) of an exclusion as typed, or ExclusionError. See `add_user_exclusion`."""
    text = pattern.strip().strip('"')
    if not text:
        raise ExclusionError("Give a folder, a file, or a name pattern such as *.tmp.")
    if any(ch in text for ch in "*?") and not any(sep in text for sep in ("/", "\\")):
        return "glob", text
    if os.path.isdir(text):
        return "directory", os.path.abspath(text)
    if os.path.isfile(text):
        return "file", os.path.abspath(text)
    raise ExclusionError("That path does not exist. Give an existing folder or file, or a name pattern such as *.tmp.")


def add_user_exclusion(db_path, pattern: str, workspace_id: int | None = None) -> dict:
    """Add one of the owner's exclusions and return it as `exclusion_rules` lists it.

    `pattern` is either a path or a filename glob:
    - an existing folder: everything inside it is left out (`directory`);
    - an existing file: that file (`file`);
    - a name with `*` or `?` and no folder separator (`*.tmp`, `~*`): files whose name matches (`glob`).

    A path that does not exist is refused rather than guessed. The rule and the removal of the files it leaves
    out of every workspace are saved together, so it takes effect at once and survives a crash. With
    `workspace_id` the exclusion applies to that workspace only (D-094): files another workspace needs stay.
    """
    match_type, stored = parse_exclusion(pattern)
    connection = get_connection(db_path)
    try:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute("SELECT id, enabled FROM user_exclusions WHERE pattern = ? AND match_type = ? "
                                 "AND COALESCE(workspace_id, 0) = ?", (stored, match_type, workspace_id or 0)).fetchone()
        if row is not None:
            if row["enabled"]:
                raise ExclusionError("That exclusion already exists.")
            connection.execute("UPDATE user_exclusions SET enabled = 1 WHERE id = ?", (row["id"],))
            exclusion_id = row["id"]
        else:
            exclusion_id = connection.execute(
                "INSERT INTO user_exclusions (pattern, match_type, enabled, created_at, workspace_id) "
                "VALUES (?, ?, 1, ?, ?)", (stored, match_type, time.time(), workspace_id)).lastrowid
        rules_changed(connection)
        where, params = "1", ()  # a name pattern: any indexed file may match
        key = os.path.normcase(stored)
        if match_type == "directory":
            prefix = key.rstrip(os.sep) + os.sep
            where, params = "substr(d.path, 1, ?) = ?", (len(prefix), prefix)
        elif match_type == "file":
            where, params = "d.path = ?", (key,)
        # The built-in rules did not change, so only the owner's are evaluated.
        hide_excluded(connection, ExclusionPolicy(db_path, connection=connection), where, params, defaults=False)
        connection.commit()
    finally:
        connection.close()
    return next(rule for rule in exclusion_rules(db_path) if rule["id"] == f"user:{exclusion_id}")


def remove_user_exclusion(db_path, exclusion_id: str) -> None:
    """Delete one of the owner's exclusions (`user:<n>`). Files it left out are added at the next scan."""
    number = exclusion_id.removeprefix("user:")
    if not number.isdigit():
        raise ExclusionError("Only your own exclusions (user:<n>) can be removed; default rules can be switched off.")
    connection = get_connection(db_path)
    try:
        deleted = connection.execute("DELETE FROM user_exclusions WHERE id = ?", (int(number),)).rowcount
        rules_changed(connection)
        connection.commit()
    finally:
        connection.close()
    if not deleted:
        raise ExclusionError(f"There is no exclusion {exclusion_id}.")


class ExclusionPolicy:
    """Decides whether a path is left out of indexing. Evaluates paths only: it neither scans nor
    changes the database.

    By default it speaks for every workspace: a path is left out when none needs it. With `workspace_id` it speaks
    for that workspace alone: what its searches, lists and folder views leave out. `connection` reads the rules on
    an open connection, inside the caller's transaction."""

    def __init__(self, db_path=None, *, workspace_id: int | None = None, connection=None):
        self.db_path = db_path
        self._protected = _protected_directories()
        self._user_exclusions: list[dict] = []  # global ones
        self._workspaces: list[tuple[list[str], list[dict]]] = []  # (root keys, its own exclusions)
        self._folders: dict[tuple[str, str, bool], str | None] = {}  # folders already decided (`_folder_rule`)
        own = connection is None
        connection = get_connection(db_path) if own else connection
        try:
            # First, so a change made while the rules are read leaves this policy with the older number.
            self.generation = exclusion_generation(connection)
            self._disabled = frozenset(rule_id for rule_id in _disabled_rules_in(connection)
                                       if rule_id in _RULES_BY_ID and not _RULES_BY_ID[rule_id].mandatory)
            self._load_user_exclusions(connection, workspace_id)
        finally:
            if own:
                connection.close()
        _folder_has.cache_clear()  # folder contents may have changed since the last scan

    @staticmethod
    def _normalize_path(path: str) -> str:
        return os.path.normcase(os.path.abspath(os.fspath(path)))

    def _load_user_exclusions(self, connection, only: int | None):
        own: dict[int, list[dict]] = {}
        for row in connection.execute(
                "SELECT id, pattern, match_type, workspace_id FROM user_exclusions WHERE enabled = 1 ORDER BY id"):
            exclusion = {"id": row["id"], "pattern": row["pattern"], "match_type": row["match_type"],
                         "key": None if row["match_type"] == "glob" else self._normalize_path(row["pattern"])}
            if row["workspace_id"] is None:
                self._user_exclusions.append(exclusion)
            else:
                own.setdefault(row["workspace_id"], []).append(exclusion)
        roots: dict[int, list[str]] = {}
        for row in connection.execute("SELECT workspace_id, path FROM workspace_roots"):
            roots.setdefault(row["workspace_id"], []).append(row["path"])
        self._workspaces = [(keys, own.get(workspace_id, [])) for workspace_id, keys in roots.items()
                            if only is None or workspace_id == only]

    def should_exclude(self, path: str, is_directory: bool = False) -> bool:
        """True if the path must not be indexed."""
        return self.matching_rule(path, is_directory) is not None

    def matching_rule(self, path: str, is_directory: bool = False) -> str | None:
        """The id of the rule that excludes `path` ("user:<n>" for the owner's own), or None."""
        return self._rule(self._normalize_path(path), is_directory)

    def _rule(self, normalized_path: str, is_directory: bool, defaults: bool = True) -> str | None:
        return ((self._default_rule(normalized_path, is_directory) if defaults else None)
                or self._user_rule(normalized_path, self._user_exclusions)
                or self._workspace_rule(normalized_path, is_directory))

    def covering_rule(self, path: str, root_key: str, is_directory: bool = False, *,
                      defaults: bool = True, normalized: bool = False) -> str | None:
        """The rule leaving out `path` or a folder above it, strictly inside the scanned folder `root_key` (which
        was chosen, so it is never judged itself). `defaults=False` evaluates only the owner's rules; `normalized` says the
        path comes from `documents.path`."""
        key = path if normalized else self._normalize_path(path)
        prefix = root_key.rstrip(os.sep) + os.sep
        if is_directory:
            return self._folder_rule(key, prefix, defaults)
        return self._rule(key, False, defaults) or self._folder_rule(os.path.dirname(key), prefix, defaults)

    def _folder_rule(self, folder: str, prefix: str, defaults: bool) -> str | None:
        if not folder.startswith(prefix):
            return None
        key = (folder, prefix, defaults)
        if key not in self._folders:
            self._folders[key] = (self._rule(folder, True, defaults)
                                  or self._folder_rule(os.path.dirname(folder), prefix, defaults))
        return self._folders[key]

    def left_out(self, path: str, is_directory: bool = False) -> str | None:
        """The rule that leaves `path` out of the workspaces this policy speaks for, or None (also when none of
        them covers it)."""
        normalized = self._normalize_path(path)
        roots = [key for keys, _ in self._workspaces for key in keys if _under(normalized, key)]
        return self.covering_rule(normalized, min(roots, key=len), is_directory) if roots else None

    def _workspace_rule(self, path: str, is_directory: bool) -> str | None:
        """A workspace's own exclusion, only when every workspace covering `path` excludes it (D-094).
        A folder holding another workspace's root is never pruned: the files inside are judged one by
        one, so the deeper workspace still gets its files."""
        covering = [(key, own) for keys, own in self._workspaces for key in keys if _under(path, key)]
        if not covering:
            return None
        if is_directory and any(_under(key, path) and key != path for keys, _ in self._workspaces for key in keys):
            return None
        # Each workspace on its own terms: one may leave the file out by a name pattern matching a folder above it.
        matches = [self._user_rule(path, own) or self._pattern_above(path, key, own) for key, own in covering]
        return matches[0] if all(matches) else None

    @staticmethod
    def _pattern_above(path: str, root: str, exclusions: list[dict]) -> str | None:
        """The name pattern matching a folder above `path` inside the workspace folder `root`, or None."""
        patterns = [exclusion for exclusion in exclusions if exclusion["match_type"] == "glob"]
        if not patterns:
            return None
        above = os.path.dirname(path)[len(root.rstrip(os.sep)) + 1:].split(os.sep)
        return next((f"user:{exclusion['id']}" for exclusion in patterns
                     if any(part and fnmatch.fnmatch(part, exclusion["pattern"]) for part in above)), None)

    def _default_rule(self, path: str, is_directory: bool) -> str | None:
        name = os.path.basename(path)
        if not (is_directory and path in self._protected) and not _any_name(self._disabled, is_directory).match(name.lower()):
            return None
        folder = os.path.dirname(path)
        for rule in DEFAULT_RULES:
            if rule.id in self._disabled or (rule.applies_to == "directory") != is_directory:
                continue
            if rule.id == "application_data":
                if path in self._protected:
                    return rule.id
                continue
            if not _matches(name, rule.patterns) or (rule.unless and _matches(name, rule.unless)):
                continue
            if rule.at_drive_root and not _is_drive_root(folder):
                continue
            if rule.parent_patterns and not _matches(os.path.basename(folder), rule.parent_patterns):
                continue
            if rule.beside and not _folder_has(folder, rule.beside):
                continue
            if rule.inside and not _folder_has(path, rule.inside):
                continue
            return rule.id
        return None

    def mandatory_rule(self, path: str) -> str | None:
        """The mandatory rule covering `path` or any folder above it, or None. A folder inside a
        mandatory exclusion cannot be indexed (D-094)."""
        current = self._normalize_path(path)
        is_directory = True
        while True:
            for rule in DEFAULT_RULES:
                if not rule.mandatory:
                    continue
                if (rule.applies_to == "directory") != is_directory:
                    continue
                if rule.id == "application_data":
                    if current in self._protected:
                        return rule.id
                    continue
                name = os.path.basename(current)
                if not name or not _matches(name, rule.patterns) or (rule.unless and _matches(name, rule.unless)):
                    continue
                if rule.at_drive_root and not _is_drive_root(os.path.dirname(current)):
                    continue
                return rule.id
            parent = os.path.dirname(current)
            if parent == current:
                return None
            current = parent

    def _user_rule(self, path: str, exclusions: list[dict]) -> str | None:
        for exclusion in exclusions:
            match_type, key = exclusion["match_type"], exclusion["key"]
            if ((match_type == "directory" and _under(path, key)) or (match_type == "file" and path == key)
                    or (match_type == "glob" and fnmatch.fnmatch(os.path.basename(path), exclusion["pattern"]))):
                return f"user:{exclusion['id']}"
        return None
