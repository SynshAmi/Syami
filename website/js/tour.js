/* The guided tour. The gallery in the page is the content; this adds a stage where Syami points at parts of the same
   screenshots. Boxes are [x, y, width, height] in screenshot pixels (1385 x 760); `m` is the closer crop for phones. */
(() => {
  const $ = id => document.getElementById(id), line = (first, count, w = 1360, x = 0) => [x + 4, 60 + first * 23 - 4, w, count * 23 + 6];
  const CLI = [
    ['Start', 'start', [
      ['Hello from in here', 'This is me at work: a terminal window and a line to type on. No menus to learn. Type syami lockin and I turn up.', null, 'happy', null, [0, 70, 620, 330]],
      ['Only the folders you pick', 'I look after folders you choose, and nothing else. This one is called Hoard. It has 20 files, all read and ready.', [6, 336, 1024, 94], 'look', 'folder', [6, 312, 640, 150]]]],
    ['Find', 'find', [
      ['Say what it was about', 'You don’t need the file’s name. Describe it, and I list what fits, best first, with how sure I am.', line(0, 9, 1100), 'curious', 'lens', line(0, 9, 640)],
      ['Ask me why', 'Type “what matches?” to see the passage. The report never says “where it is”, but “its own position” was hint enough.', line(9, 10), 'idle', 'lens', line(9, 10, 640)]]],
    ['Pictures and dates', 'pictures-dates', [
      ['Words inside a picture', 'The invoice number was only in a screenshot. Windows’ own text recognition reads it, and I search it. See “OCR text” on the right.', line(0, 8, 1215), 'curious', 'lens', line(0, 8, 640, 580)],
      ['Dates the way you say them', '“Last year” is enough. The Understood line shows how I read you, so you can tell if I got it wrong.', line(8, 9, 1085), 'idle', 'page', line(8, 9, 640)]]],
    ['Preview', 'preview', [
      ['First, the plan', 'Ask for a change and I show each step: make this folder, move that file, from here to there. So far nothing has moved.', line(11, 6, 990), 'look', 'folder', line(11, 6, 640)],
      ['Then your word', 'Only yes runs it. Anything else, and I drop the plan.', line(18, 1, 745), 'curious', null, line(16, 4, 640)]]],
    ['Undo', 'undo', [
      ['Done, and written down', 'You said yes, so I moved it. I record every step before I take it, in case the power goes out.', line(8, 6, 1020), 'happy', null, line(8, 6, 640)],
      ['Changed your mind?', 'Type /undo. That gets a preview and a yes too. It works for 30 days, unless something has taken the file’s old place.', line(14, 12, 990), 'look', 'folder', line(14, 12, 640)]]],
    ['Sort', 'sort', [
      ['That one folder', 'Everyone has a Downloads folder like this. I can sort it by type, extension, year, month or size, and you see where every file would go.', line(0, 16, 1275), 'annoyed', 'folder', line(0, 16, 700)]]],
    ['Rename', 'rename', [
      ['Better names, all at once', 'Three pictures become Scan 01, 02 and 03. I can also add a date or a prefix, or swap a word. Old name and new name, side by side.', line(10, 12, 1330), 'idle', 'page', line(10, 12, 700)]]],
    ['Duplicates', 'duplicates', [
      ['Twins', 'I compare what’s inside, not the names. I keep the oldest copy and list the extras. What you do with them is up to you.', line(0, 10, 1330), 'curious', 'lens', line(0, 10, 700)]]],
    ['Status', 'status', [
      ['Where things stand', 'Ask /status any time. It shows what’s ready, what I’m doing and how much space I take.', line(0, 7, 680), 'idle', 'page', line(0, 7, 640)],
      ['And no language model', 'See? Not installed. Everything up to here ran without one. The last two stops are extras you can add.', line(10, 3), 'proud', null, line(10, 3, 640)]]],
    ['Photos', 'photos', [
      ['Photos, by what they show', 'With the visual model added, I look at the picture itself. These names say nothing, yet I found the lakes. Best match first; lower down I may be guessing.', line(0, 9, 960), 'curious', 'lens', line(0, 9, 640)]]],
    ['Own words', 'language', [
      ['Ask it your way', 'With the language model added, I read looser requests. This one is Hinglish. “Read as” shows what I understood.', line(9, 3, 660), 'idle', 'page', line(9, 3, 660)],
      ['Same rule as before', 'The model only works out what you meant; it can’t touch a file. You still see the plan, and nothing moves without your yes. Now you try.', line(12, 14, 1290), 'proud', 'folder', line(12, 14, 700)]]],
  ];
  const box = ([x, y, w, h], close = [x, y, Math.min(w, 560), h]) => [[x, y, w, h], close];
  const DESKTOP = [
    ['Home', 'd-home', [
      ['Welcome in', 'This is me in a window of my own. It opens at my hoard, and every workspace has a door. Go on, pick one.', box([280, 429, 396, 48], [240, 200, 860, 520]), 'happy', null]]],
    ['Overview', 'd-overview', [
      ['What you’ve got', 'Every file, counted by type. Choose a type and I list those files. This workspace is called Hoard and has 30 invented files.', box([266, 314, 702, 225]), 'look', 'folder'],
      ['Ask up here', 'The search box is on every page. Ctrl K gets you there from anywhere.', box([266, 64, 702, 56]), 'curious', 'lens']]],
    ['Search', 'd-search', [
      ['Say what it was about', 'You don’t need the file’s name. My best match comes with the passage that fits, so you can see why.', box([266, 174, 717, 150]), 'curious', 'lens'],
      ['One tab for each search', 'The other matches are below, best first. Look at something else and come back: this list stays in its tab.', box([266, 342, 717, 108]), 'idle', 'lens']]],
    ['Folders', 'd-folders', [
      ['Your folders, as they are', 'Unfold them like in File Explorer. Filter by name, by extension or by part of a path.', box([266, 187, 702, 540]), 'idle', 'folder']]],
    ['Attach', 'd-attach', [
      ['Hand me the file', 'Attach one file, a few or a whole list. Then tell me what to do. What you attach is what I use, and nothing else.', box([1026, 570, 347, 152], [1020, 540, 360, 200]), 'look', 'page']]],
    ['Preview', 'd-preview', [
      ['First, the plan', 'Make this folder, move that file, from here to there. So far nothing has moved.', box([266, 178, 717, 98]), 'look', 'folder'],
      ['Then your word', 'Only this button runs it. Say no, and I drop the plan.', box([266, 364, 330, 58], [250, 330, 380, 110]), 'curious', null]]],
    ['Undo', 'd-history', [
      ['Changed your mind?', 'Everything I changed in the last 30 days, here or in the terminal. Undo gets a preview and a yes, too.', box([266, 140, 717, 55]), 'happy', 'folder']]],
    ['Themes', 'd-themes', [
      ['Files that belong together', 'I read what’s inside and group what’s alike: recipes with recipes, rent with rent. It’s a guess. Hide a group if you don’t need it.', box([266, 560, 702, 143]), 'proud', 'page']]],
    ['Status', 'd-status', [
      ['Where things stand', 'What’s ready, what search can do and how much space I take. It’s all in the settings. Now you try.', box([266, 98, 702, 640], [266, 98, 560, 330]), 'idle', 'page']]],
  ].map(([name, file, beats]) => [name, file, beats.map(([title, text, [whole, close], mood, prop]) => [title, text, whole, mood, prop, close])]);
  let TOUR, BEATS;
  const stage = $('stage'), screen = $('screen'), pan = $('pan'), shot = $('shot'), spot = $('spot'), gallery = $('gallery'), next = $('tour-next'), back = $('tour-back');
  const modes = $('tour-mode'), pet = SyamiDragon($('tour-pet'));
  const alts = Object.fromEntries([...gallery.querySelectorAll('img')].map(i => [i.getAttribute('src'), i.alt]));
  let at = 0;

  let stops;
  function load(ui) {
    TOUR = ui === 'desktop' ? DESKTOP : CLI; BEATS = TOUR.flatMap(([, , beats], stop) => beats.map(beat => ({ stop, beat })));
    $('stops').innerHTML = TOUR.map(([name], i) => `<li><button type="button" data-stop="${i}">${name}</button></li>`).join('');
    stops = [...$('stops').children]; show(0, false);
  }

  const small = matchMedia('(max-width: 700px)');
  function place() {                                      // pan and zoom so the box being talked about fills the screen
    const [, , box, , , close] = BEATS[at].beat, w = screen.clientWidth, h = screen.clientHeight, phone = small.matches, fit = w / 1385;
    if (!w) return;
    const [x, y, bw, bh] = phone ? close : box || [0, 0, 1385, 480];
    if (phone) {                                          // large enough to read; the rest of each line is a swipe away
      const s = Math.max(.5, Math.min(.8, h / (bh + 16)));
      pan.style.width = 1385 * s + 'px'; pan.style.transform = `translateY(${Math.min(0, Math.max(h - 760 * s, h / 2 - (y + bh / 2) * s))}px)`;
      screen.scrollLeft = Math.max(0, (x - 8) * s); return spot.classList.add('off');
    }
    screen.scrollLeft = 0; pan.style.width = '';
    const k = Math.min(1.45, Math.max(1, Math.min(w / (bw + 50), h / (bh + 60)) / fit)), s = k * fit;
    const clamp = (v, size, view) => size <= view ? (view - size) / 2 : Math.min(0, Math.max(view - size, v));
    pan.style.transform = `translate(${clamp(w / 2 - (x + bw / 2) * s, 1385 * s, w)}px,${clamp(h / 2 - (y + bh / 2) * s, 760 * s, h)}px) scale(${k})`;
    spot.classList.toggle('off', !box);
    if (box) Object.assign(spot.style, { left: box[0] / 13.85 + '%', top: box[1] / 7.6 + '%', width: box[2] / 13.85 + '%', height: box[3] / 7.6 + '%' });
  }
  function show(i, moved = true) {
    at = Math.max(0, Math.min(BEATS.length - 1, i));
    const { stop, beat: [title, text, , mood, prop] } = BEATS[at], src = `assets/shots/${TOUR[stop][1]}.webp`, bubble = $('tour-bubble');
    if (shot.getAttribute('src') !== src) { shot.src = src; shot.alt = alts[src] || ''; }
    $('tour-title').textContent = title; $('tour-text').textContent = text;
    if (moved) { bubble.classList.remove('pop'); void bubble.offsetWidth; bubble.classList.add('pop'); pet.prop(prop); mood === 'idle' ? pet.set('idle') : pet.react(mood, 1800); }
    stops.forEach((li, j) => { li.classList.toggle('done', j < stop); const b = li.firstChild; j === stop ? b.setAttribute('aria-current', 'step') : b.removeAttribute('aria-current'); });
    const strip = $('stops'), li = stops[stop]; if (strip.scrollWidth > strip.clientWidth) strip.scrollTo({ left: li.offsetLeft - strip.clientWidth / 2 + li.clientWidth / 2, behavior: 'smooth' });
    back.disabled = at === 0; next.textContent = at === BEATS.length - 1 ? 'Try it yourself' : 'Next';
    place();
    const ahead = BEATS[at + 1]; if (ahead && ahead.stop !== stop) new Image().src = `assets/shots/${TOUR[ahead.stop][1]}.webp`;
  }
  next.onclick = () => { if (at === BEATS.length - 1) { $('try').scrollIntoView(); const i = document.querySelector('.entry input'); if (i) i.focus({ preventScroll: true }); } else show(at + 1); };
  back.onclick = () => show(at - 1);
  $('stops').onclick = e => { const b = e.target.closest('button'); if (b) show(BEATS.findIndex(x => x.stop === +b.dataset.stop)); };
  stage.addEventListener('keydown', e => { if (e.key === 'ArrowRight') { e.preventDefault(); show(at + 1); } if (e.key === 'ArrowLeft') { e.preventDefault(); show(at - 1); } });
  function mode(free) { stage.hidden = free; gallery.hidden = !free; for (const b of modes.children) b.setAttribute('aria-pressed', String((b.dataset.mode === 'free') === free)); if (!free) place(); }
  modes.onclick = e => { const b = e.target.closest('button'); if (b) mode(b.dataset.mode === 'free'); };
  modes.hidden = false; load(SyamiChoice.now); mode(false); SyamiChoice.heard(load); new ResizeObserver(place).observe(screen);
})();
