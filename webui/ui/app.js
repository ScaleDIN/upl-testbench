/* R&S UPL web UI. Lists the test scripts (argparse introspected server-side), builds a form for
   the one you pick, runs it as a subprocess and streams its output, then shows the report. */
(function () {
  K.init({ storePrefix: 'upl-' });
  const $ = K.$;
  // Our server reads JSON bodies; the kit's K.post sends form-urlencoded (and can't carry nested
  // objects like args/answers), so use this JSON poster for every POST to the server.
  const jpost = (url, data) => fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data || {}) });
  window.jpost = jpost;
  let TESTS = [], GROUPS = [], CUR = null, CURSUB = null, ES = null, AUDIO = null;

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
  $('rescan').onclick = async () => { $('rescan').disabled = true; await loadPorts(resolvePort()); $('rescan').disabled = false; };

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
        b.onclick = () => selectTest(t);
        box.appendChild(b);
      }
    }
  }

  // ---------------------------------------------------------------- the form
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
      globals.forEach((o) => fs.appendChild(fieldRow(o)));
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
    bar.innerHTML = '<button id="go">Run</button><span class="mut" id="goerr"></span>';
    fc.appendChild(bar);
    $('go').onclick = run;
    if (fc.querySelector('[data-audio]')) fillAudio();
  }

  // Fill any audio-output picker (the USB-DAC --device field) from /api/audio, cached.
  async function fillAudio() {
    if (!AUDIO) {
      try { AUDIO = (await K.getJSON('/api/audio', 22000)).outputs || []; } catch (e) { AUDIO = []; }
    }
    document.querySelectorAll('select[data-audio]').forEach((sel) => {
      const cur = sel.value;
      const opts = ['<option value="">(pick the DAC output)</option>'].concat(
        AUDIO.map(([i, name, rate]) => '<option value="' + i + '">' + K.esc(i + ' — ' + name) + '</option>'));
      if (!AUDIO.length) opts.push('<option value="" disabled>no WASAPI outputs found</option>');
      sel.innerHTML = opts.join('');
      sel.value = cur;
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
      // the PC audio OUTPUT for --source pc: a picker of WASAPI outputs (filled after render)
      ctrl = '<div><select id="f_device" data-audio="1"><option value="">(scanning outputs…)</option></select>'
        + '<div class="hh">the USB DAC’s Windows output (WASAPI exclusive) — set its volume to 100% and turn off enhancements</div></div>';
      row.innerHTML = lab + ctrl;
      return row;
    }
    if (o.is_flag) {
      ctrl = '<span><input type="checkbox" id="f_' + o.dest + '"' + (o.default === true ? ' checked' : '') + '> <span class="hh">' + K.esc(o.help || '') + '</span></span>';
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
    openRun();
  }

  function openRun() {
    $('runcard').style.display = '';
    $('runout').textContent = '';
    $('reportframe').style.display = 'none'; $('reportlink').style.display = 'none';
    $('runcard').scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    stream();
  }

  function setStatus(s) { K.pill('runstatus', s, s); $('runstatus').className = 'pill ' + s; $('runstatus').textContent = s; }

  function stream() {
    if (ES) { ES.close(); ES = null; }
    $('runtitle').textContent = CUR ? CUR.title + (CURSUB ? ' / ' + CURSUB : '') : '';
    setStatus('running'); $('stopbtn').style.display = '';
    const out = $('runout');
    const t0 = Date.now();
    const clk = setInterval(() => { if ($('runstatus').textContent === 'running') $('runclock').textContent = K.clock((Date.now() - t0) / 1000, true); }, 1000);
    ES = new EventSource('/api/run/stream');
    ES.onmessage = (e) => {
      const line = JSON.parse(e.data);
      const atBottom = out.scrollTop + out.clientHeight >= out.scrollHeight - 4;
      out.textContent += line + '\n';
      if (atBottom) out.scrollTop = out.scrollHeight;
    };
    ES.addEventListener('done', (e) => {
      const d = JSON.parse(e.data);
      setStatus(d.status || 'complete'); $('stopbtn').style.display = 'none';
      clearInterval(clk);
      ES.close(); ES = null;
      if (d.result_href) {
        const href = '/results/' + d.result_href;
        $('reportlink').href = href; $('reportlink').style.display = '';
        const fr = $('reportframe'); fr.src = href; fr.style.display = '';
      }
      loadRuns();
    });
    ES.onerror = () => { /* keep the last lines; server closes on done */ };
  }
  $('stopbtn').onclick = () => jpost('/api/run/stop', {});

  // resume a run already in progress (e.g. after a page reload)
  async function resume() {
    try {
      const s = await K.getJSON('/api/run/status');
      if (s.status === 'running') { $('runcard').style.display = ''; $('runtitle').textContent = s.title || ''; $('runout').textContent = s.lines.join('\n') + '\n'; setStatus('running'); $('stopbtn').style.display = ''; stream(); }
    } catch (e) {}
  }

  // ---------------------------------------------------------------- recent runs
  async function loadRuns() {
    try {
      const d = await K.getJSON('/api/runs');
      const box = $('runs'); box.innerHTML = '';
      (d.runs || []).slice(0, 40).forEach((r) => {
        const a = document.createElement('a'); a.href = '/results/' + r.href; a.target = '_blank';
        const st = (r.status || '').replace('complete', 'complete');
        a.innerHTML = '<span class="st ' + K.esc(st) + '">' + K.esc(st) + '</span> <span class="rt">' + K.esc(r.label || r.test) + '</span>'
          + '<div class="rh">' + K.esc((r.test || '') + ' · ' + (r.started || '')) + '</div>'
          + (r.headline ? '<div class="rh">' + K.esc(r.headline) + '</div>' : '');
        box.appendChild(a);
      });
      if (!box.children.length) box.innerHTML = '<p class="mut">No runs yet.</p>';
    } catch (e) {}
  }

  $('refreshruns').onclick = () => { loadTests(); loadRuns(); };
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
    const r = await jpost('/api/run', { test: cfg.test, sub: cfg.sub, args: cfg.args || {}, label: cfg.label || '' });
    if (!r.ok) { try { return (await r.json()).error || ('HTTP ' + r.status); } catch (e) { return 'HTTP ' + r.status; } }
    CUR = { id: cfg.test, title: cfg.title || cfg.test }; CURSUB = cfg.sub || null;
    openRun();
    return null;
  };
  // open the full form for a test, pre-filling some fields (so guided -> "tweak in form" works)
  window.openInForm = (id, sub, args) => {
    const t = TESTS.find((x) => x.id === id); if (!t) return;
    selectTest(t);
    if (sub && $('subsel')) { $('subsel').value = sub; $('subsel').onchange(); }
    Object.entries(args || {}).forEach(([k, v]) => { const el = $('f_' + k); if (!el) return; if (el.type === 'checkbox') el.checked = !!v; else el.value = v; });
    $('formcard').scrollIntoView({ behavior: 'smooth', block: 'start' });
  };

  loadConn(); loadTests(); loadRuns(); resume();
})();
