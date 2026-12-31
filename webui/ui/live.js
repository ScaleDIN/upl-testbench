/* The Live control page: shows what webui/live.py measures and sends it the settings. The server keeps all settings, so a second window or a
   reload shows the same. The browser only does what is about looking: units, average and highest of spectra, stored curves. */
(function () {
  K.init({ storePrefix: 'upl-live-' });
  const $ = K.$, esc = K.esc;
  const PAGES = [['meters', 'Meters'], ['spectrum', 'Spectrum'], ['scope', 'Waveform'], ['response', 'Response'], ['level', 'Level sweep'], ['unit', 'UPL']];
  const CH = ['--c1', '--c3'], KEPT = ['--c2', '--c5', '--c7', '--c4', '--c6', '--c10', '--c8', '--c9'];
  const FN = { RMS: 'Level', THDN: 'THD+N', THD: 'THD', MDIS: 'SMPTE', DFD: 'CCIF d2', DC: 'DC', FREQ: 'Frequency' };
  let S = null, st = { state: 'off' }, V = 0, F = 0, H = 0, TAB = K.store.get('tab', 'meters');
  let HIST = [], FR = {}, STAT = null, view = Object.assign({ unit: 'dBV', spec: 'now', ref: 'abs' }, K.store.get('view', {}));
  let KEEP = K.store.get('curves', []);
  if (!PAGES.some((p) => p[0] === TAB)) TAB = 'meters';

  // ---------------------------------------------------------------- numbers
  const ok = (v) => v != null && isFinite(v);
  const db = (v) => (ok(v) && v > 0 ? 20 * Math.log10(v) : null);
  const minus = (s) => s.replace('-', '\u2212');
  const f = (v, d) => (ok(v) ? minus(v.toFixed(d)) : '\u2014');
  function si(v, u) {                                          // [text, unit]
    if (!ok(v)) return ['\u2014', ''];
    const a = Math.abs(v), t = a >= 1e3 ? [1e-3, 'k'] : a >= 1 || a === 0 ? [1, ''] : a >= 1e-3 ? [1e3, 'm'] : [1e6, '\u00b5'];
    return [minus(String(+(v * t[0]).toPrecision(5))), t[1] + u];
  }
  const sit = (v, u) => si(v, u).join(' ').trim();
  const hz = (v, exact) => (exact ? (v >= 999.95 ? (v / 1000).toFixed(3) + ' kHz' : v.toFixed(v < 100 ? 2 : 1) + ' Hz') : v >= 1000 ? +(v / 1000).toPrecision(3) + 'k' : String(+v.toPrecision(3)));
  const LU = { dBV: [db, 'dBV', 2], dBu: [(v) => { const d = db(v); return d == null ? null : d + 2.218; }, 'dBu', 2], V: [(v) => v, 'V', 5] };
  function typed(t) {
    const m = String(t).trim().replace(',', '.').replace('\u2212', '-').match(/^([-+]?\d*\.?\d+(?:e[-+]?\d+)?)\s*([kKmu\u00b5]?)\s*(hz|v|ms|s|dbfs)?$/i);
    return m ? parseFloat(m[1]) * ({ k: 1e3, K: 1e3, m: 1e-3, u: 1e-6, '\u00b5': 1e-6 }[m[2]] || 1) : NaN;
  }
  const show = (v) => String(+(+v).toPrecision(6));

  // ---------------------------------------------------------------- talking to the server
  const post = async (what, body) => {
    let r = {}, code = 0;
    try { const a = await fetch('/api/live/' + what, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) }); code = a.status; r = await a.json(); } catch (e) { r = { error: 'The page can\'t reach its server' }; }
    if (r.error && code !== 200) say(r.error, 'bad');
    return r;
  };
  const set = (o) => post('set', o);
  function say(t, kind) { $('msg').textContent = t || ''; $('msg').className = kind || ''; $('msg').title = t || ''; }

  async function poll() {
    for (;;) {
      try {
        const r = await fetch(`/api/live/poll?v=${V}&f=${F}&h=${H}`);
        if (!r.ok) throw new Error(r.status);
        take(await r.json());
      } catch (e) { V = F = H = 0; HIST = []; K.pill('connpill', 'server stopped', 'bad'); await new Promise((q) => setTimeout(q, 2000)); }
    }
  }
  function take(d) {
    if (d.v < V) { HIST = []; F = H = 0; }
    const first = !S, was = st.state, lastMsg = st.msg;
    V = d.v; F = d.f; H = d.h; S = d.s; st = d;
    if (was !== 'connecting' && d.state === 'connecting') { HIST = []; FR = {}; STAT = null; }
    if (d.hist.length) { HIST = HIST.concat(d.hist).slice(-1800); }
    if (d.frame) { FR[d.frame.kind] = d.frame; if (d.frame.kind === 'spectrum') stats(d.frame); }
    if (first && TAB !== 'unit') TAB = S.mode;                 // what the server is measuring
    if (first || d.msg !== lastMsg || d.msgkind === 'bad') say(d.msg, d.msgkind);
    head(); panel(); if (first) tabs();
    if (TAB === 'unit') unit(); else if (d.frame || d.hist.length || first || was !== d.state) paint();
  }

  // ---------------------------------------------------------------- top
  function head() {
    const on = st.state === 'on', off = st.state === 'off';
    K.pill('connpill', { off: 'not connected', connecting: 'connecting', on: st.sim ? 'simulator' : 'connected', closing: 'disconnecting', stuck: 'no answer' }[st.state], on ? (st.sim ? 'warn' : 'ok') : st.state === 'stuck' ? 'bad' : '');
    $('connect').textContent = off ? 'Connect' : 'Disconnect'; $('connect').className = off ? '' : 'd';
    $('connect').disabled = st.state === 'connecting' || st.state === 'closing';
    ['portsel', 'portman', 'keep'].forEach((i) => { $(i).disabled = !off; });
    $('gen').disabled = $('run').disabled = $('single').disabled = !on; $('panic').disabled = !on;
    $('gen').classList.toggle('on', !!S.gon); $('gen').textContent = S.gon ? 'Generator is on' : 'Generator is off'; $('gen').setAttribute('aria-pressed', !!S.gon);
    $('run').classList.toggle('on', st.running); $('run').textContent = st.running ? 'Stop' : 'Run';
    $('now').textContent = st.now || (st.running ? 'Measuring' : '');
  }

  // ---------------------------------------------------------------- settings
  const dig = (s) => s.gtype === 'digital', sine = (s) => s.gsig === 'sine' || s.gsig === 'lowdist';
  const lvl = (label, tip) => [label, 'num', 'V', 'db', tip];
  const FIELD = {
    gtype: ['Output', [['analog', 'Analog'], ['digital', 'Digital (AES, S/PDIF, optical)']], 'The digital generator feeds the XLR, BNC and optical outputs at once'],
    gsig: ['Signal', (s) => [['sine', 'Sine'], ...(dig(s) || st.state === 'on' && !(st.opt || []).includes('B1') ? [] : [['lowdist', 'Sine, low distortion (B1)']]), ['smpte', 'Two tones, SMPTE'], ['ccif', 'Two tones, CCIF'], ['noise', 'White noise']], 'SMPTE: 60 Hz and 7 kHz, 4:1. CCIF: 19 and 20 kHz'],
    gfreq: ['Frequency', 'num', 'Hz', 'third', 'Standard generator 2 Hz to 21.75 kHz, low distortion generator 10 Hz to 110 kHz', (s) => sine(s)],
    gvolt: [...lvl('Level', 'r.m.s., open circuit. For two tones and noise: the total'), (s) => !dig(s)],
    gdb: ['Level', 'num', 'dBFS', 'one', '0 dBFS is digital full scale', dig],
    gmax: [...lvl('Highest level', 'The generator never goes above this, in no page'), (s) => !dig(s)],
    gout: ['Connector', [['bal', 'XLR, balanced'], ['unb', 'BNC, unbalanced']], 'Unbalanced also drives the XLR sockets: pin 2 signal, pin 3 ground. Use it for RCA inputs', (s) => !dig(s)],
    gimp: ['Impedance', [['R10', '10 \u2126'], ['R200', '200 \u2126'], ['R600', '600 \u2126']], '', (s) => !dig(s) && s.gout === 'bal'],
    gch: ['Channels', [['both', 'Both'], ['1', 'Only 1'], ['2', 'Only 2']], 'One channel only shows the crosstalk to the other'],
    gfs: ['Sample rate', [[44100, '44.1 kHz'], [48000, '48 kHz'], [88200, '88.2 kHz'], [96000, '96 kHz']], '', dig],
    gbits: ['Word length', [[16, '16 bit'], [20, '20 bit'], [24, '24 bit']], '', dig],
    ain: ['Input', (s) => [['bal', 'XLR inputs 1 and 2']].concat(dig(s) ? [] : [['loop', 'Its own generator, inside']]), 'The inside connection shows what the UPL itself adds. It needs no cable, and works with the analog generator only'],
    aband: ['Analyzer', [['A22', '22 kHz, lowest noise'], ['A100', '100 kHz']], 'The 100 kHz analyzer has about 6 dB more noise and distortion'],
    arange: ['Range', [['auto', 'Automatic'], ...[0.018, 0.03, 0.06, 0.1, 0.18, 0.3, 0.6, 1, 1.8, 3, 6, 10, 18, 30, 60, 100].map((v) => [v, sit(v, 'V')])], 'Automatic protects against overload. A fixed range is faster'],
    aimp: ['Impedance', [['R200K', '200 k\u2126'], ['R600', '600 \u2126'], ['R300', '300 \u2126']], 'At 300 and 600 \u2126 never more than 25 V', (s) => s.ain !== 'loop'],
    alow: ['Ground', [['float', 'Floating'], ['ground', 'Connected']], 'Whether the low side of the input is tied to the chassis', (s) => s.ain !== 'loop'],
    afilt: ['Filter', [['none', 'None'], ['a', 'A-weighting'], ['carm', 'CCIR-2k (ARM)'], ['lp20', '20 kHz low-pass']], 'For level and THD+N. THD and the spectrum are not filtered', (s) => !['spectrum', 'scope'].includes(s.mode)],
    mthdn: ['THD+N', 'check'], mthd: ['THD', 'check', 'Harmonics only, without noise'], mdc: ['DC voltage', 'check'],
    fsize: ['Lines', [['S512', '234'], ['S1K', '468'], ['S2K', '936'], ['S4K', '1872'], ['S8K', '3744']], 'More lines separate tones better and show a lower noise floor, but take longer to read, most of all over RS-232'],
    fwin: ['Window', [['BLAC', 'Blackman-Harris'], ['HANN', 'Hann'], ['FLAT', 'Flat top, exact levels'], ['RECT', 'None']], ''],
    fzoom: ['Zoom', [[1, 'Off'], [2, '2x'], [4, '4x'], [8, '8x'], [16, '16x']], 'The UPL then measures a narrow band with finer steps'],
    fcent: ['Center', 'num', 'Hz', 'third', '', (s) => s.fzoom > 1],
    fch: ['Channel', [['both', 'Both'], ['1', '1'], ['2', '2']], 'One channel takes half the time to read'],
    wdur: ['Length', 'num', 'ms', '', 'At most 150 ms, or 24 ms with the 100 kHz analyzer'],
    wslope: ['Starts at', [['RIS', 'Rising edge'], ['FALL', 'Falling edge']], 'The moment channel 1 goes through 0 V'],
    rstart: ['From', 'num', 'Hz', 'third'], rstop: ['To', 'num', 'Hz', 'third'], rpoints: ['Points', 'num', '', ''],
    rthdn: ['With THD+N', 'check'], rfast: ['Fast sweep', 'check', 'The UPL sweeps by itself. All points appear at the end, and Stop has to wait for it'],
    lstart: [...lvl('From', 'r.m.s., open circuit'), (s) => !dig(s)], lstop: [...lvl('To', 'Not above Highest level'), (s) => !dig(s)],
    dstart: ['From', 'num', 'dBFS', 'one', '', dig], dstop: ['To', 'num', 'dBFS', 'one', '', dig], lpoints: ['Points', 'num', '', ''],
  };
  const PANEL = { meters: ['Also measure', ['mthdn', 'mthd', 'mdc']], spectrum: ['Spectrum', ['fsize', 'fwin', 'fch', 'fzoom', 'fcent']], scope: ['Waveform', ['wdur', 'wslope']],
    response: ['Sweep', ['rstart', 'rstop', 'rpoints', 'rthdn', 'rfast']], level: ['Sweep', ['lstart', 'lstop', 'dstart', 'dstop', 'lpoints']] };
  let built = '';
  function panel() {
    if (TAB === 'unit') return;
    const s = S, cards = [PANEL[TAB], ['Generator', ['gtype', 'gsig', 'gfreq', 'gvolt', 'gdb', 'gmax', 'gout', 'gimp', 'gch', 'gfs', 'gbits']], ['Analyzer', ['ain', 'aband', 'arange', 'aimp', 'alow', 'afilt']]];
    const cond = (k) => { const c = FIELD[k]; const w = c.find((q, i) => typeof q === 'function' && i > 1); return !w || w(s); };
    const swept = { response: 'gfreq', level: dig(s) ? 'gdb' : 'gvolt' }[TAB];
    const key = JSON.stringify([TAB, st.opt, dig(s), cards.map((c) => c[1].filter(cond))]);
    if (key !== built) {                                       // only rebuilt when other fields are needed
      built = key;
      $('panel').innerHTML = cards.map(([t, ks]) => `<section class="card"><h2>${t}</h2>` + ks.filter(cond).map((k) => {
        const c = FIELD[k], tip = c.filter((q, i) => typeof q === 'string' && i > (c[1] === 'num' ? 3 : 1)).pop() || '';
        let ctl;
        if (c[1] === 'check') ctl = `<input type="checkbox" id="s-${k}">`;
        else if (c[1] === 'num') ctl = `<span class="u"><input id="s-${k}" inputmode="decimal" autocomplete="off"><i>${c[2]}</i></span>`;
        else ctl = `<select id="s-${k}">` + (typeof c[1] === 'function' ? c[1](s) : c[1]).map(([v, l]) => `<option value="${v}">${esc(l)}</option>`).join('') + '</select>';
        return `<div class="f" title="${esc(tip)}"><label for="s-${k}">${c[0]}</label>${ctl}</div>` + (k === (dig(s) ? 'gdb' : 'gvolt') ? '<div class="f hint" id="lvlhint"></div>' : '');
      }).join('') + '</section>').join('');
      $('panel').querySelectorAll('[id^=s-]').forEach(wire);
    }
    Object.keys(FIELD).forEach((k) => {
      const e = $('s-' + k); if (!e) return;
      if (e.type === 'checkbox') e.checked = s[k]; else if (document.activeElement !== e || e.tagName === 'SELECT') e.value = e.tagName === 'SELECT' ? s[k] : show(s[k]);
      if (k === swept) e.parentElement.parentElement.style.opacity = 0.55;
    });
    const h = $('lvlhint');
    if (h) h.textContent = dig(s) ? '' : `${f(db(s.gvolt), 1)} dBV, ${f(LU.dBu[0](s.gvolt), 1)} dBu` + (sine(s) ? `, ${sit(s.gvolt * Math.SQRT2, 'V')} peak` : ' in total');
  }
  function wire(e) {
    const k = e.id.slice(2), c = FIELD[k];
    if (c[1] !== 'num') { e.onchange = () => { let v = e.type === 'checkbox' ? e.checked : e.value; if (typeof v === 'string' && typeof S[k] === 'number' || k === 'arange' && v !== 'auto') v = +v; set({ [k]: v }); }; return; }
    e.onchange = () => { const v = typed(e.value); if (isNaN(v)) { say(`"${e.value}" is not a number`, 'bad'); e.value = show(S[k]); } else set({ [k]: v }); };
    e.onkeydown = (ev) => {
      if (ev.key === 'Enter') { e.blur(); e.focus(); return; }
      const up = ev.key === 'ArrowUp' ? 1 : ev.key === 'ArrowDown' ? -1 : 0; if (!up || !c[3]) return;
      ev.preventDefault(); const v = typed(e.value); if (isNaN(v)) return;
      const n = c[3] === 'one' ? v + up : v * Math.pow(10, up / (c[3] === 'third' ? 10 : 20)); e.value = show(+n.toPrecision(4)); set({ [k]: typed(e.value) });
    };
  }

  // ---------------------------------------------------------------- pages
  function tabs() {
    $('tabs').innerHTML = PAGES.map(([k, n]) => `<button role="tab" data-k="${k}" class="${k === TAB ? 'on' : ''}" aria-selected="${k === TAB}">${n}</button>`).join('');
    $('tabs').querySelectorAll('button').forEach((b) => { b.onclick = () => { TAB = b.dataset.k; K.store.set('tab', TAB); if (TAB !== 'unit' && S.mode !== TAB) set({ mode: TAB }); S && TAB !== 'unit' && (S.mode = TAB); tabs(); panel(); tools(); TAB === 'unit' ? unit() : paint(); }; });
    $('work').style.display = $('tiles').style.display = TAB === 'unit' ? 'none' : ''; $('unit').style.display = TAB === 'unit' ? '' : 'none';
    tools();
  }
  function tools() {
    const pick = (id, label, opts, v) => `<label>${label} <select id="${id}">` + opts.map(([k, n]) => `<option value="${k}"${k === v ? ' selected' : ''}>${n}</option>`).join('') + '</select></label>';
    let h = '';
    if (TAB !== 'scope') h += pick('v-unit', 'Level in', [['dBV', 'dBV'], ['dBu', 'dBu'], ['V', 'volts']], view.unit);
    if (TAB === 'spectrum') h += pick('v-spec', 'Show', [['now', 'Now'], ['avg', 'Average'], ['max', 'Highest so far']], view.spec) + '<button id="v-clear" class="hbtn" title="Start the average and the highest again">Start again</button>';
    if (TAB === 'response') h += pick('v-ref', 'Response', [['abs', 'Level'], ['1k', 'Compared with 1 kHz'], ['gain', 'Gain']], view.ref);
    if (TAB === 'meters') h += '<button id="v-clear" class="hbtn" title="Forget the readings so far">Start again</button>';
    $('ptools').innerHTML = h + '<span class="sp"></span><button id="v-all" class="hbtn">Zoom out</button><button id="v-png" class="hbtn">Picture</button><button id="v-csv" class="hbtn">CSV</button>';
    [['v-unit', 'unit'], ['v-spec', 'spec'], ['v-ref', 'ref']].forEach(([id, k]) => { if ($(id)) $(id).onchange = () => { view[k] = $(id).value; K.store.set('view', view); paint(); }; });
    if ($('v-clear')) $('v-clear').onclick = () => { if (TAB === 'meters') HIST = []; else STAT = null; paint(); };
    $('v-all').onclick = () => P.all(); $('v-png').onclick = () => P.png(`upl-${TAB}-${K.fileStamp()}.png`); $('v-csv').onclick = csv;
  }
  const P = K.xy($('plot'), $('ptip'));

  // raw curves: {fn, ch, x, y} with volts for levels, dB for distortion
  function raw() {
    const fr = FR[TAB]; if (TAB === 'meters') return meterCurves(); if (!fr) return [];
    if (TAB === 'spectrum' || TAB === 'scope') {
      const x = Array.from({ length: fr.nx }, (_, i) => fr.x0 + (fr.x1 - fr.x0) * i / Math.max(1, fr.nx - 1));
      const y = TAB === 'spectrum' && STAT && view.spec !== 'now' ? (view.spec === 'avg' ? Object.fromEntries(Object.entries(STAT.p).map(([c, p]) => [c, p.map((v) => Math.sqrt(v / STAT.n))])) : STAT.m) : fr.y;
      return Object.keys(y).map((c) => ({ fn: TAB === 'scope' ? 'WAV' : 'RMS', ch: +c, x, y: y[c] }));
    }
    const out = []; Object.keys(fr.y).forEach((fn) => [0, 1].forEach((c) => { if (fr.y[fn][c].length) out.push({ fn, ch: c + 1, x: fr.x, y: fr.y[fn][c] }); })); return out;
  }
  function meterCurves() {
    if (!HIST.length) return [];
    const t0 = HIST[0].t, x = HIST.map((r) => r.t - t0), out = [];
    ['RMS', 'THDN', 'THD', 'MDIS', 'DFD'].forEach((fn) => { if (HIST.some((r) => r[fn])) [0, 1].forEach((c) => out.push({ fn, ch: c + 1, x, y: HIST.map((r) => (r[fn] ? r[fn][c] : null)) })); });
    return out;
  }
  function stats(fr) {
    const key = JSON.stringify([fr.x0, fr.x1, fr.nx, fr.win, Object.keys(fr.y), fr.set]);
    if (!STAT || STAT.key !== key) STAT = { key, n: 0, p: {}, m: {} };
    STAT.n++;
    Object.keys(fr.y).forEach((c) => { const y = fr.y[c], p = STAT.p[c] || (STAT.p[c] = new Array(y.length).fill(0)), m = STAT.m[c] || (STAT.m[c] = y.slice()); y.forEach((v, i) => { p[i] += v * v; if (v > m[i]) m[i] = v; }); });
  }
  const near1k = (c) => { let k = 0; c.x.forEach((v, i) => { if (Math.abs(Math.log(v / 1000)) < Math.abs(Math.log(c.x[k] / 1000))) k = i; }); return k; };
  const at1k = (c) => c.y[near1k(c)];
  const hzs = (v) => (v >= 1000 ? +(v / 1000).toPrecision(3) + ' kHz' : +v.toPrecision(3) + ' Hz');
  const ref1k = (c) => { const v = c ? c.x[near1k(c)] : 1000; return Math.abs(Math.log(v / 1000)) < 0.12 ? '1 kHz' : hzs(v); };      // a stopped or short sweep has no point there
  /* A raw curve as it is drawn. src: volts at the generator, for the gain. */
  function drawn(c, src) {
    const L = LU[view.unit]; let y = c.y, unit = 'dB', dec = 2, lane = 0;
    if (c.fn === 'WAV') return { y, unit: 'V', dec: 4, lane };
    if (c.fn === 'RMS') {
      if (TAB === 'level') { y = y.map((v, i) => { const s = src === 'dbfs' ? Math.pow(10, c.x[i] / 20) : c.x[i]; return db(v / s); }); unit = src === 'dbfs' ? 'dBV at 0 dBFS' : 'dB'; lane = 1; }
      else if (TAB === 'response' && view.ref === '1k') { const r = at1k(c); y = y.map((v) => db(v / r)); }
      else if (TAB === 'response' && view.ref === 'gain' && src) y = y.map((v) => db(v / src));
      else { y = y.map(L[0]); unit = L[1]; dec = L[2]; }
    } else lane = TAB === 'level' ? 0 : 1;
    return { y, unit, dec, lane };
  }
  function paint() {
    if (!S || TAB === 'unit') return;
    const fr = FR[TAB], now = raw(), src = fr && (fr.sweep === 'dbfs' ? 'dbfs' : fr.set.gtype === 'digital' ? null : fr.set.gvolt);
    const style = { THD: 1, DFD: 1 }, curves = [];
    KEEP.filter((k) => k.mode === TAB && k.on).forEach((k, i) => k.c.forEach((c) => curves.push(Object.assign({ name: `${k.name}, ${FN[c.fn] || 'volts'} ${c.ch}`, color: k.color, x: c.x, thin: true, dash: c.ch === 2 }, drawn(c, k.src)))));
    now.forEach((c) => curves.push(Object.assign({ name: `${FN[c.fn] || 'Channel'} ${c.ch}`, color: CH[c.ch - 1], x: c.x, dash: !!style[c.fn], thin: TAB === 'spectrum' }, drawn(c, src))));
    const L = { dBV: 'dBV', dBu: 'dBu', V: 'V' }[view.unit], log = view.unit !== 'V', scope = TAB === 'scope';
    if (scope) curves.forEach((c) => { c.x = c.x.map((v) => v * 1000); });
    const lanes = TAB === 'level' ? [{ label: 'THD+N (dB)', span: 10 }, { label: src === 'dbfs' ? 'Output, as if at 0 dBFS (dBV)' : 'Gain (dB)', span: 1 }]
      : scope ? [{ label: 'Volts', span: 1e-6 }] : [{ label: TAB === 'response' && view.ref !== 'abs' ? (view.ref === '1k' ? `Response, 0 dB at ${ref1k(now.find((c) => c.fn === 'RMS'))} (dB)` : 'Gain (dB)') : `Level (${L})`, span: TAB === 'spectrum' ? (log ? 40 : 1e-6) : log ? 1 : 1e-4, min: TAB === 'spectrum' && log ? -170 : null }, { label: 'Distortion (dB)', span: 10 }];
    const freq = TAB === 'spectrum' || TAB === 'response', volt = TAB === 'level' && src !== 'dbfs';
    P.draw({ key: TAB + (freq && fr ? '' + (fr.zoom || 1) : ''), curves, lanes, log: TAB === 'response' || volt || TAB === 'spectrum' && !(fr && fr.zoom > 1), xlabel: freq ? 'Frequency (Hz)' : scope ? 'Time (ms)' : volt ? 'Generator (V)' : TAB === 'level' ? 'Generator (dBFS)' : 'Time (s)',
      fx: (v, exact) => (freq ? hz(v, exact) : volt ? (exact ? sit(v, 'V') : sit(+v.toPrecision(3), '').replace(' ', '')) : f(v, exact ? 3 : 1) + (exact ? scope ? ' ms' : TAB === 'level' ? ' dBFS' : ' s' : '')),
      empty: st.state !== 'on' ? 'Not connected. Without a UPL, choose Simulator and press Connect' : 'Press Run, or Single for one measurement' });
    $('pnote').textContent = !fr ? '' : [TAB === 'spectrum' && STAT ? `${STAT.n} ${STAT.n === 1 ? 'spectrum' : 'spectra'}, ${sit((fr.x1 - fr.x0) / Math.max(1, fr.nx - 1), 'Hz')} between lines` : '', fr.took ? `${fr.took.toFixed(1)} s per ${{ meters: 'reading', spectrum: 'spectrum', scope: 'waveform' }[TAB] || 'sweep'}` : '', (fr.sweep && !fr.done) ? `${fr.x.length} of ${fr.total} points` : '', fr.clipped || '', S.gon && !same(fr) ? 'The settings have changed since' : ''].filter(Boolean).join(' \u00b7 ');
    results(fr, now);
  }
  const same = (fr) => ['gsig', 'gtype', 'aband', 'ain', 'afilt'].every((k) => fr.set[k] === S[k]);

  // ---------------------------------------------------------------- results
  const tile = (k, v, u, s) => K.tile(k, `${esc(v)}<small>${esc(u || '')}</small>`, esc(s || ''));
  const level = (v) => { if (view.unit === 'V') return si(v, 'V'); const L = LU[view.unit]; return [f(L[0](v), 2), ok(v) && v > 0 ? L[1] : '']; };
  const other = (v) => (!ok(v) ? '' : view.unit === 'V' ? f(db(v), 2) + ' dBV' : sit(v, 'V'));
  const pct = (d) => (ok(d) ? (100 * Math.pow(10, d / 20)).toPrecision(3) + ' %' : '');
  const table = (title, headr, rows) => `<div><h3>${esc(title)}</h3><table><tr>${headr.map((h) => `<th>${esc(h)}</th>`).join('')}</tr>${rows.map((r) => `<tr>${r.map((c) => `<td>${esc(c)}</td>`).join('')}</tr>`).join('')}</table></div>`;
  const TILES = { spectrum: ['Highest line', 'Its level', 'Harmonics (THD)', 'Largest harmonic', 'Noise per line', 'Mains hum'],
    scope: ['Channel 1: top', 'Channel 1: bottom', 'Channel 1: r.m.s.', 'Channel 2: top', 'Channel 2: bottom', 'Channel 2: r.m.s.'],
    response: ['Level at 1 kHz', 'Flat within', 'Lower \u22123 dB', 'Upper \u22123 dB', 'Channel 2 to 1', 'Worst THD+N'],
    level: ['Best THD+N', 'Output there', 'Gain', 'Output at 0.1 %', 'Output at 1 %', 'Highest output'] };
  function results(fr, now) {
    let t = [], tb = '';
    if (TAB === 'meters') {
      const r = HIST.length ? HIST[HIST.length - 1] : {}, dk = r.MDIS ? 'MDIS' : r.DFD ? 'DFD' : r.THDN ? 'THDN' : r.THD ? 'THD' : 'THDN';
      [0, 1].forEach((c) => { const g = (k) => (r[k] ? r[k][c] : null), l = level(g('RMS')), q = g('FREQ');
        t.push(tile(`Channel ${c + 1}: level`, l[0], l[1], other(g('RMS'))), tile(`Channel ${c + 1}: ${FN[dk]}`, f(g(dk), 2), ok(g(dk)) ? 'dB' : '', pct(g(dk))),
          c === 0 ? tile('Frequency', ok(q) ? (q >= 1000 ? (q / 1000).toFixed(5) : q.toFixed(3)) : '\u2014', ok(q) ? (q >= 1000 ? 'kHz' : 'Hz') : '', S.gon && sine(S) && ok(q) ? `${f(Math.round((q / S.gfreq - 1) * 1e6) || 0, 0)} ppm from the setting` : 'channel 1')
            : tile('Channel 2 to 1', r.RMS && r.RMS[0] > 0 ? f(db(r.RMS[1] / r.RMS[0]), 3) : '\u2014', r.RMS ? 'dB' : '', 'difference in level')); });
      const keys = ['RMS', 'THDN', 'THD', 'MDIS', 'DFD', 'DC', 'FREQ'].filter((k) => HIST.some((q) => q[k]));
      const cell = (k, v) => (!ok(v) ? '\u2014' : k === 'RMS' ? level(v).join(' ') : k === 'DC' ? sit(v, 'V') : k === 'FREQ' ? minus((+v.toPrecision(7)).toString()) + ' Hz' : f(v, 2) + ' dB');
      [0, 1].forEach((c) => { tb += table(`Channel ${c + 1}, ${HIST.length} readings`, ['', 'Now', 'Middle', 'Lowest', 'Highest'], keys.map((k) => { const v = HIST.map((q) => q[k] && q[k][c]).filter(ok).sort((a, b) => a - b); return [FN[k], cell(k, r[k] && r[k][c]), cell(k, v[v.length >> 1]), cell(k, v[0]), cell(k, v[v.length - 1])]; })); });
    } else if (!fr) {                                           // nothing measured on this page yet
    } else if (TAB === 'spectrum') {
      const tones = !(fr.set.gon && !sine(fr.set)), A = now.map((c) => analyse(c, tones)), a = A[0];
      if (a) {
        const l = level(a.top.v);
        t = [tile('Highest line', a.top.f >= 1000 ? (a.top.f / 1000).toFixed(4) : a.top.f.toFixed(1), a.top.f >= 1000 ? 'kHz' : 'Hz', 'channel ' + now[0].ch), tile('Its level', l[0], l[1], other(a.top.v)), tile('Harmonics (THD)', f(a.thd, 1), 'dB', (tones ? '' : 'only for a single sine') + pct(a.thd) + (a.sure || !tones ? '' : ', mostly noise')),
          tile('Largest harmonic', a.big ? f(a.big.d, 1) : '\u2014', a.big ? 'dBc' : '', a.big ? 'H' + a.big.n : tones ? 'none above the noise' : 'only for a single sine'), tile('Noise per line', f(LU.dBV[0](a.floor), 1), 'dBV', 'middle value'), tile('Mains hum', a.hum ? f(a.hum.d, 1) : '\u2014', a.hum ? 'dBc' : '', a.hum ? hz(a.hum.f, true) : 'none above the noise')];
        tb = (a.h.length ? table('Harmonics', ['', 'Frequency', ...now.map((c) => 'Channel ' + c.ch)], a.h.map((q, i) => ['H' + q.n, hz(q.f, true), ...A.map((b) => { const e = b.h[i]; return !e ? '\u2014' : e.sure ? f(e.d, 1) + ' dBc' : `below ${f(e.d, 0)}`; })])) : '')
          + table('Highest lines, channel ' + now[0].ch, ['Frequency', 'Level', 'From the highest'], a.peaks.map((q) => [hz(q.f, true), level(q.v).join(' '), f(db(q.v / a.top.v), 1) + ' dB']));
      }
    } else if (TAB === 'scope') {
      now.forEach((c) => { const hi = Math.max(...c.y), lo = Math.min(...c.y), rms = Math.sqrt(c.y.reduce((s, v) => s + v * v, 0) / c.y.length);
        t.push(tile(`Channel ${c.ch}: top`, ...si(hi, 'V'), 'highest sample'), tile(`Channel ${c.ch}: bottom`, ...si(lo, 'V'), 'lowest sample'), tile(`Channel ${c.ch}: r.m.s.`, ...si(rms, 'V'), 'of this piece')); });
    } else {
      const lv = now.filter((c) => c.fn === 'RMS'), th = now.filter((c) => c.fn === 'THDN');
      if (TAB === 'response' && lv.length) {
        const d = lv.map((c) => { const r = at1k(c), y = c.y.map((v) => db(v / r)), g = y.filter((v, i) => ok(v) && c.x[i] >= 20 && c.x[i] <= 20000); return { r, g: c.x.filter((v) => v >= 20 && v <= 20000), spread: g.length ? Math.max(...g) - Math.min(...g) : null, lo: edge(c.x, y, -1), hi: edge(c.x, y, 1), y, x: c.x }; });
        const w = th.map((c) => worst(c)), e = d[0], l = level(e.r);
        t = [tile('Level at ' + ref1k(lv[0]), l[0], l[1], fr.set.gtype === 'analog' ? 'gain ' + f(db(e.r / fr.set.gvolt), 2) + ' dB' : other(e.r)), tile('Flat within', f(e.spread, 2), 'dB', e.g.length ? `${hzs(e.g[0])} to ${hzs(e.g[e.g.length - 1])}, channel 1` : 'no points from 20 Hz to 20 kHz'), tile('Lower \u22123 dB', e.lo ? hz(e.lo, true).split(' ')[0] : '\u2014', e.lo ? hz(e.lo, true).split(' ')[1] : '', e.lo ? '' : 'not reached'),
          tile('Upper \u22123 dB', e.hi ? hz(e.hi, true).split(' ')[0] : '\u2014', e.hi ? hz(e.hi, true).split(' ')[1] : '', e.hi ? '' : 'not reached'), tile('Channel 2 to 1', d[1] ? f(db(d[1].r / e.r), 3) : '\u2014', d[1] ? 'dB' : '', 'at ' + ref1k(lv[0])), tile('Worst THD+N', w[0] ? f(w[0][1], 1) : '\u2014', w[0] ? 'dB' : '', w[0] ? 'at ' + hz(w[0][0], true) : 'not measured')];
        tb = table('Measured points', ['Frequency', ...lv.map((c) => `Level ${c.ch}`), ...th.map((c) => `THD+N ${c.ch}`)], thin(e.x.length).map((i) => [hz(e.x[i], true), ...lv.map((c) => level(c.y[i]).join(' ')), ...th.map((c) => (ok(c.y[i]) ? f(c.y[i], 1) + ' dB' : '\u2014'))]));
      } else if (TAB === 'level' && lv.length) {
        const c = lv[0], q = th[0], at = (v) => (fr.sweep === 'dbfs' ? f(v, 1) + ' dBFS' : sit(v, 'V')); let b = -1; q.y.forEach((v, i) => { if (ok(v) && (b < 0 || v < q.y[b])) b = i; });
        const clip = (lim) => { for (let i = Math.max(0, b); i < q.y.length; i++) if (ok(q.y[i]) && q.y[i] > lim) { const j = i - 1, r = j < 0 || !ok(q.y[j]) ? 1 : (lim - q.y[j]) / (q.y[i] - q.y[j]); return j < 0 ? c.y[i] : c.y[j] + r * (c.y[i] - c.y[j]); } return null; };
        const s0 = b >= 0 ? (fr.sweep === 'dbfs' ? Math.pow(10, c.x[b] / 20) : c.x[b]) : 1, o1 = b >= 0 ? clip(-60) : null, o2 = b >= 0 ? clip(-40) : null, top = Math.max(...c.y.filter(ok));
        t = [tile('Best THD+N', b >= 0 ? f(q.y[b], 1) : '\u2014', 'dB', b >= 0 ? 'generator at ' + at(c.x[b]) : ''), tile('Output there', ...(b >= 0 ? level(c.y[b]) : ['\u2014', '']), b >= 0 ? other(c.y[b]) : ''), tile(fr.sweep === 'dbfs' ? 'Full scale' : 'Gain', b >= 0 ? f(db(c.y[b] / s0), 2) : '\u2014', fr.sweep === 'dbfs' ? 'dBV' : 'dB', 'channel 1'),
          tile('Output at 0.1 %', ...(o1 ? level(o1) : ['\u2014', '']), o1 ? other(o1) : 'not reached'), tile('Output at 1 %', ...(o2 ? level(o2) : ['\u2014', '']), o2 ? other(o2) : 'not reached'), tile('Highest output', ...level(top), other(top))];
        tb = table('Measured points', ['Generator', ...lv.map((r) => `Output ${r.ch}`), ...th.map((r) => `THD+N ${r.ch}`)], thin(c.x.length).map((i) => [at(c.x[i]), ...lv.map((r) => level(r.y[i]).join(' ')), ...th.map((r) => (ok(r.y[i]) ? f(r.y[i], 1) + ' dB' : '\u2014'))]));
      }
    }
    while (t.length < 6) t.push(tile((TILES[TAB] || [])[t.length] || '\u00a0', '\u2014', '', ''));
    $('tiles').innerHTML = t.join(''); $('tables').innerHTML = tb || '<p class="mut">The numbers appear here.</p>';
  }
  const thin = (n) => { const st2 = Math.ceil(n / 40); return Array.from({ length: n }, (_, i) => i).filter((i) => i % st2 === 0 || i === n - 1); };
  const worst = (c) => c.y.reduce((w, v, i) => (ok(v) && (!w || v > w[1]) ? [c.x[i], v] : w), null);
  function edge(x, y, dir) {                                   // where it falls through -3 dB, from 1 kHz outwards
    let i = 0; x.forEach((v, k) => { if (Math.abs(Math.log(v / 1000)) < Math.abs(Math.log(x[i] / 1000))) i = k; });
    for (let k = i + dir; k >= 0 && k < x.length; k += dir) if (ok(y[k]) && y[k] < -3) { const j = k - dir, r = (-3 - y[j]) / (y[k] - y[j]); return x[j] * Math.pow(x[k] / x[j], r); }
    return null;
  }
  /* Lines of a spectrum. A harmonic or hum counts only when it is 10 dB above the lines next to it; else it is noise. */
  function analyse(c, sineOnly) {
    const x = c.x, y = c.y, n = y.length, dx = (x[n - 1] - x[0]) / (n - 1), sorted = y.slice().sort((a, b) => a - b), floor = sorted[n >> 1];
    let k = 1; for (let i = 1; i < n - 1; i++) if (x[i] >= 15 && y[i] > y[k]) k = i;
    const L = [-1, 0, 1].map((o) => Math.log(Math.max(y[Math.min(n - 1, Math.max(0, k + o))], 1e-12))), den = L[0] - 2 * L[1] + L[2], top = { f: x[k] + (den ? 0.5 * (L[0] - L[2]) / den : 0) * dx, v: y[k] };
    const line = (fr) => { const i = Math.round((fr - x[0]) / dx); if (i < 4 || i > n - 5) return null; let m = i; for (let j = i - 2; j <= i + 2; j++) if (y[j] > y[m]) m = j;
      const near = []; for (let j = 7; j <= 22; j++) [i - j, i + j].forEach((q) => { if (q >= 0 && q < n) near.push(y[q]); }); near.sort((a, b) => a - b); return { f: fr, v: y[m], d: db(y[m] / top.v), sure: y[m] > 3.16 * near[near.length >> 1] }; };
    const h = []; if (sineOnly) for (let q = 2; q <= 9; q++) { const e = line(top.f * q); if (e) h.push(Object.assign(e, { n: q })); }
    const sure = h.filter((e) => e.sure), use = sure.length ? sure : h, thd = use.length ? db(Math.sqrt(use.reduce((s, e) => s + e.v * e.v, 0)) / top.v) : null;
    const hum = [50, 60, 100, 120, 150, 180].filter((q) => Math.abs(q - top.f) > 12 * dx && dx < 8).map(line).filter((e) => e && e.sure).sort((a, b) => b.v - a.v)[0];
    const peaks = []; for (let i = 3; i < n - 3; i++) if (x[i] > 15 && y[i] > 4 * floor && !(Math.abs(i - k) > 3 && Math.abs(i - k) < 16 && y[i] < 1e-4 * top.v) && y[i] === Math.max(...y.slice(i - 3, i + 4))) peaks.push({ f: x[i], v: y[i] });
    peaks.sort((a, b) => b.v - a.v);
    return { top, h, thd, sure: sure.length > 0, big: sure.slice().sort((a, b) => b.v - a.v)[0], floor, hum, peaks: peaks.slice(0, 8) };
  }

  // ---------------------------------------------------------------- stored curves
  function keepSave() { let k = KEEP; while (k.length) { try { K.store.set('curves', k); if (JSON.stringify(k).length < 3e6) return; } catch (e) { /* full */ } k = k.slice(1); } K.store.set('curves', []); }
  function curveList() {
    $('curvelist').innerHTML = KEEP.map((k, i) => `<div class="cv"><input type="checkbox" data-i="${i}" aria-label="Show" ${k.on ? 'checked' : ''}><span class="sw" style="background:var(${k.color})"></span><button class="n" data-i="${i}" title="${esc(k.name)}, ${esc((PAGES.find((p) => p[0] === k.mode) || [])[1])}. Click to rename">${esc(k.name)}</button><button class="x" data-i="${i}" aria-label="Remove">\u00d7</button></div>`).join('') || '<p class="mut small">None yet. Solid: channel 1, dashed: channel 2.</p>';
    const all = (q, fn) => $('curvelist').querySelectorAll(q).forEach((e) => fn(e, KEEP[+e.dataset.i], +e.dataset.i)), done = () => { keepSave(); curveList(); paint(); };
    all('input', (e, k) => { e.onchange = () => { k.on = e.checked; done(); }; });
    all('.x', (e, k, i) => { e.onclick = () => { KEEP.splice(i, 1); done(); }; });
    all('.n', (e, k) => { e.onclick = () => { const n = prompt('Name of this curve', k.name); if (n) { k.name = n.slice(0, 60); done(); } }; });
  }
  $('keepcurve').onclick = () => {
    const c = TAB === 'unit' ? [] : raw(); if (!c.length) { say('There is nothing on this page to store yet', 'warn'); return; }
    const fr = FR[TAB], used = KEEP.map((k) => k.color), n = PAGES.find((p) => p[0] === TAB)[1];
    KEEP.push({ name: `${n} ${K.hms(Date.now() / 1000)}`, mode: TAB, on: true, color: KEPT.find((q) => !used.includes(q)) || KEPT[KEEP.length % KEPT.length], src: fr && (fr.sweep === 'dbfs' ? 'dbfs' : fr.set.gtype === 'digital' ? null : fr.set.gvolt),
      c: c.map((q) => ({ fn: q.fn, ch: q.ch, x: q.x.map((v) => +v.toPrecision(7)), y: q.y.map((v) => (ok(v) ? +v.toPrecision(5) : null)) })) });
    keepSave(); curveList(); paint();
  };
  function csv() {
    const D = P.data(); if (!D || !D.curves.length) return;
    const lines = ['curve,x (' + D.xlabel + '),y,unit']; D.curves.forEach((c) => c.x.forEach((v, i) => lines.push([`"${c.name.replace(/"/g, '""')}"`, v, ok(c.y[i]) ? c.y[i] : '', c.unit].join(','))));
    K.save(`upl-${TAB}-${K.fileStamp()}.csv`, new Blob([lines.join('\n')], { type: 'text/csv' }));
  }
  $('save').onclick = async () => {
    $('save').disabled = true; $('saved').textContent = 'Saving\u2026';
    const r = await post('save', { label: $('label').value.trim() || TAB });
    $('saved').innerHTML = r.href ? `<a href="/results/${encodeURI(r.href)}" target="_blank">Open the report</a><br>${esc(r.headline)}` : esc(r.error || 'It failed'); $('save').disabled = false;
  };

  // ---------------------------------------------------------------- the UPL page
  const OPT = { B1: 'Low distortion generator', B2: 'Digital audio, 48 kHz', B29: 'Digital audio, 96 kHz', B4: 'Remote control', B5: 'Loudspeaker monitor', B6: 'Extended analysis', B8: 'Mobile phone test', B10: 'Automatic sequences', B21: 'Digital audio protocol', B22: 'Jitter and interface test', B23: 'Coded audio', B33: 'Line measurement, O.33' };
  function unit() {
    $('unitinfo').innerHTML = st.idn ? `<p><b>${esc(st.idn)}</b> on ${esc(st.sim ? 'the simulator' : st.port)}</p><p>${(st.opt || []).map((o) => `<span class="pill" title="${esc(OPT[o] || '')}">${esc(o)}${OPT[o] ? ' ' + esc(OPT[o]) : ''}</span>`).join(' ')}</p>` : '<p class="mut">Not connected.</p>';
    ['reset', 'unlatch', 'cmd'].forEach((i) => { $(i).disabled = st.state !== 'on'; });
    const p = $('log'), end = p.scrollHeight - p.scrollTop - p.clientHeight < 40;
    p.textContent = (st.log || []).map(([t, c, r]) => `${K.hms(t)}  ${c}${r ? '\n          \u2190 ' + r : ''}`).join('\n'); if (end) p.scrollTop = p.scrollHeight;
  }
  $('scpi').onsubmit = async (e) => { e.preventDefault(); const c = $('cmd').value.trim(); if (!c) return; const r = await post('scpi', { cmd: c }); if (r.error) say(`The UPL refused ${c}: ${r.error}`, 'bad'); else say(r.reply ? `${c}: ${r.reply.slice(0, 200)}` : `${c}: accepted`); $('cmd').select(); };
  $('reset').onclick = () => post('reset'); $('unlatch').onclick = () => post('unlatch');

  // ---------------------------------------------------------------- connection and buttons
  async function ports() {
    const sel = $('portsel'); let saved = '', d = {};
    const list = (extra) => { sel.innerHTML = '<option value="sim">Simulator, no UPL needed</option>' + extra + '<option value="?">Other\u2026</option>'; };
    list('');
    try { saved = (await K.getJSON('/api/conn')).port || ''; } catch (e) { /* as if there is none */ }
    try { d = await K.getJSON('/api/ports', 16000); } catch (e) { /* no list */ }
    const all = [...(d.serial || []).map(([p, n]) => [p, `${p} \u2014 ${n || 'serial'}`]), ...((d.gpib || []).length <= 4 ? (d.gpib || []) : []).map((g) => [g, g])];
    if (saved && !all.some((a) => a[0] === saved)) all.unshift([saved, saved]);
    if (!all.some((a) => /^GPIB/.test(a[0]))) all.push(['GPIB0::20::INSTR', 'GPIB, address 20']);
    list(all.map(([v, n]) => `<option value="${esc(v)}">${esc(n)}</option>`).join(''));
    sel.value = K.store.get('port', saved || 'sim'); if (sel.selectedIndex < 0) sel.value = saved || 'sim';
  }
  $('portsel').onchange = () => { $('portman').style.display = $('portsel').value === '?' ? '' : 'none'; };
  $('connect').onclick = () => { if (st.state !== 'off') { post('disconnect'); return; } const p = $('portsel').value === '?' ? $('portman').value.trim() : $('portsel').value; if ($('portsel').value !== '?') K.store.set('port', p); post('connect', { port: p, keep: $('keep').checked }); };
  const gen = () => set({ gon: !S.gon }), run = () => post('run', { on: !st.running }), single = () => post('run', { single: true });
  $('gen').onclick = gen; $('run').onclick = run; $('single').onclick = single; $('panic').onclick = () => post('panic');
  document.addEventListener('keydown', (e) => {
    const go = { F4: gen, F5: run, F7: single, F8: () => $('keepcurve').click(), Escape: () => post('panic') }[e.key];
    if (!go || e.ctrlKey || e.altKey || e.shiftKey || e.repeat || st.state !== 'on') return;
    e.preventDefault(); go();
  });

  curveList(); ports(); poll();
})();
