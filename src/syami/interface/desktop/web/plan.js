"use strict";
/* /plan: a page of its own to choose the files, narrow them and say what should happen, one thing after the other. Syami's side finds
   the files and works the plan out (service.py, plan_*); this page says what is still missing and shows what would come of it.
   Everything chosen is kept in `t.p`, which the page, its review and the result share. Loaded after app.js. */
const ACTIONS = ["move", "copy", "rename", "sort", "delete"], UNITS = ["day", "week", "month", "year"], SIZES = ["KB", "MB", "GB"], FIRST = 100;
const KINDS = [["date", "Date"], ["size", "Size"], ["folder", "Folder"], ["type", "Type"], ["name", "Leave out"]];
const SORT_BY = [["type", "type", "One folder for each type, such as Images and Documents."], ["name", "name, A to Z", "One folder for each first letter. Numbers go into 0-9."],
  ["year", "year", "One folder for each year the files were last changed."], ["size", "size", "Folders called Small, Medium and Large."]];
const capital = text => text[0].toUpperCase() + text.slice(1);
const stemOf = name => name.lastIndexOf(".") > 0 ? name.slice(0, name.lastIndexOf(".")) : name;
let planned = 0;
const act = () => ({ act: "", val: "", text: "", fresh: false, typed: false, by: "type" });

function openPlan(clue) {
  const untouched = S.tabs.find(t => t.kind === "plan" && own(t) && !told(t.p) && !t.p.acts[0].act);
  const p = untouched ? untouched.p : { id: "plan" + ++planned, space: here(), clue: "", for: null, filters: [], acts: [act()], open: 0, all: true, but: new Set(), more: new Set(), menu: false, wide: false, found: null, check: null, folders: [], used: [], likely: [], types: [], looks: 0, works: 0 };
  if (!untouched) add({ id: p.id, kind: "plan", space: p.space, title: "New plan", p });
  S.on = p.id;
  S.peek = null;
  if (clue) p.clue = clue;
  draw();
  planEnd("clue");
  p.ready = call("plan_start", { plan: p.id, workspace: p.space }).then(got => { Object.assign(p, got); if (planOn(p)) draw(); if (told(p)) lookFor(p, 0); }, error => { p.error = error.message; planFresh(p); });
}
const planOn = p => tab().p === p && tab().kind === "plan";
const planEnd = id => { const el = $(id); if (!el) return; el.focus(); if (el.setSelectionRange && el.type === "text") el.setSelectionRange(el.value.length, el.value.length); };
const told = p => !!p.clue.trim() || p.filters.length > 0;

// ---------- what is chosen, and what is still missing
const ticked = p => !p.found ? 0 : (p.all ? p.found.count - p.but.size : p.but.size) + p.more.size;
const tickedRows = p => !p.found ? [] : [...p.found.sure.filter(r => p.all !== p.but.has(r.id)), ...p.found.less.filter(r => p.more.has(r.id))];
const copied = (p, i) => p.acts.slice(0, i).some(s => s.act === "copy");
const them = (p, i) => { const n = ticked(p), of = copied(p, i); return "the " + (n > 1 ? num(n) + " " : "") + (of ? n > 1 ? "copies" : "copy" : n > 1 ? "files" : "file"); };
/* The same rule as domain/tasks.py, steps_fit: each once, Delete alone, no Move after Copy or Sort. */
const fits = list => list.every((a, i) => list.indexOf(a) === i && (a !== "move" || !list.slice(0, i).some(x => x === "copy" || x === "sort"))) && (list.length === 1 || !list.includes("delete"));
const withAct = (p, i, a) => { const all = p.acts.map(s => s.act); all[i] = a; return all.filter(Boolean); };
const placeOf = (p, s) => s.fresh ? s.text.trim() : (p.folders.find(f => f.path === s.val) || { name: shortPath(s.val) }).name;
/* What an action still needs: "act", "val", or "bad" for a name Windows does not take; "" when nothing. */
function needs(p, i) {
  const s = p.acts[i], one = ticked(p) === 1 ? tickedRows(p)[0] : null;
  if (s.act === "rename" && !s.typed) s.text = one ? stemOf(one.name) : "";
  if (!s.act) return "act";
  if (s.act === "sort" || s.act === "delete") return "";
  if (s.act !== "rename" && !s.fresh) return s.val ? "" : "val";
  if (!s.text.trim() || s.act === "rename" && one && s.text.trim() === stemOf(one.name)) return "val";
  return /[<>:"|?*\\/]/.test(s.text) ? "bad" : "";
}
const missing = p => p.acts.findIndex((s, i) => needs(p, i));
const able = p => !!p.check && p.check.able && !p.looking && !p.working_ && missing(p) < 0 && ticked(p) > 0;
function guide(p) {
  const f = p.found, n = ticked(p);
  if (p.error) return p.error;
  if (!told(p)) return "Which files is it about?";
  if (!f || !f.asked) return p.looking ? "Looking for them…" : "Which files is it about?";
  if (f.relax) return p.looking ? "Looking for them…" : "No file is left. Change a filter.";
  if (!f.count && !f.less.length) return "Nothing found. Try another word.";
  if (!n) return f.count ? "Tick the files you want." : "Nothing fits for certain. Tick the files you want, or try another word.";
  const i = missing(p), s = p.acts[i];
  if (i < 0) return !p.check ? "Working it out…" : p.check.able ? "Ready. Nothing changes until you have seen the whole plan." : p.check.problem ? p.check.left.length && /^(nothing_changes|missing)$/.test(p.check.problem.code) ? "Nothing can be done with " + (n > 1 ? "these files" : "this file") + ". The reason is below." : p.check.problem.code === "nothing_changes" && p.acts.length === 1 && p.acts[0].act === "move" ? (n > 1 ? "They are" : "It is") + " in that folder already." : p.check.problem.text : "This can’t be done.";
  const what = needs(p, i);
  if (what === "act") return i ? "What should happen to " + them(p, i) + " next?" : "Found " + files(n) + ". What should happen to " + (n > 1 ? "them" : "it") + "?";
  if (what === "bad") return "Windows doesn’t allow " + s.text.match(/[<>:"|?*\\/]/)[0] + " in a name.";
  return s.act === "rename" ? n === 1 ? "Change the name of this file." : "Type one new name for " + them(p, i) + "." : s.fresh ? "Name the new folder." : "Which folder?";
}
function sentence(p, i) {
  const s = p.acts[i], n = ticked(p), to = s.act === "move" || s.act === "copy" ? placeOf(p, s) : "";
  return { move: "Move " + them(p, i) + " to " + to, copy: "Copy " + them(p, i) + " to " + to, rename: "Rename " + them(p, i) + " to " + s.text.trim() + (n > 1 ? " (1), (2)" + (n > 2 ? " …" : "") : ""),
    sort: "Sort " + them(p, i) + " into folders by " + s.by, delete: "Move " + them(p, i) + " to the Recycle Bin" }[s.act] || "Choose an action";
}
function remark(p) {
  const i = p.open, s = p.acts[i], n = ticked(p), name = s.text.trim(), lacks = needs(p, i);
  if (s.act === "rename") {
    const which = "The " + num(n) + " " + (copied(p, i) ? "copies" : "files") + " will be named " + name;
    return n < 2 || lacks ? "" : numbersMoved(p) ? which + " with the next free numbers, because some are taken." : which + " (1) " + (n === 2 ? "and " : "to ") + name + " (" + n + ").";
  }
  if (s.act === "sort") return SORT_BY.find(x => x[0] === s.by)[2];
  if (s.act === "delete") return "You can get them back from the Recycle Bin.";
  const said = [];
  if (s.act === "copy" && p.acts.slice(0, i).some(x => x.act === "rename")) said.push("The originals get the new names too. To keep their old names, choose Copy first, then Rename.");
  if (s.fresh && !lacks && !p.folders.some(f => f.name.toLowerCase() === name.toLowerCase())) said.push(name + " will be a new folder with " + (n === 1 ? "this file" : "these " + num(n) + " files") + " in it.");
  return said.join(" ");
}
/* Whether a name with one of the numbers was taken already, so the numbers go on after it. */
const numbersMoved = p => !!p.check && p.check.ends.some(e => { const m = e.end.match(/\((\d+)\)(?:\.[^.]*)?$/); return m && +m[1] > ticked(p); });

// ---------- asking Syami's side, while the user types
const planSteps = p => p.acts.map(s => ({ act: s.act, val: s.act === "rename" || s.fresh ? s.text.trim() : s.val, fresh: s.fresh, by: s.by }));
const planTicks = p => ({ all: p.all, but: [...p.but], more: [...p.more] });
function lookFor(p, wait) {
  const mine = ++p.looks;
  p.looking = true;
  p.error = "";
  clearTimeout(p.timer);
  p.timer = setTimeout(async () => {
    const clue = p.clue;
    try {
      await p.ready;
      const found = told(p) ? await call("plan_files", { plan: p.id, clue, filters: p.filters }) : null;
      if (mine !== p.looks) return;
      const there = new Set(found ? [...found.sure, ...found.less].map(r => r.id) : []);
      if (clue !== p.for) { p.all = true; p.but = new Set(); p.more = new Set(); p.wide = false; }
      else { p.but = new Set([...p.but].filter(id => there.has(id))); p.more = new Set([...p.more].filter(id => found && found.less.some(r => r.id === id))); }
      p.for = clue;
      p.found = found;
    } catch (error) { if (mine !== p.looks) return; p.found = null; p.error = error.message; }
    p.looking = false;
    workOut(p, 0);
  }, wait);
  planFresh(p);
}
function workOut(p, wait) {
  const mine = ++p.works;
  clearTimeout(p.worker);
  p.working_ = false;
  if (p.looking || !ticked(p) || missing(p) >= 0) { p.check = null; return planFresh(p); }
  p.working_ = true;
  p.worker = setTimeout(async () => {
    let made;
    try { made = await call("plan_check", { plan: p.id, ticks: planTicks(p), steps: planSteps(p) }); }
    catch (error) { made = { able: false, ends: [], left: [], made: [], problem: { code: "", text: error.message } }; }
    if (mine !== p.works) return;
    p.check = made;
    p.working_ = false;
    planFresh(p);
  }, wait);
  planFresh(p);
}

// ---------- the page
const choice = (props, list, now) => h("select", props, list.map(([value, label]) => h("option", { value, selected: String(value) === String(now) }, label)));
function planFilter(p, x, k) {
  const changed = (key, again) => e => { x[key] = e.target.value; if (again) draw(); lookFor(p, key === "v" && x.t === "name" || key === "k" ? 250 : 0); };
  const pick = (key, label, list) => choice({ id: key + k, "data-at": key + k, "aria-label": label, onchange: changed(key) }, list, x[key]);
  const number = h("input", { type: "number", min: "0", step: "any", id: "k" + k, "data-at": "k" + k, "aria-label": "Number", value: x.k, oninput: e => { x.k = e.target.value; const u = $("u" + k); if (u && x.t === "date") for (const o of u.options) o.textContent = o.value + (+x.k === 1 ? "" : "s"); lookFor(p, 250); } });
  return h("span", { class: "pnf" }, x.t === "date" ? ["Date ", pick("op", "Limit", [["last", "in the last"], ["older", "older than"]]), number, pick("u", "Unit", UNITS.map(u => [u, u + (+x.k === 1 ? "" : "s")]))]
    : x.t === "size" ? ["Size ", pick("op", "Limit", [["over", "over"], ["under", "under"]]), number, pick("u", "Unit", SIZES.map(u => [u, u]))]
    : x.t === "folder" ? ["Folder ", pick("v", "Folder", p.folders.map(f => [f.path, f.name]))] : x.t === "type" ? ["Type ", pick("v", "Type", p.types.map(f => [f.value, f.name]))]
    : ["Leave out ", h("input", { type: "text", id: "v" + k, "data-at": "v" + k, "aria-label": "Word in the name", placeholder: "a word in the name", maxlength: 100, autocomplete: "off", spellcheck: "false", value: x.v, oninput: changed("v") })],
    h("button", { class: "rm", type: "button", "aria-label": "Remove this filter", title: "Remove this filter", onclick: () => dropFilter(p, k) }, "×"));
}
function dropFilter(p, k) { p.filters.splice(k, 1); p.looking = true; draw(); lookFor(p, 0); }
function addFilter(p, t) {
  p.menu = false;
  p.filters.push({ date: { t, op: "last", k: 1, u: "week" }, size: { t, op: "over", k: 100, u: "KB" }, folder: { t, v: (p.folders[1] || p.folders[0] || {}).path || "" }, type: { t, v: (p.types[0] || {}).value || "" }, name: { t, v: "" } }[t]);
  draw();
  const el = $((t === "date" || t === "size" ? "k" : "v") + (p.filters.length - 1));
  if (el) { el.focus(); if (el.select) el.select(); }
  lookFor(p, 0);
}
const wordsOf = (p, x) => x.t === "date" ? (x.op === "last" ? "in the last " : "older than ") + x.k + " " + x.u + (+x.k === 1 ? "" : "s") : x.t === "size" ? "size " + x.op + " " + x.k + " " + x.u
  : x.t === "folder" ? "folder " + (p.folders.find(f => f.path === x.v) || { name: "" }).name : x.t === "type" ? "type " + (p.types.find(f => f.value === x.v) || { name: "" }).name : "leave out " + x.v;
function setAct(p, i, name) {
  const s = p.acts[i], places = ["move", "copy"];
  if (!(places.includes(s.act) && places.includes(name))) Object.assign(s, { val: "", text: "", fresh: false });
  Object.assign(s, { act: name, typed: false });
  p.check = null;
  needs(p, i);
  draw();
  planEnd(name === "rename" || s.fresh ? "val" : name === "sort" ? "by" : name === "delete" ? "" : "dest");
  workOut(p, 0);
}
function openAct(p, i) { p.open = i; draw(); planEnd($("val") ? "val" : $("dest") ? "dest" : "by"); }
function dropAct(p, i) { p.acts.splice(i, 1); p.open = p.acts.length - 1; p.check = null; draw(); workOut(p, 0); }
async function toFolder(p, s, value) {
  if (value === "?") {
    const f = await call("pick_folder").catch(error => { toast(error.message); });
    if (f) { if (!p.folders.some(x => x.path === f.path)) p.folders.push({ name: shortPath(f.path), path: f.path }); Object.assign(s, { val: f.path, fresh: false }); }
  } else Object.assign(s, { fresh: value === "*", val: value === "*" ? "" : value, text: "" });
  p.check = null;
  if (planOn(p)) { draw(); planEnd(s.fresh ? "val" : "dest"); }
  workOut(p, 0);
}
/* Enter goes on: to the review when nothing is missing, else to what is. It never changes a file. */
function goOn(p, e) {
  if (e.key !== "Enter" || e.isComposing) return;
  e.preventDefault();
  if (able(p)) return planReviewNow(p);
  const i = missing(p);
  if (p.looking || !ticked(p) || i < 0) return;
  if (i !== p.open) openAct(p, i);
  else (needs(p, i) === "act" ? $("view").querySelector(".sg button") : $("val") || $("dest"))?.focus();
}
function planAction(p, s, i) {
  if (i !== p.open) return h("div", { class: "fd" }, h("b", { id: "line" + i }, sentence(p, i)), h("button", { class: "lk", type: "button", "aria-label": "Change action " + (i + 1), onclick: () => openAct(p, i) }, "Change"), p.acts.length > 1 ? h("button", { class: "lk", type: "button", "aria-label": "Remove action " + (i + 1), onclick: () => dropAct(p, i) }, "Remove") : null);
  const typed = (label, hint) => h("input", { class: "in", type: "text", id: "val", "data-at": "val", "aria-label": label, placeholder: hint, maxlength: 200, autocomplete: "off", spellcheck: "false", value: s.text, onkeydown: e => goOn(p, e), oninput: e => { s.text = e.target.value; s.typed = true; workOut(p, 250); } });
  const folders = () => choice({ class: "in", id: "dest", "data-at": "dest", "aria-label": "Folder", onchange: e => toFolder(p, s, e.target.value) }, [["", "Choose a folder"], ["*", "New folder…"], ["?", "Another place…"], ...[...new Set([...p.used, ...p.likely, ...(s.val && !s.fresh ? [s.val] : [])])].map(path => [path, (p.folders.find(f => f.path === path) || { name: shortPath(path) }).name])], s.fresh ? "*" : s.val);
  return [h("div", { class: "z" }, h("div", { class: "seg sg", role: "group", "aria-label": "Action" }, ACTIONS.filter(a => fits(withAct(p, i, a))).map(a => h("button", { type: "button", "aria-pressed": String(s.act === a), onclick: () => setAct(p, i, a) }, capital(a)))),
    p.acts.length > 1 ? h("button", { class: "lk", type: "button", "aria-label": "Remove action " + (i + 1), onclick: () => dropAct(p, i) }, "Remove") : null),
    s.act && s.act !== "delete" ? h("div", { class: "z to" }, h("b", { id: "who" }), s.act === "rename" ? [typed("New name", ""), h("span", { class: "soft", id: "tail" })] : s.act === "sort" ? choice({ class: "in", id: "by", "data-at": "by", "aria-label": "Sort by", onchange: e => { s.by = e.target.value; workOut(p, 0); } }, SORT_BY, s.by)
      : [folders(), s.fresh ? typed("Name of the new folder", "Name of the new folder") : null]) : null, h("p", { class: "say2", id: "note" })];
}
function planView(t) {
  const p = t.p, left = KINDS.filter(([kind]) => kind === "name" || kind === "size" || !p.filters.some(x => x.t === kind)).filter(([kind]) => kind !== "type" || p.types.length);
  const page = h("div", { class: "pn two" }, h("h1", { class: "q" }, "New plan"), h("p", { class: "g", id: "g", "aria-live": "polite" }),
    h("div", { class: "lefty" }, h("div", { class: "w" }, h("label", { for: "clue" }, "Files"), h("div", null, h("input", { class: "in big", type: "text", id: "clue", "data-at": "clue", "aria-label": "Files", placeholder: "Java files, wifi password, my university", maxlength: 500, autocomplete: "off", spellcheck: "false", value: p.clue, onkeydown: e => goOn(p, e), oninput: e => { p.clue = e.target.value; lookFor(p, 250); } }), h("p", { class: "say2", id: "read" }))),
    h("div", { id: "rest" }, h("div", { class: "w" }, h("span", null, "Filters"), h("div", { class: "z" }, p.filters.map((x, k) => planFilter(p, x, k)), p.menu ? left.map(([kind, label]) => h("button", { class: "bt", type: "button", "data-add": kind, onclick: () => addFilter(p, kind) }, label)) : h("button", { class: "lk", type: "button", onclick: () => { p.menu = true; draw(); $("view").querySelector("[data-add]").focus(); } }, "+ Add a filter"))),
      p.acts.map((s, i) => h("div", { class: "w" }, h("span", null, i ? "Then" : "Action"), h("div", null, planAction(p, s, i))))), h("div", { class: "end", id: "end" })),
    h("div", { class: "side", id: "found", role: "group", "aria-label": "The files", onscroll: e => { p.top = e.target.scrollTop; } }));
  fillPlan(page, p);
  return [page];
}
/* What changes while the user types; the fields themselves are left alone. */
const planFresh = keeping(p => { if (planOn(p)) { const page = $("view").querySelector(".pn"); if (page && page.querySelector("#clue")) fillPlan(page, p); } });
function fillPlan(page, p) {
  const at = id => page.querySelector("#" + id), f = p.found, n = ticked(p), s = p.acts[p.open], one = n === 1 ? tickedRows(p)[0] : null, say = (id, text) => { const el = at(id); if (el && el.textContent !== text) el.textContent = text; };
  say("g", guide(p));
  at("rest").hidden = !told(p) && !p.acts[0].act;
  say("read", !f || p.looking ? "" : [f.read_as ? "Showing what fits “" + f.read_as + "”." : "", f.in_programs ? files(f.in_programs) + (f.in_programs === 1 ? " belongs to a program and is" : " belong to programs and are") + " left alone." : ""].filter(Boolean).join(" "));
  p.acts.forEach((x, i) => say("line" + i, sentence(p, i)));
  if (s.act === "rename") {
    const field = at("val");
    if (field && !s.typed && field.value !== s.text) field.value = s.text;
    if (field) field.placeholder = one ? "" : "For example Homework";
    say("tail", one && one.name.lastIndexOf(".") > 0 ? one.name.slice(one.name.lastIndexOf(".")) : "");
  }
  say("who", s.act === "sort" ? "Sort " + (n ? them(p, p.open) + " " : "") + "into folders by" : s.act && s.act !== "delete" ? !n ? capital(s.act) + " to" : capital(s.act) + " " + (s.act === "rename" && one && !copied(p, p.open) ? one.name : them(p, p.open)) + " to" : "");
  say("note", remark(p));
  const side = at("found"), seen = p.drawn;
  side.replaceChildren(...planList(p));
  if (p.drawn !== seen) p.top = 0;
  queueMicrotask(() => { side.scrollTop = p.top || 0; });  // where the user had scrolled to, also on a page drawn anew
  p.offered = able(p) || !!p.offered && (p.looking || p.working_) && missing(p) < 0 && n > 0;  // the buttons stay, and wait, while it is worked out again
  at("end").replaceChildren(...[p.offered ? [h("button", { class: "bt full", type: "button", id: "review", disabled: !able(p), onclick: () => planReviewNow(p) }, "Review plan"),
    ACTIONS.some(a => fits([...p.acts.map(x => x.act), a])) ? h("button", { class: "lk", type: "button", onclick: () => { p.acts.push(act()); p.open = p.acts.length - 1; p.check = null; draw(); $("view").querySelector(".sg button").focus(); workOut(p, 0); } }, "+ Add another action") : null,
    h("button", { class: "lk", type: "button", onclick: () => cancelPlan(tab()) }, "Cancel")] : null].flat().filter(Boolean));
}
function planList(p) {
  const f = p.found, none = (...what) => [h("div", { class: "none" }, h("div", null, what))];
  if (!told(p) || !p.looking && (!f || !f.asked)) return none("The files you mean are listed here.");
  if (p.looking && (!f || !f.asked || f.relax || !f.count && !f.less.length)) return [h("div", { class: "seek", "aria-hidden": "true" }, h("p", null, "Looking for " + (p.clue.trim() ? "“" + (p.clue.trim().length > 40 ? p.clue.trim().slice(0, 39) + "…" : p.clue.trim()) + "”" : "them") + "…"), [62, 48, 70, 55].map(w => h("i", { vars: { width: w + "%" } })))];
  if (f.relax) return f.relax[0] < 0 ? none("No files.") : none("No file fits all the filters.", h("p", null, h("button", { class: "lk", type: "button", onclick: () => dropFilter(p, f.relax[0]) }, "Remove “" + wordsOf(p, p.filters[f.relax[0]]) + "” (" + files(f.relax[1]) + ")")));
  if (!f.count && !f.less.length) return none("No files found.");
  const fresh = p.drawn !== f;  // a new list comes in softly; a tick changes it in place
  p.drawn = f;
  const ends = new Map(p.check ? p.check.ends.map(e => [e.id, e.end]) : []), n = ticked(p), all = f.count + f.less.length, only = p.acts.length === 1 && p.acts[0].act === "move";
  const row = (r, on, flip) => h("li", { class: on ? "on" : "" }, h("label", null, h("input", { type: "checkbox", "aria-label": r.name + ", in " + r.folder, checked: on, onchange: () => { flip(); p.check = null; workOut(p, 150); } }), fileName(r.name)),
    h("span", { class: "soft" }, on && p.check && !p.check.problem ? ends.get(r.id) || (p.check.ends.length < p.check.count ? r.folder : only ? "already there" : "stays as it is") : r.folder + ", " + r.size));
  const flip = (set, id) => () => { if (set.has(id)) set.delete(id); else set.add(id); };
  const shown_ = p.wide ? f.sure : f.sure.slice(0, FIRST), box = h("input", { type: "checkbox", id: "every", "aria-label": "Select all", checked: n === all, onchange: e => { p.all = e.target.checked; p.but = new Set(); p.more = new Set(e.target.checked ? f.less.map(r => r.id) : []); p.check = null; workOut(p, 0); } });
  box.indeterminate = n > 0 && n < all;
  return [h("div", { class: "selall" + (fresh ? " new" : "") }, h("label", null, box, h("b", null, "Select all")), h("span", { class: "soft" }, num(n) + " of " + num(all) + " selected")),
    p.check && p.check.left.length ? h("div", { class: "note" }, p.check.left.slice(0, 3).map(x => h("p", null, x.name + ": " + x.text)), p.check.left.length > 3 ? h("p", null, "and " + num(p.check.left.length - 3) + " more that stay as they are") : null) : null,
    h("div", { class: "ticks" + (fresh ? " new" : "") }, f.count ? h("section", null, h("ul", null, shown_.map(r => row(r, p.all !== p.but.has(r.id), flip(p.but, r.id))),
      f.sure.length > shown_.length ? h("li", null, h("button", { class: "lk", type: "button", onclick: () => { p.wide = true; planFresh(p); } }, "Show all " + num(f.sure.length))) : f.count > f.sure.length ? h("li", null, h("span", { class: "soft" }, "and " + num(f.count - f.sure.length) + " more")) : null)) : null,
      f.less.length ? [h("h4", null, "Less certain"), h("section", null, h("ul", null, f.less.map(r => row(r, p.more.has(r.id), flip(p.more, r.id)))))] : null)].filter(Boolean);
}

// ---------- the whole plan before the yes, and what came of it
async function planReviewNow(p) {
  if (!able(p) || p.reviewing) return;
  const from = tab();
  p.reviewing = true;
  try {
    const view = await call("plan_review", { plan: p.id, ticks: planTicks(p), steps: planSteps(p) });
    if (!S.tabs.some(t => t.id === from.id)) { call("close_view", { view_id: view.id }); return; }  // closed meanwhile
    const made = put(view, from.id);
    made.p = p;
    made.said = p.acts.map((s, i) => [sentence(p, i), (s.act === "move" || s.act === "copy") && view.plan.made.some(m => m.toLowerCase() === placeOf(p, s).toLowerCase() || m.toLowerCase().endsWith(" / " + placeOf(p, s).toLowerCase()))]);
    if (S.on === from.id) { S.on = made.id; draw(); $("view").scrollTop = 0; $("view").querySelector(".go")?.focus({ preventScroll: true }); } else draw();
  } catch (error) { toast(error.message); lookFor(p, 0); } finally { p.reviewing = false; }
}
function backToPlan(t) {
  const at = S.tabs.findIndex(x => x.id === t.id), p = t.p;
  if (at < 0 || t.working) return;
  call("close_view", { view_id: t.id });
  S.tabs[at] = { id: p.id, kind: "plan", space: t.space, title: "New plan", p };
  if (S.on === t.id) S.on = p.id;
  draw();
  lookFor(p, 0);  // the files may have changed since
}
function cancelPlan(t) {
  if (t.working) return;
  S.log.push({ text: "Plan cancelled. Nothing was changed." });
  if (t.id !== t.p.id) call("close_view", { view_id: t.id });
  call("plan_close", { plan: t.p.id });
  S.tabs = S.tabs.filter(x => x.id !== t.id);
  if (S.on === t.id) go(lastUsed()); else draw();
}
const endRows = (t, part) => { const list = t.wideops ? part : part.slice(0, SOME); return h("ul", null, list.map(e => h("li", { class: "on" }, h("div", { class: "now" }, fileName(e.name), h("small", null, e.folder)), h("span", { class: "soft" }, e.end))),
  part.length > list.length ? h("li", null, h("button", { class: "lk", type: "button", onclick: () => { t.wideops = true; draw(); } }, "Show all " + num(part.length))) : t.plan.count > part.length ? h("li", null, h("span", { class: "soft" }, "and " + num(t.plan.count - part.length) + " more")) : null); };
function planReview(t) {
  // the lines name only the files that change: one that is there already, or gone since, is not counted
  const counted = line => line.replace(/^(\w+) the (?:[\d,]+ )?(file|copie|copy)s?(?= )/, (all, verb, what) => verb + " the " + (t.plan.count > 1 ? num(t.plan.count) + (what === "file" ? " files" : " copies") : what === "file" ? "file" : "copy"));
  const n = t.plan.count, change = t.p ? h("button", { class: "lk", type: "button", disabled: !!t.working, onclick: () => backToPlan(t) }, "Change the plan") : null;
  return [h("div", { class: "pn" }, h("h1", { class: "q" }, t.title), h("p", { class: "g" }, t.failed ? "This did not finish. History shows what was changed." : t.ended || (live(t) ? "Nothing has changed yet. Check the plan, then press the button." : "This can’t be done as it stands. Nothing has changed.")),
    h("div", { class: "z" }, live(t) ? yesNo(t, t.title, n)[0] : null, change, h("button", { class: "lk", type: "button", disabled: !!t.working, onclick: () => t.p ? cancelPlan(t) : close(t.id) }, "Cancel")),
    h("div", { class: "note" }, cautions(t)),
    t.said ? h("ol", { class: "what" }, t.said.map(([line, fresh]) => h("li", null, counted(line) + (fresh ? ", a new folder" : "")))) : null,
    h("div", { class: "ticks rep" }, h("h4", null, files(n) + ", now and afterwards"), endRows(t, t.plan.ends)))];
}
function planReport(t) {
  return [h("div", { class: "pn" }, h("div", { class: "said" }, h("i", { "aria-hidden": "true" }, icon("task", 14)), h("h1", { class: "q" }, didWhat(t.title))), h("p", { class: "g" }, "Undo takes " + (t.said && t.said.length > 1 ? "all of it" : t.plan.count > 1 ? "them" : "it") + " back."),
    h("div", { class: "z" }, reportButtons(t), t.task && t.plan.ends.some(e => !e.end.endsWith("Recycle Bin")) ? showButton(t) : null, h("button", { class: "lk", type: "button", onclick: () => openPlan() }, "New plan")),
    h("div", { class: "ticks rep" }, endRows(t, t.plan.ends)))];
}
VIEWS.plan = planView;
ICONS.plan = "task";
