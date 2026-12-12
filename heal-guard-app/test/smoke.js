// Smoke test of the real app: node test/smoke.js [--shot <name>] [--no-check] (from heal-guard-app).
// Starts a second Electron instance (own user-data dir, remote debugging on 127.0.0.1:9333, no --start-all, so it
// starts no module), reads the page through the DevTools protocol, saves screenshots to test/shots/, then closes it.
// It never clicks a start / stop / kill button: the only clicks are the process-table toggle, a log filter chip and
// a key-log row (all local to the page).
//   --shot <name>  screenshot name (default "after"): test/shots/<name>.png and, with the new UI, <name>-procs.png
//                  (process table expanded)
//   --no-check     only screenshot and print the page (for the old UI: before.png)
const { spawn } = require('child_process');
const fs = require('fs');
const os = require('os');
const path = require('path');

const appDir = path.resolve(__dirname, '..');
const exe = require('electron'); // the platform's binary (electron.exe on Windows, electron on Linux)
const userData = fs.mkdtempSync(path.join(os.tmpdir(), 'hga-smoke-'));
const shots = path.join(__dirname, 'shots');
const PORT = 9333;
const SIZE = { width: 1500, height: 940 };
const argv = process.argv.slice(2);
const shotName = argv.includes('--shot') ? argv[argv.indexOf('--shot') + 1] : 'after';
const noCheck = argv.includes('--no-check');
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// one DevTools connection: commands by id, events collected
function connect(url) {
  const ws = new WebSocket(url);
  const pending = new Map();
  const events = [];
  let next = 1;
  ws.addEventListener('message', (ev) => {
    const m = JSON.parse(ev.data);
    if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); } else if (m.method) events.push(m);
  });
  const send = (method, params = {}, ms = 10000) => new Promise((resolve, reject) => {
    const id = next++;
    const t = setTimeout(() => { pending.delete(id); reject(new Error(`timeout ${method}`)); }, ms);
    pending.set(id, (m) => { clearTimeout(t); m.error ? reject(new Error(`${method}: ${m.error.message}`)) : resolve(m.result); });
    ws.send(JSON.stringify({ id, method, params }));
  });
  const evaluate = async (expr) => {
    const r = await send('Runtime.evaluate', { expression: expr, returnByValue: true, awaitPromise: true });
    if (r.exceptionDetails) throw new Error(`evaluate: ${r.exceptionDetails.exception?.description || r.exceptionDetails.text}`);
    return r.result?.value;
  };
  return { ws, send, evaluate, events, open: new Promise((r, j) => { ws.onopen = r; ws.onerror = j; }) };
}

async function shot(c, name) {
  const { data } = await c.send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: false });
  fs.mkdirSync(shots, { recursive: true });
  const f = path.join(shots, `${name}.png`);
  fs.writeFileSync(f, Buffer.from(data, 'base64'));
  console.log(`screenshot ${f}`);
}

let failed = 0;
function check(name, cond, detail) {
  if (cond) return;
  failed++;
  console.log(`FAIL ${name}${detail !== undefined ? ': ' + JSON.stringify(detail) : ''}`);
}

// runs in the page: 4000 sample log lines of a fight (the formats of decide/runner.py), formatted and drawn like real
// ones; the real rows are kept in window.__saved
function sampleFight() {
  /* global allRows, keyRows, P, format, rerender, counts, hide */
  window.__saved = { all: allRows.slice(), key: keyRows.slice() };
  const M = { heal: 'Owenheal', tank: 'Owentank', paladin: 'Owenlight', frost: 'Owenfrost', rogue: 'Owenblade' };
  const mob = (k) => ({ id: String(17379390965411746000 + k), name: ['Defias Pillager', 'Defias Looter', 'Riverpaw Mystic'][k % 3] });
  const ok = (spell, ms = 90) => ({ ok: true, ms, tried: spell ? [{ spell, ok: true }] : undefined });
  const lines = [];
  const t0 = Date.now() - 4000 * 300;
  let n = 0;
  const push = (d, rec) => lines.push({ raw: JSON.stringify(rec), daemon: d, member: M[d] || null,
    rec: { t: new Date(t0 + n++ * 300).toISOString(), ...rec } });
  for (let r = 0; lines.length < 4000; r++) {
    const m = mob(Math.floor(r / 40));
    const fight = Math.floor(r / 40) % 2 === 1;
    if (!fight) {
      for (const d of ['heal', 'frost', 'paladin', 'rogue']) {
        if (r % 3 === 0) push(d, { action: { do: 'follow', target: '2136', target_name: 'Owentank', why: `Owentank ${8 + (r % 5)} yd` }, by: `${M[d]}/B_out_of_combat/follow_main`, result: ok(null, 40) });
        else if (r % 3 === 1) push(d, { hold: `${M[d]}/B_out_of_combat/follow_main` });
      }
      if (r % 10 === 0) push('paladin', { action: { do: 'cast', spell: 'Blessing of Might', target: '2136', target_name: 'Owentank' }, by: 'Owenlight/B_out_of_combat/buffs', result: ok('Blessing of Might') });
      continue;
    }
    push('tank', r % 6 === 0 ? { action: { do: 'cast', spell: 'Taunt', target: m.id, target_name: m.name }, by: 'Owentank/C_fight/taunt', result: ok('Taunt') }
      : { action: { do: 'attack', target: m.id, target_name: m.name }, by: 'Owentank/C_fight/hit', result: ok(null, 30) });
    push('heal', r % 8 === 0 ? { action: { do: 'cast', spell: 'Flash Heal', target: '2136', target_name: 'Owentank', why: 'Owentank 34%' }, by: 'Owenheal/C_fight/C2_danger', result: ok('Flash Heal', 110) }
      : r % 4 === 0 ? { action: { do: 'cast', spell: 'Renew', target: '2136', target_name: 'Owentank', why: 'Owentank 71%' }, by: 'Owenheal/C_fight/C4_heal', result: ok('Renew') }
        : { action: { do: 'move', pos: [-9460 + (r % 3), 62, 56] }, by: 'Owenheal/C_fight/C3_safe_spot', result: ok(null, 50) });
    push('frost', r % 5 === 0 ? { action: { do: 'cast', spell: 'Frostbolt', target: m.id, target_name: m.name, fallback: [{ spell: 'Fire Blast' }] }, by: 'Owenfrost/C_fight/C4_nuke',
      result: { ok: true, ms: 130, tried: [{ spell: 'Frostbolt', ok: false, why: 'target', detail: 'sight' }, { spell: 'Fire Blast', ok: true }] } }
      : r % 7 === 0 ? { action: { do: 'cast', spell: 'Frostbolt', target: m.id, target_name: m.name }, by: 'Owenfrost/C_fight/C4_nuke',
        result: { ok: false, error: 'no spell was cast', tried: [{ spell: 'Frostbolt', ok: false, why: 'target', detail: 'range' }] } }
        : r % 13 === 0 ? { action: { do: 'cast', spell: 'Polymorph', target: mob(99).id, target_name: 'Riverpaw Mystic', why: '变羊 Riverpaw Mystic' }, by: 'Owenfrost/C_fight/C3_group/polymorph', result: ok('Polymorph', 140) }
          : { action: { do: 'cast', spell: 'Frostbolt', target: m.id, target_name: m.name }, by: 'Owenfrost/C_fight/C4_nuke', result: ok('Frostbolt', 120) });
    push('rogue', r % 9 === 0 ? { action: { do: 'cast', spell: 'Kick', target: m.id, target_name: m.name }, by: 'Owenblade/C_fight/C2_interrupt', result: ok('Kick') }
      : { action: { do: 'cast', spell: 'Sinister Strike', target: m.id, target_name: m.name, fallback: [{ spell: 'Eviscerate' }] }, by: 'Owenblade/C_fight/C5_assist',
        result: r % 4 ? ok('Sinister Strike', 60) : { ok: false, error: 'no spell was cast', tried: [{ spell: 'Sinister Strike', ok: false, why: 'power' }, { spell: 'Eviscerate', skip: 'not_ready' }] } });
    push('paladin', r % 11 === 0 ? { action: { do: 'cast', spell: 'Holy Light', target: '2201', target_name: 'Owenheal' }, by: 'Owenlight/C_fight/save_healer', result: ok('Holy Light', 150) }
      : { action: { do: 'attack', target: m.id, target_name: m.name }, by: 'Owenlight/C_fight/assist', result: ok(null, 30) });
    if (r % 40 === 39) push('collector', { member: 'Owenblade', life: 'died' });
    if (r % 40 === 20) push('common', { main: 'Owenlight', was: 'Owentank', why: 'Owentank 太远' });
  }
  lines.length = 4000;
  allRows.length = 0;
  keyRows.length = 0;
  let s = 1e6;
  for (const l of lines) {
    const f = format(l);
    Object.assign(f, { daemon: l.daemon, member: l.member, seq: s++, raw: l.raw });
    allRows.push(f);
    if (f.key) keyRows.push(f);
  }
  const a = performance.now();
  P.all.follow = true;
  P.key.follow = true;
  rerender(P.all);
  rerender(P.key);
  counts();
  const drawMs = Math.round(performance.now() - a);
  const b = performance.now();
  hide.type.add('hold');
  rerender(P.all);
  hide.type.delete('hold');
  rerender(P.all);
  const filterMs = Math.round((performance.now() - b) / 2);
  return { rows: allRows.length, key: keyRows.length, shown: P.all.groups.length, folded: P.all.groups.filter((g) => g.count > 1).length, drawMs, filterMs };
}

// what the page shows (works on the old and the new UI)
const READ = `(() => {
  const q = (s) => document.querySelector(s);
  const all = [...document.querySelectorAll('#all .ln')];
  return {
    title: document.title,
    sub: q('#sub')?.textContent,
    modules: [...document.querySelectorAll('.dcard, .mod')].map((c) => c.textContent),
    settings: ['#poll-s', '#status-s'].map((s) => q(s)?.value),
    procSummary: q('#proc-summary')?.textContent ?? null,
    procs: [...document.querySelectorAll('#proc-rows tr')].map((r) => r.textContent.slice(0, 90)),
    warn: q('#proc-warn')?.textContent,
    startAllDisabled: q('#btn-start-all')?.disabled,
    allLines: all.length,
    lastLines: all.slice(-6).map((l) => l.textContent.slice(0, 160)),
    keyLines: document.querySelectorAll('#key .ln').length,
    allCount: q('#all-count')?.textContent,
    keyCount: q('#key-count')?.textContent,
    msg: (q('#msg-text') || q('#msg'))?.textContent,
  };
})()`;

(async () => {
  const child = spawn(exe, ['.', `--user-data-dir=${userData}`, `--remote-debugging-port=${PORT}`], { cwd: appDir, stdio: ['ignore', 'pipe', 'pipe'] });
  let err = '';
  child.stderr.on('data', (d) => { err += d; });
  let code = 0;
  try {
    let page = null;
    for (let i = 0; i < 40 && !page; i++) {
      await sleep(500);
      try { page = (await (await fetch(`http://127.0.0.1:${PORT}/json`)).json()).find((p) => p.type === 'page'); } catch { /* not up yet */ }
    }
    if (!page) throw new Error('no page');
    const c = connect(page.webSocketDebuggerUrl);
    await c.open;
    // errors from the page's own start: enable the domains, fix the viewport, then reload
    await c.send('Runtime.enable');
    await c.send('Log.enable');
    await c.send('Page.enable');
    await c.send('Emulation.setDeviceMetricsOverride', { ...SIZE, deviceScaleFactor: 1, mobile: false });
    await c.send('Page.reload', { ignoreCache: true });
    await sleep(7000); // status (2 s), process list (CIM, up to a few s), log tail
    const out = await c.evaluate(READ);
    console.log(JSON.stringify(out, null, 2));
    await shot(c, shotName);

    if (!noCheck) {
      const ui = await c.evaluate(`(() => {
        const q = (s) => document.querySelector(s);
        const box = (s) => { const r = q(s)?.getBoundingClientRect(); return r ? { w: Math.round(r.width), h: Math.round(r.height) } : null; };
        return {
          buttons: ['#btn-start-all', '#btn-stop-all', '#btn-kill', '#btn-settings', '#poll-apply', '#opt-dry', '#all-clear', '#all-restore',
            '#key-clear', '#key-restore', '#cfg-save', '#cfg-dir', '#cfg-py', '#poll-s', '#status-s', '#all-q', '#proc-toggle']
            .filter((s) => !q(s)),
          modules: document.querySelectorAll('.mod').length,
          moduleButtons: document.querySelectorAll('.mod .go, .mod .stop').length,
          moduleStates: [...document.querySelectorAll('.mod')].map((m) => m.className),
          modulesBox: box('#daemons'),
          procsOpen: !q('#procs').classList.contains('closed'),
          procTableVisible: q('#proc-table').offsetParent !== null,
          roleChips: document.querySelectorAll('#all-who .chip').length,
          typeChips: document.querySelectorAll('#all-type .chip').length,
          keyChips: document.querySelectorAll('#key-kinds .chip').length,
          logBox: box('#all'),
          keyBox: box('#key'),
          rowParts: q('#all .ln .who') !== null && q('#all .ln .t') !== null,
          emptyBodies: ['#all', '#key'].map((s) => [...document.querySelectorAll(s + ' .ln .x')].filter((x) => !x.textContent.trim()).length),
          bodyHidden: [...document.querySelectorAll('#all .ln .x > span')].filter((x) => x.offsetParent === null).length,
          following: q('#all-jump').classList.contains('hidden') && q('#key-jump').classList.contains('hidden'),
          atBottom: (() => { const b = q('#all'); return b.scrollHeight - b.scrollTop - b.clientHeight < 30; })(),
          folded: document.querySelectorAll('#all .ln .rep').length,
          legacyRows: document.querySelectorAll('#proc-rows tr.legacy').length,
          summaryWarn: q('#procs').classList.contains('warn'),
        };
      })()`);
      console.log('ui', JSON.stringify(ui));
      check('controls present', ui.buttons.length === 0, ui.buttons);
      check('7 module pills', ui.modules === 7, ui.modules);
      check('start + stop on each pill', ui.moduleButtons === 14, ui.moduleButtons);
      check('module strip is one row', ui.modulesBox && ui.modulesBox.h <= 60, ui.modulesBox);
      check('process table closed by default', !ui.procsOpen && !ui.procTableVisible, ui);
      check('role chips', ui.roleChips === 7, ui.roleChips);
      check('type chips', ui.typeChips === 5, ui.typeChips);
      check('key kind chips', ui.keyChips === 6, ui.keyChips);
      check('logs get most of the height', ui.logBox && ui.logBox.h >= 600, ui.logBox);
      check('full log has rows', out.allLines > 0, out.allLines);
      check('row parts', ui.rowParts, ui);
      check('every row has a visible body', ui.emptyBodies.every((n) => n === 0) && ui.bodyHidden === 0, [ui.emptyBodies, ui.bodyHidden]);
      check('auto-scroll follows at start', ui.following && ui.atBottom, [ui.following, ui.atBottom]);
      check('legacy warning shown when old guards run', !ui.legacyRows || (ui.summaryWarn && /旧版/.test(out.procSummary || '')), out.procSummary);

      // expand the process table (a local toggle), screenshot, close it again
      await c.evaluate(`document.querySelector('#proc-toggle').click()`);
      await sleep(400);
      const open = await c.evaluate(`({ open: !document.querySelector('#procs').classList.contains('closed'),
        visible: document.querySelector('#proc-table').offsetParent !== null, rows: document.querySelectorAll('#proc-rows tr').length })`);
      check('process table opens', open.open && open.visible && open.rows > 0, open);
      await shot(c, `${shotName}-procs`);
      await c.evaluate(`document.querySelector('#proc-toggle').click()`); // closed again

      // the warning look, with a SAMPLE process list drawn into the page only (renderProcs; no IPC, nothing is listed
      // or killed for real): six old teamfight guards and the healer guard twice. The next 4 s poll draws the real list.
      const warn = await c.evaluate(`(() => {
        const at = new Date().toISOString();
        const py = '"C:\\\\Program Files\\\\Python312\\\\python.exe"';
        const old = ['party_poller', 'heal_guard', 'tank_guard', 'paladin_guard', 'frost_guard', 'rogue_guard'].map((n, i) => ({ pid: 990001 + i,
          daemon: 'legacy', script: n + '.py', label: '旧版 ' + n + '.py', owner: 'other_app', mode: 'live', created: at,
          cmd: py + ' -I C:\\\\Users\\\\Administrator\\\\Desktop\\\\wow\\\\teamfight\\\\watch\\\\' + n + '.py --parent-pid 43080 (示例)' }));
        const heal = [990101, 990102].map((pid, i) => ({ pid, daemon: 'heal', label: '治疗', owner: i ? 'external' : 'other_app', mode: 'live', created: at,
          cmd: py + ' -m decide Owenheal --quiet (示例)' }));
        renderProcs([...old, ...heal]);
        return { warn: document.querySelector('#procs').classList.contains('warn'), text: document.querySelector('#proc-warn').textContent,
          summary: document.querySelector('#proc-summary').textContent, healPill: document.querySelector('.mod.r-heal').className,
          healState: document.querySelector('.mod.r-heal .st').textContent };
      })()`);
      check('sample: warning shown', warn.warn && /旧版/.test(warn.text) && /多个进程/.test(warn.text) && /dup/.test(warn.healPill), warn);
      await shot(c, `${shotName}-warn`);
      await c.evaluate(`document.querySelector('#proc-toggle').click()`);
      await sleep(300);
      await shot(c, `${shotName}-warn-procs`);
      await c.evaluate(`(async () => { await refreshProcs(); })()`); // back to the real list
      console.log('sample warning', JSON.stringify(warn));
      await c.evaluate(`document.querySelector('#proc-toggle').click()`);

      // a role chip hides that role's rows; a second click shows them again
      const chip = await c.evaluate(`(async () => {
        const ch = document.querySelector('#all-who .chip[data-who="heal"]');
        const n = () => document.querySelectorAll('#all .ln[data-who="heal"]').length;
        const before = n(); ch.click(); await new Promise((r) => setTimeout(r, 300));
        const hidden = n(); ch.click(); await new Promise((r) => setTimeout(r, 300));
        return { before, hidden, again: n() };
      })()`);
      check('role chip filters', chip.hidden === 0 && chip.again === chip.before, chip);

      // clicking a key event marks the matching row in the full log
      const loc = await c.evaluate(`(async () => {
        const k = document.querySelector('#key .ln');
        if (!k) return { skipped: true };
        k.click(); await new Promise((r) => setTimeout(r, 400));
        return { marked: document.querySelectorAll('#all .ln.flash').length };
      })()`);
      check('key event locates a full-log row', loc.skipped || loc.marked === 1, loc);
      console.log('locate', JSON.stringify(loc), 'chip', JSON.stringify(chip));

      // a busy fight at the cap: 4000 SAMPLE lines of the five guards drawn into the page only (the real rows are put
      // back afterwards): times one full redraw and one filter change, screenshot <name>-sample.png
      const perf = await c.evaluate(`(${sampleFight.toString()})()`);
      console.log('sample fight', JSON.stringify(perf));
      check('4000 rows draw fast', perf.rows === 4000 && perf.drawMs < 1500 && perf.filterMs < 1500, perf);
      check('sample folds the repeats', perf.shown < perf.rows && perf.folded > 0, perf);
      await sleep(300);
      await shot(c, `${shotName}-sample`);
      await c.evaluate(`(() => { allRows.splice(0, allRows.length, ...window.__saved.all); keyRows.splice(0, keyRows.length, ...window.__saved.key);
        rerender(P.all); rerender(P.key); counts(); return true; })()`);
    }

    const errors = c.events.filter((m) => m.method === 'Runtime.exceptionThrown'
      || (m.method === 'Runtime.consoleAPICalled' && m.params.type === 'error')
      || (m.method === 'Log.entryAdded' && m.params.entry.level === 'error'))
      .map((m) => m.params.exceptionDetails?.exception?.description || m.params.exceptionDetails?.text
        || m.params.entry?.text || (m.params.args || []).map((a) => a.value ?? a.description).join(' '));
    if (errors.length) console.log('page errors:\n' + errors.slice(0, 20).join('\n'));
    if (!noCheck) check('no page errors', !errors.length, errors.length);
    c.ws.close();
    if (failed) code = 1;
    console.log(failed ? `${failed} smoke check(s) failed` : noCheck ? 'captured (no checks)' : 'smoke checks passed');
  } catch (e) {
    console.log('FAIL', e.message);
    code = 1;
  } finally {
    child.kill();
    await sleep(800);
    try { fs.rmSync(userData, { recursive: true, force: true }); } catch { /* still locked */ }
    const errs = err.split(/\r?\n/).filter((l) => l.trim() && !/DevTools listening|GPU|gpu|cache|Cache/.test(l));
    if (errs.length) console.log('stderr:\n' + errs.slice(0, 20).join('\n'));
    process.exit(code);
  }
})();
