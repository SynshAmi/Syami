# Syami website

A static site: plain HTML, CSS and JavaScript. No build step, no dependencies, no analytics, nothing loaded from other sites. It is separate from the app and is not part of the release ZIP.

## Look at it

From the repository root:

```powershell
py -3.12 -m http.server 8080 --directory website
```

Then open <http://localhost:8080>.

## Where things are

| File | Holds |
|---|---|
| `index.html` | The front page: what Syami does, questions, download |
| `guide.html` | The guide: setting it up, then the lessons. All text is here, once |
| `css/site.css` | Everything about the look. The colours are the Desktop app's own dark ones |
| `js/site.js` | Both pages: the menu, the dragon, copy buttons, larger pictures, arrow keys for Back and Next |
| `js/den.js` | The cave and the hoard at the end of the front page, relit by one number. `cave()` in `js/site.js` puts the dragon there |
| `js/choice.js` | Guide: Desktop app or Command line, remembered. Text for one of them has `data-for="cli"` or `data-for="desktop"` |
| `js/setup.js` | Guide: the guided setup, one card per step. The written version is in `guide.html` |
| `js/learn.js` | Guide: the lessons (`CLI`, `DESKTOP`) and one topic at a time. A lesson names the entry in `guide.html` it shows |
| `js/dragon.js` | The dragon: poses, gaze, props. `SyamiDragon(button)` gives `set`, `react`, `prop`. It can be picked up, and flies back |
| `assets/dragon.png` | The app's own dragon (`src/syami/interface/mascot/art.txt`), cut into parts |
| `assets/shots/` | (`preview.webp` is for the README on GitHub.) Captures of Syami 1.0.1 with invented files. `d-*` are for the guide; `m-*` are for phones: the app at phone width, not a cut picture |

Old links to `#setup`, `#learn` and single commands on the front page lead to the guide.

## When a new version is released

The pictures and the text show **1.0.1**, but the version number, links, sizes and checksums are still those of **v1.0.0**, because the 1.0.1 files don't exist yet. **Change them before this is published.** A push to `master` publishes the site at once, so **the new files must be on GitHub first** (docs/DEVELOPMENT.md, "Publish").

Take screenshots on a neutral account or setup with invented files only. No personal account name, folder, file or device brand may show, and what the app displays is never altered.

- `index.html`: the version, the ZIP size and the three download links.
- `guide.html`: the version, sizes, links, both SHA-256 (`data-sha`; from `syami-release.json` of the uploaded build), sizes and requirements against `docs/SETUP.md`, and the uninstall text against `tools/uninstall.ps1`.
- `js/setup.js`: the version, file and folder names, and the lines it quotes from setup and the first start.
- The command line lessons: each example is real output from a disposable folder, shortened.

## Before publishing

`og:image` is a full address (`https://syami.pages.dev/assets/og.png?v=4`), which link previews need. Change it if the site moves, and raise the number when the picture changes: apps keep the old one otherwise.

Fonts: Pixelify Sans, Figtree and IBM Plex Mono (IBM's own files), each under the SIL Open Font License 1.1. `assets/fonts/` holds the licence and the copyright notices; keep them beside the fonts.
