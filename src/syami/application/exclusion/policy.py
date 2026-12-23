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
from pathlib import Path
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
    try:
        return os.path.commonpath([path, key]) == key
    except ValueError:  # different drives
        return False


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
        return {row["rule_id"] for row in connection.execute(
            "SELECT rule_id FROM default_exclusion_settings WHERE enabled = 0")}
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
    """The owner's choice for one default rule. Takes effect at the next scan: files a rule no
    longer excludes are added; files it newly excludes are removed from the index. A mandatory
    safety rule cannot be switched (D-094)."""
    if rule_id not in _RULES_BY_ID:
        raise KeyError(f"unknown default exclusion rule: {rule_id}")
    if _RULES_BY_ID[rule_id].mandatory:
        raise ExclusionError(f"'{rule_id}' is a safety exclusion and is always on.")
    connection = get_connection(db_path)
    try:
        connection.execute(
            "INSERT INTO default_exclusion_settings (rule_id, enabled, changed_at) VALUES (?, ?, ?) "
            "ON CONFLICT(rule_id) DO UPDATE SET enabled = excluded.enabled, changed_at = excluded.changed_at",
            (rule_id, int(enabled), time.time()))
        connection.commit()
    finally:
        connection.close()


class ExclusionError(ValueError):
    """An exclusion that cannot be added or removed; the message says why."""


def add_user_exclusion(db_path, pattern: str, workspace_id: int | None = None) -> dict:
    """Add one of the owner's exclusions and return it as `exclusion_rules` lists it.

    `pattern` is either a path or a filename glob:
    - an existing folder: everything inside it is left out (`directory`);
    - an existing file: that file (`file`);
    - a name with `*` or `?` and no folder separator (`*.tmp`, `~*`): files whose name matches (`glob`).

    A path that does not exist is refused rather than guessed. The change takes effect at the next
    scan, which removes newly excluded files from the index (D-039). With `workspace_id` the exclusion
    applies to that workspace only (D-094).
    """
    text = pattern.strip().strip('"')
    if not text:
        raise ExclusionError("Give a folder, a file, or a name pattern such as *.tmp.")
    if any(ch in text for ch in "*?") and not any(sep in text for sep in ("/", "\\")):
        match_type, stored = "glob", text
    elif os.path.isdir(text):
        match_type, stored = "directory", os.path.abspath(text)
    elif os.path.isfile(text):
        match_type, stored = "file", os.path.abspath(text)
    else:
        raise ExclusionError("That path does not exist. Give an existing folder or file, or a name pattern such as *.tmp.")
    connection = get_connection(db_path)
    try:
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
        connection.commit()
    finally:
        connection.close()
    if not deleted:
        raise ExclusionError(f"There is no exclusion {exclusion_id}.")


class ExclusionPolicy:
    """Decides whether a path is left out of indexing. Evaluates paths only: it neither scans nor
    changes the database."""

    def __init__(self, db_path=None):
        self.db_path = db_path
        self._disabled = {rule_id for rule_id in _disabled_rules(db_path)
                          if rule_id in _RULES_BY_ID and not _RULES_BY_ID[rule_id].mandatory}
        self._protected = _protected_directories()
        self._user_exclusions: list[dict] = []  # global ones
        self._workspaces: list[tuple[list[str], list[dict]]] = []  # (root keys, its own exclusions)
        self._load_user_exclusions()
        _folder_has.cache_clear()  # folder contents may have changed since the last scan

    @staticmethod
    def _normalize_path(path: str) -> str:
        return os.path.normcase(os.path.abspath(os.fspath(path)))

    def _load_user_exclusions(self):
        connection = get_connection(self.db_path)
        try:
            own: dict[int, list[dict]] = {}
            for row in connection.execute(
                    "SELECT id, pattern, match_type, workspace_id FROM user_exclusions WHERE enabled = 1 ORDER BY id"):
                exclusion = {"id": row["id"], "pattern": row["pattern"], "match_type": row["match_type"]}
                if row["workspace_id"] is None:
                    self._user_exclusions.append(exclusion)
                else:
                    own.setdefault(row["workspace_id"], []).append(exclusion)
            roots: dict[int, list[str]] = {}
            for row in connection.execute("SELECT workspace_id, path FROM workspace_roots"):
                roots.setdefault(row["workspace_id"], []).append(row["path"])
            self._workspaces = [(keys, own.get(workspace_id, [])) for workspace_id, keys in roots.items()]
        finally:
            connection.close()

    def should_exclude(self, path: str, is_directory: bool = False) -> bool:
        """True if the path must not be indexed."""
        return self.matching_rule(path, is_directory) is not None

    def matching_rule(self, path: str, is_directory: bool = False) -> str | None:
        """The id of the rule that excludes `path` ("user:<n>" for the owner's own), or None."""
        normalized_path = self._normalize_path(path)
        rule = self._default_rule(normalized_path, is_directory)
        if rule is not None:
            return rule
        return (self._user_rule(normalized_path, self._user_exclusions)
                or self._workspace_rule(normalized_path, is_directory))

    def _workspace_rule(self, path: str, is_directory: bool) -> str | None:
        """A workspace's own exclusion, only when every workspace covering `path` excludes it (D-094).
        A folder holding another workspace's root is never pruned: the files inside are judged one by
        one, so the deeper workspace still gets its files."""
        covering = [own for keys, own in self._workspaces if any(_under(path, key) for key in keys)]
        if not covering:
            return None
        if is_directory and any(_under(key, path) and key != path for keys, _ in self._workspaces for key in keys):
            return None
        matches = [self._user_rule(path, own) for own in covering]
        return matches[0] if all(matches) else None

    def _default_rule(self, path: str, is_directory: bool) -> str | None:
        name = os.path.basename(path)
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
        filename = Path(path).name
        for exclusion in exclusions:
            pattern, match_type, rule_id = exclusion["pattern"], exclusion["match_type"], f"user:{exclusion['id']}"
            if match_type == "directory" and self._directory_matches(path, pattern):
                return rule_id
            if match_type == "file" and path == self._normalize_path(pattern):
                return rule_id
            if match_type == "glob" and fnmatch.fnmatch(filename, pattern):
                return rule_id
        return None

    def _directory_matches(self, path: str, exclusion_path: str) -> bool:
        normalized_exclusion = self._normalize_path(exclusion_path)
        try:
            common_path = os.path.commonpath([path, normalized_exclusion])
        except ValueError:  # different drives on Windows
            return False
        return common_path == normalized_exclusion
