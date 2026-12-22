/* R&S UPL web UI. Lists the test scripts (argparse introspected server-side), builds a form for
   the one you pick, runs it as a subprocess and streams its output, then shows the report. */
(function () {
  K.init({ storePrefix: 'upl-' });
  const $ = K.$;
  // Our server reads JSON bodies; the kit's K.post sends form-urlencoded (and can't carry nested
  // objects like args/answers), so use this JSON poster for every POST to the server.
  const jpost = (url, data) => fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data || {}) });
  window.jpost = jpost;
  let TESTS = [], GROUPS = [], CUR = null, CURSUB = null, ES = null, CLK = null;
  const AUDIO = {};   // cached device lists: {out: [...], in: [...]}

  // ---------------------------------------------------------------- connection
  // The dropdown value is a tagged string: "s:COM2" serial, "r:GPIB0::20::INSTR" a discovered
  // resource, "g:" the GPIB address entry, "m:" manual. resolvePort() turns the current choice
  // (+ handshake / address / manual field) into the actual --port string.
  async function loadPorts(saved) {
    let d = {};
    try { d = await K.getJSON('/api/ports', 16000); } catch (e) {}
    const sel = $('portsel'); sel.innerHTML = '';
    const grp = (lbl) => { const g = document.createElement('optgroup'); g.label = lbl; sel.appendChild(g); return g; };
    if ((d.serial || []).length) {
      const g = grp('Serial');
      d.serial.forEach(([name, desc]) => add(g, 's:' + name, desc ? name + ' — ' + desc : name));
    }
    const gpib = d.gpib || [];
    const gg = grp('GPIB');
    add(gg, 'g:', 'GPIB — address…');                         // always available (handles phantom list)
    if (gpib.length && gpib.length <= 4) gpib.forEach((r) => add(gg, 'r:' + r, r));
    const gm = grp('Other'); add(gm, 'm:', 'Enter manually…');
    // restore the saved port as the selection
    selectSaved(saved || '');
    updateConn(false);
  }
  function add(g, value, label) { const o = document.createElement('option'); o.value = value; o.textContent = label; g.appendChild(o); }
  function selectSaved(port) {
    const sel = $('portsel');
    const bare = port.replace(/,xon$/i, '');
    if (/^GPIB/i.test(port)) {
      if ([...sel.options].some((o) => o.value === 'r:' + port)) sel.value = 'r:' + port;
      else { sel.value = 'g:'; const m = port.match(/::(\d+)::/); if (m) $('gpibaddr').value = m[1]; }
    } else if (/^COM/i.test(bare)) {
      const v = 's:' + bare;
      if ([...sel.options].some((o) => o.value === v)) sel.value = v; else { sel.value = 'm:'; $('portman').value = port; }
      if (/,xon$/i.test(port)) $('handshake').value = 'xon';
    } else if (port) { sel.value = 'm:'; $('portman').value = port; }
  }
  function resolvePort() {
    const v = $('portsel').value;
    if (v === 'g:') return 'GPIB0::' + ($('gpibaddr').value || '20') + '::INSTR';
    if (v === 'm:') return $('portman').value.trim();
    if (v.startsWith('r:')) return v.slice(2);
    if (v.startsWith('s:')) { const p = v.slice(2); return $('handshake').value === 'xon' ? p + ',xon' : p; }
    return '';
  }
  function updateConn(save = true) {
    const v = $('portsel').value;
    $('gpibwrap').style.display = v === 'g:' ? '' : 'none';
    $('portman').style.display = v === 'm:' ? '' : 'none';
    $('serialopts').style.display = v.startsWith('s:') ? '' : 'none';
    const port = resolvePort();
    $('connpill') && K.pill('connpill', port ? 'set · not probed' : 'no port', '');
    if (save && port) jpost('/api/conn', { port });
  }
  ['portsel', 'gpibaddr', 'portman', 'handshake'].forEach((id) => {
    const el = $(id); if (el) el.addEventListener('change', () => updateConn());
  });
  $('rescan').onclick = async () => { $('rescan').disabled = true; delete AUDIO.in; delete AUDIO.out; fillAudio(); await loadPorts(resolvePort()); $('rescan').disabled = false; };

  async function loadConn() {
    let saved = '';
    try { saved = (await K.getJSON('/api/conn')).port || ''; } catch (e) {}
    await loadPorts(saved);
  }
  $('probe').onclick = async () => {
    const port = resolvePort();
    if (!port) { $('probest').textContent = 'pick a port first'; return; }
    $('probe').disabled = true; $('probest').textContent = 'probing…';
    K.pill('connpill', 'probing…', '');
    try {
      const r = await (await jpost('/api/probe', { port })).json();
      $('probest').textContent = r.reply || '';
      K.pill('connpill', r.ok ? 'UPL online' : 'no reply', r.ok ? 'ok' : 'bad');
    } catch (e) { $('probest').textContent = 'request failed'; K.pill('connpill', 'error', 'bad'); }
    $('probe').disabled = false;
  };

  // ---------------------------------------------------------------- catalogue
  async function loadTests() {
    const d = await K.getJSON('/api/tests');
    TESTS = d.tests; GROUPS = d.groups; renderTests();
  }
  function renderTests() {
    const box = $('tests'); box.innerHTML = '';
    for (const g of GROUPS) {
      const items = TESTS.filter((t) => t.group === g);
      if (!items.length) continue;
      const h = document.createElement('div'); h.className = 'grp'; h.textContent = g; box.appendChild(h);
      for (const t of items) {
        const b = document.createElement('button');
        b.className = 't' + (t.spec.ok ? '' : ' err') + (CUR && CUR.id === t.id ? ' on' : '');
        b.innerHTML = K.esc(t.title) + (t.spec.ok ? '' : '<small>' + K.esc(t.spec.error || 'cannot load') + '</small>');
        b.onclick = () => { selectTest(t); $('formcard').scrollIntoView({ behavior: 'smooth', block: 'start' }); };
        box.appendChild(b);
      }
    }
  }

  // ---------------------------------------------------------------- the form
  const MAIN = new Set(['source', 'device', 'fs', 'bits', 'aes17', 'dry_run', 'vin', 'unbal', 'mono',
    'dut', 'dut_port', 'dut_out', 'volume', 'preserve', 'wav', 'external', 'exclusive']);
  function selectTest(t) {
    CUR = t; CURSUB = null; renderTests();
    const fc = $('formcard'); fc.className = 'card form'; fc.innerHTML = '';
    if (!t.spec.ok) { fc.innerHTML = '<h2>' + K.esc(t.title) + '</h2><p class="note warn">This script could not be read: ' + K.esc(t.spec.error || '') + '</p>'; return; }
    const s = t.spec;
    fc.insertAdjacentHTML('beforeend', '<h2>' + K.esc(t.title) + '</h2>');
    const desc = (s.description || '').trim().split('\n')[0];
    if (desc) fc.insertAdjacentHTML('beforeend', '<p class="desc">' + K.esc(desc) + '</p>');

    // globals (skip the ones the connection / run folder handle automatically)
    const HIDE = new Set(['port', 'baud', 'outdir']);
    const globals = (s.options || []).filter((o) => !HIDE.has(o.dest) && o.dest !== 'label');
    if (globals.length) {
      const fs = document.createElement('fieldset');
      fs.innerHTML = '<legend>Options</legend>';
      // a long list shows what you usually set; the rest folds away
      const more = globals.length > 8 ? globals.filter((o) => !MAIN.has(o.dest) && !o.required && !o.positional) : [];
      globals.filter((o) => !more.includes(o)).forEach((o) => fs.appendChild(fieldRow(o)));
      if (more.length) {
        const adv = document.createElement('details'); adv.className = 'adv';
        adv.innerHTML = '<summary>Advanced (' + more.length + ')</summary>';
        more.forEach((o) => adv.appendChild(fieldRow(o)));
        fs.appendChild(adv);
      }
      fc.appendChild(fs);
    }

    // subcommand picker + its own options
    const subWrap = document.createElement('div'); subWrap.id = 'subwrap';
    fc.appendChild(subWrap);
    if (s.subcommands && s.subcommands.choices) {
      const names = Object.keys(s.subcommands.choices);
      const sel = document.createElement('select'); sel.id = 'subsel';
      names.forEach((n) => { const o = document.createElement('option'); o.value = n; o.textContent = n; sel.appendChild(o); });
      const row = document.createElement('div'); row.className = 'sub fld';
      row.innerHTML = '<label>' + K.esc(s.subcommands.dest || 'command') + '</label>';
      const wrap = document.createElement('div'); wrap.appendChild(sel);
      const hh = document.createElement('div'); hh.className = 'hh'; wrap.appendChild(hh);
      row.appendChild(wrap); subWrap.appendChild(row);
      const subOpts = document.createElement('div'); subOpts.id = 'subopts'; subWrap.appendChild(subOpts);
      sel.onchange = () => {
        CURSUB = sel.value;
        const c = s.subcommands.choices[sel.value] || {};
        hh.textContent = c.help || '';
        subOpts.innerHTML = '';
        if ((c.options || []).length) {
          const fs = document.createElement('fieldset');
          fs.innerHTML = '<legend>' + K.esc(sel.value) + ' options</legend>';
          c.options.forEach((o) => fs.appendChild(fieldRow(o)));
          subOpts.appendChild(fs);
        }
      };
      sel.onchange();
    }

    // label + run
    fc.insertAdjacentHTML('beforeend',
      '<div class="fld labelf"><label>Run label</label><input id="labelf" placeholder="names the results folder"></div>');
    const bar = document.createElement('div'); bar.className = 'runbar';
    bar.innerHTML = '<button id="go">Run</button><span id="gosave"></span><span class="mut" id="goerr"></span>';
    fc.appendChild(bar);
    $('go').onclick = run;
    saveSetupButton($('gosave'), () => ({ test: t.id, sub: CURSUB, args: collect(), label: $('labelf').value.trim() }));
    if (fc.querySelector('[data-audio]')) fillAudio();
  }

  // Fill the --device picker with this PC's outputs (a DAC) or inputs (an ADC), cached. The scan
  // takes a moment, so a value set meanwhile (openInForm) waits in data-want.
  async function fillAudio() {
    document.querySelectorAll('select[data-audio]').forEach(async (sel) => {
      const isIn = sel.dataset.audio === 'in', key = isIn ? 'in' : 'out';
      if (!AUDIO[key]) {
        try { const d = await K.getJSON(isIn ? '/api/audio-in' : '/api/audio', 22000); AUDIO[key] = d.inputs || d.outputs || []; } catch (e) { AUDIO[key] = []; }
      }
      const list = AUDIO[key], cur = sel.dataset.want || sel.value;
      const opts = ['<option value="">(pick the ' + (isIn ? 'ADC input' : 'DAC output') + ')</option>'].concat(
        list.map(([i, name, rate]) => '<option value="' + i + '">' + K.esc(i + ' — ' + name) + '</option>'));
      if (!list.length) opts.push('<option value="" disabled>no WASAPI ' + (isIn ? 'inputs' : 'outputs') + ' found</option>');
      sel.innerHTML = opts.join('');
      const named = sel.dataset.wantName;      // from a saved setup: its number may have changed
      if (named) { const hit = list.filter(([i, n]) => n === named); sel.value = hit.length === 1 ? hit[0][0] : (hit.find(([i]) => String(i) === cur) || [''])[0]; }
      else sel.value = cur;
      delete sel.dataset.want; delete sel.dataset.wantName;
    });
  }

  function fieldRow(o) {
    const row = document.createElement('div');
    const name = o.flags && o.flags.length ? o.flags[o.flags.length - 1].replace(/^--?/, '') : o.dest;
    row.className = 'fld' + (o.is_flag ? ' flag' : '') + (o.required ? ' req' : '');
    row.dataset.dest = o.dest;
    row.dataset.kind = o.is_flag ? 'flag' : (o.positional ? 'pos' : 'opt');
    const lab = '<label for="f_' + o.dest + '">' + K.esc(o.positional ? o.dest : name) + '</label>';
    let ctrl;
    if (o.dest === 'device') {
      // a picker of WASAPI outputs, or inputs where the script says so (filled after render)
      const isIn = /\binput\b/i.test(o.help || '');
      ctrl = '<div><select id="f_device" data-audio="' + (isIn ? 'in' : 'out') + '"><option value="">(scanning…)</option></select>'
        + '<div class="hh">' + (isIn ? 'the ADC’s Windows recording input (WASAPI)' : 'the USB DAC’s Windows output (WASAPI exclusive) — set its volume to 100% and turn off enhancements') + '</div></div>';
      row.innerHTML = lab + ctrl;
      return row;
    }
    if (o.is_flag) {
      // ticked = "pass this flag"; never pre-ticked: default true belongs to a --no-... flag
      ctrl = '<span><input type="checkbox" id="f_' + o.dest + '"> <span class="hh">' + K.esc(o.help || '') + '</span></span>';
      row.innerHTML = ctrl + lab;  // checkbox first for flags
    } else if (o.choices) {
      const opts = (o.positional ? [] : ['']).concat(o.choices)
        .map((c) => '<option value="' + K.esc(c) + '"' + (String(o.default) === c ? ' selected' : '') + '>' + K.esc(c || '(default)') + '</option>').join('');
      ctrl = '<div><select id="f_' + o.dest + '">' + opts + '</select>' + hh(o) + '</div>';
      row.innerHTML = lab + ctrl;
    } else {
      const num = o.type === 'int' || o.type === 'float';
      const ph = o.default != null && o.default !== false ? 'default ' + o.default : (o.positional ? 'required' : '');
      ctrl = '<div><input id="f_' + o.dest + '"' + (num ? ' type="number" step="any"' : '') +
        ' placeholder="' + K.esc(ph) + '">' + hh(o) + '</div>';
      row.innerHTML = lab + ctrl;
    }
    return row;
  }
  function hh(o) { return o.help ? '<div class="hh">' + K.esc(o.help) + '</div>' : ''; }

  function collect() {
    const args = {};
    document.querySelectorAll('#formcard .fld[data-dest]').forEach((row) => {
      const el = $('f_' + row.dataset.dest); if (!el) return;
      if (row.dataset.kind === 'flag') { if (el.checked) args[row.dataset.dest] = true; }
      else { const v = el.value.trim(); if (v !== '') args[row.dataset.dest] = v; }
    });
    return args;
  }

  // ---------------------------------------------------------------- run + stream
  async function run() {
    if (!CUR) return;
    // required positionals / required options must be filled
    const missing = [];
    document.querySelectorAll('#formcard .fld.req[data-dest]').forEach((row) => {
      const el = $('f_' + row.dataset.dest);
      if (el && row.dataset.kind !== 'flag' && !el.value.trim()) missing.push(row.dataset.dest);
    });
    if (missing.length) { $('goerr').textContent = 'needs: ' + missing.join(', '); return; }
    $('goerr').textContent = '';
    const body = { test: CUR.id, sub: CURSUB, args: collect(), label: $('labelf') ? $('labelf').value.trim() : '' };
    const r = await jpost('/api/run', body);
    if (!r.ok) { $('goerr').textContent = (await r.json()).error || ('HTTP ' + r.status); return; }
    openRun(CUR.title + (CURSUB ? ' / ' + CURSUB : ''));
  }

  function openRun(title) {
    $('runcard').style.display = '';
    $('runout').textContent = '';
    $('reportframe').style.display = 'none'; $('reportlink').style.display = 'none'; $('explainbtn').style.display = 'none';
    $('runcard').scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    stream(title, 0);
  }

  function setStatus(s) { K.pill('runstatus', s, s); $('runstatus').className = 'pill ' + s; $('runstatus').textContent = s; }

  // title, and seconds already run (a page reloaded mid-run). The server sends every line so far
  // first, also when the browser reconnects by itself, so each connection starts from empty.
  function stream(title, elapsed) {
    if (ES) { ES.close(); ES = null; }
    clearInterval(CLK);
    $('runtitle').textContent = title;
    setStatus('running'); stopButtons(true, false); $('askrow').style.display = 'none'; $('runresult').style.display = 'none';
    const out = $('runout'), t0 = Date.now() - elapsed * 1000;
    const tick = () => { $('runclock').textContent = K.clock((Date.now() - t0) / 1000, true); };
    tick(); CLK = setInterval(tick, 1000);
    let part = null, ask = null;
    const show = (fn) => {
      const atBottom = out.scrollTop + out.clientHeight >= out.scrollHeight - 4;
      if (part) { part.remove(); part = null; }
      clearTimeout(ask);
      fn();
      if (atBottom) out.scrollTop = out.scrollHeight;
    };
    const es = ES = new EventSource('/api/run/stream');
    es.onopen = () => { out.textContent = ''; part = null; };
    es.onmessage = (e) => show(() => out.append(JSON.parse(e.data) + '\n'));
    // text with no newline that stays: the script is asking for something
    es.addEventListener('partial', (e) => show(() => {
      part = document.createElement('span'); part.className = 'partial'; part.textContent = JSON.parse(e.data);
      out.appendChild(part);
      ask = setTimeout(() => { if (ES === es && $('askrow').style.display === 'none') { $('askrow').style.display = ''; $('askin').focus(); } }, 500);
    }));
    es.addEventListener('done', (e) => {
      const d = JSON.parse(e.data);
      clearTimeout(ask); clearInterval(CLK);
      setStatus(d.status || 'complete'); stopButtons(false, false); $('askrow').style.display = 'none';
      es.close(); ES = null;
      showResult(d);
      if (d.result_href) {
        const href = '/results/' + d.result_href;
        $('reportlink').href = href; $('reportlink').style.display = '';
        $('explainbtn').style.display = ''; $('explainbtn').onclick = () => explainRun(d.result_href, $('explainbtn'));
        const fr = $('reportframe'); fr.src = href; fr.style.display = '';
      }
      loadRuns();
    });
  }
  // the finished run in one line; a run its pre-flight check stopped can be started anyway
  function showResult(d) {
    const box = $('runresult');
    if (!d.headline) return;
    box.className = d.status; box.textContent = d.headline; box.style.display = '';
    if (!d.request) return;
    const bar = document.createElement('div'); bar.className = 'bar';
    const again = (b, extra) => startRun(Object.assign({}, d.request, { args: Object.assign({}, d.request.args, extra) })).then((err) => { if (err) flash(b, err); });
    button(bar, 'Check again', (b) => again(b, {}));
    button(bar, 'Change settings', () => openInForm(d.request.test, d.request.sub, d.request.args, d.request.label, d.request.device_name), 'hbtn');
    button(bar, 'Run anyway', (b) => again(b, { no_preflight: true }), 'hbtn');
    box.appendChild(bar);
  }
  // Stop asks the script to finish its current reading; only then is Force stop offered
  function stopButtons(running, stopping) {
    $('stopbtn').style.display = running ? '' : 'none';
    $('stopbtn').disabled = stopping; $('stopbtn').textContent = stopping ? 'Stopping…' : 'Stop';
    $('forcebtn').style.display = running && stopping ? '' : 'none';
  }
  $('stopbtn').onclick = () => { stopButtons(true, true); jpost('/api/run/stop', {}); };
  $('forcebtn').onclick = () => {
    if (confirm('End the test at once? In the middle of a GPIB transfer this can hang the UPL until you switch it off and on.')) jpost('/api/run/stop', { force: true });
  };
  $('askrow').onsubmit = (e) => { e.preventDefault(); jpost('/api/run/input', { text: $('askin').value }); $('askin').value = ''; };

  // resume a run already in progress (e.g. after a page reload)
  async function resume() {
    try {
      const s = await K.getJSON('/api/run/status');
      if (s.status === 'running') { $('runcard').style.display = ''; stream(s.title || '', s.elapsed || 0); if (s.stopping) stopButtons(true, true); }
    } catch (e) {}
  }

  // ---------------------------------------------------------------- recent runs
  let CMP = null;     // the first run picked for a comparison
  async function compareWith(r, btn) {
    if (!CMP) { CMP = r; loadRuns(); return; }
    btn.disabled = true; btn.textContent = 'Comparing…';
    let d; try { d = await (await jpost('/api/compare', { a: CMP.href, b: r.href })).json(); } catch (e) { d = { error: 'the comparison failed' }; }
    btn.disabled = false;
    if (!d.ok) { btn.textContent = 'Compare with this'; $('cmpmsg').textContent = d.error; return; }
    CMP = null; loadRuns();
    const url = '/results/' + d.href;
    $('cmplink').href = url; $('cmpframe').src = url;
    $('cmpexplain').onclick = () => explainRun(d.href, $('cmpexplain'));
    $('cmpcard').style.display = ''; $('cmpcard').scrollIntoView({ behavior: 'smooth', block: 'start' });
  }
  $('cmpclose').onclick = () => { $('cmpcard').style.display = 'none'; $('cmpframe').src = 'about:blank'; };

  async function loadRuns() {
    try {
      const d = await K.getJSON('/api/runs');
      const box = $('runs'); box.innerHTML = '';
      if (CMP) {
        const bar = document.createElement('div'); bar.className = 'cmpbar'; bar.setAttribute('role', 'status');
        bar.innerHTML = '<div>Comparing <b>' + K.esc(CMP.label || CMP.test) + '</b> (' + K.esc(CMP.started || '') + '). Pick another ' + K.esc(CMP.test) + ' run below.</div><div class="msg bad" id="cmpmsg"></div>';
        button(bar, 'Cancel', () => { CMP = null; loadRuns(); }, 'hbtn');
        box.appendChild(bar);
      }
      // while picking the second run, only (and all) those it can be compared with
      const list = CMP ? d.runs.filter((r) => r.comparable && r.test === CMP.test && r.href !== CMP.href) : (d.runs || []).slice(0, 40);
      list.forEach((r) => {
        const a = document.createElement('a'); a.href = '/results/' + r.href; a.target = '_blank';
        const st = (r.status || '').replace('complete', 'complete');
        a.innerHTML = '<span class="st ' + K.esc(st) + '">' + K.esc(st) + '</span> <span class="rt">' + K.esc(r.label || r.test) + '</span>'
          + '<div class="rh">' + K.esc((r.test || '') + ' · ' + (r.started || '')) + '</div>'
          + (r.headline ? '<div class="rh res">' + K.esc(r.headline) + '</div>' : '');
        const row = document.createElement('div'); row.className = 'run'; row.appendChild(a);
        const x = document.createElement('button'); x.className = 'hbtn'; x.textContent = 'Explain with AI';
        x.title = 'Copies this result as a prompt; paste it into any AI';
        x.onclick = () => explainRun(r.href, x); if (!CMP) row.appendChild(x);
        if (r.again) {
          const g = document.createElement('button'); g.className = 'hbtn'; g.textContent = 'Run again';
          // an audio device known only by its old number has to be picked again
          const pick = r.again.args.device && !r.again.device_name;
          g.title = pick ? 'Opens the form with the same settings, to pick the audio device' : 'Runs this test again with the same settings';
          g.onclick = async () => {
            if (pick) { openInForm(r.again.test, r.again.sub, Object.assign({}, r.again.args, { device: '' }), r.again.label); $('goerr').textContent = 'pick the audio device, then Run'; return; }
            const err = await startRun(r.again); if (err) flash(g, err);
          };
          if (!CMP) row.appendChild(g);
        }
        if (r.comparable) button(row, CMP ? 'Compare with this' : 'Compare', (b) => compareWith(r, b), CMP ? '' : 'hbtn');
        box.appendChild(row);
      });
      if (!box.children.length) box.innerHTML = '<p class="mut">No runs yet.</p>';
    } catch (e) {}
  }

  // ---------------------------------------------------------------- device tiles + saved setups
  function flash(btn, text) { const was = btn.dataset.was || (btn.dataset.was = btn.textContent); btn.textContent = text; setTimeout(() => { btn.textContent = was; }, 3500); }
  function button(box, text, fn, cls) { const b = document.createElement('button'); b.textContent = text; if (cls) b.className = cls; b.onclick = () => fn(b); box.appendChild(b); return b; }

  async function loadStart() {
    let d; try { d = await K.getJSON('/api/start'); } catch (e) { return; }
    const tiles = $('tiles'); tiles.innerHTML = '';
    d.tiles.forEach((t) => {
      button(tiles, '', () => Guided.open(t.answers, t.label), 'gopt').innerHTML = '<b>' + K.esc(t.label) + '</b><span class="mut">' + K.esc(t.hint) + '</span>';
    });
    $('setupserr').textContent = d.error || '';
    $('setupsbox').style.display = d.setups.length ? '' : 'none';
    const box = $('setups'); box.innerHTML = '';
    d.setups.forEach((s) => {
      const t = TESTS.find((x) => x.id === s.test), row = document.createElement('div'); row.className = 'setup';
      const what = [t ? t.title : s.test + ' (no longer there)', s.sub, s.args.fs && s.args.fs + ' Hz', s.device_name, s.args.dry_run && 'DRY RUN'].filter(Boolean).join(' · ');
      row.innerHTML = '<div class="sd"><b>' + K.esc(s.name) + '</b><div class="mut">' + K.esc(what) + '</div>'
        + (s.note ? '<div class="mut">' + K.esc(s.note) + '</div>' : '') + '</div>';
      if (t) {
        button(row, 'Run', async (b) => { const err = await startRun(Object.assign({}, s, { title: s.name, named: true })); if (err) flash(b, err); });
        button(row, 'Edit', () => openInForm(s.test, s.sub, s.args, s.label, s.device_name), 'hbtn');
      }
      button(row, 'Delete', async () => {
        if (!confirm('Delete the setup ' + s.name + '?')) return;
        await jpost('/api/setups/delete', { name: s.name }); loadStart();
      }, 'hbtn');
      box.appendChild(row);
    });
  }

  // "Save setup" -> a name box in its place -> saved. get() gives {test, sub, args, label, note}
  window.saveSetupButton = (host, get) => {
    const reset = () => { host.innerHTML = ''; host.className = ''; return button(host, 'Save setup', ask, 'hbtn'); };
    const ask = () => {
      host.innerHTML = ''; host.className = 'savebox';
      const inp = document.createElement('input'); inp.placeholder = 'name, e.g. Dongle quick check'; inp.maxLength = 80; inp.setAttribute('aria-label', 'Setup name');
      host.appendChild(inp);
      const msg = document.createElement('span'); msg.className = 'mut';
      const save = async (b) => {
        b.disabled = true;
        const cfg = Object.assign({}, get(), { name: inp.value });
        try {
          let r = await (await jpost('/api/setups/save', cfg)).json();
          if (r.exists && confirm(r.error + ' Replace it?')) r = await (await jpost('/api/setups/save', Object.assign(cfg, { overwrite: true }))).json();
          if (r.ok) { flash(reset(), 'Saved'); loadStart(); return; }
          msg.textContent = r.error;
        } catch (e) { msg.textContent = 'not saved'; }
        b.disabled = false;
      };
      const ok = button(host, 'Save', save);
      button(host, 'Cancel', reset, 'hbtn'); host.appendChild(msg);
      inp.onkeydown = (e) => { if (e.key === 'Enter') { e.preventDefault(); ok.click(); } };
      inp.focus();
    };
    reset();
  };

  $('refreshruns').onclick = () => { loadTests().then(loadStart); loadRuns(); };
  $('wizbtn').onclick = () => { if (window.Wizard) Wizard.open(TESTS); };
  $('guidedbtn').onclick = () => { if (window.Guided) Guided.open(); };

  // after the wizard saves a new test: reload the catalogue and open it
  window.reloadAfterWizard = async (id) => {
    await loadTests();
    const t = TESTS.find((x) => x.id === id);
    if (t) selectTest(t);
  };

  // launch a resolved {test, sub, args, label, title} (used by the guided builder)
  window.startRun = async (cfg) => {
    const r = await jpost('/api/run', { test: cfg.test, sub: cfg.sub, args: cfg.args || {}, label: cfg.label || '', device_name: cfg.device_name || '' });
    if (!r.ok) { try { return (await r.json()).error || ('HTTP ' + r.status); } catch (e) { return 'HTTP ' + r.status; } }
    const t = TESTS.find((x) => x.id === cfg.test), sub = cfg.sub && !cfg.named ? ' / ' + cfg.sub : '';
    openRun((cfg.title || (t ? t.title : cfg.test)) + sub);
    return null;
  };
  // open the full form for a test, pre-filling some fields (so guided -> "tweak in form" works)
  window.hasTest = (id) => TESTS.some((x) => x.id === id && x.spec.ok);
  window.canDryRun = (id) => TESTS.some((x) => x.id === id && (x.spec.options || []).some((o) => o.dest === 'dry_run'));
  window.openInForm = (id, sub, args, label, deviceName) => {
    const t = TESTS.find((x) => x.id === id); if (!t) return;
    if (deviceName) { delete AUDIO.in; delete AUDIO.out; }     // look again: it may have just been plugged in
    selectTest(t);
    if (sub && $('subsel')) { $('subsel').value = sub; $('subsel').onchange(); }
    Object.entries(args || {}).forEach(([k, v]) => { const el = $('f_' + k); if (!el) return; if (el.type === 'checkbox') el.checked = !!v; else { el.value = v; if (el.dataset.audio) { el.dataset.want = v; if (deviceName) el.dataset.wantName = deviceName; } }
      const adv = el.closest('details'); if (adv) adv.open = true; });
    if (label && $('labelf')) $('labelf').value = label;
    $('formcard').scrollIntoView({ behavior: 'smooth', block: 'start' });
  };

  loadConn(); loadTests().then(loadStart); loadRuns(); resume();
})();
