"""What a scan leaves out (D-051): built-in default rules plus the owner's own exclusions.

Default rules are named, documented (docs/results.md D-051) and listed by `exclusion_rules`; the
owner can switch any of them off or on with `set_default_rule_enabled`. Scans count what each rule
skipped (`ScanReport.excluded`), so nothing is left out invisibly.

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
    # secrets
    ExclusionRule("credential_folders", "secrets", "directory", (".ssh", ".gnupg", ".aws", ".azure", ".kube", ".docker"),
                  "Folders that hold keys and cloud or container credentials"),
    ExclusionRule("secret_files", "secrets", "file",
                  (".env", ".env.*", "id_rsa", "id_dsa", "id_ecdsa", "id_ed25519", "*.pem", "*.p12", "*.pfx",
                   "*.jks", "*.keystore", "*.kdbx", ".netrc", "_netrc", ".pgpass", ".npmrc", ".pypirc",
                   ".git-credentials", "credentials.json"),
                  "Environment files, private keys, certificates, password databases and credential files"),
    # system
    ExclusionRule("system_folders", "system", "directory", ("$Recycle.Bin", "System Volume Information"),
                  "Windows system folders"),
    ExclusionRule("system_files", "system", "file", ("pagefile.sys", "hiberfil.sys", "swapfile.sys"),
                  "Windows paging and hibernation files"),
    ExclusionRule("application_data", "system", "directory", (),
                  "Windows application-data and program folders (%APPDATA%, %LOCALAPPDATA%, %PROGRAMDATA%, "
                  "Windows, Program Files) when they are inside a selected folder"),
)
_RULES_BY_ID = {rule.id: rule for rule in DEFAULT_RULES}

ENVIRONMENT_DIRECTORIES = ("APPDATA", "LOCALAPPDATA", "PROGRAMDATA", "WINDIR", "SYSTEMROOT", "PROGRAMFILES",
                           "PROGRAMFILES(X86)")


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
    rules = [{"id": rule.id, "source": "default", "category": rule.category, "applies_to": rule.applies_to,
              "patterns": list(rule.patterns), "description": rule.description, "enabled": rule.id not in disabled}
             for rule in DEFAULT_RULES]
    connection = get_connection(db_path)
    try:
        for row in connection.execute("SELECT id, pattern, match_type, enabled FROM user_exclusions ORDER BY id"):
            rules.append({"id": f"user:{row['id']}", "source": "user", "category": "user",
                          "applies_to": row["match_type"], "patterns": [row["pattern"]],
                          "description": "Your exclusion", "enabled": bool(row["enabled"])})
    finally:
        connection.close()
    return rules


def set_default_rule_enabled(db_path, rule_id: str, enabled: bool) -> None:
    """The owner's choice for one default rule. Takes effect at the next scan: files a rule no
    longer excludes are added; files it newly excludes are removed from the index."""
    if rule_id not in _RULES_BY_ID:
        raise KeyError(f"unknown default exclusion rule: {rule_id}")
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


def add_user_exclusion(db_path, pattern: str) -> dict:
    """Add one of the owner's exclusions and return it as `exclusion_rules` lists it.

    `pattern` is either a path or a filename glob:
    - an existing folder: everything inside it is left out (`directory`);
    - an existing file: that file (`file`);
    - a name with `*` or `?` and no folder separator (`*.tmp`, `~*`): files whose name matches (`glob`).

    A path that does not exist is refused rather than guessed. The change takes effect at the next
    scan, which removes newly excluded files from the index (D-039).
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
        row = connection.execute("SELECT id, enabled FROM user_exclusions WHERE pattern = ? AND match_type = ?",
                                 (stored, match_type)).fetchone()
        if row is not None:
            if row["enabled"]:
                raise ExclusionError("That exclusion already exists.")
            connection.execute("UPDATE user_exclusions SET enabled = 1 WHERE id = ?", (row["id"],))
            exclusion_id = row["id"]
        else:
            exclusion_id = connection.execute(
                "INSERT INTO user_exclusions (pattern, match_type, enabled, created_at) VALUES (?, ?, 1, ?)",
                (stored, match_type, time.time())).lastrowid
        connection.commit()
    finally:
        connection.close()
    return {"id": f"user:{exclusion_id}", "source": "user", "category": "user", "applies_to": match_type,
            "patterns": [stored], "description": "Your exclusion", "enabled": True}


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
        self._disabled = _disabled_rules(db_path)
        self._user_exclusions: list[dict] = []
        self._load_user_exclusions()
        _folder_has.cache_clear()  # folder contents may have changed since the last scan

    @staticmethod
    def _normalize_path(path: str) -> str:
        return os.path.normcase(os.path.abspath(os.fspath(path)))

    def _load_user_exclusions(self):
        connection = get_connection(self.db_path)
        try:
            self._user_exclusions = [
                {"id": row["id"], "pattern": row["pattern"], "match_type": row["match_type"]}
                for row in connection.execute("SELECT id, pattern, match_type FROM user_exclusions WHERE enabled = 1")
            ]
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
        return self._user_rule(normalized_path)

    def _default_rule(self, path: str, is_directory: bool) -> str | None:
        name = os.path.basename(path)
        folder = os.path.dirname(path)
        for rule in DEFAULT_RULES:
            if rule.id in self._disabled or (rule.applies_to == "directory") != is_directory:
                continue
            if rule.id == "application_data":
                if self._is_environment_directory(path):
                    return rule.id
                continue
            if not _matches(name, rule.patterns):
                continue
            if rule.beside and not _folder_has(folder, rule.beside):
                continue
            if rule.inside and not _folder_has(path, rule.inside):
                continue
            return rule.id
        return None

    def _is_environment_directory(self, path: str) -> bool:
        for variable in ENVIRONMENT_DIRECTORIES:
            value = os.environ.get(variable)
            if value and path == self._normalize_path(value):
                return True
        return False

    def _user_rule(self, path: str) -> str | None:
        filename = Path(path).name
        for exclusion in self._user_exclusions:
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
