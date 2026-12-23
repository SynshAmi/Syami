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
| `css/site.css` | Colours and type (`:root`), layout, breakpoints |
| `js/dragon.js` | The dragon: poses, gaze, props. `SyamiDragon(button)` gives `set`, `react`, `prop` |
| `js/den.js` | The cave and the hoard, relit by one number |
| `js/tour.js` | The guided tour: what Syami says and which part of a screenshot it points at |
| `js/try.js` | The simulation and its 12 made-up files |
| `js/setup.js` | The guided setup: one card and one line from Syami per step. The written version is in `index.html` |
| `js/learn.js` | Explore Syami: the guided lessons (`LESSONS`) and one topic at a time. The commands themselves are in `index.html`, once; a lesson names the entry it shows |
| `js/site.js` | The arrival, naps, questions, copy buttons, navigation |
| `assets/dragon.png` | The app's own dragon (`src/syami/interface/mascot/art.txt`), cut into parts |
| `assets/shots/` | Unedited captures of Syami 0.1.0 in Windows Terminal (window edge cropped), on a disposable folder of invented files |

## When a new version is released

The links, sizes and SHA-256 are for **v1.0.0**, but the text already describes the version after it: leaving files out at the first start, exclusions that work at once, the question when leaving, reusing Ollama's model, and searches that count only matches. **Do not publish this text before that version is released** and its links and checksum are in here: v1.0.0 doesn't do these things.

Recapture then: `find.webp`, `pictures-dates.webp` and `preview.webp` still show v1.0.0's "+ N weaker" and "not shown" lines.

For a later version, update in `index.html`:

- the version number, ZIP size, SHA-256 and every link with a version in it;
- the version, file and folder names in `js/setup.js`, and the lines it quotes from setup and the first start;
- sizes and requirements, against `docs/SETUP.md`, and the uninstall text, against `tools/uninstall.ps1`;
- the commands and their output in “Explore Syami”: each example is real output from a disposable folder, shortened;
- the screenshots, if the output changed. The boxes in `js/tour.js` are in screenshot pixels, so recheck them.

## Before publishing

`og:image` must be a full address (`https://…/assets/og.png`) for link previews to work; set it once the site has a domain.

Fonts: Pixelify Sans, Figtree and IBM Plex Mono, each under the SIL Open Font License 1.1.
