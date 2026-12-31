"""Which folders belong to a program (application/programs.py)."""
from syami.application.programs import Programs


def make(root, *paths):
    for path in paths:
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"x")


def test_a_programs_folder_is_named_from_the_outside_and_the_users_own_folders_never_are(tmp_path):
    root = tmp_path / "Downloads"
    make(root, "setup.exe", "other.exe", "helper.dll", "matlab/setup.exe", "matlab/bin/win64/tool.exe", "matlab/bin/win64/a.dll",
         "project/package.json", "project/src/app.js", "holiday/one.jpg", "holiday/two.jpg", "installers/a.exe", "installers/b.exe")
    programs = Programs([str(root)])
    folder = lambda path: programs.folder_of(str(root / path))
    assert folder("matlab/bin/win64/tool.exe") == str(root / "matlab")
    assert folder("matlab/setup.exe") == str(root / "matlab")
    assert folder("project/src/app.js") == str(root / "project")
    for own in ("setup.exe", "helper.dll", "holiday/one.jpg", "installers/a.exe"):
        assert folder(own) is None


def test_a_folder_that_is_gone_belongs_to_no_program(tmp_path):
    assert Programs([str(tmp_path)]).folder_of(str(tmp_path / "gone" / "x.txt")) is None


def test_a_drive_is_never_a_program(monkeypatch):
    """Windows keeps three .sys files right on C: (2026-12-31: "inside a program's folder ()")."""
    monkeypatch.setattr("syami.application.programs._looks_like_one", lambda folder: folder == "C:\\")
    assert Programs([]).folder_of("C:\\Papers\\one.pdf") is None
