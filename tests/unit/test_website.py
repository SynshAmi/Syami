"""The website: what its pages point at exists, and every download is of one version."""
import re
from pathlib import Path

import pytest

SITE = Path(__file__).resolve().parents[2] / "website"
PAGES = ["index.html", "guide.html"]
read = lambda name: (SITE / name).read_text(encoding="utf-8")


@pytest.mark.parametrize("page", PAGES)
def test_every_link_inside_the_site_leads_somewhere(page):
    for target in re.findall(r'(?:href|src|srcset)="([^":]+)"', read(page)):
        name, _, part = target.partition("#")
        name = page if not name else "index.html" if name == "./" else name
        assert (SITE / name).is_file(), target
        assert not part or f'id="{part}"' in read(name), target


def test_no_picture_or_script_is_left_over():
    named = "".join(read(name) for name in [*PAGES, "css/site.css", "../README.md"])
    for file in [*(SITE / "assets/shots").iterdir(), *(SITE / "js").iterdir()]:
        assert f"/{file.name}" in named, file.name


def test_every_download_is_of_the_same_version():
    text = "".join(read(name) for name in [*PAGES, "js/setup.js"])
    links = re.findall(r"releases/download/v([\d.]+)/Syami-(?:Desktop-)?v([\d.]+)-Windows\.zip", text)
    versions = {v for link in links for v in link} | set(re.findall(r"(?:Version |Desktop |Syami |syami-)(\d+\.\d+\.\d+)", text)) - {"0.1.0"}  # the guide says how to remove that one
    assert len(links) >= 5 and len(versions) == 1


def test_every_lesson_shows_a_picture_or_an_example():
    """A lesson without one once showed the word "null"."""
    lessons = re.findall(r"^    \['[^']+', '([cd]-[a-z]+)'", read("js/learn.js"), re.M)
    entries = dict(re.findall(r'<details id="([cd]-[a-z]+)">(.*?)</details>', read("guide.html"), re.S))
    assert len(lessons) > 20
    for name in lessons:
        assert "<figure>" in entries[name] or 'class="term"' in entries[name], name
