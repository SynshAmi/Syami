/* The guided tour. The gallery in the page is the content; this adds a stage where Syami points at parts of the same
   screenshots. Boxes are [x, y, width, height] in screenshot pixels (1385 x 760); `m` is the closer crop for phones. */
(() => {
  const $ = id => document.getElementById(id), line = (first, count, w = 1360, x = 0) => [x + 4, 60 + first * 23 - 4, w, count * 23 + 6];
  const TOUR = [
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
  const BEATS = TOUR.flatMap(([, , beats], stop) => beats.map(beat => ({ stop, beat })));
  const stage = $('stage'), screen = $('screen'), pan = $('pan'), shot = $('shot'), spot = $('spot'), gallery = $('gallery'), next = $('tour-next'), back = $('tour-back');
  const modes = document.querySelector('.switch'), pet = SyamiDragon($('tour-pet'));
  const alts = Object.fromEntries([...gallery.querySelectorAll('img')].map(i => [i.getAttribute('src'), i.alt]));
  let at = 0;

  $('stops').innerHTML = TOUR.map(([name], i) => `<li><button type="button" data-stop="${i}">${name}</button></li>`).join('');
  const stops = [...$('stops').children];

  function place() {                                      // pan and zoom so the box being talked about fills the screen
    const [, , box, , , close] = BEATS[at].beat, w = screen.clientWidth, h = screen.clientHeight, phone = w < 560, fit = w / 1385;
    if (!w) return;
    const [x, y, bw, bh] = phone ? close : box || [0, 0, 1385, 480];
    const k = phone ? Math.min(w / (bw + 16), h / (bh + 16)) / fit : Math.min(1.45, Math.max(1, Math.min(w / (bw + 50), h / (bh + 60)) / fit)), s = k * fit;
    const clamp = (v, size, view) => size <= view ? (view - size) / 2 : Math.min(0, Math.max(view - size, v));
    pan.style.transform = `translate(${clamp(w / 2 - (x + bw / 2) * s, 1385 * s, w)}px,${clamp(h / 2 - (y + bh / 2) * s, 760 * s, h)}px) scale(${k})`;
    spot.classList.toggle('off', !box || phone);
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
  modes.hidden = false; mode(false); show(0, false); new ResizeObserver(place).observe(screen);
})();
