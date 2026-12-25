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
| `js/choice.js` | Command line or Desktop app: one remembered choice for the page. Text for one of them has `data-for="cli"` or `data-for="desktop"` |
| `css/site.css` | Colours and type (`:root`), layout, breakpoints |
| `js/dragon.js` | The dragon: poses, gaze, props. `SyamiDragon(button)` gives `set`, `react`, `prop` |
| `js/den.js` | The cave and the hoard, relit by one number |
| `js/tour.js` | The guided tour: what Syami says and which part of a screenshot it points at |
| `js/try.js` | The simulation and its 12 made-up files |
| `js/setup.js` | The guided setup: one card and one line from Syami per step. The written version is in `index.html` |
| `js/learn.js` | Explore Syami: the guided lessons (`LESSONS`) and one topic at a time. The commands themselves are in `index.html`, once; a lesson names the entry it shows |
| `js/site.js` | The arrival, naps, questions, copy buttons, navigation |
| `assets/dragon.png` | The app's own dragon (`src/syami/interface/mascot/art.txt`), cut into parts |
| `assets/shots/` | Unedited captures on a folder of invented files: Syami in Windows Terminal (window edge cropped; `find`, `pictures-dates` and `preview` from the final 1.0.0, the others from 0.1.0), and `d-*.webp`, the Desktop app's own page at 1385 x 760 |

## When a new version is released

The text, links, sizes and checksums are for the final build of **v1.0.0**, which is not on GitHub yet: the v1.0.0 there is an earlier build, with another checksum and without the Desktop package. A push to `master` publishes the site at once, so **the final files must be on GitHub first** (docs/DEVELOPMENT.md, "Publish"): until then the Desktop link leads nowhere and the command line's checksum doesn't match.

The two checksums (`data-sha` in `index.html`) must be those of the files uploaded; they are in `dist\v1.0.0\syami-release.json`.

For a later version, update in `index.html`:

- the version number, ZIP sizes, both SHA-256 and every link with a version in it;
- the version, file and folder names in `js/setup.js`, and the lines it quotes from setup and the first start;
- sizes and requirements, against `docs/SETUP.md`, and the uninstall text, against `tools/uninstall.ps1`;
- the commands and their output in “Explore Syami”: each example is real output from a disposable folder, shortened;
- the screenshots, if the output changed. The boxes in `js/tour.js` are in screenshot pixels, so recheck them.

## Before publishing

`og:image` must be a full address (`https://…/assets/og.png`) for link previews to work; set it once the site has a domain.

Fonts: Pixelify Sans, Figtree and IBM Plex Mono, each under the SIL Open Font License 1.1.
