/* Guided setup: one step at a time, in the tour's stage. The written version in the page is the full content and works
   without this file. The "see" lines quote Syami's own setup.cmd, tools/setup_syami.py, tools/install_python.ps1,
   tools/install_desktop.ps1 and
   interface/onboarding.py: recheck them when those change. */
(() => {
  const $ = id => document.getElementById(id);
  const link = which => document.querySelector(`[data-download="${which}"]`).href, named = url => url.split('/').pop(), zip = link('cli'), file = named(zip), app = link('desktop');
  const see = (html, title = 'You should see') => `<div class="see"><span>${title}</span>${html}</div>`, lines = text => see(`<pre>${text}</pre>`);
  const STEPS = [
    ['Your PC', 'First, a quick look', 'Nothing fancy needed. If this sounds like your PC, we’re good to go.', 'look', 'lens', `
      <h3>Check your PC</h3>
      <dl class="needs"><div><dt>Windows</dt><dd>10 or 11, 64-bit</dd></div><div><dt>Memory</dt><dd>8 GB. No graphics card needed.</dd></div>
      <div><dt>Free disk space</dt><dd>About 11 GB. I take 0.6 GB, and I stop reading files when less than 10 GB is left.</dd></div>
      <div><dt>Python 3.12</dt><dd>If you don’t have it, setup offers to install it.</dd></div><div><dt>Internet</dt><dd>Only to set up and update</dd></div></dl>
      <p>Not sure? Open Windows <b>Settings</b>, then <b>System</b> and <b>About</b>.</p>`],
    ['Download', 'Grab my ZIP', 'One file, 84 MB. I’m small for a dragon.', 'happy', 'folder', `
      <h3>Download Syami</h3>
      <a class="btn" href="${zip}" target="_blank" rel="noopener noreferrer">Download Syami 1.0.0</a>
      <p>If you’re on the GitHub page instead, take the file with this exact name. You don’t want the ones called “Source code”.</p>
      ${see(`<pre>${file}</pre><p>in your Downloads folder</p>`)}`],
    ['Unzip', 'Pick me a home', 'Somewhere you won’t move it. If you do, just run setup again from the new place.', 'curious', 'folder', `
      <h3>Unzip it</h3>
      <ol><li>Right-click the ZIP and choose <b>Properties</b>. If there’s an <b>Unblock</b> box, tick it. Choose <b>OK</b>.</li>
      <li>Right-click the ZIP again and choose <b>Extract All</b>.</li>
      <li>Choose <b>Browse</b>, pick <b>Documents</b>, then <b>Extract</b>.</li></ol>
      ${see('<pre>Documents\\syami-1.0.0</pre><p>with <code>setup.cmd</code> inside. Windows may show it as just “setup”.</p>')}`],
    ['Run setup', 'Now wake me up', 'I check your PC, then fetch what I need. The second step is the slow one, so go and get a drink.', 'proud', null, `
      <h3>Run setup.cmd</h3>
      <ol><li>Open the <code>syami-1.0.0</code> folder.</li><li>Double-click <code>setup.cmd</code>.</li>
      <li>If Windows asks whether to run it, choose <b>Run</b>.</li><li>Leave the window open. It downloads about 150 MB.</li></ol>
      ${lines('1. Checking this computer\n2. Syami\'s components\n  installing them (about 0.5 GB; this takes a few minutes the first time)')}`],
    ['Answer', 'I’ll ask a few things', 'Type the answer and press Enter. You might not get all of these. I skip what you already have.', 'look', 'page', `
      <h3>Answer its questions</h3>
      <dl class="asks"><div><dt>Install Python 3.12.10 now?</dt><dd>Type <b>yes</b>. It comes from python.org and leaves any other Python alone.</dd></div>
      <div><dt>Install uv now?</dt><dd>Type <b>yes</b>. It’s the tool that installs the rest.</dd></div>
      <div><dt>Add it?</dt><dd>Type <b>yes</b>, so you can start me from any terminal.</dd></div>
      <div><dt>Install it now?</dt><dd>Asked twice, for the <a href="#s-models">optional extras</a>. Press <b>Enter</b> to skip.</dd></div></dl>
      ${lines('Setup complete.')}`],
    ['Start', 'Say the words', 'It has to be a new window. The old ones haven’t heard of me yet.', 'happy', null, `
      <h3>Start Syami</h3>
      <ol><li>Open the Start menu, type <b>PowerShell</b> and press Enter.</li><li>Type this and press Enter:</li></ol>
      <pre class="cmd"><code>syami lockin</code></pre>
      <p>Or double-click <code>syami.cmd</code> in my folder. Windows may show it as just “syami”. “setup” is only for installing.</p>
      ${lines('Welcome to Syami. Let\'s set up your first workspace.\nWhich files should I get ready for searching?')}`],
    ['First folder', 'Show me a folder', 'Start with one you know well. Then ask me for something in it. That’s it, you’re all set.', 'proud', 'folder', `
      <h3>Choose what it can read</h3>
      <ol><li>Press Enter on <b>Specific folders</b> and pick one in the window that opens.</li><li>Choose <b>That’s all</b>, or add another folder.</li><li>Press Enter to leave nothing out, or choose files and folders I shouldn’t read.</li>
      <li>Give it a name, such as College.</li><li>Type <b>yes</b>. Nothing is read before that.</li></ol>
      ${lines('Workspace College created. Preparing 120 files for search; you can search right away.')}
      <p>Now type something you remember about a file, or <a href="#learn">learn the commands</a> with me.</p>`],
  ];
  // the Desktop app: the same steps, with what is different about them
  const DESKTOP = STEPS.map(s => [...s]);
  DESKTOP[0][5] = DESKTOP[0][5].replace('<div><dt>Internet', '<div><dt>Microsoft Edge</dt><dd>Part of Windows. I use it to draw my window, and nothing else.</dd></div><div><dt>Internet');
  DESKTOP[1] = ['Download', 'Grab my ZIP', 'One file, 84 MB. I’m small for a dragon.', 'happy', 'folder', `
      <h3>Download Syami Desktop</h3>
      <a class="btn" href="${app}" target="_blank" rel="noopener noreferrer">Download Syami Desktop 1.0.0</a>
      <p>If you’re on the GitHub page instead, take the file with this exact name. The one without “Desktop” is the command line.</p>
      ${see(`<pre>${named(app)}</pre><p>in your Downloads folder</p>`)}`];
  DESKTOP[2] = ['Unzip', 'Open the box', 'Anywhere will do. You can throw the box away once I’ve moved in.', 'curious', 'folder', `
      <h3>Unzip it</h3>
      <ol><li>Right-click the ZIP and choose <b>Properties</b>. If there’s an <b>Unblock</b> box, tick it. Choose <b>OK</b>.</li>
      <li>Right-click the ZIP again, choose <b>Extract All</b>, then <b>Extract</b>.</li></ol>
      ${see('<p>a Syami folder with <code>install-desktop.cmd</code> inside. Windows may show it as just “install-desktop”.</p>')}`];
  DESKTOP[3] = ['Install', 'Now let me in', 'No typing. A small window, two boxes to tick and a button.', 'proud', null, `
      <h3>Run install-desktop.cmd</h3>
      <ol><li>Double-click <code>install-desktop.cmd</code>. If Windows asks whether to run it, choose <b>Run</b>.</li>
      <li>Tick the shortcuts you want.</li><li>Choose <b>Install</b>.</li></ol>
      ${see('<p>Install Syami Desktop for your Windows account</p>')}`];
  DESKTOP[4] = ['Wait', 'Give me a few minutes', 'I check your PC, then fetch what I need. Go and get a drink.', 'look', 'page', `
      <h3>Let it finish</h3>
      <p>It downloads about 150 MB. If Python 3.12 is missing, that comes from python.org and leaves any other Python alone.</p>
      <p>If something goes wrong, it says why. <b>Try again</b> carries on where it stopped.</p>
      ${see('<p>Syami Desktop is ready.</p>')}`];
  DESKTOP[5] = ['Start', 'Come on in', 'No commands. I’m in the Start menu like everyone else.', 'happy', null, `
      <h3>Open Syami</h3>
      <ol><li>Choose <b>Open Syami</b>. Next time, open the Start menu, type <b>Syami</b> and press Enter.</li></ol>
      ${see('<p>My home, with me in it, and a button: <b>Set up a workspace</b>.</p>')}`];
  DESKTOP[6][5] = `
      <h3>Choose what it can read</h3>
      <ol><li>Choose <b>Set up a workspace</b>, then <b>Choose a folder</b>. You can add more.</li><li>Give it a name, such as College.</li>
      <li>Choose <b>Create workspace</b>. Nothing is read before that.</li></ol>
      ${see('<p>The overview of your workspace, filling up as I read. You can search right away.</p>')}
      <p>Close the window early, and I ask whether to finish in the background. Next, <a href="#learn">look around the app</a> with me.</p>`;
  let now = STEPS;
  const walk = $('walk'), written = $('written'), modes = $('setup-mode'), card = $('step-card'), bubble = $('step-bubble'), next = $('step-next'), back = $('step-back'), pet = SyamiDragon($('step-pet'));
  let at = 0;
  $('step-stops').innerHTML = STEPS.map(([name], i) => `<li><button type="button" data-step="${i}">${name}</button></li>`).join('');
  const stops = [...$('step-stops').children];
  // every card is in the page from the start, so the Copy buttons in site.js reach them too
  card.innerHTML = [...STEPS, ...DESKTOP].map(s => `<div hidden>${s[5]}</div>`).join('');

  function show(i, moved = true) {
    at = Math.max(0, Math.min(STEPS.length - 1, i)); const [, title, text, mood, prop] = now[at], page = now === DESKTOP ? STEPS.length + at : at;
    [...card.children].forEach((c, j) => { c.hidden = j !== page; });
    $('step-title').textContent = title; $('step-text').textContent = text;
    stops.forEach((li, j) => { li.classList.toggle('done', j < at); const b = li.firstChild; j === at ? b.setAttribute('aria-current', 'step') : b.removeAttribute('aria-current'); });
    const strip = $('step-stops'), li = stops[at]; if (strip.scrollWidth > strip.clientWidth) strip.scrollTo({ left: li.offsetLeft - strip.clientWidth / 2 + li.clientWidth / 2, behavior: 'smooth' });
    back.disabled = at === 0; next.disabled = at === STEPS.length - 1;
    if (!moved) return;
    bubble.classList.remove('pop'); void bubble.offsetWidth; bubble.classList.add('pop'); pet.prop(prop); pet.react(mood, 1800);
    const top = walk.getBoundingClientRect().top; if (top < 80) scrollBy({ top: top - 90 });   // a new step starts at its top
  }
  next.onclick = () => { const held = document.activeElement === next; show(at + 1); if (held && next.disabled) back.focus({ preventScroll: true }); };
  back.onclick = () => { const held = document.activeElement === back; show(at - 1); if (held && back.disabled) next.focus({ preventScroll: true }); };
  $('step-stops').onclick = e => { const b = e.target.closest('button'); if (b) show(+b.dataset.step); };
  function mode(free) { walk.hidden = free; written.hidden = !free; for (const b of modes.children) b.setAttribute('aria-pressed', String((b.dataset.mode === 'free') === free)); }
  modes.onclick = e => { const b = e.target.closest('button'); if (b) mode(b.dataset.mode === 'free'); };

  // a link to a written step or to a closed help topic opens it first
  function reveal(hash) { const el = /^#s-[a-z]+$/.test(hash) && document.querySelector(hash); if (!el) return; if (written.contains(el)) mode(true); else if (el.tagName === 'DETAILS') el.open = true; return el; }
  document.addEventListener('click', e => { const a = e.target.closest('a[href^="#s-"]'); if (a) reveal(a.getAttribute('href')); });
  addEventListener('hashchange', () => { const el = reveal(location.hash); if (el) el.scrollIntoView(); });
  const load = ui => { now = ui === 'desktop' ? DESKTOP : STEPS; show(at, false); };
  modes.hidden = false; mode(false); load(SyamiChoice.now); SyamiChoice.heard(load); const el = reveal(location.hash); if (el) el.scrollIntoView();
})();
