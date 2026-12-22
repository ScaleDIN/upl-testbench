/* The plugins: what is installed, and what is on GitHub to pick from. Nothing installs without a click. */
(function () {
  const $ = K.$;
  const STATE = { new: 'not installed', newer: 'update available', installed: 'installed', unusable: "can't be used here" };
  let shown = false;
  function say(text, cls) { $('plmsg').textContent = text; $('plmsg').className = 'msg ' + (cls || ''); }
  function draw(rows) {
    $('pllist').innerHTML = '';
    rows.forEach((p) => {
      const row = document.createElement('div'); row.className = 'setup';
      const st = p.state === 'newer' ? 'version ' + p.version + ' available' : p.state ? STATE[p.state] : p.error ? 'has a problem' : 'installed';
      row.innerHTML = '<div class="sd"><b>' + K.esc(p.title) + '</b> <span class="mut">' + K.esc(p.have || p.version) + '</span>'
        + (p.about ? '<div class="mut">' + K.esc(p.about) + '</div>' : '')
        + '<div class="' + (p.state === 'new' || p.state === 'newer' ? 'warn' : p.why || p.error ? 'bad' : 'ok') + '">' + K.esc(st) + (p.why || p.error ? ': ' + K.esc(p.why || p.error) : '') + '</div></div>';
      if (p.url) { const a = document.createElement('a'); a.href = p.url; a.target = '_blank'; a.rel = 'noopener'; a.textContent = 'See the code'; row.appendChild(a); }
      if (!p.why && (p.state === 'new' || p.state === 'newer')) {
        const b = document.createElement('button'); b.textContent = p.state === 'new' ? 'Install' : 'Update';
        b.onclick = () => install(p, b); row.appendChild(b);
      }
      $('pllist').appendChild(row);
    });
  }
  async function mine() { try { draw((await K.getJSON('/api/plugins')).plugins); } catch (e) { say("The page's server doesn't answer.", 'bad'); } }
  async function look() {
    $('plbtn').disabled = true; say('Looking on GitHub\u2026');
    try {
      const d = await (await jpost('/api/plugins/list')).json();
      if (d.error) say("Couldn't look: " + d.error + '.', 'bad');
      else {
        draw(d.plugins);
        const n = d.plugins.filter((p) => !p.why && (p.state === 'new' || p.state === 'newer')).length;
        say(n ? n + ' to install or update.' : d.plugins.length ? 'Nothing new.' : 'There are no plugins on GitHub yet.', n ? 'warn' : 'ok');
      }
    } catch (e) { say("Couldn't look: the page's server doesn't answer.", 'bad'); }
    $('plbtn').disabled = false;
  }
  async function install(p, b) {
    document.querySelectorAll('#pllist button').forEach((x) => { x.disabled = true; });
    b.textContent = 'Installing\u2026';
    let d; try { d = await (await jpost('/api/plugins/install', { key: p.key, version: p.version })).json(); } catch (e) { d = { error: "the page's server doesn't answer" }; }
    await look();
    if (d.ok) { say(p.title + ' ' + p.version + ' is installed.' + (d.kept ? ' The old one is in ' + d.kept + '.' : ''), 'ok'); $('refreshruns').click(); }
    else say("Couldn't install " + p.title + ': ' + (d.error || 'it failed') + '.', 'bad');
  }
  $('plbtn').onclick = look;
  $('d-plugins').addEventListener('toggle', () => { if ($('d-plugins').open && !shown) { shown = true; mine(); } });
  if ($('d-plugins').open) { shown = true; mine(); }
})();
