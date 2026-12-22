/* Version, "Check for updates" and the notice under the title. The server asks GitHub, not this page. */
(function () {
  const $ = K.$;
  function show(d) {
    $('updver').textContent = d.version ? 'Version ' + d.version : 'Unknown version';
    $('updauto').checked = d.auto;
    $('updmore').style.display = d.newer ? '' : 'none';
    if (!d.newer) return;
    $('updlink').href = d.url;
    $('updhow').textContent = d.git
      ? 'To update: run "git pull" in the project folder, then start the page again.'
      : 'To update: unzip it into a new folder, then copy over your "results" folder, webui/setups.json and webui/state.json, plus any tests you made yourself.';
    $('updnotes').textContent = d.notes;
    $('sub').innerHTML = '<a href="#updcard">Version ' + K.esc(d.latest) + ' is available</a>';   // replaces the line, so nothing moves
  }
  function say(text, cls) { $('updmsg').textContent = text; $('updmsg').className = 'msg ' + (cls || ''); }
  function sayNewer(d) { if (d.newer) say('Version ' + d.latest + ' is available.', 'warn'); }

  $('updbtn').onclick = async () => {
    $('updbtn').disabled = true; say('Asking GitHub\u2026');
    try {
      const d = await (await jpost('/api/updates/check')).json();
      show(d);
      if (d.error) say('Couldn\'t check: ' + d.error + '.', 'bad');
      else if (d.newer) sayNewer(d);
      else say(d.version === d.latest ? 'You\'re up to date.' : 'You\'re up to date. The newest release is ' + d.latest + '.', 'ok');
    } catch (e) { say('Couldn\'t check: the page\'s server doesn\'t answer.', 'bad'); }
    $('updbtn').disabled = false;
  };
  $('updauto').onchange = async () => {
    const on = $('updauto').checked;
    try { await jpost('/api/updates/auto', { on }); if (on) quiet(); }
    catch (e) { $('updauto').checked = !on; say('Couldn\'t save that: the page\'s server doesn\'t answer.', 'bad'); }
  };
  // the daily check: says nothing when it fails or finds nothing
  async function quiet() {
    try { const d = await (await jpost('/api/updates/check', { auto: true })).json(); show(d); sayNewer(d); } catch (e) {}
  }
  K.getJSON('/api/updates').then((d) => { show(d); sayNewer(d); if (d.auto) quiet(); }).catch(() => {});
})();
