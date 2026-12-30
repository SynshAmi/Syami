/* "Try it": a small demo of a search and a change, with 12 made-up files, in the words of the app. It is not the program:
   search here is a small word table. */
(() => {
  const START = [
    ['kalman_filter_notes.md', 'Notes', 'kalman filter estimate position state noisy measurement sensor predict notes', 'The filter guesses the next position, then corrects it with the sensor.'],
    ['raft_consensus.md', 'Notes', 'raft consensus server leader log replicated distributed notes agree', 'One server is the leader. It copies its log to the others.'],
    ['grocery_list.txt', 'Notes', 'grocery shopping food milk eggs rice buy list', 'Milk, eggs, rice, onions.'],
    ['drone_project_report.docx', 'College', 'drone quadcopter position where flight gps sensor report project kalman filter', 'The drone works out its position from GPS and the motion sensor.'],
    ['lab_report_final.docx', 'College', 'lab report pendulum physics period experiment', 'We measured the period of the pendulum for five lengths.'],
    ['rental_agreement.pdf', 'Home', 'rent rental flat house lease tenant landlord deposit agreement contract', 'This agreement is between the landlord and the tenant for the flat on the second floor.'],
    ['trip_budget.xlsx', 'Home', 'trip travel holiday budget money cost train hostel', 'Train 1,240. Hostel, three nights, 2,700.'],
    ['pancake_recipe.md', 'Home', 'pancake recipe breakfast cooking cook food flour eggs milk', 'Mix the flour, eggs and milk. Let it rest for ten minutes.'],
    ['Screenshot 2026-11-20.png', 'Downloads', 'invoice 4471 keyboard repair bill total due money', 'Invoice 4471. Keyboard repair. Total due 850.'],
    ['router_setup.txt', 'Downloads', 'router wifi wireless internet network password channel setup', 'Open the router page and choose a new wifi password.'],
    ['meeting_notes.docx', 'Downloads', 'meeting club event plan date people', 'The club meets again on the 14th to plan the event.'],
    ['course_outline.pdf', 'Downloads', 'course outline week signals sampling college exam', 'Week 4: signals and sampling. The exam is in week 12.'],
  ];
  const IDEAS = ['how the drone knows where it is', 'invoice 4471', 'the flat contract'];
  const root = document.getElementById('sim'), out = root.querySelector('.out'), chips = root.querySelector('.chips'), input = root.querySelector('input');
  const esc = s => s.replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  let files, found = [], plan = null, done = null;

  const show = html => { out.innerHTML = html; };
  const tip = (text, ideas) => { chips.innerHTML = `<p>${esc(text)}</p>` + ideas.map(i => `<button type="button">${esc(i)}</button>`).join(''); };
  const more = () => tip('Now ask for a change', ['move it to Archive', 'rename it to found-it', 'delete it']);

  const STOP = new Set('a an the my me i of for to in on at is it its was were are that this those with about from and or how what where which find show search file files document documents some any please knows know works out something'.split(' '));
  const stem = w => w.replace(/(ies)$/, 'y').replace(/(es|s|ing|ed)$/, '');
  function search(text) {
    const words = text.toLowerCase().replace(/[^\w\s]/g, ' ').split(/\s+/).filter(w => w && !STOP.has(w)).map(stem);
    if (/\bwhere\b/i.test(text)) words.push('position');
    found = files.map(f => {
      const own = f.words.split(' ').map(stem), name = f.name.toLowerCase();
      return { f, n: words.filter(w => own.includes(w) || w.length > 3 && own.some(o => o.startsWith(w))).length + words.filter(w => w.length > 2 && name.includes(w)).length / 2 };
    }).filter(r => r.n).sort((a, b) => b.n - a.n).filter((r, _, all) => r.n >= all[0].n / 2).slice(0, 4).map(r => r.f);
    if (!found.length) { show(`<b>Nothing found for “${esc(text)}”</b><p>There are only 12 files here. Try one of the ideas.</p>`); return tip('One of these will work', [...IDEAS.slice(1), 'wifi password']); }
    const [best, ...rest] = found;
    show(`<b>${esc(best.name)}</b><small>${esc(best.dir)}</small><p>“${esc(best.text)}”</p>` + (rest.length ? `<ul>${rest.map(f => `<li>${esc(f.name)}<small>${esc(f.dir)}</small></li>`).join('')}</ul>` : ''));
    more();
  }
  function ask(title, verb, from, to, run, back) {
    plan = { run, back, title };
    show(`<b>${esc(title)}</b><p class="fine">Nothing has changed yet.</p><p>${esc(from)}<br>→ ${esc(to)}</p><div class="do"><button class="btn small" type="button" data-do="yes">${verb}</button><button class="btn quiet small" type="button" data-do="no">Cancel</button></div>`);
    tip('It waits for you. Click the button, or cancel', []);
  }
  function change(text) {
    const f = found[0], at = f && files.indexOf(f); let m;
    if (/^(undo)\b/i.test(text)) return undo(), true;
    if (!/^(move|put|rename|delete|remove)\b/i.test(text)) return false;
    if (!f || at < 0) { show('<b>Which file?</b><p>Search for a file first, then say what to do with it.</p>'); return tip('Try one of these', IDEAS), true; }
    const here = `${f.dir}\\${f.name}`;
    if ((m = text.match(/^(?:move|put)\s+.*?\b(?:in)?to\s+(?:the\s+)?([\w .-]{1,30})$/i))) {
      const to = m[1].trim(), from = f.dir;
      if (to.toLowerCase() === from.toLowerCase()) { show(`<b>${esc(f.name)} is already in ${esc(from)}</b><p>Nothing was changed.</p>`); return more(), true; }
      ask(`Move ${f.name} to ${to}`, 'Move', here, `${to}\\${f.name}`, () => { f.dir = to; }, () => { f.dir = from; });
    } else if ((m = text.match(/^rename\s+.*?\bto\s+([\w .()-]{1,40})$/i))) {
      const old = f.name, name = /\.\w{2,4}$/.test(m[1]) ? m[1] : m[1].trim() + old.slice(old.lastIndexOf('.'));
      if (files.some(o => o.dir === f.dir && o.name.toLowerCase() === name.toLowerCase())) { show(`<b>${esc(name)} is already there</b><p>Syami never replaces a file. Nothing was changed.</p>`); return more(), true; }
      ask(`Rename ${old}`, 'Rename', here, `${f.dir}\\${name}`, () => { f.name = name; }, () => { f.name = old; });
    } else if (/^(delete|remove)\b/i.test(text)) ask(`Delete ${f.name}`, 'Move to the Recycle Bin', here, 'Recycle Bin', () => { files.splice(files.indexOf(f), 1); }, () => { files.splice(at, 0, f); });
    else { show('<b>Where to?</b><p>Say it like this: move it to Archive.</p>'); more(); }
    return true;
  }
  function yes() {
    const job = plan; plan = null; job.run(); done = job;
    show(`<b>Done: ${esc(job.title)}</b><p>You can undo it. In the app, for 30 days.</p><div class="do"><button class="btn small" type="button" data-do="undo">Undo</button></div>`); tip('Or look for another file', IDEAS);
  }
  function undo() {
    if (!done) show('<b>Nothing to undo</b><p>Change something first.</p>');
    else { done.back(); show(`<b>Undone: ${esc(done.title)}</b><p>The file is back where it was.</p>`); done = null; }
    tip('Look for another file', IDEAS);
  }
  function send(text) { text = text.trim().replace(/[.!?]+$/, ''); if (!text) return; plan = null; if (!change(text)) search(text); }

  root.querySelector('form').onsubmit = e => { e.preventDefault(); send(input.value); input.select(); };
  chips.onclick = e => { const b = e.target.closest('button'); if (b) { input.value = b.textContent; send(b.textContent); } };
  out.tabIndex = -1; out.style.outline = 'none';
  out.onclick = e => {
    const b = e.target.closest('[data-do]'); if (!b) return; const what = b.dataset.do;
    if (what === 'yes') yes(); else if (what === 'undo') undo(); else { plan = null; show('<b>Cancelled</b><p>Nothing was changed.</p>'); more(); }
    (out.querySelector('button') || out).focus({ preventScroll: true });
  };
  files = START.map(([name, dir, words, text]) => ({ name, dir, words, text }));
  input.value = IDEAS[2]; search(IDEAS[2]); tip('You can also try', IDEAS.slice(0, 2).concat('move it to Archive'));
})();
