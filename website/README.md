# Syami website

A static site: plain HTML, CSS and JavaScript. No build step, no dependencies, no analytics, nothing loaded from other sites. It is separate from the app and is not part of the release ZIP.

## Look at it

From the repository root:

```powershell
py -3.12 -m http.server 8080 --directory website
```

Then open <http://localhost:8080>. The arrival plays once per browser session; “Watch the arrival again” in the footer replays it.

## Where things are

| File | Holds |
|---|---|
| `index.html` | All text: hero, promises, tour gallery, questions, setup guide, commands |
| `js/choice.js` | Desktop app or Command line: one remembered choice for the page; it starts on the Desktop app. Text for one of them has `data-for="cli"` or `data-for="desktop"` |
| `css/site.css` | Colours and type (`:root`), layout, breakpoints |
| `js/dragon.js` | The dragon: poses, gaze, props. `SyamiDragon(button)` gives `set`, `react`, `prop`. It can be picked up, and flies back |
| `js/den.js` | The cave and the hoard, relit by one number |
| `js/tour.js` | The guided tour: what Syami says and which part of a screenshot it points at |
| `js/try.js` | The simulation and its 12 made-up files |
| `js/setup.js` | The guided setup: one card and one line from Syami per step. The written version is in `index.html` |
| `js/learn.js` | Explore Syami: the guided lessons (`LESSONS`) and one topic at a time. The commands themselves are in `index.html`, once; a lesson names the entry it shows |
| `js/site.js` | The arrival, naps, questions, copy buttons, arrow keys for Back and Next, navigation |
| `assets/dragon.png` | The app's own dragon (`src/syami/interface/mascot/art.txt`), cut into parts |
| `assets/shots/` | Unedited captures on a folder of invented files: Syami in Windows Terminal (window edge cropped; from the final 1.0.0, except `first-run` and `photos`, which are from 0.1.0 and look the same today), and `d-*.webp`, the Desktop app's own page at 1385 x 760 |

## When a new version is released

The text, links, sizes and checksums are for the final build of **v1.0.0**. A push to `master` publishes the site at once, so **new files must be on GitHub first** (docs/DEVELOPMENT.md, "Publish"): until then a new link leads nowhere and a new checksum doesn't match.

Take screenshots on a neutral account or setup with invented files only. No personal account name, folder, file or device brand may show, and what the app displays is never altered.

The two checksums (`data-sha` in `index.html`) must be those of the files uploaded; they are in `dist\v1.0.0\syami-release.json`.

For a later version, update in `index.html`:

- the version number, ZIP sizes, both SHA-256 and every link with a version in it;
- the version, file and folder names in `js/setup.js`, and the lines it quotes from setup and the first start;
- sizes and requirements, against `docs/SETUP.md`, and the uninstall text, against `tools/uninstall.ps1`;
- the commands and their output in “Explore Syami”: each example is real output from a disposable folder, shortened;
- the screenshots, if the output changed. The boxes in `js/tour.js` are in screenshot pixels, so recheck them.

## Before publishing

`og:image` is a full address (`https://syami.pages.dev/assets/og.png?v=2`), which link previews need. Change it if the site moves, and raise the number when the picture changes: apps keep the old one otherwise.

Fonts: Pixelify Sans, Figtree and IBM Plex Mono (IBM's own files), each under the SIL Open Font License 1.1. `assets/fonts/` holds the licence and the copyright notices; keep them beside the fonts.
