"use strict";
/* The page: draws what the session says and sends what the user does. It decides nothing about files. All text from
   files goes in as text nodes (`h`), never as markup. */

// ---------- talking to Syami
const waiting = new Map();
let calls = 0;
function call(method, args) {
  return new Promise((resolve, reject) => {
    const id = ++calls;
    waiting.set(id, { resolve, reject });
    window.syamiSend(JSON.stringify({ id, method, args: args || {} }));
  });
}
/* What arrives redraws parts of the page. While a mouse button is down it waits (a second at most): a row or button
   drawn anew between press and release would lose the click, as it did while files were being read. */
let pressed = 0;
const held = [];
function release() {
  clearTimeout(pressed);
  pressed = 0;
  for (const text of held.splice(0)) try { receive(text); } catch (error) { console.error(error); }  // the rest still arrives
}
addEventListener("pointerdown", () => { clearTimeout(pressed); pressed = setTimeout(release, 1000); }, true);
for (const end of ["pointerup", "pointercancel"]) addEventListener(end, () => { if (pressed) { clearTimeout(pressed); pressed = setTimeout(release); } }, true);  // after its click
window.syamiReceive = text => { if (pressed) held.push(text); else receive(text); };
function receive(text) {
  const message = JSON.parse(text);
  if (message.activity) return activity(message.activity);
  if (message.closing) return closing();
  if (message.asked) return takeAsked();
  const one = waiting.get(message.id);
  if (!one) return;
  waiting.delete(message.id);
  if (message.error !== undefined) one.reject(new Error(message.error)); else one.resolve(message.result);
}

// ---------- small helpers
const $ = id => document.getElementById(id);
function h(tag, props, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(props || {})) {
    if (value === undefined || value === null || value === false) continue;
    if (key.startsWith("on")) el.addEventListener(key.slice(2), value);
    else if (key === "class") el.className = value;
    else if (key === "vars") for (const [name, v] of Object.entries(value)) el.style.setProperty(name, v);
    else if (key === "value") el.value = value;
    else el.setAttribute(key, value === true ? "" : value);
  }
  el.append(...children.flat(3).filter(c => c !== null && c !== undefined && c !== false));
  return el;
}
/* What a setting means, behind a small i: shown while it is pointed at or has the keyboard. */
const info = text => text ? h("span", { class: "inf" }, h("button", { type: "button", "aria-label": text, onkeydown: e => { if (e.key === "Escape") e.target.blur(); } }, svg({ viewBox: "0 0 16 16", fill: "none", stroke: "currentColor", "stroke-width": "1.2", "stroke-linecap": "round" }, path("M8 1.8a6.2 6.2 0 1 0 0 12.4a6.2 6.2 0 1 0 0-12.4M8 7.4v3.4M8 5.2v.1"))), h("span", { "aria-hidden": "true" }, text)) : null;
const SVG = "http://www.w3.org/2000/svg";
function svg(attrs, ...paths) {
  const el = document.createElementNS(SVG, "svg");
  for (const [k, v] of Object.entries({ "aria-hidden": "true", ...attrs })) el.setAttribute(k, v);
  el.append(...paths);
  return el;
}
function path(d) { const el = document.createElementNS(SVG, "path"); el.setAttribute("d", d); return el; }
const G = { home: "M2 7.5 8 2.5l6 5V14H2z", folder: "M1.5 3.5h5l1.5 2h6.5v8h-13z", plus: "M8 3v10M3 8h10", x: "M4 4l8 8M12 4l-8 8",
  left: "M1.5 2.5h13v11h-13zM6 2.5v11", right: "M1.5 2.5h13v11h-13zM10 2.5v11", hist: "M8 4.5V8l2.5 2M2.5 8a5.5 5.5 0 1 0 1.8-4M2.5 2v3h3",
  pen: "M3 13l.7-3L10.600 3.100l2.300 2.300L6 12.300zM9.200 4.500l2.300 2.300",
  gear: "M6.7 3.3L6.9 1.5L9.1 1.5L9.3 3.3L10.4 3.7L11.8 2.6L13.4 4.2L12.3 5.6L12.7 6.7L14.5 6.9L14.5 9.1L12.7 9.3L12.3 10.4L13.4 11.8L11.8 13.4L10.4 12.3L9.3 12.7L9.1 14.5L6.9 14.5L6.7 12.7L5.6 12.3L4.2 13.4L2.6 11.8L3.7 10.4L3.3 9.3L1.5 9.1L1.5 6.9L3.3 6.7L3.7 5.6L2.6 4.2L4.2 2.6L5.6 3.7ZM10.1 8a2.1 2.1 0 1 1-4.2 0 2.1 2.1 0 0 1 4.2 0", find: "M7 2.5a4.5 4.5 0 1 1 0 9 4.5 4.5 0 0 1 0-9M10.5 10.5 14 14",
  send: "M8 13V3M4 7l4-4 4 4", arr: "M3 8h10M9 4l4 4-4 4", task: "M3 8.5l3 3 7-7", broom: "M14 2 9.2 6.8M7 5l4 4M7 5C5.5 7.500 4 8.500 1.500 9l5.500 5.500C7.500 12 8.500 10.500 11 9M4.200 11.700 6 10", eye: "M1.5 8S4 4 8 4s6.5 4 6.5 4-2.5 4-6.5 4S1.5 8 1.5 8M8 6.8v2.4" };
const icon = (name, size) => svg({ width: size || 16, height: size || 16, viewBox: "0 0 16 16", fill: "none", stroke: "currentColor", "stroke-width": "1.5", "stroke-linecap": "square" }, path(G[name]));
const PAGE = { pdf: "M3 5h5v1H3zM3 7h5v1H3zM3 9h3v1H3z", image: "M3 9l2-3 1 1 1-2 2 4zM3 4h1v1H3z", markdown: "M3 5h1v5H3zM5 6h1v1H5zM7 5h1v5H7z",
  spreadsheet: "M3 4h2v2H3zM6 4h2v2H6zM3 7h2v2H3zM6 7h2v2H6z", code: "M3 7l2-2v1L4 7l1 1v1zM8 7L6 5v1l1 1-1 1v1z", word: "M3 4h5v1H3zM3 6h3v1H3zM3 8h5v1H3zM3 10h5v1H3z", slides: "M3 5h5v4H3zM5 9h1v2H5z", media: "M4 4l4 3-4 3z", other: "M5 5h2v2H5zM5 9h2v1H5z" };
PAGE.text = PAGE.word;
const KIND = {};  // as the session groups them (overview.py): a list and the overview give a kind one colour
for (const [kind, list] of Object.entries({ pdf: "pdf", image: "png jpg jpeg gif bmp webp tif tiff", markdown: "md markdown mdx", spreadsheet: "xlsx xls csv tsv ods xlsm",
  code: "py js ts html css json java c cpp h cs go rs rb php sql ipynb sh ps1 bat yaml yml toml xml m r", word: "docx doc docm dotx", slides: "pptx ppt pptm odp", text: "txt log rst org tex bib rtf srt vtt odt",
  media: "mp3 wav flac m4a mp4 mov avi mkv webm" }))
  for (const ext of list.split(" ")) KIND["." + ext] = kind;
function sheet(ext) {
  const group = document.createElementNS(SVG, "g");
  group.setAttribute("class", "pgi");
  group.dataset.k = KIND[ext] || "other";
  group.append(path("M1 0h6v1h1v1h1v1h1v10H1z"), path(PAGE[KIND[ext] || "other"]));
  return svg({ width: 15, height: 18, viewBox: "0 0 11 13", "shape-rendering": "crispEdges" }, group);
}
const extOf = name => { const i = name.lastIndexOf("."); return i > 0 ? name.slice(i).toLowerCase() : ""; };
const fileName = (name, tag) => h("div", { class: "nm", title: name }, sheet(extOf(name)), h(tag || "span", null, name));
const num = n => n.toLocaleString("en-US");
const size = bytes => { let n = bytes, u = 0; while (n >= 1024 && u < 3) { n /= 1024; u++; } return (u ? n.toFixed(1) : n) + " " + [n === 1 ? "byte" : "bytes", "KB", "MB", "GB"][u]; };  // as Windows counts
const files = n => n === 1 ? "1 file" : num(n) + " files";
const day = seconds => seconds ? new Date(seconds * 1000).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "";
let toastTimer;
function toast(text) { clearTimeout(toastTimer); $("toast").textContent = text; toastTimer = setTimeout(() => { $("toast").textContent = ""; }, 7000); }
/* Every redraw makes new elements, so what had the keyboard's focus is found again by its place and its words; when it is
   gone, the focus goes to the start of the same part of the window, never to nowhere. */
const PARTS = "#picked,#view,#tabs,#tools,#left,#context,#menu,#log";
const called = el => el.tagName + (el.dataset.at || "") + (el.getAttribute("aria-label") || el.title || el.textContent || "");
function keeping(job) {
  return (...args) => {
    const el = document.activeElement, part = el && el !== document.body && el.closest(PARTS);
    const at = part && { part: part.id, name: called(el), nth: [...part.querySelectorAll(el.tagName)].indexOf(el), tab: S.drawn, value: el.value, from: el.selectionStart, to: el.selectionEnd };
    const out = job(...args);
    const now = document.activeElement;
    if (!at || (now && now !== document.body && now.isConnected)) return out;
    const again = $(at.part) || $("view"), all = [...again.querySelectorAll("button,input,[data-at]")].filter(x => !x.disabled), same = all.filter(x => called(x) === at.name);
    const next = same.find(x => [...again.querySelectorAll(x.tagName)].indexOf(x) === at.nth) || same[0] || (at.part === "tabs" ? again.querySelector("[aria-selected=true]") || $("view") : at.part === "context" || at.part === "menu" ? $("say") : $("view"));
    next.focus({ preventScroll: true });
    if (next.tagName === "INPUT" && at.name === called(next) && (at.tab === S.on || /^load/.test(at.tab))) {  // still being typed
      next.value = at.value;
      if (at.from !== null) next.setSelectionRange(at.from, at.to);  // a number field has none
    }
    return out;
  };
}
const guard = job => Promise.resolve(job).catch(error => { toast(error.message); });

// ---------- state
const DEN = { id: "den", kind: "den", title: "Syami" };  // the app's home: nothing of a workspace is shown there
const S = { tabs: [], on: "den", overview: null, status: { text: "", notices: [] }, settings: { mode: "system", left_open: true, right_open: true, left_width: 236, right_width: 372, dragon: true, dragon_home: true }, attached: [], log: [], menu: false,
  opened: null, trail: [], sides: new Map(), going: null, moves: 0, busy: 0, working: "", draft: null, small: false };
const tab = () => S.tabs.find(t => t.id === S.on) || DEN;
/* Every tab but Settings, History and the like belongs to a workspace (`space`), its overview first among them. The workspace
   of the tab on screen is the open one, and the chat is that workspace's own. */
const here = () => S.inside || (active() ? active().id : null);
const own = t => !t.space || t.space === here();
function add(t) {
  const last = S.tabs.map(x => x.space).lastIndexOf(t.space || -1);
  if (last < 0) S.tabs.push(t); else S.tabs.splice(last + 1, 0, t);
}
function homeOf(space) {
  const id = "home" + space, w = S.overview.workspaces.find(x => x.id === space);
  if (w && !S.tabs.some(t => t.id === id)) {
    const first = S.tabs.findIndex(t => t.space === space);
    S.tabs.splice(first < 0 ? S.tabs.length : first, 0, { id, kind: "home", space, title: w.name });
  }
  return id;
}
const base = () => here() ? homeOf(here()) : "den";
const isList = t => Array.isArray(t.rows) && !(t.questions && t.questions.length);
const strip = () => S.tabs.filter(t => !t.quiet);  // what the chat shows itself is no tab until it is opened
/* Where a closed tab leaves the user: the tab used last, of the same workspace if there is one; else that workspace's own. */
const lastUsed = () => { const back = S.trail.map(id => strip().find(t => t.id === id)).filter(Boolean).reverse(); return (back.find(own) || back[0] || S.tabs.find(t => t.id === base()) || DEN).id; };
const lists = () => S.tabs.filter(t => own(t) && isList(t) && (!t.quiet || t.id === S.peek));
/* What the next message is about: the files of the last answer, until files are picked or another tab is opened. */
function meant() {
  const t = tab(), last = S.peek && S.tabs.find(x => x.id === S.peek);
  return last && isList(last) && t.kind !== "preview" && !picked(t).length ? last : t;
}
const pointed = t => isList(t) && !t.apart;  // lists from before the conversation was cleared are only looked at
const active = () => S.overview && S.overview.active;
const matched = t => t.kind === "search" && !t.weak ? t.rows.slice(0, t.matches) : t.rows;
function shown(t) {
  const rows = through(t);
  return t.sort ? sorted(rows, t.sort) : rows;
}
/* What the filter box and the filter buttons leave of a list; without `but`, to count what that button could show. */
function through(t, but) {
  const want = (t.filter || "").toLowerCase(), tests = Object.entries(t.only || {}).filter(([by]) => by !== but).map(([by, value]) => ONLY[by].test(value));
  if (want) tests.push(filterOf(want));
  return tests.length ? matched(t).filter(r => tests.every(test => test(r))) : matched(t);
}
const narrowed = t => !!(t.filter || Object.keys(t.only || {}).length);
const MB = 1024 * 1024, since = (days, now = new Date()) => new Date(now.getFullYear(), now.getMonth(), now.getDate() - days) / 1000;
/* The filter buttons: what each can be, and which files that means. */
const ONLY = {
  type: { name: "Type", ways: rows => [...new Set(rows.map(r => r.type))].sort(byNameOf).map(x => [x, x]), test: value => r => r.type === value },
  size: { name: "Size", ways: () => [["huge", "Over 100 MB"], ["big", "10 to 100 MB"], ["some", "1 to 10 MB"], ["small", "Under 1 MB"]],
    test: value => { const [from, to] = { huge: [100 * MB, Infinity], big: [10 * MB, 100 * MB], some: [MB, 10 * MB], small: [0, MB] }[value]; return r => r.bytes >= from && r.bytes < to; } },
  modified: { name: "Modified", ways: () => [["0", "Today"], ["7", "Last 7 days"], ["30", "Last 30 days"], ["365", "Last 12 months"], ["old", "Older than 12 months"]],
    test: value => { const from = since(value === "old" ? 365 : +value); return value === "old" ? r => r.modified < from : r => r.modified >= from; } } };
function byNameOf(a, b) { return a === "Other" ? 1 : b === "Other" ? -1 : byName.compare(a, b); }
/* A click on a heading sorts by it, a second click turns it round, a third gives back Syami's own order. */
const byName = new Intl.Collator(undefined, { numeric: true, sensitivity: "base" });
const SORTS = { name: (a, b) => byName.compare(a.name, b.name), folder: (a, b) => byName.compare(a.folder, b.folder) || byName.compare(a.name, b.name),
  modified: (a, b) => a.modified - b.modified, size: (a, b) => a.bytes - b.bytes, match: (a, b) => a.level - b.level || b.n - a.n };
const BIGGEST = ["modified", "size", "match"];  // newest, largest and best first
function sorted(rows, [by, down]) {
  const less = SORTS[by];
  return [...rows].sort((a, b) => (down ? less(b, a) : less(a, b)) || a.n - b.n);
}
function sortBy(t, by) {
  const first = BIGGEST.includes(by), now = t.sort;
  t.sort = !now || now[0] !== by ? [by, first] : now[1] === first ? [by, !first] : null;
  t.at = 0;
  relist(t);
  const head = $("table").querySelector(`[data-by="${by}"]`);
  if (head) head.focus({ preventScroll: true });
}
function relist(t) {
  if (S.peek) { S.peek = null; drawContext(); }  // the user is at work in the open tab again
  $("table").replaceChildren(table(t));
  t.paint(true);
  if ($("picked")) $("picked").replaceWith(pickBar(t));
}
const picked = t => isList(t) ? shown(t).filter(r => t.sel.has(r.id)) : [];

/* The filter above a list, as in a file manager: part of a name or path, *.pdf, or both, all of them wanted. It only
   narrows the files listed; searching by meaning is the search bar's job. */
function filterOf(text) {
  const tests = (text.match(/"[^"]*"?|\S+/g) || []).map(word => {
    const quoted = word[0] === '"';
    word = word.replace(/"/g, "");
    if (!quoted && /[*?]/.test(word)) {
      const like = new RegExp("^" + word.replace(/[.+^${}()|[\]\\]/g, "\\$&").replace(/\*/g, ".*").replace(/\?/g, ".") + "$");
      return r => like.test(r.name.toLowerCase());
    }
    if (!quoted && /^\.[a-z0-9]+$/.test(word)) return r => r.name.toLowerCase().includes(word);
    word = word.replace(/\//g, "\\");
    return r => (word.includes("\\") ? r.path : r.name + "\n" + r.folder).toLowerCase().includes(word);
  });
  return r => tests.every(test => test(r));
}

/* Put a view from the session in its tab: the same id returns to the same tab. */
function put(view, after) {
  const old = S.tabs.find(t => t.id === view.id);
  const made = { sel: new Set(), filter: "", weak: false, top: 0, ...(old || {}), ...view };
  if (old && old.token !== view.token) made.top = 0;
  if (made.rows) { const ids = new Set(made.rows.map(r => r.id)); made.sel = new Set([...made.sel].filter(id => ids.has(id))); }
  if (made.plan && !view.plan) { if (made.p) call("plan_close", { plan: made.p.id }); for (const k of ["plan", "p", "said", "wideops"]) delete made[k]; }  // the undo of a plan is a page like any other undo
  if (plans(made)) remember(made);
  if (old) S.tabs[S.tabs.indexOf(old)] = made;
  else if (after && S.tabs.some(t => t.id === after)) S.tabs[S.tabs.findIndex(t => t.id === after)] = made;
  else add(made);
  if (old && after && after !== view.id) S.tabs = S.tabs.filter(t => t.id !== after);
  return made;
}
function go(id, asked) {
  if (id === "home") id = base();
  const to = S.tabs.find(t => t.id === id), w = to && !own(to) && S.overview.workspaces.find(x => x.id === to.space);
  if (w) return enter(w, id);
  tab().top = $("view").scrollTop;
  S.on = id;
  S.peek = null;
  delete tab().quiet;
  draw();
  $("view").scrollTop = tab().top || 0;
  const t = tab();
  if (isList(t) && !asked) refresh(t);  // files left out or gone since are not shown
}
async function refresh(t) {
  try {
    const view = await call("show", { view_id: t.id });
    if (!S.tabs.some(x => x.id === t.id)) return;  // closed while it was asked: put() would bring it back
    put(view);
    if (S.on === t.id) draw();
  } catch { /* closed meanwhile */ }
}
const close = id => closeTabs([id]);
/* Closes these tabs. A tab whose change is running stays until it is done. Of the tabs left, `then` is shown when the one on
   screen is gone, or else the one used last; with none left, the workspace's own. */
function closeTabs(ids, then) {
  const old = S.tabs, gone = old.filter(t => ids.includes(t.id) && !t.working);
  if (old.some(t => ids.includes(t.id) && t.working)) toast("Syami is still making this change. Its tab can be closed when it is done.");
  if (!gone.length) return;
  S.tabs = old.filter(t => !gone.includes(t));
  for (const t of gone) { if (/^v\d/.test(t.id)) call("close_view", { view_id: t.id }); if (t.p) call("plan_close", { plan: t.p.id }); }
  const next = gone.some(t => t.id === S.on) && (S.tabs.some(t => t.id === then) ? then : lastUsed());
  const waiting = gone.filter(t => live(t) || t.kind === "plan" && told(t.p)).length;
  if (waiting) toast((waiting > 1 ? waiting + " plans" : "Plan") + " closed. Nothing was changed.");
  if (next) go(next); else draw();
}
/* The menu of a tab: right click, or the menu key on it. What would close nothing is shown, but can't be chosen. */
function tabMenu(e, t) {
  const all = strip(), at = all.indexOf(t), ids = list => list.map(x => x.id);
  const ways = [["Close tab", [t.id]], ["Close other tabs", ids(all.filter(x => x !== t))],
    ["Close tabs to the left", ids(all.slice(0, Math.max(0, at)))], ["Close tabs to the right", ids(all.slice(at + 1))], ["Close all tabs", ids(all)]];
  menuAt(e, "Tab: " + t.title, ways.map(([label, list]) => [label, list.length ? () => { closeTabs(list, t.id); focusTab(); } : null]), focusTab);
}
/* What can be done with a workspace, open or not: the same as on its own page. */
function workspaceMenu(e, w) {
  const row = e.currentTarget;
  menuAt(e, "Workspace: " + w.name, [["Open", S.on === "home" + w.id ? null : () => enter(w)], ["Rename…", () => workspacePage(w, "name")], ["Add folders…", () => addFolders(w.id)],
    ["Leave something out…", () => workspacePage(w, "out")], ["Workspace settings", () => workspacePage(w)], ["Remove workspace…", () => removeWorkspace(w.id), undefined, true]], () => row.isConnected && row.focus());
}
function menuAt(e, label, ways, back) {
  e.preventDefault();
  e.stopPropagation();
  shut();
  const box = h("div", { class: "ctx", id: "tabmenu", role: "menu", "aria-label": label }, ways.map(([name, job, chosen, risk]) =>  // `chosen` is given where one of them holds now
    h("button", { class: risk ? "it risk" : "it", type: "button", role: chosen === undefined ? "menuitem" : "menuitemradio", "aria-checked": chosen === undefined ? null : String(chosen), tabindex: "-1", disabled: !job, onclick: () => { shut(); job(); } }, h("span", null, name), chosen ? icon("task", 14) : null)));
  box.addEventListener("keydown", key => {
    const all = [...box.querySelectorAll("button:enabled")], here = all.indexOf(document.activeElement);
    const to = { ArrowDown: here + 1, ArrowUp: here - 1, Home: 0, End: all.length - 1 }[key.key];
    if (to !== undefined) { key.preventDefault(); all[(to + all.length) % all.length].focus(); }
    else if (key.key === "Escape" || key.key === "Tab") { key.preventDefault(); key.stopPropagation(); shut(); back(); }
  });
  document.body.append(box);
  const from = e.currentTarget.getBoundingClientRect(), pointed = e.clientX || e.clientY;  // the menu key points nowhere
  box.style.left = Math.max(4, Math.min(pointed ? e.clientX : from.left, innerWidth - box.offsetWidth - 4)) + "px";
  box.style.top = Math.min(pointed ? e.clientY : from.bottom, innerHeight - box.offsetHeight - 4) + "px";
  const first = box.querySelector("button:enabled");
  if (first) first.focus();
}
const shut = () => { const box = $("tabmenu"); if (box) box.remove(); };
const focusTab = () => ($("tabs").querySelector("[aria-selected=true]") || $("view")).focus();
addEventListener("blur", shut);
addEventListener("resize", shut);
function local(id, title) { if (!S.tabs.some(t => t.id === id)) S.tabs.push({ id, kind: id, title }); go(id); }

// ---------- doing things
let loads = 0;
async function find(text, everywhere, ready) {  // `ready`: its workspace is being opened
  text = text.trim();
  if (!text) return focusSearch();
  const id = "load" + (++loads);
  add({ id, kind: "load", title: text, space: here() });
  go(id);
  await showInto(id, Promise.resolve(ready).then(() => call("search", { text, everywhere: !!everywhere })));
}
async function showInto(placeholder, job, stays) {
  try {
    const view = await job, here = S.on === placeholder || S.on === view.id;
    if (!S.tabs.some(t => t.id === placeholder) && placeholder) { call("close_view", { view_id: view.id }); return; } // closed while it ran
    put(view, placeholder);
    if (here) { S.on = view.id; draw(); if (!stays) $("view").scrollTop = 0; } else draw();
    return view;
  } catch (error) {
    if (!stays) S.tabs = S.tabs.filter(t => t.id !== placeholder);
    if (S.on === placeholder && !stays) S.on = base();
    draw();
    toast(error.message);
  }
}
/* Opens a list of files. Its tab is there with the click, the files follow: a folder of thousands takes a moment, and without
   an answer one clicks again. The same list, open or on its way, is shown and not opened twice. */
const opened = new Map();  // workspace, method and what of -> the tab it is in
async function openList(method, args, title) {
  const key = JSON.stringify([here(), method, args]), known = S.tabs.find(t => t.id === opened.get(key));
  if (known && known.kind === "load") return go(known.id);
  const id = known ? known.id : "load" + (++loads);
  opened.set(key, id);
  if (!known) add({ id, kind: "load", title, list: true, folder: method === "folder", space: here() });
  go(id, true);
  const view = await showInto(id, call(method, args), !!known);
  if (view) opened.set(key, view.id);
}

async function attach(t, rows, whole) {
  if (!rows.length) return;
  await Promise.resolve(S.arriving).catch(() => {});  // the attachment belongs to the workspace now on screen
  await guard(call("attach", { view_id: t.id, document_ids: rows.map(r => r.id), whole }).then(set => {
    addSet({ ...set, title: t.title });
    if (!whole) t.sel.clear();
    draw();
  }));
}
function addSet(set) {
  const same = a => a.ids.length === set.ids.length && a.ids.every((id, i) => id === set.ids[i]);
  if (!S.attached.some(same)) S.attached = S.attached.filter(a => !(a.whole && set.whole && a.view === set.view)).concat(set);
  S.menu = false;
  S.opened = null;
  if (!S.settings.right_open) setting({ right_open: true });
  drawRight();
  $("say").focus({ preventScroll: true });
}
const attachTab = t => attach(t, shown(t), !narrowed(t) && !(t.kind === "search" && t.weak));

/* An answer the person types: the question stays open, and its first words are already there. */
function typing(start) { $("say").value = start || ""; $("say").focus(); $("say").setSelectionRange($("say").value.length, $("say").value.length); }
async function chooseFolder() {
  await guard(call("pick_folder").then(f => f && send(f.path)));
}
async function send(text) {
  text = text.trim();
  if (!text || S.busy) return;
  const plan = text.match(/^\/plan(?:\s+([^]*))?$/i);
  if (plan && active()) {
    S.log.push({ me: true, text }, { text: "Your plan is open in its own tab." });
    $("say").value = "";
    closeSlash();
    return openPlan((plan[1] || "").trim());
  }
  if (S.tabs.some(t => t.out)) await Promise.all(S.tabs.filter(t => t.out).map(t => retick(t.id)));  // a "yes" typed right after a tick means the ticks on screen
  if (S.busy) return;
  const t = meant(), sel = picked(t);
  const attached = S.attached.slice();
  const seen = attached.length ? null : sel.length || pointed(t) && shown(t).length ? { label: t.title } : null;
  const mine = { me: true, text, sets: attached, seen }, last = S.log[S.log.length - 1], asked = last && last.card || null;
  S.log.push(mine);
  S.attached = [];  // an old attachment never slips into the next instruction
  S.menu = false; S.opened = null;
  $("say").value = "";
  closeSlash();
  await turn(call("ask", { text, attached: attached.map(a => a.id), selected: attached.length ? [] : sel.map(r => r.id),
    active: /^v\d/.test(t.id) ? t.id : null, card: asked, lists: lists().map(x => x.id),
    showing: attached.length || sel.length || !pointed(t) || !narrowed(t) ? [] : shown(t).map(r => r.id) }), mine);
}
/* `at`: the change whose own button was pressed. Its card and its tab say what came of it, so nothing is added to the chat. */
async function turn(job, mine, at) {
  const asked = here();  // an answer goes to the chat it was asked in, also when another workspace is on screen by then
  S.busy++;
  drawRight();
  try {
    const reply = await job;
    within(asked, () => {
      if (mine && reply.keep && !S.attached.length) S.attached = mine.sets;  // refused, and still what "these" are
      if (mine && reply.used) mine.sets = reply.used.sets;
      answer(reply, at);
    });
    if (asked !== here() && reply.text) { const w = S.overview.workspaces.find(x => x.id === asked); if (w) toast(w.name + ": " + reply.text.split("\n")[0]); }
  } catch (error) {
    within(asked, () => S.log.push({ text: error.message, error: true }));
  } finally {
    S.busy--;
    mood();
    draw();
    $("log").scrollTop = $("log").scrollHeight;
  }
}
/* A new conversation, in the session too: it forgets what was said and withdraws what still waited for an answer. */
async function clearChat() {
  if (S.clearing) return;
  S.clearing = true;
  S.busy++;  // nothing is sent before the session has forgotten
  drawRight();
  try { cleared(await call("clear")); } catch (error) { toast(error.message); }
  S.busy--;
  S.clearing = false;
  mood();
  draw();
  $("say").focus();
}
function cleared(done) {
  const waited = S.tabs.some(t => done.closed.includes(t.id) && t.kind === "preview");
  for (const t of S.tabs) if (t.quiet && own(t)) call("close_view", { view_id: t.id });
  S.tabs = S.tabs.filter(t => !(t.quiet && own(t)) && !done.closed.includes(t.id));
  for (const t of S.tabs) if (isList(t) && own(t)) { t.apart = true; t.handle = ""; t.sel = new Set(); }
  if (S.on !== "den" && !S.tabs.some(t => t.id === S.on)) S.on = base();
  Object.assign(S, { log: [], attached: [], menu: false, opened: null, peek: null });
  if (waited) toast("The plan that was waiting is withdrawn. Nothing was changed.");
}
/* What was asked decides where the answer is, never how many files it has: a question is answered in the chat, a change to one
   named thing has a card there from its yes to its undo, and a change to a set of files has one tab, with ticks. */
const inChat = t => isList(t) && /^(search|list)$/.test(t.kind);
const plans = t => t.kind === "preview" || t.kind === "report";
function answer(reply, at) {
  if (reply.cleared) return cleared(reply.cleared);
  for (const m of S.log) { delete m.choices; delete m.which; delete m.tries; }  // an old question can't be answered twice
  const said = at && [...S.log].reverse().find(m => m.card === at);  // where the button's own change was last spoken of
  if (reply.closed) {
    for (const m of S.log) if (m.card === reply.closed) m.was = { ...m.was, no: true };
    S.tabs = S.tabs.filter(t => t.id !== reply.closed);
    if (S.on !== "den" && !S.tabs.some(t => t.id === S.on)) S.on = lastUsed();
  }
  if (reply.gone) S.tabs = S.tabs.filter(t => !reply.gone.includes(t.id));  // plans this one takes the place of
  let card = null;
  if (reply.open) {
    const from = S.on, there = strip().some(t => t.id === reply.open.id), made = put(reply.open);
    if (plans(made)) card = made.id;
    if (card && !made.group) { made.quiet = !there; if (!S.settings.right_open) setting({ right_open: true }); }  // its card is in the chat
    else if (inChat(made) && from !== made.id) { S.peek = made.id; made.quiet = !there; }  // the tab on screen stays
    else { S.peek = null; delete made.quiet; S.on = made.id; }
  }
  if (reply.tabs) for (const t of reply.tabs) call("show", { view_id: t.id }).then(view => { const there = strip().some(x => x.id === view.id); put(view).quiet = !there; draw(); }, () => {});
  if (reply.warning) warn(reply.warning);
  if (said && !reply.choices) Object.assign(said, { text: reply.text, error: reply.error });
  else if (reply.text || reply.which || reply.choices) S.log.push({ where: reply.where, other: reply.other, cancel: reply.cancel, tries: reply.tries, text: reply.text, error: reply.error, card, open: reply.open && !card && { id: reply.open.id, title: reply.open.title, kind: reply.open.kind, ...sample(S.tabs.find(t => t.id === reply.open.id)) },
    tabs: reply.tabs, choices: reply.choices, which: reply.which, whole: reply.whole, again: reply.again });
  if (reply.history) { S.history = reply.history; if (!S.tabs.some(t => t.id === "history")) S.tabs.push({ id: "history", kind: "history", title: "History" }); S.on = "history"; }
  for (const view of reply.updated || []) if (S.tabs.some(t => t.id === view.id)) put(view);  // changes this one undid
  if (reply.changed) { S.history = null; reload(); }
  if (reply.open && reply.open.kind === "report") mood(reply.open.ok ? "happy" : "away");
}
/* The window's own close button. While files are being indexed the browser is told to stay (beforeunload), Syami's side
   answers its box, and the question is asked here. It still stays while Syami prepares to leave: a second press must not
   close the window before the indexing is safe in the background. */
addEventListener("beforeunload", e => { if (S.status.indexing && S.leaving !== "agreed") { e.preventDefault(); e.returnValue = "indexing"; } });
async function leave(keep) {
  S.leaving = true;
  try { await call("leave", { keep_indexing: keep }); S.leaving = "agreed"; } catch (error) { S.leaving = false; throw error; }
}
/* Asked at once, from what the page knows: an answer from Syami may wait behind other work, and until then the close
   button would seem to do nothing. One question at a time, however often the button is pressed. */
let exit = null;
const waits = box => !!box && box.isConnected && box.open;
async function closing() {
  if (S.leaving || waits(exit)) return;
  const way = (label, note, props) => h("button", { class: "bt way", type: "button", ...props }, h("b", null, label), h("span", null, note));
  const box = exit = askBox("Indexing is still in progress", "What should happen to it when Syami closes?",
    then => h("div", { class: "ways" },
      way("Keep Syami open", "Indexing continues normally.", { autofocus: true, onclick: then() }),
      way("Continue indexing in the background and exit", "It ends by itself when it is done.",
        { onclick: then(() => { toast("Moving the indexing to the background…"); return leave(true); }) }),
      way("Stop indexing and exit", "It goes on from there when you open Syami again.",
        { onclick: then(() => { toast("Stopping the indexing…"); return leave(false); }) })));
  const now = await call("status").catch(() => S.status);
  if (!now.indexing && waits(box)) { box.close(); return guard(leave(false)); }  // finished since the page last looked
}
/* A model that is being installed, or how that ended: in the corner, and beside its line in Settings. */
const install = pack => { S.status.model = { state: "working", pack, name: "", text: "Getting ready…", share: null }; S.seen = null; drawModel(); return guard(call("install_model", { pack }).then(m => { S.status.model = m; drawModel(); poll(); })); };
const stopInstall = () => guard(call("install_model", { do: "stop" }).then(poll));
const far = m => [h("p", { class: "said", "aria-live": "off" }, m.text), h("div", { class: "far", role: "progressbar", "aria-label": "Installing the " + m.name, "aria-valuemin": "0", "aria-valuemax": "100" }, h("i"))];
/* The next step of a running installation, in place: its buttons stay the same ones, for a click or the keyboard. */
function further(el, m) {
  const said = m.state === "working" && el.querySelector(".said");
  if (!said || said.nextSibling.getAttribute("aria-label") !== "Installing the " + m.name) return false;
  said.textContent = m.text;
  said.nextSibling.setAttribute("aria-valuenow", String(Math.round((m.share || 0) * 100)));
  said.nextSibling.firstChild.style.width = (m.share || 0) * 100 + "%";
  return true;
}
function drawModel() {
  const m = S.status.model || {}, box = $("model"), key = JSON.stringify([m, S.seen]), was = S.installing;
  if (box.dataset.now === key) return;
  box.dataset.now = key;
  S.installing = m.state === "working";
  const button = (label, job) => h("button", { class: "bt", type: "button", onclick: job }, label);
  const later = label => button(label || "Close", () => { S.seen = m.state; drawModel(); }), again = label => button(label, () => install(m.pack));
  const card = {
    working: () => [h("b", null, "Installing the " + (m.name || "model")), ...far(m), h("p", null, "You can go on using Syami."), h("div", { class: "row" }, later("Hide"), button("Stop", stopInstall))],
    done: () => [h("b", null, "The " + m.name + " is installed"), h("p", null, m.text), h("div", { class: "row" }, later())],
    stopped: () => [h("b", null, "Installing the " + m.name + " was stopped"), h("p", null, m.text), h("div", { class: "row" }, again("Go on"), later())],
    failed: () => [h("b", null, "The " + m.name + " is not ready"), h("p", null, m.text), h("div", { class: "row" }, again("Try again"), later())],
  }[m.state];
  if (S.seen === m.state || !further(box, m)) { box.replaceChildren(...(card && S.seen !== m.state ? card() : [])); further(box, m); }
  for (const el of document.querySelectorAll("[data-pack]")) getModel(el);
  if (was && !S.installing && S.about) lookAgain();  // the status says it is there now
}
/* The last line of a model's card in Settings: whether it is there and the button that installs it, or how far that is. */
function getModel(el) {
  const m = S.status.model || {}, way = el.way, mine = m.pack === way.pack ? m : {};
  if (further(el, mine)) return;
  const broke = mine.state === "failed", halted = mine.state === "stopped";
  el.replaceChildren(...(mine.state === "working" ? [h("div", null, ...far(m)), h("button", { class: "bt", type: "button", onclick: stopInstall }, "Stop")]
    : [h("p", { class: broke ? "no" : "soft" }, broke || halted ? m.text : way.state),
      h("button", { class: "bt", type: "button", disabled: m.state === "working", onclick: () => install(way.pack) }, (broke ? "Try again" : halted ? "Go on" : way.label) + ", " + way.size)]));
  further(el, mine);
}
const modelWay = way => { const el = h("div", { class: "get", "data-pack": way.pack }); el.way = way; getModel(el); return el; };
/* The first start, while the language model is missing. Answered once, either way; Settings has the same button. */
function offerModel(o) {
  const answered = () => S.settings.model_asked || setting({ model_asked: true });
  const box = askBox("Install the language model?", "It lets you ask in your own words. It runs only on this computer, and Syami works without it. About " + o.size + " to download."
      + (o.low ? " With 8 GB of memory or less it is slow, so it stays off until you turn it on." : ""),
    then => [h("p", null, "You can also install it later in Settings."), h("div", { class: "row" }, h("button", { class: "go", type: "button", autofocus: true, onclick: then(() => { answered(); return install(o.pack); }) }, "Install model"),
      h("button", { class: "bt", type: "button", onclick: then(answered) }, "Skip for now"))]);
  box.addEventListener("close", answered);  // Escape skips too; the buttons don't wait for this event: a window that is covered doesn't get it
}
/* A newer version: said once in a corner and never in the way. "Later" is until Syami is opened again. */
function drawUpdate() {
  const u = S.status.update || {}, box = $("update"), key = JSON.stringify([u, S.later]);
  if (box.dataset.now === key) return;
  box.dataset.now = key;
  const install = () => { S.status.update = { state: "working", version: u.version, text: "Starting…" }; drawUpdate(); guard(call("update", { do: "install" }).then(poll)); };
  const later = h("button", { class: "bt", type: "button", onclick: () => { S.later = u.version + u.state; drawUpdate(); } }, u.state === "available" ? "Later" : "Close");
  const card = {
    available: () => [h("b", null, "Syami " + u.version + " is available"), h("p", null, "Syami closes for the update and opens again by itself. Your workspaces and settings stay."),
      u.notes.length ? h("ul", null, u.notes.map(n => h("li", null, n))) : null, h("div", { class: "row" }, h("button", { class: "bt full", type: "button", onclick: install }, "Update now"), later)],
    working: () => [h("b", null, "Getting Syami " + u.version + " ready"), h("p", null, u.text), h("p", null, "You can go on using Syami.")],
    ready: () => [h("b", null, "Installing Syami " + u.version), h("p", null, "Syami closes now and opens again by itself in a moment.")],
    done: () => [h("b", null, "Syami was updated to " + u.version), h("div", { class: "row" }, later)],
    failed: () => [h("b", null, "Syami was not updated"), h("p", null, u.text), h("div", { class: "row" }, later)],
  }[u.state];
  box.replaceChildren(...(card && S.later !== u.version + u.state ? card().filter(Boolean) : []));
  if (u.state === "ready" && !S.leaving) guard(leave(false));
}
async function reload() {
  try { const at = S.moves, now = await call("overview"); if (at !== S.moves) return; if (adopt(now)) { draw(); findThemes(); } } catch { /* the next look shows it */ }
}
async function openFile(t, row, explorer) {
  await guard(call("open_file", { view_id: t.id, number: row.n, explorer: !!explorer }).then(done => {
    if (done.warning) warn(done.warning); else toast((explorer ? "Showing in File Explorer: " : "Opened ") + done.opened);
  }));
}
/* A question over the page. `buttons` gets `then`: what a button does is close the question, and then its job. */
function askBox(title, text, buttons) {
  const old = $("ask"); if (old) old.remove();
  const box = h("dialog", { id: "ask", class: "dlg still", "aria-labelledby": "asktitle", "aria-describedby": "asktext" },
    h("h1", { class: "q", id: "asktitle" }, title), h("p", { id: "asktext" }, text),
    buttons(job => () => { box.close(); if (job) guard(job()); }));
  box.addEventListener("close", () => box.remove());
  box.addEventListener("keydown", () => box.classList.remove("still"));  // the outline is for who moves with the keyboard
  document.body.append(box);
  box.showModal();
  return box;
}
/* `lost`: Undo cannot bring it back, so the button that does it is red. Red stands for nothing else. */
const confirmBox = (title, text, no, yes, job, lost) => askBox(title, text, then => h("div", { class: "row" },
  h("button", { class: "bt", type: "button", autofocus: true, onclick: then() }, no), h("button", { class: lost ? "bt lost" : "bt", type: "button", onclick: then(job) }, yes)));
const warn = w => confirmBox("Open " + w.name + "?", "It is a " + (w.extension || "risky") + " file: " + w.reason + ". Open it only if you know where it came from.",
  "Don't open", "Open anyway", () => call("open_anyway", { token: w.token }).then(d => toast("Opened " + d.opened)));
const removeWorkspace = id => guard(call("remove_workspace", { workspace_id: id }).then(w => confirmBox("Remove the workspace " + w.name + "?",
  "Its " + files(w.files) + (w.files === 1 ? " stays" : " stay") + " on your disk." + (w.rules ? " " + w.rules : ""),
  "Keep it", "Remove workspace", () => call("remove_workspace_now", { token: w.token }).then(o => {
    const open = here() === id;
    S.moves++;
    if (open) { swap(o.active); S.on = "den"; }  // another one was open: it stays
    adopt(o);
    draw();
    toast("The workspace was removed. Your files were not touched."); }), true)));
function decide(t, yes) {
  t.working = true;
  draw();
  if (yes) follow(t);
  return turn(call(yes ? "approve" : "reject", { view_id: t.id, token: t.token }), null, t.id).finally(() => { t.working = false; const now = S.tabs.find(x => x.id === t.id); if (now) now.working = false; draw(); });
}
/* How far a running change is, on its button and beside the chat; only a change that takes a while gets to show it. */
async function follow(t) {
  await new Promise(done => setTimeout(done, 500));
  if (!t.working) return;
  const now = await call("changing").catch(() => null);
  if (now && t.working) { t.far = num(now[0]) + " of " + num(now[1]); S.working = "Changing files… " + t.far; for (const el of document.querySelectorAll(".share")) el.textContent = "Working… " + t.far; drawStatus(); }
  follow(t);
}
/* `at`: the change on whose own card or tab the button was; elsewhere (History, the last line) the chat says it anew. */
const undo = (task, finish, at) => turn(call("undo", { task, finish: !!finish }), null, at);
async function setting(changes) {
  Object.assign(S.settings, changes);
  look();
  await guard(call("settings", { changes }));
}
function look() {
  const s = S.settings, app = $("app"), dark = matchMedia("(prefers-color-scheme: dark)").matches;
  document.documentElement.dataset.mode = s.mode === "system" ? (dark ? "dark" : "light") : s.mode;
  S.small = innerWidth < 1000;
  app.classList.toggle("nl", !s.left_open || S.small);
  app.classList.toggle("atden", S.on === "den");  // no workspace is open there: no tabs, nothing to ask about
  app.classList.toggle("nr", !s.right_open || S.on === "den");
  app.classList.toggle("nodragon", !s.dragon);
  app.classList.toggle("atset", S.on === "settings");  // the model's own card says how far it is
  app.classList.toggle("homealone", !s.dragon_home);
  app.style.setProperty("--l", s.left_width + "px");
  app.style.setProperty("--r", Math.min(s.right_width, Math.max(Math.min(320, innerWidth * .42), innerWidth - 52 - 420)) + "px");
}

// ---------- the centre
/* `at`: on the start page, which belongs to no workspace: where to search, shown in the box, and what searching does. */
function searchBar(text, big, at) {
  const input = h("input", { id: "q", "aria-label": "Describe the file you are looking for", placeholder: "Describe what you’re looking for", value: text || "", autocomplete: "off", spellcheck: "false", maxlength: 1000, oninput: at ? e => { S.typed = e.target.value; } : null });
  return h("form", { class: "fs" + (big ? " big" : ""), role: "search", onsubmit: e => { e.preventDefault(); if (at) return at.go(input.value); tab().edit = false; find(input.value, false); } },
    icon("find", 18), input, at ? at.chip : big && h("kbd", null, "Ctrl K"), h("button", { class: "bt full" }, "Search"));
}
function focusSearch() { const t = tab(); if (!$("q")) { if (t.kind === "search" && isList(t)) { t.edit = true; draw(); } else go(active() ? "home" : "den"); } const q = $("q"); if (q) { q.focus(); q.select(); } }

/* The round window of the first page. One element, kept for as long as Syami is open, so going back to it costs nothing. */
let den = null;
function Den() {
  const back = h("canvas", { class: "rock" }), front = h("canvas", { class: "rock" }), seat = h("div", { class: "dragon" });
  const el = h("div", { class: "globe", "aria-hidden": "true" }, back, seat, front);
  const pet = SyamiDragon(seat, () => pet.set("idle"));
  const at = () => {  // whole screen pixels for every pixel of the drawing
    const scale = Math.max(1, Math.round(.8 * devicePixelRatio)) / devicePixelRatio;
    el.style.setProperty("--px", scale + "px");
    return { x: Math.round(187 * scale), y: Math.round(296 * scale), scale, day: document.documentElement.dataset.mode === "light" };
  };
  at();
  const picture = SyamiDen(back, front, at);
  let lit = false;
  return { el, show() { picture.build(); if (!lit) { lit = true; setTimeout(() => picture.light(1, 1200), 250); } } };
}
/* Syami on the search box, for the same reason one element. */
let perch = null;
function Perch() {
  const el = h("div", { class: "dragon perch", "aria-hidden": "true" }), pet = SyamiDragon(el, () => pet.set("idle"), true);
  el.popover = "manual";  // carried, it is above everything: the page around it would cut it off
  return el;
}
const WORDS = {
  late: [["Still up?", "Let’s find it quickly."], ["Working late?", "Tell me what you remember about the file."]],
  early: [["Early start", "Which file are we looking for?"], ["Good morning", "Up before most of your files."]],
  morning: [["Good morning", "Which file are we looking for?"], ["Good morning", "What do you need today?"]],
  afternoon: [["Good afternoon", "What went missing?"], ["Good afternoon", "Which file are we looking for?"]],
  evening: [["Good evening", "Which file are we looking for?"], ["Good evening", "One more file for today?"]],
};
let greeted = null;  // the same words until that part of the day is over
function greeting() {
  const hour = new Date().getHours(), part = hour < 4 || hour > 22 ? "late" : hour < 8 ? "early" : hour < 12 ? "morning" : hour < 17 ? "afternoon" : "evening";
  if (!greeted || greeted.part !== part) greeted = { part, words: WORDS[part][Math.floor(Math.random() * WORDS[part].length)] };
  return greeted.words;
}
/* The workspace the start page searches: the one picked there, else the one used last. */
const target = () => { const all = S.overview.workspaces; return all.find(w => w.id === S.place) || all.find(w => w.id === (active() || {}).id) || all[0]; };
/* A search that was begun in the small window over other programs ("See all results in Syami"). */
async function takeAsked() {
  const asked = S.overview && await call("asked_for").catch(() => null), w = asked && (S.overview.workspaces.find(x => x.id === asked.workspace) || target());
  if (!w) return;
  for (const box of document.querySelectorAll("dialog[open]")) if (!S.leaving) box.close();
  findIn(w, asked.text, asked.workspace === null);
}
function findIn(w, text, everywhere) {
  if (!text.trim()) return focusSearch();
  S.typed = "";
  const ready = w.id === here() ? S.going ? S.arriving : null : (enter(w), S.arriving);
  find(text, everywhere, ready);
}
function hints(w) {
  const known = w.id === here() ? active() : (S.sides.get(w.id) || {}).overview, some = known ? known.examples : [];
  return h("div", { class: "egs" }, some.length ? [h("span", null, "For example"), some.slice(0, 3).map(x => h("button", { class: "lk", type: "button", onclick: () => findIn(w, x) }, x))] : w.id === here() && known && !known.counted ? bone("46%") : null);
}
/* Where something is still on its way: a quiet bar of its size and in its place, so that nothing moves when it comes. */
const bone = width => h("i", { class: "sk", "aria-hidden": "true", vars: { width } });
/* The first thing the window shows: a search box and the way into each workspace, or how to begin where there is none yet. */
function denView() {
  const o = S.overview, some = o && o.workspaces.length;
  if (o && !some) return firstView();
  const [hello, ask] = greeting(), top = [h("h1", null, hello), h("p", { class: "sub" }, o ? ask : "Getting ready…")];
  if (!o) return h("div", { class: "start" }, h("div", { class: "col" }, h("div", { class: "greet" }, top, perch = perch || Perch()), h("div", { class: "fs big", "aria-hidden": "true" }, icon("find", 18), bone("40%")),
    h("div", { class: "egs" }, bone("46%")), h("h2", null, "Workspaces"), h("div", { class: "doors", "aria-hidden": "true" }, Array.from({ length: S.rooms + 1 }, (_, i) => h("div", null, icon("folder", 18), bone([28, 22, 34][i % 3] + "%"))))));
  const w = target(), choose = e => menuAt(e, "Search in", o.workspaces.map(x => [x.name, () => { S.place = x.id; draw(); focusSearch(); }, x === w]), () => $("view").querySelector(".where").focus());
  if (active() && w.id === active().id && !active().counted) findExamples();
  perch = perch || Perch();
  const place = ["in ", h("b", null, w.name)];
  return h("div", { class: "start" }, h("div", { class: "col" }, h("div", { class: "greet" }, top, perch),
    searchBar(S.typed, true, { go: text => findIn(w, text), chip: o.workspaces.length > 1 ? h("button", { class: "where", type: "button", title: "Searches " + w.name + ". Choose another workspace.", "aria-haspopup": "menu", onclick: choose }, place, h("i")) : h("span", { class: "where", title: w.name }, place) }),
    hints(w),
    h("h2", null, "Workspaces"),
    h("div", { class: "doors", role: "group", "aria-label": "Workspaces" }, o.workspaces.map(x => h("button", { type: "button", title: x.name, onclick: () => enter(x), oncontextmenu: e => workspaceMenu(e, x) }, icon("folder", 18), h("b", null, x.name), h("small", null, files(x.files)), icon("arr"))),
      h("button", { class: "new", type: "button", onclick: () => local("create", "New workspace") }, icon("plus", 18), h("b", null, "New workspace")))));
}
function firstView() {
  den = den || Den();
  const step = (title, more) => h("li", null, h("b", null, title), h("span", null, more));
  const begin = () => pickFolders().then(got => { if (got) local("create", "New workspace"); });
  return h("div", { class: "start" }, h("div", { class: "col" },
    h("div", { class: "hello" }, h("div", null, h("h1", null, "Welcome to Syami"), h("p", { class: "sub" }, "Every file you forgot, remembered. Show me your folders to begin."), h("button", { class: "go", type: "button", onclick: begin }, "Choose folders")), den.el),
    h("h2", null, "How it works"),
    h("ol", { class: "doors" }, step("Choose your folders", "They become your first workspace"), step("Syami reads them", "Files stay where they are, on this computer"), step("Ask in your own words", "Like “the physics notes from March”"))));
}
/* Opens a workspace, in the tab `id` or its overview. What is known of it is on screen at once; the session follows and what
   it says then is put right quietly. Of several quick clicks, the last one counts. */
async function enter(w, id) {
  if (w.id === here()) { const from = S.on; go(id || "home"); if (from !== S.on && tab().kind === "home") build(); return; }
  tab().top = $("view").scrollTop;
  S.moves++;
  S.place = null;
  S.going = w.id;
  const peek = (S.sides.get(w.id) || {}).on === id ? null : false;
  swap(w);
  S.on = id || homeOf(w.id);
  if (peek === false) S.peek = null;
  delete tab().quiet;
  draw();
  $("view").scrollTop = tab().top || 0;
  if (tab().kind === "home") build();
  const arriving = S.arriving = call("use_workspace", { workspace_id: w.id });
  try {
    const o = await arriving;
    if (S.arriving !== arriving) return;
    S.going = null;
    S.moves++;
    const same = JSON.stringify(o.active) === JSON.stringify(active());
    adopt(o);
    if (tab().kind === "home" && !same) draw(); else { drawLeft(); drawStatus(); }
    if (isList(tab())) refresh(tab());
    poll();
    findThemes();
    glances();
  } catch (error) {
    if (S.arriving !== arriving) return;
    S.going = null;
    toast(error.message);
    poll();
  }
}
/* The chat, its attachments and what was found out belong to a workspace: this one's are put away, the other's taken out. */
const SIDE = () => ({ log: [], attached: [], opened: null, peek: null, themes: null, overview: null, stage: "", on: null });
const side = id => S.sides.get(id) || SIDE();
const put_away = id => S.sides.set(id, { log: S.log, attached: S.attached, opened: S.opened, peek: S.peek, themes: S.themes, overview: active(), stage: S.status.stage, on: S.on });
function swap(to) {
  if (active()) put_away(active().id);
  const s = to ? side(to.id) : SIDE();
  Object.assign(S, { log: s.log, attached: s.attached, opened: s.opened, peek: s.peek, themes: s.themes, menu: false });
  S.status = { ...S.status, text: "", stage: s.stage, reading: null, mark: null };
  const w = to && S.overview.workspaces.find(x => x.id === to.id);
  S.overview = { ...S.overview, workspaces: S.overview.workspaces.map(x => ({ ...x, active: !!w && x.id === w.id })),
    active: s.overview || (w ? { id: w.id, name: w.name, files: w.files, searchable: null, waiting: 0, unread: 0, skipped: 0, folders: [], groups: [], examples: [], counted: true } : null) };
}
/* Does this as if that workspace were on screen: its chat gets the answer, and the page stays where it is. */
function within(space, job) {
  if (!space || space === here()) return job();
  if (!S.overview.workspaces.some(w => w.id === space)) return;  // removed meanwhile
  const s = side(space), now = { log: S.log, attached: S.attached, opened: S.opened, peek: S.peek, on: S.on, menu: S.menu };
  Object.assign(S, { log: s.log, attached: s.attached, opened: s.opened, peek: s.peek, on: s.on || "den", inside: space });
  try { job(); } finally {
    S.sides.set(space, { ...s, log: S.log, attached: S.attached, opened: S.opened, peek: S.peek, on: S.on });
    Object.assign(S, now, { inside: null });
  }
}
/* A new look at the workspaces. False when another one is open in the session by now, by the user's own words or because this
   one was removed elsewhere: the window goes there. */
function adopt(o) {
  const was = here(), now = o.active && o.active.id, ids = new Set(o.workspaces.map(w => w.id));
  S.overview = was && was !== now ? { ...o, active: active() } : o;
  for (const t of S.tabs) if (t.kind === "home") t.title = (o.workspaces.find(w => w.id === t.space) || t).name || t.title;
  S.tabs = S.tabs.filter(t => (!t.space || ids.has(t.space)) && (t.kind !== "workspace" || ids.has(t.ws)));
  for (const id of S.sides.keys()) if (!ids.has(id)) S.sides.delete(id);
  if (S.on !== "den" && tab() === DEN) S.on = "den";
  if (was === now || !was && !now) return true;
  if (!now) { S.moves++; swap(null); S.sides.delete(was); S.overview = o; draw(); return false; }
  const den = S.on === "den";
  enter(o.workspaces.find(w => w.id === now));
  if (!ids.has(was)) S.sides.delete(was);
  if (den) go("den");
  return false;
}
/* Looks at the workspaces that were not opened yet, so that opening one shows it at once. */
let glancing = false;
async function glances() {
  if (glancing) return;
  glancing = true;
  for (const w of S.overview.workspaces.map(x => x.id)) {
    try {
      if (w === here() ? !S.themes : !side(w).themes) {
        const kept = await call("themes_kept", { workspace_id: w });
        if (kept && w !== here()) S.sides.set(w, { ...side(w), themes: kept }); else if (kept && !S.themes) { S.themes = kept; if (tab().kind === "home") draw(); }
      }
      if (w === here() || side(w).overview) continue;
      const seen = await call("glance", { workspace_id: w });
      if (seen && w !== here()) S.sides.set(w, { ...side(w), overview: seen });
    } catch { /* it is looked at when it is opened */ }
  }
  glancing = false;
}
/* The overview of a workspace just opened: its bars stack up and its numbers count, over a page that is already usable. */
function build() {
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  $("view").querySelectorAll(".pile").forEach((p, c) => [...p.querySelectorAll("i")].reverse().forEach((bar, r) =>
    bar.animate([{ transform: "translateY(-26px)", opacity: 0 }, { transform: "none", opacity: 1 }], { duration: 200, delay: c * 18 + r * 16, easing: "cubic-bezier(.2,.7,.3,1)", fill: "backwards" })));
  const b = $("view").querySelector(".stats b"), end = active() ? active().files : 0, from = performance.now();
  if (!b || end < 10) return;
  (function tick() {
    if (!b.isConnected) return;  // drawn anew: the number is there
    const p = Math.min(1, (performance.now() - from) / 320);
    b.textContent = num(Math.round(end * (1 - (1 - p) ** 3)));
    if (p < 1) requestAnimationFrame(tick);
  })();
}

function homeView() {
  const a = active();
  if (!a) return denView();
  const most = Math.max(1, ...a.groups.map(g => g.files)), per = Math.max(1, Math.ceil(most / 10));  // ten sheets at most: spread apart they still end below "By type"
  const by = a.files - a.searchable - a.waiting - a.unread;
  if (!a.counted) findExamples();
  return [searchBar("", true),
    a.examples.length ? h("div", { class: "egs" }, h("span", null, "For example"), a.examples.map(x => h("button", { class: "lk", type: "button", onclick: () => find(x) }, x))) : h("div", { class: "egs" }),
    h("h1", null, a.name),
    h("div", { class: "stats" }, h("div", null, h("b", null, num(a.files)), a.files === 1 ? "file" : "files"), a.searchable === null ? null : h("div", null, h("b", null, num(a.searchable)), "searchable by contents"),
      a.waiting ? h("div", null, h("b", null, num(a.waiting)), "still to read") : null, by > 0 ? h("div", null, h("b", null, num(by)), "found by name and details") : null,
      a.unread ? h("button", { type: "button", title: "Found by name only. Opens the list.", onclick: () => openList("group", { key: "unread" }, "Files Syami couldn’t read") }, h("b", null, num(a.unread)), "not readable", icon("arr", 12)) : null,
      a.folders.length ? h("div", null, h("b", null, num(a.folders.length)), a.folders.length === 1 ? "folder" : "folders") : null),
    h("div", { id: "progress" }),
    a.groups.length ? [h("h2", null, "By type"), h("div", { class: "piles", vars: { "--c": a.groups.length } }, a.groups.map(g =>
      h("button", { class: "pile", type: "button", "data-k": g.key, "aria-label": g.title + ", " + files(g.files), onclick: () => openList("group", { key: g.key }, g.title) },
        h("div", { class: "sheets" }, Array.from({ length: Math.max(1, Math.round(g.files / per)) }, (_, i) => h("i", { vars: { "--n": Math.max(1, Math.round(g.files / per)) - 1 - i } }))), h("b", null, g.title), h("span", null, num(g.files)))))] :
      a.searchable === null ? null : h("p", { class: "soft" }, S.status.text || "No files here yet."),
    themeSection()];
}
function themeSection() {
  const t = S.themes, open = S.settings.themes_open;
  if (!S.settings.themes || !active().files) return null;
  const move = (x, back) => {  // at once, also while files are still being read
    const [from, to] = back ? ["hidden", "themes"] : ["themes", "hidden"];
    S.themes = { ...t, [from]: t[from].filter(y => y !== x), [to]: [...t[to], x] };
    draw();
    guard(call(back ? "restore_theme" : "hide_theme", { key: x.key }).finally(() => findThemes()));
  };
  const card = (x, away) => h("div", { class: "th1" },
    h("button", { type: "button", onclick: () => openList("theme", { key: x.key }, x.name) }, h("b", { title: x.name }, x.name), h("span", { class: "soft" }, files(x.files)), h("small", null, x.words && x.words !== x.name ? x.words : x.samples.join(", "))),
    h("button", { class: away ? "lk back" : "ic", type: "button", title: away ? "Show this theme again" : "Hide this theme", "aria-label": (away ? "Restore the theme " : "Hide the theme ") + x.name, onclick: () => move(x, away) }, away ? "Restore" : icon("x", 12)));
  const none = !t || !t.themes.length && !t.hidden.length;
  return h("div", { class: "sec" }, h("h2", { class: "fold" }, h("button", { type: "button", "aria-expanded": String(open), onclick: () => { setting({ themes_open: !open }); draw(); } }, h("i", { class: "tw", "aria-hidden": "true" }), "Themes"), open && !none && S.status.stage === "ready" ? h("button", { class: "lk", type: "button", disabled: !!S.regrouping, title: "Group the files anew now", onclick: () => { S.regrouping = true; draw(); findThemes(true); } }, S.regrouping ? "Looking…" : "Refresh themes") : null),
    !open ? null : none ? h("p", { class: "hint" }, t && t.why || (S.status.stage === "ready" ? "Looking for files whose text is alike…" : "Themes appear once Syami has finished reading your files."))
      : [t.themes.length ? h("div", { class: "lnks" }, t.themes.map(x => card(x))) : null,
        t.hidden.length ? h("div", { class: "away" }, h("button", { class: "lk", type: "button", "aria-expanded": String(!!S.away), onclick: () => { S.away = !S.away; draw(); } }, (S.away ? "Close hidden themes" : "Hidden themes (" + t.hidden.length + ")")), S.away ? h("div", { class: "lnks" }, t.hidden.map(x => card(x, true))) : null) : null]);
}
/* The example searches are counted after the overview is on screen: it doesn't wait for them. */
let counting = false;
async function findExamples() {
  if (counting) return;
  counting = true;
  const place = active().id, found = await call("examples").catch(() => null), now = active();
  counting = false;
  if (!now) return;
  if (now.id !== place && found && found.workspace === place && side(place).overview) Object.assign(side(place).overview, { examples: found.examples, counted: true });
  if (now.id === place && (!found || found.workspace === place)) {
    Object.assign(now, { examples: found ? found.examples : now.examples, counted: true });
    if (tab().kind === "home") draw(); else if (S.on === "den") fillHints();
  } else if (now.id !== place && tab().kind === "home") findExamples();  // another workspace was opened meanwhile
}
const fillHints = () => { const row = $("view").querySelector(".start .egs"); if (row) row.replaceWith(hints(target())); };
/* The kept themes are on screen at once. What there is to do about them, grouping after many changes and naming, goes on
   behind them a step at a time, for the workspace on screen. */
let finding = false;
async function findThemes(refresh) {
  if (finding || !S.settings.themes || !active() || S.status.stage !== "ready") return;
  finding = true;
  const place = active().id;
  try {
    for (let named = false, turns = 0, found; !turns || found.more && turns < 24; named = true, turns++) {
      found = await call("themes", { named, refresh: !!refresh && !turns });
      if (here() !== place) { if (S.sides.has(place)) side(place).themes = found; break; }
      const changed = shownThemes(found) !== shownThemes(S.themes) || refresh && !turns;
      if (refresh) S.regrouping = false;
      S.themes = found;
      if (changed && tab().kind === "home") draw();
    }
  } catch {
    if (here() === place && !(S.themes && S.themes.themes.length)) S.themes = { themes: [], hidden: [], why: "Syami couldn’t look for themes just now. Details are in its log." };
    if (tab().kind === "home") draw();
  }
  finding = false;
  if (refresh || here() !== place) S.regrouping = false;
  if (S.regrouping) findThemes(true); else if (active() && active().id !== place) findThemes();  // another workspace was opened meanwhile
}
const shownThemes = t => t ? JSON.stringify([t.themes, t.hidden, t.why]) : "";
/* What is being read, how fast and why, and at most one thing to decide about it. Nothing here waits for an answer. */
function progress() {
  const s = S.status, r = s.reading, a = active(), skipped = a ? a.skipped : 0;
  const after = skipped ? h("p", { class: "hint" }, files(skipped) + " skipped, found by name only. ", h("button", { class: "lk", type: "button", onclick: () => guard(call("read_skipped").then(poll)) }, "Read " + (skipped === 1 ? "it" : "them") + " after all")) : null;
  if (!["first_look", "looking", "reading"].includes(s.stage)) return [after];
  const share = s.stage === "reading" && s.files ? Math.round(100 * s.ready / s.files) : null;
  const pace = r && S.settings.speed_asked && r.speed === "gentle" ? h("button", { class: "lk", type: "button", onclick: () => faster(!r.boosted) }, r.boosted ? "Back to balanced" : "Speed up now") : null;
  return [share === null ? null : h("div", { class: "bar" }, h("i", { vars: { width: share + "%" } })),
    h("p", { class: "soft" }, s.text + ". " + (r ? r.text + ". " : "") + (s.files ? "You can search now. " : "")), pace, forLast(r), decisions(r), after];
}
const forLast = r => !r || !r.later || !r.later.count ? null : h("p", { class: "hint" }, (r.later.count === 1 ? "A long file is" : num(r.later.count) + " long files are") + " read last: " + r.later.names.join(", ") + (r.later.count > r.later.names.length ? " and " + num(r.later.count - r.later.names.length) + " more" : "") + ".");
const faster = on => guard(call("speed", { do: on ? "now" : "gently" }).then(poll));
const tell = (title, text, ...buttons) => h("div", { class: "tell", role: "note" }, h("b", null, title), h("p", null, text), h("div", { class: "row" }, buttons));
/* Everything that is asked while files are read, all of it at once. An answer takes its question away with the click; what it does
   goes on behind, because Syami may be busy with something else first. */
function decisions(r) {
  const asked = [];
  if (r && r.speed === "gentle" && !S.settings.speed_asked) {
    const answer = on => () => { setting({ speed_asked: true }); if (on) faster(true); drawStatus(); };
    asked.push(tell("Indexing runs slower while you work.", "You can search now, and change the speed in Settings.",
      h("button", { class: "bt full", type: "button", onclick: answer(true) }, "Speed up now"), h("button", { class: "bt", type: "button", onclick: answer(false) }, "Keep balanced")));
  }
  const heavy = S.large && active() && S.large.of === active().id && S.status.stage === "reading" ? S.large.list : [];
  if (heavy.length) asked.push(h("div", { class: "tell", role: "note" }, h("b", null, heavy.length === 1 ? "One folder holds a lot of files. Do you want to search in it?" : "These folders hold a lot of files. Do you want to search in them?"),
    h("p", null, "Without " + (heavy.length === 1 ? "it" : "them") + ", the rest is ready sooner. You can add " + (heavy.length === 1 ? "it" : "them") + " back in Settings."),
    h("div", { class: "heavy" }, heavy.map(heavyFolder))));
  return asked;
}
function heavyFolder(x) {
  const answer = job => () => { S.large.list = S.large.list.filter(y => y !== x); drawStatus(); guard(job()); };
  return h("div", null, h("div", null, h("b", null, x.name), h("p", { class: "soft" }, files(x.files) + ", " + (x.program ? "a program’s own folder" : "mostly " + x.mostly) + ". ", h("span", { title: x.path }, shortPath(x.path)))),
    h("div", { class: "row" }, h("button", { class: "lk", type: "button", "aria-label": "See the files in " + x.name, onclick: () => openList("folder", { path: x.path }, x.name) }, "See the files"),
      h("button", { class: "bt", type: "button", "aria-label": "Leave out " + x.name, onclick: answer(() => call("exclude", { patterns: [x.path], here: true }).then(() => { S.rules = null; S.rulesAsked = false; toast("Left out " + x.name + "."); reload(); })) }, "Leave it out"),
      h("button", { class: "bt", type: "button", "aria-label": "Search in " + x.name, onclick: answer(() => call("keep_folder", { path: x.path })) }, "Keep it")));
}
async function findLarge() {
  const a = active();
  if (!a || S.status.stage !== "reading" || S.large && S.large.of === a.id) return;
  S.large = { of: a.id, list: [] };
  try { S.large.list = await call("large_folders"); drawStatus(); } catch { /* only a hint */ }
}
const draft = () => S.draft || (S.draft = { name: S.overview.workspaces.length ? "" : "My files", folders: [], out: [] });
/* Windows' own folder window, for the workspace being set up. True when a folder was added to it. */
async function pickFolders() {
  const got = await guard(call("pick_folders")), d = draft();
  if (!got) return false;
  const fresh = got.folders.filter(f => !d.folders.some(x => x.path === f.path));
  if (fresh.length && !d.folders.length && d.name === "My files") d.name = fresh[0].name;
  d.folders.push(...fresh);
  if (got.not_done.length) toast("Not added: " + got.not_done.join(" "));
  return fresh.length > 0;
}
function startView() {
  const some = S.overview.workspaces.length > 0;
  const d = draft();
  if (!d.everywhere) { d.everywhere = []; guard(call("exclusions").then(r => { d.everywhere = r.rules.filter(x => x.own && x.everywhere); if (d.everywhere.length && S.draft === d && d.folders.length) draw(); })); }
  const name = h("input", { type: "text", value: d.name, maxlength: 40, placeholder: "For example, Study", oninput: e => { d.name = e.target.value; } });
  const make = e => { e.preventDefault(); guard(call("create_workspace", { name: d.name, paths: d.folders.map(f => f.path), left_out: d.out }).then(o => {
    S.draft = null;
    S.moves++;
    S.tabs = S.tabs.filter(t => t.kind !== "create");
    S.overview = { ...o, active: active() };
    swap(o.active);
    adopt(o);
    S.on = base();
    draw();
    $("view").scrollTop = 0;
    poll();
  })); };
  const drop = f => { d.folders = d.folders.filter(x => x !== f); d.out = d.out.filter(p => d.folders.some(x => p.toLowerCase().startsWith(x.path.toLowerCase().replace(/\\?$/, "\\")))); draw(); };
  const leaveOut = kind => () => guard(call("pick_left_out", { kind, paths: d.folders.map(f => f.path), left_out: d.out }).then(out => { if (out) d.out = out; draw(); }));
  return h("div", null, h("h1", null, some ? "New workspace" : "Which files should I look after?"),
    h("p", { class: "hint" }, "Your files stay where they are, on this computer."),
    h("form", { class: "form", onsubmit: make }, h("div", { class: "duo" }, h("label", null, h("b", null, "Name"), name),
        h("div", null, h("b", null, "Folders"), h("div", null, d.folders.map(f => h("p", null, h("span", { class: "mono" }, f.path), h("button", { class: "ic", type: "button", "aria-label": "Don’t include " + f.name, onclick: () => drop(f) }, icon("x")))),
          h("button", { class: d.folders.length ? "bt" : "go", type: "button", onclick: () => pickFolders().then(draw) }, d.folders.length ? "Add more folders" : "Choose folders")))),
      d.folders.length ? [h("section", { class: "out-of", "aria-label": "Leave out of this workspace" }, h("h2", null, "Leave anything out?"),
          h("p", { class: "hint" }, "Optional. Syami won’t read or search these in this workspace. They stay on your disk."),
          d.out.length ? h("div", { class: "set" }, d.out.map(p => h("div", null, h("span", { class: "mono" }, p), h("button", { class: "ic", type: "button", "aria-label": "Include again " + p, onclick: () => { d.out = d.out.filter(x => x !== p); draw(); } }, icon("x"))))) : null,
          h("div", { class: "row" }, h("button", { class: "bt", type: "button", onclick: leaveOut("folder") }, "Leave out folders…"), h("button", { class: "bt", type: "button", onclick: leaveOut("file") }, "Leave out files…")),
          d.everywhere.length ? h("p", { class: "hint" }, "Left out of every workspace: ", h("span", { class: "mono" }, d.everywhere.map(r => r.text).join(", ")), ". Change that in Settings.") : null),
        h("div", { class: "row" }, h("button", { class: "go" }, "Create workspace"))] : null));
}
const pips = level => [h("span", { class: "pip", "aria-hidden": "true" }, [1, 2, 3].map(i => h("u", { class: i <= level ? "f" : "" }))), ["", "Low", "Medium", "High"][level]];
const ROW = 36;
/* How far Syami got with a file (status.py, COVERAGE_KEYS): the word in the list, and what it means. */
const READ = { content: ["Searchable", "Syami has read this file; its contents are in search."], waiting: ["Waiting", "Not read yet. Found by its name meanwhile."],
  failed: ["Not readable", "Found by its name only."],
  details: ["Name only", "There is no readable text in this file. Found by its name and details."], unsupported: ["Name only", "Syami doesn’t read this type of file. Found by its name and details."],
  other: ["Name only", "Found by its name and details."] };
function table(t) {
  const rows = items(t), ranked = t.kind === "search";
  t.list = rows;
  const head = ranked ? [["n", "#"], ["", "Name", "name"], ["e", "Folder", "folder"], ["d", "Modified", "modified"], ["", "Match", "match"], ["w", "Why"]]
    : [...(t.tree ? [["", "Name", "name"]] : [["n", "#"], ["", "Name", "name"], ["e", "Folder", "folder"]]), ["", "Modified", "modified"], ["d", "Size", "size"]];
  const order = t.sort || (t.order && t.order.length > 1 && !t.tree ? [t.order[0], t.order[1] === "desc"] : []);
  const heading = ([c, x, by]) => h("div", { class: c, role: "columnheader", "aria-sort": by && by === order[0] ? order[1] ? "descending" : "ascending" : null },
    by ? h("button", { type: "button", "data-by": by, title: "Sort by " + x.toLowerCase(), onclick: () => sortBy(t, by) }, x, by === order[0] ? h("i", { class: order[1] ? "down" : "up", "aria-hidden": "true" }) : null) : x);
  const body = h("div", { class: "body", role: "rowgroup", vars: { height: rows.length * ROW + "px" } });
  const grid = h("div", { class: ranked ? "ranked" : t.tree ? "tree" : "plain", role: t.tree ? "treegrid" : "grid", "aria-label": t.title, "aria-rowcount": rows.length + 1, "aria-multiselectable": "true" },
    h("div", { class: "tr th", role: "row" }, head.map(heading)), body);
  let from = -1, to = -1;
  function paint(force) {
    const view = $("view"), top = Math.max(0, view.scrollTop - offset(body, view)), a = Math.max(0, Math.floor(top / ROW) - 12), b = Math.min(rows.length, a + Math.ceil(view.clientHeight / ROW) + 28);
    if (!force && a === from && b === to) return;
    [from, to] = [a, b];
    const focused = document.activeElement && body.contains(document.activeElement) ? document.activeElement.dataset.at : undefined;
    body.replaceChildren(...rows.slice(a, b).map((x, i) => x.dir ? folderLine(t, x, a + i, paint) : line(t, fileOf(x), a + i, ranked, paint, x.depth)));
    if (focused !== undefined) { const again = body.querySelector(`[data-at="${focused}"]`); if (again) again.focus({ preventScroll: true }); }
  }
  t.paint = paint;
  t.count = rows.length;
  return grid;
}
/* A folder's files in their own folders, folders first, as File Explorer shows them. Only what is unfolded is listed;
   while a filter is on, everything that matches is. */
function treeOf(t) {
  const rows = shown(t), cut = t.tree.replace(/\\+$/, "").length + 1, open = t.open || (t.open = new Set([""]));
  const root = { dir: true, name: t.title, key: "", path: t.tree, depth: 0, dirs: new Map(), files: [], all: [] }, out = [];
  for (const r of rows) {
    const parts = r.path.slice(cut).split("\\");
    parts.pop();
    let node = root;
    node.all.push(r);
    for (const name of parts) {
      const key = node.key + "\\" + name.toLowerCase();
      if (!node.dirs.has(key)) node.dirs.set(key, { dir: true, name, key, path: node.path.replace(/\\+$/, "") + "\\" + name, depth: node.depth + 1, dirs: new Map(), files: [], all: [] });
      node = node.dirs.get(key);
      node.all.push(r);
    }
    node.files.push(r);
  }
  (function list(node) {
    out.push(node);
    node.open = narrowed(t) || open.has(node.key);
    if (!node.open) return;
    for (const d of [...node.dirs.values()].sort((a, b) => byName.compare(a.name, b.name))) list(d);
    for (const r of t.sort ? node.files : node.files.sort((a, b) => byName.compare(a.name, b.name))) out.push({ row: r, depth: node.depth + 1 });
  })(root);
  return out;
}
const items = t => t.tree ? treeOf(t) : shown(t);
const fileOf = x => x.dir ? null : x.row || x;
const filesIn = list => [...new Set(list.flatMap(x => x.dir ? x.open ? [] : x.all : [fileOf(x)]))];  // an unfolded folder's files are in the list themselves
function fold(t, x, open) {
  if (narrowed(t)) return;
  if (open === undefined ? t.open.has(x.key) : !open) t.open.delete(x.key); else t.open.add(x.key);
  $("table").replaceChildren(table(t));
  t.paint(true);
  const row = $("view").querySelector(`[data-at="${t.at || 0}"]`);  // drawn anew: the arrow keys go on from it
  if (row) row.focus({ preventScroll: true });
}
const offset = (el, view) => el.getBoundingClientRect().top - view.getBoundingClientRect().top + view.scrollTop;
const indent = depth => 10 + Math.min(depth, 14) * 18 + "px";
function folderLine(t, x, at, paint) {
  const all = x.all.length && x.all.every(r => t.sel.has(r.id));
  return h("div", { class: "tr dir", role: "row", tabindex: at === (t.at || 0) ? 0 : -1, "data-at": at, "aria-rowindex": at + 2, "aria-level": x.depth + 1, "aria-expanded": String(x.open), "aria-selected": String(all), draggable: "true", vars: { top: at * ROW + "px" },
    onclick: e => { t.at = at; if (e.ctrlKey || e.shiftKey) choose(t, at, e.ctrlKey ? "toggle" : "range"); else fold(t, x); },
    onkeydown: e => keys(t, at, x, e), ondragstart: e => drag(e, t, x.all, !x.key && !narrowed(t)) },
    h("div", { class: "nm", title: x.path, role: "gridcell", vars: { "padding-left": indent(x.depth) } }, h("i", { class: "tw", "aria-hidden": "true" }), icon("folder"), h("span", null, x.name)),
    h("div", { class: "in", role: "gridcell" }, files(x.all.length)), h("div", { class: "pk", role: "gridcell" }, h("button", { class: "lk", type: "button", tabindex: "-1", onclick: e => { e.stopPropagation(); choose(t, at, "toggle"); } }, all ? "Clear" : "Select all")));
}
function line(t, r, at, ranked, paint, depth) {
  const cells = ranked ? [h("div", { class: "e", title: r.path }, r.folder), h("div", { class: "d" }, day(r.modified)), h("div", null, r.level ? pips(r.level) : r.why.length < 14 ? r.why : "Yes"), h("div", { class: "w", title: r.why }, r.why)]
    : [t.tree ? null : h("div", { class: "e", title: r.path }, r.folder), h("div", null, day(r.modified)), h("div", { class: "d" }, r.size)];
  return h("div", { class: "tr", role: "row", tabindex: at === (t.at || 0) ? 0 : -1, "data-at": at, "aria-rowindex": at + 2, "aria-level": depth === undefined ? null : depth + 1, "aria-selected": String(t.sel.has(r.id)), draggable: "true", vars: { top: at * ROW + "px" },
    onclick: e => { choose(t, at, e.ctrlKey ? "toggle" : e.shiftKey ? "range" : "one"); },
    ondblclick: () => openFile(t, r),
    onkeydown: e => keys(t, at, r, e),
    ondragstart: e => { if (!t.sel.has(r.id)) { t.sel = new Set([r.id]); t.from = at; paint(true); } drag(e, t, picked(t), false); } },
    t.tree ? null : h("div", { class: "n", role: "gridcell" }, r.n), h("div", { class: "nm", title: r.path + (r.read && r.read !== "content" ? "\n" + (READ[r.read] || READ.other)[1] : ""), role: "gridcell", vars: depth === undefined ? {} : { "padding-left": indent(depth) } }, sheet(r.ext), h("span", null, r.name)), cells.filter(Boolean).map(c => { c.setAttribute("role", "gridcell"); return c; }));
}
function choose(t, at, how) {
  const rows = t.list, x = rows[at], ids = (x.dir ? x.all : [fileOf(x)]).map(r => r.id), id = ids[0];
  if (how === "toggle") { const on = ids.every(i => t.sel.has(i)); for (const i of ids) if (on) t.sel.delete(i); else t.sel.add(i); t.from = at; }
  else if (how === "range") { const a = t.from === undefined ? at : t.from; t.sel = new Set(filesIn(rows.slice(Math.min(a, at), Math.max(a, at) + 1)).map(r => r.id)); }
  else { t.sel = t.sel.size === 1 && t.sel.has(id) ? new Set() : new Set([id]); t.from = at; }
  t.at = at;
  t.paint(true);
  const old = $("picked"); if (old) old.replaceWith(pickBar(t));
  drawRight();
}
function keys(t, at, r, e) {
  const step = { ArrowDown: 1, ArrowUp: -1, PageDown: 12, PageUp: -12, Home: -1e9, End: 1e9 }[e.key];
  if (step !== undefined) {
    e.preventDefault();
    const to = Math.min(t.count - 1, Math.max(0, at + step)), view = $("view"), body = view.querySelector(".body"), y = offset(body, view) + to * ROW;
    if (y < view.scrollTop + 48) view.scrollTop = y - 60; else if (y + ROW > view.scrollTop + view.clientHeight - 60) view.scrollTop = y + ROW - view.clientHeight + 64;
    t.at = to;
    if (e.shiftKey) choose(t, to, "range"); else t.paint(true);
    const el = body.querySelector(`[data-at="${to}"]`); if (el) el.focus({ preventScroll: true });
  } else if (e.key === " ") { e.preventDefault(); choose(t, at, "toggle"); }
  else if (t.tree && (e.key === "ArrowRight" || e.key === "ArrowLeft")) {
    e.preventDefault();
    const open = e.key === "ArrowRight", up = () => { for (let i = at - 1; i >= 0; i--) if (t.list[i].dir && t.list[i].depth < t.list[at].depth) return i; return at; };
    if (r.dir && r.open !== open) fold(t, r, open); else if (open !== !!r.dir || open) { if (open && !r.dir) return; t.at = open ? Math.min(t.count - 1, at + 1) : up(); t.paint(true); } else { t.at = up(); t.paint(true); }
    const el = $("view").querySelector(`[data-at="${t.at || 0}"]`); if (el) el.focus();
  }
  else if (e.key === "Enter") { e.preventDefault(); if (r.dir) fold(t, r); else openFile(t, r); }
  else if (e.key === "Escape" && t.sel.size) { t.sel.clear(); draw(); }
  else if (e.key.toLowerCase() === "a" && e.ctrlKey) { e.preventDefault(); selectAll(t); }
}
function selectAll(t) { t.sel = new Set(shown(t).map(x => x.id)); t.paint(true); $("picked").replaceWith(pickBar(t)); drawRight(); }
function pickBar(t) {
  const sel = picked(t);
  if (!sel.length) return h("div", { id: "picked" });
  return h("div", { id: "picked", class: "pick" }, h("b", null, num(sel.length) + " selected"),
    sel.length === 1 ? [h("button", { class: "bt", type: "button", onclick: () => openFile(t, sel[0]) }, "Open"), h("button", { class: "bt", type: "button", onclick: () => openFile(t, sel[0], true) }, "Show in Explorer")] : null,
    h("button", { class: "bt full", type: "button", onclick: () => attach(t, sel, false) }, "Attach to chat"),
    h("button", { class: "ic", type: "button", "aria-label": "Clear selection", onclick: () => { t.sel.clear(); draw(); } }, icon("x")));
}
const attachButton = t => { const n = shown(t).length; return n ? h("button", { class: "bt", type: "button", onclick: () => attachTab(t) }, icon("plus", 14), n === 1 ? "Attach this file to chat" : "Attach these " + num(n) + " to chat") : null; };
function readingNotes(t) {
  const failed = t.rows.filter(r => r.read === "failed").length;
  return failed && failed === t.rows.length ? h("p", { class: "hint" }, "Search finds " + (failed === 1 ? "this file" : "these files") + " by name only.") : null;  // elsewhere the file's own tip says it
}
const notes = t => [t.incomplete ? h("p", { class: "hint" }, t.incomplete) : null, (t.warnings || []).map(w => h("p", { class: "hint" }, w))];

/* The same head over a search and a list: what was asked for, then a filter that only narrows what is listed below it. */
function heads(t) {
  if (t.edit) return h("div", { class: "edit" }, searchBar(t.title), h("button", { class: "bt", type: "button", onclick: () => { t.edit = false; draw(); } }, "Cancel"));
  return h("div", { class: "rh top" }, h("h1", null, t.title), t.kind === "search" ? h("button", { class: "bt", type: "button", onclick: () => { t.edit = true; draw(); focusSearch(); } }, "Edit search") : null);
}
function narrow(t) {
  const filter = h("input", { "aria-label": "Filter this list by name, extension or path", placeholder: "Filter: name, *.pdf, folder\\…", title: "Looks in the name and path. * and ? work as in Windows.", value: t.filter || "", spellcheck: "false",
    oninput: e => { t.filter = e.target.value; again(t); } });
  return h("div", { class: "rh" }, h("div", { class: "by", role: "group", "aria-label": "Filter this list" }, h("label", { class: "fl" }, icon("find", 14), filter), h("span", { id: "only" }, onlyButtons(t))),
    h("span", { id: "count" }, counted(t)));
}
function again(t) {
  t.at = 0;
  relist(t);
  $("only").replaceChildren(...onlyButtons(t).filter(Boolean));
  $("count").replaceChildren(...counted(t).filter(Boolean));
  drawContext();
}
const counted = t => [narrowed(t) ? h("span", { class: "soft", role: "status" }, num(shown(t).length) + " of " + files(matched(t).length)) : null, attachButton(t)];
/* A button only where the files differ in it; its menu has only what would leave files, with how many. */
function onlyButtons(t) {
  const set = (by, value) => {
    const now = S.tabs.find(x => x.id === t.id) || t;  // the list may have been read anew while the menu was open
    now.only = { ...(now.only || {}) };
    if (value === null) delete now.only[by]; else now.only[by] = value;
    now.at = 0;
    draw();
    const b = $("view").querySelector(`[data-only="${by}"]`);
    if (b) b.focus({ preventScroll: true });
  };
  const made = Object.entries(ONLY).map(([by, { name, ways, test }]) => {
    const now = (t.only || {})[by], rows = through(t, by), all = ways(matched(t)).map(([value, label]) => [value, label, rows.filter(test(value)).length]);
    if (now === undefined && (!all.some(([, , n]) => n && n < rows.length))) return null;
    const said = now === undefined ? "" : (all.find(([value]) => value === now) || [now, now])[1];
    const open = e => { const at = e.currentTarget; menuAt({ preventDefault() {}, stopPropagation() {}, currentTarget: at }, name, [[["Any"], now === undefined ? null : () => set(by, null)],
      ...all.filter(([value, , n]) => n || value === now).map(([value, label, n]) => [[value === now ? icon("task", 13) : null, h("span", null, label), h("small", null, num(n))], () => set(by, value)])], () => at.isConnected && at.focus()); };
    return h("button", { class: "bt pickby" + (now === undefined ? "" : " chosen"), type: "button", "data-only": by, "aria-haspopup": "menu", "aria-label": "Filter by " + name.toLowerCase() + (said ? ": " + said : ""), onclick: open }, said || name, h("i", { class: "down", "aria-hidden": "true" }));
  });
  return [...made, Object.keys(t.only || {}).length ? h("button", { class: "lk", type: "button", onclick: () => { t.only = {}; draw(); } }, "Clear") : null];
}
/* What the words limited the search to. The cross searches again without that one. */
function chips(t) {
  return !t.chips || !t.chips.length ? null : h("div", { class: "limits", role: "group", "aria-label": "This search is limited to" }, h("span", { class: "soft" }, "Limited to"),
    t.chips.map((c, at) => h("span", { class: "limit", title: "From your words: “" + c.said + "”" }, c.text, c.rest ? h("button", { type: "button", title: "Search without this", "aria-label": "Search without " + c.text, disabled: S.busy > 0, onclick: () => showInto(null, call("drop", { view_id: t.id, chip: at })) }, icon("x", 12)) : null)));
}
const nearby = (t, rows) => rows.map(r => h("button", { class: "it", type: "button", title: r.path, onclick: () => openFile(t, r, true) }, sheet(r.ext), h("span", null, r.name), h("small", null, r.folder)));
function searchView(t) {
  if (t.questions && t.questions.length) return questionView(t);
  const more = t.rows.length - t.matches;
  const everywhere = h("button", { class: "bt", type: "button", onclick: () => find(t.title, true) }, "Search all workspaces");
  const wider = t.broader ? h("button", { class: "bt", type: "button", onclick: () => showInto(null, call("broader", { view_id: t.id })) }, "Search more widely") : null;
  if (!t.matches || !t.confident && !t.weak && !t.matches) return [searchBar(t.title), h("div", { class: "emp" }, h("h1", null, t.nothing || "No confident match"),
    t.nothing ? null : h("p", null, "Nothing in " + (active() ? active().name : "this workspace") + " matches. " + (/\s/.test(t.title.trim()) ? "Try fewer words." : "Try another word.")), notes(t),
    h("div", { class: "row" }, wider, S.overview.workspaces.length > 1 ? everywhere : null),
    more > 0 ? h("div", { class: "near" }, h("h3", null, "Closest files, probably unrelated"), nearby(t, t.rows.slice(0, 5))) : null)];
  const best = t.rows[0];
  return [heads(t), h("p", { class: "soft" }, (t.matches === 1 ? "1 match" : num(t.matches) + " matches") + (t.weak && more ? ", then " + num(more) + " weaker" : "")),
    chips(t), notes(t),
    t.elsewhere && t.elsewhere.length ? h("p", { class: "hint" }, "Also in other workspaces: " + t.elsewhere.map(([n, c]) => n + " (" + c + ")").join(", ") + ". ", h("button", { class: "lk", type: "button", onclick: () => find(t.title, true) }, "Search all")) : null,
    t.passage && !narrowed(t) ? h("div", { class: "best" }, h("div", { class: "nm" }, sheet(best.ext), h("b", { title: best.path }, best.name), h("span", { class: "soft" }, best.folder)),
      h("div", { class: "row" }, h("button", { class: "bt", type: "button", onclick: () => openFile(t, best) }, "Open"), h("button", { class: "bt", type: "button", onclick: () => openFile(t, best, true) }, "Show in Explorer")),
      h("blockquote", null, "“" + t.passage + "”")) : null,
    narrow(t), h("div", { id: "table" }, table(t)),
    more > 0 && !t.weak && !narrowed(t) ? h("div", { class: "near" }, h("h3", null, "Weaker matches"), nearby(t, t.rows.slice(t.matches, t.matches + 10)),
      more > 10 ? h("button", { class: "lk", type: "button", onclick: () => { t.weak = true; draw(); } }, "Show all " + num(more)) : null) : null,
    wider ? h("div", { class: "row", vars: { "margin-top": "16px" } }, wider) : null,
    pickBar(t)];
}
function questionView(t) {
  const chosen = t.questions.map(() => 0);
  const reply = () => showInto(null, call("answer", { view_id: t.id, numbers: chosen }));
  return [searchBar(t.title), h("div", { class: "form" }, h("h1", { class: "q" }, "One detail before I search"), t.questions.map((q, i) => h("div", null, h("p", null, q.text),
    h("div", { class: "row", vars: { "margin-top": "10px" } }, q.options.map((o, n) => h("button", { class: "bt", type: "button", onclick: e => { chosen[i] = n + 1; for (const b of e.target.parentNode.children) b.classList.toggle("full", b === e.target); if (chosen.every(Boolean)) reply(); } }, o)),
      q.options.length ? null : h("p", { class: "soft" }, "Reword the search above, or search without that part.")))))];
}
function listView(t) {
  if (t.questions && t.questions.length) return questionView(t);
  const n = t.rows.length;
  return [heads(t), h("p", { class: "soft" }, files(n) + (t.theme ? " with similar text" : t.unfinished ? ". " + t.checked : "")), chips(t), notes(t), readingNotes(t),
    n ? [narrow(t), h("div", { id: "table" }, table(t)), pickBar(t)] : null];
}
function loadView(t) {
  const cols = t.folder ? ["Name", "Modified", "Size"] : t.list ? ["#", "Name", "Folder", "Modified", "Size"] : ["#", "Name", "Folder", "Modified", "Match", "Why"], names = [42, 31, 54, 38, 47, 29, 44, 35];
  const cell = (c, i) => c === "Name" ? h("div", { class: "nm", vars: { "padding-left": t.folder ? indent(1) : null } }, bone("16px"), bone(names[i] + "%")) : h("div", { class: { Folder: "e", Modified: t.list ? "" : "d", Size: "d", Why: "w", "#": "n" }[c] || "" }, bone(c === "#" ? "12px" : "64%"));
  return [h("div", { class: "rh top" }, h("h1", null, t.title), t.list ? null : h("button", { class: "bt", type: "button", disabled: true }, "Edit search")),
    h("p", { class: "soft", role: "status" }, t.list ? "Opening the list…" : "Looking through " + (active() ? files(active().files) : "your files") + "…"),
    t.list ? null : h("div", { class: "best", "aria-hidden": "true" }, h("div", { class: "nm" }, bone("16px"), bone("34%")), h("div", { class: "row" }, h("button", { class: "bt", type: "button", disabled: true }, "Open"), h("button", { class: "bt", type: "button", disabled: true }, "Show in Explorer")), h("blockquote", { vars: { height: "24px" } }, bone("72%"))),
    h("div", { class: "rh", "aria-hidden": "true" }, h("div", { class: "by" }, h("div", { class: "fl" }, icon("find", 14), h("span", { vars: { width: "170px" } })))),
    h("div", { id: "table", "aria-hidden": "true" }, h("div", { class: t.folder ? "tree" : t.list ? "plain" : "ranked" }, h("div", { class: "tr th" }, cols.map(c => h("div", { class: { Folder: "e", Modified: t.list ? "" : "d", Size: "d", Why: "w", "#": "n" }[c] || "" }, c))),
      t.folder ? h("div", { class: "tr dir", "aria-expanded": "true" }, h("div", { class: "nm", vars: { "padding-left": indent(0) } }, h("i", { class: "tw" }), icon("folder"), h("span", null, t.title))) : null,
      names.map((_, i) => h("div", { class: "tr" }, cols.map(c => cell(c, i))))))];
}

// where a file goes, with its name picked out of the exact path
function place(text, cls) {
  const cut = Math.max(text.lastIndexOf("\\"), text.lastIndexOf("/")) + 1;
  return h("div", { class: "mono " + (cls || "") }, text.slice(0, cut), h("b", null, text.slice(cut)));
}
function operations(t, state) {
  const list = t.wideops ? t.operations : t.operations.slice(0, SOME);
  return h("div", { class: "ops", role: "list" }, list.map(o => h("div", { class: "op" + (state ? " st" : ""), role: "listitem" }, h("div", null, o.verb), place(o.from || o.to, o.from ? "" : "to"), o.from && o.to ? icon("arr", 14) : h("span"), o.from && o.to ? place(o.to, "to") : h("span"),
    state ? h("div", { class: o.ok ? "" : "no" }, o.state, o.detail ? h("div", { class: "hint", vars: { margin: "0" } }, o.detail) : null) : null)),
    list.length < t.operations.length ? h("button", { class: "lk", type: "button", onclick: () => { t.wideops = true; draw(); } }, "Show all " + num(t.operations.length)) : null);
}
const using = t => t.using && t.using.length ? h("div", { class: "scope" }, h("span", null, "Using"), t.using.map(u => h("i", null, u.label + (u.count === 1 ? "" : ", " + files(u.count))))) : null;
/* A change to a set of files, in its one tab: a tick beside every file, those that fit the words already ticked. What is on
   screen is always the plan itself: after a tick Syami works it out anew, and only then the button works again. */
const MANY = 12, SOME = 200;
const upOf = path => path.slice(0, Math.max(path.lastIndexOf("\\"), 0));
const lastOf = path => path.slice(path.lastIndexOf("\\") + 1);
function shortPath(path) {
  const roots = active() ? active().folders : [], low = path.toLowerCase();
  for (const root of roots) {
    const top = root.path.replace(/\\+$/, "");
    if (low === top.toLowerCase()) return lastOf(top) || top;
    if (low.startsWith(top.toLowerCase() + "\\")) return (roots.length > 1 ? lastOf(top) + "\\" : "") + path.slice(top.length + 1);
  }
  return path;
}
const BIN = "Recycle Bin";
const live = t => t.kind === "preview" && !t.failed && !t.ended && (t.approvable || !!t.none);
const undoes = t => t.task === "undo" || t.task === "finish";
/* Every file the plan was ever about, in the order it first had: one that is unticked keeps its place. */
function remember(t) {
  if (t.kind !== "preview" || undoes(t)) return;
  const now = new Map(t.operations.filter(o => o.from && o.to).map(o => [o.from, o])), out = new Set([...(t.without || []), ...(t.stuck || [])]), was = t.steps || new Map();
  t.steps = new Map([...[...was].filter(([from]) => now.has(from) || out.has(from)).map(([from, o]) => [from, now.get(from) || o]), ...[...now].filter(([from]) => !was.has(from)),
    ...[...out].filter(from => !was.has(from) && !now.has(from)).map(from => [from, { from, to: "" }])]);
}
const outOf = t => t.out || new Set(t.without || []);
const tickedOf = t => [...t.steps.keys()].filter(from => !outOf(t).has(from));
function tickFiles(t, paths, on) {
  const out = new Set(outOf(t));
  for (const path of paths) if (on) out.delete(path); else out.add(path);
  t.out = out;
  draw();
  clearTimeout(S.ticking);
  S.ticking = setTimeout(() => retick(t.id), 300);
}
async function retick(id) {
  const find_ = () => S.tabs.find(t => t.id === id), t = find_();
  if (!t || !t.out || t.asking) return t && t.asking;
  const sent = t.out;
  t.asking = call("leave_out", { view_id: id, token: t.token, paths: [...sent] }).then(view => {
    const now = find_();
    if (!now) return;
    const more = now.out !== sent;
    now.asking = null;
    if (!more) now.out = null;
    const top = $("view").scrollTop;
    put(view);
    draw();
    $("view").scrollTop = top;
    return more ? retick(id) : null;  // ticked again meanwhile
  }, error => { const now = find_(); if (now) { now.asking = now.out = null; draw(); } toast(error.message); });
  return t.asking;
}
/* The plan's files by what they are ("Clearly about physics"), or else by the folder they go to, or come from on their way to the
   Recycle Bin. */
function sections(t) {
  const all = [...t.steps.values()], bin = t.task === "recycle";
  if (t.parts && t.parts.length) return t.parts.map(p => ({ key: p.label, name: p.label, more: p.more, rows: p.paths.map(path => t.steps.get(path)).filter(Boolean) })).filter(s => s.rows.length);
  const fresh = new Set(t.operations.filter(o => !o.from).map(o => o.to.toLowerCase())), groups = new Map();
  for (const o of all) {
    const at = upOf(bin || !o.to || o.to === BIN ? o.from : o.to), key = at.toLowerCase();
    if (!groups.has(key)) groups.set(key, { key, at, name: shortPath(at), note: !bin && fresh.has(key) ? "new folder" : "", rows: [] });
    groups.get(key).rows.push(o);
  }
  const made = [...groups.values()].sort((a, b) => byName.compare(a.at, b.at));
  return made.length > 1 ? made.map(s => ({ ...s, folds: all.length > MANY })) : [{ key: "", rows: all }];
}
function tickBox(t, label, paths, props) {
  const out = outOf(t), on = paths.filter(p => !out.has(p)).length;
  const box = h("input", { type: "checkbox", "aria-label": label, checked: on === paths.length, disabled: !live(t) || !!t.working, onchange: e => tickFiles(t, paths, e.target.checked), ...props });
  box.indeterminate = on > 0 && on < paths.length;
  return box;
}
function tickList(t) {
  const open = t.unfolded || (t.unfolded = new Set()), wide = t.wide || (t.wide = new Set()), homes = new Set([...t.steps.keys()].map(p => upOf(p).toLowerCase())), out = outOf(t);
  return h("div", { class: "ticks" }, sections(t).map(s => {
    const shut_ = (s.folds || s.more) && !open.has(s.key), rows = wide.has(s.key) ? s.rows : s.rows.slice(0, SOME), on = s.rows.filter(o => !out.has(o.from)).length;
    const turn_ = () => { if (open.has(s.key)) open.delete(s.key); else open.add(s.key); draw(); };
    return h("section", null, s.name ? h("div", { class: "th" }, tickBox(t, "All of " + s.name, s.rows.map(o => o.from)),
      s.folds || s.more ? h("button", { type: "button", "aria-expanded": String(!shut_), title: s.at || null, onclick: turn_ }, h("i", { class: "tw", "aria-hidden": "true" }), h("b", null, s.name)) : h("b", { title: s.at || null }, s.name),
      h("small", null, (s.note ? s.note + ", " : "") + (on === s.rows.length ? files(on) : num(on) + " of " + files(s.rows.length)))) : null,
      shut_ ? null : h("ul", null, rows.map(o => { const name = lastOf(o.from), home = shortPath(upOf(o.from)), renamed = o.to && o.to !== BIN && lastOf(o.to) !== name && !out.has(o.from);
        return h("li", { class: out.has(o.from) ? "" : "on" }, h("label", { title: o.from + (o.to && o.to !== BIN && !out.has(o.from) ? "\n→ " + o.to : "") }, tickBox(t, name + ", in " + home, [o.from]), o.folder ? h("div", { class: "nm" }, icon("folder"), h("span", null, name)) : fileName(name)),
          h("span", { class: "soft" }, renamed ? "→ " + lastOf(o.to) : homes.size > 1 || t.parts && t.parts.length ? home : "")); }),
        s.rows.length > rows.length ? h("li", null, h("button", { class: "lk", type: "button", onclick: () => { wide.add(s.key); draw(); } }, "Show all " + num(s.rows.length))) : null));
  }));
}
/* Identical files side by side, before and after: every copy with its folder, which stays and which goes. One always stays. */
function pairs(t) {
  const out = outOf(t), can = live(t) && !undoes(t), after = t.kind === "report", back = after ? t.state !== "done" || !t.undoable : undoes(t);
  const gone = t.stays || (t.stays = out);  // a finished change has no plan any more: what stayed is remembered
  const stay = can ? out : gone;
  if (can) t.stays = out;
  return [t.same.slice(0, t.sets || 50).map(g => {
    const left = g.files.filter(f => stay.has(f.path)).length, all = t.open && t.open.has(g.files[0].id), cut = all || g.files.length <= 8 ? g.files : g.files.slice(0, 6);
    return h("section", { class: "same" }, h("h3", null, h("b", { title: g.files[0].name }, g.files[0].name), h("span", { class: "soft" }, g.files.length + " identical copies, " + g.size + " each. " + (back ? "All are there" : left + (left === 1 ? " stays" : " stay")))),
      cut.map(f => { const stays = stay.has(f.path), last = stays && left === 1;
        return h("div", { class: "one" + (stays || back ? " kept" : "") }, h("label", { title: can && last ? "One copy always stays" : f.path }, can ? h("input", { type: "checkbox", "aria-label": "Move to the Recycle Bin: " + f.name + ", in " + f.folder, checked: !stays, disabled: last || !!t.working, onchange: e => tickFiles(t, [f.path], !!e.target.checked) }) : null,
          h("span", { class: "nm" }, h("b", null, f.name), h("small", null, f.folder))), h("span", { class: "soft" }, day(f.modified)),
          h("em", { class: stays || back ? "ok" : after ? "" : "no" }, back && !stays ? after ? "Back in its place" : "Comes back" : stays ? "Stays" : after ? "In the Recycle Bin" : "Goes to the Recycle Bin"),
          stays || back && after || can ? h("button", { class: "lk", type: "button", onclick: () => openFile(t, { n: f.id }, true) }, "Show in Explorer") : h("span")); }),
      cut.length < g.files.length ? h("button", { class: "lk", type: "button", onclick: () => { t.open = (t.open || new Set()).add(g.files[0].id); draw(); } }, "Show " + num(g.files.length - cut.length) + " more") : null); }),
    t.same.length > (t.sets || 50) ? h("button", { class: "bt", type: "button", onclick: () => { t.sets = (t.sets || 50) + 100; draw(); } }, "Show more sets (" + num(t.same.length - (t.sets || 50)) + ")") : null];
}
/* The words on the button say exactly what a click does. */
function doing(t, n) {
  if (undoes(t)) return t.task === "undo" ? "Yes, undo" : "Yes, finish";
  const what = t.operations.some(o => o.folder && o.to) ? n === 1 ? "1 item" : num(n) + " items" : files(n);
  return t.task === "recycle" ? "Move " + what + " to the Recycle Bin" : t.task === "sort" ? "Sort " + what : t.task === "batch_rename" ? "Rename " + what : (t.task === "copy" ? "Copy " : "Move ") + what;
}
const yesNo = (t, label, n) => [h("button", { class: "go" + (t.task === "recycle" ? " bad" : ""), type: "button", disabled: !t.approvable || !!t.working || !!t.out || !n || S.busy > 0, onmousedown: e => e.preventDefault(), onclick: () => yes(t) }, t.working ? h("span", { class: "share" }, "Working…" + (t.far ? " " + t.far : "")) : label),
  h("button", { class: "bt", type: "button", disabled: !!t.working || !!t.out || S.busy > 0, onclick: () => decide(t, false) }, "Cancel")];
/* Where the files go. The name of a folder the plan would make can be changed right there; Enter or leaving the field takes it. */
function goesTo(t) {
  if (!t.to || !live(t)) return null;
  const off = !!t.working || S.busy > 0 || !!t.out, browse = h("button", { class: "bt", type: "button", disabled: off, onclick: () => guard(call("pick_folder").then(f => f && call("send_to", { view_id: t.id, token: t.token, folder: f.path }).then(view => { put(view).named = null; draw(); }))) }, "Browse…");
  const name = h("input", { type: "text", "aria-label": "Name of the new folder", maxlength: 120, spellcheck: "false", autocomplete: "off", disabled: off, value: t.named == null ? t.to.name : t.named, oninput: e => { t.named = e.target.value; }, onchange: () => guard(rename(t)),
    onkeydown: e => { if (e.key === "Enter") { e.preventDefault(); guard(rename(t)); } else if (e.key === "Escape") { t.named = null; e.target.value = t.to.name; } } });
  return h("div", { class: "to-row" }, h("span", { class: "soft" }, "To"), t.to.new ? h("label", { class: "name" }, icon("folder"), name, h("small", null, "new folder")) : h("span", { class: "name there", title: t.to.path }, icon("folder"), h("b", null, t.to.name)),
    h("span", { class: "soft at", title: t.to.path }, "in " + shortPath(upOf(t.to.path))), browse);
}
/* The plan with the name in the field. One request at a time, like the ticks, because each answer gives the plan a new token. */
async function rename(t) {
  if (t.asking) await t.asking;
  const now = S.tabs.find(x => x.id === t.id), name = now && now.named != null ? now.named.trim() : null;
  if (!now || name === null || name === now.to.name) { if (now) now.named = null; return now; }
  now.asking = call("name_folder", { view_id: now.id, token: now.token, name });
  try {
    const view = await now.asking, made = put(view);
    made.asking = made.named = null;
    if (made.out) retick(made.id);
    return made;
  } catch (error) { const old = S.tabs.find(x => x.id === t.id); if (old) old.asking = null; throw error; } finally { draw(); }
}
/* A name still being typed goes into the plan first. When that changes more than the name, the plan is shown again and waits. */
function yes(t) {
  if (t.named == null || t.named.trim() === t.to.name) return decide(t, true);
  return guard(rename(t).then(now => {
    if (now && now.approvable && now.to.new && now.warnings.length <= t.warnings.length) return decide(now, true);
    toast(now && !now.to.new ? "A folder with that name is already there. The files would go into it." : "Look at the plan again. Nothing has changed yet.");
  }));
}
const madeBy = t => t.operations.filter(o => !o.from && o.to).map(o => shortPath(o.to));
/* What limits a plan or has to be known before the yes; the same in the tab and on a card. */
function cautions(t) {
  return [t.stale ? h("p", { class: "no" }, "Not done: " + t.stale + ". This is the new plan.") : null,
    t.warnings.map(w => h("p", null, "Note: " + w.text + (w.path ? "  " + w.path : ""))), t.blocking.map(w => h("p", { class: "no" }, "Can't do: " + w.text + (w.path ? "  " + w.path : "")))];
}
function leftOutNote(t) {
  const stuck = t.stuck || [];
  return stuck.length && t.steps.size > stuck.length ? h("p", { class: "hint" }, h("button", { class: "lk", type: "button", disabled: S.busy > 0 || !!t.out, onclick: () => tickFiles(t, stuck, false) }, "Untick what can’t be done (" + num(stuck.length) + ")")) : null;
}
/* The files left out because they belong to a program, by that program's folder: to look at, not to change. */
function leftIn(t) {
  if (!t.left_in || !t.left_in.length) return null;
  const open = t.shown_in || (t.shown_in = new Set());
  return h("div", { class: "ops left", role: "list" }, t.left_in.map(g => {
    const on = open.has(g.folder);
    return h("div", { class: "grp", role: "listitem" }, h("div", { class: "gh" },
      h("button", { type: "button", "aria-expanded": String(on), title: g.folder, onclick: () => { if (on) open.delete(g.folder); else open.add(g.folder); draw(); } }, h("i", { class: "tw", "aria-hidden": "true" }), icon("folder"), h("span", null, shortPath(g.folder)), h("small", null, "left out")),
      h("span", { class: "soft" }, files(g.count)), h("span")),
      on ? h("ul", null, g.files.map(path => h("li", null, fileName(lastOf(path)), h("span", { class: "soft", title: path }, "in " + shortPath(upOf(path))), h("span"))),
        g.count > g.files.length ? h("li", null, h("span", { class: "soft" }, "and " + num(g.count - g.files.length) + " more")) : null) : null);
  }));
}
function previewView(t) {
  if (t.plan) return planReview(t);
  const back = undoes(t), n = back ? t.operations.length : tickedOf(t).length, all = back ? n : t.steps.size, going = t.operations.filter(o => o.from && !o.to);
  const lead = t.failed ? "This did not finish. History shows what was changed." : t.ended || (!back && t.same ? "Nothing has changed yet. Tick the copies that can go. One of each always stays." : "Nothing has changed yet.");
  return [h("h1", { class: "q" }, t.title), h("p", { class: "soft", vars: { "margin-top": "6px" } }, lead),
    back ? null : goesTo(t),
    live(t) ? h("div", { class: "acts row" }, yesNo(t, doing(t, n), n)) : null,
    using(t), readAs(t, "hint"), t.default_note ? h("p", { class: "hint" }, t.default_note) : null,
    t.programs ? h("p", { class: "hint" }, t.programs + " ", live(t) ? h("button", { class: "lk", type: "button", disabled: S.busy > 0, onclick: () => send(t.with_programs) }, "Include them") : null) : null, leftIn(t),
    h("div", { class: "note" }, cautions(t), going.map(o => h("p", null, "Also removed, once it is empty: " + shortPath(o.from)))), back ? null : leftOutNote(t),
    back || t.same || all < 2 ? null : h("div", { class: "selall" }, h("label", null, tickBox(t, "Select all", [...t.steps.keys()]), h("b", null, "Select all")), h("span", { class: "soft" }, num(n) + " of " + num(all) + " selected")),
    t.same ? pairs(t) : back ? operations(t) : tickList(t),
    n ? h("div", { class: "note" }, h("p", null, t.size + "." + (t.undo_note && t.approvable && !back ? " " + t.undo_note : ""))) : null];
}
/* "Done: Rename and move 4 files" as "Renamed and moved 4 files". */
const DID = { move: "moved", copy: "copied", rename: "renamed", sort: "sorted", create: "created" };
const didWhat = title => title.replace(/^Done: (\w+(?:(?:, | and )(?:move|copy|rename|sort)\b)*)/, (all, verbs) => { const said = verbs.replace(/\w+/g, w => w === "and" ? w : DID[w.toLowerCase()] || "?"); return said.includes("?") ? all : said[0].toUpperCase() + said.slice(1); });
const showButton = t => h("button", { class: "bt", type: "button", onclick: () => guard(call("show_change", { view_id: t.id }).then(d => toast("Showing in File Explorer: " + d.opened))) }, "Show in Explorer");
function reportView(t) {
  const done = t.done === t.operations.length, title = done && t.undoable ? didWhat(t.title) : t.title;
  if (t.plan && done && t.undoable) return planReport(t);
  return [h("div", { class: "said" }, done ? h("i", { "aria-hidden": "true" }, icon("task", 14)) : null, h("h1", { class: "q" }, title)), h("p", { class: "soft", vars: { "margin-top": "6px" } }, done ? t.undoable ? t.same ? "One copy of each file is still there. " + t.undo_note : t.undo_note : "Everything is back where it was." : num(t.done) + " of " + num(t.operations.length) + " steps were done."),
    h("div", { class: "row", vars: { margin: "16px 0" } }, reportButtons(t), done && t.undoable && t.operations.some(o => o.from && o.to && o.to !== BIN && o.ok) ? showButton(t) : null), t.both_exist ? h("p", { class: "note" }, "An item exists in both places. Finish recycles the original after checking the copy; Undo recycles the copy.") : null,
    using(t), t.same && t.ok ? pairs(t) : operations(t, true)];
}
/* How Syami understood the instruction. When it was a kind of file, only that: the title has the rest. */
const readAs = (t, look) => { const all = /every match for (.+)$/.exec(t.read_as || ""); return !t.read_as ? null : h("p", look ? { class: look } : null, all ? "All matches for " + all[1].replace(/\bin:"([^"]*)"/g, "in $1") : "Read as: " + t.read_as); };
const undoButton = job => h("button", { class: "bt full un", type: "button", disabled: S.busy > 0, onclick: job }, icon("hist"), "Undo");
const reportButtons = t => [t.undoable ? undoButton(() => undo(t.task, false, t.id)) : null, t.both_exist ? h("button", { class: "bt", type: "button", disabled: S.busy > 0, onclick: () => undo(t.task, true, t.id) }, "Finish…") : null];
/* A change in the chat. The newest message about it has the buttons; an older one keeps only its name. */
function card(m) {
  const t = S.tabs.find(x => x.id === m.card), box = (title, ...rest) => h("div", { class: "cd" }, h("b", null, title), rest);
  if (t) m.was = { title: t.title, live: live(t), task: t.kind === "report" && t.undoable ? t.task : null };
  const was = m.was || { title: "" };
  if (S.log.some((x, i) => x.card === m.card && i > S.log.indexOf(m))) return h("div", { class: "cd off" }, h("b", null, was.title));
  if (!t) return h("div", { class: "cd off" }, h("b", null, was.title), was.no ? null : was.live ? h("p", null, "Its tab is closed. Nothing was changed.") : was.task ? h("div", { class: "row" }, undoButton(() => undo(was.task))) : null);
  if (t.group) {
    const on = S.on === t.id, go_ = on ? null : h("button", { class: "lk", type: "button", onclick: () => go(t.id) }, "Go to its tab");
    if (t.kind === "report") return box(t.title, t.same && t.undoable && t.ok ? h("p", null, "One copy of each file is still there.") : null, h("div", { class: "row" }, reportButtons(t), go_));
    return box(t.title, h("p", null, t.ended || (!live(t) ? "It can’t be done as it stands." : [on && !undoes(t) ? "" : on ? "On screen now." : "It waits for your yes.", undoes(t) ? "" : files(tickedOf(t).length) + " ticked."].filter(Boolean).join(" "))), go_ ? h("div", { class: "row" }, go_) : null);
  }
  if (t.kind === "report") return box(t.title, t.ok ? null : t.operations.filter(o => !o.ok).slice(0, 3).map(o => h("p", { class: "no" }, lastOf(o.from || o.to) + ": " + o.state + (o.detail ? ". " + o.detail : ""))), h("div", { class: "row" }, reportButtons(t)));
  const steps = t.operations.filter(o => o.from), news = madeBy(t), shown_ = undoes(t) ? steps.slice(0, 3) : steps;
  return box(t.title, t.ended ? h("p", null, t.ended) : null, readAs(t),
    shown_.map(o => h("div", { class: "step", title: o.from + (o.to ? "\n→ " + o.to : "") }, o.folder ? h("div", { class: "nm" }, icon("folder"), h("span", null, lastOf(o.from))) : fileName(lastOf(o.from === BIN ? o.to : o.from)),
      h("small", null, o.from === BIN ? "back to " + shortPath(upOf(o.to)) : "in " + shortPath(upOf(o.from))), o.to && o.to !== BIN && o.from !== BIN ? h("small", { class: "to" }, "→ " + (upOf(o.to).toLowerCase() === upOf(o.from).toLowerCase() ? lastOf(o.to) : shortPath(o.to))) : null)),
    steps.length > shown_.length ? h("p", null, "and " + num(steps.length - shown_.length) + " more") : null,
    news.length ? h("p", null, (news.length === 1 ? "New folder: " : "New folders: ") + news.slice(0, 3).join(", ") + (news.length > 3 ? " and " + num(news.length - 3) + " more" : "")) : null, cautions(t),
    undoes(t) ? null : goesTo(t), live(t) ? h("div", { class: "row" }, yesNo(t, single(t, steps.length), 1)) : null);
}
const single = (t, n) => undoes(t) ? doing(t) : ({ move: "Move", copy: "Copy", rename: "Rename", batch_rename: "Rename", create_folder: "Create", recycle: "Move to the Recycle Bin" }[t.task] || "Yes") + (n > 1 && t.task !== "recycle" ? " " + (t.operations.some(o => o.folder) ? num(n) + " items" : files(n)) : "");
const clearHistory = () => confirmBox("Clear the history?", "The changes in this list can’t be undone after this. Your files stay as they are.", "Keep it", "Clear history",
  () => call("clear_history").then(x => { S.history = x; draw(); toast(x.length ? "Cleared, except what still needs your choice." : "The history is empty."); }), true);
function historyView() {
  const top = [h("div", { class: "hd2" }, h("h1", null, "History"), S.history && S.history.length ? h("button", { class: "bt", type: "button", onclick: clearHistory }, "Clear history…") : null), h("p", { class: "hint" }, "The last 30 days")];
  if (!S.history) { guard(call("history").then(x => { S.history = x; if (S.on === "history") draw(); })); return [...top, h("div", { class: "set" }, coming(4))]; }
  return [...top,
    S.history.length ? h("div", { class: "set" }, S.history.map(e => h("div", null, h("div", null, h("b", null, e.text), h("p", { class: "soft" }, new Date(e.at * 1000).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) + (e.done < e.total ? ", " + num(e.done) + " of " + num(e.total) + " done" : ""))),
      e.state === "Done" ? null : h("span", { class: "soft" }, e.state),
      e.finish ? h("button", { class: "bt", type: "button", onclick: () => undo(e.task, true) }, "Finish…") : null, e.undo ? h("button", { class: "bt", type: "button", onclick: () => undo(e.task) }, "Undo…") : null))) : h("p", { vars: { "margin-top": "18px" } }, "Nothing yet. Changes you approve are listed here.")];
}
const segment = (options, now, pick) => h("div", { class: "seg" }, options.map(([v, label]) => h("button", { type: "button", "aria-pressed": String(v === now), onclick: () => pick(v) }, label)));
/* What is left out, with the window for folders and files and a field for patterns. `id`: of one workspace, else of every one. */
function leftOut(title, hint, id, roots, rules) {
  const pattern = h("input", { type: "text", "aria-label": "Pattern to leave out", placeholder: "A pattern such as *.tmp, or a full path", spellcheck: "false" });
  const changed = r => { S.rules = r.rules; if (S.draft) S.draft.everywhere = null; for (const t of S.tabs) if (t.kind === "workspace") t.data = null; reload(); draw(); };
  const leave = patterns => guard(call("exclude", { patterns, here: id !== null, workspace_id: id }).then(changed));
  const pick = kind => () => guard(call("pick_left_out", { kind, paths: roots }).then(out => out && leave(out)));
  return h("div", { class: "sec", id: id === null ? null : "out" }, h("h2", null, title, info(hint)),
    h("div", { class: "set" }, rules.map(r => h("div", null, h("span", { class: "mono" }, r.text), h("button", { class: "bt", type: "button", onclick: () => guard(call("include_again", { rule_id: r.id }).then(changed)) }, "Include again"))),
      roots.length ? h("div", null, h("span", { class: "soft" }, rules.length ? "" : "Nothing is left out."), h("span", { class: "row" }, h("button", { class: "bt", type: "button", onclick: pick("folder") }, "Leave out folders…"), h("button", { class: "bt", type: "button", onclick: pick("file") }, "Leave out files…"))) : null,
      h("div", null, h("form", { class: "form inline", onsubmit: e => { e.preventDefault(); if (pattern.value.trim()) leave([pattern.value.trim()]); } }, h("label", { class: "fl" }, pattern), h("button", { class: "bt" }, "Leave out")))));
}
/* One workspace's own page: `at` is where to start ("name", "out"). */
function workspacePage(w, at) {
  const id = "ws" + w.id, old = S.tabs.find(t => t.id === id);
  if (old) old.data = null; else S.tabs.push({ id, kind: "workspace", ws: w.id, title: w.name + ", settings" });
  S.tabs.find(t => t.id === id).at_ = at;
  go(id);
}
function workspaceView(t) {
  const w = S.overview.workspaces.find(x => x.id === t.ws);
  if (!w) return [h("h1", null, "This workspace was removed")];
  t.title = w.name + ", settings";
  if (!t.data) { if (!t.asked) { t.asked = true; guard(call("workspace", { workspace_id: t.ws }).then(d => { t.data = t.last = d; }).finally(() => { t.asked = false; if (S.on === t.id && t.data) draw(); })); } if (!t.last) return [h("h1", null, w.name), h("p", { class: "soft", vars: { "margin-top": "6px" } }, files(w.files) + "."), h("div", { class: "sec" }, h("h2", null, "Status"), h("div", { class: "cards" }, h("section", { class: "card wide", vars: { height: "190px" } }, coming(1)))), h("div", { class: "sec" }, h("h2", null, "Name"), h("div", { class: "set" }, coming(1)))]; }
  const d = t.data || t.last, ticks = t.ticks = new Set([...(t.ticks || [])].filter(p => d.folders.some(f => f.path === p)));
  const name = h("input", { type: "text", id: "wsname", "aria-label": "Workspace name", value: w.name, maxlength: 40, spellcheck: "false" });
  const stop = () => { const paths = [...ticks]; confirmBox("Stop looking after " + (paths.length === 1 ? "this folder?" : num(paths.length) + " folders?"), paths.join("\n") + "\n\nSearch in " + w.name + " no longer finds these files. They stay on your disk.",
    "Keep", "Stop looking after", () => call("remove_folders", { paths, workspace_id: t.ws }).then(o => { ticks.clear(); newer(o); said("Done. The files were not touched.", o); }), true); };
  if (t.at_ && t.data) { const at = t.at_; t.at_ = null; setTimeout(() => { const el = at === "name" ? $("wsname") : $("out"); if (!el) return; if (at === "name") { el.focus(); el.select(); } else { el.scrollIntoView({ block: "start" }); const b = el.querySelector("button"); if (b) b.focus({ preventScroll: true }); } }); }
  return [h("h1", null, w.name), h("p", { class: "soft", vars: { "margin-top": "6px" } }, files(w.files) + (w.active ? "" : ". "), w.active ? null : h("button", { class: "lk", type: "button", onclick: () => enter(w) }, "Open it")),
    h("div", { class: "sec" }, h("h2", null, "Status"), h("div", { class: "cards" }, indexCard(d.status))),
    h("div", { class: "sec" }, h("h2", null, "Name"), h("div", { class: "set" },
      h("div", null, h("form", { class: "form inline", onsubmit: e => { e.preventDefault(); guard(call("rename_workspace", { name: name.value, workspace_id: t.ws }).then(o => { newer(o); toast("Renamed."); })); } }, h("label", { class: "fl" }, name), h("button", { class: "bt" }, "Rename"))))),
    h("div", { class: "sec" }, h("h2", null, "Folders"), h("div", { class: "set" }, d.folders.map(f => h("div", null, h("label", { class: "pickone" }, h("input", { type: "checkbox", checked: ticks.has(f.path), onchange: e => { if (e.target.checked) ticks.add(f.path); else ticks.delete(f.path); draw(); } }), h("span", { class: "mono" }, f.path)))),
      h("div", null, h("span", { class: "soft" }, d.folders.length ? "Nothing leaves this computer." : "No folder yet."), h("span", { class: "row" },
        ticks.size ? h("button", { class: "bt risk", type: "button", onclick: stop }, "Stop looking after " + (ticks.size === 1 ? "it…" : "these " + num(ticks.size) + "…")) : null, h("button", { class: "bt", type: "button", onclick: () => addFolders(t.ws) }, icon("plus", 14), "Add folders"))))),
    leftOut("Left out of " + w.name, "Only in this workspace. The files stay on your disk.", t.ws, d.folders.map(f => f.path), d.rules),
    h("div", { class: "sec" }, h("h2", null, "Remove"), h("div", { class: "set" }, h("div", null, h("span", { class: "soft" }, "Your files stay on your disk."), h("button", { class: "bt risk", type: "button", onclick: () => removeWorkspace(t.ws) }, "Remove workspace…"))))];
}
const coming = n => Array.from({ length: n }, (_, i) => h("div", { "aria-hidden": "true", vars: { "min-height": i ? "47px" : "49px" } }, bone([30, 22, 38][i % 3] + "%"), bone("120px")));
/* The quick search: when its shortcut key works. Which keys it has is under Keyboard, with all the others. */
const setQuick = changes => guard(call("quick", changes).then(x => { S.quick = x; }).finally(() => { S.keying = false; if (S.on === "settings") draw(); }));
function quickSettings() {
  const q = S.quick;
  if (!q) { S.quick = {}; guard(call("quick").then(x => { S.quick = x; if (S.on === "settings") draw(); })); }
  if (q && q.can === false) return null;
  if (!q || !q.can) return h("div", { class: "sec" }, h("h2", null, "Search from anywhere"), h("div", { class: "set" }, coming(1)));
  return h("div", { class: "sec" }, h("h2", null, "Search from anywhere", info((q.mode === "off" ? "When it is on, press " : "Press ") + q.keys + " in any program to find and open a file. Change the keys under Keyboard.")), h("div", { class: "set" },
    h("div", null, h("span", null, "Shortcut key works", info("Always: Syami starts with Windows, and its icon stays by the clock (or behind the ^ arrow).")),
      segment([["off", "Off"], ["open", "While Syami is open"], ["always", "Always"]], q.mode, v => setQuick({ mode: v })))));
}
/* "Ctrl K" as two keys; a comma stands between keys that each do it. */
const keycaps = keys => h("span", { class: "caps" }, keys.split(", ").map(one => h("span", null, one.split(" ").map(k => h("kbd", null, k)))));
const keyRows = list => list.map(([keys, does]) => h("div", null, h("span", null, does), keycaps(keys)));
/* While new keys are awaited the old ones rest, so they can be pressed too. */
function keying(on) {
  S.keying = on;
  draw();
  if (on || S.on === "settings") $("view").querySelector(".keys")?.focus({ preventScroll: true });
  guard(call("quick", on ? { waiting: true } : {}).then(x => { S.quick = x; }));
}
function keyboard() {
  const q = S.quick, inside = keyRows([["Ctrl K", "Search"], ["Ctrl J", "Ask Syami"], ["Tab", "Finish a word in the chat: mo becomes move"], ["Ctrl B", "Show or hide the left sidebar"], ["Ctrl W", "Close the tab"], ["Ctrl Tab", "Next tab"], ["← →, Delete", "Move between tabs, close one"], ["Space, Shift ↑ ↓, Ctrl A", "Select files in a list"], ["Enter", "Open the file"]]);
  if (!q || !q.can || q.mode === "off") return h("div", { class: "sec" }, h("h2", null, "Keyboard"), h("div", { class: "set" }, inside));
  const listen = e => {
    if (e.key === "Tab" && !e.ctrlKey && !e.altKey) return;
    e.preventDefault();
    e.stopPropagation();
    if (e.key === "Escape") return keying(false);
    const key = /^Key[A-Z]$|^Digit\d$/.test(e.code) ? e.code.at(-1) : e.code === "Space" ? "Space" : /^F([1-9]|1[0-2])$/.test(e.code) ? e.code : null;
    if (key) setQuick({ keys: [e.ctrlKey && "Ctrl", e.altKey && "Alt", e.shiftKey && "Shift", e.metaKey && "Win", key].filter(Boolean).join("+") });
  };
  return h("div", { class: "sec" }, h("h2", null, "Keyboard"),
    h("h3", null, "Search from anywhere"), h("div", { class: "set" },
      h("div", null, h("span", null, "Open or close it", q.works ? null : h("small", { class: "no" }, "Another program uses these keys. Choose others.")),
        h("button", { class: "keys", type: "button", title: "Change these keys", "aria-label": "Shortcut key: " + q.keys + ". Change it", onclick: () => { if (!S.keying) keying(true); }, onkeydown: S.keying ? listen : null, onblur: () => setTimeout(() => { if (S.keying && !(document.hasFocus() && document.activeElement?.closest(".keys"))) keying(false); }) },  // drawn anew, the button loses the focus and gets it back
          S.keying ? h("span", { class: "now" }, "Press the new keys…") : [keycaps(q.keys.replaceAll("+", " ")), icon("pen", 15)]),
        S.keying ? h("button", { class: "bt", type: "button", onpointerdown: e => e.preventDefault(), onclick: () => keying(false) }, "Cancel") : null),
      keyRows([["Enter", "Open the file"], ["Ctrl Enter", "Show it in File Explorer"], ["Tab", "Choose another workspace"], ["Esc", "Close it"]])),
    h("h3", null, "In Syami"), h("div", { class: "set" }, inside));
}
function settingsView() {
  if (!S.rules && !S.rulesAsked) { S.rulesAsked = true; guard(call("update", { do: "show" }).then(x => { S.up = x; if (S.on === "settings") draw(); })); guard(call("language").then(x => { S.language = x; if (S.on === "settings") draw(); })); guard(call("exclusions").then(r => { S.rules = r.rules; return call("about"); }).then(x => { S.about = x; if (S.on === "settings") draw(); })); }
  const all = S.overview.workspaces, sums = S.about && all.length ? S.about : null, of = w => sums && sums.workspaces.find(x => x.id === w.id);
  if (!S.speed) guard(call("speed").then(x => { S.speed = x.speed; if (S.on === "settings") draw(); }));
  return [h("h1", null, "Settings"),
    quickSettings(),
    h("div", { class: "sec" }, h("h2", null, "Appearance"), h("div", { class: "set" },
      h("div", null, h("span", null, "Colours"), segment([["system", "Follow Windows"], ["dark", "Dark"], ["light", "Light"]], S.settings.mode, v => { setting({ mode: v }); draw(); })),
      h("div", null, h("span", null, "Show the dragon"), h("span", { class: "row", role: "group", "aria-label": "Show the dragon" }, [["dragon_home", "On the home page"], ["dragon", "In the chat"]].map(([key, where]) => h("label", { class: "pickone" }, h("input", { type: "checkbox", checked: S.settings[key], onchange: e => setting({ [key]: e.target.checked }) }), where)))),
      h("div", null, h("span", null, "Themes on the overview", info("Groups of files with similar text.")), segment([[true, "Show"], [false, "Hide"]], S.settings.themes, v => { S.themes = null; setting({ themes: v }).then(findThemes); draw(); })))),
    h("div", { class: "sec" }, h("h2", null, "Workspaces", all.length ? info("Tip: right-click a workspace for its settings.") : null),
      !sums && all.length ? [h("div", { class: "sums", "aria-hidden": "true" }, [90, 70, 80].map(w => h("div", null, h("b", null, "\u00a0"), h("div", { vars: { height: "20px", "padding-top": "1px" } }, bone(w + "px"))))), all.length > 1 ? h("div", { class: "parts" }, bone("100%")) : null] : sums ? [h("div", { class: "sums" }, [[num(sums.together.files), all.length === 1 ? "files" : "files in " + num(all.length) + " workspaces"], [sums.together.size, "on your disk"], [num(sums.together.ready), "ready to search"]].map(([n, what]) => h("div", null, h("b", null, n), h("p", { class: "soft" }, what)))),
        all.length > 1 ? partsBar(all.map((w, n) => ({ name: w.name, size: (of(w) || {}).bytes || 0, text: (of(w) || {}).size || "", cls: "s" + n % 6 }))) : null] : null,
      h("div", { class: "set" }, all.map((w, n) => h("div", { oncontextmenu: e => workspaceMenu(e, w) }, h("span", null, all.length > 1 ? h("i", { class: "dot s" + n % 6, "aria-hidden": "true" }) : null, h("b", null, w.name), h("span", { class: "soft" }, "  " + files(w.files) + (w.folders.length === 1 ? " in 1 folder" : " in " + num(w.folders.length) + " folders") + (w.active ? ", open now" : ""))),
        of(w) ? h("span", { class: "soft" }, of(w).size) : null,
        h("button", { class: "ic", type: "button", title: "Settings of " + w.name, "aria-label": "Settings of " + w.name, onclick: () => workspacePage(w) }, icon("gear", 18)))),
      h("div", null, h("span", { class: "soft" }, all.length ? "" : "No workspace yet."), h("button", { class: "bt", type: "button", onclick: () => local("create", "New workspace") }, icon("plus", 14), "New workspace")))),
    leftOut("Left out of every workspace", "For all workspaces, new ones too. The files stay on your disk.", null, [...new Set(all.flatMap(w => w.folders))], (S.rules || []).filter(r => r.own && r.everywhere)),
    S.about ? h("div", { class: "sec" }, h("h2", null, "Models", info("Optional. They run only on this computer.")), h("div", { class: "cards" }, modelCard("language", "Everyday language", "Ask in your own words"), modelCard("visual", "Search in pictures", "Find photos by what they show")))
      : h("div", { class: "sec" }, h("h2", null, "Models"), h("div", { class: "cards", "aria-hidden": "true" }, [["Everyday language", "Ask in your own words"], ["Search in pictures", "Find photos by what they show"]].map(([name, why]) => h("section", { class: "card model" }, h("b", null, name), h("p", { class: "soft" }, why), h("div", { class: "get" }, bone("90px")))))),
    h("div", { class: "sec" }, h("div", { class: "hd2" }, h("h2", null, "Status"), h("button", { class: "bt", type: "button", onclick: lookAgain }, "Check again")), S.about ? statusView(S.about) : h("div", { class: "cards" }, ["Search", "Storage"].map(name => h("section", { class: "card", vars: { height: name === "Search" ? "137px" : "270px" } }, h("h3", null, name), h("p", { class: "hint" }, "Checking…"))))),
    h("div", { class: "sec" }, h("h2", null, "Indexing"), h("div", { class: "set" },
      h("div", null, h("span", null, "Indexing speed", info("Balanced slows down while you work or on battery. Fast never does.")),
        segment([["gentle", "Balanced"], ["fast", "Fast"]], S.speed, v => guard(call("speed", { do: v }).then(x => { S.speed = x.speed; setting({ speed_asked: true }); draw(); poll(); })))))),
    keyboard(),
    h("div", { class: "sec" }, h("h2", null, "About"), h("div", { class: "set" },
      S.up && S.up.can ? [h("div", null, h("span", null, "Syami " + S.up.now), h("button", { class: "bt", type: "button", onclick: lookForUpdate }, "Check for updates")),
        h("div", null, h("span", null, "Look for a newer version", info("Asks GitHub. Nothing about you or your files is sent.")), segment([[true, "On"], [false, "Off"]], S.up.checking, v => guard(call("update", { do: v ? "on" : "off" }).then(x => { S.up = x; draw(); }))))] : null,
      h("div", null, h("span", null, "Technical report", h("small", null, "For looking into a problem")), h("button", { class: "bt", type: "button", onclick: () => local("technical", "Technical report") }, "Open"))))];
}
const lookForUpdate = () => guard(call("update", { do: "look" }).then(x => { S.up = x; S.later = null; S.status.update = x.update; if (x.update.state === "available") drawUpdate(); else toast("Syami " + x.now + " is the newest version."); }));
const lookAgain = () => guard(Promise.all([call("about"), call("language")]).then(([x, l]) => { S.about = x; S.language = l; if (S.on === "settings") draw(); }));
const mark = tone => h("i", { class: "mk " + tone, "aria-hidden": "true" });
/* A bar of parts. The part pointed at stays bright and says what it is; its label (`--m`: the middle of the part) never leaves the bar. */
function partsBar(list) {
  const all = list.reduce((n, p) => n + p.size, 0) || 1, wide = list.map(p => Math.max(p.size / all, .006)), sum = wide.reduce((n, w) => n + w, 0);
  let from = 0;
  return h("div", { class: "parts", "aria-hidden": "true" }, list.map((p, n) => {
    const w = wide[n] / sum, el = h("i", { class: p.cls, vars: { flex: w + " 1 0", "--a": from, "--w": w, "--m": from + w / 2 } }, h("span", null, h("b", null, p.name), p.text));
    from += w;
    return el;
  }));
}
/* The bar with its key; the numbers are always written out, never only drawn. */
function parts(list) {
  return [partsBar(list.filter(p => p.size)),
    h("ul", { class: "key" }, list.map(p => h("li", null, h("i", { class: p.cls, "aria-hidden": "true" }), h("span", null, p.name), h("b", null, p.text))))];
}
/* One model: what it is for, and in its last line everything about it, from "Not installed" to the switch. */
function modelCard(pack, name, why) {
  const line = S.about.search.find(l => l.pack === pack), words = S.language, on = pack === "language" && words && words.installed;
  return h("section", { class: "card model" }, h("b", null, name, on ? info(words.words) : null), h("p", { class: "soft" }, why),
    line.install ? modelWay({ ...line.install, state: line.note || line.state })
      : h("div", { class: "get" }, h("p", null, mark(line.tone), on && words.on && line.tone !== "problem" ? "Installed" : line.state === "Ready" ? "Installed" : line.state),
        on ? segment([["on", "On"], ["off", "Off"]], words.on ? "on" : "off", v => guard(call("language", { do: v }).then(lookAgain))) : null),
    !line.install && line.tone === "problem" && line.note ? h("small", { class: "no" }, line.note) : null);
}
/* How one workspace is doing, on its own page. */
function indexCard(i) {
  return h("section", { class: "card wide" }, h("div", { class: "lead" }, mark(i.summary.tone), h("div", null, h("b", null, i.summary.state), i.summary.note ? h("p", { class: "soft" }, i.summary.note) : null)),
    i.counts.length ? parts(i.counts.map(c => ({ name: c.name, size: c.files, text: num(c.files), cls: "r-" + c.tone }))) : null,
    i.folders.length ? h("ul", { class: "lines" }, i.folders.map(f => h("li", null, mark(f.tone), h("div", null, h("span", { class: "mono" }, f.path), h("small", null, files(f.files) + (f.checked ? ", last looked through " + new Date(f.checked * 1000).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : ""))), h("b", null, f.state)))) : null);
}
function statusView(x) {
  const rows = list => h("ul", { class: "lines" }, list.map(l => h("li", null, mark(l.tone), h("div", null, h("span", null, l.name), l.note ? h("small", null, l.note) : null, l.install ? modelWay({ ...l.install, state: l.state }) : null), l.install ? null : h("b", null, l.state))));
  const s = x.storage;
  return [h("div", { class: "cards" },
    h("section", { class: "card" }, h("h3", null, "Search"), rows(x.search.filter(l => l.pack !== "language" && l.pack !== "visual"))),
    h("section", { class: "card" }, h("h3", null, "Storage"), s ? [h("div", { class: "lead" }, h("div", null, h("b", null, s.used), h("p", { class: "soft" }, "used by Syami" + (s.complete ? "" : " (some of it couldn’t be measured)")))),
      parts(s.parts.map((p, n) => ({ name: p.name, size: p.bytes, text: p.size, cls: "s" + n % 6 }))),
      h("div", { class: "disk" }, h("p", null, mark(s.tone), h("b", null, s.free + " free"), s.total ? " of " + s.total + " on " + s.drive : " on " + s.drive), s.full === null ? null : h("div", { class: "bar", "aria-hidden": "true" }, h("i", { vars: { width: s.full + "%" } })), h("small", null, "Syami always leaves at least " + s.reserve + " free.")),
      s.notes.map(n => h("p", { class: "hint" }, n))] : h("p", { class: "hint" }, "Storage couldn’t be measured. Details are in Syami’s log.")),
    )];
}
/* Every figure Syami has about itself, in a tab of its own: nobody needs it to use Syami. */
function technicalView() {
  if (!S.about) guard(call("about").then(x => { S.about = x; if (S.on === "technical") draw(); }));
  return [h("h1", null, "Technical report"), h("p", { class: "hint" }, "For looking into a problem"),
    S.about ? h("div", { class: "report" }, S.about.report.map(s => h("section", null, h("h2", null, s.title), h("dl", null, s.rows.map(([name, value]) => h("div", null, h("dt", null, name), h("dd", null, value))))))) : h("div", { class: "set" }, coming(6))];
}
const said = (what, o) => toast(what + (o.not_done.length ? " Not done: " + o.not_done.join(" ") : ""));
const newer = o => { adopt(o); for (const t of S.tabs) if (t.kind === "workspace") t.data = null; draw(); poll(); };
const addFolders = id => guard(call("pick_folders").then(got => got && call("add_folders", { paths: got.folders.map(f => f.path), workspace_id: id }).then(o => { newer(o); o.not_done.push(...got.not_done); said((o.done === 1 ? "1 folder" : num(o.done) + " folders") + " added.", o); })));
const VIEWS = { den: denView, home: homeView, search: searchView, list: listView, load: loadView, preview: previewView, report: reportView, history: historyView, settings: settingsView, technical: technicalView, workspace: workspaceView, create: startView };
const ICONS = { home: "home", search: "find", load: "find", list: "folder", preview: "task", report: "task", history: "hist", settings: "gear", technical: "task", workspace: "gear", create: "plus" };

// ---------- drawing
function drawTabs() {
  const all = strip(), bar = $("tabs"), several = new Set(all.map(t => t.space).filter(Boolean)).size > 1;
  const whose = t => several && t.kind !== "home" && t.space ? (S.overview.workspaces.find(w => w.id === t.space) || {}).name : "";
  const step = e => {
    const to = { ArrowRight: 1, ArrowLeft: -1, Home: -all.length, End: all.length }[e.key], here = all.findIndex(t => t.id === S.on);
    if (to !== undefined) { e.preventDefault(); go(all[Math.min(all.length - 1, Math.max(0, here + to))].id); }
    else if (e.key === "Delete" && here >= 0) { e.preventDefault(); close(S.on); }
    else return;
    focusTab();
  };
  bar.replaceChildren(...all.map(t => h("div", { role: "presentation", class: "tab" + (t.kind === "home" ? " home" : "") + (t.id === S.on ? " on" : ""), draggable: isList(t) ? "true" : null, ondragstart: e => drag(e, t, shown(t), true), onauxclick: e => { if (e.button === 1) close(t.id); }, oncontextmenu: e => tabMenu(e, t) },
    h("button", { type: "button", role: "tab", id: "tab-" + t.id, "aria-controls": "view", tabindex: t.id === S.on ? null : "-1", onkeydown: step, "aria-selected": String(t.id === S.on), title: t.title + (whose(t) ? "\nIn " + whose(t) : ""), onclick: () => go(t.id) }, icon(t.kind === "load" && t.list ? "folder" : ICONS[t.kind]), h("span", null, t.title), whose(t) ? h("small", null, whose(t)) : null),
    h("button", { class: "x", type: "button", tabindex: "-1", title: "Close", "aria-label": "Close " + t.title, onclick: () => close(t.id) }, icon("x", 12)))));
  const view = $("view");
  if (S.on === "den") { view.removeAttribute("aria-labelledby"); view.setAttribute("aria-label", "Syami's home"); } else { view.removeAttribute("aria-label"); view.setAttribute("aria-labelledby", "tab-" + S.on); }
  const on = bar.querySelector(".on"); if (on) on.scrollIntoView({ block: "nearest", inline: "nearest" });
  $("tools").replaceChildren(S.settings.right_open ? h("button", { class: "ic", type: "button", "aria-label": "Hide the assistant", title: "Hide the assistant", onclick: () => { setting({ right_open: false }); draw(); } }, icon("right"))
    : h("button", { class: "ask", type: "button", "aria-label": "Ask Syami", title: "Ask Syami (Ctrl J)", onclick: () => { setting({ right_open: true }); draw(); } }, h("img", { src: "assets/icon.png", alt: "" })));
}
function drawLeft() {
  const o = S.overview, a = active();
  const top = $("left").scrollTop;
  $("left").replaceChildren(h("div", { class: "grip", "data-grip": "left" }),
    h("div", { class: "brand" }, h("button", { class: "logo", type: "button", title: "Syami’s home", "aria-label": "Syami’s home", "aria-current": S.on === "den" ? "true" : null, onclick: () => go("den") }, h("img", { src: "assets/icon.png", alt: "" }), h("span", null, "syami")), S.small ? null : h("button", { class: "ic", type: "button", "aria-label": "Show or hide the sidebar", title: "Show or hide the sidebar (Ctrl B)", onclick: toggleLeft }, icon("left"))),
    h("div", { class: "cap" }, h("span", null, "Workspaces"), h("button", { class: "ic", type: "button", "aria-label": "New workspace", title: "New workspace", onclick: () => local("create", "New workspace") }, icon("plus"))),
    ...(o ? o.workspaces.flatMap(w => [h("button", { class: "it", type: "button", title: w.name, "aria-current": String(w.active && S.on !== "den"), onclick: () => enter(w), oncontextmenu: e => workspaceMenu(e, w) }, icon("folder"), h("span", null, w.name), h("small", null, num(w.files))),
      ...(w.active && a && S.on !== "den" ? a.folders.map(f => h("button", { class: "it sub", type: "button", title: f.path, onclick: () => openList("folder", { path: f.path }, f.name) }, h("span", null, f.name))) : [])]) : Array.from({ length: S.rooms }, (_, i) => h("div", { class: "it", "aria-hidden": "true" }, icon("folder"), bone([62, 48, 70][i % 3] + "%")))),
    h("div", { class: "end" }, h("button", { class: "it", type: "button", title: "History", onclick: () => { S.history = null; local("history", "History"); } }, icon("hist"), h("span", null, "History")),
      h("button", { class: "it", type: "button", title: "Settings", onclick: () => { S.rules = null; S.rulesAsked = false; local("settings", "Settings"); } }, icon("gear"), h("span", null, "Settings"))));
  $("left").scrollTop = top;
}
const toggleLeft = () => { setting({ left_open: !S.settings.left_open }); draw(); };
function names(set) {
  const box = h("div", { class: "fx" }, "…");
  call("files_of", { set_id: set.id }).then(list => box.replaceChildren(...list.slice(0, 200).map(f => fileName(f.name)), ...(list.length > 200 ? [h("p", { class: "soft" }, "and " + num(list.length - 200) + " more")] : [])), error => { box.textContent = error.message; });
  return box;
}
function drawContext() {
  const t = meant(), sel = picked(t);
  let inside;
  if (S.attached.length) {
    const all = new Set(S.attached.flatMap(a => a.ids)), sum = S.attached.reduce((n, a) => n + a.count, 0), open = S.attached.find(a => a.id === S.opened);
    inside = [S.attached.map(a => h("div", { class: "chip" }, h("button", { type: "button", title: "Show the files", "aria-expanded": String(S.opened === a.id), onclick: () => { S.opened = S.opened === a.id ? null : a.id; drawContext(); } }, icon(a.whole ? "folder" : "task", 13), h("b", null, a.label), a.count === 1 ? null : h("span", null, files(a.count))),
      h("button", { class: "x", type: "button", "aria-label": "Remove " + a.label, onclick: () => { S.attached = S.attached.filter(x => x !== a); drawContext(); } }, icon("x", 11)))),
      S.attached.length > 1 ? h("p", { class: "sum" }, files(all.size) + " in all" + (sum > all.size ? ", " + num(sum - all.size) + " counted once" : "")) : null, open ? names(open) : null];
  } else if (active()) {
    const one = isList(t) && shown(t).length ? (sel.length ? [sel.length === 1 ? sel[0].name : "Selected in " + t.title, sel.length, () => attach(t, sel, false)] : [t.title, shown(t).length, () => attachTab(t)]) : null;
    inside = h("div", { class: "chip see", title: "What Syami can see now. It changes with the tab." }, h("div", null, icon("eye", 13), h("b", null, one && (sel.length || pointed(t)) ? one[0] : t.kind === "preview" ? "This plan" : "All of " + active().name), one && one[1] > 1 && (sel.length || pointed(t)) ? h("span", null, files(one[1])) : null), one ? h("button", { class: "pin", type: "button", onclick: one[2] }, icon("plus", 12), sel.length || pointed(t) ? "Attach" : "Attach this list") : null);
  }
  $("context").replaceChildren(...(inside ? [h("div", { class: "cx" }, inside)] : []));
  $("attach").setAttribute("aria-expanded", String(S.menu));
  const ls = lists();
  $("menu").replaceChildren(...(S.menu ? [h("div", { class: "pop" }, h("p", null, ls.length ? "Attach the files of an open tab" : "Open a search or a file type first."),
    ls.map(x => h("button", { class: "it", type: "button", onclick: () => attachTab(x) }, icon(ICONS[x.kind]), h("span", null, x.title), h("small", null, files(shown(x).length)))))] : []));
}
function message(m) {
  if (m.me) return h("div", { class: "msg me" }, h("p", null, m.text), (m.sets || []).map(s => [h("button", { class: "use", type: "button", title: "Show the files", "aria-expanded": String(m.open === s.id), onclick: () => { m.open = m.open === s.id ? null : s.id; drawRight(true); } }, icon(s.whole ? "folder" : "task", 13), h("b", null, s.label), h("span", null, files(s.count))),
    m.open === s.id ? [names(s), h("button", { class: "lk", type: "button", onclick: () => addSet(s) }, "Attach again")] : null]), m.seen && !(m.sets || []).length ? h("div", { class: "use" }, icon("eye", 13), h("b", null, m.seen.label)) : null);
  const boxed = /\S {3,}\S/.test(m.text || "");
  return h("div", { class: "msg sy" + (m.error ? " err" : "") }, m.text ? h("p", { class: boxed ? "mono" : "" }, m.text) : null,
    m.card ? card(m) : null, m.open && m.open.first && m.open.first.length ? few(m.open) : null, m.open ? reference(m.open) : null, (m.tabs || []).map(reference),
    m.which ? m.which.options.map(o => h("button", { class: "ref", type: "button", disabled: S.busy > 0, onclick: () => { S.log.push({ me: true, text: "Use " + o.label, sets: [o] }); turn(call("choose", { which_id: m.which.id, set_id: o.id })); } }, icon("folder"), h("span", null, o.label), h("small", null, files(o.count)))) : null,
    m.again ? h("button", { class: "lk", type: "button", disabled: S.busy > 0, onclick: () => send(m.again.text) }, m.again.label) : null,
    m.whole ? h("button", { class: "lk", type: "button", disabled: S.busy > 0, onclick: () => find(m.whole) }, "Search the whole workspace instead") : null,
    m.choices && (m.choices.length || m.where || m.cancel) ? h("div", { class: "row", vars: { "margin-top": "9px" } }, m.choices.map(c => h("button", { class: "bt", type: "button", disabled: S.busy > 0, onclick: () => send(c) }, c)),
      m.where ? [h("button", { class: "bt", type: "button", disabled: S.busy > 0, onclick: () => typing("a new folder called ") }, "New folder…"), h("button", { class: "bt", type: "button", disabled: S.busy > 0, onclick: chooseFolder }, "Choose a folder…")] : null,
      m.other ? h("button", { class: "bt", type: "button", disabled: S.busy > 0, onclick: () => typing("by ") }, "Something else…") : null,
      m.cancel ? h("button", { class: "lk", type: "button", disabled: S.busy > 0, onclick: () => send("cancel") }, "Cancel") : null) : null,
    m.tries && m.tries.length ? h("div", { class: "row", vars: { "margin-top": "9px" } }, m.tries.map(c => h("button", { class: "bt", type: "button", disabled: S.busy > 0, onclick: () => send(c) }, c))) : null);
}
const reference = o => { const there = S.tabs.find(t => t.id === o.id), here = !!there; return h("button", { class: "ref", type: "button", disabled: !here, onclick: () => go(o.id) }, icon(ICONS[o.kind] || "folder"), h("span", null, o.title), h("small", null, !here ? "Closed" : there.quiet ? o.found === 0 ? "See the closest files in a tab" : o.found < o.count ? "See all results in a tab" : o.count > 1 ? "See all " + num(o.count) + " in a tab" : "See it in a tab" : o.count ? files(o.count) : "Open")); };
/* The first files of an answer, in the chat itself. */
function sample(t) {
  if (!t || t.id !== S.peek) return {};
  const rows = shown(t);
  return { count: t.rows.length, found: rows.length, first: rows.slice(0, 3).map(r => ({ n: r.n, name: r.name, folder: r.folder, note: size(r.bytes) })) };
}
const few = o => h("ul", { class: "few" }, o.first.map(r => h("li", null, h("button", { type: "button", title: "Open " + r.name + "\n" + r.folder, onclick: () => openFile(o, r) }, fileName(r.name), h("small", null, r.note)))));
const made = new WeakMap();
function drawn(m) {
  const open = [m.open, ...(m.tabs || [])].map(o => { const t = o && S.tabs.find(x => x.id === o.id); return t ? t.quiet ? "chat" : "tab" : null; });
  const c = m.card && S.tabs.find(x => x.id === m.card);
  const now = JSON.stringify([m, open, (m.card || m.which || m.choices || m.tries) && S.busy > 0, m.card && [S.log.filter(x => x.card === m.card).pop() === m, S.on === m.card, c && [c.kind, c.token, c.title, c.ended, c.failed, c.approvable, c.state, !!c.working, c.out && c.out.size]]], (key, value) => key === "ids" ? undefined : value), old = made.get(m);
  if (old && old.now === now) return old.el;
  const el = message(m);
  made.set(m, { now, el });
  return el;
}
function drawRight(keep) {
  const log = $("log"), end = keep ? null : log.scrollHeight - log.scrollTop - log.clientHeight < 80, top = log.scrollTop;
  // only what changed is replaced, so a screen reader reads out the new answer and not the whole conversation again
  const want = S.log.length ? S.log.map(drawn) : [h("div", { class: "msg sy" }, h("p", null, active() ? "Ask about your files, or tell me what to do with them. You see the plan before anything changes." : "Create a workspace first."))];
  for (const old of [...log.children]) if (!want.includes(old)) old.remove();
  want.forEach((el, i) => { if (log.children[i] !== el) log.insertBefore(el, log.children[i] || null); });
  log.scrollTop = end ? log.scrollHeight : top;
  $("send").disabled = S.busy > 0;
  drawContext();
  drawStatus();
}
/* Only what changed, so a button keeps the keyboard's focus and a click is never lost. */
function settle(box, parts) {
  const now = parts.flat().filter(Boolean);
  now.forEach((el, i) => { const old = box.children[i]; if (!old) box.append(el); else if (old.outerHTML !== el.outerHTML) old.replaceWith(el); });
  while (box.children.length > now.length) box.lastChild.remove();
}
function ago(at) {
  const s = Date.now() / 1000 - at;
  return s < 60 ? "just now" : s < 3600 ? Math.floor(s / 60) + " min ago" : s < 86400 ? Math.floor(s / 3600) + " h ago" : day(at);
}
function drawStatus() {
  $("doing").textContent = S.working || (S.busy ? "Working on it…" : "");
  const o = S.overview, a = active(), n = o ? o.workspaces.length : 0, ready = count => files(count) + " ready to search";
  drawUpdate();
  drawModel();
  const s = S.status;
  settle($("bar"), [h("span", null, !n ? "No workspace yet" : S.on === "den" || !a ? (n === 1 ? "1 workspace, " : num(n) + " workspaces, ") + ready(o.ready) : files(a.files) + (s.checked && s.workspace === a.id && !s.text ? ", checked " + ago(s.checked) : "")),
    h("span", null, s.text || "")]);
  if ($("progress")) settle($("progress"), progress());
}
function draw() {
  if (S.trail[S.trail.length - 1] !== S.on) S.trail = [...S.trail.filter(id => id !== S.on), S.on];
  const t = tab(), view = $("view"), top = view.scrollTop;
  look();
  drawTabs();
  drawLeft();
  view.replaceChildren(...[VIEWS[t.kind](t)].flat(4).filter(c => c !== null && c !== undefined && c !== false));
  view.scrollTop = top;
  if (t.paint && isList(t) && view.querySelector(".body")) t.paint(true);
  S.drawn = S.on;
  if (den && den.el.isConnected) den.show();
  document.title = t === DEN ? "Syami" : t.title + " - Syami";
  drawRight();
}

[draw, drawLeft, drawContext, drawRight] = [draw, drawLeft, drawContext, drawRight].map(keeping);

// ---------- the dragon (dragon.js) and the words beside it
const dragon = SyamiDragon($("dragon"), () => { if (!S.busy) mood(); }, true);  // woken by a click, it falls asleep again later
const DOING = { searching: ["look", "Searching…"], interpreting: ["curious", "Reading your message…"], working: ["work", "Working on it…"], file_operation: ["work", "Changing files…"], starting: ["curious", "Starting…"] };
let calm;
function activity(name) {
  const now = DOING[name];
  if (now) { S.working = now[1]; dragon.set(now[0]); clearTimeout(calm); }
  else if (name === "error") { S.working = ""; mood("away"); }  // never beside bad news
  else if (!S.busy) { S.working = ""; mood(); }
  drawStatus();
}
function mood(state) {
  S.working = "";
  clearTimeout(calm);
  dragon.set(state || "idle");
  calm = setTimeout(() => { dragon.set("idle"); calm = setTimeout(() => dragon.set("sleep"), 300000); }, 4000);
}

// ---------- dragging files and tabs to the chat
const DRAG = "application/x-syami";
let dragged = null;
function drag(e, t, rows, whole) { dragged = { t, rows, whole }; e.dataTransfer.setData(DRAG, "files"); e.dataTransfer.effectAllowed = "copy"; }
for (const kind of ["dragover", "drop", "dragend"]) document.addEventListener(kind, e => {
  const over = dragged && e.target instanceof Element && e.target.closest("#right");
  $("composer").classList.toggle("drop", !!over && kind === "dragover");
  if (kind !== "dragend") { e.preventDefault(); if (!over) e.dataTransfer.dropEffect = "none"; }  // a file from Explorer must not replace this page
  if (kind === "drop" && over) { const d = dragged; dragged = null; if (d.whole) attachTab(d.t); else attach(d.t, d.rows, false); }
  if (kind === "dragend") dragged = null;
});

// ---------- keyboard, resizing, start
document.addEventListener("keydown", e => {
  const key = e.key.toLowerCase();
  if (e.ctrlKey && !e.altKey) {
    if (key === "k") { e.preventDefault(); focusSearch(); }
    else if (key === "j") { e.preventDefault(); if (S.on === "den") { if (!active()) return; go("home"); } if (!S.settings.right_open) { setting({ right_open: true }); draw(); } $("say").focus(); }
    else if (key === "b") { e.preventDefault(); toggleLeft(); }
    else if (key === "w") { e.preventDefault(); if (S.on !== "den") close(S.on); }
    else if (key === "a" && !e.target.closest("input,textarea,[data-at]")) { e.preventDefault(); if (isList(tab()) && $("picked")) selectAll(tab()); }
    else if (key === "tab") { e.preventDefault(); const all = ["den", ...strip().map(t => t.id)]; go(all[(all.indexOf(S.on) + (e.shiftKey ? all.length - 1 : 1)) % all.length]); }
    else if (["+", "=", "-", "_", "0"].includes(key)) e.preventDefault();  // no zoom, see the wheel below
    else if (["o", "p", "s", "n", "t", "u", "r", "h", "d", "g", "f"].includes(key)) e.preventDefault();  // the browser's own; here they would leave the page
  } else if (key === "f5" || (e.altKey && (key === "arrowleft" || key === "arrowright"))) e.preventDefault();
  else if (key === "escape" && S.menu) { S.menu = false; drawContext(); $("attach").focus(); }
});
/* An app keeps its size: no zoom with Ctrl and the wheel, or a pinch on a touchpad (the same event). Windows can make everything larger. */
document.addEventListener("wheel", e => { if (e.ctrlKey) e.preventDefault(); }, { passive: false });
document.addEventListener("contextmenu", e => { if (!(e.target instanceof Element && e.target.closest("input,textarea"))) e.preventDefault(); });
document.addEventListener("pointerdown", e => {
  if (!e.target.closest("#tabmenu")) shut();
  if (S.menu && !e.target.closest("#composer")) { S.menu = false; drawContext(); }
  const grip = e.target.closest("[data-grip]");
  if (!grip) return;
  e.preventDefault();
  const side = grip.dataset.grip, key = side + "_width", [low, high] = side === "left" ? [180, 360] : [320, 560];
  const move = m => { S.settings[key] = Math.round(Math.min(high, Math.max(low, side === "left" ? m.clientX : innerWidth - m.clientX))); look(); };
  grip.classList.add("on");  // also while the pointer is ahead of the edge
  const up = () => { document.removeEventListener("pointermove", move); grip.classList.remove("on"); setting({ [key]: S.settings[key] }); };
  document.addEventListener("pointermove", move);
  document.addEventListener("pointerup", up, { once: true });
});
$("view").addEventListener("scroll", () => { const t = tab(); if (t.paint && isList(t)) t.paint(false); }, { passive: true });
/* The "/" list over the chat box: the commands, and after one is chosen the sentence to complete (application/commands.py). */
let slash = null, slashAt = -1, slashAsked = 0;
const slashRows = () => !slash ? [] : slash.rows || [...slash.picks, ...(slash.browse ? [{ name: "Browse…", where: "", browse: true }] : [])];
/* Without a "/": "mo" is shown as "move", and Tab takes it. Only while the word is alone and the cursor is behind it. */
let ghost = "";
function drawGhost(rest) {
  ghost = rest || "";
  $("ghost").replaceChildren(...(ghost ? [$("say").value, h("b", null, ghost.trimEnd()), h("kbd", null, "Tab")] : []));
}
function ghostKey(e) {
  if (!ghost || e.key !== "Tab" || e.shiftKey || e.isComposing || $("say").selectionStart !== $("say").value.length) return false;
  e.preventDefault();
  $("say").value += ghost;
  drawGhost();
  return true;
}
async function slashing() {
  drawGhost();
  const text = $("say").value, asked = ++slashAsked;
  let found = null;
  if ((text.startsWith("/") || /^[a-z]{2,8}$/i.test(text)) && active()) try { found = await call("suggest", { text }); } catch { /* the line can be sent without it */ }
  if (asked !== slashAsked) return;  // typed on meanwhile
  if (found && found.rest) { drawGhost(found.rest); found = null; }
  slash = found;
  // a command is chosen from the start; a folder only while nothing is typed: "Note" may be a new one beside Notes
  slashAt = slash && (slash.rows || slash.wait && slash.picks.length) ? 0 : -1;
  drawSlash();
}
function closeSlash() { slashAsked++; drawGhost(); slash = null; drawSlash(); }
function drawSlash() {
  const rows = slashRows(), say = $("say"), on = $("slash").querySelector(".all")?.scrollTop || 0;
  let group = "";
  const row = (r, i) => h("button", { class: "r" + (slash.form ? " d" : ""), type: "button", role: "option", id: "sl" + i, tabindex: "-1", "aria-selected": String(i === slashAt), onmousedown: e => e.preventDefault(), onclick: () => useSlash(i), onmousemove: () => { if (slashAt !== i) { slashAt = i; markSlash(); } } },
    slash.form ? [icon("folder"), h("b", null, r.name), h("span", null, r.where)] : [h("b", null, "/", h("i", null, r.name.slice(0, r.hit)), r.name.slice(r.hit)), h("span", null, r.does)]);
  $("slash").replaceChildren(...(slash ? [h("div", { class: "sl" }, slash.form ? h("div", { class: "say" }, slash.form.map((p, i) => [i ? " " : null, p.state === "word" ? p.text : p.state === "done" ? h("b", null, p.text) : h("i", { class: p.state }, p.text)])) : null,
    slash.hint ? h("p", null, slash.hint.split("**").map((t, i) => i % 2 ? h("b", null, t) : t)) : null,
    rows.length ? h("div", { class: "all", role: "listbox", id: "slashes", "aria-label": slash.form ? "Folders and words to choose from" : "Commands" }, rows.map((r, i) => { const head = r.group && r.group !== group ? h("h4", { role: "presentation" }, group = r.group) : null; return [head, row(r, i)]; })) : null,
    h("div", { class: "foot" }, rows.length ? [h("span", null, "↑ ↓ choose"), h("span", null, "Enter use")] : null, slash.next ? h("span", null, "Tab next part") : null, h("span", null, "Esc close")))] : []));
  say.closest("aside").classList.toggle("slashing", !!slash);
  say.setAttribute("aria-expanded", String(rows.length > 0));
  if (rows.length) $("slashes").scrollTop = on;
  markSlash();
}
function markSlash() {
  const all = [...$("slash").querySelectorAll(".r")], one = all[slashAt];
  all.forEach((el, i) => el.setAttribute("aria-selected", String(i === slashAt)));
  const foot = $("slash").querySelector(".foot span:nth-child(2)");
  if (foot && all.length) foot.textContent = slashAt >= 0 ? "Enter use" : slash.wait ? "" : "Enter send";
  if (one) { $("say").setAttribute("aria-activedescendant", one.id); one.scrollIntoView({ block: "nearest" }); } else $("say").removeAttribute("aria-activedescendant");
}
function writeSlash(text) { typing(text); slashing(); }
async function useSlash(i, write) {
  const r = slashRows()[i], start = slash.start;
  if (!r) return;
  if (r.browse) { closeSlash(); return guard(call("pick_folder").then(f => f && writeSlash(start + '"' + f.path + '"' + (start.startsWith("/sort ") ? " by " : "")))); }
  if (slash.rows && !write && !r.insert.endsWith(" ")) { closeSlash(); return send(r.insert); }  // nothing to add: "/undo"
  writeSlash(r.insert);
}
/* True when the key was for the list. Enter never holds up a line that is ready to be sent. */
function slashKey(e) {
  if (!slash || e.isComposing) return false;
  const rows = slashRows();
  if (e.key === "Escape") closeSlash();
  else if ((e.key === "ArrowDown" || e.key === "ArrowUp") && rows.length) { slashAt = e.key === "ArrowDown" ? (slashAt + 1) % rows.length : slashAt <= 0 ? rows.length - 1 : slashAt - 1; markSlash(); }
  else if (e.key === "Tab" && !e.shiftKey && rows.length === 1 && rows[0].insert === $("say").value) return false;  // written already: on to the next button
  else if (e.key === "Tab" && !e.shiftKey && (slashAt >= 0 || slash.next || rows.length > 1)) { if (slashAt < 0 && slash.next) writeSlash(slash.next); else useSlash(Math.max(slashAt, 0), true); }  // Tab writes, Enter does
  else if (e.key === "Enter" && !e.shiftKey && (slashAt >= 0 || slash.wait)) { if (slashAt >= 0) useSlash(slashAt); }  // a part is still missing: nothing is sent
  else return false;
  e.preventDefault();
  e.stopPropagation();
  return true;
}
$("say").addEventListener("input", slashing);
$("say").addEventListener("blur", () => setTimeout(() => { if (document.activeElement !== $("say") && document.hasFocus()) closeSlash(); }, 120));
$("say").addEventListener("focus", () => { if (!slash && $("say").value.startsWith("/")) slashing(); });
$("chat").addEventListener("submit", e => { e.preventDefault(); send($("say").value); });
$("say").addEventListener("keydown", e => { if (slashKey(e) || ghostKey(e)) return; if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); send($("say").value); } });
$("attach").addEventListener("click", () => { S.menu = !S.menu; drawContext(); });
$("fresh").addEventListener("click", clearChat);
addEventListener("resize", () => { look(); const t = tab(); if (t.paint && isList(t)) t.paint(true); });
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => { look(); if (den && den.el.isConnected) den.show(); });
$("attach").append(icon("plus", 14), "Attach");
$("send").append(icon("send"));
$("fresh").append(icon("broom"));
$("fresh").setAttribute("aria-label", "Clear chat");
$("fresh").title = "Clear chat";

/* Workspaces, folders, exclusions or the history changed, here or in another Syami window (a terminal, say). */
async function elsewhere(now) {
  const at = S.moves, overview = await call("overview");
  if (at !== S.moves) return;  // the workspace was changed here meanwhile: this answer is about the one before
  if (!adopt(overview)) return;
  S.history = S.rules = null;
  S.rulesAsked = false;
  for (const x of S.tabs) if (x.kind === "workspace") x.data = null;
  const t = tab();
  if (isList(t)) { drawLeft(); drawStatus(); refresh(t); }
  else if (["den", "home", "history", "settings", "workspace"].includes(t.kind) && !/^(INPUT|TEXTAREA)$/.test($("view").querySelector(":focus")?.tagName)) draw();
  else { drawLeft(); drawStatus(); }
  if (now.stage === "ready") findThemes();
}

let polling;
async function poll() {
  clearTimeout(polling);
  try {
    const before = S.status, at = S.moves, now = await call("status");
    if (at === S.moves && !S.going) S.status = now;
    for (const text of now.notices || []) S.log.push({ text });
    if (now.notices && now.notices.length) drawRight(); else drawStatus();
    findLarge();
    if (at !== S.moves || S.going) S.status = { ...S.status, update: now.update, model: now.model, mark: null };  // on the way to another workspace: looked at again next time
    else if (now.mark !== before.mark || now.workspace !== (active() ? active().id : null)) await elsewhere(now);
    else if (active() && (now.files !== active().files || now.stage !== before.stage || now.ready !== before.ready || now.all_ready !== S.overview.ready)) { const fresh = await call("overview"); if (at === S.moves) S.overview = fresh; findThemes(); if (/^(den|home)$/.test(tab().kind) && active()) draw(); else { drawLeft(); drawStatus(); if (isList(tab())) refresh(tab()); if (S.on === "settings" && S.about) lookAgain(); } }
  } catch { /* tried again below */ }
  polling = setTimeout(poll, [S.status.update, S.status.model].some(x => (x || {}).state === "working") ? 700 : S.status.stage === "ready" ? 5000 : 2500);
}
async function boot() {
  try {
    const first = await call("start");
    S.settings = first.settings;
    S.overview = first.overview;
    glances();
    S.status = first.status;
    for (const text of first.status.notices || []) S.log.push({ text });
    draw();
    takeAsked();
    findThemes();
    findLarge();
    if (first.offer) offerModel(first.offer);
    polling = setTimeout(poll, 2500);
  } catch (error) { toast(error.message); }
}
/* The window is there before Syami can answer: in its colours, and it says what is going on. */
const looks = location.search.slice(1).split("&");
if (/^(dark|light)$/.test(looks[0])) S.settings.mode = looks[0];
if (looks.length > 3) Object.assign(S.settings, { left_open: looks[1] !== "0", left_width: +looks[1] || 236, dragon_home: looks[3] === "1" });
S.rooms = looks.length > 2 ? +looks[2] : 1;
look();
drawLeft();
$("view").replaceChildren(...[S.rooms ? denView() : ""].flat());
$("bar").replaceChildren(h("span", null, "Getting ready…"));
if (window.syamiSend) boot();
