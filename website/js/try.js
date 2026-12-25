/* A browser simulation of a Syami session, as a terminal or as the Desktop app's window: 12 made-up files, a handful of requests, the wording of Syami
   (interface/render.py, render_tasks.py). It is not the program: search here is a small word table. */
(() => {
  const START = [
    ['kalman_filter_notes.md', 'Notes', 'kalman filter estimate position state noisy measurement sensor predict notes'],
    ['raft_consensus.md', 'Notes', 'raft consensus server leader log replicated distributed notes agree'],
    ['grocery_list.txt', 'Notes', 'grocery shopping food milk eggs rice buy list'],
    ['drone_project_report.docx', 'College', 'drone quadcopter position where flight gps sensor report project kalman filter'],
    ['lab_report_final.docx', 'College', 'lab report pendulum physics period experiment'],
    ['rental_agreement.pdf', 'Home', 'rent rental flat house lease tenant landlord deposit agreement contract'],
    ['trip_budget.xlsx', 'Home', 'trip travel holiday budget money cost train hostel'],
    ['pancake_recipe.md', 'Home', 'pancake recipe breakfast cooking food flour eggs milk'],
    ['Screenshot 2026-11-20.png', 'Downloads', 'invoice 4471 keyboard repair bill total due money', 'OCR text'],
    ['router_setup.txt', 'Downloads', 'router wifi wireless internet network password channel setup'],
    ['lab_report_final (1).docx', 'Downloads', 'lab report pendulum physics period experiment'],
    ['course_outline.pdf', 'Downloads', 'course outline week signals sampling filter college exam'],
  ];
  const root = document.getElementById('sim'), pet = SyamiDragon(document.getElementById('try-pet'));
  const calm = matchMedia('(prefers-reduced-motion: reduce)');
  const esc = s => s.replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const icon = { dir: '<svg width="20" height="16" viewBox="0 0 10 8" aria-hidden="true"><path fill="#C97F1B" d="M0 0h4v1h6v7H0z"/><path fill="#FFB143" d="M0 2h10v5H0z"/></svg>', file: '<svg width="14" height="18" viewBox="0 0 7 9" aria-hidden="true"><path fill="#6B46C1" d="M0 0h5v1h1v1h1v7H0z"/><path fill="#fff" d="M1 1h3v2h2v5H1z"/><path fill="#6B46C1" d="M2 4h3v1H2zM2 6h3v1H2z"/></svg>' };
  root.innerHTML = `<div class="console"><div class="bar"><span>Simulation, not the real program</span><button type="button" id="sim-reset">Start again</button></div>
    <div class="tabs" aria-hidden="true"><span></span></div><div class="log" role="log" tabindex="0" aria-label="Simulated session"></div>
    <form class="entry"><label for="sim-in"><span class="sr">Type a request</span></label><input id="sim-in" autocomplete="off" autocapitalize="off" spellcheck="false" enterkeyhint="send" placeholder="describe a file, or pick a suggestion"><button></button></form></div>
    <div class="folder"><div class="bar"><span>The sample folder</span></div><ul class="tree"></ul><footer></footer></div>
    <div class="hints"><p></p></div>`;
  const log = root.querySelector('.log'), tree = root.querySelector('.tree'), foot = root.querySelector('footer'), hints = root.querySelector('.hints'), input = root.querySelector('input');
  let files, folders, results, pending, done, sets, tasks, hot, busy = 0;

  let win = false;   // the Desktop app: each request opens a page of its own, and a plan has buttons
  const say = (html, cls) => { if (win && cls === 'you') { log.innerHTML = ''; root.querySelector('.tabs span').innerHTML = html; } const d = document.createElement('div'); if (cls) d.className = cls; d.innerHTML = html; log.append(d); log.scrollTop = win ? 0 : log.scrollHeight; };
  const tip = (text, options = []) => { hints.innerHTML = options.map((o, i) => `<button type="button"${i ? ' class="alt"' : ''}>${esc(o)}</button>`).join('') + `<p>${text}</p>`; };
  function drawTree(note) {
    const shown = [...folders].sort((a, b) => a.localeCompare(b));
    tree.innerHTML = shown.map(d => `<li class="${hot.has(d + '\\') ? 'hot' : ''}">${icon.dir}${esc(d)}</li>` + files.filter(f => f.dir === d).map(f => `<li class="in${hot.has(f) ? ' hot' : ''}">${icon.file}${esc(f.name)}</li>`).join('')).join('');
    foot.textContent = note; const h = tree.querySelector('.hot'); if (h) tree.scrollTop = h.offsetTop - tree.offsetTop - 60;
  }
  function reset() {
    busy++; files = START.map(([name, dir, words, how]) => ({ name, dir, words, how })); folders = new Set(['College', 'Downloads', 'Home', 'Notes']); results = []; pending = null; done = null; sets = 0; tasks = 0; hot = new Set();
    log.innerHTML = ''; root.querySelector('.tabs span').textContent = 'Overview'; say(win ? '<b>Sample</b><br>12 files, all ready to search' : '<i>✦</i> <b>Syami</b><br>Hello! Ready when you are.'); drawTree('12 files, unchanged');
    tip('Say what you remember. You don’t need the file’s name.', ['how the drone knows where it is', 'invoice 4471', 'the flat contract']); pet.set('idle'); pet.prop(null);
  }
  const STOP = new Set('a an the my me i of for to in on at is it its was were are that this those with about from and or how what where which find show search file files document documents some any please knows know works out'.split(' '));
  const stem = w => w.replace(/(ies)$/, 'y').replace(/(es|s|ing|ed)$/, '');
  const table = items => `<div class="r"><s>#</s><u>Name</u><u>Folder</u><u>Match</u></div>` + items.map((r, i) => `<div class="r"><s>${i + 1}</s><span>${esc(r.f.name)}</span><s>${esc(r.f.dir)}</s><span>${r.why}</span></div>`).join('');
  function search(text) {
    const type = (text.match(/\b(pdf|docx|word|txt|md|markdown|png|xlsx|excel)s?\b/i) || [])[1], ext = { word: 'docx', markdown: 'md', excel: 'xlsx' }[type && type.toLowerCase()] || (type && type.toLowerCase());
    const words = text.toLowerCase().replace(/[^\w\s]/g, ' ').split(/\s+/).filter(w => w && !STOP.has(w) && !(type && w.startsWith(type.toLowerCase())) && w !== 'all').map(stem);
    if (/\bwhere\b|\bposition\b/.test(text) && words.length) words.push('position');
    let hits = [];
    for (const f of files) {
      if (ext && !f.name.endsWith('.' + ext)) continue;
      if (!words.length) { if (ext) hits.push({ f, n: 1, why: 'matches the file details' }); continue; }
      const own = f.words.split(' ').map(stem), title = f.name.toLowerCase(), n = words.filter(w => own.includes(w) || own.some(o => w.length > 3 && o.startsWith(w))).length, t = words.filter(w => w.length > 2 && title.includes(w)).length;
      if (n + t) { const high = n >= words.length || t && n * 2 > words.length; hits.push({ f, n: n + t * .5, why: `${high ? '<i>high</i>' : 'medium'}<s> · ${[t && 'name', f.how || 'content'].filter(Boolean).join(', ')}</s>`, high }); }
    }
    hits.sort((a, b) => b.n - a.n); hits = hits.filter(h => h.n >= hits[0].n * .5).slice(0, 5); sets++; results = hits.map(h => h.f);
    if (!hits.length) { pet.react('annoyed', 1000); say(`No confident match in the sample folder for “${esc(text)}”.`); return tip('This sample only has 12 files. One of these will work:', ['invoice 4471', 'something to cook', 'wifi password']); }
    say(`<i>✦</i> <b>Syami</b><s> · found ${hits.length} file${hits.length > 1 ? 's' : ''}</s><br><u>R${sets}</u><s> · Sample · </s>${hits.length} match${hits.length > 1 ? 'es' : ''}${table(hits)}`);
    pet.react('happy', 1000);
    tip('The Match column says why each file is here. Now ask for a change.', ['move 1 to Archive', 'rename 1 to found-it', 'delete 1']);
  }
  const path = (dir, name = '') => `C:\\Sample\\${dir}${name && '\\' + name}`;
  const step = (n, verb, what, where) => `<div class="o"><s>${n}</s><u>${verb}</u><span>${esc(what)}</span><s>${esc(where)}</s></div>`;
  const ASK = '<u>Type yes to do exactly this, or no. Anything else cancels it.</u>';
  const preview = (title, steps) => { if (win) { say(`<b>${esc(title)}</b><br><s>This is a preview. Nothing has changed yet.</s>${steps.map((s, i) => step(i + 1, ...s)).join('')}<p class="decide"><button type="button" data-say="yes">Yes, do it (${steps.length} step${steps.length > 1 ? 's' : ''})</button><button type="button" data-say="no">No, change nothing</button></p>`); pet.prop('folder'); return pet.react('look', 1500); } say(`<i>✦</i> <b>Syami</b><s> · preview: nothing changes until you say yes</s><br><b>Preview</b><s> · </s>${esc(title)}${steps.map((s, i) => step(i + 1, ...s)).join('')}${ASK}`); pet.prop('folder'); pet.react('look', 1500); };
  function pick(spec) {
    if (!results.length) { say('Search first, so I know which files you mean.'); tip('Requests can point at results by number.', ['the flat contract', 'notes about kalman filters']); return null; }
    const m = spec.match(/^(\d+)(?:\s*-\s*(\d+))?$/), all = /^(them|all|these)$/.test(spec), chosen = all ? results : m ? results.slice(m[1] - 1, m[2] || m[1]) : [];
    const live = chosen.filter(f => files.includes(f));
    if (!live.length) { say(`There is no result ${esc(spec)} in R${sets}. Search again, or use a number from the list.`); tip('Numbers come from the latest results.', ['invoice 4471']); return null; }
    return live;
  }
  function plan(list, title, steps, run, back, backSteps) { pending = { run, title, back, backSteps, list }; preview(title, steps); tip('This is only a plan. Look at the folder: nothing has moved.', win ? [] : ['yes', 'no']); }
  function move(spec, to) {
    const list = pick(spec); if (!list) return;
    const known = [...folders].find(d => d.toLowerCase() === to.toLowerCase()), dir = known || to, fresh = !known, was = list.map(f => f.dir);
    if (!/^[\w .-]{1,30}$/.test(dir)) { say('In this simulation a folder is just a name, such as Archive.'); return tip('Try:', [`move ${spec} to Archive`]); }
    const clash = list.find(f => f.dir === dir || files.some(o => o !== f && o.dir === dir && o.name === f.name));
    if (clash) { say(`<i>Cannot do:</i> ${esc(dir)} already has a file called ${esc(clash.name)}. Nothing was changed.`); return tip('Syami never overwrites. A name clash stops the task.', [`move ${spec} to Archive`]); }
    const steps = [...(fresh ? [['create folder', dir, path(dir)]] : []), ...list.map(f => ['move', f.name, `${path(f.dir)} → ${path(dir)}`])];
    plan(list, `Move ${list.length} item${list.length > 1 ? 's' : ''} to ${path(dir)}`, steps, () => { if (fresh) { folders.add(dir); hot.add(dir + '\\'); } list.forEach(f => { f.dir = dir; hot.add(f); }); },
      () => { list.forEach((f, i) => { f.dir = was[i]; hot.add(f); }); if (fresh) folders.delete(dir); },
      [...list.map((f, i) => ['move', f.name, `${path(dir)} → ${path(was[i])}`]), ...(fresh ? [['remove empty folder', dir, path(dir)]] : [])]);
  }
  function rename(spec, to) {
    const list = pick(spec); if (!list) return; const f = list[0], ext = f.name.slice(f.name.lastIndexOf('.')), name = /\.\w{2,4}$/.test(to) ? to : to + ext, old = f.name;
    if (list.length > 1 || !/^[\w .()-]{1,40}$/.test(name)) { say('In this simulation, rename one file at a time to a plain name.'); return tip('Try:', ['rename 1 to found-it']); }
    if (files.some(o => o.dir === f.dir && o.name.toLowerCase() === name.toLowerCase())) { say(`<i>Cannot do:</i> ${esc(name)} already exists there. Nothing was changed.`); return tip('Syami never overwrites a file.', ['rename 1 to found-it']); }
    plan(list, `Rename 1 item to ${name}`, [['rename', old, `${path(f.dir, old)} → ${path(f.dir, name)}`]], () => { f.name = name; hot.add(f); }, () => { f.name = old; hot.add(f); }, [['rename', name, `${path(f.dir, name)} → ${path(f.dir, old)}`]]);
  }
  function remove(spec) {
    const list = pick(spec); if (!list) return; const at = list.map(f => files.indexOf(f));
    plan(list, `Send ${list.length} item${list.length > 1 ? 's' : ''} to the Recycle Bin`, list.map(f => ['to Recycle Bin', f.name, path(f.dir)]), () => { files = files.filter(f => !list.includes(f)); },
      () => { at.forEach((i, k) => files.splice(i, 0, list[k])); list.forEach(f => hot.add(f)); }, list.map(f => ['restore', f.name, path(f.dir)]));
  }
  function approve() {
    const job = pending; pending = null; pet.prop(null); hot = new Set(); job.run(); tasks++; pet.react('proud', 1400);
    if (job.undoing) { done = null; say(`<i>✦</i> <b>Syami</b><s> · done</s><br><b>Undo ${tasks}</b><s> · </s><i>done</i>`); drawTree('Back as it was'); return tip('Everything is back where it started. That was the whole idea.', ['the flat contract', 'something to cook']); }
    done = { ...job, n: tasks }; say(`<i>✦</i> <b>Syami</b><s> · done</s><br><b>Task ${tasks}</b><s> · </s><i>done</i><br>${esc(job.title)}<br><s>${win ? 'Undo is in the history, too.' : '/undo reverses it.'}</s>`); drawTree('Changed, after your yes');
    tip('Now it has changed, because you said yes. Want it back?', [win ? 'undo' : '/undo', 'invoice 4471']);
  }
  function undo() {
    if (!done) { say('Nothing to undo.'); return tip('Change something first.', ['invoice 4471']); }
    const job = done, title = `Undo task ${job.n}: ${job.title}`; pending = { run: job.back, title, undoing: true }; preview(title, job.backSteps); tip('Undo is a change too, so you see it first and say yes.', win ? [] : ['yes', 'no']);
  }
  function answer(text) {
    const t = text.trim().replace(/[.!]+$/, ''), low = t.toLowerCase(); let m;
    if (pending) { if (low === 'yes' || low === 'y') return approve(); const was = pending; pending = null; pet.prop(null); if (/^(no|n|cancel)$/.test(low)) { say('Okay, not doing it.'); pet.react('happy', 900); return tip('Plan dropped. The files are exactly as they were.', was.undoing ? [win ? 'undo' : '/undo', 'invoice 4471'] : ['move 1 to Archive', 'the flat contract']); } say('<s>The plan was cancelled: only yes runs it.</s>'); }
    if (/^(yes|y|no)$/.test(low)) { say('There’s nothing waiting for a yes.'); return tip('Ask for a change to see a plan.', results.length ? ['move 1 to Archive'] : ['invoice 4471']); }
    if (/^\/?undo( that)?$/.test(low)) return undo();
    if (/^\/?help$/.test(low)) { say('This simulation knows:<br><u>a description</u><s> · finds files</s><br><u>move 1 to Archive</u><br><u>rename 1 to found-it</u><br><u>delete 1</u><br><u>yes, no, /undo</u>'); return tip('The real Syami does much more.', ['invoice 4471', 'notes about kalman filters']); }
    if ((m = t.match(/^(?:move|put)\s+(.+?)\s+(?:in)?to\s+(.+)$/i))) return move(m[1].toLowerCase(), m[2].replace(/^(the|a folder called)\s+/i, ''));
    if ((m = t.match(/^rename\s+(.+?)\s+to\s+(.+)$/i))) return rename(m[1].toLowerCase(), m[2]);
    if ((m = t.match(/^delete\s+(.+)$/i))) return remove(m[1].toLowerCase());
    if (/^\/|^(copy|sort|open|organi[sz]e|details|clean|create|find duplicates|group|zip|convert)\b/i.test(t)) { say('This small simulation can’t do that one. It searches, moves, renames, deletes and undoes.'); pet.react('look', 1000); return tip('Type help to see what works here.', ['invoice 4471', '/help']); }
    search(t);
  }
  function send(text) {
    if (!text.trim()) return; const mine = ++busy; hot = new Set(); say(esc(text), 'you'); hints.querySelectorAll('button').forEach(b => { b.disabled = true; });
    if (!pending) { pet.prop('lens'); pet.set('curious'); }
    setTimeout(() => { if (mine !== busy) return; pet.set('idle'); pet.prop(null); answer(text); }, calm.matches ? 0 : 420);
  }
  root.querySelector('form').onsubmit = e => { e.preventDefault(); send(input.value); input.value = ''; };
  hints.onclick = e => { const b = e.target.closest('button'); if (b && !b.disabled) { send(b.textContent); if (matchMedia('(hover: hover)').matches) input.focus({ preventScroll: true }); else log.focus({ preventScroll: true }); } };
  log.onclick = e => { const b = e.target.closest('[data-say]'); if (b && pending) { send(b.dataset.say); log.focus({ preventScroll: true }); } };
  document.getElementById('sim-reset').onclick = reset;
  function load(ui) { win = ui === 'desktop'; root.classList.toggle('win', win); root.querySelector('.entry button').textContent = win ? 'Ask' : 'Enter'; input.placeholder = win ? 'Ask a question or give a task' : 'describe a file, or pick a suggestion'; reset(); }
  load(SyamiChoice.now); SyamiChoice.heard(load);
})();
