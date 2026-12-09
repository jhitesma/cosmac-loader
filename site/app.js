/* The pages' behaviour.  One script for all four pages, because they share
   state (host, options, EF lines, the program, marks) through localStorage
   and most of the rendering; <body data-page> says which parts exist. */
{
const PAGE = document.body.dataset.page;
const ALL = window.LOADER_DATA || {};
const W = ALL.web, FW = ALL.firmware;
const LD = W ? Loader.makeLoader(W) : null;
const NAMES = {'avi-elf-ii':'AVI ELF II','pe-elf':'PE Elf','membership-card':'Membership Card'};
const $ = id => document.getElementById(id);
const esc = s => String(s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const h2 = b => b.toString(16).toUpperCase().padStart(2,'0');
const h4 = n => n.toString(16).toUpperCase().padStart(4,'0');
const bits = b => { const s = b.toString(2).padStart(8,'0'); return s.slice(0,4)+' '+s.slice(4); };
const hexOf = a => Array.from(a, h2).join('');
const store = {get(k,d){try{return localStorage.getItem(k)??d}catch(e){return d}},set(k,v){try{localStorage.setItem(k,v)}catch(e){}}};
const HOSTS = W ? Object.keys(W.hosts) : [];

// Marks are kept per page under the names the single-page version used, so
// a place kept before the split survives it.
const VIEW = {bootstrap: 'loader', program: 'code'}[PAGE] || '';
let host = store.get('cl-host','avi-elf-ii'); if (!HOSTS.includes(host)) host = HOSTS[0] || '';
let fs = +store.get('cl-fs',30) || 30;
let mark = VIEW ? +store.get('cl-mark-'+VIEW,-1) : -1;
let program = {segs: [], errors: []};
// Bytes flagged as keyed in wrong, by address: a read-back pass finds them,
// and the next pass through memory stops to fix them.
let flags = new Set(); try { flags = new Set(JSON.parse(store.get('cl-flags-'+VIEW,'[]'))); } catch (e) {}
const saveFlags = () => store.set('cl-flags-'+VIEW, JSON.stringify([...flags]));
const cellAddr = k => parseInt(k.querySelector('b').textContent, 16);
function toggleFlag(i){
  const k = allCells()[i]; if (!k) return;
  const a = cellAddr(k);
  if (flags.has(a)) flags.delete(a); else flags.add(a);
  saveFlags(); showMark(false);
}
function clearFlags(){ flags.clear(); saveFlags(); showMark(false); }

/* ---- theme: Solarized light or dark, or follow the system ---- */
const THEMES = ['auto','light','dark'];
function setTheme(t){
  document.documentElement.dataset.theme = t === 'auto' ? '' : t;
  $('theme').textContent = `Theme: ${t}`;
  store.set('cl-theme', t);
}
$('theme').onclick = () => setTheme(THEMES[(THEMES.indexOf(store.get('cl-theme','auto')) + 1) % 3]);
setTheme(store.get('cl-theme','auto'));
document.querySelectorAll('.pages a').forEach(a => { if (a.dataset.page === PAGE) a.setAttribute('aria-current','page'); });

/* ---- options ----
   Set on the Load page, but they shape the bootstrap too (resident, RAM
   top, stage 2 address, clock), so pages without the inputs read the saved
   values instead. */
const OPT_IDS = ['oRun','oRes','oSlow','oRam','oAt','oClk'];
let saved = {}; try { saved = JSON.parse(store.get('cl-opts','{}')) || {}; } catch (e) {}
const optVal = id => { const el = $(id); return el ? (el.type === 'checkbox' ? el.checked : el.value) : (saved[id] ?? ''); };
function loadOpts(){
  for (const id of OPT_IDS) { const el = $(id); if (el && id in saved) { if (el.type === 'checkbox') el.checked = !!saved[id]; else el.value = saved[id]; } }
}
function saveOpts(){
  for (const id of OPT_IDS) saved[id] = optVal(id);
  store.set('cl-opts', JSON.stringify(saved));
}
/* The EF lines are kept per host, not with the other options: they describe
   how a bridge is wired to that machine, and the profiles' defaults differ
   (the Membership Card's data line is /EF1). */
let efs = {}; try { efs = JSON.parse(store.get('cl-ef','{}')) || {}; } catch (e) {}
function renderEf(){
  const p = W && W.hosts[host]; if (!p) return;
  const cur = efs[host] || {};
  const optsFor = (def, v) => ['1','2','3','4'].map(n => `<option value="${n}"${String(v || def) === n ? ' selected' : ''}>${n}${+n === def ? ' (default)' : ''}</option>`).join('');
  document.querySelectorAll('.efC').forEach(el => el.innerHTML = optsFor(p.clock_ef, cur.c));
  document.querySelectorAll('.efD').forEach(el => el.innerHTML = optsFor(p.data_ef, cur.d));
}
document.addEventListener('change', e => {
  const c = e.target.closest('.efC,.efD'); if (!c) return;
  const p = W.hosts[host], cur = efs[host] || {};
  const v = +c.value, key = c.classList.contains('efC') ? 'c' : 'd';
  // Store only a change from the default, so a profile fix still reaches users who never touched it.
  cur[key] = v === (key === 'c' ? p.clock_ef : p.data_ef) ? undefined : v;
  efs[host] = cur; store.set('cl-ef', JSON.stringify(efs));
  renderAll();
});
/* -> {o: options for Loader, bad: [messages]} */
function opts(){
  const bad = [], o = {host};
  const hex = (id, name) => {
    const el = $(id), v = String(optVal(id)).trim();
    if (el) el.classList.remove('bad');
    if (!v) return null;
    if (!/^[0-9a-f]{1,4}$/i.test(v)) { if (el) el.classList.add('bad'); bad.push(`${name}: "${v}" is not a hex address`); return null; }
    return parseInt(v, 16);
  };
  o.run = hex('oRun', 'Run at'); o.ramTop = hex('oRam', 'RAM top'); o.at = hex('oAt', 'Stage 2 at');
  const c = $('oClk'), cv = String(optVal('oClk')).trim(); if (c) c.classList.remove('bad');
  if (cv) { const m = parseFloat(cv); if (!(m > 0 && m <= 10)) { if (c) c.classList.add('bad'); bad.push(`Clock: "${cv}" is not a clock in MHz`); } else o.clockHz = Math.round(m * 1e6); }
  const ef = efs[host] || {};
  if (ef.c) o.clockEf = ef.c;
  if (ef.d) o.dataEf = ef.d;
  o.slow = +optVal('oSlow') || 1;
  o.resident = !!optVal('oRes');
  return {o, bad};
}

/* ---- cells: one per byte, in address order ---- */
function cells(segs){
  let i = 0;
  return segs.map(g => {
    const head = segs.length > 1 || g.addr ? `<h3>${h4(g.addr)}-${h4(g.addr+g.bytes.length-1)} · ${g.bytes.length} bytes</h3>` : '';
    const ks = Array.from(g.bytes, (b,j) => `<div class="k" data-i="${i++}"><b>${h4(g.addr+j)}</b><i>${h2(b)}</i><u>${bits(b)}</u></div>`).join('');
    return head + `<div class="keys">${ks}</div>`;
  }).join('');
}
const allCells = () => [...document.querySelectorAll('.k')];
function showMark(scroll){
  if (!VIEW) return;
  const ks = allCells(), m = mark;
  ks.forEach((k,i) => { k.classList.toggle('on', i === m); k.classList.toggle('done', m >= 0 && i < m); k.classList.toggle('bad', flags.has(cellAddr(k))); });
  const k = ks[m];
  $('where').textContent = (k ? `${k.querySelector('b').textContent}  ${m+1}/${ks.length}` : `${ks.length} bytes`) +
    (flags.size ? `  · ${flags.size} flagged` : '');
  if (k && scroll) k.scrollIntoView({block:'center', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth'});
  store.set('cl-mark-'+VIEW, m);
  renderFixAt();
}
function move(d){
  const n = allCells().length; if (!n) return;
  mark = Math.max(0, Math.min(n-1, mark < 0 ? 0 : mark + d));
  showMark(true);
}

/* ---- the bootstrap for the current host and options ---- */
function keyin(){
  const {o, bad} = opts();
  if (bad.length) return {bad};
  try {
    const k = LD.keyin(o);
    return {...k, o, bytes: o.resident ? LD.resident(k.org) : k.boot};
  } catch (e) { return {bad: [e.message]}; }
}

/* ---- bootstrap page ---- */
function src(raw){
  const i = raw.indexOf(';');
  const code = i < 0 ? raw : raw.slice(0,i), cm = i < 0 ? '' : raw.slice(i);
  const m = code.match(/^(\w+:)?(\s*)(\S+)?(.*)$/);
  let h = m[1] ? `<span class="lb">${esc(m[1])}</span>` : '';
  h += esc(m[2]||'') + (m[3] ? `<span class="op">${esc(m[3])}</span>` : '') + esc(m[4]||'');
  return h + (cm ? `<span class="cm">${esc(cm)}</span>` : '');
}
function listing(rows){
  let hdr = true;
  return rows.map(([a,b,raw]) => {
    const t = raw.trim();
    if (!t) return '<div class="blank"></div>';
    const onlycm = t.startsWith(';');
    if (!onlycm) hdr = false;
    const cls = a ? 'code' : (onlycm ? (hdr ? 'hdr onlycm' : 'onlycm') : '');
    return `<div class="ln ${cls}"><span class="ad">${esc(a)}</span><span class="by">${esc(b)}</span><span class="src">${src(raw)}</span></div>`;
  }).join('');
}
function renderHosts(){
  if (!$('hosts')) return;
  $('hosts').innerHTML = '<span>Host</span>' + HOSTS.map(k =>
    `<button data-h="${esc(k)}" aria-pressed="${k===host}">${esc(NAMES[k]||k)}</button>`).join('');
}
function renderBootstrap(){
  if (PAGE !== 'bootstrap') return;
  const k = keyin();
  $('kerr').innerHTML = (k.bad || []).map(e => `<li>${esc(e)}</li>`).join('');
  if (k.bad) {
    for (const id of ['keys','ksteps','lboot','ls2','wlist','wnotes']) $(id).innerHTML = '';
    for (const id of ['ksub','kres','s2sub','wsub']) $(id).textContent = '';
    $('wdia').innerHTML = '';
    return;
  }
  const h = k.h;
  $('ktitle').textContent = `Key in ${k.bytes.length} bytes at 0000`;
  $('ksub').textContent = k.o.resident
    ? `${h.title}. Stage 2 is already at ${h4(k.org)}: this jumps to it.`
    : `${h.title}. Stage 2 (${k.s2.length} bytes) goes to ${h4(k.org)}.`;
  $('ksteps').innerHTML = h.keyin.map(s => `<li>${esc(s)}</li>`).join('');
  $('keys').innerHTML = cells([{addr:0, bytes:k.bytes}]);
  $('kres').innerHTML = k.o.resident ? '' :
    `Stage 2 still in RAM (battery backup)? Tick “Stage 2 is resident” on the <a href="load.html">Load</a> page and key in only ${hexOf(LD.resident(k.org)).match(/../g).join(' ')}.`;
  $('lboot').innerHTML = listing(LD.listing('bootstrap', h, k.boot, 0));
  $('s2sub').textContent = `loader/stage2.asm at ${h4(k.org)}, inside one page. The bootstrap receives it, or it is already resident.`;
  $('ls2').innerHTML = listing(LD.listing('stage2', h, k.s2, k.org));
  renderWiring(h);
  renderSteps();
  showMark(false);
}

/* ---- wiring: drawn for the lines in use, so it can't disagree with the bootstrap ---- */
function renderWiring(h){
  const pin = W.ef_pin, c = h.clock_ef, d = h.data_ef;
  $('wsub').textContent = `${h.title}: clock on /EF${c} (pin ${pin[c]}), data on /EF${d} (pin ${pin[d]}).`;
  const rows = [
    ['D2', 'clock', `pin ${pin[c]}`, `/EF${c}`, true, false],
    ['D3', 'data', `pin ${pin[d]}`, `/EF${d}`, true, false],
    ['D4', 'Q, optional', 'pin 4', 'Q', false, true],
    ['GND', '', 'pin 20', 'VSS (ground)', false, false],
  ];
  // Plain lines with a zigzag for each resistor: the drawing has to read from across a bench.
  const zig = y => `M300 ${y} h20 l8 -12 l16 24 l16 -24 l16 24 l16 -24 l8 12 h20`;
  let g = `<rect x="20" y="20" width="200" height="260" rx="10"/><rect x="640" y="20" width="200" height="260" rx="10"/>
    <text x="120" y="52" text-anchor="middle" class="t">Arduino</text><text x="740" y="52" text-anchor="middle" class="t">1802</text>`;
  rows.forEach(([ap, what, cp, sig, res, opt], i) => {
    const y = 95 + i * 52;
    g += `<text x="40" y="${y+6}">${ap}</text><text x="820" y="${y+6}" text-anchor="end">${cp}</text>`;
    // Every label sits above its own line, and on resistor rows the name goes
    // over the wire right of the resistor, so nothing reaches the next row.
    const label = `${sig}${what ? ' · ' + what : ''}`, cls = opt ? 'd' : 'r';
    if (res) g += `<line x1="220" y1="${y}" x2="300" y2="${y}"/><path d="${zig(y)}"/><line x1="420" y1="${y}" x2="640" y2="${y}"/>` +
      `<text x="360" y="${y-18}" text-anchor="middle" class="d">1k</text><text x="530" y="${y-10}" text-anchor="middle" class="${cls}">${label}</text>`;
    else g += `<text x="430" y="${y-10}" text-anchor="middle" class="${cls}">${label}</text>` +
      `<line x1="220" y1="${y}" x2="640" y2="${y}"${opt ? ' class="opt"' : ''}/>`;
  });
  $('wdia').innerHTML = `<title id="wdiaT">Wiring: Arduino D2 to 1802 pin ${pin[c]} (/EF${c}), D3 to pin ${pin[d]} (/EF${d}), each through 1k; D4 to Q (optional); ground to ground.</title>` + g;
  $('wlist').innerHTML = h.wiring.map(w => `<li>${esc(w)}</li>`).join('');
  $('wnotes').innerHTML = (h.notes || []).map(n => `<li>${esc(n)}</li>`).join('');
}

/* ---- front-panel steps (program and bootstrap pages) ---- */
const li = a => a.map(s => `<li>${esc(s)}</li>`).join('');
const panelHost = () => { try { return LD.host(host, {}); } catch (e) { return null; } };
// Load mode starts at 0000 on these machines, so a byte's address is also the
// number of presses (memory protect on) it takes to get to it.
const presses = a => a ? `${a} press${a > 1 ? 'es' : ''} before it` : 'no presses before it';
function renderFixAt(){
  const pre = PAGE === 'program' ? 'p' : 'k', el = $(pre+'fixAt'); if (!el) return;
  const c = mark >= 0 ? cellAt(mark) : null;
  el.textContent = !c ? 'Tap the wrong byte to ring it, and this says how many presses come before it.'
    : `The ringed byte is at ${h4(c.addr)}: ${presses(c.addr)}.`;
  // Only flags for bytes on the page: a flag left from an older program means nothing here.
  const shown = new Set(allCells().map(cellAddr));
  const list = [...flags].filter(a => shown.has(a)).sort((a, b) => a - b);
  $(pre+'flags').innerHTML = list.length
    ? `<b>Flagged to fix:</b> ${list.map(a => `${h4(a)} (${presses(a)})`).join(', ')}. <button type="button" class="clr">Clear flags</button>`
    : 'Right-click a byte, or press X on the ringed one, to flag it as wrong; the flags list here with how to reach each one.';
  if (list.length) $(pre+'fixBox').open = true;
}
function renderSteps(){
  if (PAGE !== 'program' && PAGE !== 'bootstrap') return;
  const h = panelHost(); if (!h) return;
  $(PAGE === 'program' ? 'pfix' : 'kfix').innerHTML = li(h.fix);
  if (PAGE === 'program') {
    $('psteps').innerHTML = li([...h.load, ...h.enter]);
    $('prun').innerHTML = li(h.run);
    const segs = program.segs, first = segs[0];
    $('pstart').textContent = !first ? '' :
      (first.addr ? `This program starts at ${h4(first.addr)}, not 0000. To get there, ${h.protect_on} and press ${h.input_key} ${first.addr} times, which steps over bytes without changing them, then ${h.protect_off}. ` : '') +
      (segs.length > 1 ? `It is in ${segs.length} separate blocks: step over each gap the same way (the headings show where each block starts).` : '');
    $('pjump').textContent = first && first.addr
      ? `After a reset the 1802 runs from 0000, where this program has nothing. Unless something else starts it, it needs a jump there: C0 ${h2(first.addr >> 8)} ${h2(first.addr & 0xFF)} at 0000.` : '';
  }
  renderFixAt();
}

/* ---- the program (load and program pages; shared through localStorage) ---- */
function renderProgram(){
  if (!$('src')) return;
  const org = parseInt($('org').value, 16);
  program = Program.parseText($('src').value, Number.isNaN(org) ? 0 : org);
  const r = program;
  $('errs').innerHTML = r.errors.slice(0,8).map(e => `<li>${esc(e)}</li>`).join('') +
    (r.errors.length > 8 ? `<li>and ${r.errors.length-8} more</li>` : '');
  const n = r.segs.reduce((s,g) => s + g.bytes.length, 0);
  $('sum').textContent = n ? `${n} byte${n>1?'s':''} · ${r.segs.map(g => `${h4(g.addr)}-${h4(g.addr+g.bytes.length-1)}`).join(', ')} · sum ${h2(Program.sum8(r.segs))}` : '';
  if ($('segs')) {
    $('segs').innerHTML = n ? cells(r.segs) : `<p class="empty">Nothing to key in yet.</p>`;
    if (mark >= n) mark = -1;
    showMark(false);
  }
  renderSteps();
  renderPlan();
}

/* ---- load page ---- */
function prepared(){
  const {o, bad} = opts();
  if (bad.length) return {bad};
  if (program.errors.length) return {bad: ['Fix the program first (see above).']};
  try { return {prep: LD.prepare({...o, segs: program.segs}), o}; }
  catch (e) { return {bad: [e.message]}; }
}
function renderPlan(){
  if (PAGE !== 'load' || !LD) return;
  const k = keyin(), p = prepared();
  const bad = p.bad && program.segs.length ? p.bad : (k.bad || []);
  $('planErr').innerHTML = bad.map(e => `<li>${esc(e)}</li>`).join('');
  if (p.prep) {
    const {prep, o} = p, n2 = o.resident ? 0 : prep.s2.length;
    $('plan').textContent = `stage 2 ${h4(prep.org)}-${h4(prep.org+prep.s2.length-1)}${o.resident ? ' (resident: not sent)' : ''} · ` +
      `${n2 + prep.recs.length} bytes on the wire, about ${LD.estimateS(prep.tm, n2, prep.recs.length).toFixed(1)} s · ` +
      (o.run != null ? `then runs at ${h4(o.run)}` : 'then Q on when every checksum matches');
  } else $('plan').textContent = program.segs.length ? '' : 'Add a program above.';
  if (k.bad) { $('bootTxt').innerHTML = ''; $('lsteps').innerHTML = ''; $('connW').textContent = ''; }
  else {
    const rows = [];
    for (let i = 0; i < k.bytes.length; i += 8) rows.push(`<div><span>${h4(i)}</span>${Array.from(k.bytes.slice(i,i+8), h2).join(' ')}</div>`);
    $('bootTxt').innerHTML = rows.join('');
    $('bootH').innerHTML = `${esc(k.h.title)}, at 0000. <a href="bootstrap.html#keyin">Large cells, switch patterns and read-back →</a>`;
    $('lsteps').innerHTML = k.h.keyin.map(s => `<li>${esc(s)}</li>`).join('');
    const pin = W.ef_pin, c = k.h.clock_ef, d = k.h.data_ef;
    $('connW').innerHTML = `Wire D2 to /EF${c} (pin ${pin[c]}) and D3 to /EF${d} (pin ${pin[d]}), each through 1k, and join the grounds: <a href="bootstrap.html#wiring">wiring diagram</a>.`;
  }
  $('bSend').disabled = busy || !p.prep || !serialOk;
}

/* ---- serial: connect, send, flash ---- */
const serialOk = !!(LD && Loader.WebPort.supported());
let port = null, br = null, connected = false, busy = false;
function say(kind, text){
  const li = document.createElement('li'); li.className = kind; li.textContent = text;
  const log = $('log'); log.appendChild(li);
  while (log.children.length > 10) log.firstChild.remove();
}
function progress(done, total, what){
  $('prog').hidden = false; $('prog').max = total; $('prog').value = done;
  $('plab').textContent = `${what}: ${done}/${total}`;
}
function setBusy(b){
  busy = b;
  for (const id of ['bConnect','bPort','bFlash']) $(id).disabled = b || !serialOk;
  renderPlan();
}
function setConn(text, ok){
  $('conn').textContent = text; $('conn').style.color = ok ? 'var(--good)' : '';
  $('bConnect').textContent = connected ? 'Reconnect' : 'Connect…';
  $('bPort').hidden = !port;
}
async function pickPort(){
  try { port = await Loader.WebPort.request(); return true; }
  catch (e) { say('info', 'No port chosen.'); return false; }
}
async function connect(){
  if (!port && !await pickPort()) return false;
  setBusy(true);
  try {
    if (br) { await br.close(); }
    connected = false;
    setConn('Opening the port; the Arduino restarts…');
    br = new Loader.Bridge(port, W);
    const r = await br.open();
    if (r.ok) { connected = true; setConn(`Bridge ready: ${r.line}.`, true); return true; }
    await br.close();
    setConn(r.msg + '.');
    say('bad', r.msg + (FW ? '. Flash the firmware below if this is the bridge Arduino.' : '.'));
    if (FW) $('flashBox').open = true;
    return false;
  } catch (e) {
    setConn('Could not open the port.');
    say('bad', `Could not open the port: ${e.message}. Is another program (Arduino IDE, cosmac-load) using it?`);
    return false;
  } finally { setBusy(false); }
}
function initLoad(){
  $('bConnect').onclick = () => connect();
  $('bPort').onclick = async () => { if (br) await br.close(); connected = false; port = null; setConn('Not connected.'); if (await pickPort()) connect(); };
  $('bSend').onclick = async () => {
    const p = prepared(); if (!p.prep) return;
    if (!connected && !await connect()) return;
    setBusy(true); $('log').innerHTML = '';
    say('info', p.o.resident ? 'Sending the program to the resident stage 2…' : 'Sending stage 2, then the program…');
    try { await Loader.sendLoad(br, p.prep, {resident: p.o.resident}, say, progress); }
    catch (e) {
      say('bad', e.message + '.');
      if (/closed|no answer/.test(e.message)) { connected = false; setConn('Disconnected.'); }
    } finally { setBusy(false); }
  };
  $('bFlash').onclick = async () => {
    if (!FW) return;
    if (!port && !await pickPort()) return;
    setBusy(true); $('log').innerHTML = '';
    try {
      if (br) await br.close();
      connected = false; setConn('Flashing…');
      const hex = Program.parseIhex(FW.hex);
      await Stk500.flash(port, Stk500.image(hex.segs), $('fBoard').value, t => say('info', t), progress);
      say('ok', 'Firmware flashed. Checking it answers…');
    } catch (e) {
      say('bad', e.message + '.'); setConn('Not connected.'); setBusy(false); return;
    }
    setBusy(false);
    await connect();
  };
  if (FW) $('fwInfo').textContent = `The prebuilt bridge firmware (protocol ${FW.protocol}, built from firmware/cosmac_loader for the ${FW.mcu}). It replaces whatever sketch is on the board.`;
  else $('flashBox').hidden = true;
  if (!serialOk) $('noserial').hidden = false;
  addEventListener('beforeunload', e => { if (busy) { e.preventDefault(); e.returnValue = ''; } });
  loadOpts();
  OPT_IDS.forEach(id => $(id).addEventListener('input', () => { saveOpts(); renderPlan(); }));
  setBusy(false); setConn('Not connected.');
}

/* ---- program input ---- */
function asText(segs){
  return segs.map(g => {
    const out = [];
    for (let o = 0; o < g.bytes.length; o += 16) out.push(`${h4(g.addr+o)}: ${Array.from(g.bytes.slice(o,o+16), h2).join(' ')}`);
    return out.join('\n');
  }).join('\n');
}
function initProgramInput(){
  let t;
  const saveCode = () => { store.set('cl-src', $('src').value); store.set('cl-org', $('org').value); };
  // A new program invalidates the place kept in the old one.
  const fresh = () => { mark = -1; store.set('cl-mark-code', -1); flags.clear(); saveFlags(); };
  $('src').value = store.get('cl-src', '');
  $('org').value = store.get('cl-org', '0000');
  $('src').addEventListener('input', () => { clearTimeout(t); t = setTimeout(() => { saveCode(); renderProgram(); }, 200); });
  $('org').addEventListener('input', () => { saveCode(); renderProgram(); });
  $('clear').onclick = () => { $('src').value = ''; fresh(); saveCode(); renderProgram(); $('src').focus(); };
  async function openFile(f){
    const org = parseInt($('org').value, 16) || 0;
    const r = Program.parseFile(f.name, new Uint8Array(await f.arrayBuffer()), org);
    if (r.errors.length && !r.segs.length) { $('errs').innerHTML = `<li>${esc(f.name)}: ${esc(r.errors[0])}</li>`; return; }
    $('src').value = `; ${f.name.replace(/[\r\n]/g,' ')}\n` + asText(r.segs);
    fresh(); saveCode(); renderProgram();
    r.errors.forEach(e => $('errs').insertAdjacentHTML('beforeend', `<li>${esc(f.name)}: ${esc(e)}</li>`));
  }
  $('file').addEventListener('change', e => { const f = e.target.files[0]; if (f) openFile(f); e.target.value = ''; });
  const ta = $('src');
  ta.addEventListener('dragover', e => { e.preventDefault(); ta.classList.add('drop'); });
  ta.addEventListener('dragleave', () => ta.classList.remove('drop'));
  ta.addEventListener('drop', e => { e.preventDefault(); ta.classList.remove('drop'); const f = e.dataTransfer.files[0]; if (f) openFile(f); });
}

/* ---- read back: speak the bytes from the mark on, moving it as it goes ---- */
const reader = VIEW && Readback.Reader.supported() ? new Readback.Reader(speechSynthesis, SpeechSynthesisUtterance) : null;
function cellAt(i){
  const k = allCells()[i]; if (!k) return null;
  return {addr: parseInt(k.querySelector('b').textContent, 16), byte: parseInt(k.querySelector('i').textContent, 16)};
}
function setReading(on){ $('rd').setAttribute('aria-pressed', on); $('rd').textContent = on ? 'Stop reading' : 'Read back'; }
async function toggleRead(){
  if (!reader) return;
  if (reader.on) { reader.stop(); return; }
  if (!allCells().length) return;
  if (mark < 0) { mark = 0; showMark(true); }
  let lastAddr = null, ended = false;
  const width = cellAt(allCells().length - 1).addr > 0xFF ? 4 : 2;
  setReading(true);
  await reader.play({
    current: () => {
      const c = cellAt(mark); if (!c) return null;
      // Without addresses, the listener still needs one wherever the next byte isn't at the next address.
      const jump = lastAddr === null || c.addr !== lastAddr + 1;
      lastAddr = c.addr;
      const say = Readback.phrases(c.addr, c.byte, {address: $('rdA').getAttribute('aria-pressed') === 'true', jump, width, phonetic: $('rdL').value === 'phonetic'});
      return flags.has(c.addr) ? ['flagged', ...say] : say;
    },
    advance: () => {
      if (mark >= allCells().length - 1) { ended = true; return false; }
      move(1); return true;
    },
    gapMs: +$('rdGap').value, partMs: 300, rate: 1.15,
  });
  setReading(false);
  if (ended) reader.speak('that was the last byte', 1.15);
}
function initReader(){
  if (!reader) { $('reader').hidden = true; return; }
  let r = {}; try { r = JSON.parse(store.get('cl-read','{}')) || {}; } catch (e) {}
  $('rdA').setAttribute('aria-pressed', r.a !== false);
  if (r.g) $('rdGap').value = r.g;
  if (r.l) $('rdL').value = r.l;
  const save = () => store.set('cl-read', JSON.stringify({a: $('rdA').getAttribute('aria-pressed') === 'true', g: $('rdGap').value, l: $('rdL').value}));
  $('rd').onclick = toggleRead;
  $('rdA').onclick = () => { $('rdA').setAttribute('aria-pressed', $('rdA').getAttribute('aria-pressed') !== 'true'); save(); };
  $('rdGap').onchange = $('rdL').onchange = save;
}

/* ---- key-in pages: marker, switches, keys ---- */
// Switch patterns default on for toggle-switch machines, which need them, and
// are remembered per host on the bootstrap page and once for your program.
const swKey = () => PAGE === 'program' ? 'cl-sw-code' : 'cl-sw-'+host;
const swDefault = () => PAGE === 'bootstrap' && W && W.hosts[host] && W.hosts[host].entry === 'toggles' ? '1' : '0';
function setSw(on, keep = true){
  $('sw').setAttribute('aria-pressed', on);
  document.body.classList.toggle('sw', on);
  if (keep) store.set(swKey(), on ? '1' : '0');
}
const loadSw = () => setSw(store.get(swKey(), swDefault()) === '1', false);
function initKeying(){
  // Right-click (long-press on touch screens) flags a byte; the browser's menu has nothing useful on a cell.
  document.addEventListener('contextmenu', e => {
    const k = e.target.closest('.k'); if (!k) return;
    e.preventDefault(); toggleFlag(allCells().indexOf(k));
  });
  document.addEventListener('click', e => { if (e.target.closest('.fixbox .clr')) clearFlags(); });
  document.addEventListener('click', e => {
    const k = e.target.closest('.k'); if (!k) return;
    const i = allCells().indexOf(k); mark = i === mark ? -1 : i; showMark(false);
  });
  $('prev').onclick = () => move(-1);
  $('next').onclick = () => move(1);
  document.addEventListener('keydown', e => {
    if (e.target.closest('textarea,input,select,summary') || e.altKey || e.ctrlKey || e.metaKey) return;
    if (e.key === 'r' && reader) { e.preventDefault(); toggleRead(); }
    else if (e.key === 'x' && mark >= 0) { e.preventDefault(); toggleFlag(mark); }
    else if (['ArrowRight',' ','n'].includes(e.key)) { e.preventDefault(); move(1); }
    else if (['ArrowLeft','p'].includes(e.key)) { e.preventDefault(); move(-1); }
  });
  $('sw').onclick = () => setSw($('sw').getAttribute('aria-pressed') !== 'true');
  loadSw();
  initReader();
}

/* ---- shared controls ---- */
function renderAll(){ renderEf(); renderBootstrap(); renderSteps(); renderPlan(); }
if ($('hosts')) $('hosts').addEventListener('click', e => {
  const b = e.target.closest('button'); if (!b) return;
  host = b.dataset.h; store.set('cl-host', host);
  if (PAGE === 'bootstrap') { mark = -1; flags.clear(); saveFlags(); }   // a new bootstrap; a pasted program stays the same
  renderHosts(); renderAll();
  if (PAGE === 'bootstrap') loadSw();
});
const size = () => { document.documentElement.style.setProperty('--fs', fs+'px'); store.set('cl-fs', fs); };
if ($('up')) {
  $('up').onclick = () => { fs = Math.min(72, fs+4); size(); };
  $('dn').onclick = () => { fs = Math.max(14, fs-4); size(); };
}
if ($('cm')) {
  const cmb = $('cm');
  const setCm = on => { cmb.setAttribute('aria-pressed', on); document.body.classList.toggle('nocm', !on); store.set('cl-cm', on ? '1' : '0'); };
  cmb.onclick = () => setCm(cmb.getAttribute('aria-pressed') !== 'true');
  setCm(store.get('cl-cm','1') === '1');
}

if (VIEW) initKeying();
if (PAGE === 'load') initLoad();
if ($('src')) initProgramInput();
size(); renderHosts(); renderEf(); renderBootstrap(); renderProgram();
if (location.hash) { const el = document.getElementById(location.hash.slice(1)); if (el) el.scrollIntoView(); }
}
