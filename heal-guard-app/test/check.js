// Offline checks of the app without Electron: node test/check.js (from heal-guard-app).
// main.js and renderer.js run in a vm with stubbed electron / DOM; nothing is started, the game is never called.
// The project's config files are copied to a temp dir first, so the real ones are never written.
const fs = require('fs');
const os = require('os');
const path = require('path');
const vm = require('vm');

const appDir = path.resolve(__dirname, '..');
const project = path.resolve(appDir, '..');
let failed = 0;
let passed = 0;
function check(name, cond, detail) {
  if (cond) { passed++; return; }
  failed++;
  console.log(`FAIL ${name}${detail !== undefined ? ': ' + (typeof detail === 'string' ? detail : JSON.stringify(detail)) : ''}`);
}
const j = (x) => JSON.parse(JSON.stringify(x)); // across vm realms
// main.js talks HTTP only to the long move's service (longmove/): never the real one from a check. Every request is
// recorded and fails at once (as if the service were not running).
const httpCalls = [];
const fakeReq = (rec) => {
  httpCalls.push(rec);
  const ee = new (require('events'))();
  ee.destroy = () => {};
  ee.end = (body) => { if (body !== undefined) rec.body = String(body); setImmediate(() => ee.emit('error', new Error('ECONNREFUSED (check.js)'))); };
  return ee;
};
const fakeHttp = {
  request: (u, opts, cb) => {
    const a = httpAnswers[String(u && u.href ? u.href : u)];
    if (a && typeof cb === 'function') { // a canned answer (the 发送模拟消息 checks)
      const rec = { path: String(u.href || u), method: (opts && opts.method) || 'GET', headers: opts && opts.headers };
      httpCalls.push(rec);
      const req = new (require('events'))(); req.destroy = () => {};
      req.end = (body) => {
        rec.body = body === undefined ? undefined : String(body);
        const res = new (require('events'))(); res.statusCode = a.status; res.setEncoding = () => {};
        setImmediate(() => { cb(res); res.emit('data', typeof a.body === 'function' ? a.body(rec) : a.body); res.emit('end'); });
      };
      return req;
    }
    return fakeReq({ path: u && u.pathname ? u.pathname : String(u), method: (opts && opts.method) || 'GET', at: Date.now() });
  },
  get: (u, opts, cb) => {
    const a = httpAnswers[String(u)];
    if (a && typeof cb === 'function') { // a canned answer (the 会话 panel's checks)
      httpCalls.push({ path: String(u), method: 'GET' });
      const req = new (require('events'))(); req.destroy = () => {};
      const res = new (require('events'))(); res.statusCode = a.status; res.setEncoding = () => {};
      setImmediate(() => { cb(res); res.emit('data', a.body); res.emit('end'); });
      return req;
    }
    const r = fakeReq({ path: String(u), method: 'GET' }); r.end(); return r;
  },
};
const httpAnswers = {}; // url -> {status, body}: answered instead of failing
let simChecks = Promise.resolve(); // the renderer's 发送模拟消息 checks (async)

// ---------------------------------------------------------------- main.js
const setPaths = {}; // app.setPath calls of main.js
function loadMain() {
  const src = fs.readFileSync(path.join(appDir, 'main.js'), 'utf8');
  const handlers = {};
  const electron = {
    app: { on() {}, getPath: () => os.tmpdir(), setPath: (k, v) => { setPaths[k] = v; }, whenReady: () => new Promise(() => {}),
      quit() {} },
    BrowserWindow: function BrowserWindow() {},
    ipcMain: { handle: (n, f) => { handlers[n] = f; } },
  };
  const sandbox = { require: (m) => (m === 'electron' ? electron : m === 'http' ? fakeHttp : require(m)), process, console, __dirname: appDir, setTimeout, URL,
    setInterval, clearInterval, Buffer, SharedArrayBuffer, Int32Array, Atomics };
  const api = vm.runInNewContext(`${src}
;({ DAEMONS, setConfig: (c) => { config = { ...config, ...c }; }, getConfig: () => config, projectSettings, writeCollectorConfig,
    collectorNow, annotate, refreshNames, names, paths, status, launch, sources, readNew, sightingsUrl, manualMove, grindRunning })`, sandbox, { filename: 'main.js' });
  return { api, handlers };
}

const { api: M, handlers: H } = loadMain();
// the app is named WOW-蜥蜴脑 (productName), but its settings stay in %APPDATA%\heal-guard-app
check('userData keeps the old settings folder', path.basename(setPaths.userData || '') === 'heal-guard-app', setPaths);

// process command lines -> module
const PY = '"C:\\Program Files\\Python312\\python.exe"';
const match = (cl) => Object.keys(M.DAEMONS).filter((k) => M.DAEMONS[k].re.test(cl));
check('match decide', j(match(`${PY} -m decide Owenheal --quiet --parent-pid 12`)).join() === 'heal');
check('match decide dry', j(match(`${PY} -m decide Owenblade --quiet --parent-pid 12 --dry-run`)).join() === 'rogue');
check('match collector', j(match(`${PY} -m collector --quiet --parent-pid 12`)).join() === 'collector');
check('match common', j(match('python -m common')).join() === 'common');
check('no skills_sync', match('python -m decide.skills_sync --write').length === 0);
check('no unittest', match('python -m unittest discover -s collector/tests -t .').length === 0);
check('no other member', match('python -m decide Owenheal2').length === 0);
check('start order', j(Object.keys(M.DAEMONS)).slice(0, 2).join() === 'collector,common');

// settings files, in a temp copy of the project
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'hga-'));
for (const d of ['collector', 'decide', 'data', 'logs']) fs.mkdirSync(path.join(tmp, d), { recursive: true });
fs.copyFileSync(path.join(project, 'collector', 'config.json'), path.join(tmp, 'collector', 'config.json'));
const decideCfg = JSON.stringify({ Owenheal: { other: 1 } }, null, 2);
fs.writeFileSync(path.join(tmp, 'decide', 'config.json'), decideCfg);
fs.writeFileSync(path.join(tmp, 'collector', '__main__.py'), '');
M.setConfig({ projectDir: tmp });

const before = fs.readFileSync(path.join(tmp, 'collector', 'config.json'), 'utf8');
check('collector config written', M.writeCollectorConfig(3, 7) === true);
const after = fs.readFileSync(path.join(tmp, 'collector', 'config.json'), 'utf8');
const cj = JSON.parse(after);
check('poll_s / status_s set', cj.poll_s === 3 && cj.status_s === 7, { poll_s: cj.poll_s, status_s: cj.status_s });
check('rest of the file kept', before.split('\n').length === after.split('\n').length
  && before.replace(/"poll_s": \d+/, '').replace(/"status_s": \d+/, '') === after.replace(/"poll_s": \d+/, '').replace(/"status_s": \d+/, ''));
check('members kept', JSON.stringify(cj.members) === JSON.stringify(JSON.parse(before).members));
const st = j(M.projectSettings());
check('settings read back', st.pollS === 3 && st.statusS === 7 && !('retreatYd' in st), st);

// the IPC handler validates first
check('poll 0 refused', H['poll:set'](null, 0, 2).ok === false);
check('status 1.5 refused', H['poll:set'](null, 2, 1.5).ok === false);
const okSet = j(H['poll:set'](null, 2, 4));
check('valid set', okSet.ok === true && okSet.pollS === 2 && okSet.statusS === 4 && !('retreatYd' in okSet), okSet);
const st2 = j(M.projectSettings());
check('valid set on disk', st2.pollS === 2 && st2.statusS === 4, st2);
check('decide/config.json never written (no back-off setting any more)',
  fs.readFileSync(path.join(tmp, 'decide', 'config.json'), 'utf8') === decideCfg);
check('project dir must hold the modules', H['config:save'](null, { projectDir: os.tmpdir(), python: 'python' }).ok === false);

// names for action targets, from the collector's record
fs.writeFileSync(path.join(tmp, 'data', 'snapshot.json'), JSON.stringify({ seq: 5, ts: Date.now() / 1000, poll_s: 1, status_s: 2, ok: ['Owentank'],
  members: { Owentank: { id: '2136' } }, mobs: [{ id: '17379390965411746134', name: 'Skeletal Horror' }] }));
M.refreshNames();
const rec = { action: { do: 'cast', spell: 'Flash Heal', target: '2136', fallback: [{ spell: 'Renew', target: '17379390965411746134' }] } };
M.annotate(rec);
check('member name', rec.action.target_name === 'Owentank', rec);
check('mob name', rec.action.fallback[0].target_name === 'Skeletal Horror', rec);
const now = j(M.collectorNow());
check('collector now', now.seq === 5 && now.ok === 1 && now.mobs === 1 && now.pollS === 1, now);
// the collector read nobody: rounds in a row and the first error (commander msg_aec226122a6e)
const snap = (seq, ok, ts = Date.now() / 1000) => fs.writeFileSync(path.join(tmp, 'data', 'snapshot.json'), JSON.stringify({ seq, ts, poll_s: 1, ok,
  members: { Owentank: ok.length ? { id: '2136', ok: true } : { id: '2136', ok: false, error: "connect: KeyError: 'wow_owenzb is not in /x/mcp.json'" },
    Owenheal: { id: '2137', ok: false, error: 'other' } }, mobs: [] }));
snap(10, []); const f1 = j(M.collectorNow());
check('read fail: first round', f1.allFailRounds === 1 && /^Owentank：connect: KeyError: 'wow_owenzb/.test(f1.firstError) && f1.allFailS === 0, f1);
check('read fail: same record twice counts once', j(M.collectorNow()).allFailRounds === 1);
snap(11, []); snap(13, []); const f3 = j(M.collectorNow());
check('read fail: a skipped seq still counts', f3.allFailRounds === 2, f3);
snap(14, ['Owentank']); const f0 = j(M.collectorNow());
check('read fail: one member read -> 0', f0.allFailRounds === 0 && f0.allFailS === null && f0.firstError === 'Owenheal：other', f0);
snap(15, []); snap(2, []); check('read fail: a restarted collector (lower seq) counts from 1', j(M.collectorNow()).allFailRounds === 1);
// members off the main's map (commander msg_f81c2d4d0d70 (3)): the main's map, else the map most are on
fs.writeFileSync(path.join(tmp, 'data', 'snapshot.json'), JSON.stringify({ seq: 20, ts: Date.now() / 1000, poll_s: 1, ok: ['Owentank'], mobs: [],
  members: { Owentank: { id: '2136', map: 369 }, Owenlight: { id: '2135', map: 369 }, Owenblade: { id: '2139', map: 369 },
    Owenheal: { id: '2137', map: 0, zone: 'Dun Morogh' }, Owenfrost: { id: '2138', map: 0, flying: true }, Gone: { ok: false, map: 1 } } }));
const om = j(M.collectorNow());
check('off map: the two on map 0, by the majority (no main file)', om.mainMap === 369 && om.offMap.map((x) => `${x.name}/${x.map}/${x.flying}`).join(',') === 'Owenheal/0/false,Owenfrost/0/true'
  && om.offMap.every((x) => x.offS === 0), om);
// the party walked by hand (commander msg_289d382a1192): since when the main moves while the long move does not walk
{
  const T0 = 1797188000;
  const cAt = (ts, x, ageS = 1) => ({ ageS, ts: T0 + ts, mainPos: [x, 0, 0] });
  const run = (steps) => steps.map(([ts, x, phase, grind, nowS]) => M.manualMove(cAt(ts, x), phase, grind, (T0 + nowS) * 1000));
  let r = run(Array.from({ length: 26 }, (_, k) => [k, 2 * k, 'idle', false, k]));
  check('manual move: moving 2 yd/s while idle counts from the 3rd s', r[2] === null && r[3] === 0 && r[23] === 20 && r[25] === 22, r);
  r = run([[26, 52, 'moving', false, 26], [27, 54, 'idle', false, 27]]);
  check('manual move: the long move walking resets it', r[0] === null, r);
  M.manualMove(null, 'idle', false);
  r = run([[100, 0, 'idle', false, 100], [101, 2, 'idle', false, 101], [102, 4, 'idle', false, 102], [103, 6, 'idle', true, 103]]);
  check('manual move: grind running is no manual move', r[3] === null, r);
  M.manualMove(null, 'idle', false);
  r = run([[200, 0, 'stopped', false, 200], [201, 0.5, 'stopped', false, 201], [202, 1, 'stopped', false, 202], [203, 1.5, 'stopped', false, 203]]);
  check('manual move: standing (1.5 yd in 3 s) is none', r.every((x) => x === null), r);
  check('manual move: an old record is none', M.manualMove({ ageS: 30, ts: T0, mainPos: [0, 0, 0] }, 'idle', false) === null);
  check('grind running: no pid file -> false', M.grindRunning() === false);
  M.manualMove(null, 'idle', false);
}
M.collectorNow(); snap(5, ['Owentank']); M.collectorNow(); // leave a good record for the checks below
const s = j(M.status());
check('status has 7 modules', s.daemons.length === 7 && s.daemons.every((d) => d.paths.log.startsWith(tmp)), s.daemons.map((d) => d.paths.log));
check('status heartbeat from pulse file', s.daemons.find((d) => d.id === 'collector').heartbeatAge !== null);

// ---------------------------------------------------------------- renderer.js
// a minimal DOM element: children, className with a working classList, the properties renderer.js sets
function el(tag) {
  const e = { tagName: tag, value: '', checked: true, textContent: '', className: '', title: '', dataset: {}, children: [], disabled: false,
    isConnected: true, scrollTop: 0, scrollHeight: 0, clientHeight: 0,
    appendChild(c) { this.children.push(c); return c; }, append(...c) { this.children.push(...c); },
    replaceChildren(...c) { this.children = c; }, querySelector: () => null, get childElementCount() { return this.children.length; },
    get firstChild() { return this.children[0] || { remove() {} }; }, remove() {}, scrollIntoView() {}, addEventListener() {}, focus() {}, select() {} };
  const names = () => e.className.split(/\s+/).filter(Boolean);
  e.classList = {
    add: (...c) => { e.className = [...new Set([...names(), ...c])].join(' '); },
    remove: (...c) => { e.className = names().filter((n) => !c.includes(n)).join(' '); },
    contains: (c) => names().includes(c),
    toggle: (c, force) => { const on = force === undefined ? !names().includes(c) : !!force; if (on) e.classList.add(c); else e.classList.remove(c); return on; },
  };
  return e;
}
const els = {};
let onLines = null;
const realStatus = s;
let fakeProcs = [];
const timers = [];
const intervals = []; // renderer.js setInterval calls
const rsandbox = {
  document: { querySelector: (q) => (els[q] = els[q] || el()), querySelectorAll: () => [], createElement: el, createTextNode: el,
    createDocumentFragment: el, addEventListener() {}, activeElement: null },
  window: { guard: { onLines: (fn) => { onLines = fn; }, status: async () => realStatus, processes: async () => fakeProcs, subscribe() {}, onProcChanged() {} } },
  localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
  setInterval: (fn, ms) => { intervals.push({ fn, ms }); }, setTimeout: (fn) => { timers.push(fn); return timers.length; }, clearTimeout() {}, console, confirm: () => true, Date, isNaN,
};
const R = vm.runInNewContext(`${fs.readFileSync(path.join(appDir, 'renderer', 'renderer.js'), 'utf8')}
;({ format, actText, resultText, resultParts, nodePath, placer, procSummary, refresh, refreshProcs, locate, P, allRows, keyRows, cards, guardAlert, readFail, readFailAlert, offMapAlert, manualHint, allVisible,
    TYPE_LABEL, KEY_TIP, MAX_ALL, hhmmss, renderSessions, refreshSessions, shortHandle, ORCA_REFRESH_MS, KEY_LABEL, sendSim, bagsLine })`, rsandbox, { filename: 'renderer.js' });
const TYPES = Object.keys(R.TYPE_LABEL);

// every line of the project's real logs formats without an error
let other = 0;
let lines = 0;
const realLines = []; // {raw, rec, src, daemon, member} as main.js sends them
const lootSrc = M.sources().find((x) => x.src === 'lootplus');
const lootOnly = (rec) => !!lootSrc && !!lootSrc.only && lootSrc.only(rec); // the same filter as main.js
const moveSrc = M.sources().find((x) => x.src === 'longmove');
const moveOnly = (rec) => !!moveSrc && !!moveSrc.only && moveSrc.only(rec); // ... and main.js LONGMOVE_ONLY
const grindSrc = M.sources().find((x) => x.src === 'grind');
const grindOnly = (rec) => !!grindSrc && !!grindSrc.only && grindSrc.only(rec);
for (const [daemon, file, member] of [['collector', 'collector.jsonl'], ['common', 'common.jsonl'], ['longmove', 'longmove.jsonl'],
  ['lootplus', 'lootplus.jsonl'], ['grind', 'grind.jsonl'],
  ...['Owenheal', 'Owentank', 'Owenlight', 'Owenfrost', 'Owenblade'].map((m) => [m === 'Owenheal' ? 'heal' : m === 'Owentank' ? 'tank' : m === 'Owenlight' ? 'paladin' : m === 'Owenfrost' ? 'frost' : 'rogue', `decide_${m}.jsonl`, m])]) {
  const text = fs.existsSync(path.join(project, 'logs', file)) ? fs.readFileSync(path.join(project, 'logs', file), 'utf8') : '';
  for (const raw of text.split(/\r?\n/).filter((x) => x.trim())) {
    lines++;
    let f;
    let rec = null;
    try { rec = JSON.parse(raw); } catch { /* the raw line */ }
    if (daemon === 'longmove' && !moveOnly(rec)) continue; // main.js passes only these of it (LONGMOVE_ONLY)
    if (daemon === 'lootplus' && !lootOnly(rec)) continue; // ... and loot+'s key lines (LOOT_ONLY)
    if (daemon === 'grind' && !grindOnly(rec)) continue; // ... and grind's (grindKey)
    realLines.push({ raw, rec, src: daemon, daemon, member: member || null });
    try { f = R.format({ raw, rec, daemon, member: member || null }); } catch (e) { check(`format ${file}`, false, `${e.message}: ${raw.slice(0, 160)}`); continue; }
    if (f.label === '其他') { other++; console.log(`  unformatted ${file}: ${raw.slice(0, 160)}`); }
    if (daemon === 'lootplus') check(`lootplus line has its format ${file}`, f.label !== '其他', raw.slice(0, 160));
    check(`text ${file}`, typeof f.text === 'string' && !/undefined/.test(f.text), `${f.text} <- ${raw.slice(0, 160)}`);
    check(`type ${file}`, TYPES.includes(f.type), `${f.type} <- ${raw.slice(0, 160)}`);
    if (rec && rec.action) {
      check(`parts ${file}`, Array.isArray(f.parts) && f.parts.every((p) => typeof p.s === 'string' && !/undefined/.test(p.s)) && typeof f.sig === 'string',
        `${JSON.stringify(f.parts)} <- ${raw.slice(0, 160)}`);
    }
  }
}
check('real log lines read', lines > 0, lines);
realLines.sort((a, b) => String(a.rec?.t || '').localeCompare(String(b.rec?.t || '')));

const T = (sec) => `2026-12-04T10:00:${String(sec).padStart(2, '0')}.00Z`;
const g = (rec, daemon = 'heal', member = 'Owenheal') => j(R.format({ raw: '', rec: { t: '2026-12-04T10:00:00.00Z', ...rec }, daemon, member }));
let f = g({ action: { do: 'cast', spell: 'Flash Heal', target: '2136', target_name: 'Owentank' }, by: 'Owenheal/C_fight/C2_danger',
  result: { ok: true, tool: 'cast', tried: [{ spell: 'Flash Heal', ok: true }], ms: 80 } });
check('danger key', f.key === 'danger' && f.label === '极速治疗' && f.text.includes('Owentank') && f.text.includes('战斗 › 极速治疗'), f);
check('ok result: badge and ms, no chain that only repeats the spell', f.parts.map((p) => p.s).join('|') === '施放 Flash Heal → Owentank|✓|80 ms|战斗 › 极速治疗', f.parts);
f = g({ action: { do: 'cast', spell: 'Polymorph', target: '17379390965411746134' }, by: 'Owenfrost/C_fight/C3_group/polymorph', result: { ok: null, dry_run: true, tried: [{ spell: 'Polymorph', dry_run: true }] } }, 'frost', 'Owenfrost');
check('polymorph key, dry run', f.key === 'polymorph' && f.text.includes('#746134') && f.text.includes('演练') && f.type === 'act', f);
f = g({ action: { do: 'cast', spell: 'Frostbolt', target: '1' }, by: 'Owenfrost/C_fight/C4_nuke',
  result: { ok: false, error: 'no spell was cast', tried: [{ spell: 'Frostbolt', ok: false, why: 'target', detail: 'sight' }, { spell: 'Fire Blast', skip: 'not_ready' }] } }, 'frost', 'Owenfrost');
check('failed key', f.key === 'failed' && f.type === 'fail' && f.text.includes('视线被挡') && f.text.includes('未就绪'), f);
check('failed chain parts', j(f.parts.slice(1, 4)).map((p) => `${p.c}:${p.s}`).join('|') === 'badge bad:✗ 失败|c-bad:Frostbolt(视线被挡)|c-skip:→ Fire Blast(未就绪)', f.parts);
f = g({ action: { do: 'cast', spell: 'Frostbolt', target: '1', fallback: [{ spell: 'Fire Blast' }] }, by: 'Owenfrost/C_fight/C4_nuke',
  result: { ok: true, ms: 120, tried: [{ spell: 'Frostbolt', ok: false, why: 'target', detail: 'sight' }, { spell: 'Fire Blast', ok: true }] } }, 'frost', 'Owenfrost');
check('fallback chain shown', f.parts.map((p) => p.s).join('|').includes('✓|Frostbolt(视线被挡)|→ Fire Blast✓|120 ms'), f.parts);
// Supervisor msg_01d4ec619ba4 batch 1 (decide/execute.py): A1 casting something (chain ends, the hold), A2 the same target
// skipped after sight / invalid, A3 the school lock-out's own time, A4 the server busy
f = g({ action: { do: 'cast', spell: 'Fire Blast', target: '1', fallback: [{ spell: 'Scorch', target: '1' }] }, by: 'Owenfrost/C_fight/C4_nuke',
  result: { ok: false, error: 'no spell was cast', tried: [{ spell: 'Fire Blast', ok: false, why: 'busy', left_ms: 1112, error: "cast: {'casting': {'left_ms': 1112}}" }] } }, 'frost', 'Owenfrost');
check('tried: busy shows the time left', f.text.includes('Fire Blast(正在施法，这一轮不再试，整轮等 1112 毫秒)') && !/undefined/.test(f.text), f);
f = g({ action: { do: 'cast', spell: 'Scorch', target: '1' }, by: 'Owenfrost/C_fight/C4_nuke',
  result: { ok: false, error: 'no spell was cast', tried: [{ spell: 'Scorch', skip: 'not_ready', for_s: 0.6, hold: 'busy' }, { spell: 'Frostbolt', skip: 'not_ready', for_s: 0.3, hold: 'gcd' }] } }, 'frost', 'Owenfrost');
check('tried: the hold names what holds', f.text.includes('Scorch(未就绪：正在施法)') && f.text.includes('Frostbolt(未就绪：公共冷却)'), f);
f = g({ action: { do: 'cast', spell: 'Revenge', target: '1', fallback: [{ spell: 'Sunder Armor', target: '1' }, { spell: 'Bloodrage', target: '1' }] }, by: 'Owentank/C_fight/threat',
  result: { ok: true, ms: 130, spell: 'Bloodrage', tried: [{ spell: 'Revenge', ok: false, why: 'target', detail: 'sight', target: '1' }, { spell: 'Sunder Armor', skip: 'same_target', after: 'sight' }, { spell: 'Bloodrage', ok: true }] } }, 'tank', 'Owentank');
check('tried: same target skipped after sight', f.parts.map((p) => p.s).join('|').includes('Revenge(视线被挡)|→ Sunder Armor(同一目标刚失败，跳过（视线被挡）)|→ Bloodrage✓'), f.parts);
f = g({ action: { do: 'cast', spell: 'Scorch', target: '1', fallback: [{ spell: 'Frostbolt', target: '1' }] }, by: 'Owenfrost/C_fight/C4_nuke',
  result: { ok: true, ms: 140, tried: [{ spell: 'Scorch', ok: false, why: 'school', lock_s: 5.0, error: "cast: ERR that spell's school is locked out by an interrupt (5037 ms left)" }, { spell: 'Frostbolt', ok: true }] } }, 'frost', 'Owenfrost');
check('tried: school lock with its time', f.parts.map((p) => p.s).join('|').includes('Scorch(法术系被锁，锁 5 秒)|→ Frostbolt✓'), f.parts);
f = g({ action: { do: 'cast', spell: 'Taunt', target: '1', fallback: [{ spell: 'Sunder Armor', target: '1' }] }, by: 'Owentank/C_fight/taunt',
  result: { ok: true, ms: 150, tried: [{ spell: 'Taunt', ok: false, why: 'server_busy', error: "cast: {'code': 'server_busy'}" }, { spell: 'Sunder Armor', ok: true }] } }, 'tank', 'Owentank');
check('tried: server busy, next one', f.parts.map((p) => p.s).join('|').includes('Taunt(服务器忙，不锁，换下一个)|→ Sunder Armor✓'), f.parts);
// review-skill-fallback-batch1-20261211 fix round (Supervisor msg_dd11195372cd): a type-restricted spell's invalid target
// marks that mob and the chain goes on; its later skip says by what; a school lock-out skips the same school's others
f = g({ action: { do: 'cast', spell: 'Polymorph', target: '1', fallback: [{ spell: 'Frostbolt', target: '1' }] }, by: 'Owenfrost/C_fight/C4_nuke',
  result: { ok: true, ms: 120, tried: [{ spell: 'Polymorph', ok: false, why: 'target', detail: 'invalid', marked: 'type', target: '1', error: 'cast: ERR invalid target for that spell' }, { spell: 'Frostbolt', ok: true }] } }, 'frost', 'Owenfrost');
check('tried: type-restricted invalid target, the chain goes on', f.parts.map((p) => p.s).join('|').includes('Polymorph(目标无效（类型限制，这只怪不再放，链接着试）)|→ Frostbolt✓'), f.parts);
f = g({ action: { do: 'cast', spell: 'Polymorph', target: '1', fallback: [{ spell: 'Fire Blast', target: '2' }] }, by: 'Owenfrost/C_fight/C4_nuke',
  result: { ok: true, ms: 70, tried: [{ spell: 'Polymorph', skip: 'invalid_on', by: 'name', target: '1' }, { spell: 'Scorch', skip: 'school', school: 'fire', for_s: 4.9 }, { spell: 'Fire Blast', ok: true }] } }, 'frost', 'Owenfrost');
check('tried: invalid_on and school skips named', f.parts.map((p) => p.s).join('|').includes('Polymorph(对这种怪无效，跳过（同名怪被拒过 2 只）)|→ Scorch(同系被锁，跳过（fire）)|→ Fire Blast✓'), f.parts);
f = g({ action: { do: 'move', pos: [1.4, 2.6, 3] }, by: 'Owenheal/C_fight/C3_safe_spot', result: { ok: true, tool: 'move_to', ms: 50 } });
check('move', f.key === null && f.text.includes('移动到 (1, 3, 3)') && f.label === '安全站位', f);
f = g({ action: { do: 'follow', target: '2136', target_name: 'Owentank', why: 'Owentank 10 yd' }, by: 'Owenheal/B_out_of_combat/follow_main',
  result: { ok: null, dry_run: true, tool: 'follow', ms: 0 } });
check('why shown', f.text.includes('Owentank 10 yd') && f.parts[f.parts.length - 1].s === 'Owentank 10 yd · 脱战 › 跟随主力', f.parts);
f = g({ hold: 'Owentank/C_fight/wait_coming' }, 'tank', 'Owentank');
check('hold is a tick', f.tick === true && f.type === 'hold' && f.text.includes('等怪过来'), f);
f = g({ hold: 'Owentank/C_fight/far_lock/other_wait' }, 'tank', 'Owentank');
check('far lock case named', f.type === 'hold' && f.text.includes('先等 4 秒再上前'), f);
f = g({ hold: 'Owentank/C_fight/far_lock/healer_far' }, 'tank', 'Owentank');
check('far lock healer_far named', f.type === 'hold' && f.text.includes('离治疗太远原地等'), f);
f = g({ action: { do: 'attack', target: '1', why: 'Mob B 3 yd on Owentank instead of far lock Mob A (Owenheal out of reach)' },
  by: 'Owentank/C_fight/far_lock/near_mob', result: { ok: true, tool: 'attack', ms: 90 } }, 'tank', 'Owentank');
check('far lock near_mob named', f.parts[f.parts.length - 1].s.includes('改打贴身的怪'), f.parts);
f = g({ action: { do: 'attack', target: '17379390971558245315', why: 'step out to Shadowhide Warrior 14 yd (on Owenlight)' },
  by: 'Owentank/C_fight/far_lock/next_in_fight', result: { ok: true, tool: 'attack', ms: 90 } }, 'tank', 'Owentank');
check('far lock go named', f.parts[f.parts.length - 1].s.includes('接着打下一只'), f.parts);
f = g({ action: { do: 'attack', target: '17379390990801679766', why: 'step out to Defias Insurgent 16 yd (on Owenheal)' },
  by: 'Owentank/C_fight/far_lock/instance_on_member', result: { ok: true, tool: 'attack', ms: 30 } }, 'tank', 'Owentank');
check('far lock in an instance named (G2)', f.parts[f.parts.length - 1].s.includes('副本里怪不过来：上前'), f.parts);
f = g({ action: { do: 'attack', target: '17379390990801679767', why: 'step out to Bazil Thredd 10 yd (outranks Defias Insurgent: elite 29 over elite 25, on Owenheal)' },
  by: 'Owentank/C_fight/far_lock/outranked', result: { ok: true, tool: 'attack', ms: 30 } }, 'tank', 'Owentank');
check('far lock G1 hand-over named', f.parts[f.parts.length - 1].s.includes('换打更危险的怪：上前'), f.parts);
f = g({ hold: 'Owentank/C_fight/far_lock/outranked_blocked', src: 12 }, 'tank', 'Owentank');
check('far lock G1 given back named', JSON.stringify(f).includes('换来的怪走不过去：放掉'), f);
// only sheep left (decide/trees/tank.py sheep_only, Supervisor msg_b282b61c5973 G1): in melee reach and far off
f = g({ action: { do: 'attack', target: '17379390990801679770', why: 'open on Defias Pillager 3 yd (only sheep left: its sheep 14 s more)' },
  by: 'Owentank/C_fight/sheep_only', result: { ok: true, tool: 'attack', ms: 30 } }, 'tank', 'Owentank');
check('only sheep left: in reach, named', f.parts[f.parts.length - 1].s.includes('战斗 › 只剩被变羊的怪：开打')
  && f.text.includes('only sheep left: its sheep 14 s more') && !/undefined/.test(f.text), f.parts);
f = g({ action: { do: 'attack', target: '17379390990801679771', why: 'step out to Defias Pillager 18 yd (only sheep left: its sheep 9 s more, 1 more left asleep)' },
  by: 'Owentank/C_fight/far_lock/sheep_only', result: { ok: true, tool: 'attack', ms: 30 } }, 'tank', 'Owentank');
check('only sheep left: far off, named', f.parts[f.parts.length - 1].s.includes('战斗 › 远处的目标 › 只剩被变羊的怪：开打'), f.parts);
f = g({ hold: 'Owentank/C_fight/far_lock/sheep_blocked', src: 12 }, 'tank', 'Owentank');
check('only sheep left: the walk not clear, named', JSON.stringify(f).includes('只剩被变羊的怪：走过去会惊怪，原地等'), f);
f = g({ no_target: { since_s: 5.0, node: 'Owentank/C_fight/no_target', why: 'sheep_yield', combat: true, attacked: false, attackers: [] } }, 'tank', 'Owentank');
check('no target after an only-sheep lock was given back', f.text.includes('只剩羊时锁定的羊放掉了'), f);
f = g({ main: 'Owenlight', was: 'Owentank', why: 'Owentank dead' }, 'common', null);
check('main change', f.key === 'main' && f.type === 'event' && f.text.includes('Owentank → Owenlight'), f);
f = g({ member: 'Owenheal', life: 'died' }, 'collector', null);
check('death', f.key === 'death' && f.who === 'Owenheal', f);
f = g({ member: 'Owentank', bags: 'low', free: 3, total: 64, low_free: 4 }, 'collector', null);
check('bags low', f.key === 'bags' && f.who === 'Owentank' && f.type === 'event' && f.text.includes('3/64') && f.text.includes('4 格'), f);
f = g({ member: 'Owentank', bags: 'ok', free: 20, total: 64, low_free: 4 }, 'collector', null);
check('bags ok', f.key === 'bags' && f.text.includes('20/64') && !f.text.includes('快满'), f);
f = g({ summary: { seconds: 60, rounds: 60, calls_per_s: 11, look: 300, status: 300, bags: 2, bags_failed: 1, round_ms_avg: 150, round_ms_max: 170 } }, 'collector', null);
check('collector summary counts the bag reads', f.text.includes('看包裹 2 次（失败 1）'), f);
check('collector summary without mcp_conn says nothing of connections', !f.text.includes('连接'), f);
check('collector summary without mobtrace says nothing of the trace', !f.text.includes('追踪'), f);
// the mob target trace (collector/mobtrace.py, Supervisor msg_3430340156c4 D): its lines and failed writes a minute
f = g({ summary: { seconds: 60, rounds: 60, calls_per_s: 11, look: 300, status: 300, round_ms_avg: 150, round_ms_max: 170, mobtrace: { lines: 42, failed: 0 } } }, 'collector', null);
check('collector summary counts the mob trace lines', f.text.includes('，怪物目标追踪 42 行') && !f.text.includes('失败') && !/undefined/.test(f.text), f);
f = g({ summary: { seconds: 60, rounds: 60, calls_per_s: 11, look: 300, status: 300, round_ms_avg: 150, round_ms_max: 170,
  mobtrace: { lines: 40, failed: 2, error: 'PermissionError: [Errno 13] Permission denied' } } }, 'collector', null);
check('... and its failed writes', f.text.includes('怪物目标追踪 40 行（写入失败 2 次：PermissionError: [Errno 13] Permission denied）'), f);
f = g({ summary: { seconds: 60, rounds: 60, calls_per_s: 11.2, look: 300, status: 300, round_ms_avg: 150, round_ms_max: 170,
  mcp_conn: { requests: 672, connects: 1, reconnects: 1, why: { closed: 1 } } } }, 'collector', null);
check('collector summary counts the MCP connections', f.text.endsWith('，新建 MCP 连接 1 次（672 个请求，重连 1；服务器已断开 1）') && !/undefined/.test(f.text), f);
f = g({ summary: { seconds: 60, rounds: 60, calls_per_s: 11.2, look: 300, status: 300, round_ms_avg: 150, round_ms_max: 170,
  mcp_conn: { requests: 672, connects: 0, reconnects: 0, why: {} } } }, 'collector', null);
check('collector summary: no new connection in a minute', f.text.endsWith('，新建 MCP 连接 0 次（672 个请求）'), f);
f = g({ summary: { seconds: 60, rounds: 60, calls_per_s: 11.2, look: 300, status: 300, round_ms_avg: 150, round_ms_max: 170,
  mcp_conn: { requests: 672, connects: 2, reconnects: 1, why: { first: 1, error: 1 }, closed_mid_request: 1, mid_idle_s: [3.6, 3.6] } } }, 'collector', null);
check('collector summary: a kept connection closed as the request came (review item 4)',
  f.text.endsWith('，新建 MCP 连接 2 次（672 个请求，重连 1；新会话 1、出错后 1；请求发出时连接正好被服务器断开 1 次，当时空闲 3.6 秒）'), f);
f = g({ summary: { seconds: 60, rounds: 60, mcp_conn: { requests: 9, connects: 0, reconnects: 0, why: {}, closed_mid_request: 3, mid_idle_s: [0.4, 3.9] } } }, 'collector', null);
check('... several, their idle range', f.text.includes('断开 3 次，当时空闲 0.4–3.9 秒）'), f);
// the minute summary in the backoff (review item 7)
f = g({ summary: { seconds: 60, rounds: 60, calls_per_s: 8.1, look: 300, status: 100, round_ms_avg: 150, round_ms_max: 170,
  backoff: { rounds: 60, held_rounds: 40, extra_s: 3, since_s: 95.3 } } }, 'collector', null);
check('collector summary in the backoff', f.text.endsWith('，退避中（已 95 秒；这一分钟 60 轮，其中 40 轮只读 look（额外读取每 3 秒一次））'), f);
f = g({ summary: { seconds: 60, rounds: 60, backoff: { rounds: 12, held_rounds: 0, extra_s: 3, since_s: null } } }, 'collector', null);
check('collector summary: a backoff that ended this minute, all of it in a fight', f.text.endsWith('，退避了 12 轮，没人脱战，额外读取照常，已结束'), f);
f = g({ summary: { seconds: 60, rounds: 60 } }, 'collector', null);
check('collector summary without a backoff says nothing of it', !f.text.includes('退避'), f);
// the round timing of the minute summary (collector/runner.py, small-11 D)
f = g({ summary: { seconds: 60, rounds: 38, calls_per_s: 8.4, look: 190, status: 150, round_ms_avg: 268, round_ms_max: 342,
  gap_ms_max: 2710, post_ms_avg: 590, post_ms_max: 1680 } }, 'collector', null);
check('collector summary with the round timing',
  f.text.includes('每轮平均 268 ms、最慢 342 ms，相邻两轮开始最多相隔 2710 ms，读完以后（写记录、整理、统计）每轮平均 590 ms、最慢 1680 ms') && !/undefined/.test(f.text), f);
f = g({ summary: { seconds: 60, rounds: 1, round_ms_avg: 250, round_ms_max: 250 } }, 'collector', null);
check('collector summary without the round timing (one round, or a collector before small-11) says nothing of it',
  !f.text.includes('相隔') && !f.text.includes('读完以后') && f.text.includes('最慢 250 ms'), f);
f = g({ summary: { seconds: 60, rounds: 2, round_ms_avg: 250, round_ms_max: 250, gap_ms_max: 1000 } }, 'collector', null);
check('... the gap alone', f.text.includes('最慢 250 ms，相邻两轮开始最多相隔 1000 ms') && !f.text.includes('读完以后'), f);
// the collector's backoff (collector/runner.py BACKOFF_POLL_S, Supervisor msg_e81509ec6635; what it slows: msg_06198deb6b23)
f = g({ backoff: 'start', why: 'open_files', poll_s: 1, extra_s: 3, slowed: ['status', 'wide', 'quest', 'bags'], combat: false,
  configured_s: 1, clear_s: 60.0, member: 'Owenheal', call: 'look',
  error: 'look: sidecar transport error (127.0.0.1:8889): Too many open files (os error 24)', errors: 3 }, 'collector', null);
check('backoff start', f.key === 'error' && f.type === 'event' && f.label === '退避' && f.who === 'Owenheal'
  && f.text === '后端出错（服务器文件句柄用完：Too many open files），采集的额外读取（status、宽视野、只看 NPC 的 look、包裹）放慢到每 3 秒一次（有人在战斗时照常），'
    + '每人的 look 照常每 1 秒一轮；60 秒不再出这种错就恢复：Owenheal look 出错：look: sidecar transport error (127.0.0.1:8889): Too many open files (os error 24)', f);
f = g({ backoff: 'start', why: 'http_502', poll_s: 1, extra_s: 3, slowed: ['status', 'wide', 'quest', 'bags'], combat: true, configured_s: 1,
  clear_s: 60.0, member: 'Owentank', call: 'look', error: 'HTTPError: HTTP Error 502: Bad Gateway', errors: 1, late: true }, 'collector', null);
check('backoff start on a late 502 during a fight', f.text.includes('（有人在战斗时照常，现在就有人在打，脱战后才放慢）')
  && f.text.includes('：Owentank look（超过截止时间后才回来的） 出错：HTTPError') && !/undefined/.test(f.text), f);
f = g({ backoff: 'end', after_s: 93.0, poll_s: 1, error_rounds: 2, held_rounds: 55, clear_s: 60.0 }, 'collector', null);
check('backoff end', f.key === null && f.type === 'event' && f.text === '后端 60 秒没再出这种错，采集的额外读取恢复照常（退避了 93 秒，其间 2 轮出错，55 轮只读了 look）', f);
// lines of the first version (ab1685d: one round every 3 s), should a log hold any
f = g({ backoff: 'start', why: 'open_files', poll_s: 3, configured_s: 1, clear_s: 60.0, member: 'Owenheal', call: 'look',
  error: 'look: x', errors: 3 }, 'collector', null);
check('backoff start, first version', f.text === '后端出错（服务器文件句柄用完：Too many open files），采集放慢到每 3 秒一轮，60 秒不再出这种错就回到每 1 秒：Owenheal look 出错：look: x', f);
f = g({ backoff: 'end', after_s: 93.0, poll_s: 1, error_rounds: 2, clear_s: 60.0 }, 'collector', null);
check('backoff end, first version', f.text === '后端 60 秒没再出这种错，采集回到每 1 秒一轮（放慢了 93 秒，其间 2 轮出错）', f);
// the long move follows the collector's backoff (longmove/engine.py _follow_backoff, Supervisor msg_c559a8784f0f)
f = g({ event: 'backoff', seq: 4, backoff: 'start', why: 'open_files', since: '2026-12-04T09:59:50Z', pace_s: 3.0, poll_s: 3,
  configured_s: 1, phase: 'moving' }, 'longmove', null);
check('longmove follows the backoff', f.type === 'event' && f.label === '退避' && f.key === null && f.who == null
  && f.text.startsWith('长途移动跟着采集器退避（服务器文件句柄用完：Too many open files，采集 ')
  && f.text.endsWith(' 起）：自己的读和移动命令每人至少隔 3 秒，忙时只重发一次；正在移动，会走得慢一些'), f);
f = g({ event: 'backoff', backoff: 'start', why: 'http_502', pace_s: 3.0, phase: 'idle', flips: 2, late_s: 40.5 }, 'longmove', null);
check('longmove follows the backoff, idle, rate-limited', f.text === '长途移动跟着采集器退避（502 Bad Gateway）：自己的读和移动命令每人至少隔 3 秒，忙时只重发一次'
  + '；这一分钟里还变过 2 次；40.5 秒前就变了（一分钟只记一行）', f);
f = g({ event: 'backoff', backoff: 'end', how: 'ended', after_s: 75.0, phase: 'moving' }, 'longmove', null);
check('longmove backoff end', f.type === 'event' && f.text === '采集器的退避结束了，长途移动回到平常的节奏（跟了 75 秒）', f);
f = g({ event: 'backoff', backoff: 'end', how: 'stale', after_s: 12.0 }, 'longmove', null);
check('longmove backoff end: no fresh record', f.text === '采集的记录不新鲜（采集没在运行？），当作没有退避，长途移动回到平常的节奏（跟了 12 秒）', f);
f = g({ event: 'backoff', backoff: 'end' }, 'longmove', null);
check('longmove backoff end without its numbers', !/undefined/.test(f.text) && f.text.includes('跟了 ? 秒'), f);
// the long move's stops, dives, strikes and an unmeasured pier's dry end reach the console (commander msg_1bfdbec8e649 b1)
check('longmove: stop / dive / stuck / dock_wet pass main.js', ['stop', 'dive', 'stuck', 'dock_wet'].every((e) => moveOnly({ event: e }))
  && !moveOnly({ event: 'step' }) && !moveOnly({ event: 'path' }));
// its refused calls fold into one row ×N, and a ride's member away (commander msg_f81c2d4d0d70 (2)(3))
check('longmove: call_failed / ride_astray pass main.js', moveOnly({ event: 'call_failed' }) && moveOnly({ event: 'ride_astray' }));
const cf = (sec, x = -12.6, who = 'Owenfrost', err = "move_to: ERR you're on a flight path — you can't move until you land (poll status.flying)") => ({
  ...R.format({ raw: '', rec: { t: T(sec), event: 'call_failed', seq: sec, member: who, tool: 'move_to', args: { x, y: 9.7, z: -3.6 }, error: err }, daemon: 'longmove', member: null }),
  member: null, seq: sec });
f = j(cf(1));
check('longmove call_failed', f.type === 'fail' && f.key === 'error' && f.label === '长途调用' && f.who === 'Owenfrost'
  && f.text === "长途移动给 Owenfrost 的 move_to (-13, 10, -4) 被拒绝：you're on a flight path — you can't move until you land (poll status.flying)", f);
{
  const place = R.placer(true, 15);
  const rows = [cf(1), cf(4), cf(7, -45.4), cf(10), cf(13, -12.6, 'Owenheal'), cf(16, -12.6, 'Owenfrost', 'move_to: ERR server busy')];
  const gsCF = [];
  for (const r of rows) { const p = place(r); if (!p.merged && !p.absorbed) gsCF.push(p.group); }
  check('longmove call_failed folds: same member, tool, error (any point)', gsCF.map((x) => x.count).join(',') === '4,1,1', gsCF.map((x) => x.count));
}
check('longmove: end_level passes main.js', moveOnly({ event: 'end_level' }));
f = g({ event: 'end_level', segment: 2, ref: 'start', ref_pos: [-8840.6, 489.7, 109.6], end: [-8839, 492, 81], dz: -28.6, across_yd: 2.8,
  why: '终点 z 81 比Stormwind, Elwynn（z 110）低 29 码，水平只差 3 码：可能是另一层，确认 z' }, 'longmove', null);
check('longmove end_level: a key event', f.key === 'error' && f.label === '终点高度'
  && f.text === '长途移动第 2 段：终点 z 81 比Stormwind, Elwynn（z 110）低 29 码，水平只差 3 码：可能是另一层，确认 z', f);
f = g({ event: 'end_level' }, 'longmove', null);
check('longmove end_level without its fields', !/undefined|null/.test(f.text), f);
check('longmove: shallow_swim passes main.js', moveOnly({ event: 'shallow_swim' }));
f = g({ event: 'shallow_swim', state: 'on', ref_z: 20.3, at: [-11049.4, 522.4, 19.2], low_z: 19.2, wet: { Owentank: 58 } }, 'longmove', null);
check('longmove shallow_swim on', f.key === 'breath' && f.label === '浅水' && f.text === '长途移动：浅水，不停下等，沿水面继续游（水面参考 z 20.3，主力 (-11049, 522, 19)；掉气：Owentank 58 秒）', f);
f = g({ event: 'shallow_swim', state: 'off', why: 'no_progress', ref_z: 20.3, at: [0, 0, 19], wet: { Owentank: 50, Owenheal: null } }, 'longmove', null);
check('longmove shallow_swim off', f.cls === 'c-incident' && f.text.startsWith('长途移动：浅水游泳中止（3 秒没前进 2 码），照旧停下等人浮上来'), f);
f = g({ event: 'shallow_swim', state: 'done', after_s: 6 }, 'longmove', null);
check('longmove shallow_swim done', f.key === null && f.text === '长途移动：浅水游过去了，大家都能呼吸（6 秒）', f);
f = g({ event: 'shallow_swim' }, 'longmove', null);
check('longmove shallow_swim without its fields', !/undefined|null/.test(f.text), f);
// grind's key lines (commander msg_7a83e9aaab8d)
check('grind: key lines pass main.js', grindOnly({ started: true }) && grindOnly({ stopped: '停止文件' }) && grindOnly({ center: 'move' })
  && grindOnly({ move_to_center: 'start' }) && grindOnly({ wait: '没有合适的怪：x', no_target_s: 60 }) && grindOnly({ fight: 'trouble', what: 'x' })
  && grindOnly({ fight: 'end', trouble: '2 只怪在打队伍' }), 'pass');
// commander msg_19e7353a3420: the collector's quest rate lines (19:53, the five's Raptor Mastery turn-in) are no read error
for (const [m, sec] of [['Owentank', '30.45'], ['Owenlight', '30.96'], ['Owenblade', '31.47'], ['Owenheal', '32.51'], ['Owenfrost', '35.41']]) {
  const ff = j(R.format({ raw: '', rec: { t: `2026-12-13T19:53:${sec}Z`, member: m, questrate: 'turnin', quest: 196, title: 'Raptor Mastery' }, daemon: 'collector', member: null }));
  check(`questrate turnin ${m}`, ff.type === 'event' && ff.key === null && ff.label === '任务' && ff.who === m
    && ff.text === `${m} 交了任务 Raptor Mastery（196）`, ff);
}
f = j(R.format({ raw: '', rec: { t: T(1), member: 'Owenheal', questrate: 'accept', quest: 202 }, daemon: 'collector', member: null }));
check('questrate of another kind: its fields, no error', f.type === 'event' && f.key === null
  && f.text === 'Owenheal 任务记录：{"questrate":"accept","quest":202}', f);

// the standing-still watch and the Orca sessions (collector/idle.py, collector/orca.py; commander msg_67bb4cbac3b0,
// msg_047cc16917c9): an alert is the key event 静止; sends and registrations plain rows; the 会话 panel read only
{
  const HC = 'term_09c83348-b7ba-43f1-a328-35d3367235b5';
  const HN = 'term_0000aaaa-1111-2222-3333-444455556666';
  const fc = (rec) => j(R.format({ raw: '', rec: { t: T(1), ...rec }, daemon: 'collector', member: null }));
  check('shortHandle: term_ and 8 of the uuid', R.shortHandle(HC) === 'term_09c83348…' && R.shortHandle('x') === 'x' && R.shortHandle(null) === '?');
  check('key kind 静止 exists', R.KEY_LABEL.idle === '静止');
  let g = fc({ idle: 'alert', members: [{ name: 'Owenfrost', pos: [-1234.4, 567.6, 30.2], zone: 'Stranglethorn Vale', still_s: 181.2 }],
    state: { travel: 'idle', longmove: 'moving', grind: true }, sent_to: [HC], dropped: null });
  check('idle alert: key event 静止, who, text', g.type === 'event' && g.key === 'idle' && g.label === '静止' && g.who === 'Owenfrost'
    && g.text === `Owenfrost 在 Stranglethorn Vale (-1234,568,30) 181.2 秒没动（travel idle，longmove moving，grind 在跑），已发给 term_09c83348…`, g);
  g = fc({ idle: 'alert', members: [{ name: 'A', pos: [1, 2, 3], zone: 'Z', still_s: 200 }, { name: 'B', pos: [4, 5, 6], zone: 'Z', still_s: 190 }],
    state: {}, sent_to: [], dropped: [HN] });
  check('idle alert merged: no single who; all in backoff (not "nobody subscribed")', g.key === 'idle' && g.who === null
    && g.text === 'A 在 Z (1,2,3) 200 秒没动；B 在 Z (4,5,6) 190 秒没动（travel ?，longmove ?，grind 没在跑），term_0000aaaa… 在退避中没发', g);
  g = fc({ idle: 'config', config: { enabled: true, distance_yd: 3, after_s: 180, min_gap_s: 60, report_dead: false, report_combat: false, members: { Owenheal: { after_s: 300 } } } });
  check('idle config: a plain row', g.type === 'sys' && g.key === null && g.text === '静止检测开启：3 码内超过 180 秒算静止，两条消息至少隔 60 秒；单独设置 Owenheal 3 码 300 秒', g);
  g = fc({ idle_error: 'KeyError: pos' });
  check('idle error: an error, not a member row', g.type === 'fail' && g.key === 'error' && /静止检测出错/.test(g.text), g);
  g = fc({ orca: 'register', handle: HC, role: 'commander', events: ['all'], updated: false });
  check('orca register', g.type === 'sys' && g.key === null && g.text === '注册会话 term_09c83348…：commander，收 all', g);
  g = fc({ orca: 'register', handle: HC, role: 'lizard', events: ['grind', 'idle'], updated: true });
  check('orca register again: 更新', g.text === '更新会话 term_09c83348…：lizard，收 grind、idle', g);
  g = fc({ orca: 'unregister', handle: HC });
  check('orca unregister', g.text === '注销会话 term_09c83348…', g);
  g = fc({ orca_send: 'ok', event: 'idle', handle: HC, message_id: 'msg_1' });
  check('orca send ok', g.type === 'event' && g.key === null && g.text === 'idle 消息已发给 term_09c83348…（msg_1）', g);
  g = fc({ orca_send: 'failed', event: 'grind', handle: HC, error: 'exit 1: no such terminal', kind: 'error', fails: 2, backoff_s: 120 });
  check('orca send failed: a failure row, not a key event', g.type === 'fail' && g.key === null
    && g.text === 'grind 消息发给 term_09c83348… 失败：exit 1: no such terminal（连续 2 次，120 秒内不再发给它）', g);
  g = fc({ orca_send: 'dropped', event: 'idle', handles: [HC, HN] });
  check('orca send dropped', g.key === null && g.text === 'idle 消息没发给 term_09c83348…、term_0000aaaa…：在退避中（或队列满）', g);
  g = fc({ orca_send: 'dropped', event: 'idle', handles: [HC], why: 'unregistered' });
  check('orca send dropped: unregistered', g.text === 'idle 消息没发给 term_09c83348…：已经注销', g);
  g = fc({ orca_send: 'dropped', handles: [HC], count: 3, why: 'close' });
  check('orca send dropped at close', g.text === '消息没发给 term_09c83348…：采集退出时还在队列里（3 条）', g);
  g = fc({ orca_send: 'ok', event: 'bags', handle: HC, message_id: 'msg_7', simulate: true });
  check('orca simulated send ok', g.text === 'bags 模拟消息已发给 term_09c83348…（msg_7）', g);
  g = fc({ orca_send: 'failed', event: 'idle', handle: HC, error: 'x', kind: 'error' });
  check('orca send failed for a session gone meanwhile', g.text === 'idle 消息发给 term_09c83348… 失败：x（会话已注销）', g);
  g = fc({ orca_error: 'orca_sessions.json 读不了' });
  check('orca error', g.type === 'fail' && g.key === 'error', g);

  // the bag watch (collector/bagwatch.py; commander msg_23e599596ca3)
  check('key kind 包裹快满 exists', R.KEY_LABEL.bagsfull === '包裹快满' && !!R.KEY_TIP.bagsfull);
  g = fc({ bags_watch: 'alert', members: [{ name: 'Owenheal', level: 'low', free: 4, total: 80, low_free: 4, pos: [10.4, 20.6, 3], zone: 'Z' }],
    sent_to: [HC], dropped: null });
  check('bags low: key event 包裹快满, who, text', g.type === 'event' && g.key === 'bagsfull' && g.label === '包裹快满' && g.who === 'Owenheal'
    && g.cls === 'c-incident' && g.text === 'Owenheal 快满：剩 4/80 格（≤ 4 格算快满），在 Z (10,21,3)，已发给 term_09c83348…', g);
  g = fc({ bags_watch: 'alert', members: [{ name: 'A', level: 'full', free: 0, total: 80, low_free: 4, pos: null, zone: null },
    { name: 'B', level: 'low', free: 3, total: 60, low_free: 6 }], sent_to: [], dropped: [HN] });
  check('bags full merged: 包裹已满, all in backoff', g.key === 'bagsfull' && g.label === '包裹已满' && g.cls === 'c-error' && g.who === null
    && g.text === 'A 已满：剩 0/80 格（≤ 4 格算快满），在 ?；B 快满：剩 3/60 格（≤ 6 格算快满），在 ?，term_0000aaaa… 在退避中没发', g);
  g = fc({ bags_watch: 'config', config: { enabled: true, low_free: 4, members: { Owenfrost: { low_free: 10 } } } });
  check('bags config: a plain row', g.type === 'sys' && g.key === null && g.text === '包裹快满检测开启：空格 ≤ 4 格算快满，0 格算已满；单独设置 Owenfrost 10 格', g);
  g = fc({ bags_watch_error: 'TypeError' });
  check('bags watch error', g.type === 'fail' && g.key === 'error' && /包裹快满检测出错/.test(g.text), g);
  {
    const rows = j(R.renderSessions({ ok: true, sessions: [{ handle: HN, role: 'navigator', events: ['bags', 'idle'], registered_t: 1, send: {} }] }, 2));
    check('sessions: a bags subscriber shows bags', rows[0].events === 'bags、idle', rows);
  }

  // collector/blind.py (wow commander msg_0e06f5859ea9): the key event 守护看不到人
  check('key kind 守护看不到人 exists', R.KEY_LABEL.blind === '守护看不到人' && !!R.KEY_TIP.blind);
  g = fc({ blind: 'begin', after_s: 3.0, causes: { busy: 15 } });
  check('blind begin: key event', g.key === 'blind' && g.cls === 'c-error' && g.text === '采集已经 3 秒一个人都读不到（服务器忙 15），守护这时不行动', g);
  g = fc({ blind: 'tell', after_s: 10.0, causes: { busy: 40, '502': 10 }, sent_to: [HC] });
  check('blind tell: who was told', g.key === 'blind' && g.text === '已经 10 秒看不到人，已通知 term_09c83348…', g);
  g = fc({ blind: 'tell', after_s: 10.0, causes: {}, sent_to: [] });
  check('blind tell: nobody subscribed', /没有会话订阅 blind/.test(g.text), g);
  g = fc({ blind: 'tell', after_s: 10.0, causes: {}, sent_to: [], dropped: [HC] });
  check('blind tell: all in backoff is not "nobody subscribed" (review-detach-blind 7)', g.text === '已经 10 秒看不到人，term_09c83348… 在退避中没发', g);
  {
    const ps = j(R.procSummary([{ pid: 1, daemon: 'collector', owner: 'detached' }, { pid: 2, daemon: 'heal', owner: 'detached' }]));
    check('summary: detached ones counted as running on their own, and warned', ps.text === '2 个在运行（独立运行 2）' && ps.warn.some((w) => /2 个独立运行（--detach-children）：关闭本应用不会结束它们/.test(w)) && !ps.warn.some((w) => /不是本应用启动的/.test(w)), ps);
  }
  g = fc({ blind: 'end', after_s: 64.0, causes: { not_in_world: 250, '502': 30 }, told: true });
  check('blind end: total and causes', g.key === 'blind' && g.cls === 'c-event' && g.text === '恢复：共 64 秒看不到人（掉线 250、游戏接口 502 30），已通知过会话', g);
  g = fc({ blind_error: 'KeyError' });
  check('blind error', g.type === 'fail' && g.key === 'error', g);

  // the panel
  const now = 1765650000;
  let rows = j(R.renderSessions({ ok: true, sessions: [
    { handle: HN, role: 'navigator', events: ['grind', 'idle'], registered_t: now - 600, send: {} },
    { handle: HC, role: 'commander', events: ['all'], registered_t: now - 900,
      send: { fails: 3, until: now + 240, dropped: 4, last: { t: now - 20, ok: false, error: 'timeout' } } },
  ] }, now));
  const body = els['#orca-rows'];
  check('sessions: one row each, handle cut, full on hover', rows.length === 2 && body.children.length === 2
    && body.children[1].children[0].textContent === 'term_09c83348…' && body.children[1].children[0].title === HC, rows);
  check('sessions: role, events, never sent', rows[0].role === 'navigator' && rows[0].events === 'grind、idle' && rows[0].last === '还没发过'
    && rows[0].until === '' && rows[0].dropped === '0', rows[0]);
  check('sessions: last failure, backoff until, dropped', /失败：timeout$/.test(rows[1].last) && rows[1].lastOk === false
    && /（连续失败 3 次）$/.test(rows[1].until) && rows[1].dropped === '4' && rows[1].registered !== '?', rows[1]);
  check('sessions: summary and backoff warning', els['#orca-summary'].textContent === '2 个会话' && els['#orca-warn'].textContent === '1 个在退避中'
    && els['#orca'].classList.contains('warn'));
  rows = j(R.renderSessions({ ok: true, sessions: [{ handle: HC, role: 'commander', events: ['all'], registered_t: now,
    send: { fails: 1, until: now - 5, dropped: 0, last: { t: now - 65, ok: true, message_id: 'msg_2' } } }] }, now));
  check('sessions: a backoff that ended is not shown; success', rows[0].until === '' && / 成功$/.test(rows[0].last)
    && !els['#orca'].classList.contains('warn'), rows);
  rows = R.renderSessions({ ok: true, sessions: [] }, now);
  check('sessions: none registered', rows.length === 0 && els['#orca-summary'].textContent === '没有会话'
    && /没有注册的会话/.test(body.children[0].children[0].textContent));
  rows = R.renderSessions({ ok: false, error: '连不上采集（http://127.0.0.1:8771/）：ECONNREFUSED' }, now);
  check('sessions: collector down -> 读取失败, not an empty list', rows === null && els['#orca-summary'].textContent === '读取失败'
    && body.children.length === 1 && /^读取失败：连不上采集/.test(body.children[0].children[0].textContent) && els['#orca'].classList.contains('warn'));
  // 发送模拟消息 (commander msg_4aadfe710fe6); awaited before the final count
  simChecks = (async () => {
    const sess = { ok: true, sessions: [{ handle: HC, role: 'commander', events: ['all'], registered_t: now, send: {} },
      { handle: HN, role: 'navigator', events: ['idle'], registered_t: now, send: {} }] };
    R.renderSessions(sess, now);
    const cell = (i) => body.children[i].children[7];
    check('simulate: a button a session', cell(0).children[0].textContent === '发送模拟消息' && cell(1).children[0].textContent === '发送模拟消息'
      && els['#orca-sim-all'] && typeof els['#orca-sim-all'].onclick === 'function');
    let asked = null;
    rsandbox.window.guard.orcaSimulate = async (a) => { asked = j(a); return { ok: true, results: [{ handle: a.handle, ok: true, message_id: 'msg_abc', t: now }] }; };
    cell(0).children[0].onclick();
    check('simulate: the form opens with its defaults', !els['#orca-form'].classList.contains('hidden') && els['#orca-form-subject'].value === '模拟消息测试'
      && els['#orca-form-event'].value === 'idle' && /^【模拟】这是一条模拟消息，用于验证发送链路。时间 \d{4}-\d\d-\d\d \d\d:\d\d:\d\dZ。不需要处理。$/.test(els['#orca-form-text'].value)
      && els['#orca-form-to'].textContent.includes(HC), [els['#orca-form-subject'].value, els['#orca-form-text'].value]);
    els['#orca-form-event'].value = 'bags';
    els['#orca-form-text'].value = '我改过的正文';
    await R.sendSim();
    check('simulate: what goes to main.js', asked && asked.handle === HC && asked.event === 'bags' && asked.text === '我改过的正文' && asked.subject === '模拟消息测试', asked);
    check('simulate: the form closes; the result next to its button', els['#orca-form'].classList.contains('hidden')
      && /^ 已发送 msg_abc（.+）$/.test(cell(0).children[1].textContent) && cell(0).children[1].className.includes('good') && cell(1).children[1].textContent === '',
      cell(0).children[1].textContent);
    R.renderSessions(sess, now);
    check('simulate: the result survives the 10 s refresh', /已发送 msg_abc/.test(cell(0).children[1].textContent));
    rsandbox.window.guard.orcaSimulate = async (a) => ({ ok: true, results: [{ handle: a.handle, ok: false, t: now, error: '退避中，60 秒后再试（上次失败：exit 1）' }] });
    cell(1).children[0].onclick();
    await R.sendSim();
    check('simulate: a failure and why', cell(1).children[1].textContent === ' 失败：退避中，60 秒后再试（上次失败：exit 1）' && cell(1).children[1].className.includes('bad'),
      cell(1).children[1].textContent);
    rsandbox.window.guard.orcaSimulate = async () => ({ ok: false, error: 'term_x 没有注册' });
    cell(1).children[0].onclick();
    await R.sendSim();
    check('simulate: refused (404)', cell(1).children[1].textContent === ' 失败：term_x 没有注册');
    let stopped = false;
    rsandbox.window.guard.orcaSimulate = async (a) => { asked = j(a); return { ok: true, results: [{ handle: HC, ok: true, message_id: 'msg_1', t: now }, { handle: HN, ok: false, t: now, error: '10 秒内' }] }; };
    els['#orca-sim-all'].onclick({ stopPropagation: () => { stopped = true; } });
    check('simulate all: opens the form for every subscriber, the panel does not toggle', stopped && !els['#orca-form'].classList.contains('hidden')
      && /全部会话/.test(els['#orca-form-to'].textContent));
    await R.sendSim();
    check('simulate all: no handle; each row and the summary', asked.handle === null && els['#orca-sim-all-result'].textContent === 'idle：1/2 个发送成功'
      && /已发送 msg_1/.test(cell(0).children[1].textContent) && /失败：10 秒内/.test(cell(1).children[1].textContent), [asked, els['#orca-sim-all-result'].textContent]);
    let release;
    rsandbox.window.guard.orcaSimulate = () => new Promise((res) => { release = res; });
    cell(0).children[0].onclick();
    const pending = R.sendSim();
    cell(1).children[0].onclick();                       // another row's form while the first one sends
    release({ ok: true, results: [{ handle: HC, ok: true, message_id: 'msg_late', t: now }] });
    await pending;
    check('simulate: a form opened meanwhile stays open', !els['#orca-form'].classList.contains('hidden') && els['#orca-form-to'].textContent.includes(HN));
    els['#orca-form-cancel'].onclick();
    check('simulate: cancel closes', els['#orca-form'].classList.contains('hidden'));
    check('simulate: never orca from the renderer', !/orchestration|child_process|spawn\(/.test(fs.readFileSync(path.join(appDir, 'renderer', 'renderer.js'), 'utf8')));
  })();
  check('sessions: refreshed every 10 s', R.ORCA_REFRESH_MS === 10000 && intervals.some((x) => x.ms === 10000 && x.fn === R.refreshSessions), intervals.map((x) => x.ms));
  const rsrc = fs.readFileSync(path.join(appDir, 'renderer', 'renderer.js'), 'utf8');
  const psrc = fs.readFileSync(path.join(appDir, 'preload.js'), 'utf8');
  check('sessions: read only (no register / delete from the UI)', !/orca:(register|unregister|delete)|api\/orca\/register|method:\s*'(POST|DELETE)'.*orca/.test(rsrc + psrc)
    && /orcaSessions: \(\) => ipcRenderer\.invoke\('orca:sessions'\)/.test(psrc));
}
check('grind: pull_pair passes', grindOnly({ pull_pair: [{ name: 'a' }, { name: 'b' }] }));
f = g({ pull_pair: [{ name: 'Kurzen Medicine Man', level: 33, yd: 20 }, { name: 'Kurzen Jungle Fighter', level: 33, yd: 26 }], apart_yd: 6, waited_s: 61 }, 'grind', null);
check('grind pull_pair', f.label === '刷怪' && f.key === null
  && f.text === '空等 61 秒后拉 2 只一组：Kurzen Medicine Man（33 级，离主力 20 码） + Kurzen Jungle Fighter（33 级，离主力 26 码），两只相距 6 码', f);
f = g({ pull_pair: [{}, null] }, 'grind', null);
check('grind pull_pair without its fields', !/undefined|null/.test(f.text), f);
check('grind: the rest does not', !grindOnly({ wait: '没有合适的怪：x', no_target_s: 30 }) && !grindOnly({ wait: 'loot+ running' })
  && !grindOnly({ fight: 'end', trouble: null }) && !grindOnly({ fight: 'start' }) && !grindOnly({ pull: 'attack' }) && !grindOnly({ xp: 'start' }), 'drop');
f = g({ started: true, cfg: { radius_yd: 80, level_above: 4 }, center: [-12892.0, 170.0], pid: 1 }, 'grind', null);
check('grind started', f.label === '刷怪' && f.text === '刷怪开始：中心 (-12892, 170)，半径 80 码，最多比主力高 4 级', f);
f = g({ stopped: '停止文件', pulls: 3, fights: 3, kills: 3 }, 'grind', null);
check('grind stopped', f.text === '刷怪停止（停止文件）：拉 3 只、打 3 场、杀 3 只', f);
f = g({ center: 'move', center_n: 3, to: '0:-13041,380,19.5532', why: 'x', ok: true, error: null }, 'grind', null);
check('grind center move', f.text === '没有合适的怪，换第 3 个中心：去 -13041,380,19.5532' && f.key === null, f);
f = g({ center: 'not_arrived', center_n: 1, why: '终点附近有怪', phase: 'stopped' }, 'grind', null);
check('grind center not arrived: a key error', f.key === 'error' && f.text === '没走到刷怪中心：终点附近有怪', f);
f = g({ move_to_center: 'arrived', at: [-6704.0, -3372.0] }, 'grind', null);
check('grind back at the center', f.text === '到了刷怪中心 (-6704, -3372)', f);
f = g({ wait: '没有合适的怪：半径 80 码内没有 buzzard（视野里也没有）', no_target_s: 90 }, 'grind', null);
check('grind no mob 90 s', f.text === '刷怪 90 秒没有合适的怪：半径 80 码内没有 buzzard（视野里也没有）', f);
f = g({ fight: 'trouble', what: '2 只怪在打队伍' }, 'grind', null);
check('grind fight trouble: a key error', f.key === 'error' && f.text === '刷怪的这一场不正常：2 只怪在打队伍', f);
f = g({ fight: 'end', mob: { name: 'Jungle Stalker', level: 40 }, s: 30, trouble: '有人血量低于 30%', abnormal_in_a_row: 2 }, 'grind', null);
check('grind fight end with trouble', f.text === '刷怪的这一场不正常（Jungle Stalker（40 级），30 秒）：有人血量低于 30%；连续 2 场', f);
for (const rec of [{ started: true }, { stopped: null, center: 'x' }, { fight: 'end', trouble: {} }, { wait: 'x' }]) {
  const ff = g(rec, 'grind', null);
  check('grind without its fields', ff && !/undefined|null/.test(ff.text), [rec, ff]);
}
f = g({ event: 'ride_astray', kind: 'tram', stage: 'station', members: { Owenfrost: '在飞行', Owenheal: '在 map 0' }, ride_map: 369 }, 'longmove', null);
check('longmove ride_astray', f.key === 'error' && f.label === '分开'
  && f.text.startsWith('长途移动：Owenfrost（在飞行）、Owenheal（在 map 0） 不在地铁站（这次乘坐的地图 map 369，阶段 station）'), f);
f = g({ event: 'ride_astray' }, 'longmove', null);
check('longmove ride_astray without its fields', !/undefined|null/.test(f.text), f);
f = g({ event: 'stop', seq: 47, why: '前方有高等级怪：Coral Shark（47 级精英）', segment: 1, split: null, after_s: 79.8 }, 'longmove', null);
check('longmove stop: a key error', f.type === 'fail' && f.key === 'error' && f.label === '长途停下'
  && f.text === '长途移动停下（第 1 段，出发 80 秒后）：前方有高等级怪：Coral Shark（47 级精英）', f);
f = g({ event: 'stop' }, 'longmove', null);
check('longmove stop without its numbers', !/undefined|null/.test(f.text) && f.text === '长途移动停下（）：?', f);
f = g({ event: 'dive', seq: 65, at: [-3873.2, -4647.6, -2.9], n: 2, air: [-3873.2, -4647.6, -1.2], floor: true }, 'longmove', null);
check('longmove dive: a key breath line', f.key === 'breath' && f.text.startsWith('长途移动：主力第 2 次潜到水下 (-3873, -4648, -3)')
  && f.text.includes('上次有气的点') && f.text.endsWith('（按水面高度走）'), f);
f = g({ event: 'stuck', at: [-3866.4, -4650.7, -1.9], strike: 1, sent: [-3865.8, -4644.7, 3.4], how: 'still', route_left_yd: 147 }, 'longmove', null);
check('longmove stuck: not a key event', f.key === null && f.text.includes('卡住（第 1 次，没有动）') && f.text.endsWith('路线还剩 147 码'), f);
f = g({ event: 'dock_wet', at: [-3860.6, -4653.9, 0.7], wet: [-3934.2, -4704.3, -1.5], pier: [-4016.4, -4740.6, 0], pier_yd: 165,
  name: '米奈希尔港—塞拉摩 船 码头' }, 'longmove', null);
check('longmove dock_wet', f.key === 'breath' && f.label === '码头' && f.text.includes('米奈希尔港—塞拉摩 船 码头 的码头点是船在水上的停靠点')
  && f.text.includes('离停船点 165 码'), f);
// small-3 item 2 (longmove/engine.py _deck_check): under a sailing ship's deck, the breath draining: one key line a ride
f = g({ event: 'deck_breath', seq: 300, member: 'Owenlight', left_s: 10, why: ['swimming', 'breath', 'low'], at: [6401.2, 783.9, -2.2],
  main_z: 3.0, car: '9223372036854952118', state: 'moving' }, 'longmove', null);
check('longmove deck_breath: a 水下呼吸 key event of the member', f.key === 'breath' && f.who === 'Owenlight' && f.label === '呼吸' && f.cls === 'c-error'
  && f.type === 'event', f);
check('longmove deck_breath text', f.text.startsWith('船上 Owenlight 在水下掉气（剩 10 秒）：船在开，动不了他，这一趟只记这一次')
  && f.text.includes('还在游泳、比主力低 1.5 码以上（甲板下）') && f.text.includes('(6401, 784, -2)') && f.text.includes('主力 z 3'), f);
f = g({ event: 'deck_breath', member: 'Owenblade', left_s: null, why: ['breath'], state: 'docked' }, 'longmove', null);
check('longmove deck_breath at a far pier, without its numbers', f.text.startsWith('船上 Owenblade 在水下掉气（剩 ? 秒）：已经不在上船的码头')
  && !/undefined|null/.test(f.text) && !f.text.includes('；还'), f);
f = g({ event: 'deck_breath' }, 'longmove', null);
check('longmove deck_breath bare', f.key === 'breath' && f.who === null && !/undefined/.test(f.text), f);
// review-small3-20261210 item 8: without the ship in view (a continent's map changed: "坐船（看不到它）") its state is null
f = g({ event: 'deck_breath', member: 'Owenlight', left_s: 30, why: ['breath'], state: null }, 'longmove', null);
check('longmove deck_breath, the ship not seen', f.text.startsWith('船上 Owenlight 在水下掉气（剩 30 秒）：看不到船（换了大陆地图以后），动不了他')
  && !f.text.includes('码头'), f);
// fix round item 4 (longmove/engine.py _last_resort, Supervisor msg_cd24e1ad16cd): all five off the ship before it sails; extra fix
// round item 3 (engine.py _all_off_watch, Supervisor msg_2269fa712ca3): the key event once a status read after the leave shows them off
f = g({ event: 'deck_all_off', seq: 310, ok: true, after_s: 2.0, sailed: false, members: ['Owenblade', 'Owenlight'],
  why: { Owenblade: ['swimming', 'breath', 'low'], Owenlight: ['breath'] }, sails_in: 9.0, car: '9223372036854952118', how: 'dry',
  to: [6372.0, 621.9, 0.1], dry_yd: 204, failed: null }, 'longmove', null);
check('longmove deck_all_off: a 水下呼吸 key event', f.key === 'breath' && f.label === '呼吸' && f.cls === 'c-error' && f.type === 'event'
  && f.who === 'Owenblade', f);
check('longmove deck_all_off text', f.text.startsWith('船上 Owenblade、Owenlight 在甲板下掉气，开船前全员下船了（还有 9 秒开船时叫的，2 秒后的状态显示都不在船上；')
  && f.text.includes('Owenblade 在游泳、呼吸条在掉、比主力低 1.5 码以上（甲板下）') && f.text.includes('下一班在岸上 (6372, 622, 0) 等（离码头 204 码）')
  && f.text.endsWith('这一趟只做这一次') && !f.text.includes('没成功'), f);
f = g({ event: 'deck_all_off', ok: true, members: ['Owenlight'], how: 'pier', to: null, dry_yd: null, failed: ['Owenheal'], after_s: 3 }, 'longmove', null);
check('longmove deck_all_off on the pier, a leave failed', f.text.includes('不知道岸上的点，在码头原地等下一班')
  && f.text.includes('Owenheal 的 leave_transport 第一次没成功，又发了') && f.text.includes('还有 ? 秒开船') && !/undefined|null|NaN/.test(f.text), f);
f = g({ event: 'deck_all_off', ok: false, after_s: 13.0, sailed: true, members: ['Owenblade'], why: { Owenblade: ['swimming'] },
  sails_in: 9.0, aboard: ['Owenblade'], unseen: ['Owenheal'], how: 'dry', to: [1, 2, 3] }, 'longmove', null);
check('longmove deck_all_off not confirmed', f.key === 'breath' && f.cls === 'c-error' && f.who === 'Owenblade'
  && f.text.startsWith('船上 Owenblade 在甲板下掉气，开船前叫了全员下船，没能确认都下来了：Owenblade 还在船上，Owenheal 下船后没有新的状态（叫下船时还有 9 秒开船，过了 13 秒，船已经开了；')
  && !/undefined|null|NaN/.test(f.text), f);
f = g({ event: 'deck_all_off', ok: false }, 'longmove', null);
check('longmove deck_all_off not confirmed, bare', f.who === null && f.text.includes('没能确认都下来了：?') && !/undefined|null|NaN/.test(f.text), f);
f = g({ event: 'deck_all_off' }, 'longmove', null);
check('longmove deck_all_off bare', f.key === 'breath' && f.who === null && !/undefined|null/.test(f.text), f);
// follow-up 2 (review-small3-followup2-20261210, Supervisor msg_0c11013bce27 / msg_e1df68322981): ok only settle s after it sailed with nobody
// back on it; a wait on the pier ship_wait_yd off the ship; one retaken by the hull; one handed to the guards (deck_handoff)
f = g({ event: 'deck_all_off', ok: true, after_s: 13.0, sail_s: 4.0, sailed: true, members: ['Owenblade', 'Owenlight'], why: { Owenblade: ['swimming'] },
  sails_in: 9.0, how: 'pier', to: [6390.4, 754.3, 2.7], off_yd: 40, dry_yd: null, failed: null, handoff: null }, 'longmove', null);
check('longmove deck_all_off once it sailed, on the pier 40 yd off', f.text.startsWith('船上 Owenblade、Owenlight 在甲板下掉气，开船前全员下船了（还有 9 秒开船时叫的，船开走 4 秒后的状态显示都不在船上、没人被带回船上；')
  && f.text.includes('不知道岸上的点，在码头离船 40 码的地方 (6390, 754, 3) 等下一班') && !/undefined|null|NaN/.test(f.text), f);
f = g({ event: 'deck_all_off', ok: true, sail_s: 4.0, members: ['Owenblade'], why: { Owenblade: ['handoff'] }, sails_in: 10.0, how: 'dry',
  to: [6372.0, 621.9, 0.1], dry_yd: 204, handoff: ['Owenblade'] }, 'longmove', null);
check('longmove deck_all_off for one the guards have', f.who === 'Owenblade'
  && f.text.startsWith('Owenblade 在船边水下上不了船（交给了守护），开船前其余的人下船了（还有 10 秒开船时叫的，船开走 4 秒后')
  && f.text.includes('Owenblade 在船边水下上不了船，交给了守护') && !f.text.includes('船上 ') && !/undefined|null|NaN/.test(f.text), f);
f = g({ event: 'deck_all_off', ok: false, after_s: 12.0, sailed: true, members: ['Owenblade', 'Owenlight'], sails_in: 9.0,
  aboard: ['Owenblade', 'Owenlight'], retaken: ['Owenblade', 'Owenlight'], unseen: null, how: 'dry' }, 'longmove', null);
check('longmove deck_all_off, the hull took them back', f.text.includes('没能确认都下来了：Owenblade、Owenlight 还在船上（Owenblade、Owenlight 下来以后又被带回了船上）（叫下船时还有 9 秒开船，过了 12 秒，船已经开了）')
  && !/undefined|null|NaN/.test(f.text), f);
f = g({ event: 'deck_handoff', seq: 320, member: 'Owenblade', boards: 2, tries: 3, why: ['swimming', 'breath', 'off'], at: [6401.0, 806.0, 3.0],
  to: [6390.0, 700.0, 1.0], moved: true, car: '9223372036854952118', left_s: 46, sails_in: 39.0, then: 'all_off' }, 'longmove', null);
check('longmove deck_handoff: a 水下呼吸 key event of the member', f.key === 'breath' && f.who === 'Owenblade' && f.label === '呼吸' && f.cls === 'c-error'
  && f.type === 'event', f);
check('longmove deck_handoff text', f.text === 'Owenblade 在船边水下，2 次 board_transport 都没让他上船，呼吸条在掉（剩 46 秒）：交给守护上浮，这一班长途移动不再给他发命令'
  + '（这一轮叫他 move_to 去岸上 (6390, 700, 1)）；开船前其余的人下船，等下一班（离开船还有 39 秒）', f);
f = g({ event: 'deck_handoff', member: 'Owenblade', boards: 2, to: [1, 2, 3], moved: false, left_s: null, sails_in: null, then: 'split' }, 'longmove', null);
check('longmove deck_handoff, the move held, the split way', f.text.includes('剩 ? 秒') && f.text.includes('（去岸上 (1, 2, 3) 的 move_to 还没发出去，下一轮再发）')
  && f.text.endsWith('船开走就按分开停下') && !/undefined|null|NaN/.test(f.text), f);
f = g({ event: 'deck_handoff' }, 'longmove', null);
check('longmove deck_handoff bare', f.key === 'breath' && f.who === null && !/undefined|null|NaN/.test(f.text), f);
// review-small3-followup4-20261210 low 2: the handoff's end is the console's too (else deck_handoff's "不再给他发命令" stood)
f = g({ event: 'deck_handoff_back', seq: 330, member: 'Owenblade', after_s: 3.0, at: [6401.0, 806.0, 3.0], why: ['off'],
  car: '9223372036854952118', wet: true, stage: 'board' }, 'longmove', null);
check('longmove deck_handoff_back: a 水下呼吸 key event of the member', f.key === 'breath' && f.who === 'Owenblade' && f.label === '呼吸'
  && f.cls === 'c-incident' && f.type === 'event', f);
check('longmove deck_handoff_back text', f.text === 'Owenblade 又在船上了（交给守护 3 秒后，新的状态显示他在船上，显示不在船上）：'
  + '交出结束，长途移动照常管他（开船前检查照常修他），在 (6401, 806, 3)', f);
f = g({ event: 'deck_handoff_back', member: 'Owenblade', after_s: 26.5, why: null }, 'longmove', null);
check('longmove deck_handoff_back without why / at', f.text === 'Owenblade 又在船上了（交给守护 26.5 秒后，新的状态显示他在船上）：交出结束，长途移动照常管他（开船前检查照常修他）', f);
f = g({ event: 'deck_handoff_back' }, 'longmove', null);
check('longmove deck_handoff_back bare', f.key === 'breath' && f.who === null && !/undefined|null|NaN/.test(f.text), f);
// review-sheep-only-20261211 nit 4: the long move's sheep_read lines (the guards' marks could not be read, G2) are the console's
f = g({ event: 'sheep_read', how: 'failed', error: 'C:\\x\\data\\marks\\Owenfrost.json: busy: still being replaced after 3 reads (PermissionError)', known: 1 }, 'longmove', null);
check('longmove sheep_read failed, a sheep still known: a read-failure key event', f.key === 'error' && f.label === '变羊标记'
  && f.type === 'fail' && f.text === '长途移动读不到变羊标记（C:\\x\\data\\marks\\Owenfrost.json: busy: still being replaced after 3 reads (PermissionError)）：还知道的 1 只羊照算，等它们被杀了（或变羊到期）再走', f);
f = g({ event: 'sheep_read', how: 'failed', error: 'OSError: marks folder gone', known: 0 }, 'longmove', null);
check('longmove sheep_read failed, none known', f.text === '长途移动读不到变羊标记（OSError: marks folder gone）：先等一下，连着几次读不到就当作没有羊', f);
f = g({ event: 'sheep_read', how: 'gave_up', fails: 4, error: 'OSError: marks folder gone' }, 'longmove', null);
check('longmove sheep_read gave_up', f.key === 'error' && f.cls === 'c-error'
  && f.text === '长途移动连续 4 次读不到变羊标记：不再为读不到的标记等，当作那里没有羊（OSError: marks folder gone）', f);
f = g({ event: 'sheep_read' }, 'longmove', null);
check('longmove sheep_read bare', f.key === 'error' && !/undefined|null|NaN/.test(f.text), f);
for (const ev of ['deck_fix', 'deck_ok', 'ship_wait', 'docked_around', 'deck_leave', 'deck_leave_still', 'deck_handoff_dry',
  'deck_handoff_end']) {
  check(`longmove ${ev} is not the console's (its page has it)`, R.format({ raw: '', rec: { t: T(1), event: ev }, daemon: 'longmove', member: null }).label === '其他');
}
{
  // loot+ (logs/lootplus.jsonl, lootplus/runner.py): every kind of line has its format (docs/design-loot-plus-20261209.md 7.1, 7.2)
{
  const L = (rec) => g(rec, 'lootplus', null);
  const ok = (name, f, cond) => check(`loot+ ${name}`, !!f && f.label !== '其他' && typeof f.text === 'string' && !/undefined|\[object/.test(f.text)
    && TYPES.includes(f.type) && cond(f), f);
  ok('config (an old line with the clear part)', L({ loot: 'config', mode: 'live', auto: false, longmove_delegate: true, parts: { loot: 'live', clear: 'live', gear: 'dryrun' },
    levels: { loot: { level: 'live' }, clear: { level: 'dryrun', capped: '铁律 irreversible-ops-human-approval 未改：只演练' }, gear: { level: 'dryrun' } } }),
  (f) => f.type === 'sys' && f.text === 'loot+ 开关：mode live，自动关，长途移动交给它开；拾取开 / 清理演练 / 装备演练（铁律 irreversible-ops-human-approval 未改：只演练）');
  // Supervisor msg_6391c15f140f: no clear part any more (loot never destroys an item); an old file's parts.clear is a problem
  ok('config', L({ loot: 'config', mode: 'live', auto: false, longmove_delegate: false, parts: { loot: 'live', gear: 'live' },
    levels: { loot: { level: 'live' }, gear: { level: 'live' }, gear_bop_rare: { level: 'dryrun', capped: '铁律 irreversible-ops-human-approval 未改：只演练' } },
    problems: ['parts.clear 已删除：loot 永远不销毁物品（msg_6391c15f140f），忽略'] }),
  (f) => f.type === 'sys' && f.text === 'loot+ 开关：mode live，自动关，长途移动交给它关；拾取开 / 装备开（铁律 irreversible-ops-human-approval 未改：只演练）；配置问题：parts.clear 已删除：loot 永远不销毁物品（msg_6391c15f140f），忽略');
  ok('config off', L({ loot: 'config', mode: 'off', levels: {} }), (f) => f.text.includes('mode off') && f.text.includes('拾取?') && !f.text.includes('清理'));
  ok('start', L({ loot: 'start', run: 12, why: 'auto', corpses: [{ id: 'a' }, { id: 'b' }, { id: 'c' }], requested: true }),
    (f) => f.text === '拾取 #12 开始（自动）：3 具尸体，已请求采集器的尸体窗口' && f.label === '开始');
  ok('start dry, sightings', L({ loot: 'start', run: 3, why: 'api', dry_run: true, corpses: [], corpses_from: 'sightings', by: '舵手' }),
    (f) => f.text === '拾取 #3 开始（按请求，演练）：0 具尸体（来自视野缓存）（舵手）');
  // small-10 c (Supervisor msg_0cf42666e8ec): auto_retry_after_yield's retry of an automatic run after a yield
  ok('start retry', L({ loot: 'start', run: 2, why: 'auto_retry', retry: { n: 1, max: 2, after_run: 1, after_yield: 'Y3' },
    corpses: [{ id: 'c1' }], requested: true }),
  (f) => f.text === '拾取 #2 开始（自动重试 1/2，#1 让位 Y3 之后）：1 具尸体，已请求采集器的尸体窗口' && f.label === '开始');
  ok('refuse', L({ loot: 'refuse', why: 'held', by: '大副', reason: 'api' }), (f) => f.text === '按请求拾取没开始：有人手动锁住了（大副 请求的）');
  ok('refuse unknown', L({ loot: 'refuse', why: 'zzz' }), (f) => f.text.includes('zzz'));
  ok('corpse', L({ loot: 'corpse', run: 1, who: 'Owenheal', corpse: 'Murloc', ok: true, gold: 37,
    items: [{ id: 3716, name: 'Murloc Head', count: 1, quest: { quest: 559, have: 4, need: 10 } }, { id: 730, name: 'Murloc Eye', count: 2 }],
    remaining: [{ id: 2589, name: 'Linen Cloth', reason: 'bags_full' }], master_loot: [{ slot: 0 }] }),
  (f) => f.type === 'act' && f.text === 'Owenheal 拾 Murloc：37 铜、Murloc Head（Q559 4→5/10）、Murloc Eye x2；留在尸体上：Linen Cloth（包满）；待分配 1 件');
  // Supervisor msg_beb3531da368: who, the corpse with its level, the items with their counts, equipment with its quality;
  // not known: left out (no "(L?)", no "[?]"), as the summary's text (lootplus/plan.py)
  ok('corpse with level and quality', L({ loot: 'corpse', run: 10, who: 'Owenblade', corpse: 'Worg', id: 'c1', level: 18, ok: true, gold: 16,
    items: [{ id: 1, name: 'Worg Fang', count: 2 }, { id: 2, name: 'Feral Leggings', count: 1, quality: 2, class: 'armor' },
      { id: 3, name: 'Fractured Canine', count: 1, quality: 0, class: 'misc' }, { id: 4, name: 'Odd Boots', count: 1, class: 'armor' },
      { id: 5, name: 'Rusty Axe', count: 1, quality: 0, class: 'weapon' }, { id: 6, name: 'Epic Blade', count: 1, quality: 4, class: 'weapon' },
      { id: 7, name: 'Odd Ring', count: 1, quality: 5, class: 'armor' }] }),
  (f) => f.text === 'Owenblade 拾 Worg (L18)：16 铜、Worg Fang x2、[绿] Feral Leggings、Fractured Canine、Odd Boots、[灰] Rusty Axe、[紫] Epic Blade、Odd Ring');
  ok('corpse, the live run 2 (a cloak is equipment)', L({ loot: 'corpse', run: 2, who: 'Owenlight', corpse: 'Ravenclaw Servant', id: '17379390993362610903', level: 14,
    ok: true, gold: 16, items: [{ id: 2589, name: 'Linen Cloth', count: 1, quality: 1, class: 'trade_goods' },
      { id: 6549, name: "Soldier's Cloak", count: 1, quality: 1, class: 'armor' }] }),
  (f) => f.text === "Owenlight 拾 Ravenclaw Servant (L14)：16 铜、Linen Cloth、[白] Soldier's Cloak");
  for (const level of [0, '18', null, true, -2]) {
    ok(`corpse, a level not known (${JSON.stringify(level)})`, L({ loot: 'corpse', who: 'Owentank', corpse: 'Worg', level, ok: true, items: [{ id: 2672, name: 'Stringy Wolf Meat', count: 1 }] }),
      (f) => f.text === 'Owentank 拾 Worg：Stringy Wolf Meat');
  }
  ok('corpse nothing, with level', L({ loot: 'corpse', who: 'Owenlight', corpse: 'Worg', level: 10, ok: true, nothing: true, note: 'nothing to loot' }),
    (f) => f.text === 'Owenlight 拾 Worg (L10)：没东西');
  ok('corpse dry, with level', L({ loot: 'corpse', dry_run: true, who: 'Owenblade', corpse: 'Wolf', level: 12, escort: null }), (f) => f.text === '演练：Owenblade 会去捡 Wolf (L12)');
  ok('corpse failed, with level', L({ loot: 'corpse', who: 'Owenblade', corpse: 'Wolf', level: 12, ok: false, error: 'loot: too far' }),
    (f) => f.type === 'fail' && f.text === 'Owenblade 捡 Wolf (L12) 失败：loot: too far');
  ok('corpse dry', L({ loot: 'corpse', dry_run: true, who: 'Owenblade', corpse: 'Wolf', escort: null }), (f) => f.text === '演练：Owenblade 会去捡 Wolf');
  ok('corpse failed', L({ loot: 'corpse', who: 'Owenblade', corpse: 'Wolf', ok: false, error: 'loot: too far', lost: true }),
    (f) => f.type === 'fail' && f.text === 'Owenblade 捡 Wolf 失败：loot: too far（回答丢了，没重发）');
  // Supervisor msg_adabd22f49ee (b): the later looters, sent or not, each with why
  ok('after', L({ loot: 'after', run: 3, corpse: 'Worg', id: 'c1', level: 10, entry: 1765,
    sent: [{ who: 'Owenheal', rule: 'learn', why: '派 Owenheal：学习期（这种怪还没学到按人掉的东西，已连续 1/3 具没人拾到），他有没完成的收集任务' }],
    not_sent: [{ who: 'Owenfrost', why: '不派：没有没完成的收集任务' }], learning: { misses: 1, of: 3 } }),
  (f) => f.type === 'event' && f.text === 'Worg (L10) 之后的人：派 Owenheal：学习期（这种怪还没学到按人掉的东西，已连续 1/3 具没人拾到），他有没完成的收集任务；'
    + 'Owenfrost 不派：没有没完成的收集任务（学习期，已连续 1/3 具没人拾到按人掉的东西）');
  ok('after, nobody sent', L({ loot: 'after', corpse: 'Worg', not_sent: [{ who: 'Owenheal', why: '不派：这种怪没有按人掉的东西（连续 3 具没人拾到，学习期已过）' }] }),
    (f) => f.text === 'Worg 之后的人：Owenheal 不派：这种怪没有按人掉的东西（连续 3 具没人拾到，学习期已过）');
  // review-small5-small6-20261210 low 4: this run's corpses already sent for learning count
  ok('after, learning with this run\'s count', L({ loot: 'after', corpse: 'Worg', sent: [{ who: 'Owenheal', rule: 'learn',
    why: '派 Owenheal：学习期（这种怪还没学到按人掉的东西，已连续 0/3 具没人拾到，这一轮已派 2 具），他有没完成的收集任务' }],
  learning: { misses: 0, of: 3, sent: 2 } }),
  (f) => f.text === 'Worg 之后的人：派 Owenheal：学习期（这种怪还没学到按人掉的东西，已连续 0/3 具没人拾到，这一轮已派 2 具），他有没完成的收集任务'
    + '（学习期，已连续 0/3 具没人拾到按人掉的东西，这一轮已派 2 具）');
  ok('escort step', L({ loot: 'escort', run: 2, who: 'Owenheal', corpse: 'Murloc', step: 2, of: 3, point: [10.4, 2, 0], resent: ['Owenheal'],
    guard_follow: false, y: null, main_off_yd: 0.8 }), (f) => f.text === '陪 Owenheal 去 Murloc：第 2/3 步 → (10, 2, 0)，补发 Owenheal，主力离点 0.8 码');
  ok('escort hit', L({ loot: 'escort', run: 2, hit: true, release_s: 4.6 }), (f) => f.text === '陪走中有人被打：模块 2 过了 4.6 秒才放开');
  ok('skip bags', L({ loot: 'skip', who: 'Owenheal', corpse: 'Murloc', why: '包满，清理只演练' }), (f) => f.key === 'bags' && f.text === 'Owenheal：Murloc 包满，清理只演练');
  ok('skip', L({ loot: 'skip', id: 'c1', corpse: 'Murloc', why: '尸体不见了' }), (f) => f.key === null && f.text === 'Murloc 尸体不见了');
  ok('destroy dry capped', L({ loot: 'destroy', run: 4, who: 'Owentank', id: 6889, name: 'Small Egg', count: 3, from: 'backpack', slot: 4, rule: 'A3',
    tier: 'cheap', sell: 4, purpose: 'quest', dry_run: true, capped: '铁律 irreversible-ops-human-approval 未改：只演练', counted: true }),
  (f) => f.key === 'loot' && f.text === '演练：会删 Owentank 的 Small Egg x3（材料，便宜档，单价 4 铜，为了 quest，backpack:4）；铁律 irreversible-ops-human-approval 未改：只演练；计入给 Supervisor 的 30 条');
  ok('destroy live stale', L({ loot: 'destroy', who: 'Owentank', id: 878, name: 'Fist-sized Spinneret', count: 1, from: 'bag1', slot: 2, rule: 'A1',
    tier: 'cheap', sell: 56, purpose: 'other', stale_inputs: ['quests:Owenfrost'] }), (f) => f.type === 'act' && f.text.startsWith('删了 Owentank 的 Fist-sized Spinneret（灰')
    && f.text.endsWith('；过期的输入：quests:Owenfrost'));
  ok('plan_diff', L({ loot: 'plan_diff', who: 'Owentank', dry_run_plan: [{}], live_plan: [] }), (f) => f.text.includes('演练 1 叠，现在 0 叠'));
  ok('assign', L({ loot: 'assign', item: 5195, name: 'Gold-flecked Gloves', to: 'Owenlight', rule: 'bop_gain', dry_run: true }),
    (f) => f.key === null && f.text === '演练：会把 Gold-flecked Gloves 分给 Owenlight（bop_gain）');
  ok('assign for sale', L({ loot: 'assign', item: 5201, name: 'Plate Helm', to: 'Owenheal', rule: 'for_sale', for_sale: true, why: '没人能用：给空格最多的人拿去卖' }),
    (f) => f.text === '把 Plate Helm 分给 Owenheal（for_sale，拿去卖）：没人能用：给空格最多的人拿去卖');
  ok('unsure', L({ loot: 'unsure', item: 5191, name: 'Cruel Barb', to: 'Owentank', rule: 'unsure', why: '读不到数据' }),
    (f) => f.key === 'loot' && f.label === '拿不准' && f.text.includes('分给 Owentank'));
  ok('manual', L({ loot: 'manual', run: 5, item: 5201, name: 'Emberstone Staff', corpse: 'c1', corpse_name: 'Defias Pirate', suggest: 'Owenheal',
    why: '铁律 irreversible-ops-human-approval 未改：只演练', forgone: [{ who: 'Owenheal', items: [3716] }, { who: 'Owenfrost', items: [] }] }),
  (f) => f.key === 'loot' && f.label === '待人工分配' && f.text === '待人工分配：Emberstone Staff（尸体 Defias Pirate，建议给 Owenheal）：铁律 irreversible-ops-human-approval 未改：只演练；放弃的任务份额：Owenheal（3716）、Owenfrost');
  ok('manual bare', L({ loot: 'manual', item: 424242 }), (f) => f.text === '待人工分配：424242（尸体 ?）');
  ok('method', L({ loot: 'method', who: 'Owentank', why: 'round_robin', text: '拾取方式不是自由拾取（loot+ 不回 roll、不改拾取方式）' }),
    (f) => f.key === 'loot' && f.text === 'Owentank 的 loot 回答里有 轮流拾取的剩余物品：拾取方式不是自由拾取（loot+ 不回 roll、不改拾取方式）');
  // 1b (Supervisor msg_bba252347100): the config's method against a reply's, e.g. master_loot on a free for all
  ok('method against the config', L({ loot: 'method', run: 3, who: 'Owentank', corpse: 'Defias Pirate', why: 'master_loot', method: 'master',
    config: 'free_for_all', place: 'continent', text: '拾取方式和配置不一致：配置是 free_for_all（continent），loot 回复是 master：这一轮按 master 办（loot+ 不回 roll、不改拾取方式）' }),
  (f) => f.key === 'loot' && f.text === 'Owentank 的 loot 回答里有 队长分配的物品（master_loot）：拾取方式和配置不一致：配置是 free_for_all（continent），loot 回复是 master：这一轮按 master 办（loot+ 不回 roll、不改拾取方式）');
  ok('skip switched (an old line)', L({ loot: 'skip', run: 3, who: 'Owentank', corpse: 'Young Stranglethorn Tiger', id: 'c1', why: '包满：换成 Owenlight（先换人再清理）' }),
    (f) => f.key === 'bags' && f.text === 'Owentank：Young Stranglethorn Tiger 包满：换成 Owenlight（先换人再清理）');
  // 5.3 after Supervisor msg_6391c15f140f: one without room is skipped, his loot to one with room; nobody: 需要卖店
  ok('skip switched', L({ loot: 'skip', run: 3, who: 'Owentank', corpse: 'Young Stranglethorn Tiger', id: 'c1', why: '包满：换成 Owenlight' }),
    (f) => f.key === 'bags' && f.text === 'Owentank：Young Stranglethorn Tiger 包满：换成 Owenlight');
  ok('skip own share', L({ loot: 'skip', run: 3, who: 'Owenlight', corpse: 'Murloc', id: 'c1', why: '包满：跳过他这份（loot 不销毁物品）' }),
    (f) => f.key === 'bags' && f.text === 'Owenlight：Murloc 包满：跳过他这份（loot 不销毁物品）');
  ok('skip nobody with room', L({ loot: 'skip', run: 3, corpse: 'Murloc', id: 'c1', why: '包满：没有空格够的人能捡' }),
    (f) => f.key === 'bags' && f.text === 'Murloc 包满：没有空格够的人能捡');
  ok('need_vendor', L({ loot: 'need_vendor', run: 7, need: 2, free: { Owentank: 0, Owenlight: 1, Owenheal: 0, Owenfrost: 0, Owenblade: 0 },
    text: '需要卖店：五个人的空格都不够这次拾取（要 2 格；Owentank 0、Owenlight 1、Owenheal 0、Owenfrost 0、Owenblade 0）' }),
  (f) => f.key === 'bags' && f.label === '需要卖店' && f.cls === 'c-incident'
    && f.text === '需要卖店：五个人的空格都不够这次拾取（要 2 格；Owentank 0、Owenlight 1、Owenheal 0、Owenfrost 0、Owenblade 0）');
  ok('need_vendor without its text', L({ loot: 'need_vendor', need: 1 }), (f) => f.key === 'bags' && f.text === '需要卖店：五个人的空格都不够这次拾取（要 1 格）');
  ok('need_vendor end', L({ loot: 'need_vendor', end: true, need: 2, after_s: 310.5, text: '不再需要卖店：Owenheal 6 格空' }),
    (f) => f.key === null && f.label === '卖店' && f.text === '不再需要卖店：Owenheal 6 格空');
  // review-lootplus-1b-neverdestroy-20261210 low 2: loot+ off / auto off takes the hint back (an end line with why)
  ok('need_vendor end: loot+ off', L({ loot: 'need_vendor', end: true, why: 'off', need: 2, after_s: 12.0, text: '需要卖店的提示撤掉：loot+ 关了（off），不再看背包' }),
    (f) => f.key === null && f.label === '卖店' && f.text === '需要卖店的提示撤掉：loot+ 关了（off），不再看背包');
  // ... low 3: a share of what was left, passed on once more
  ok('skip leftover passed on', L({ loot: 'skip', run: 3, who: 'Owenblade', corpse: 'Murloc', id: 'c1', why: '包满：剩下的东西换成 Owenlight' }),
    (f) => f.key === 'bags' && f.text === 'Owenblade：Murloc 包满：剩下的东西换成 Owenlight');
  // review-lootplus-1b-postapproval3-20261210 1: his own share skipped as well, said in the same line
  ok('skip own share and leftover passed on', L({ loot: 'skip', run: 3, who: 'Owenlight', corpse: 'Murloc', id: 'c1', why: '包满：跳过他这份，剩下的东西换成 Owenheal' }),
    (f) => f.key === 'bags' && f.text === 'Owenlight：Murloc 包满：跳过他这份，剩下的东西换成 Owenheal');
  ok('manual unknown at the end', L({ loot: 'manual', run: 4, item: 990777, name: 'Odd Stone', corpse: 'c1', corpse_name: 'Bluegill Forager', reason: 'unique',
    why: '物品未知，可能是蓝色拾取绑定（这一轮在等 item_info 时结束了）' }),
  (f) => f.key === 'loot' && f.text === '待人工分配：Odd Stone（尸体 Bluegill Forager）：物品未知，可能是蓝色拾取绑定（这一轮在等 item_info 时结束了）');
  ok('yield', L({ loot: 'yield', kind: 'Y3', who: 'Owenlight', why: 'Owenlight 被别人移动（脱战 3 秒内 ≥ 3 码）', until: '2026-12-04T10:00:30.00Z' }),
    (f) => f.key === 'loot' && f.text.startsWith('给舵手让位（Y3）：Owenlight 被别人移动（脱战 3 秒内 ≥ 3 码），到 '));
  ok('yield end', L({ loot: 'yield', kind: 'Y2', who: 'Owentank', end: true }), (f) => f.key === null && f.text === 'Y2 让位结束（Owentank 站住了）');
  ok('hold', L({ loot: 'hold', by: '舵手', s: 60, until: '2026-12-04T10:01:00.00Z', why: '自己捡' }), (f) => f.text.startsWith('舵手 锁住拾取 60 秒，到 ') && f.text.endsWith('：自己捡'));
  ok('hold released', L({ loot: 'hold', released: true, by: '舵手', was: '大副' }), (f) => f.text === '舵手 解除了拾取的手动锁（原来是 大副 锁的）');
  ok('stop B', L({ loot: 'stop', run: 7, how: 'timeout', why: '超过 60 秒', kind: 'B', halted: ['Owenlight'] }),
    (f) => f.key === 'loot' && f.text === '拾取 #7 结束：超时（超过 60 秒），停下了 Owenlight');
  ok('stop done', L({ loot: 'stop', run: 7, how: 'done', why: '都捡完了', kind: 'A' }), (f) => f.key === null && f.text === '拾取 #7 结束：完成（都捡完了）');
  // Supervisor msg_b3ad6ef05219: 一键停止全部 / 结束全部 stop loot+ as at the exit, the service going on; exit is the quit
  ok('stop stop_all', L({ loot: 'stop', run: 8, how: 'stop_all', why: 'stop_all', kind: 'B', halted: ['Owenlight'] }),
    (f) => f.key === 'loot' && f.text === '拾取 #8 结束：一键停止（stop_all），停下了 Owenlight');
  ok('stop kill_all', L({ loot: 'stop', run: 9, how: 'kill_all', why: 'kill_all', kind: 'B', halted: [] }),
    (f) => f.key === 'loot' && f.text === '拾取 #9 结束：结束全部（kill_all），停下了 没人');
  ok('stop exit', L({ loot: 'stop', run: 10, how: 'exit', why: 'exit', kind: 'B', halted: ['Owenblade'] }),
    (f) => f.key === 'loot' && f.text === '拾取 #10 结束：服务退出（exit），停下了 Owenblade');
  // G2 (Supervisor msg_b282b61c5973): a sheep left, loot+ walks nobody to a corpse (a run ends A, a start is refused)
  ok('stop sheep', L({ loot: 'stop', run: 11, how: 'sheep', why: '还有 1 只被变羊的怪没杀，杀完再去捡', kind: 'A' }),
    (f) => f.key === 'loot' && f.text === '拾取 #11 结束：还有被变羊的怪没杀（还有 1 只被变羊的怪没杀，杀完再去捡）');
  ok('refuse sheep', L({ loot: 'refuse', why: 'sheep', by: '舵手', reason: 'api' }), (f) => f.text === '按请求拾取没开始：还有被变羊的怪没杀（舵手 请求的）');
  // review-sheep-only-20261211 nit 4: the guards' marks could not be read (sheep_read, as the long move's)
  ok('sheep_read failed', L({ loot: 'sheep_read', how: 'failed', error: 'OSError: x', known: 0 }), (f) => f.key === 'error'
    && f.label === '变羊标记' && f.text === 'loot+ 读不到变羊标记（OSError: x）：先不去捡，连着几次读不到就当作没有羊');
  ok('sheep_read failed, sheep known', L({ loot: 'sheep_read', how: 'failed', error: 'C:\\x\\data\\marks\\Owenfrost.json: busy: still being replaced after 3 reads (PermissionError)', known: 2 }),
    (f) => f.text === 'loot+ 读不到变羊标记（C:\\x\\data\\marks\\Owenfrost.json: busy: still being replaced after 3 reads (PermissionError)）：还知道的 2 只羊照算，杀完再去捡');
  ok('sheep_read gave_up', L({ loot: 'sheep_read', how: 'gave_up', fails: 4, error: 'OSError: x' }), (f) => f.key === 'error'
    && f.text === 'loot+ 连续 4 次读不到变羊标记：不再为读不到的标记等，当作那里没有羊（OSError: x）');
  ok('auto_off', L({ loot: 'auto_off', error: 'RuntimeError: boom', count: 3 }), (f) => f.key === 'error' && f.type === 'fail'
    && f.text === 'loot+ 连续出错 3 次，自己变 off（改 mode 或重启才恢复）：RuntimeError: boom');
  ok('summary', L({ loot: 'summary', run: 12, how: 'done', text: '拾取 #12（自动，3 具，8.4 秒）：Owenheal 拾 Murloc (L9)：Murloc Head（Q559 4→5/10）' }),
    (f) => f.key === 'loot' && f.label === '汇总' && f.text === '拾取 #12（自动，3 具，8.4 秒）：Owenheal 拾 Murloc (L9)：Murloc Head（Q559 4→5/10）');
  // Supervisor msg_beb3531da368: the live runs 10, 2 and 11 of 2026-12-10 as the new text has them (shown as written)
  for (const text of ['拾取 #10（长途移动，2 具，2.0 秒）：Owentank 拾 Worg (L10)：Stringy Wolf Meat、Fractured Canine；Owentank 拾 Worg (L10)：Stringy Wolf Meat',
    "拾取 #2（长途移动，1 具，1.9 秒）：Owenlight 拾 Ravenclaw Servant (L14)：16 铜、Linen Cloth、[白] Soldier's Cloak",
    '拾取 #11（长途移动，0 具，0.0 秒）：没拾取：Worg (L10)（20 码内有活着的敌人 Worg）',
    // Supervisor msg_06691eefe720: why the first looter was picked, after his part
    '拾取 #13（长途移动，1 具，6.3 秒）：Owenblade 拾 Vampiric Duskbat：Dried Bat Blood、Patch of Bat Hair（选 Owenblade：空格 19 最多（15 码内）；Owentank 空格 2 ≤ 4，主力不拾）',
    // small-10 c: an automatic run's retry after a yield (lootplus/plan.py summary_text)
    '拾取 #2（自动重试 1/2，#1 让位 Y3 之后，1 具，3.0 秒）：Owenblade 拾 Decrepit Darkhound (L20)：37 铜、Linen Cloth（选 Owenblade：空格 14 最多（15 码内）；Owentank 空格 12，可用 8）']) {
    ok(`summary ${text.slice(0, 6)}`, L({ loot: 'summary', run: 1, how: 'done', text }), (f) => f.label === '汇总' && f.text === text);
  }
  ok('stats', L({ loot: 'stats', seconds: 3600, calls: { move_to: 12, loot: 9 }, held: 2, over_budget: 1, deferred: 0, lost: 1,
    escort: { steps: 6, resends: 1, deviations: 0, hit: 1, hit_max_s: 4.6 }, dry_counted: 3 }),
  (f) => f.type === 'sys' && f.text === 'loot+ 60 分钟：调用 move_to 12、loot 9；推到下一轮 退避 2、预算 1、推迟 0，回答丢了 1；陪走 6 步、补发 1、偏离 0、被打 1（最久 4.6 秒）；演练会删 3 条');
  ok('stats with a refusal', L({ loot: 'stats', seconds: 3600, calls: { loot: 1 }, held: 0, over_budget: 0, deferred: 0, lost: 0, escort: {}, refused: 1 }),
    (f) => f.text.endsWith('；拒绝了 1 次销毁调用（loot 永远不销毁物品）') && !f.text.includes('演练会删'));
  ok('error', L({ loot: 'error', error: 'TypeError: x', count: 2 }), (f) => f.key === 'error' && f.text === 'loot+ 出错（第 2 次）：TypeError: x');
  ok('error refused', L({ loot: 'error', who: 'Owenlight', refused: 'destroy_item', error: 'destroy_item 被拒绝：loot 永远不销毁物品（wow:team:owen-five:rule:loot-never-destroy:v1）' }),
    (f) => f.key === 'error' && f.text.includes('被拒绝：loot 永远不销毁物品'));
  for (const k of ['config', 'start', 'refuse', 'corpse', 'after', 'escort', 'skip', 'destroy', 'plan_diff', 'assign', 'unsure', 'manual', 'method', 'yield',
    'hold', 'stop', 'auto_off', 'summary', 'stats', 'error', 'need_vendor', 'sheep_read']) ok(`bare ${k}`, L({ loot: k }), () => true);
  check('loot+ an unknown kind falls to 其他, never to the guards\' format', L({ loot: 'zzz' }).label === '其他');
}
// main.js tails logs/longmove.jsonl too, but passes only its backoff lines, (small-3 item 2) its deck_breath lines, (extra fix
// round item 3) its deck_all_off lines, (follow-up 2 item 3) its deck_handoff lines, (merge-s34) its deck_handoff_back
// lines and (review-sheep-only-20261211 nit 4) its sheep_read lines, not the deck_leave order line
  const lm = path.join(tmp, 'logs', 'longmove.jsonl');
  fs.writeFileSync(lm, [{ t: T(1), event: 'step', seq: 1 }, { t: T(2), event: 'backoff', backoff: 'start', seq: 2 }, { t: T(3), event: 'exit', why: 'x' },
    { t: T(3), event: 'deck_fix', member: 'Owenlight', how: 'board' }, { t: T(3), event: 'deck_breath', member: 'Owenlight', left_s: 20 },
    { t: T(3), event: 'deck_ok', member: 'Owenlight' }, { t: T(3), event: 'ship_wait', how: 'route' },
    { t: T(3), event: 'deck_leave', members: ['Owenlight'], sails_in: 9 }, { t: T(3), event: 'deck_leave_still', members: ['Owenlight'] },
    { t: T(3), event: 'deck_all_off', ok: true, members: ['Owenlight'], sails_in: 9 },
    { t: T(3), event: 'deck_handoff', member: 'Owenblade', boards: 2 }, { t: T(3), event: 'deck_handoff_dry', member: 'Owenblade' },
    { t: T(3), event: 'deck_handoff_back', member: 'Owenblade', after_s: 3 }, { t: T(3), event: 'deck_handoff_end', member: 'Owenblade' },
    { t: T(3), event: 'sheep_read', how: 'failed', error: 'x', known: 0 }]
    .map((x) => JSON.stringify(x)).join('\n') + '\n{"t": "2026-12-04T10:00:04.00Z", "event": "backoff", "backoff": "end"}\nnot json\n');
  const src = j(M.sources()).find((x) => x.src === 'longmove');
  check('the console tails logs/longmove.jsonl', !!src && src.file === lm, j(M.sources()));
  const got = j(M.readNew({ ...M.sources().find((x) => x.src === 'longmove'), offset: 0, partial: '' }, true));
  check('... only its backoff, deck_breath, deck_all_off, deck_handoff, deck_handoff_back and sheep_read lines, as module longmove', got.length === 7
    && got.every((l) => l.daemon === 'longmove' && l.member === null)
    && got.map((l) => l.rec.backoff || l.rec.event).join() === 'start,deck_breath,deck_all_off,deck_handoff,deck_handoff_back,sheep_read,end', got);
  check('the modules\' logs are passed whole as before', j(M.sources()).filter((x) => !['longmove', 'lootplus', 'grind'].includes(x.src)).every((x) => !x.only)
    && j(M.sources()).length === 10, j(M.sources()));   // grind: its key lines (commander msg_7a83e9aaab8d)
  // logs/mobtrace.jsonl (collector/mobtrace.py) is for scripts/mobtrace.py only: the console never tails it
  check('the console does not tail logs/mobtrace.jsonl', !j(M.sources()).some((x) => /mobtrace/.test(String(x.file))), j(M.sources()));
  // ... and logs/lootplus.jsonl: loot+'s key lines only (docs/design-loot-plus-20261209.md 7.2; an escort step is not one)
  const lpf = path.join(tmp, 'logs', 'lootplus.jsonl');
  const kinds = ['config', 'start', 'refuse', 'corpse', 'escort', 'skip', 'destroy', 'plan_diff', 'assign', 'unsure', 'manual', 'method',
    'yield', 'hold', 'stop', 'auto_off', 'summary', 'stats', 'error', 'need_vendor', 'sheep_read'];
  fs.writeFileSync(lpf, kinds.map((k, i) => JSON.stringify({ t: T(i % 60), loot: k })).join('\n') + '\n'
    + JSON.stringify({ t: T(20), loot: 'skip', who: 'Owenheal', corpse: 'Murloc', why: '包满，清理只演练：换人' }) + '\n'
    + JSON.stringify({ t: T(21), loot: 'skip', who: 'Owenheal', corpse: 'Murloc', why: '离主力 40 码' }) + '\n');
  const lsrc = j(M.sources()).find((x) => x.src === 'lootplus');
  check('the console tails logs/lootplus.jsonl', !!lsrc && lsrc.file === lpf, j(M.sources()));
  const lgot = j(M.readNew({ ...M.sources().find((x) => x.src === 'lootplus'), offset: 0, partial: '' }, true));
  check('... only its key lines, as module lootplus', lgot.every((l) => l.daemon === 'lootplus' && l.member === null)
    && lgot.map((l) => l.rec.loot).join() === 'destroy,unsure,manual,method,yield,stop,auto_off,summary,error,need_vendor,sheep_read,skip', lgot.map((l) => l.rec.loot));
  const bagLine = lgot.find((l) => l.rec.loot === 'skip');
  check('... and a "bags full" skip line, shown as the bags event (host review item 8)', !!bagLine && /包满/.test(bagLine.rec.why)
    && R.format(bagLine).key === 'bags', bagLine);
}
f = g({ member: 'Owenheal', bags_error: 'inventory: not in world', again_s: 300 }, 'collector', null);
check('bags error', f.key === 'bags' && f.type === 'fail' && f.who === 'Owenheal' && f.text.includes('看不了包裹') && f.text.includes('300 秒后再试'), f);
f = g({ member: 'Owenheal', bags: 'ok', free: 9, total: 64, low_free: 4, recovered: true }, 'collector', null);
check('bags read again', f.key === 'bags' && f.text.includes('又能看了') && f.text.includes('9/64'), f);
f = g({ started: true, poll_s: 1, status_s: 1, range_yd: 100, bags_s: 300, bags_low_free: 4, members: ['a'], status_fields: ['life'], parent_pid: 1 }, 'collector', null);
check('collector start says how often the bags are read', f.text.includes('包裹每人每 300 秒') && f.text.includes('≤ 4 格'), f);
f = g({ config: { poll_s: 1, status_s: 1, range_yd: 100, bags_s: 600, bags_low_free: 6 }, was: { poll_s: 1, status_s: 1, range_yd: 100, bags_s: 300, bags_low_free: 4 } }, 'collector', null);
check('collector config change shows the bag settings', f.text.includes('包裹每 600 秒、≤ 6 格提醒（原来 300 秒、4 格）'), f);
f = g({ config: { poll_s: 1, status_s: 1, range_yd: 100, bags_s: 0, bags_low_free: 4 }, was: { poll_s: 1, status_s: 1, range_yd: 100, bags_s: 300, bags_low_free: 4 } }, 'collector', null);
check('collector config change: bags off', f.text.includes('不看包裹（原来 300 秒、4 格）') && !f.text.includes('每 0 秒'), f);
f = g({ config: { poll_s: 1, status_s: 1, range_yd: 100, bags_s: 300, bags_low_free: 4 }, was: { poll_s: 1, status_s: 1, range_yd: 100, bags_s: 0, bags_low_free: 4 } }, 'collector', null);
check('collector config change: bags on again', f.text.includes('包裹每 300 秒、≤ 4 格提醒（原来不看）'), f);
f = g({ started: true, poll_s: 1, status_s: 1, range_yd: 100, bags_s: 0, bags_low_free: 4, members: ['a'], status_fields: ['life'], parent_pid: 1 }, 'collector', null);
check('collector start: bags off', f.text.includes('不看包裹'), f);
// loot+ phase 0, the collector's own lines (review-lootplus-p0-20261209 item 1): a quest_log / equipment / skills read
// that fails and the next good one, the new counts of the minute summary, the four switches on the start / config lines
f = g({ member: 'Owenheal', items_error: 'quest_log: sidecar transport error (127.0.0.1:8889): Too many open files (os error 24)', read: 'quest_log', again_s: 600 }, 'collector', null);
check('items error: which read, why, when again, the last reading kept', f.type === 'fail' && f.label === '队员物品' && f.key === null && f.who === 'Owenheal'
  && f.text === 'Owenheal 读不了任务日志：quest_log: sidecar transport error (127.0.0.1:8889): Too many open files (os error 24)（600 秒后再试，沿用上次的读数）', f);
check('items error: no failed member, no undefined', !f.text.includes('读取失败') && !/undefined/.test(f.text), f);
f = g({ member: 'Owenblade', items_error: 'timeout: no reply within 2 s', read: 'skills', again_s: 60 }, 'collector', null);
check('items error: skills, again within a minute', f.text === 'Owenblade 读不了技能：timeout: no reply within 2 s（60 秒后再试，沿用上次的读数）', f);
f = g({ member: 'Owenlight', items_error: 'no usable equipment reply', read: 'equipment', again_s: 1800 }, 'collector', null);
check('items error: equipment', f.text === 'Owenlight 读不了装备：no usable equipment reply（1800 秒后再试，沿用上次的读数）', f);
f = g({ member: 'Owenlight', items_error: 'x' }, 'collector', null);
check('items error without read / again_s', f.type === 'fail' && !/undefined/.test(f.text) && f.text.includes('? 秒后再试'), f);
for (const [tool, zh] of [['quest_log', '任务日志'], ['equipment', '装备'], ['skills', '技能']]) {
  f = g({ member: 'Owenheal', items: tool, recovered: true }, 'collector', null);
  check(`items recovered (${tool}): an event, no failure, no error`, f.type === 'event' && f.cls === 'c-event' && f.key === null && f.label === '队员物品'
    && f.who === 'Owenheal' && f.text === `Owenheal 又能读${zh}了` && !f.text.includes('失败') && !/undefined/.test(f.text), f);
}
f = g({ member: 'Owenheal', state: 'ok' }, 'collector', null);
check('the member state lines are as before', f.text === 'Owenheal 恢复读取' && f.key === null, f);
f = g({ member: 'Owenheal', state: 'timeout: no reply within 2 s' }, 'collector', null);
check('... a failed member still an error', f.text === 'Owenheal 读取失败：timeout: no reply within 2 s' && f.key === 'error', f);
f = g({ summary: { seconds: 60, rounds: 60, calls_per_s: 11.1, look: 300, status: 150, round_ms_avg: 150, round_ms_max: 170, bags: 1,
  items: { reads: 7, failed: 1, write_failed: 2 }, loot_window: { rounds: 40, corpse_looks: 190, full: 3 } } }, 'collector', null);
check('collector summary: the loot+ reads and the corpse window', f.text.includes('，看包裹 1 次，读任务日志 / 装备 / 技能 7 次（失败 1），party_items.json 写入失败 2 次（文件被别的程序占着，30 秒后再试），'
  + '尸体窗口开了 40 轮（去掉 alive 的 look 190 次，其中满 40 的 3 次）') && !/undefined/.test(f.text), f);
f = g({ summary: { seconds: 60, rounds: 60, items: { reads: 3, failed: 0, write_failed: 0 } } }, 'collector', null);
check('collector summary: reads without failures', f.text.endsWith('，读任务日志 / 装备 / 技能 3 次') && !f.text.includes('尸体窗口'), f);
f = g({ summary: { seconds: 60, rounds: 60, calls_per_s: 10, look: 300, status: 150, round_ms_avg: 150, round_ms_max: 170, loot_window: { rounds: 5 } } }, 'collector', null);
check('collector summary: a window line without its counts', f.text.includes('尸体窗口开了 5 轮（去掉 alive 的 look 0 次，其中满 40 的 0 次）') && !/undefined/.test(f.text), f);
f = g({ summary: { seconds: 60, rounds: 60, loot_window_s: 0, quests_s: 0, equip_s: 0, skills_s: 0 } }, 'collector', null);
check('collector summary without loot+ counts says nothing of them', !/尸体窗口|任务日志/.test(f.text), f);
const LP0 = { poll_s: 1, status_s: 2, range_yd: 100, bags_s: 300, bags_low_free: 4, quest_look_s: 2 };
f = g({ config: { ...LP0, loot_window_s: 90, quests_s: 600, equip_s: 0, skills_s: 0 }, was: { ...LP0, loot_window_s: 0, quests_s: 0, equip_s: 0, skills_s: 0 } }, 'collector', null);
check('collector config change shows the loot+ switches', f.text.endsWith('（原来 300 秒、4 格），尸体窗口 90 秒（原来关），任务日志每 600 秒（原来不读），不读装备，不读技能') && !/undefined/.test(f.text), f);
f = g({ config: { ...LP0, loot_window_s: 0, quests_s: 1200, equip_s: 1800, skills_s: 21600 }, was: { ...LP0, loot_window_s: 90, quests_s: 600, equip_s: 1800, skills_s: 21600 } }, 'collector', null);
check('collector config change: the window off, a period changed', f.text.endsWith('，尸体窗口关（原来 90 秒），任务日志每 1200 秒（原来每 600 秒），装备每 1800 秒，技能每 21600 秒'), f);
f = g({ config: { ...LP0, loot_window_s: 90, quests_s: 0, equip_s: 0, skills_s: 0 }, was: LP0 }, 'collector', null);
check('collector config change: old values without the keys were off', f.text.endsWith('，尸体窗口 90 秒（原来关），不读任务日志，不读装备，不读技能'), f);
f = g({ config: { poll_s: 1, status_s: 1, range_yd: 100, bags_s: 300, bags_low_free: 4 }, was: { poll_s: 1, status_s: 1, range_yd: 100, bags_s: 300, bags_low_free: 4 } }, 'collector', null);
check('collector config line of before loot+: nothing of it', !/尸体窗口|任务日志|装备|技能/.test(f.text), f);
f = g({ started: true, ...LP0, loot_window_s: 90, quests_s: 600, equip_s: 1800, skills_s: 21600, members: ['a'], status_fields: ['life'], parent_pid: 1,
  sightings: 'http://127.0.0.1:8771/' }, 'collector', null);
check('collector start shows the loot+ switches', f.text.includes('（≤ 4 格提醒），尸体窗口 90 秒，任务日志每人每 600 秒，装备每人每 1800 秒，技能每人每 21600 秒，视野缓存 http://127.0.0.1:8771/')
  && !/undefined/.test(f.text), f);
f = g({ started: true, ...LP0, loot_window_s: 0, quests_s: 0, equip_s: 0, skills_s: 0, members: ['a'], status_fields: ['life'], parent_pid: 1 }, 'collector', null);
check('collector start: all off', f.text.endsWith('，尸体窗口关，不读任务日志，不读装备，不读技能'), f);
f = g({ backoff: 'start', why: 'open_files', poll_s: 1, extra_s: 3, slowed: ['status', 'wide', 'quest', 'bags', 'qlog', 'equip', 'skills'], combat: false,
  configured_s: 1, clear_s: 60.0, member: 'Owentank', call: 'qlog', error: 'quest_log: Too many open files (os error 24)', errors: 1 }, 'collector', null);
check('backoff start names the loot+ reads', f.text.includes('采集的额外读取（status、宽视野、只看 NPC 的 look、包裹、任务日志、装备、技能）') && !/undefined/.test(f.text), f);
// the sightings window opens http://127.0.0.1:<port>/: the Host the collector's page answers (review-lootplus-p0 item 10)
check('sightings window URL: 127.0.0.1 and the configured port', M.sightingsUrl() === `http://127.0.0.1:${JSON.parse(fs.readFileSync(path.join(tmp, 'collector', 'config.json'), 'utf8')).sightings_port}/`
  && /^http:\/\/127\.0\.0\.1:\d+\/$/.test(M.sightingsUrl()), M.sightingsUrl());
f = g({ exit: 'parent_gone', parent_pid: 4242 }, 'common', null);
check('parent gone', f.key === 'error' && f.type === 'fail' && f.text.includes('4242'), f);
f = g({ observe: 'dead' });
check('observe dead', f.key === 'death', f);
f = g({ observe: 'no_position' });
check('gate: no position', f.key === null && f.text === '读不到自己的位置：只观察，不做任何动作', f);
f = g({ observe: 'end', was: 'no_position', after_s: 2 });
check('gate: position back', f.text === '又读到位置了，接着决策（记忆保留）', f);
f = g({ started: true, self: 'Owenheal', server: 'wow_owenzc', execute: 'dry_run', spells: 31, parent_pid: 1,
  skills: { file: 'x', enabled: 12, not_learned: ['Scorch'], unconfigured: [], rank_missing: [] } });
check('guard started', f.type === 'sys' && f.text.includes('演练模式') && f.text.includes('Scorch') && f.text.includes('31'), f);
f = g({ rule_errors: ['C4_heal: KeyError'], count: 1 });
check('rule errors', f.key === 'error' && f.type === 'fail', f);
// the lines added by the infra fixes of 2026-12-04
f = g({ observe: 'paused_legacy', why: 'x', legacy: [{ file: 'C:/wow/teamfight/.lock', pid: 77 }] });
check('paused for an old script', f.key === 'error' && f.text.includes('旧版 teamfight 脚本在运行') && f.text.includes('.lock PID 77'), f);
f = g({ observe: 'end', was: 'paused_legacy', after_s: 9 });
check('pause end', f.key === null && f.text.includes('旧版脚本已不在'), f);
f = g({ observe: 'end', was: 'unreadable', after_s: 1 });
check('unreadable end keeps memory', f.key === null && f.text.includes('记忆保留'), f);
check('an observe end of before the drain field says nothing of events', f.text === '又读到了，接着决策（记忆保留）', f);
// Supervisor msg_b58c6bbc6e8c item 1: a stop of 3 s or less is no drain
f = g({ observe: 'end', was: 'unreadable', after_s: 2.0, pause_s: 2.0, drain: false });
check('a short stop: no events drain', f.key === null && f.text === '又读到了，接着决策（记忆保留）（只停了 2 秒，events 不清旧行）', f);
f = g({ observe: 'end', was: 'unreadable', after_s: 1.0, pause_s: 4.0, drain: true });
check('a longer stop drains (said by its drained line)', f.text === '又读到了，接着决策（记忆保留）', f);
f = g({ observe: 'unreadable', forgot: true, after_s: 6, text: '连续 6 秒读不到，清空决策树记忆和标记' });
check('forgot after 6 s', f.text.includes('清空') && !/undefined/.test(f.text), f);
// the safe-spot lines (decide/trees/spotlog.py)
f = g({ spot: 'pick', rule: 'C3_safe_spot', why: 'attacked', trigger: { hit_by: [{ id: 'm1', name: 'Defias Watchman' }], hp: 72 },
  from: [55, 0, 0], to: [40, 0, 0], walk_yd: 15, source: 'trail', anchor: { name: 'Owentank', yd_from_spot: 15, yd_now: 0 },
  nearest_fight_mob: { id: 'm1', name: 'Defias Watchman', yd: 16.1 },
  candidates: { looked: 12, ok: 8, dropped: { fight_mob: 3, here: 1 }, trail_n: 4 }, src: 9 });
check('spot pick: key event with why, where, trail point, candidates', f.key === 'spot' && f.label === '站位' && f.who === 'Owenheal'
  && f.text.includes('治疗安全点') && f.text.includes('被怪打') && f.text.includes('Defias Watchman') && f.text.includes('第 4 个点')
  && f.text.includes('(40, 0, 0)') && f.text.includes('走 15 码') && f.text.includes('离 Owentank 15 码') && f.text.includes('离在打的怪太近 3')
  && f.text.includes('候选 12 个、合格 8 个') && !/undefined/.test(f.text), f);
f = g({ spot: 'none', rule: 'C2_survive', why: 'hp 40%, Owenheal 60 yd away, out of its sight', trigger: { hit_by: [], hp: 40 }, at: [0, 15, 0],
  candidates: { looked: 1, ok: 0, dropped: { here: 1 }, near_anchor: { looked: 13, ok: 0, dropped: { idle_path: 13 }, radius_yd: 25 } },
  fallback: 'Fire Blast', anchor: 'Owenheal' });
check('spot none: reasons and fallback', f.key === 'spot' && f.cls === 'c-error' && f.text.includes('法师保命后撤') && f.text.includes('血量 40%，离 Owenheal 60 码，看不到它')
  && f.text.includes('路线经过没开打的怪 13') && f.text.includes('放火焰冲击') && !/undefined/.test(f.text), f);
f = g({ spot: 'arrived', rule: 'C4_threat', how: 'arrived', to: [13, 0, 0], after_s: 2, gap_yd: 1.2, hit_by: [{ id: 'X', name: 'Mob X' }], hp: 80,
  anchor: { name: 'Owentank', yd: 3.1, sees: true } }, 'rogue', 'Owenblade');
check('spot arrived', f.key === 'spot' && f.text.includes('盗贼靠向坦克') && f.text.includes('到位，用时 2 秒') && f.text.includes('还在打它的：Mob X')
  && f.text.includes('离 Owentank 3.1 码，看得到'), f);
f = g({ spot: 'check', rule: 'C3_safe_spot', to: [40, 0, 0], after_arrival_s: 3, hit_by: [], hp: 90, anchor: { name: 'Owentank', yd: 15, sees: true } });
check('spot check, nobody on it', f.cls === 'c-incident' && f.text.includes('到位 3 秒后复查') && f.text.includes('还在打它的：没有'), f);
f = g({ spot: 'void', rule: 'C3_safe_spot', to: [40, 0, 0], why: 'no line of sight to the main from there', at: [40, 0, 0] });
check('spot void', f.cls === 'c-error' && f.text.includes('那里看不到主力'), f);
f = g({ spot: 'pick', rule: 'C4_heal/los', why: 'Owentank 72%: no line of sight', trigger: { hit_by: [], hp: 80 }, from: [0, 0, 0],
  to: [20, 0, 0], walk_yd: 20, source: 'member', anchor: { name: 'Owentank', yd_from_spot: 15, yd_now: 18 },
  candidates: { looked: 2, ok: 1, dropped: { fight_mob: 1 }, sources: { member: 2 }, picked: { source: 'member', member: 'Owenfrost', n: null } } });
check('spot pick of a real point: where a member stands', f.text.includes('Owenfrost 现在站的位置') && f.text.includes('候选 2 个（队友站位 2）') && !/undefined/.test(f.text), f);
f = g({ spot: 'pick', rule: 'C4_heal/approach', why: 'Owentank 60%: out of range', trigger: { hit_by: [], hp: 90 }, from: [0, 0, 0],
  to: [30, 0, 0], walk_yd: 30, source: 'trail', anchor: { name: 'Owentank', yd_from_spot: 25, yd_now: 55 },
  candidates: { looked: 40, ok: 6, dropped: { far_from_target: 30, fight_mob: 4 }, sources: { own: 10, trail: 26, member: 4 },
    picked: { source: 'trail', member: 'Owentank', n: 7 } } });
check('spot pick of a real point: a member trail', f.text.includes('Owentank 走过的轨迹第 7 个点') && f.text.includes('太远 30')
  && f.text.includes('自己轨迹 10、队友轨迹 26、队友站位 4'), f);
f = g({ spot: 'pick', rule: 'C3_safe_spot', why: 'attacked', trigger: { hit_by: [], hp: 70 }, from: [55, 0, 0], to: [40, 0, 0], walk_yd: 15,
  source: 'own', candidates: { looked: 12, ok: 4, dropped: { fight_mob: 3 }, trail_n: 4 } });
check('spot pick of the own trail', f.text.includes('自己走过的轨迹第 4 个点'), f);
f = g({ spot: 'pick', rule: 'C4_heal/los', why: 'Owentank 72%: no line of sight', trigger: { hit_by: [], hp: 80 }, from: [-252.9, -486.8, 50],
  to: [-262.9, -497.3, 49.2], walk_yd: 14.6, source: 'circle', anchor: { name: 'Owentank', yd_from_spot: 13, yd_now: 18.3 },
  candidates: { looked: 13, ok: 5, dropped: { fight_mob: 8 }, radius_yd: 13 } });
check('spot pick of a sight walk', f.text.includes('治疗看不到要加血的人') && f.text.includes('Owentank周围 13 码的圈上') && !/undefined/.test(f.text), f);
f = g({ spot: 'away', rule: 'C4_heal/los', to: [-261.6, -496.1, 49.2], at: [-280.4, -492, 49.9], gap_yd: 19.2, closest_yd: 10.8, after_s: 3,
  hit_by: [], hp: 80, anchor: { name: 'Owentank', yd: 10, sees: true } });
check('spot away: a warning', f.key === 'spot' && f.cls === 'c-error' && f.text.includes('越走离点越远') && f.text.includes('19.2 码') && !/undefined/.test(f.text), f);
f = g({ spot: 'pick', rule: 'C4_step_in', why: 'nuke Defias Pirate: out of range', trigger: { hit_by: [], hp: 90 }, from: [0, 0, 0], to: [10, 0, 0],
  walk_yd: 10, source: 'circle', target: { id: 'm9', name: 'Defias Pirate', yd_from_spot: 28 }, candidates: { looked: 13, ok: 13, dropped: {}, radius_yd: 28 } }, 'frost', 'Owenfrost');
check('spot pick for a mob target', f.text.includes('法师走近到射程内') && f.text.includes('离目标 Defias Pirate 28 码') && f.text.includes('Defias Pirate周围 28 码'), f);
f = g({ spot: 'end', rule: 'C4_heal/los', to: [-261.6, -496.1, 49.2], after_s: 2, arrived: false, why: 'walking elsewhere', at: [-258, -486, 50], gap_yd: 10.8 });
check('spot end: walking elsewhere', f.text.includes('改走别处了') && f.text.includes('离点 10.8 码') && !/undefined/.test(f.text), f);
f = g({ spot: 'resume', rule: 'C3_safe_spot', to: [40, 0, 0], at: [50, 0, 0], gap_yd: 10 });
check('spot resume', f.text.includes('接着走向之前选的点') && f.text.includes('还差 10 码'), f);
f = g({ spot: 'log_error', where: 'track', error: 'KeyError: pos' });
check('spot log error', f.cls === 'c-error' && f.text.includes('不影响决策'), f);
f = g({ spot: 'pick', rule: 'C2_danger/los', why: 'danger Owentank 15% (3 s: 5%): no line of sight', trigger: { hit_by: [], hp: 90 }, from: [0, 0, 0],
  to: [5, 5, 0], walk_yd: 7, source: 'member', candidates: { looked: 1, ok: 1, dropped: {}, sources: { member: 1 }, picked: { source: 'member', member: 'Owenlight', n: null } }, dry_run: true });
check('spot why translated, dry run marked', f.text.startsWith('【演练】') && f.text.includes('Owentank 濒危 15%（3 秒后约 5%），看不到他'), f);
f = g({ spot: 'pick', rule: 'C4_heal/approach', why: 'Owenblade 60%: out of range', trigger: { hit_by: [], hp: 90 }, from: [0, 0, 0], to: [20, 0, 0],
  walk_yd: 20, source: 'trail', candidates: { looked: 5, ok: 1, dropped: {}, picked: { source: 'trail', member: 'Owenblade', n: 3 } } });
check('spot why: heal out of range', f.text.includes('Owenblade 60% 要加血，离得太远'), f);
f = g({ spot: 'none', rule: 'C4_heal/approach', why: 'Owenfrost 55%: out of range', trigger: { hit_by: [], hp: 100 }, at: [0, 0, 0],
  candidates: { looked: 15, ok: 0, dropped: { near_target: 2, other_level: 3 } }, fallback: 'no walk', anchor: 'Owenfrost' });
check('spot none of a walk: fallback and new reasons translated', f.text.includes('改为：不走') && f.text.includes('没有合格的真实点位')
  && f.text.includes('离目标太近') && f.text.includes('不在同一层') && !/no walk/.test(f.text), f);
f = g({ spot: 'end', rule: 'C3_safe_spot', to: [1, 2, 3], after_s: 2, arrived: false, why: 'map changed', at: [-14.6, -385.5, 62.5] });
check('spot end on a map change', f.text.includes('换了地图'), f);
f = g({ spot: 'end', rule: 'C3_walk_off', to: [1, 2, 3], after_s: 4, arrived: false, why: 'fight over' }, 'frost', 'Owenfrost');
check('spot end', f.text.includes('法师冰环后撤') && f.text.includes('没到位'), f);
// the walk-off spot must see the main or its target (Supervisor 2026-12-08: "退开点必须能看见主力或目标，看不见就少退")
f = g({ spot: 'void', rule: 'C3_walk_off', to: [-224.6, 2121.3, 80.4], why: 'no line of sight to the main or its target from there', at: [-224.6, 2121.2, 81] }, 'frost', 'Owenfrost');
check('walk-off spot voided without sight', f.cls === 'c-error' && f.text.includes('法师冰环后撤') && f.text.includes('那里看不到主力，也看不到目标') && !/undefined/.test(f.text), f);
f = g({ spot: 'pick', rule: 'C3_walk_off', why: 'walk off less: no sight from there', trigger: { hit_by: [], hp: 91 }, from: [-224.6, 2121.2, 81], to: [-212, 2118, 80.9],
  walk_yd: 13, source: 'own', anchor: { name: 'Owenheal', yd_from_spot: 11.6, yd_now: 24.6 },
  candidates: { looked: 26, ok: 3, dropped: { not_less: 15, fight_mob: 4, anchor_out: 2, void: 2 }, sources: { own: 5, trail: 21 }, picked: { source: 'own', member: 'Owenfrost', n: 3 }, sight_hint: 1 } }, 'frost', 'Owenfrost');
check('walk off less: why, new drop reasons and the sight hint translated', f.text.includes('那里看不到主力和目标，少退一点') && f.text.includes('没比作废的点（或现在站的地方，取近的）近 5 码')
  && f.text.includes('离锚点超过 30 码') && f.text.includes('合格的里 1 个靠近看得到主力或目标的地方') && !/undefined|not_less|anchor_out/.test(f.text), f);
f = g({ spot: 'none', rule: 'C3_walk_off', why: 'walk off less: no sight from there', trigger: { hit_by: [{ id: 'X', name: 'Bleak Worg' }], hp: 80 }, at: [-224.6, 2121.2, 81],
  candidates: { looked: 20, ok: 0, dropped: { anchor_near: 3, past_nova: 2, not_less: 15 }, sources: { own: 4, trail: 16 }, sight_hint: 0 }, fallback: 'fight on from here', anchor: 'Owenheal' }, 'frost', 'Owenfrost');
check('walk off less, no point: reasons and fallback', f.cls === 'c-error' && f.text.includes('离锚点不到 8 码') && f.text.includes('在放冰霜新星的地方另一边')
  && f.text.includes('改为：原地继续打') && f.text.includes('合格的里 0 个') && !/undefined|anchor_near|past_nova/.test(f.text), f);
f = g({ spot: 'void', rule: 'C3_walk_off', to: [-15, 0, 0], why: 'casts refused for sight there', at: [-15, 0, 0] }, 'frost', 'Owenfrost');
check('walk-off spot voided: casts refused for sight', f.text.includes('在那里施法被视线挡住') && !/casts refused/.test(f.text), f);
f = g({ spot: 'void', rule: 'C3_walk_off', to: [-15, 0, 0], why: 'not reached in 12 s, no sight to the main or its target', at: [-25, -10, 0] }, 'frost', 'Owenfrost');
check('walk-off spot voided: not reached, blind', f.text.includes('12 秒没走到，停下的地方也看不到主力和目标') && !/not reached/.test(f.text), f);
// the walk-off follow-up review (2026-12-08): the watch's own reason, the walk clear of the fight, no anchor, a travel hold
f = g({ spot: 'void', rule: 'C3_walk_off', to: [-15, 0, 0], why: 'no sight to the main or its target there for 2 rounds', at: [-15, 0, 0] }, 'frost', 'Owenfrost');
check('walk-off spot voided in the watch: two blind looks', f.text.includes('到位后复查：那里连续 2 轮看不到主力，也看不到要打的怪') && !/no sight|rounds/.test(f.text), f);
f = g({ spot: 'pick', rule: 'C3_walk_off', why: 'walk off less: no sight from there', trigger: { hit_by: [], hp: 91 }, from: [-25, 0, 0], to: [-20, 0, 0],
  walk_yd: 5, source: 'trail', anchor: { name: 'Owenheal', yd_from_spot: 20 }, candidates: { looked: 9, ok: 2, dropped: { path_fight: 1, not_less: 4 }, sight_hint: 0 } }, 'frost', 'Owenfrost');
check('walk off less: the walk through the fight dropped', f.text.includes('直线走过去离在打的怪不到 12 码（要穿过战斗）') && !/path_fight/.test(f.text), f);
f = g({ spot: 'none', rule: 'C3_walk_off', why: 'walk off less: no anchor', trigger: { hit_by: [], hp: 70 }, at: [-15, 0, 0], fallback: 'fight on from here' }, 'frost', 'Owenfrost');
check('walk off less without an anchor: no empty candidates part', f.text.includes('没有锚点') && f.text.includes('改为：原地继续打') && !/；；|候选|undefined/.test(f.text), f);
f = g({ spot: 'end', rule: 'C3_walk_off', to: [-15, 0, 0], after_s: 1, arrived: false, why: 'travel hold', at: [-3, 4, 0], gap_yd: 12.6 }, 'frost', 'Owenfrost');
check('walk-off spot ended by a travel hold', f.text.includes('赶路不还手接手了') && f.text.includes('离点 12.6 码') && !/travel hold/.test(f.text), f);
// a teammate's trail point counts only when that trail joins the walker's way (Supervisor msg_3430340156c4 C, Gnomeregan
// 2026-12-11 07:04: the walk-off picked the lower path beside the ramp); the path_plan fallback behind spot_path_check
f = g({ spot: 'none', rule: 'C3_walk_off', why: 'after Frost Nova', trigger: { hit_by: [{ id: 'X', name: 'Dark Iron Agent' }], hp: 60 }, at: [-718.6, 537.3, -286.1],
  candidates: { looked: 472, ok: 0, dropped: { anchor_range: 462, other_level: 5, fight_mob: 3, detour: 2 }, sources: { own: 98, trail: 374 }, sight_hint: 0 }, fallback: 'stay', anchor: 'Owenheal' }, 'frost', 'Owenfrost');
check('walk-off, the lower path a detour: reason translated', f.text.includes('要绕路（沿走过的路走过去比直线远太多） 2') && f.text.includes('改为：原地不动')
  && !/detour|undefined/.test(f.text), f);
f = g({ spot: 'none', rule: 'C3_safe_spot', why: 'attacked', trigger: { hit_by: [{ id: 'X', name: 'X' }], hp: 70 }, at: [0, 0, 0],
  candidates: { looked: 5, ok: 0, dropped: { fight_mob: 4, not_joined: 1 }, sources: { own: 1, trail: 4 } }, fallback: 'heal where it stands', anchor: 'Owentank' });
check('safe spot, a trail that does not join: reason translated', f.text.includes('队友这条轨迹和自己走过的路接不上（没有交汇点） 1') && !/not_joined|undefined/.test(f.text), f);
f = g({ spot: 'pick', rule: 'C3_walk_off', why: 'after Frost Nova', trigger: { hit_by: [], hp: 80 }, from: [-718.6, 537.3, -286.1], to: [-678, 542, -286.3],
  walk_yd: 40.9, source: 'trail', anchor: { name: 'Owenheal', yd_from_spot: 25 },
  candidates: { looked: 472, ok: 1, dropped: { anchor_range: 462, other_level: 5, fight_mob: 3, detour: 1 }, sources: { own: 98, trail: 374 },
    path_check: { to: [-678, 542, -286.3], asked: true, status: 'complete', total_yd: 45, limit_yd: 61.3, ok: true, cached: false },
    picked: { source: 'trail', member: 'Owenlight', n: 8 } } }, 'frost', 'Owenfrost');
check('walk-off taken back by path_plan: the check and its route length shown', f.text.includes('寻路核对 (-678, 542, -286)：complete，45 码（上限 61.3 码），采用')
  && f.text.includes('Owenlight 走过的轨迹第 8 个点（寻路 45 码）') && !/沿走过的路约|undefined|path_check|way_yd/.test(f.text), f);
// a line that also has the walked lines' estimate (review-spot-trail-cd-20261211 item 7: 90.6 yd beside path_plan's 45): path_plan's length only
f = g({ spot: 'pick', rule: 'C3_walk_off', why: 'after Frost Nova', trigger: { hit_by: [], hp: 80 }, from: [-718.6, 537.3, -286.1], to: [-678, 542, -286.3],
  walk_yd: 40.9, source: 'trail', anchor: { name: 'Owenheal', yd_from_spot: 25 },
  candidates: { looked: 472, ok: 1, dropped: { detour: 1 }, path_check: { to: [-678, 542, -286.3], asked: true, status: 'complete', total_yd: 45, limit_yd: 61.3, ok: true, cached: false },
    picked: { source: 'trail', member: 'Owenlight', n: 8, way_yd: 90.6 } } }, 'frost', 'Owenfrost');
check('path_plan took it back: no trail estimate beside its length', f.text.includes('Owenlight 走过的轨迹第 8 个点（寻路 45 码）') && !f.text.includes('90.6'), f);
f = g({ spot: 'pick', rule: 'C3_safe_spot', why: 'attacked', trigger: { hit_by: [{ id: 'X', name: 'X' }], hp: 70 }, from: [0, 0, 0], to: [20, 0, 0],
  walk_yd: 20, source: 'trail', anchor: { name: 'Owentank', yd_from_spot: 0 },
  candidates: { looked: 2, ok: 1, dropped: {}, sources: { trail: 2 }, picked: { source: 'trail', member: 'Owentank', n: 1, way_yd: 21.2 } } });
check('a retreat to a joined trail: the walked lines estimate shown', f.text.includes('Owentank 走过的轨迹第 1 个点（沿走过的路约 21.2 码）') && !/寻路|undefined/.test(f.text), f);
f = g({ spot: 'none', rule: 'C2_survive', why: 'hp 30%, Owenheal 40 yd away', trigger: { hit_by: [], hp: 30 }, at: [0, 0, 0],
  candidates: { looked: 3, ok: 0, dropped: { not_joined: 3 }, path_check: { to: [20, 0, 0], asked: false } }, fallback: 'fight on from here', anchor: 'Owenheal' }, 'frost', 'Owenfrost');
check('path_plan not asked this round', f.text.includes('寻路核对 (20, 0, 0)：这轮没问') && !/undefined/.test(f.text), f);
f = g({ spot: 'none', rule: 'C3_safe_spot', why: 'attacked', trigger: { hit_by: [], hp: 70 }, at: [0, 0, 0],
  candidates: { looked: 3, ok: 0, dropped: { not_joined: 3 }, path_check: { to: [20, 0, 0], asked: true, status: null, total_yd: null, limit_yd: 30, ok: false, cached: false, error: 'transport: TimeoutError' } },
  fallback: 'heal where it stands', anchor: 'Owentank' });
check('path_plan failed', f.text.includes('出错（transport: TimeoutError）') && f.text.includes('不采用') && !/undefined/.test(f.text), f);
f = g({ action: { do: 'move', pos: [-212, 2118, 80.9], why: 'walk off less: no sight from there (own)' }, by: 'Owenfrost/C_fight/C3_walk_off_sight', result: { ok: true, tool: 'move_to', ms: 50 } }, 'frost', 'Owenfrost');
check('walk off less node translated', f.text.includes('冰环后撤点看不到就少退') && !/C3_walk_off_sight/.test(f.parts.map((p) => p.s).join('|')), f);
f = g({ observe: 'transport' });
check('aboard a transport: watch only, not a key event', f.key === null && f.text.includes('电梯') && f.text.includes('只观察'), f);
// the sightings cache lines of the collector (collector/sightings.py)
f = g({ started: true, poll_s: 1, status_s: 1, range_yd: 100, members: ['a', 'b'], status_fields: ['life'], sightings: 'http://127.0.0.1:8771/', parent_pid: 1 }, 'collector', null);
check('collector start names the sightings page', f.text.includes('视野缓存 http://127.0.0.1:8771/'), f);
f = g({ summary: { seconds: 60, rounds: 60, calls_per_s: 11, look: 300, status: 300, wide_look: 60, sightings: 120, round_ms_avg: 150, round_ms_max: 170 } }, 'collector', null);
check('collector summary counts the wide looks', f.text.includes('宽视野 look 60') && !/undefined/.test(f.text), f);
f = g({ sightings_error: 'RuntimeError: x', count: 1, at: ['sightings.py:1 add_round'] }, 'collector', null);
check('sightings error', f.key === 'error' && f.text.includes('不影响采集'), f);
f = g({ sightings_http_error: 'OSError: [WinError 10048]', port: 8771 }, 'collector', null);
check('sightings page port taken', f.key === 'error' && f.text.includes('端口 8771') && f.text.includes('采集照常'), f);
// the healer's sight follow (2026-12-05: out of sight it follows the person instead of walking to a point)
f = g({ spot: 'follow', rule: 'C4_heal/los', target: 'Owentank', why: 'Owentank 82%: no line of sight', at: [-4856, -3917, 305], yd: 23.8, trigger: { hit_by: [], hp: 90 } });
check('sight follow line', f.key === 'spot' && f.cls === 'c-incident' && f.text.startsWith('治疗看不到要加血的人：Owentank 82% 要加血，看不到他') && f.text.includes('跟随 Owentank（相距 23.8 码）') && !/undefined/.test(f.text), f);
f = g({ spot: 'follow_end', rule: 'C2_danger/los', target: 'Owentank', why: 'sees him', after_s: 2, yd: 15.2, sees: true, at: [1, 2, 3], hp: 90 });
check('sight follow end: sees him', f.cls === 'c-incident' && f.text.includes('看到他了，停下加血') && f.text.includes('跟了 2 秒') && f.text.includes('看得到他'), f);
f = g({ spot: 'follow_end', rule: 'C4_heal/los', target: 'Owentank', why: 'timeout', after_s: 10, yd: 18, sees: false, at: [1, 2, 3], hp: 90 });
check('sight follow end: timeout is a warning', f.cls === 'c-error' && f.text.includes('放弃'), f);
f = g({ spot: 'follow_end', rule: 'C4_heal/los', target: 'Owenfrost', why: 'switch to Owentank', after_s: 3, yd: null, sees: null, at: [1, 2, 3], hp: 80 });
check('sight follow end: switch', f.text.includes('改去跟 Owentank') && !/undefined|null/.test(f.text), f);
f = g({ spot: 'none', rule: 'C4_heal/los', why: 'Owentank 70%: no line of sight', trigger: { hit_by: [], hp: 90 }, at: [0, 0, 0], candidates: null, fallback: 'the next one', follow: 'refused or timed out lately', anchor: 'Owentank' });
check('sight follow not again yet', f.text.includes('暂不再跟') && f.text.includes('看下一个人') && !/undefined/.test(f.text), f);
f = g({ hold: 'Owenheal/C_fight/C1_sight_follow' });
check('sight follow node translated', f.text.includes('跟过去看到人'), f);
// since 2026-12-10 the sight follow walks to where he stands, re-sent as he moves (how "walk", Supervisor msg_e36503f2ceac A)
f = g({ spot: 'follow', rule: 'C4_heal/los', target: 'Owentank', why: 'Owentank 58%: no line of sight', at: [-347.3, 1762.8, 138.4], yd: 31.0, trigger: { hit_by: [], hp: 100 }, how: 'walk', to: [-339.5, 1732.9, 140.1] });
check('sight walk line', f.key === 'spot' && f.cls === 'c-incident' && f.text.startsWith('治疗看不到要加血的人：Owentank 58% 要加血，看不到他')
  && f.text.includes('走到 Owentank 站的位置 (-339, 1733, 140)（相距 31 码）') && f.text.includes('不用服务器跟随') && !f.text.includes('服务器带过去') && !/undefined/.test(f.text), f);
f = g({ spot: 'follow_end', rule: 'C4_heal/los', target: 'Owentank', why: 'close', after_s: 6, yd: 4.2, sees: false, at: [1, 2, 3], hp: 100, how: 'walk' });
check('sight walk end: close', f.cls === 'c-incident' && f.text.includes('不再走向 Owentank：已经到他身边 5 码内') && f.text.includes('走了 6 秒') && !f.text.includes('停止跟随'), f);
f = g({ spot: 'follow_end', rule: 'C2_danger/los', target: 'Owenblade', why: 'refused', after_s: 1, yd: 6.6, sees: false, at: [1, 2, 3], hp: 100, how: 'walk' });
check('sight walk end: refused is a warning', f.cls === 'c-error' && f.text.includes('服务器拒绝走过去') && !f.text.includes('拒绝跟随'), f);
f = g({ spot: 'follow_end', rule: 'C4_heal/los', target: 'Owentank', why: 'timeout', after_s: 10, yd: 27.4, sees: false, at: [1, 2, 3], hp: 100, how: 'walk' });
check('sight walk end: timeout', f.cls === 'c-error' && f.text.includes('走了 10 秒还看不到'), f);
f = g({ spot: 'follow_end', rule: 'C4_heal/los', target: 'Owenfrost', why: 'switch to Owentank', after_s: 3, yd: null, sees: null, at: [1, 2, 3], hp: 80, how: 'walk' });
check('sight walk end: switch', f.text.includes('改去找 Owentank') && !/undefined|null/.test(f.text), f);
// review-small2-followup-20261210 item 1: the walk got to its point while he went on (Supervisor msg_19a5fe3bbf60)
f = g({ spot: 'follow_end', rule: 'C4_heal/los', target: 'Owentank', why: 'arrived', after_s: 1, yd: 5.5, sees: false, at: [18.2, 3.8, 0], hp: 15, how: 'walk' });
check('sight walk end: arrived', f.cls === 'c-incident' && f.text.includes('不再走向 Owentank：走到了他刚才站的点') && f.text.includes('相距 5.5 码') && !/undefined|null/.test(f.text), f);
// Supervisor msg_7336a6783da6 (2), review-small2-followup2-20261210: walks to him one after another, 20 s without seeing him
f = g({ spot: 'follow_end', rule: 'C4_heal/los', target: 'Owentank', why: 'gave up', after_s: 2, yd: 21.3, sees: false, at: [20, 95, 0], hp: 100, how: 'walk', chase_s: 20 });
check('sight walk end: gave up', f.cls === 'c-error' && f.text.includes('不再走向 Owentank：一次接一次走向他，连续 20 秒都没看到他，放弃，8 秒内不再去找他')
  && f.text.includes('走了 2 秒，这一串共 20 秒，相距 21.3 码') && !/undefined|null/.test(f.text), f);
f = g({ spot: 'follow_end', rule: 'C4_heal/los', target: 'Owentank', why: 'arrived', after_s: 9, yd: 6.1, sees: false, at: [20, 45, 0], hp: 100, how: 'walk' });
check('sight walk end: no chase length but on giving up', !f.text.includes('这一串'), f);
// a follow believed on that does not move it while the main walks off: follow again at once (Supervisor msg_e36503f2ceac B)
f = g({ action: { do: 'follow', target: '2136', why: 'Owentank 4 yd: walked 2.2 yd, it 0.0 yd in 2 s (the follow does not move it)' },
  by: 'Owenheal/B_out_of_combat/follow_stalled', result: { ok: true, tool: 'follow', ms: 30 } });
check('stalled follow node translated', f.label === '跟随没带动：马上重发' && f.text.includes('跟随 #2136') && f.text.includes('脱战 › 跟随没带动') && !/undefined/.test(f.text), f);
f = g({ hold: 'Owenfrost/B_out_of_combat/follow_stalled' }, 'frost', 'Owenfrost');
check('stalled follow hold translated', f.text.includes('跟随没带动：马上重发'), f);
// the mana potion (decide/trees/healer.py C2_mana_potion, executor use_item)
f = g({ action: { do: 'use_item', item: 'Mana Potion', fallback: [{ item: 'Lesser Mana Potion' }], why: 'mana 25% (250/1000): Mana Potion' }, by: 'Owenheal/C_fight/C2_mana_potion',
  result: { ok: true, tool: 'use_item', item: 'Lesser Mana Potion', tried: [{ item: 'Mana Potion', ok: false, why: 'other', error: "use_item: ERR you don't have that item" }, { item: 'Lesser Mana Potion', ok: true }] } });
check('mana potion: item and fallback, tried items', f.text.includes('使用 Mana Potion（备选 Lesser Mana Potion）') && f.text.includes('Lesser Mana Potion✓') && f.text.includes('法力药水') && !/undefined/.test(f.text), f);
f = g({ action: { do: 'use_item', item: 'Mana Potion', why: 'mana 25% (250/1000): Mana Potion' }, by: 'Owenheal/C_fight/C2_mana_potion',
  result: { ok: false, tool: 'use_item', error: 'no item was used', tried: [{ item: 'Mana Potion', ok: false, why: 'absent', retry_in_s: 600, error: "use_item: you don't have that item in your bags" }] } });
check('mana potion not in the bags (2026-12-08): shown as such', f.text.includes('Mana Potion(包里没有)') && !/undefined/.test(f.text), f);
// the trail drops an out-and-back (common/trail.py, user 2026-12-06 "往返跑的不能计入")
f = g({ trail_cut: 'Owenheal', map: 0, dropped: 2, back_to: [0.4, 1.6, 2], at: [5, 0, 0], left: 7 }, 'common', null);
check('trail cut', f.label === '来路' && f.type === 'sys' && f.who === 'Owenheal' && f.text === 'Owenheal 走了回头路：来路去掉 2 个点，回到 (0, 2, 2)，还剩 7 个点', f);

// the whole party retreats (common/retreat.py, user 2026-12-06 "整个team大撤退"): module 2's lines and the guards' legs
f = g({ retreat: 'start', why: 'threat 6 >= 6.0', main: 'Owentank', map: 0, score: 6, line: 6, strength: 5, full: 5, here: ['Owentank'],
  mobs: [{ id: 'a', name: 'Murloc', rank: 'normal', level: 24, w: 1, how: 'coming', yd: 30, closing_yd_s: 5 }, { id: 'b', name: 'Brute', rank: 'elite', level: 24, w: 3, how: 'fighting', yd: 2 }], routes: { Owentank: 8 } }, 'common', null);
check('retreat start', f.key === 'retreat' && f.label === '大撤退' && f.cls === 'c-incident' && f.who === 'Owentank'
  && f.text === '大撤退：威胁 6，门槛 6（队伍实力 5/5），2 只怪：Murloc（追来）×1、Brute×3', f);
f = g({ retreat: 'skip', why: 'mobs on the way back: Murloc', main: 'Owentank', score: 7, line: 6, strength: 5, mobs: [] }, 'common', null);
check('retreat skip', f.text === '威胁 7 到了门槛 6，但不撤：来路上有怪过来：Murloc', f);
f = g({ retreat: 'end', how: 'no more points', after_s: 12, score: 4, main_moved_yd: 80, hp: {}, dead: ['Owenblade'] }, 'common', null);
check('retreat end', f.key === 'retreat' && f.text === '大撤退结束：来路的点用完了，原地开打（12 秒，主力退了 80 码，倒下：Owenblade）', f);
// retreat assess far below the line, no retreat: quiet, hidden in the full log while no search runs (msg_ba445030eadb)
{
  const a = (ratio, retreated = false) => g({ retreat: 'assess', peak: ratio * 6, line: 6, ratio, retreated, strength: 5, here: [], mobs: [] }, 'common', null);
  const q = a(0.05);
  check('assess 0.05, no retreat: quiet and hidden', q.quiet === true && R.allVisible({ ...q, daemon: 'common' }) === false, q);
  check('assess 0.5: shown', !a(0.5).quiet && R.allVisible({ ...a(0.5), daemon: 'common' }) === true);
  check('assess below 0.5 that retreated: shown', !a(0.3, true).quiet);
  check('assess without a ratio: shown', !g({ retreat: 'assess', peak: 1, line: 6, retreated: false }, 'common', null).quiet);
  check('other retreat lines: never quiet', !g({ retreat: 'tick', after_s: 3, score: 1 }, 'common', null).quiet);
}
f = g({ retreat: 'assess', peak: 5, line: 6, ratio: 0.83, retreated: false, strength: 5, here: [], mobs: [], episode_s: 20 }, 'common', null);
check('retreat assess is no key event', f.key === null && f.type === 'sys' && f.text === '这一波威胁最高 5，门槛 6（0.83 倍），没撤', f);
// never abandon the chased (common/retreat.py, commander msg_53472a2633aa): key events 大撤退
f = g({ retreat: 'end', how: 'chased_normal', after_s: 9, score: 9.8, main_moved_yd: 30, hp: {}, dead: [], member: 'Owenheal', chase_s: 8,
  mobs: [{ id: 'x', name: 'Glassweb Spider', for_s: 8, yd: 3 }], winnable_why: '2 normal', hp_loss_per_s: 3.5 }, 'common', null);
check('retreat end chased_normal', f.key === 'retreat' && f.text === '大撤退结束：能打（2 normal）：Glassweb Spider（3 码） 追着 Owenheal 打了 8 秒、他在掉血，回头开打（9 秒，主力退了 30 码）', f);
f = g({ retreat: 'end', how: 'held', after_s: 2, score: 9.8, main_moved_yd: 5, hp: {}, dead: [], member: 'Owenheal', held: 'root', aura: 'Web',
  held_s: 0, hp_pct: 88, winnable: true, why: 'winnable' }, 'common', null);
check('retreat end held', f.key === 'retreat' && f.text.startsWith('大撤退结束：Owenheal 被 Web 定住挨打 0 秒（血 88%），能打：回头开打，不丢下他'), f);
f = g({ retreat: 'end', how: 'held', after_s: 16, member: 'Owenheal', held: 'root', aura: 'Web', held_s: 15, hp_pct: 60, winnable: false, why: 'held too long', hp: {}, dead: [] }, 'common', null);
check('retreat end held too long', /被定住太久（不算能打）：回头开打/.test(f.text), f);
f = g({ retreat: 'hold_for', after_s: 3, member: 'Owenheal', held: 'root', aura: 'Web', hp_pct: 70, winnable: false, winnable_why: 'Mob x elite', yd: 30 }, 'common', null);
check('retreat hold_for', f.key === 'retreat' && f.cls === 'c-incident' && f.text.startsWith('Owenheal 被 Web 定住挨打（血 70%，不算能打：Mob x elite）：其余的人在他 30 码内等'), f);
f = g({ retreat: 'hold_for_end', member: 'Owenheal', why: 'free or not hit' }, 'common', null);
check('retreat hold_for_end', f.key === 'retreat' && f.text === '不再等 Owenheal（他能走了或不再挨打），接着撤', f);
f = g({ retreat: 'hold_back', member: 'Owenheal', yd: 50, to: [64, 0, 0] }, 'heal', 'Owenblade');
check('retreat hold_back', f.key === 'retreat' && f.text.startsWith('离 Owenheal 50 码，走回到他附近'), f);
f = g({ retreat: 'tick', main: 'Owentank', after_s: 5, score: 6, chasers: 2, coming: 3, main_left: 4, hp: {} }, 'common', null);
check('retreat tick', f.type === 'sys' && f.text === '撤退中 5 秒：威胁 6，在打 2 只、追来 3 只，主力还剩 4 个点', f);
f = g({ retreat: 'leg', leg: 2, legs: 8, from: [1, 2, 3], to: [4, 5, 6], yd: 10.5, hp: 80, hit_by: 1, after_s: 2 }, 'rogue', 'Owenblade');
check('retreat leg', f.who === 'Owenblade' && f.key === null && f.text === '往回走第 2/8 个点：10.5 码（血量 80%，1 只怪在打它）', f);
f = g({ retreat: 'done', legs: 8, after_s: 14, at: [1, 2, 3], hp: 70, hit_by: 0 }, 'rogue', 'Owenblade');
check('retreat done', f.key === 'retreat' && f.text === '来路走完了（8 个点，14 秒），原地等', f);
f = g({ retreat: 'stuck_to', leg: 2, legs: 33, to: [1, 2, 3], member: 'Owenheal', member_yd: 102.4, at: [4, 5, 6], hp: 7, hit_by: 5,
  debuffs: ['Frost Nova', 'Dazed'], steps: [0.4, 0.2], leg_s: 7.1, moved_yd: 9.9 }, 'tank', 'Owentank');
check('retreat stuck_to', f.who === 'Owentank' && f.cls === 'c-incident'
  && f.text === '第 2/33 个点走不过去（7.1 秒走了 9.9 码，身上：Frost Nova、Dazed，血量 7%，5 只怪在打它），改朝 Owenheal 走（102.4 码）', f);
f = g({ retreat: 'stuck_skip', leg: 2, legs: 8, to: [1, 2, 3], at: [4, 5, 6], hp: 60, hit_by: 1, debuffs: [], steps: [0.1, 0.0],
  not_to: { member: 'Owenheal', why: 'dead' } }, 'tank', 'Owentank');
check('retreat stuck_skip not_to', f.text === '第 2/8 个点走不过去（血量 60%，1 只怪在打它），跳过（不朝 Owenheal 走：它死了）', f);
f = g({ retreat: 'stuck_to_arrived', member: 'Owenheal', after_s: 9.5, hp: 40, hit_by: 2 }, 'tank', 'Owentank');
check('retreat stuck_to_arrived', f.text === '走到 Owenheal 身边了（撤退第 9.5 秒，血量 40%，2 只怪在打它），原地等', f);
f = g({ retreat: 'stuck_to_end', member: 'Owenheal', why: 'flying', at: [4, 5, 6], hp: 50, hit_by: 0 }, 'tank', 'Owentank');
check('retreat stuck_to_end', f.text === '不再朝 Owenheal 走（它在飞行），回到自己的来路', f);
f = g({ retreat: 'frost_nova', mobs: ['A', 'B'], hp: 60 }, 'frost', 'Owenfrost');
check('retreat frost nova', f.key === 'retreat' && f.text === '撤退前先放冰霜新星：A、B', f);
f = g({ action: { do: 'move', pos: [1, 2, 3], why: 'retreat 2/8' }, by: 'Owentank/R_retreat/walk', result: { ok: true } }, 'tank', 'Owentank');
check('a retreat move is no key event', f.key === null && f.text.includes('大撤退 › 往回走'), f);
f = g({ action: { do: 'stop_attack', why: 'retreat: threat 6 >= 6.0' }, by: 'Owentank/R_retreat/stop_attack', result: { ok: true } }, 'tank', 'Owentank');
check('a retreat stop_attack is a key event', f.key === 'retreat', f);
// held in place in a retreat (decide/trees/shared.py retreat_group rooted, Supervisor 2026-12-08 msg_1f58903c6869)
f = g({ retreat: 'rooted', kind: 'root', aura: 'Frost Nova', leg: 3, legs: 12, hp: 64, hit_by: 2 }, 'tank', 'Owentank');
check('retreat rooted', f.key === 'retreat' && f.cls === 'c-incident' && f.who === 'Owentank'
  && f.text === '被定身（Frost Nova）：第 3/12 个点不跳、不换路，原地打身边的怪或治疗（血量 64%，2 只怪在打它）', f);
f = g({ retreat: 'rooted', kind: 'root', aura: 'Frost Nova', leg: 3, legs: 12, to: 'Owenheal', hp: 64, hit_by: 2 }, 'tank', 'Owentank');
check('retreat rooted on the way to Owenheal', f.text === '被定身（Frost Nova）：朝 Owenheal 走的路不跳、不换路，原地打身边的怪或治疗（血量 64%，2 只怪在打它）', f);
f = g({ retreat: 'rooted', kind: 'stun', aura: 'War Stomp', leg: 1, legs: 5, hp: 80, hit_by: 0 }, 'heal', 'Owenheal');
check('retreat stunned', f.key === 'retreat' && f.text === '被昏迷（War Stomp）：第 1/5 个点不跳、不换路，原地不动（血量 80%，0 只怪在打它）', f);
f = g({ retreat: 'rooted_end', aura: 'Frost Nova', after_s: 7.9, why: 'free' }, 'tank', 'Owentank');
check('retreat rooted_end', f.key === 'retreat' && f.cls === 'c-event' && f.text === 'Frost Nova 结束（7.9 秒），接着往回走', f);
f = g({ retreat: 'rooted_end', aura: 'Frost Nova', after_s: 6.0, why: 'retreat_over' }, 'tank', 'Owentank');
check('retreat rooted_end: the retreat over', f.key === 'retreat' && f.text === '撤退在 Frost Nova 结束前就停了（定住 6 秒）', f);
f = g({ hold: 'Owenblade/R_retreat/rooted/unread' }, 'rogue', 'Owenblade');
check('rooted unread hold node', f.text.includes('大撤退 › 被定身 › 读不到状态，等定身时间到'), f);
f = g({ action: { do: 'attack', target: 'm1', why: 'rooted (Frost Nova): hit back Mob 2.0 yd' }, by: 'Owentank/R_retreat/rooted/hit_back', result: { ok: true } }, 'tank', 'Owentank');
check('a rooted hit back: node names, a retreat key event', f.label === '原地反击' && f.text.includes('大撤退 › 被定身 › 原地反击') && f.key === 'retreat'
  && !/R_retreat|hit_back/.test(JSON.stringify(f.parts || [])), f);
f = g({ hold: 'Owenblade/R_retreat/rooted/stunned' }, 'rogue', 'Owenblade');
check('rooted stunned hold node', f.type === 'hold' && f.text.includes('大撤退 › 被定身 › 昏迷中不动'), f);
f = g({ hold: 'Owenlight/R_retreat/rooted/hold' }, 'paladin', 'Owenlight');
check('rooted hold node', f.text.includes('大撤退 › 被定身 › 保持'), f);
f = g({ action: { do: 'cast', spell: 2137, target: 'm1', why: 'rooted (Frost Nova): hit back Mob 15 yd' }, by: 'Owenfrost/R_retreat/rooted/nuke', result: { ok: true } }, 'frost', 'Owenfrost');
check('a rooted nuke: node names', f.label === '原地输出' && f.text.includes('大撤退 › 被定身 › 原地输出') && f.key === 'retreat', f);
f = g({ action: { do: 'cast', spell: 2054, target: '2135', why: 'Owenlight 50%' }, by: 'Owenheal/R_retreat/rooted/C4_heal', result: { ok: true } }, 'heal', 'Owenheal');
check('a rooted heal: node names', f.label === '常规治疗' && f.text.includes('大撤退 › 被定身 › 常规治疗'), f);
f = g({ action: { do: 'cast', spell: 600, target: '2135', why: 'danger Owenlight 15% (3 s: 15%)' }, by: 'Owenheal/R_retreat/rooted/C2_danger', result: { ok: true } }, 'heal', 'Owenheal');
check('a rooted danger heal is a danger key event', f.key === 'danger' && f.text.includes('被定身 › 极速治疗'), f);
// 撤退 a (common/retreat.py "chased", Supervisor msg_55b3a13596e0, scorecard 2026-12-08 #3): the same mob still on the same member
f = g({ retreat: 'end', how: 'chased', after_s: 20, score: 3, main_moved_yd: 140.9, hp: {}, dead: [], member: 'Owenheal', chase_s: 20,
  mobs: [{ id: '17379390979689163118', name: 'Dark Iron Tunneler', for_s: 20 }, { id: 'b', name: 'Dark Iron Saboteur', for_s: 21 }] }, 'common', null);
check('retreat end chased', f.key === 'retreat' && f.text === '大撤退结束：撤了 20 秒还没甩掉：Dark Iron Tunneler、Dark Iron Saboteur 一直在打 Owenheal，回头开打（20 秒，主力退了 140.9 码）', f);
f = g({ retreat: 'tick', main: 'Owentank', after_s: 15, score: 6, chasers: 2, coming: 0, main_left: 40, hp: {}, chased: 'Owenheal', chased_s: 14 }, 'common', null);
check('retreat tick: who the same mob has had the longest', f.text === '撤退中 15 秒：威胁 6，在打 2 只、追来 0 只，主力还剩 40 个点，同一只怪追着 Owenheal 打了 14 秒', f);
f = g({ retreat: 'tick', main: 'Owentank', after_s: 5, score: 6, chasers: 0, coming: 3, main_left: 4, hp: {}, chased: null, chased_s: null }, 'common', null);
check('retreat tick: nobody chased', f.text === '撤退中 5 秒：威胁 6，在打 0 只、追来 3 只，主力还剩 4 个点', f);
// 撤退 b (decide/trees/healer.py MOBBED, scorecard #4): someone mobbed, the healer heals as in a fight
f = g({ retreat: 'mobbed', member: 'Owenfrost', hp: 39, mobs: 5, yd: 2.3, after_s: 29.1 }, 'heal', 'Owenheal');
check('retreat mobbed', f.key === 'retreat' && f.cls === 'c-incident' && f.who === 'Owenheal'
  && f.text === '撤退中 Owenfrost 被 5 只怪围着打、血量 39%（2.3 码）：治疗停下照常加血，可以读条', f);
f = g({ retreat: 'mobbed_end', member: 'Owenfrost', why: 'hp', after_s: 6.2, hp: 72 }, 'heal', 'Owenheal');
check('retreat mobbed_end', f.key === 'retreat' && f.cls === 'c-event' && f.text === '不再停下加血（血量回到 50% 以上，6.2 秒），接着往回走', f);
f = g({ retreat: 'mobbed_end', member: 'Owenfrost', why: 'retreat_over', after_s: 3, hp: 40 }, 'heal', 'Owenheal');
check('retreat mobbed_end: the retreat over', f.text === '照常加血时撤退结束了（3 秒）', f);
f = g({ action: { do: 'cast', spell: 2054, target: '2138', why: 'Owenfrost 39%' }, by: 'Owenheal/R_retreat/mobbed_heal/C4_heal', result: { ok: true } }, 'heal', 'Owenheal');
check('a mobbed heal: node names, a retreat key event', f.label === '常规治疗' && f.key === 'retreat'
  && f.text.includes('大撤退 › 有人被围：照常加血 › 常规治疗') && !/mobbed_heal/.test(f.text), f);
f = g({ action: { do: 'move', pos: [1, 2, 3], why: 'Owenfrost 39%: stop walking for Heal' }, by: 'Owenheal/R_retreat/mobbed_heal/C4_heal', result: { ok: true } }, 'heal', 'Owenheal');
check('a mobbed stop is no key event', f.key === null && f.text.includes('有人被围：照常加血'), f);
f = g({ hold: 'Owenheal/R_retreat/mobbed_heal/casting' }, 'heal', 'Owenheal');
check('mobbed casting hold node', f.type === 'hold' && f.text.includes('大撤退 › 有人被围：照常加血 › 施法中'), f);
// the fix round (reviews/review-retreat-ab-20261208.md, Supervisor msg_f64cda038366): 撤退 a's mobs carry their yd, the
// end its line / strength / party level, a too strong chaser withholds the end; 撤退 b's stand reasons, its seconds, the cap
f = g({ retreat: 'end', how: 'chased', after_s: 21, score: 4, main_moved_yd: 120, hp: {}, dead: [], member: 'Owenfrost', chase_s: 20,
  mobs: [{ id: 'a', name: 'Dark Iron Tunneler', for_s: 21, yd: 2.3 }], line: 6, strength: 5, party_level: 28.4 }, 'common', null);
check('retreat end chased: the mobs with their yd', f.key === 'retreat' && f.text === '大撤退结束：撤了 20 秒还没甩掉：Dark Iron Tunneler（2.3 码） 一直在打 Owenfrost，回头开打（21 秒，主力退了 120 码）', f);
f = g({ retreat: 'chase_withheld', after_s: 20, member: 'Owenheal', mobs: [{ id: 'x', name: 'Dark Iron Saboteur', for_s: 20, yd: 3 }], chase_s: 20,
  strongest: { id: 'e', name: 'Dark Iron Taskmaster', level: 31, rank: 'elite', npc: false, over: 3.6, line: 3, yd: 25, w: 5.6 },
  too_strong: 2, party_level: 27.4, danger_levels: { normal: 7, elite_rare_npc: 3 } }, 'common', null);
check('retreat chase_withheld', f.key === 'retreat' && f.cls === 'c-event' && f.text === '撤了 20 秒，Dark Iron Saboteur（3 码） 还追着 Owenheal 打，但 Dark Iron Taskmaster（31 级精英，比队伍平均 27.4 级高 3.6 级，门槛 3 级）等 2 只太强：不回头打，接着撤', f);
f = g({ retreat: 'chase_withheld', after_s: 30, member: 'Owentank', mobs: [{ id: 'x', name: 'Boar', for_s: 30, yd: 1 }], chase_s: 20,
  strongest: { id: 'n', name: 'Deathguard', level: 55, rank: null, npc: true, over: 26, line: 3 }, too_strong: 1, party_level: 29 }, 'common', null);
check('retreat chase_withheld: an NPC', f.text.includes('Deathguard（55 级NPC，比队伍平均 29 级高 26 级，门槛 3 级）太强'), f);
// msg_fc2927e4bdde: a hostile guard withholds 撤退 a whatever its level (strongest.any_level, guards); the healer hit
// by any mob itself does not stand (stand "hit")
f = g({ retreat: 'chase_withheld', after_s: 20, member: 'Owentank', mobs: [{ id: 'x', name: 'Boar', for_s: 20, yd: 2 }], chase_s: 20,
  strongest: { id: 'g', name: 'Southshore Guard', level: 20, rank: 'normal', npc: true, guard: true, any_level: true, over: -4, line: 3, yd: 30, w: 0.4 },
  too_strong: 1, party_level: 24, guards: [{ id: 'g', name: 'Southshore Guard', level: 20, yd: 30 }],
  danger_levels: { normal: 7, elite_rare_npc: 3, every_hostile_guard: true } }, 'common', null);
check('retreat chase_withheld: a low guard', f.key === 'retreat' && f.text === '撤了 20 秒，Boar（2 码） 还追着 Owentank 打，但 Southshore Guard（20 级敌对守卫，守卫不论等级都算）太强：不回头打，接着撤', f);
f = g({ retreat: 'chase_withheld', after_s: 20, member: 'Owentank', mobs: [{ id: 'x', name: 'Boar', for_s: 20, yd: 2 }], chase_s: 20,
  strongest: { id: 'e', name: 'Dark Iron Taskmaster', level: 28, rank: 'elite', npc: false, guard: false, any_level: false, over: 4, line: 3, yd: 25, w: 6 },
  too_strong: 2, party_level: 24, guards: [{ id: 'g', name: 'Southshore Guard', level: 20, yd: 30 }] }, 'common', null);
check('retreat chase_withheld: a guard besides the strongest', f.text.endsWith('等 2 只太强，还有敌对守卫 Southshore Guard（20 级）：不回头打，接着撤')
  && f.text.includes('比队伍平均 24 级高 4 级，门槛 3 级'), f);
f = g({ retreat: 'mobbed', member: 'Owenlight', hp: 40, mobs: 3, yd: 5, main_yd: 4, stand: 'hit', after_s: 5 }, 'heal', 'Owenheal');
check('retreat mobbed: the healer hit itself', f.text === '撤退中 Owenlight 被 3 只怪围着打、血量 40%（5 码，主力 4 码）：治疗自己在挨打，边走边放瞬发', f);
// the follow-up review item 1 (msg_2bc12abbf6b8): a strong mob seen a few seconds ago still withholds it
f = g({ retreat: 'chase_withheld', after_s: 30, member: 'Owenheal', mobs: [{ id: 'x', name: 'Boar', for_s: 30, yd: 3 }], chase_s: 20,
  strongest: { id: 'e', name: 'Dark Iron Taskmaster', level: 27, rank: 'elite', npc: false, guard: false, any_level: false, over: 3, line: 3, yd: 25, w: 5, seen_s_ago: 5 },
  too_strong: 1, party_level: 24, guards: [] }, 'common', null);
check('retreat chase_withheld: seen 5 s ago', f.text.includes('Dark Iron Taskmaster（27 级精英，比队伍平均 24 级高 3 级，门槛 3 级，5 秒前还在打）太强'), f);
f = g({ retreat: 'chase_withheld', after_s: 30, member: 'Owenheal', mobs: [{ id: 'x', name: 'Boar', for_s: 30, yd: 3 }], chase_s: 20,
  strongest: { id: 'e', name: 'Dark Iron Taskmaster', level: 27, rank: 'elite', npc: false, over: 3, line: 3, yd: 25, w: 5, seen_s_ago: 0 },
  too_strong: 1, party_level: 24 }, 'common', null);
check('retreat chase_withheld: seen now', f.text.includes('门槛 3 级）太强') && !f.text.includes('秒前'), f);
f = g({ retreat: 'mobbed', member: 'Owenlight', hp: 40, mobs: 3, yd: 2.2, main_yd: 4, stand: 'yes', after_s: 2 }, 'heal', 'Owenheal');
check('retreat mobbed: it stands', f.key === 'retreat' && f.text === '撤退中 Owenlight 被 3 只怪围着打、血量 40%（2.2 码，主力 4 码）：治疗停下照常加血，可以读条', f);
f = g({ retreat: 'mobbed', member: 'Owenheal', hp: 42, mobs: 3, yd: 0, main_yd: 3, stand: 'self', after_s: 5 }, 'heal', 'Owenheal');
check('retreat mobbed: itself', f.text === '撤退中 Owenheal 被 3 只怪围着打、血量 42%（0 码，主力 3 码）：治疗自己被围，边走边放瞬发', f);
f = g({ retreat: 'mobbed', member: 'Owenlight', hp: 40, mobs: 3, yd: 5, main_yd: 35, stand: 'main_far', after_s: 5 }, 'heal', 'Owenheal');
check('retreat mobbed: the main far', f.text.endsWith('：主力在 30 码外，边走边放瞬发'), f);
for (const [k, s] of [['cap', '这次撤退已停下读条 8 秒'], ['danger_first', '先救急别人'], ['no_main', '没有主力']]) {
  f = g({ retreat: 'mobbed', member: 'Owenlight', hp: 40, mobs: 3, yd: 5, main_yd: null, stand: k, after_s: 5 }, 'heal', 'Owenheal');
  check(`retreat mobbed: stand ${k}`, f.text.includes(s) && !f.text.includes(k), f);
}
f = g({ retreat: 'mobbed_end', member: 'Owenlight', why: 'far', after_s: 9, hp: 40, main_yd: 41, stood_s: 7, retreat_stood_s: 7 }, 'heal', 'Owenheal');
check('retreat mobbed_end: its standing seconds', f.text === '不再停下加血（离开 40 码外，9 秒，站着读条 7 秒），接着往回走', f);
f = g({ retreat: 'mobbed_end', member: 'Owenlight', why: 'retreat_over', after_s: 3, hp: 40, main_yd: 10, stood_s: 1, retreat_stood_s: 1 }, 'heal', 'Owenheal');
check('retreat mobbed_end: the retreat over, its seconds', f.text === '照常加血时撤退结束了（3 秒，站着读条 1 秒）', f);
f = g({ retreat: 'mobbed_cap', member: 'Owenlight', stood_s: 7, cap_s: 8, main_yd: 10, after_s: 9 }, 'heal', 'Owenheal');
check('retreat mobbed_cap', f.key === 'retreat' && f.cls === 'c-event' && f.text === '撤退中停下读条满 7 秒（上限 8 秒）：不再停下，接着往回走，边走边给 Owenlight 放瞬发', f);
f = g({ action: { do: 'cast', spell: 600, target: '2135', why: 'retreat, mobbed Owenlight 40% (3 mobs)' }, by: 'Owenheal/R_retreat/mobbed_instant', result: { ok: true } }, 'heal', 'Owenheal');
check('a mobbed instant: node name, a retreat key event', f.key === 'retreat' && f.text.includes('大撤退 › 有人被围：边走边放瞬发')
  && !/mobbed_instant/.test(f.text), f);
f = g({ action: { do: 'cast', spell: 600, why: 'retreat, hit by 1: itself 75%' }, by: 'Owenheal/R_retreat/self_guard', result: { ok: true } }, 'heal', 'Owenheal');
check('the retreat self guard: node name, a retreat key event', f.key === 'retreat' && f.text.includes('大撤退 › 自己挨打：先护自己')
  && !/self_guard/.test(f.text), f);

// travelling, hold fire (common/travel.py, 2026-12-06): module 2's hold / release / end lines and the guards' T_travel group
f = g({ travel: 'hold', why: 'Owentank attacked while travelling (6.8 yd/s)', main: 'Owentank', speed_yd_s: 6.8, attackers: 1, mobs: ['Young Wetlands Crocolisk'] }, 'common', null);
check('travel hold', f.key === 'travel' && f.label === '赶路' && f.type === 'event' && f.text === '赶路中被怪打，全队不还手：主力 Owentank 每秒 6.8 码，1 只怪（Young Wetlands Crocolisk）' && f.who === 'Owentank', f);
for (const [why, want] of [['Owenheal below 50 %', '被打的 Owenheal 血量低于 50%'], ['3 mobs on the party (fight at 3)', '3 只怪在打队伍（3 只就开打）'],
  ['elite: Mosshide Brute (elite)', '有精英：Mosshide Brute (elite)'], ['Owentank stopped (4 s without walking)', '主力 Owentank 停下了（4 秒没走）'], ['no main', '没有主力']]) {
  f = g({ travel: 'release', why, held_s: 6, attackers: 2, mobs: ['A', 'B'], low: {} }, 'common', null);
  check(`travel release: ${why}`, f.key === 'travel' && f.cls === 'c-incident' && f.text === `恢复开打：${want}（不还手了 6 秒）`, f);
}
f = g({ travel: 'end', how: 'outran', fight_s: 9, held_s: 9 }, 'common', null);
check('travel end, outran', f.text === '这场战斗结束：甩掉了（不还手 9 秒）', f);
f = g({ travel: 'end', how: 'fought', fight_s: 20, held_s: 3 }, 'common', null);
check('travel end, fought', f.text === '这场战斗结束：打完了（先不还手 3 秒，战斗 20 秒）', f);
// review-travel-hold-20261206 fixes: one release line when held for no round, main on every line, the new reasons
f = g({ travel: 'release', why: 'elite: Mob e1 (elite)', main: 'Owentank', held_s: 0, attackers: 1, mobs: ['Mob e1'], low: {}, hold_why: 'Owentank attacked while travelling (7.0 yd/s)' }, 'common', null);
check('travel release in its first round', f.text === '赶路中被怪打，当场就开打：有精英：Mob e1 (elite)' && f.who === 'Owentank', f);
for (const [why, want] of [['Owentank hp unknown', '被打的 Owentank 血量读不到'], ['not seen, rank unknown: Mob x9', '有怪没人看得见、不知道是不是精英：Mob x9'],
  ['Owentank attacks Mob m1', '主力 Owentank 自己在打 Mob m1'], ["Owentank's position unknown 7 s", '主力 Owentank 的位置 7 秒读不到'],
  ['Owenblade dead', '有人倒下或读不到：Owenblade 死亡'], ['Owenfrost unreadable', '有人倒下或读不到：Owenfrost 读不到'],
  // same map (review-common-same-map-20261208 item 2): a member fighting on another map releases the hold
  ['Owenheal fights on map 33', '有人在别的地图上打仗：Owenheal（地图 33）'],
  ['Owenheal fights on map 33, Owenfrost fights on map unknown', '有人在别的地图上打仗：Owenheal（地图 33）、Owenfrost（地图读不到）']]) {
  f = g({ travel: 'release', why, main: 'Owentank', held_s: 4, attackers: 1, mobs: ['Mob m1'], low: {} }, 'common', null);
  check(`travel release: ${why}`, f.text === `恢复开打：${want}（不还手了 4 秒）`, f);
}
f = g({ travel: 'end', main: 'Owentank', how: 'fought', fight_s: 20, held_s: 3, released: 'Owenblade dead' }, 'common', null);
check('travel end, fought, with the release reason', f.text === '这场战斗结束：打完了（先不还手 3 秒，战斗 20 秒，开打原因：有人倒下或读不到：Owenblade 死亡）' && f.who === 'Owentank', f);
// a fight that began on the way and was not held (2026-12-06): one "fight" line with its why
for (const [why, want] of [['Owentank attacks Thistlefur Shaman: fought', '主力 Owentank 自己在打 Thistlefur Shaman'],
  ['Owentank had stopped (0.4 yd/s): fought', '主力 Owentank 已经停下（最后一步每秒 0.4 码）'],
  ['travelling in an instance (or on an unknown map): no leash there, fought', '在副本里（或地图读不到）：副本里怪不脱战，不能甩']]) {
  f = g({ travel: 'fight', why, main: 'Owentank', step_yd_s: 0.4, attackers: 1, mobs: ['Thistlefur Shaman'] }, 'common', null);
  check(`travel fight: ${why}`, f.key === 'travel' && f.cls === 'c-event' && f.who === 'Owentank' && f.text === `赶路中被怪打，没有不还手：${want}（Thistlefur Shaman）`, f);
}
f = g({ hold: 'Owentank/T_travel/hold' }, 'tank', 'Owentank');
check('travel hold node', f.text.includes('赶路不还手 › 保持'), f);
f = g({ action: { do: 'stop_attack', why: 'travelling, hold fire (Owentank attacked while travelling (6.8 yd/s))' }, by: 'Owenblade/T_travel/stop_attack', result: { ok: true } }, 'rogue', 'Owenblade');
check('travel stop_attack is a travel key event', f.key === 'travel' && f.text.includes('赶路不还手 › 停止攻击'), f);
f = g({ action: { do: 'cast', spell: 'Renew', target: '2136', why: 'travelling, hold fire: Owentank 60%' }, by: 'Owenheal/T_travel/instant_heal', result: { ok: true, tried: [{ spell: 'Renew', ok: true }] } });
check('travel instant heal', f.key === 'travel' && f.label === '瞬发治疗', f);
// a second action in the same round (decide/pairing.py, 2026-12-06): its own line, marked, not folded into the first
f = g({ action: { do: 'cast', spell: 'Taunt', target: 'A', why: 'threat on Mob A' }, by: 'Owentank/C_fight/threat', result: { ok: true, spell: 'Taunt', tried: [{ spell: 'Taunt', ok: true }] }, second: true, after: 'Owentank/C_fight/attack' }, 'tank', 'Owentank');
check('second action marked', f.text.startsWith('同一轮第二个动作：') && f.parts[0].s.startsWith('同一轮第二个动作：') && f.sig.endsWith('|second'), f);
f = g({ action: { do: 'cast', spell: 'Taunt', target: 'A', why: 'threat on Mob A' }, by: 'Owentank/C_fight/threat', result: { ok: true, spell: 'Taunt', tried: [{ spell: 'Taunt', ok: true }] } }, 'tank', 'Owentank');
check('first action not marked', !f.text.includes('同一轮第二个动作') && !f.sig.endsWith('|second'), f);
f = g({ summary: { seconds: 60, passes: 60, actions: 9, failed: 0, observe: 0, decide_ms_max: 0.2, exec_ms_max: 100, latency_ms_avg: 240, latency_ms_max: 300, second: 3, second_skip: { nothing: 5 } } }, 'tank', 'Owentank');
check('summary counts second actions', f.text.includes('动作 9（失败 0），其中同一轮第二个动作 3（没发出的第二次决策：没有动作 5），'), f);
check('summary without events reads says nothing of them', !f.text.includes('events'), f);
f = g({ summary: { seconds: 60, passes: 60, actions: 9, failed: 0, observe: 0, decide_ms_max: 0.2, exec_ms_max: 100, latency_ms_avg: 240, latency_ms_max: 300,
  events: { calls: 7, errors: 1, matched: { aura_bounced: 2, interrupted: 1 }, ignored: 3, expired: 0 } } });
check('summary counts the events reads (decide/castwatch.py)', f.text.endsWith('；读 events 7 次（失败 1），施法失败 aura_bounced 2、interrupted 1，没算的失败行 3') && !/undefined/.test(f.text), f);

// a cast the server accepted, then reported failed in events (decide/castwatch.py, Supervisor msg_93b5c09eaa35)
f = g({ cast_failed: 'Renew', reason: 'code 7 SPELL_FAILED_AURA_BOUNCED — A more powerful spell is already active', kind: 'bounced', key: 'aura_bounced', after_s: 1.02, read: 'first', cancelled: ['gcd_backstop', 'gcd'], src: 9 });
check('cast failed: bounced', f.key === 'failed' && f.label === '施法失败' && f.type === 'event' && f.text.includes('Renew 服务器接受后又报失败') && f.text.includes('按 buff 已在处理')
  && f.text.includes('施法后 1.02 秒') && f.text.includes('取消 执行器的公共冷却兜底、公共冷却等待') && !/undefined/.test(f.text), f);
f = g({ cast_failed: 'Heal', reason: 'interrupted', kind: 'interrupted', key: 'interrupted', after_s: 2.0, read: 'mid', cancelled: ['cast_bar'] });
check('cast failed: an interrupted bar, read in its middle', f.text.includes('读条被打断（interrupted）') && f.text.includes('读条中途读到') && f.text.includes('取消 读条等待'), f);
f = g({ cast_failed: 'Fireball', reason: 'out_of_range', kind: 'other', key: 'out_of_range', after_s: 1.0, read: 'first', cancelled: [] }, 'frost', 'Owenfrost');
check('cast failed: nothing left to cancel', f.text.includes('没有还在跑的等待') && f.who === 'Owenfrost', f);
f = g({ cast_failed: 'Heal', reason: 'interrupted', ignored: 'not_pending', pending: 'Renew', read: 'first' });
check('cast failed: another spell is ignored', f.type === 'sys' && f.key == null && f.text.includes('不是在等结果的那个技能') && f.text.includes('在等 Renew 的结果'), f);
f = g({ cast_failed: 'Heal', reason: 'out_of_range', ignored: 'ambiguous', pending: 'Heal', read: 'first' });
check('cast failed: an ambiguous line is ignored', f.text.includes('同名技能上一次的读条也可能报这一行'), f);
f = g({ events: 'read_error', error: 'transport: TimeoutError', count: 10, read: 'first', pending: 'Heal', text: '读 events 失败：这次施法的等待照旧' });
check('events read error', f.type === 'fail' && f.label === 'events' && f.text.includes('第 10 次') && f.text.includes('Heal 的等待照旧'), f);
// review-events-d fixes (Supervisor msg_5cce61623b71 / msg_47c5b9dc2542): the back-off, the clearing reads, the trees' take-backs
f = g({ events: 'read_error', error: 'transport: TimeoutError: timed out', count: 2, backoff_s: 60.0, read: 'first', pending: 'Renew', text: '读 events 失败：这次施法的等待照旧，60 秒内不再读' });
check('events read error: its back-off', f.text.endsWith('Renew 的等待照旧，60 秒内不再读') && !/undefined/.test(f.text), f);
f = g({ events: 'read_error', error: 'ERR not in world', count: 1, backoff_s: 30.0, read: 'drain', pending: null });
check('events read error: a clearing read', f.text.includes('：ERR not in world；这次是清旧行的读，下次再清，30 秒内不再读') && !f.text.includes('等待照旧'), f);
f = g({ events: 'drained', why: 'start', lines: 3, failures: [{ spell: 'Heal', key: 'interrupted' }, { spell: 'Renew', key: 'aura_bounced' }] }, 'heal', 'Owenheal');
check('events drained at the start', f.type === 'sys' && f.label === 'events' && f.text === '清掉 events 里的旧行（守护刚启动）：3 行，其中施法失败 Heal（interrupted）、Renew（aura_bounced），都不算' && f.who === 'Owenheal', f);
f = g({ events: 'drained', why: 'stop', lines: 1, failures: [] });
check('events drained after a stop', f.text === '清掉 events 里的旧行（只观察结束）：1 行，都不算', f);
f = g({ events: 'drained', why: 'full', lines: 30, failures: [{ spell: 'Heal', key: 'interrupted' }], failures_n: 7, pending: 'Heal' });
check('events drained: a full answer, the cast it took', f.text.includes('上次清旧行读满了 30 行') && f.text.includes('等 7 条') && f.text.endsWith('；Heal 这次的结果不再读'), f);
f = g({ summary: { seconds: 60, passes: 60, actions: 9, failed: 0, observe: 0, decide_ms_max: 0.2, exec_ms_max: 100, latency_ms_avg: 240, latency_ms_max: 300,
  events: { calls: 4, errors: 1, matched: {}, ignored: 0, expired: 0, drains: 2, skipped: 5 } } });
check('summary counts the clearing reads and the skipped ones', f.text.endsWith('；读 events 4 次（失败 1），其中清旧行 2 次，读失败后暂停中没读 5'), f);
// the guard's MCP connections a minute (collector/mcp.py keep-alive, Supervisor msg_e81509ec6635)
f = g({ summary: { seconds: 60, passes: 60, actions: 9, failed: 0, observe: 0, decide_ms_max: 0.2, exec_ms_max: 100, latency_ms_avg: 240, latency_ms_max: 300,
  events: { calls: 4, errors: 0, matched: {}, ignored: 0, expired: 0 }, mcp_conn: { requests: 31, connects: 3, reconnects: 2, why: { first: 1, idle: 1, error: 1 } } } });
check('guard summary counts the MCP connections', f.text.endsWith('；读 events 4 次；新建 MCP 连接 3 次（31 个请求，重连 2；新会话 1、空闲太久 1、出错后 1）') && !/undefined/.test(f.text), f);
f = g({ cast_failed: 'Polymorph', reason: 'interrupted', kind: 'interrupted', key: 'interrupted', after_s: 1.0, read: 'first', cancelled: ['cast_bar', 'sheep_mark'] }, 'frost', 'Owenfrost');
check('cast failed: the sheep mark taken back', f.text.endsWith('取消 读条等待、羊标记（别的守护不再当它被羊）'), f);
f = g({ cast_failed: 'Hammer of Justice', reason: 'out of range', kind: 'other', key: 'out_of_range', after_s: 1.0, read: 'first', cancelled: ['gcd', 'stun_mark'] }, 'light', 'Owenlight');
check('cast failed: the stun mark taken back', f.text.endsWith('取消 公共冷却等待、眩晕标记'), f);
f = g({ cast_failed: 'Divine Protection', reason: 'stunned', kind: 'other', key: 'stunned', after_s: 1.0, read: 'first', cancelled: ['own_cooldown', 'forbearance'] }, 'light', 'Owenlight');
check('cast failed: Forbearance taken back', f.text.endsWith('取消 技能冷却标记、自己 Divine Protection 的 60 秒 Forbearance 窗口'), f);
f = g({ cast_failed: 'Renew', reason: 'line of sight', kind: 'other', key: 'line_of_sight', after_s: 1.0, read: 'first', cancelled: ['gcd', 'renew_timer'] });
check('cast failed: the Renew timer taken back', f.text.endsWith('取消 公共冷却等待、给他的 Renew 计时（可以马上再放）'), f);
f = g({ cast_failed: 'Power Word: Shield', reason: 'out of range', kind: 'other', key: 'out_of_range', after_s: 1.0, read: 'first', cancelled: ['shield_timer'] });
check('cast failed: the shield timer taken back', f.text.endsWith('取消 给他的盾计时（不再当他有虚弱灵魂）'), f);
// review-events-d-followup: F1 the start's window, F2 the second failure in a row (Supervisor msg_b58c6bbc6e8c item 2),
// F3 Lay on Hands / Shadow Word: Pain taken back (msg_777e679c135d)
f = g({ cast_failed: 'Heal', reason: 'interrupted', ignored: 'start', pending: 'Heal', read: 'first' }, 'heal', 'Owenheal');
check('cast failed: a line in the first seconds after the start is ignored', f.type === 'sys' && f.text.includes('守护刚启动 4 秒内，可能是上一个进程的读条报的，不算') && f.text.includes('在等 Heal 的结果'), f);
f = g({ cast_failed: 'Power Word: Shield', reason: 'out of range', kind: 'other', key: 'out_of_range', after_s: 1.0, read: 'first', cancelled: ['gcd_backstop', 'own_cooldown', 'gcd'], repeat: true, wait_s: 3.0, waited: ['shield_timer'] });
check('cast failed: the second in a row waits 3 s', f.key === 'failed' && f.text.endsWith('取消 执行器的公共冷却兜底、技能冷却标记、公共冷却等待；同一技能对同一目标连续失败：给他的盾 3 秒后再放，不马上重放') && !f.text.includes('不再当他有虚弱灵魂'), f);
f = g({ cast_failed: 'Shadow Word: Pain', reason: 'line of sight', kind: 'other', key: 'line_of_sight', after_s: 1.0, read: 'first', cancelled: ['gcd', 'dot_mark'], repeat: true, wait_s: 2.5, waited: ['swp_timer', 'renew_timer'] });
check('cast failed: a repeat, the dot mark gone, its timer waits', f.text.endsWith('取消 公共冷却等待、Shadow Word: Pain 的 dot 标记（法师可以羊它）；同一技能对同一目标连续失败：给它的 Shadow Word: Pain、给他的 Renew 2.5 秒后再放，不马上重放'), f);
f = g({ cast_failed: 'Heal', reason: 'out of range', kind: 'other', key: 'out_of_range', after_s: 2.6, read: 'first', cancelled: ['cast_bar'], repeat: true });
check('cast failed: a repeat with nothing that waits', f.text.endsWith('取消 读条等待；同一技能对同一目标连续失败') && !/undefined/.test(f.text), f);
f = g({ cast_failed: 'Shadow Word: Pain', reason: 'line of sight', kind: 'other', key: 'line_of_sight', after_s: 1.0, read: 'first', cancelled: ['gcd', 'dot_mark', 'swp_timer'] });
check('cast failed: Shadow Word: Pain taken back', f.text.endsWith('取消 公共冷却等待、Shadow Word: Pain 的 dot 标记（法师可以羊它）、给它的 Shadow Word: Pain 计时（可以再上）') && !f.text.includes('连续失败'), f);
f = g({ cast_failed: 'Lay on Hands', reason: 'out of range', kind: 'other', key: 'out_of_range', after_s: 1.0, read: 'first', cancelled: ['gcd_backstop', 'own_cooldown', 'gcd', 'loh_cooldown'] }, 'light', 'Owenlight');
check('cast failed: Lay on Hands cooldown record taken back', f.text.endsWith('技能冷却标记、公共冷却等待、Lay on Hands 的 1 小时冷却记录（留给治疗最后 15%）'), f);
f = g({ cast_failed: 'Backstab', reason: 'not_behind', kind: 'other', key: 'not_behind', after_s: 1.0, read: 'first', cancelled: ['gcd', 'combo_point'] }, 'rogue', 'Owenblade');
check('cast failed: the rogue\'s combo point given back', f.text.endsWith('取消 公共冷却等待、它加上的 1 个连击点（盗贼不再算它）') && f.who === 'Owenblade', f);

// its own cast bar as the teammates' looks show it (decide/trees/shared.py follow_cast_bar / cut_cast_bar, A,
// Supervisor msg_93b5c09eaa35): pushed back, seen ended, nobody sees it, cut by its own later cast
f = g({ cast_bar: 'pushed', spell: 'Heal', after_s: 1.9, left_ms: 1300, total_ms: 2500, viewer: 'Owentank', read_age_s: 0.1, by_s: 0.7, wait_s: 1.2, capped: false, src: 12 });
check('cast bar pushed back', f.label === '读条' && f.type === 'event' && f.who === 'Owenheal'
  && f.text === 'Heal 读条被推迟（施法后 1.9 秒）：Owentank 看到还剩 1300 毫秒（0.1 秒前读到），读条等待延长 0.7 秒，还要等 1.2 秒', f);
f = g({ cast_bar: 'pushed', spell: 'Fireball', after_s: 2.9, left_ms: 3000, viewer: 'Owenheal', read_age_s: 0.1, by_s: 1.4, wait_s: 1.5, capped: true }, 'frost', 'Owenfrost');
check('cast bar pushed back to the cap', f.text.endsWith('还要等 1.5 秒（到上限：施法时间 + 2 秒）') && f.who === 'Owenfrost', f);
// the reading's look latency on a pushed line (Supervisor msg_4671cefcdf99, lag_s)
f = g({ cast_bar: 'pushed', spell: 'Frostbolt', after_s: 1.0, left_ms: 1040, total_ms: 2500, viewer: 'Owenheal', read_age_s: 0.04, by_s: 0.5, wait_s: 1.0, capped: false, lag_s: 0.26 }, 'frost', 'Owenfrost');
check('cast bar pushed back, with the reading latency', f.type === 'event'
  && f.text === 'Frostbolt 读条被推迟（施法后 1 秒）：Owenheal 看到还剩 1040 毫秒（0.04 秒前读到，读数延迟 0.26 秒），读条等待延长 0.5 秒，还要等 1 秒', f);
f = g({ cast_bar: 'ended', spell: 'Holy Light', after_s: 2.0, early_s: 1.1, how: ['idle', 'idle'], reads_s: [0.9, 1.9] }, 'light', 'Owenlight');
check('cast bar seen ended', f.type === 'event' && f.text === 'Holy Light 读条已结束（施法后 2 秒）：连续两轮队友看到它没在读条，提前 1.1 秒不再等', f);
f = g({ cast_bar: 'ended', spell: 'Heal', after_s: 2.0, early_s: 0.5, how: ['idle', 'other'], reads_s: [0.9, 1.9], other: 'Renew' });
check('cast bar ended: another spell seen', f.text.includes('没在读条 / 在读别的技能（Renew）') && !/undefined/.test(f.text), f);
f = g({ cast_bar: 'unseen', spell: 'Frostbolt', after_s: 0.9, left_s: 1.7, dry_run: true }, 'frost', 'Owenfrost');
check('cast bar nobody sees', f.type === 'sys' && f.cls === 'c-tick' && f.text === '【演练】Frostbolt 读条（施法后 0.9 秒）：没有队友看得到它，按自己的计时等（还剩 1.7 秒）', f);
f = g({ cast_bar: 'cut', spell: 'Heal', by: 'Desperate Prayer', left_s: 0.6, after_s: 1.9 });
check('cast bar cut by its own cast', f.type === 'event' && f.text.startsWith('Heal 读条被自己的 Desperate Prayer 顶掉（施法后 1.9 秒）') && f.text.endsWith('原本还剩 0.6 秒）'), f);
f = g({ cast_bar: 'cut', spell: null, by: 'Renew', left_s: 1.0 });
check('cast bar cut, the bar not known (an older wait)', f.text.startsWith('读条被自己的 Renew 顶掉（公共冷却过后') && !/undefined|null/.test(f.text), f);
// the retreat's walk drops a bar of before the retreat (shared.drop_cast_bar, Supervisor msg_d1208f0117a9)
f = g({ cast_bar: 'dropped', why: 'retreat', spell: 'Heal', left_s: 1.45, after_s: 1.05, src: 30 });
check('cast bar dropped by the retreat walk', f.label === '读条' && f.type === 'event' && f.cls === 'c-event' && f.who === 'Owenheal'
  && f.text === 'Heal 读条丢掉（施法后 1.05 秒）：大撤退开始马上走，移动打断了读条，读条等待结束（原本还剩 1.45 秒）', f);
f = g({ cast_bar: 'dropped', why: 'retreat', spell: null, left_s: 0.8 }, 'frost', 'Owenfrost');
check('cast bar dropped, the bar not known (an older wait)', f.text.startsWith('读条丢掉：大撤退开始马上走') && f.who === 'Owenfrost' && !/undefined|null|dropped/.test(f.text), f);
// a bar of the retreat's start that a root kept, dropped once the root is over; a bar on a mobbed teammate kept as
// 撤退 b's (shared.bar_drop_mark why root_end / healer.b_adopt, Supervisor msg_b6ee00c67622)
f = g({ cast_bar: 'dropped', why: 'root_end', spell: 'Heal', left_s: 0.7, after_s: 1.8, src: 31 });
check('cast bar dropped at the root\'s end: not the retreat\'s start', f.label === '读条' && f.type === 'event'
  && f.text === 'Heal 读条丢掉（施法后 1.8 秒）：定身结束马上走（撤退开始时就在读的条），移动打断了读条，读条等待结束（原本还剩 0.7 秒）'
  && !/大撤退开始|root_end/.test(f.text), f);
// review-castbar-followups-20261209 item 1: the hold's kind with it (shared.held_end / bar_drop_mark "held"): a stun
// says 昏迷结束; a root (and a line of before, without "held") 定身结束
f = g({ cast_bar: 'dropped', why: 'root_end', held: 'stun', spell: 'Heal', left_s: 1.3, after_s: 1.2, src: 33 });
check('cast bar dropped at a stun\'s end', f.type === 'event'
  && f.text === 'Heal 读条丢掉（施法后 1.2 秒）：昏迷结束马上走（撤退开始时就在读的条），移动打断了读条，读条等待结束（原本还剩 1.3 秒）'
  && !/定身|stun|held/.test(f.text), f);
f = g({ cast_bar: 'dropped', why: 'root_end', held: 'root', spell: 'Heal', left_s: 0.7, after_s: 1.8, src: 34 });
check('cast bar dropped at a root\'s end, the kind given', f.text.includes('：定身结束马上走（撤退开始时就在读的条）') && !/昏迷|root/.test(f.text), f);
f = g({ cast_bar: 'adopted', spell: 'Heal', member: 'Owenlight', hp: 40, left_s: 0.9, after_s: 1.6, src: 32 });
check('cast bar adopted by 撤退 b', f.label === '读条' && f.type === 'event' && f.cls === 'c-event' && f.who === 'Owenheal'
  && f.text === 'Heal 读条（施法后 1.6 秒）：目标 Owenlight（40%）被围、治疗能站，当作撤退 b 的读条读完，不重读（还剩 0.9 秒，算进 8 秒站立）', f);
f = g({ cast_bar: 'adopted', spell: null, member: 'Owenfrost', hp: 30, left_s: 2.1 });
check('cast bar adopted, the bar not known', f.text.startsWith('读条：目标 Owenfrost（30%）被围') && !/undefined|null|adopted/.test(f.text), f);
f = g({ hold: 'Owenheal/R_retreat/mobbed_heal/adopt_bar' }, 'heal', 'Owenheal');
check('adopt bar hold node', f.type === 'hold' && f.text.includes('大撤退 › 有人被围：照常加血 › 撤退开始时的条给被围的人：接着读完') && !/adopt_bar/.test(f.text), f);
f = g({ hold: 'Owenheal/R_retreat/rooted_bar/casting' }, 'heal', 'Owenheal');
check('rooted bar hold node (healer)', f.type === 'hold' && f.text.includes('大撤退 › 定身时读的条：读完再走 › 施法中') && !/rooted_bar/.test(f.text), f);
f = g({ action: { do: 'cast', spell: 122, why: 'survive during its cast bar: hp 38%, freeze the mob on me' }, by: 'Owenfrost/R_retreat/rooted_bar/self_save',
  result: { ok: true, tool: 'cast', spell: 'Frost Nova', spell_id: 122, tried: [{ spell: 'Frost Nova', id: 122, ok: true }] } }, 'frost', 'Owenfrost');
check('rooted bar self-save (mage): node names and the danger key', f.label === '自救' && f.text.includes('大撤退 › 定身时读的条：读完再走 › 自救') && f.key === 'danger' && !/rooted_bar/.test(f.text), f);

// the fleeing-mob lines (decide/trees/shared.py fleeing) and the stop_attack that comes with them
f = g({ flee: 'start', mob: '1', name: 'Defias Miner', hp: 12, yd: 6, speed: 4, chase: false, ahead: [18, 0, 0], danger: [{ name: 'Defias Overseer', id: '2', yd: 12 }] }, 'tank', 'Owentank');
check('flee start, a mob ahead', f.key === 'flee' && f.label === '逃跑' && f.cls === 'c-incident' && f.text.includes('Defias Miner（12%）逃跑') && f.text.includes('Defias Overseer（离它的去路 12 码）') && f.text.includes('近战不追'), f);
f = g({ flee: 'start', mob: '1', name: 'Defias Miner', hp: 12, yd: 6, speed: 4, chase: true, ahead: [18, 0, 0], danger: [] }, 'rogue', 'Owenblade');
check('flee start, nothing ahead', f.cls === 'c-event' && f.text.includes('近战照常追') && !/undefined/.test(f.text), f);
f = g({ flee: 'end', mob: '1', name: 'Defias Miner', why: 'target' }, 'paladin', 'Owenlight');
check('flee end', f.key === 'flee' && f.text === 'Defias Miner 不再算逃跑：又有目标了，按正常的怪打', f);
f = g({ action: { do: 'stop_attack', why: 'Defias Miner flees (12 %, 6 yd): Defias Overseer 12 yd from its path ahead, no chase (ranged only)' }, by: 'Owentank/C_fight/stop_chase', result: { ok: true } }, 'tank', 'Owentank');
check('stop chase is a flee key event', f.key === 'flee' && f.text.includes('不追逃跑的怪'), f);
f = g({ action: { do: 'cast', spell: 2137, target: '1', why: 'fleeing Defias Miner (12 %, 16 yd): a mob ahead, ranged only' }, by: 'Owenfrost/C_fight/C4_flee', result: { ok: true } }, 'frost', 'Owenfrost');
check('the mage shooting a fleeing mob is a flee key event', f.key === 'flee' && f.text.includes('打逃跑的怪'), f);
// the no-target watch (decide/notarget.py, Supervisor msg_a988fd77cfd8 F2): Gnomeregan 2026-12-11 03:55, a 0 % mob on
// the tank that every tree had dropped
f = g({ no_target: { since_s: 5.0, node: 'Owentank/C_fight/no_target', why: 'fled', combat: true, attacked: true,
  attackers: [{ id: '17379390965411746134', name: 'Caverndeep Burrower', on: 'Owentank', seen: true, listed: false, dead: false }] }, src: 7 }, 'tank', 'Owentank');
check('no target: an event with what attacks whom', f.label === '没目标' && f.type === 'event' && f.cls === 'c-incident' && f.key === null
  && f.text === '被攻击 5 秒没有目标（战斗 › 没有目标，上一个锁定逃跑了（前方有怪，不追））：在打队伍的有 Caverndeep Burrower（打 Owentank，不在本守护的怪物列表里）；只记日志，不改动作', f);
f = g({ no_target: { since_s: 15.0, node: 'Owenfrost/C_fight/C6_nothing', why: 'tank_target_not_fighting', combat: true, attacked: false,
  attackers: [{ id: '17379390965411746134', name: null, on: 'Owentank', seen: false, listed: true, dead: true }, { id: 'W', name: 'Wall Mob', on: 'Owenheal', seen: true, listed: true, dead: false }] }, dry_run: true }, 'frost', 'Owenfrost');
check('no target: the mage, a mob only a status lists, the server called dead', f.text.startsWith('【演练】战斗中 15 秒没有目标（战斗 › 无事可做，坦克的目标没在打队伍）')
  && f.text.includes('#746134（打 Owentank，只在 status 里，服务器说已死）、Wall Mob（打 Owenheal）') && !/undefined/.test(f.text), f);
f = g({ no_target: { since_s: 5.0, node: 'Owenlight/assist/idle', why: null, combat: true, attacked: false, attackers: [] } }, 'paladin', 'Owenlight');
check('no target: no reason, no attackers listed', f.text === '战斗中 5 秒没有目标（协助主力 › 待命）：在打队伍的有 ?；只记日志，不改动作', f);
// the tank's lock only a member's status lists (tank.py FAR_LOCK rows unseen / hidden_on_member, F3, msg_172a340b7198 2)
f = g({ action: { do: 'attack', target: 'W', why: "Wall Mob 2 yd from Owenheal: only its status lists it (no position), attack, the server walks in" },
  by: 'Owentank/C_fight/far_lock/unseen', result: { ok: true, ms: 50 } }, 'tank', 'Owentank');
check('far lock unseen has its node name', f.label === '只在队员 status 里、没坐标：30 码内等 4 秒再按 id 攻击' && f.text.includes('战斗 › 远处的目标 › 只在队员 status 里、没坐标：30 码内等 4 秒再按 id 攻击'), f);
f = g({ action: { do: 'attack', target: 'W', why: "Wall Mob 2 yd from Owenheal: only its status lists it (20 yd off), attack, the server walks in" },
  by: 'Owentank/C_fight/far_lock/hidden_on_member', result: { ok: true, ms: 50 } }, 'tank', 'Owentank');
check('far lock hidden_on_member has its node name', f.text.includes('战斗 › 远处的目标 › 副本里只在 status 里、贴着队员：按 id 攻击'), f);
// the rotation lines (decide/trees/shared.py self_buff_check)
f = g({ rotation: 'buff_missed', spell: 'Slice and Dice', misses: 2, retry_in_s: 60 });
check('rotation: a buff that did not land', f.label === '技能' && f.cls === 'c-incident' && f.text.includes('Slice and Dice') && f.text.includes('连续第 2 次') && f.text.includes('60 秒内不再放') && !/undefined/.test(f.text), f);
f = g({ rotation: 'buff_landed', spell: 'Battle Shout', after_misses: 1 });
check('rotation: landed after a miss', f.cls === 'c-event' && f.text.includes('Battle Shout 上身了') && f.text.includes('连续 1 次'), f);
f = g({ rotation: 'buff_landed', spell: 'Slice and Dice' });
check('rotation: landed', f.text === 'Slice and Dice 上身了', f);
// the paladin's emergency heal (decide/trees/paladin.py emergency_heal, 2026-12-08): a danger key event
f = g({ action: { do: 'cast', spell: 647, target: '2139', why: 'emergency heal Owenblade 15% (3 s: 15%): Owenheal dead' }, by: 'Owenlight/emergency_heal/heal',
  result: { ok: true, tool: 'cast', spell: 'Holy Light', spell_id: 647, tried: [{ spell: 'Holy Light', id: 647, ok: true }] } }, 'paladin', 'Owenlight');
check('paladin emergency heal: node names and the danger key', f.label === '加血' && f.text.includes('应急治疗 › 加血') && f.key === 'danger' && !/undefined/.test(f.text), f);
f = g({ hold: 'Owenlight/emergency_heal/casting' }, 'paladin', 'Owenlight');
check('paladin emergency heal: holding for its cast bar', f.text.includes('应急治疗 › 施法中'), f);
// the rescue's Holy Light on Owenheal (decide/trees/paladin.py heal_healer, 2026-12-08): a danger key event
f = g({ action: { do: 'cast', spell: 647, target: '2137', why: 'heal Owenheal 40% under Mob W (Forbearance on him)' }, by: 'Owenlight/rescue/heal_healer',
  result: { ok: true, tool: 'cast', spell: 'Holy Light', spell_id: 647, tried: [{ spell: 'Holy Light', id: 647, ok: true }] } }, 'paladin', 'Owenlight');
check('paladin rescue heal: node names and the danger key', f.label === '给治疗加血' && f.text.includes('解围治疗 › 给治疗加血') && f.key === 'danger' && !/undefined/.test(f.text), f);
f = g({ hold: 'Owenlight/rescue/casting' }, 'paladin', 'Owenlight');
check('paladin rescue heal: holding for its cast bar', f.text.includes('解围治疗 › 施法中'), f);
// the paladin's own save (decide/trees/paladin.py self_save, 2026-12-08): a danger key event, in a retreat too
f = g({ action: { do: 'cast', spell: 5573, fallback: [{ spell: 633, target: '2135' }], why: 'save itself at 14%' }, by: 'Owenlight/self_save',
  result: { ok: true, tool: 'cast', spell: 'Divine Protection', spell_id: 5573, tried: [{ spell: 'Divine Protection', id: 5573, ok: true }] } }, 'paladin', 'Owenlight');
check('paladin self save: node names and the danger key', f.label === '自救' && f.text.includes('自救') && f.key === 'danger' && !/undefined/.test(f.text), f);
// only its own save cuts its cast bar (C, Supervisor msg_93b5c09eaa35): the healer's / mage's rows during the bar
f = g({ action: { do: 'cast', spell: 19236, fallback: [{ spell: 600 }], why: 'self-save during its cast bar: 14% (3 s: 8%)' }, by: 'Owenheal/C_fight/C0_self_save',
  result: { ok: true, tool: 'cast', spell: 'Desperate Prayer', spell_id: 19236, tried: [{ spell: 'Desperate Prayer', id: 19236, ok: true }] } });
check('healer self-save during its cast bar: node name and the danger key', f.label === '读条中自救' && f.text.includes('战斗 › 读条中自救') && f.key === 'danger' && !/C0_self_save|undefined/.test(f.parts.map((p) => p.s).join('|')), f);
f = g({ action: { do: 'cast', spell: 122, why: 'survive during its cast bar: hp 38%, freeze the mob on me' }, by: 'Owenfrost/R_retreat/self_save',
  result: { ok: true, tool: 'cast', spell: 'Frost Nova', spell_id: 122, tried: [{ spell: 'Frost Nova', id: 122, ok: true }] } }, 'frost', 'Owenfrost');
check('mage self-save during its cast bar in a retreat', f.label === '自救' && f.text.includes('大撤退 › 自救') && f.key === 'danger', f);
f = g({ hold: 'Owenheal/R_retreat/casting', src: 3 });
check('healer retreat holds for its cast bar', f.text === '大撤退 › 施法中：本轮不动作', f);
// a party buff (shared.party_buff_verify, 2026-12-08): the teammate it was cast on
f = g({ rotation: 'buff_missed', spell: 'Power Word: Fortitude', target: 'Owentank', misses: 1, retry_in_s: 10 });
check('rotation: a party buff that did not land names him', f.text.includes('Power Word: Fortitude → Owentank') && f.text.includes('10 秒内不再放') && !/undefined/.test(f.text), f);
f = g({ rotation: 'buff_landed', spell: 'Arcane Intellect', target: 'Owenheal' }, 'frost', 'Owenfrost');
check('rotation: a party buff landed', f.text === 'Arcane Intellect → Owenheal 上身了', f);
f = g({ rotation: 'buff_landed', spell: 'Power Word: Fortitude', target: 'Owenheal' });
check('rotation: a party buff on itself names nobody', f.text === 'Power Word: Fortitude 上身了', f);
// the mage's mana (decide/trees/mage.py, Supervisor 2026-12-08 msg_d1a875f0464e / msg_91055706efa4)
f = g({ rotation: 'rest_start', why: 'mana', mana: 29, cur: 500, max: 1701, water: 4, known: true, main_yd: 3.0 }, 'frost', 'Owenfrost');
check('mage rest start', f.label === '回蓝' && f.text.includes('脱战蓝低于 40%') && f.text.includes('500/1701') && f.text.includes('包里水 4 瓶')
  && !/包裹还没读到|undefined/.test(f.text), f);
f = g({ rotation: 'rest_start', why: 'drinking', mana: 60, cur: 1020, max: 1701, water: 0, known: false, main_yd: null }, 'frost', 'Owenfrost');
check('mage rest start while drinking, bags unread', f.text.includes('在喝水') && f.text.includes('包裹还没读到') && !/离主力|undefined/.test(f.text), f);
for (const [why, txt] of [['full', '喝满了'], ['combat', '进入战斗'], ['main_far', '主力离开 40 码以上']]) {
  f = g({ rotation: 'rest_end', why, after_s: 30.5, mana: 100, water: 3 }, 'frost', 'Owenfrost');
  check(`mage rest end: ${why}`, f.text.includes(txt) && f.text.includes('用时 30.5 秒') && !/undefined|main_far/.test(f.text), f);
}
f = g({ rotation: 'rest_regen', mana: 100, conjure_cost: 180, known: true, water: 0 }, 'frost', 'Owenfrost');
check('mage rest: stands to regain', f.cls === 'c-incident' && f.text.includes('Conjure Water 要 180') && f.text.includes('站着回蓝'), f);
f = g({ rotation: 'drink_missed', misses: 2, mana: 30, retry_in_s: 8 }, 'frost', 'Owenfrost');
check('mage drink missed', f.text.includes('连续第 2 次') && f.text.includes('8 秒后再喝'), f);
for (const [why, txt] of [['mana', 'Conjure Water 要 180'], ['bags_full', '包满了'], ['not_ready', '现在用不了'], ['no_spell', '不会 Conjure Water'], ['held', '现在喝不了']]) {
  f = g({ rotation: 'rest_regen', why, mana: 100, conjure_cost: 180, water: 0 }, 'frost', 'Owenfrost');
  check(`mage rest regen: ${why}`, f.text.includes(txt) && f.text.includes('站着回蓝') && !/undefined|bags_full|not_ready|no_spell/.test(f.text), f);
}
f = g({ spot: 'pick', rule: 'C5_wand/step_in', why: 'wand Mob A: out of range', trigger: { hit_by: [], hp: 90 }, from: [0, 0, 0], to: [5, 0, 0],
  walk_yd: 5, source: 'trail', candidates: { looked: 7, ok: 3, dropped: { far_from_target: 4 }, picked: { source: 'trail', member: 'Owentank', n: 6 } },
  target: { id: 'A', name: 'Mob A', yd_from_spot: 28 } }, 'frost', 'Owenfrost');
check('mage wand step in: rule and why translated', f.text.includes('法师走近到魔杖射程') && f.text.includes('用魔杖打 Mob A，够不着') && !/wand|undefined/.test(f.text), f);
for (const [wand, txt] of [['ok', '用魔杖射击'], ['none', '没有魔杖'], ['out_of_range', '魔杖够不着'], ['walking', '在走']]) {
  f = g({ rotation: 'mana_short', mana: 40, max: 1701, cheapest: { spell: 'Scorch', cost: 50 }, target: 'Commander Springvale', wand }, 'frost', 'Owenfrost');
  check(`mage mana short: ${wand}`, f.cls === 'c-incident' && f.text.includes('40/1701') && f.text.includes('Scorch 要 50') && f.text.includes(txt)
    && f.text.includes('Commander Springvale') && !/undefined|out_of_range/.test(f.text), f);
}
f = g({ rotation: 'no_wand', error: 'cast: ERR requires a ranged weapon', retry_in_s: 600 }, 'frost', 'Owenfrost');
check('mage no wand', f.cls === 'c-error' && f.text.includes('600 秒内不再用魔杖'), f);
for (const [node, txt] of [['B_out_of_combat/rest/drink', '回蓝 › 喝水'], ['B_out_of_combat/rest/drinking', '回蓝 › 喝水中'],
  ['B_out_of_combat/rest/conjure', '回蓝 › 造水'], ['B_out_of_combat/rest/conjure_more', '回蓝 › 多造水'], ['B_out_of_combat/rest/regen', '回蓝 › 站着回蓝'],
  ['B_out_of_combat/restock', '脱战 › 备水'], ['C_fight/C5_wand', '战斗 › 蓝不够：魔杖或等']]) {
  f = g({ hold: `Owenfrost/${node}` }, 'frost', 'Owenfrost');
  check(`mage mana node ${node}`, f.text.includes(txt), f);
}
f = g({ action: { do: 'use_item', item: 'Conjured Purified Water', fallback: [{ item: 'Conjured Fresh Water' }], why: 'rest: mana 29% (500/1701): Conjured Purified Water' },
  by: 'Owenfrost/B_out_of_combat/rest/drink', result: { ok: true, tool: 'use_item', item: 'Conjured Purified Water', tried: [{ item: 'Conjured Purified Water', ok: true }] } }, 'frost', 'Owenfrost');
check('mage drinks: the action line', f.label === '喝水' && f.text.includes('使用 Conjured Purified Water') && f.text.includes('回蓝 › 喝水'), f);
// the water hand-off (decide/trees/mage.py GIVE / GIVE_START / GIVE_CANCEL, decide/trees/handoff.py RECEIVE, 2026-12-08)
const W = 'Conjured Purified Water';
f = g({ trade: 'start', id: 'Owenfrost-1', to: 'Owenheal', name: W, item: 2136, count: 4, split: true, whole: false, his_water: 0, his_free: 5,
  my_water: 12, my_free: 3, yd: 4.2, why: 'Owenheal has 0 drinks (< 2), it has 12 (keeps 4)' }, 'frost', 'Owenfrost');
check('trade start', f.key === 'trade' && f.label === '交水' && f.cls === 'c-event' && f.text.includes(`开始给 Owenheal 水：4 瓶 ${W}`)
  && f.text.includes('拆叠') && f.text.includes('他有 0 瓶、5 格空') && f.text.includes('我有 12 瓶、3 格空') && f.text.includes('相距 4.2 码') && !/undefined/.test(f.text), f);
f = g({ trade: 'opened', id: 'Owenfrost-1', to: 'Owenheal', after_s: 2.0 }, 'frost', 'Owenfrost');
check('trade opened (giver)', f.text === 'Owenheal 开了交易窗口（2 秒）' && f.key === null, f);
f = g({ trade: 'offered', id: 'Owenfrost-1', to: 'Owenheal', name: W, count: 4, whole: true, after_s: 3.0 }, 'frost', 'Owenfrost');
check('trade offered', f.text.includes(`放进 4 瓶 ${W}（整叠）`) && f.text.includes('等 Owenheal 核对接受'), f);
f = g({ trade: 'done', id: 'Owenfrost-1', to: 'Owenheal', name: W, count: 4, after_s: 6.0 }, 'frost', 'Owenfrost');
check('trade done (giver)', f.key === 'trade' && f.text === `成交：给了 Owenheal 4 瓶 ${W}（用时 6 秒）`, f);
for (const [kind, why, step, txt] of [['cancel', 'fight', 'offered', '交水取消：进入战斗'], ['timeout', 'open_timeout', 'opening', '交水超时：10 秒没开窗'],
  ['cancel', 'check_failed', 'offered', '自己这边核对没过'], ['cancel', 'declined', 'offered', '收方没接受'], ['timeout', 'timeout', 'accepted', '20 秒没成交']]) {
  f = g({ trade: kind, id: 'Owenfrost-1', to: 'Owenheal', name: W, count: 4, after_s: 5.0, why, detail: 'x', step, failures: 2, retry_in_s: 120 }, 'frost', 'Owenfrost');
  check(`trade ${kind}: ${why}`, f.key === 'trade' && f.cls === 'c-incident' && f.text.includes(txt) && f.text.includes('120 秒内不再给 Owenheal（连续第 2 次）')
    && !/undefined|open_timeout|check_failed|opening/.test(f.text), f);
}
for (const rule of ['after_gift', 'after_reset', 'backoff', 'main_walking', 'receiver_here', 'receiver_drinking', 'moving', 'distance', 'party_hp',
  'receiver_bags', 'item', 'spare', 'split', 'receiver_live']) {
  f = g({ trade: 'skip', to: 'Owenheal', rule, detail: 'd' }, 'frost', 'Owenfrost');
  check(`trade skip: ${rule}`, f.type === 'sys' && f.key === null && f.text.startsWith('想给 Owenheal 水但现在不给：') && !f.text.includes(rule) && !/undefined/.test(f.text), f);
}
f = g({ trade: 'seen', id: 'Owenfrost-1', from: 'Owenfrost', name: W, count: 4, step: 'opening', after_s: 0 });
check('trade seen (receiver)', f.text === `Owenfrost 要给我 4 瓶 ${W}` && f.who === 'Owenheal', f);
for (const [how, txt] of [['already', '服务器已经替双方开好'], ['interact', '对法师 interact 回去'], ['dry_run', '演练']]) {
  f = g({ trade: 'opened', id: 'Owenfrost-1', from: 'Owenfrost', how, after_s: 1.0 });
  check(`trade opened (receiver): ${how}`, f.text.includes(txt) && !/undefined/.test(f.text), f);
}
f = g({ trade: 'accepted', id: 'Owenfrost-1', from: 'Owenfrost', count: 4, how: 'now', after_s: 3.0 });
check('trade accepted (receiver)', f.text === '核对通过，已接受 Owenfrost 的水（4 瓶）', f);
f = g({ trade: 'declined', id: 'Owenfrost-1', from: 'Owenfrost', why: 'declined', step: 'accept', reasons: ['theirs_gold 1', 'theirs_count 5 > 4'], cancelled: true, error: 'declined: x', after_s: 3.0 });
check('trade declined (receiver)', f.key === 'trade' && f.cls === 'c-incident' && f.text.includes('核对没过') && f.text.includes('theirs_gold 1；theirs_count 5 > 4')
  && f.text.includes('交易已取消') && !f.text.includes('declined: x'), f);
f = g({ trade: 'declined', id: 'Owenfrost-1', from: 'Owenfrost', why: 'busy', step: 'open', error: 'in a trade with Owenblade', after_s: 1.0 }, 'paladin', 'Owenlight');
check('trade declined: someone else', f.text.includes('在和别人交易，没碰') && f.text.includes('开窗这一步') && f.text.includes('in a trade with Owenblade') && !f.text.includes('交易已取消'), f);
f = g({ trade: 'done', id: 'Owenfrost-1', from: 'Owenfrost', name: W, count: 4, after_s: 7.0 });
check('trade done (receiver)', f.text === `成交：收到 Owenfrost 的 4 瓶 ${W}（用时 7 秒）`, f);
f = g({ trade: 'end', id: 'Owenfrost-1', from: 'Owenfrost', why: 'fight', was: 'opened', after_s: 2.0 });
check('trade end (receiver)', f.text.includes('进入战斗') && f.text.includes('窗口已开') && f.key === null, f);
for (const [why, txt] of [['gone', '法师那边的单子没了'], ['done', '法师说成交了'], ['accept_transport', '连接出错'], ['timeout', '20 秒没成交']]) {
  f = g({ trade: 'end', id: 'Owenfrost-1', from: 'Owenfrost', why, was: 'accepted', unsure: why === 'accept_transport', after_s: 9.0 });
  check(`trade end (receiver): ${why}`, f.text.includes(txt) && f.text.includes('等成交') && !/gone|accept_transport|undefined/.test(f.text)
    && (why !== 'accept_transport' || f.text.includes('可能已经成交')), f);
}
for (const why of ['accept_closed', 'accept_transport', 'accept_status', 'accept_busy', 'accept_accept', 'accept_failed']) {
  f = g({ trade: 'cancel', id: 'Owenfrost-1', to: 'Owenheal', name: W, count: 4, after_s: 5.0, why, step: 'offered', failures: 1, retry_in_s: 60 }, 'frost', 'Owenfrost');
  check(`trade cancel: ${why}`, !f.text.includes(why) && f.text.includes('60 秒内不再给 Owenheal'), f);
}
f = g({ trade: 'cancel', id: 'Owenfrost-1', to: 'Owenheal', name: W, count: 4, after_s: 9.0, why: 'main_walking', detail: 'main 3 yd/s', step: 'accepted', given: 'unsure' }, 'frost', 'Owenfrost');
check('trade cancel after its accept: booked as given', f.text.includes('主力开始走') && f.text.includes('可能已经成交：按给了 4 瓶记账') && !/retry|undefined|连续第/.test(f.text), f);
for (const [res, txt] of [[{ ok: true, cancelled: 'now' }, '已取消交易'], [{ ok: false, error: 'transport: timeout' }, '取消失败（transport: timeout）'], [null, '演练']]) {
  f = g({ trade: 'stopped', id: 'Owenfrost-1', step: 'offered', with: 'Owenheal', result: res }, 'frost', 'Owenfrost');
  check(`trade stopped: ${txt}`, f.key === 'trade' && f.text.includes('守护退出时有交水在进行（和 Owenheal') && f.text.includes(txt), f);
}
f = g({ trade: 'file_error', error: 'ValueError: x', file: 'C:\\p\\data\\trade\\Owenfrost.json', text: '...' });
check('trade file error', f.cls === 'c-error' && f.key === 'error' && f.text.includes('Owenfrost.json') && !f.text.includes('data'), f);
f = g({ trade: 'start', dry_run: true, to: 'Owenheal', name: W, count: 4, split: true, his_water: 0, his_free: 5, my_water: 12, my_free: 3, yd: 4 }, 'frost', 'Owenfrost');
check('trade dry run', f.text.startsWith('【演练】开始给'), f);
for (const [by, member, txt] of [['Owenfrost/W_handoff/cancel', 'Owenfrost', '交水 › 取消交易'], ['Owenfrost/W_handoff/offer', 'Owenfrost', '交水 › 放水'],
  ['Owenfrost/W_handoff/accept', 'Owenfrost', '交水 › 核对后接受'], ['Owenfrost/W_handoff/confirm', 'Owenfrost', '交水 › 确认成交'],
  ['Owenfrost/W_handoff/wait', 'Owenfrost', '交水 › 等对方'], ['Owenfrost/B_out_of_combat/handoff', 'Owenfrost', '脱战 › 给水'],
  ['Owenheal/B_out_of_combat/W_handoff/open', 'Owenheal', '脱战 › 交水 › 开交易'], ['Owenheal/B_out_of_combat/W_handoff/wait', 'Owenheal', '脱战 › 交水 › 等对方'],
  ['Owenlight/W_handoff/accept', 'Owenlight', '交水 › 核对后接受']]) {
  f = g({ hold: by }, 'frost', member);
  check(`trade node ${by}`, f.text.includes(txt) && !/W_handoff|handoff|confirm/.test(f.text), f);
}
f = g({ action: { do: 'trade_offer', partner: '2137', item: 2136, count: 4, trade_id: 'Owenfrost-1', why: `water for Owenheal: 4 ${W}` }, by: 'Owenfrost/W_handoff/offer',
  result: { ok: true, tool: 'trade_offer', args: { item: 2136, count: 4 }, calls: [{ tool: 'trade_status', ok: true, reply: '{}' }], reply: 'OK queued tradeitem 2136', ms: 160 } }, 'frost', 'Owenfrost');
check('trade offer: the action line', f.label === '放水' && f.type === 'act' && f.text.includes('放进交易窗口：物品 2136 × 4（拆叠）') && f.text.includes('交水 › 放水')
  && f.parts.every((p) => !/undefined/.test(p.s)), f);
f = g({ action: { do: 'trade_accept_if', trade_id: 'x', expect: { partner: '2138', partner_name: 'Owenfrost', give: [], get: [{ item: 2136, name: W, count: 4 }] } },
  by: 'Owenheal/B_out_of_combat/W_handoff/accept', result: { ok: false, tool: 'trade_accept_if', why: 'declined', check: 'mismatch', reasons: ['theirs_gold 1'],
    cancelled: true, error: 'declined: theirs_gold 1', calls: [] } });
check('trade accept_if: a refusal', f.type === 'fail' && f.key === 'failed' && f.text.includes(`核对交易后接受（对方 Owenfrost；收 ${W} ≤ 4；给 无）`)
  && f.text.includes('declined: theirs_gold 1') && f.text.includes('脱战 › 交水 › 核对后接受'), f);
f = g({ action: { do: 'trade_open', target: '2137', trade_id: 'x' }, by: 'Owenfrost/B_out_of_combat/handoff', result: { ok: null, dry_run: true, tool: 'trade_open' } }, 'frost', 'Owenfrost');
check('trade open: dry run', f.text.includes('开交易 → #2137') && f.text.includes('演练，未发送'), f);
f = g({ action: { do: 'trade_cancel', partner: '2137', trade_id: 'x', why: 'water hand-off: fight (fight)' }, by: 'Owenfrost/W_handoff/cancel', result: { ok: true, cancelled: 'now' } }, 'frost', 'Owenfrost');
check('trade cancel: the action line', f.text.includes('取消交易 → #2137') && f.label === '取消交易', f);
f = g({ action: { do: 'trade_accept_if', step: 'confirm', trade_id: 'x', expect: { partner: '2137', partner_name: 'Owenheal', get: [], give: [{ item: 2136, name: W, count: 4 }] } },
  by: 'Owenfrost/W_handoff/confirm', result: { ok: false, why: 'closed', error: 'not in a trade' } }, 'frost', 'Owenfrost');
check('trade confirm: closed', f.text.includes(`收 无；给 ${W} ≤ 4；确认成交`), f);
// the under-water breath lines (decide/trees/breath.py)
f = g({ breath: 'notice', level: '提示', stage: 1, left_s: 57.8, max_s: 60, age_s: 0.2, swimming: true, no_air_s: 0, at: [1.2, 2, -12] });
check('breath notice: key event, stage 1 text', f.key === 'breath' && f.label === '呼吸' && f.cls === 'c-event' && f.who === 'Owenheal'
  && f.text.startsWith('【提示】在水下，无法呼吸') && f.text.includes('剩 57.8 秒（满 60 秒）') && f.text.includes('(1, 2, -12)') && !/undefined/.test(f.text), f);
f = g({ breath: 'important', level: '重要', stage: 2, from: 1, left_s: 29.8, max_s: 60, age_s: 0.2, swimming: true, no_air_s: 28, at: [0, 0, -12] });
check('breath important', f.cls === 'c-incident' && f.text.startsWith('【重要】') && f.text.includes('已憋气 28 秒') && !f.text.includes('好转'), f);
f = g({ breath: 'warning', level: '警告', stage: 3, from: 2, left_s: 19.8, max_s: 60, age_s: 0.2, swimming: true, no_air_s: 38, at: [0, 0, -12] });
check('breath warning: surfaces', f.cls === 'c-error' && f.text.startsWith('【警告】快溺水了') && f.text.includes('主动上浮'), f);
f = g({ breath: 'warning', level: '警告', stage: 3, again: true, how: 'up', sends: 2, risen_yd: 15, left_s: 14.8, max_s: 60, age_s: 0.2, no_air_s: 43, at: [0, 0, 3] });
check('breath warning again: progress', f.text.includes('还在憋气') && f.text.includes('原地垂直往上') && f.text.includes('已发 2 次') && f.text.includes('升了 15 码'), f);
f = g({ breath: 'surface', how: 'air', why: 'no_progress', from: [10, 0, -15], to: [30, 0, 1], left_s: 12, progress_yd: 0, air_age_s: 6 });
check('breath surface: way changed', f.key === 'breath' && f.text.includes('3 秒没往上走') && f.text.includes('回到最后能呼吸的点') && f.text.includes('(30, 0, 1)')
  && f.text.includes('只走了 0 码') && f.text.includes('6 秒前待过') && !/undefined/.test(f.text), f);
f = g({ breath: 'surface', how: 'up', why: 'refused', from: [10, 0, -15], to: [10, 0, 15], left_s: 14, error: 'ERR move: not started — no route' });
check('breath surface: refused', f.text.includes('服务器拒绝了上一步') && f.text.includes('no route'), f);
f = g({ breath: 'ok', no_air_s: 12, low_s: 13.8, surfaced: true, sends: 1, risen_yd: 10.5, left_s: 20, at: [0, 0, 0.5] });
check('breath ok', f.cls === 'c-event' && f.text.includes('能呼吸了') && f.text.includes('最少剩 13.8 秒') && f.text.includes('升了 10.5 码'), f);
f = g({ breath: 'ok', no_air_s: 5, low_s: 50, surfaced: false, sends: 0, risen_yd: null, left_s: null, at: null });
check('breath ok without surfacing', f.text.includes('没用上浮') && !/undefined|null/.test(f.text), f);
f = g({ breath: 'notice', level: '提示', stage: 1, from: 3, left_s: 169.8, max_s: 180, age_s: 0.2, no_air_s: 2, at: [0, 0, -10], dry_run: true });
check('breath stage going down, dry run', f.text.startsWith('【演练】【提示】') && f.text.includes('从警告好转'), f);
f = g({ breath: 'log_error', event: 'ok', error: 'TypeError: x' });
check('breath log error', f.cls === 'c-error' && f.text.includes('不影响决策'), f);
// small-3 item 3 (decide/gate.py transport's note): its own bar draining aboard a transport, once an episode, nothing done
f = g({ breath: 'aboard', gate: 'transport', level: '提示', stage: 1, left_s: 48.5, max_s: 60, age_s: 0.5, swimming: true, at: [6401.2, 783.9, -2.2], src: 5800 }, 'paladin', 'Owenlight');
check('breath aboard: a 水下呼吸 key event of the member', f.key === 'breath' && f.who === 'Owenlight' && f.label === '呼吸' && f.cls === 'c-error', f);
check('breath aboard text', f.text === '【船上】在交通工具上无法呼吸（提示）：剩 48.5 秒（满 60 秒），在 (6401, 784, -2)；在船、电车上守护只观察、不动作（不能移动），这一次只记这一条', f);
f = g({ breath: 'aboard', dry_run: true }, 'rogue', 'Owenblade');
check('breath aboard without its numbers, dry run', f.text.startsWith('【演练】【船上】在交通工具上无法呼吸：') && !/undefined|null/.test(f.text), f);
f = g({ hold: 'Owenheal/A_breath' });
check('breath hold node translated', f.text.includes('上浮换气'), f);
f = g({ action: { do: 'move', pos: [10, 0, 15], why: 'breath 15 s left: surface (up)' }, by: 'Owenheal/A_breath', result: { ok: true, tool: 'move_to', ms: 40 } });
check('breath move action', f.label === '上浮换气' && f.text.includes('移动到 (10, 0, 15)'), f);
// W1-W3 (decide/trees/breath.py TABLE, 2026-12-09, Supervisor msg_9405d7109706): the case rows, the new line kinds
f = g({ breath: 'stuck', still_s: 10, moved_yd: 0, left_s: 55.8, stage: 1, at: [-777.6, -280.8, 12.6] });
check('breath stuck (W3)', f.key === 'breath' && f.cls === 'c-incident' && f.text.startsWith('【水下卡住】10 秒只动了 0 码')
  && f.text.includes('不再重发跟随') && f.text.includes('提前上浮') && f.text.includes('(-778, -281, 13)') && !/undefined|null/.test(f.text), f);
f = g({ breath: 'unfollow', early: true, following: true, left_s: 29.8, at: [-777.6, -280.8, 12.6] });
check('breath unfollow, early (W1, W3)', f.key === 'breath' && f.text.startsWith('上浮前先停跟随（卡住提前）') && f.text.includes('剩 29.8 秒')
  && !f.text.includes('不知道'), f);
f = g({ breath: 'unfollow', early: false, following: false, left_s: 19.8, at: [0, 0, -12] });
check('breath unfollow without a known follow', !f.text.includes('卡住提前') && f.text.includes('守护不知道有跟随，照样停'), f);
f = g({ breath: 'surface', how: 'up', why: 'first', early: true, from: [-777.6, -280.8, 12.6], to: [-777.6, -280.8, 42.6], left_s: 28.8 });
check('breath surface first, early', f.text.includes('开始上浮（卡住提前） → 原地垂直往上'), f);
f = g({ breath: 'surface', how: 'shore', why: 'no_progress', from: [-777.6, -280.8, 12.6], to: [-764, -311, 16], left_s: 25.8,
  progress_yd: 0, skipped: { air: 'here' }, to_ref: { source: 'main', member: 'Owentank', yd: 33.3 } });
check('breath surface to the shore: the main (W2)', f.text.includes('3 秒没往上走、也没靠近') && f.text.includes('去岸上（不在水里的点）（主力 Owentank 站的位置，33.3 码）')
  && f.text.includes('(-764, -311, 16)') && f.text.includes('跳过 回到最后能呼吸的点（就在脚下）') && !/undefined|null/.test(f.text), f);
f = g({ breath: 'surface', how: 'shore', why: 'no_progress', from: [5, 0, -10], to: [22, 0, 1], left_s: 12, progress_yd: 0.2,
  skipped: { air: 'here' }, to_ref: { source: 'own_dry', yd: 20.2, age_s: 14 } });
check('breath surface to the shore: its own dry point', f.text.includes('自己 14 秒前待过、不在水里的点，20.2 码'), f);
f = g({ breath: 'surface', how: 'up', why: 'no_progress', from: [10, 0, -15], to: [10, 0, 15], left_s: 7, progress_yd: 0, skipped: { shore: 'none' } });
check('breath surface: a way skipped', f.text.includes('跳过 去岸上（不在水里的点）（没有）'), f);
f = g({ breath: 'ok', no_air_s: 45, low_s: 21.8, surfaced: true, sends: 3, how: 'shore', early: true, risen_yd: 3.4, left_s: 22, at: [-764, -311, 16] });
check('breath ok after an early surfacing', f.text.includes('主动上浮（卡住提前）') && f.text.includes('最后是去岸上'), f);
for (const [row, text] of [['unfollow', '上浮前先停跟随'], ['surface_first', '开始上浮'], ['surface_refused', '被拒：换下一种'],
  ['surface_wait', '上浮中：等 3 秒'], ['surface_unjudged', '上浮中：读数太旧，照原样重发'],
  ['surface_there', '到了那个点：等到了以后读的呼吸条再判'], ['surface_stalled', '没进展：换下一种'],
  ['surface_on', '上浮中：照原样重发']]) {
  f = g({ hold: `Owenheal/A_breath/${row}` });
  check(`breath row ${row} named`, f.text.includes(`上浮换气 › ${text}`), f);
}
f = g({ action: { do: 'stop_follow', why: 'breath 30 s left (stuck under water): stop following, then surface' }, by: 'Owenfrost/A_breath/unfollow',
  result: { ok: true, tool: 'stop_follow', ms: 30 } }, 'frost', 'Owenfrost');
check('breath stop_follow action', f.label === '上浮前先停跟随', f);
f = g({ action: { do: 'move', pos: [-764, -311, 16], why: 'breath 26 s left: surface (shore)' }, by: 'Owenheal/A_breath/surface_stalled',
  result: { ok: true, tool: 'move_to', ms: 40 } });
check('breath shore move action', f.label === '没进展：换下一种' && f.text.includes('移动到 (-764, -311, 16)'), f);
// the fix round of review-breath-w1-w5-20261209: the two shore ways (item 1), the follow wait after surfacing (item 2),
// stuck only out of a fight (item 6)
f = g({ breath: 'surface', how: 'shore_main', why: 'no_progress', from: [-777.6, -280.8, 12.6], to: [-780, -280, 20], left_s: 25.8,
  progress_yd: 0, to_ref: { source: 'main', member: 'Owentank', yd: 7.8 }, skipped: { air: 'here' } });
check('breath surface: the main\'s place (shore_main)', f.text.includes('去主力站的位置（不在水里）（主力 Owentank 站的位置，7.8 码）')
  && f.text.includes('跳过 回到最后能呼吸的点（就在脚下）'), f);
f = g({ breath: 'surface', how: 'shore_own', why: 'no_progress', from: [-777.6, -280.8, 12.6], to: [-786, -280, 17], left_s: 22.8,
  progress_yd: 0, to_ref: { source: 'own_dry', yd: 9.5, age_s: 40 } });
check('breath surface: its own way in (shore_own)', f.text.includes('去自己待过的岸边点（不在水里）（自己 40 秒前待过、不在水里的点，9.5 码）'), f);
f = g({ breath: 'surface', how: 'up', why: 'no_progress', from: [0, 0, -10], to: [0, 0, 20], left_s: 7, progress_yd: 0,
  skipped: { shore_main: 'none', shore_own: 'none' } });
check('breath surface: both shore ways skipped', f.text.includes('跳过 去主力站的位置（不在水里）（没有）、去自己待过的岸边点（不在水里）（没有）'), f);
f = g({ breath: 'ok', no_air_s: 32, low_s: 28.8, surfaced: true, sends: 1, how: 'up', early: true, risen_yd: 3.9, left_s: 29,
  at: [-777.6, -280.8, 16.5], follow_wait: true });
check('breath ok with the follow wait', f.text.includes('出水之前不发服务器跟随') && f.text.includes('最后是原地垂直往上'), f);
f = g({ breath: 'ok', no_air_s: 5, low_s: 50, surfaced: false, sends: 0, risen_yd: null, left_s: 50, at: [0, 0, 0], follow_wait: false });
check('breath ok without the follow wait', !f.text.includes('出水之前'), f);
f = g({ breath: 'dry', after_s: 12.5, walks: 1, at: [-779, -296, 19] });
check('breath dry: the follow is back', f.key === 'breath' && f.cls === 'c-event' && f.text.startsWith('出水了')
  && f.text.includes('等了 12.5 秒，期间走向主力 1 次') && f.text.includes('(-779, -296, 19)'), f);
f = g({ breath: 'stuck', still_s: 10, moved_yd: 0, left_s: 55.8, stage: 1, at: [0, 0, -20] });
check('breath stuck says out of a fight or in a travel hold', f.text.includes('脱战或赶路不还手时') && !f.text.includes('只在脱战时'), f);
// W6a item 4 (review-breath-w6a-20261209): stuck under a main that breathes on the surface above: surfacing from stage 1 (main_up)
check('breath stuck says a main above does not wait for 30 s, only with the switch on', f.text.includes('开关 breath_main_above 打开时，主力在它上面的水面能呼吸就不等 30 秒'), f);
check('the breath key tip names the switch breath_main_above, default off', R.KEY_TIP.breath.includes('开关 breath_main_above 打开时（默认关）'), R.KEY_TIP.breath);
f = g({ breath: 'unfollow', early: true, main_up: true, following: false, left_s: 47.8, at: [0, 0, -10] });
check('breath unfollow, early under a main above (main_up)', f.text.startsWith('上浮前先停跟随（卡住提前：主力在上面的水面能呼吸）') && f.text.includes('剩 47.8 秒'), f);
f = g({ breath: 'surface', how: 'up', why: 'first', early: true, main_up: true, from: [0, 0, -10], to: [0, 0, 20], left_s: 46.8 });
check('breath surface first under a main above', f.text.includes('开始上浮（卡住提前：主力在上面的水面能呼吸） → 原地垂直往上'), f);
f = g({ breath: 'ok', no_air_s: 13, low_s: 46.8, surfaced: true, sends: 1, how: 'up', early: true, main_up: true, risen_yd: 3, left_s: 47, at: [0, 0, -7] });
check('breath ok after a main_up surfacing', f.text.includes('主动上浮（卡住提前：主力在上面的水面能呼吸）'), f);
f = g({ action: { do: 'move', pos: [-780, -300, 20], why: 'just surfaced: walk to Owentank 20 yd (no follow until out of the water)' },
  by: 'Owenheal/B_out_of_combat/follow_main', result: { ok: true, tool: 'move_to', ms: 40 } });
check('the walk to the main after surfacing', f.text.includes('移动到 (-780, -300, 20)') && f.text.includes('脱战'), f);
// small-4 A (decide/trees/breath.py, Supervisor msg_5486c43a8f97, 2026-12-10 Duskwood): a dry point 8 yd off first, up at
// most once, then air and any dry point; none: no way known
f = g({ breath: 'surface', how: 'dry_own', why: 'first', early: true, from: [-10999.7, 531.5, 19.2], to: [-10985.8, 533.3, 20.4], left_s: 28.5,
  reach_yd: 85, to_ref: { source: 'own_dry', yd: 14.1, yd_2d: 14, age_s: 35.2 } });
check('breath surface: its own way in first (dry_own)', f.text.includes('开始上浮（卡住提前） → 去自己来路上的干地（自己 35.2 秒前待过、不在水里的点，14.1 码，水平 14 码）')
  && f.text.includes('剩的气够游 85 码') && !/undefined|null/.test(f.text), f);
f = g({ breath: 'surface', how: 'dry_member', why: 'refused', from: [5, 0, -10], to: [-20, 0, 2], left_s: 16.8, reach_yd: 42.6,
  to_ref: { source: 'member', member: 'Owenlight', yd: 27.7, yd_2d: 25 }, skipped: { dry_own: 'failed' }, error: 'ERR move: no route' });
check('breath surface: a member on dry ground (dry_member)', f.text.includes('去站在干地上的队友那里（Owenlight 站在干地上，27.7 码，水平 25 码）')
  && f.text.includes('跳过 去自己来路上的干地（试过不行）'), f);
f = g({ breath: 'surface', how: 'dry_main', why: 'first', from: [5, 0, -10], to: [30, 0, 1], left_s: 17.8, reach_yd: 46.3,
  to_ref: { source: 'main_dry', member: 'Owentank', yd: 27.3, yd_2d: 25, age_s: 3 }, skipped: { dry_own: 'none', dry_member: 'none' } });
check('breath surface: the main\'s way in (dry_main)', f.text.includes('去主力来路上的干地（主力 Owentank 3 秒前待过、不在水里的点，27.3 码，水平 25 码）')
  && f.text.includes('跳过 去自己来路上的干地（没有）、去站在干地上的队友那里（没有）'), f);
f = g({ breath: 'surface', how: 'up', why: 'first', from: [0, 0, -10], to: [0, 0, 20], left_s: 17.8, reach_yd: 46.3,
  skipped: { dry_own: 'near', dry_member: 'far', dry_main: 'none' } });
check('breath surface: up only when no dry point qualifies', f.text.includes('原地垂直往上') && f.text.includes('都在正上方，水平不到 8 码')
  && f.text.includes('剩的气游不到'), f);
f = g({ breath: 'surface', how: 'air', why: 'no_progress', from: [10, 0, -15], to: [30, 0, 1], left_s: 6.8, progress_yd: 0, again: true,
  skipped: { dry_own: 'none', dry_member: 'none', dry_main: 'none', up: 'tried' } });
check('breath surface: all failed, again; up tried once', f.text.includes('知道的点都试过了，再试一遍') && f.text.includes('原地垂直往上（高 30 码）（已经试过一次）'), f);
f = g({ breath: 'surface', how: 'dry_any', why: 'no_progress', from: [5, 0, -10], to: [10, 0, 1], left_s: 15.8, reach_yd: 39,
  to_ref: { source: 'main_dry', member: 'Owentank', yd: 12.1, yd_2d: 5, age_s: 4 } });
check('breath surface: any dry point at another x, y (dry_any)', f.text.includes('去知道的任何一个干地（不在正上方）（主力 Owentank 4 秒前待过'), f);
// review-small4-followup-20261210 medium 2: the air point out of reach, the last way when nothing else is known
f = g({ breath: 'surface', how: 'air_far', why: 'no_progress', from: [62, 0, 19.2], to: [2, 0, 19.6], left_s: 15.8, reach_yd: 39.4,
  progress_yd: 0, air_age_s: 4.2, skipped: { dry_own: 'none', dry_member: 'none', dry_main: 'none', up: 'tried', air: 'far', dry_any: 'none' } });
check('breath surface: the air point out of reach, last (air_far)', f.text.includes('3 秒没往上走、也没靠近 → 回到最后能呼吸的点（算着游不到，但没有别的点了），从 (62, 0, 19) 到 (2, 0, 20)')
  && f.text.includes('回到最后能呼吸的点（剩的气游不到）') && !/undefined|null/.test(f.text), f);
// Supervisor msg_8cbe952e2525: the air point of another map (or of one not known) is skipped "map"
f = g({ breath: 'surface', how: 'none', why: 'no_progress', from: [-3925.3, -576.9, -11.7], left_s: 25.8,
  skipped: { dry_own: 'none', dry_member: 'none', dry_main: 'none', up: 'tried', air: 'map', dry_any: 'none', air_far: 'map' } });
check('breath surface: the air point of another map', f.text.includes('回到最后能呼吸的点（在别的地图上（或不知道是哪张图））')
  && f.text.includes('（在别的地图上（或不知道是哪张图））') && !/undefined|null|NaN/.test(f.text), f);
f = g({ breath: 'ok', no_air_s: 22, low_s: 4, surfaced: true, sends: 5, how: 'air_far', early: false, risen_yd: 0.4, left_s: null, at: [2, 0, 19.6] });
check('breath ok after air_far', f.text.includes('最后是回到最后能呼吸的点（算着游不到，但没有别的点了）'), f);
check('the breath key tip: the air point out of reach last', R.KEY_TIP.breath.includes('任何一个不在正上方的干地，最后才是游不到的回气点'), R.KEY_TIP.breath);
f = g({ breath: 'surface', how: 'none', why: 'no_progress', from: [0, 0, -10], to: null, left_s: 15.8, reach_yd: 39,
  skipped: { dry_own: 'none', dry_member: 'none', dry_main: 'none', up: 'tried', air: 'none', dry_any: 'none' } });
check('breath surface: no way known, it waits and looks again', f.cls === 'c-incident' && f.text.includes('没有知道的出水点') && f.text.includes('每 3 秒再找')
  && !/undefined|null|\(\)/.test(f.text), f);
f = g({ breath: 'surface', how: 'dry_member', why: 'found', from: [0, 0, -10], to: [10, 0, -6], left_s: 9.8, reach_yd: 17.4,
  to_ref: { source: 'member', member: 'Owenlight', yd: 10.8, yd_2d: 10 } });
check('breath surface: a way found after none', f.text.includes('找到了出水点 → 去站在干地上的队友那里'), f);
f = g({ breath: 'ok', no_air_s: 34, low_s: 25.8, surfaced: true, sends: 1, how: 'dry_own', early: true, risen_yd: 0.8, left_s: null, at: [-10985.8, 533.3, 20] });
check('breath ok after a dry way', f.text.includes('最后是去自己来路上的干地'), f);
check('the breath key tip: a dry point first, up at most once', R.KEY_TIP.breath.includes('先去水平 8 码外、剩的气游得到的干地') && R.KEY_TIP.breath.includes('一次憋气最多试一次'), R.KEY_TIP.breath);
// small-4 B (Supervisor msg_5486c43a8f97, 2026-12-10 08:40:49): just surfaced, no follow back into the water while the main swims
f = g({ breath: 'ok', no_air_s: 33, low_s: 26.8, surfaced: true, sends: 1, how: 'dry_own', early: true, risen_yd: 0.8, left_s: null,
  at: [-10985.8, 533.3, 20], follow_wait: true, main_wet: true });
check('breath ok while the main is in the water', f.text.includes('主力还在水里：不跟随、不走向主力，先上岸等它出水') && !f.text.includes('离主力远了'), f);
f = g({ breath: 'ashore', to: [-10977, 534.5, 24], source: 'own_dry', yd: 9.7, main: 'Owentank', at: [-10985.8, 533.3, 20] });
check('breath ashore: onto its own dry point', f.key === 'breath' && f.cls === 'c-event'
  && f.text.startsWith('浮上来了，主力 Owentank 还在水里：不跟随、不走向主力，先上岸：走到自己待过的干地 (-10977, 535, 24)（9.7 码）'), f);
f = g({ breath: 'ashore', to: [25, 5, 3], source: 'member', member: 'Owenlight', yd: 18, main: 'Owentank', at: [8, 0, 0] });
check('breath ashore: to a member on dry ground', f.text.includes('走到站在干地上的 Owenlight 那里 (25, 5, 3)（18 码）'), f);
// wow commander 2026-12-13 msg_5fc309f1d59c (2): under water, the main on dry ground 5+ yd above: no follow
f = g({ breath: 'no_follow_high', main: 'Owentank', up_yd: 17.3, left_s: 57.5, to: [-3896, -596.4, 5.6], source: 'member', member: 'Owenlight', yd: 17.4, at: [-3895, -594, -11.5] });
check('breath no_follow_high: to a member on dry ground', f.key === 'breath' && f.cls === 'c-event'
  && f.text.startsWith('在水下掉气，主力 Owentank 在干地上、高 17.3 码：不跟随，走到站在干地上的 Owenlight 那里 (-3896, -596, 6)（17.4 码）；剩 57.5 秒气'), f);
f = g({ breath: 'no_follow_high', main: 'Owentank', up_yd: 17, left_s: 57.5, to: null, skipped: { dry_own: 'none', dry_member: 'high', dry_main: 'high' }, at: [0, 0, -11.5] }, 'frost', 'Owenfrost');
check('breath no_follow_high: no dry point', f.text.includes('没有能游到的干地点：原地不动，等上浮；剩 57.5 秒气；跳过') && !/undefined|null/.test(f.text), f);
// commander msg_39a7304723dc (3): a run of ashore lines folds ×N, past the move rows between them
{
  const T2 = (sec) => `2026-12-13T17:59:${String(sec).padStart(2, '0')}.00Z`;
  const row = (rec, sec, k) => ({ ...R.format({ raw: '', rec: { t: T2(sec), ...rec }, daemon: 'heal', member: 'Owenheal' }), member: 'Owenheal', seq: k });
  const ash = (sec, to, k) => row({ breath: 'ashore', to, source: 'own_dry', yd: 3, main: 'Owentank', at: [0, 0, 0] }, sec, k);
  const mv = (sec, to, k) => row({ action: { do: 'move', pos: to, why: 'just surfaced, Owentank in the water: onto dry ground (own_dry)' },
    by: 'Owenheal/B_out_of_combat/follow_main', result: { ok: true, tool: 'move_to', ms: 40 } }, sec, k);
  const A = [-11046.3, 537.2, 21.3]; const B = [-11038.3, 548.9, 22.3];
  for (const gap of [0, 15]) {
    const place = R.placer(true, gap);
    const out = [];
    let k = 0;
    for (const [sec, to] of [[13, B], [14, A], [16, B], [17, A], [18, B], [19, A], [21, B]]) {
      for (const r of [mv(sec, to, ++k), ash(sec, to, ++k)]) { const p = place(r); if (!p.merged && !p.absorbed) out.push(p.group); }
    }
    const ashore = out.filter((x) => x.f.foldAs);
    check(`breath ashore folds ×7 (gap ${gap})`, ashore.length === 1 && ashore[0].count === 7 && ashore[0].lastF.text.includes('(-11038, 549, 22)'), out.map((x) => [x.f.label, x.count]));
  }
  const other = R.format({ raw: '', rec: { t: T2(30), breath: 'shore_wait', main: 'Owentank', after_s: 4, at: [0, 0, 0] }, daemon: 'heal', member: 'Owenheal' });
  check('breath shore_wait does not fold as ashore', !other.foldAs && !other.sig, other);
}
// msg_7aad48169489 (1): stuck at stage 1 in shallow water
f = g({ breath: 'unfollow', early: true, following: true, left_s: 49.6, at: [-11049.4, 522.4, 19.3], shallow: { air_yd: 4.7, air_dz: 0.2, air_age_s: 11 } });
check('breath unfollow shallow', f.text.includes('（浅水卡住提前，11 秒前在 4.7 码外能呼吸）'), f);
f = g({ breath: 'ok', no_air_s: 12, low_s: 48, surfaced: true, sends: 1, how: 'dry_own', early: true, shallow: true, risen_yd: 0, left_s: null, at: [0, 0, 0] });
check('breath ok shallow', f.text.includes('浅水卡住提前') && !/undefined|null|\[object/.test(f.text), f);
// commander msg_c80c16075d5c (2): the rogue's C4_threat stands and fights after 2 moves in 3 s
f = g({ spot: 'hold', rule: 'C4_threat', why: 'Jungle Stalker on me', mob: 'Jungle Stalker', moves: 2, window_s: 3, hold_s: 5, hp: 95, at: [-12965.8, 235.2, 18.8] }, 'rogue', 'Owenblade');
check('spot hold', f.key === 'spot' && f.text.includes('3 秒内已经换位 2 次：原地打 5 秒（交给坦克嘲讽），之后才再走位') && f.text.includes('自己血量 95%') && !/undefined|null/.test(f.text), f);
f = g({ breath: 'shore_wait', main: 'Owentank', after_s: 4, at: [-10977, 534.5, 24] });
check('breath shore_wait', f.key === 'breath' && f.text.startsWith('上岸了，主力 Owentank 还在水里：在岸上等它出水再跟随（浮上来 4 秒）'), f);
f = g({ breath: 'dry', after_s: 44, walks: 0, at: [-10977, 534.5, 24], main_wait_s: 38, ashore_walks: 1 });
check('breath dry after a wait ashore', f.text.startsWith('出水了（不在水里，呼吸条没了或满了，主力也出水了）') && f.text.includes('在岸上等主力出水 38 秒')
  && f.text.includes('上岸走了 1 次'), f);
f = g({ action: { do: 'move', pos: [-10977, 534.5, 24], why: 'just surfaced, Owentank in the water: onto dry ground (own_dry)' },
  by: 'Owenheal/B_out_of_combat/follow_main', result: { ok: true, tool: 'move_to', ms: 40 } });
check('the step ashore', f.text.includes('移动到 (-10977, 535, 24)') && f.text.includes('脱战'), f);
check('the breath key tip: wait ashore for a main in the water', R.KEY_TIP.breath.includes('主力还在水里时不跟随、不走向主力，先上岸，在岸上等主力出水再跟'), R.KEY_TIP.breath);
// Supervisor msg_a7f6798a3bf4 (2): the wait's key event after 60 s (decide/trees/breath.py _main_wait)
f = g({ breath: 'main_wait', main: 'Owentank', wait_s: 60, main_yd: 22.1, main_at: [-2, 0, 0], at: [20, 0, 2], ashore: true, n: 1 });
check('breath main_wait ashore: a key event', f.key === 'breath' && f.cls === 'c-incident' && f.who === 'Owenheal'
  && f.text.startsWith('【等主力出水】Owenheal 在岸上等主力 Owentank 出水，已等 60 秒（离主力 22.1 码）') && f.text.includes('第 1 次提醒'), f);
f = g({ breath: 'main_wait', main: 'Owentank', wait_s: 120, main_yd: null, main_at: null, at: null, ashore: false, n: 2 }, 'frost', 'Owenfrost');
check('breath main_wait floating, no main position', f.text.startsWith('【等主力出水】Owenfrost 浮在水面（没有上岸的点）等主力 Owentank 出水，已等 120 秒：')
  && !/undefined|null/.test(f.text), f);
// review-small4-20261210 low 4 (Supervisor msg_ce1b1a40d89b): a dry point more than 4 yd above it does not count; a point
// where a teammate stands now 8 yd (Supervisor msg_b573c176f050 (1) / msg_f00e1f36899d, review-small4-followup-20261210 low 3)
f = g({ breath: 'surface', how: 'dry_member', why: 'first', from: [30, -2, 19.2], to: [30, 30, 20], left_s: 18.8, reach_yd: 49.9,
  to_ref: { source: 'member', member: 'Owenlight', yd: 32, yd_2d: 32 }, skipped: { dry_own: 'high' } });
check('breath surface: a dry point too high skipped', f.text.includes('跳过 去自己来路上的干地（比自己高 4 码以上（桥面这种））'), f);
f = g({ breath: 'surface', how: 'up', why: 'first', from: [5, 0, -2], to: [5, 0, 28], left_s: 18.8, reach_yd: 49.9,
  skipped: { dry_own: 'high', dry_member: 'high', dry_main: 'high' } });
check('breath surface: a teammate\'s point more than 8 yd up', f.text.includes('跳过 去自己来路上的干地（比自己高 4 码以上（桥面这种））、去站在干地上的队友那里（队友站的点比自己高 8 码以上）、去主力来路上的干地（比自己高 4 码以上（桥面这种））'), f);
check('the breath key tip: at most 4 yd up, a teammate\'s point 8', R.KEY_TIP.breath.includes('剩的气游得到的干地（最多比自己高 4 码，队友正站着的点 8 码）'), R.KEY_TIP.breath);
check('the breath key tip: the wait\'s key event every 60 s', R.KEY_TIP.breath.includes('等满 60 秒记一条关键事件，之后每 60 秒最多再记一条'), R.KEY_TIP.breath);
f = g({ observe: 'end', was: 'transport', after_s: 40 });
check('off the transport keeps memory', f.key === null && f.text.includes('下了交通工具') && f.text.includes('记忆保留'), f);
f = g({ follow: 'stop', why: 'guard_stopped', result: { ok: true, tool: 'stop_follow', ms: 40 } });
check('stop follow at exit', f.label === '跟随' && f.text.includes('成功'), f);
f = g({ follow: 'stop', why: 'guard_stopped', result: { ok: false, error: 'TimeoutError: timed out', why: 'transport' } });
check('stop follow failed', f.type === 'fail' && f.text.includes('TimeoutError'), f);
f = g({ follow: 'kept', why: '旧 teamfight 脚本在运行，退出时不发 stop_follow' });
check('follow kept', f.text.includes('不发 stop_follow'), f);
f = g({ marks_error: 'ValueError: not a JSON object', file: 'C:/p/data/marks/Owenblade.json', text: '这个标记文件读不了' });
check('marks error', f.key === 'error' && f.text.includes('Owenblade.json'), f);
f = g({ spellbook: 'updated', new: ['Heal Rank 2'], spells: 32 });
check('spellbook update', f.text.includes('Heal Rank 2') && f.text.includes('32'), f);
f = g({ round_error: 'KeyError: x', count: 1, at: ['runner.py:200 run', 'healer.py:12 pick'] });
check('round error frames', f.text.includes('runner.py:200 run → healer.py:12 pick'), f);
// a stage of module 2 that raised (common/pipeline.py, Supervisor msg_9e5b77e04755): off for that round, the files written
f = g({ stage_error: 'travel', error: 'TypeError: boom', at: ['pipeline.py:120 process', 'travel.py:150 step'], state: 'hold', ts: 1005, seq: 6, count: 1, failing_s: 0 }, 'common', null);
check('stage error: travel, first line', f.key === 'error' && f.type === 'fail' && f.label === '错误' && f.who === null
  && f.text === '赶路不还手出错：本轮不还手关掉、照常打，其余照常写给五个守护；下一轮从头判断（出错时不还手中）：TypeError: boom @ pipeline.py:120 process → travel.py:150 step', f);
f = g({ stage_error: 'travel', error: 'TypeError: boom', at: [], state: 'idle', ts: 1065, seq: 13, count: 8, failing_s: 60 }, 'common', null);
check('stage error: travel, a minute later with the count', f.key === 'error'
  && f.text === '赶路不还手出错：本轮不还手关掉、照常打，其余照常写给五个守护；下一轮从头判断：TypeError: boom（连续第 8 轮、60 秒，每分钟记一条）', f);
f = g({ stage_error: 'retreat', error: "KeyError: 'x'", at: ['retreat.py:300 step'], state: 'retreat', ts: 1005, seq: 6, count: 1, failing_s: 0 }, 'common', null);
check('stage error: retreat', f.key === 'error' && f.text === "大撤退出错：本轮不撤退，其余照常写给五个守护；下一轮从头判断（出错时撤退中）：KeyError: 'x' @ retreat.py:300 step", f);
f = g({ stage_error: 'trail', error: 'ValueError: bad point', at: [], members: { Owenfrost: 'ValueError: bad point' }, ts: 1005, seq: 6, count: 1, failing_s: 0 }, 'common', null);
check('stage error: trail, who', f.key === 'error' && f.who === 'Owenfrost' && f.text === '来路记录出错：本轮没记 Owenfrost 的点（原来的点留着），其余照常写给五个守护：ValueError: bad point', f);
f = g({ stage_error: 'trail', error: "KeyError: 'heal'", at: ['pipeline.py:117 process'], members: { Owenheal: "KeyError: 'heal'", Owenfrost: 'ValueError: bad point' }, ts: 1005, seq: 6, count: 1, failing_s: 0 }, 'common', null);
check('stage error: trail, two members with their own errors', f.who === 'Owenheal'
  && f.text === "来路记录出错：本轮没记 Owenheal、Owenfrost 的点（原来的点留着），其余照常写给五个守护：Owenheal KeyError: 'heal'；Owenfrost ValueError: bad point", f);
f = g({ stage_ok: 'travel', count: 9, failing_s: 62, ts: 1067, seq: 15 }, 'common', null);
check('stage ok: in the full pane, not a key event (as the collector\'s 恢复读取)', f.key === null && f.type === 'event' && f.label === '恢复' && f.text === '赶路不还手恢复正常（之前连续 9 轮出错、62 秒）', f);
// stage 3b, a member's own map flipping back and forth (common/flips.py, Supervisor msg_1a21e54db47f D)
f = g({ map_flip: 'Owenfrost', text: '位置在两地来回跳，像传送没走完，建议炉石', maps: [90, 0], changes: 2, within_s: 1.0, window_s: 60, map: 90, pos: [-329.1, -3.2, -152.9] }, 'common', null);
check('map flip: a key event with the Supervisor\'s text', f.key === 'error' && f.type === 'event' && f.label === '位置' && f.who === 'Owenfrost'
  && f.text === 'Owenfrost 位置在两地来回跳，像传送没走完，建议炉石（1 秒内地图换了 2 次：90 ↔ 0；现在地图 90 (-329, -3, -153)；守护照常决策）', f);
// msg_41b8035e4b9a b: the shipped text (common/flips.py TEXT); the line above is an older line's text
f = g({ map_flip: 'Owenfrost', text: '位置在两地来回跳，像传送没走完，建议炉石（刚进出副本可忽略）', maps: [90, 0], changes: 2, within_s: 1.0, window_s: 60, map: 90, pos: [-329.1, -3.2, -152.9] }, 'common', null);
check('map flip: the text says an instance in-and-out can be ignored', f.key === 'error' && f.label === '位置'
  && f.text === 'Owenfrost 位置在两地来回跳，像传送没走完，建议炉石（刚进出副本可忽略）（1 秒内地图换了 2 次：90 ↔ 0；现在地图 90 (-329, -3, -153)；守护照常决策）', f);
f = g({ map_flip: 'Owenfrost', maps: [90, 0], changes: 2, within_s: 1.0, window_s: 60, map: 90, pos: [-329.1, -3.2, -152.9] }, 'common', null);
check('map flip: a line without text gets the shipped text', f.text.startsWith('Owenfrost 位置在两地来回跳，像传送没走完，建议炉石（刚进出副本可忽略）（1 秒内'), f);
f = g({ stage_error: 'map_flip', error: 'TypeError: boom', at: ['flips.py:40 step'], ts: 1005, seq: 6, count: 1, failing_s: 0 }, 'common', null);
check('stage error: map_flip', f.key === 'error' && f.text === '地图来回跳检查出错：本轮关掉这一步，其余照常写给五个守护：TypeError: boom @ flips.py:40 step', f);
f = g({ action: { do: 'cast', spell: 'Heal', target: '2136' }, by: 'Owenheal/C_fight/C4_heal',
  result: { ok: false, tool: 'cast', why: 'transport', error: 'transport: TimeoutError', tried: [{ spell: 'Heal', ok: false, why: 'transport' }] } });
check('transport failure shown', f.key === 'failed' && f.text.includes('连接出错'), f);

// ---- folding: repeated actions of one member merge, waits at the same node are absorbed
let seq = 0;
const row = (rec, sec, daemon = 'heal', member = 'Owenheal') => {
  const r = R.format({ raw: '', rec: { t: T(sec), ...rec }, daemon, member });
  r.daemon = daemon; r.member = member; r.seq = ++seq;
  return r;
};
const follow = (why, sec, member = 'Owenheal', daemon = 'heal') => row({ action: { do: 'follow', target: '2136', why },
  by: `${member}/B_out_of_combat/follow_main`, result: { ok: null, dry_run: true, tool: 'follow', ms: 0 } }, sec, daemon, member);
const hold = (sec, member = 'Owenheal', daemon = 'heal', node = 'B_out_of_combat/follow_main') => row({ hold: `${member}/${node}` }, sec, daemon, member);
function groups(rows, on = true, gap = 0) {
  const place = R.placer(on, gap);
  const out = [];
  for (const r of rows) { const p = place(r); if (!p.merged && !p.absorbed) out.push(p.group); }
  return out;
}
// the pattern of the real log: action, wait, action, wait ... of two members interleaved
let gs = groups([follow('10 yd', 1), follow('32 yd', 1, 'Owenfrost', 'frost'), hold(2), hold(2, 'Owenfrost', 'frost'), follow('9 yd', 4),
  follow('28 yd', 4, 'Owenfrost', 'frost'), hold(5), follow('11 yd', 7)]);
check('fold: one row per member', gs.length === 2, gs.map((x) => x.count));
check('fold: count, waits, time range, latest details', gs[0].count === 3 && gs[0].holds === 2 && gs[0].endT === T(7)
  && gs[0].lastF.text.includes('11 yd') && gs[1].count === 2 && gs[1].holds === 1, gs.map((x) => [x.count, x.holds, x.endT]));
check('fold off: every row', groups([follow('a', 1), hold(2), follow('b', 3)], false).length === 3);
const tgt = row({ action: { do: 'follow', target: '999' }, by: 'Owenheal/B_out_of_combat/follow_main', result: { ok: null, dry_run: true } }, 3);
check('fold: other target is a new row', groups([follow('a', 1), tgt]).length === 2);
const fail = row({ action: { do: 'follow', target: '2136' }, by: 'Owenheal/B_out_of_combat/follow_main', result: { ok: false, error: 'x' } }, 3);
check('fold: failure does not merge with success', groups([follow('a', 1), fail]).length === 2);
const sum = row({ summary: { seconds: 60, passes: 60, actions: 3 } }, 2);
gs = groups([follow('a', 1), sum, follow('b', 3)]);
check('fold: the minute summary does not end a run', gs.length === 2 && gs[0].count === 2, gs.map((x) => x.count));
gs = groups([follow('a', 1), hold(2, 'Owenheal', 'heal', 'C_fight/C6_nothing'), follow('b', 3)]);
check('fold: a wait at another node ends the run', gs.length === 3, gs.length);
const mv = (x, sec) => row({ action: { do: 'move', pos: [x, 0, 0] }, by: 'Owenheal/C_fight/C3_safe_spot', result: { ok: true, ms: 40 } }, sec);
gs = groups([mv(1, 1), mv(5, 2), mv(9, 3)]);
check('fold: moves to a changing spot merge', gs.length === 1 && gs[0].count === 3 && gs[0].lastF.text.includes('(9, 0, 0)'), gs.map((x) => x.count));
check('fold: key pane gap', groups([follow('a', 1), follow('b', 40)], true, 15).length === 2 && groups([follow('a', 1), follow('b', 10)], true, 15).length === 1);
check('fold: collector / common rows never fold', groups([row({ summary: { seconds: 60, rounds: 60 } }, 1, 'collector', null),
  row({ summary: { seconds: 60, rounds: 60 } }, 2, 'collector', null)]).length === 2);
{ // a row dropped past the cap takes no more repeats: the next one starts a new row
  const place = R.placer(true, 0);
  const first = place(follow('a', 1)).group;
  first.dead = true;
  check('fold: nothing folds into a dropped row', place(follow('b', 2)).merged === false);
}
{ // trail_cut: one line per member at one moment -> one row naming them all (commander msg_483546fe01a4 b1)
  const cut = (who, sec, back = [-3780.8, -4369.7, 16.8], left = 22) => row({ trail_cut: who, map: 1, dropped: 1, back_to: back, at: [0, 0, 0], left }, sec, 'common', null);
  const five = ['Owentank', 'Owenlight', 'Owenheal', 'Owenfrost', 'Owenblade'].map((w) => cut(w, 5));
  const gs = groups(five);
  check('trail_cut: five of one moment -> one row', gs.length === 1 && gs[0].count === 1
    && gs[0].lastF.text.startsWith('Owentank、Owenlight、Owenheal、Owenfrost、Owenblade 走了回头路') && /还剩 22 个点/.test(gs[0].lastF.text), gs.map((x) => x.lastF.text));
  check('trail_cut: another moment -> its own row', groups([cut('Owentank', 5), cut('Owenheal', 5), cut('Owentank', 6), cut('Owenheal', 6)]).length === 2);
  check('trail_cut: another point or count -> its own row', groups([cut('Owentank', 5), cut('Owenheal', 5, [1, 2, 3]), cut('Owenfrost', 5, undefined, 21)]).length === 3);
  check('trail_cut: folding off -> a row each', groups(five, false).length === 5);
  check('trail_cut: a guard row between does not split it', groups([cut('Owentank', 5), follow('a', 5), cut('Owenheal', 5)]).length === 2);
  check('trail_cut: one alone keeps its own text', groups([cut('Owenblade', 7)])[0].lastF.text.startsWith('Owenblade 走了回头路'));
}
check('time format', R.hhmmss('2026-12-04T10:00:07.25Z').endsWith(':00:07.2') && R.hhmmss('') === '', R.hhmmss('2026-12-04T10:00:07.25Z'));
// on the real logs
const realRows = realLines.map((l) => { const r = R.format(l); r.daemon = l.daemon; r.member = l.member; r.seq = ++seq; return r; });
const realGroups = groups(realRows);
check('fold real logs', realGroups.length > 0 && realGroups.length <= realRows.length, [realGroups.length, realRows.length]);

// ---- process summary
const P0 = { cmd: 'python', created: null, mode: 'live' };
const legacy = ['party_poller.py', 'heal_guard.py'].map((sc, i) => ({ ...P0, pid: 100 + i, daemon: 'legacy', script: sc, owner: 'other_app', label: `旧版 ${sc}` }));
let ps = j(R.procSummary(legacy));
check('summary: old guards are a warning', ps.bad && /旧版/.test(ps.warn[0]) && ps.tip.includes('party_poller.py PID 100') && /2 个在运行/.test(ps.text), ps);
ps = j(R.procSummary([{ ...P0, pid: 1, daemon: 'heal', owner: 'child' }, { ...P0, pid: 2, daemon: 'heal', owner: 'external' }]));
check('summary: one module twice is a warning', ps.bad && ps.warn.some((w) => w.includes('多个进程')) && ps.warn.some((w) => w.includes('1 个不是本应用')), ps);
ps = j(R.procSummary([{ ...P0, pid: 1, daemon: 'collector', owner: 'external' }]));
check('summary: external alone is a note', !ps.bad && ps.warn.length === 1 && ps.text.includes('外部 1'), ps);
ps = j(R.procSummary([]));
check('summary: nothing running', !ps.bad && !ps.warn.length && ps.text === '没有模块在运行', ps);

// ---------------------------------------------------------------- main.js process management, with stubs
// (infra review 2026-12-04 items 7, 9, 13, 14, 15, 18): child_process (powershell, taskkill, spawn), process.kill and
// the timers are stubs; the project is a temp dir. Nothing is listed, started or killed for real.
async function processChecks() {
  const { EventEmitter } = require('events');
  const { PassThrough } = require('stream');
  const st = { alive: new Set([99990]), taskkill: [], spawn: [], ps: [], psRunning: 0, psMax: 0, cimErr: null, nextPid: 5000, kids: [], extra: [] };
  const procRow = (pid, cl) => ({ ProcessId: pid, ParentProcessId: 1, CommandLine: cl, Created: '2026-12-04T00:00:00Z' });
  const rows = () => [...st.extra, ...st.kids].filter((r) => st.alive.has(r.pid)).map((r) => procRow(r.pid, r.cl));
  const cp = {
    execFile(cmd, args, opts, cb) {
      if (typeof opts === 'function') { cb = opts; opts = {}; }
      if (cmd === 'powershell') {
        st.ps.push(args[args.length - 1]);
        st.psRunning++; st.psMax = Math.max(st.psMax, st.psRunning);
        setTimeout(() => { st.psRunning--; if (st.cimErr) cb(new Error(st.cimErr), '', st.cimErr); else cb(null, JSON.stringify(rows()), ''); }, 5);
        return;
      }
      if (cmd === 'taskkill') { const pid = +args[1]; st.taskkill.push(pid); st.alive.delete(pid); setImmediate(() => cb(null, 'ok', '')); return; }
      throw new Error(`unexpected execFile ${cmd}`);
    },
    spawn(cmd, args) {
      const child = new EventEmitter();
      child.pid = st.nextPid++;
      child.exitCode = null; // running (as a real ChildProcess until it exits)
      child.stdout = new PassThrough();
      child.stderr = new PassThrough();
      st.alive.add(child.pid);
      st.spawn.push(args.slice(1).join(' '));
      st.kids.push({ pid: child.pid, cl: `${PY} ${args.join(' ')}` });
      return child;
    },
  };
  const fakeProcess = { pid: 99990, env: {}, argv: [], execPath: process.execPath, platform: 'win32',
    kill(pid, sig) { if (sig !== 0) throw new Error('only signal 0'); if (!st.alive.has(pid)) { const e = new Error('ESRCH'); e.code = 'ESRCH'; throw e; } return true; } };
  const userData = fs.mkdtempSync(path.join(os.tmpdir(), 'hga-user-'));
  const handlers = {};
  const appOn = {};
  const electron = { app: { on(ev, f) { appOn[ev] = f; }, getPath: () => userData, setPath() {}, whenReady: () => new Promise(() => {}), quit() { st.quit = true; } },
    BrowserWindow: function BrowserWindow() {}, ipcMain: { handle: (n, f) => { handlers[n] = f; } } };
  const fast = (fn, ms, ...a) => setTimeout(fn, Math.min(ms || 0, 5), ...a);
  const sandbox = { require: (m) => (m === 'electron' ? electron : m === 'child_process' ? cp : m === 'http' ? fakeHttp : require(m)), process: fakeProcess, console, URL,
    __dirname: appDir, setTimeout: fast, setInterval: () => 0, clearInterval() {}, setImmediate, Buffer, SharedArrayBuffer, Int32Array, Atomics };
  const S = vm.runInNewContext(`${fs.readFileSync(path.join(appDir, 'main.js'), 'utf8')}
;({ setConfig: (c) => { config = { ...config, ...c }; }, getConfig: () => config, listProcesses, procChanged, CIM_CMD, toPid, isDaemon, ensureLongmove })`,
  sandbox, { filename: 'main.js' });
  const K = handlers;
  const proj = fs.mkdtempSync(path.join(os.tmpdir(), 'hga-proc-'));
  for (const d of ['collector', 'common', 'decide', 'data', 'logs']) fs.mkdirSync(path.join(proj, d), { recursive: true });
  for (const d of ['collector', 'common', 'decide']) fs.writeFileSync(path.join(proj, d, '__main__.py'), '');
  S.setConfig({ projectDir: proj, legacyDir: path.join(proj, 'teamfight') });
  const reset = () => { for (const k of st.kids) st.alive.delete(k.pid); st.kids.length = 0; st.extra = []; st.taskkill.length = 0; st.spawn.length = 0; st.cimErr = null; };
  const live = (rs) => { st.extra = rs.map(([pid, cl]) => ({ pid, cl })); for (const [pid] of rs) st.alive.add(pid); };
  const TF = 'C:\\Users\\Administrator\\Desktop\\wow\\teamfight';
  const both = [[101, `${PY} -m collector --quiet --parent-pid 99990`], [102, `${PY} -m common --quiet --parent-pid 99990`],
    [103, `${PY} -m decide Owenheal --quiet --parent-pid 99990`], [201, `${PY} ${TF}\\watch\\heal_guard.py --parent-pid 43080`],
    [202, `${PY} ${TF}\\team_fight.py --target defend`]];

  // the query: filtered by command line in CIM, a failure is an error
  check('cim filter by command line', /-Filter "Name like 'python%' and \(CommandLine like '%-m collector%'/.test(S.CIM_CMD)
    && S.CIM_CMD.includes("CommandLine like '%-m decide%'") && S.CIM_CMD.includes("CommandLine like '%teamfight%'") && S.CIM_CMD.includes('-ErrorAction Stop'), S.CIM_CMD);
  live(both);
  const listed = j(await S.listProcesses(true));
  check('any teamfight command line is old', listed.filter((x) => x.daemon === 'legacy').map((x) => `${x.pid}:${x.script}`).join() === '201:heal_guard.py,202:team_fight.py', listed);

  // A. kill: no pid = this project's modules only; pids must be positive whole numbers in the fresh list
  httpCalls.length = 0;
  let r = j(await K['guard:kill'](null, undefined));
  check('kill all: modules only, never the old scripts', j(st.taskkill).join() === '101,102,103' && r.ok, [st.taskkill, r]);
  check('kill all: the long move is told to stop first', httpCalls.some((c) => c.method === 'POST' && c.path === '/api/longmove/stop'), httpCalls);
  check('kill all: that stop says exit, how kill_all (loot+ stops its walkers first, B; the service goes on)', httpCalls.some((c) => c.path === '/api/longmove/stop' && c.body === '{"exit":true,"how":"kill_all"}'), httpCalls);
  for (const bad of [0, -3, 1.5, 'abc', '101', true, { pids: [] }, { pids: ['x'] }, { pids: [101, 0] }]) {
    reset(); live(both);
    const n = st.ps.length;
    r = j(await K['guard:kill'](null, bad));
    check(`kill(${JSON.stringify(bad)}) refused`, r.ok === false && !st.taskkill.length && st.ps.length === n, [r, st.taskkill]);
  }
  reset(); live(both);
  r = j(await K['guard:kill'](null, { pids: [101, 201, 999] }));
  check('kill list: list ∩ fresh query ∩ not old', j(st.taskkill).join() === '101' && j(r.skipped).join() === '201,999', [st.taskkill, r]);
  reset(); live(both);
  httpCalls.length = 0;
  r = j(await K['guard:kill'](null, 202));
  check('an old script by its own pid', j(st.taskkill).join() === '202' && r.ok, [st.taskkill, r]);
  check('kill one pid: the long move is left alone', !httpCalls.length, httpCalls);
  reset(); live(both);
  r = j(await K['guard:kill'](null, 4242));
  check('kill: a pid not in the list is refused', r.ok === false && !st.taskkill.length, r);

  // B. the query fails: nothing is started, stopped or killed
  reset(); live(both); st.cimErr = 'Command failed: timeout';
  const bStart = j(await K['guard:start'](null, 'heal', {}));
  const bAll = j(await K['guard:startAll'](null, {}));
  const bStop = j(await K['guard:stop'](null, 'heal'));
  const bKill = j(await K['guard:kill'](null, undefined));
  check('query failed: start refused', bStart.ok === false && /查不到进程列表/.test(bStart.error), bStart);
  check('query failed: startAll refused', bAll.ok === false && bAll.failed[0].id === 'query', bAll);
  check('query failed: stop refused', bStop.ok === false && /查不到进程列表/.test(bStop.error), bStop);
  check('query failed: kill refused', bKill.ok === false && /查不到进程列表/.test(bKill.error), bKill);
  check('query failed: nothing spawned, killed or stopped', !st.spawn.length && !st.taskkill.length
    && !fs.readdirSync(path.join(proj, 'logs')).some((f) => f.endsWith('.stop')), [st.spawn, st.taskkill]);
  check('query failed: the window list still answers', Array.isArray(await K['proc:list']()));

  // B2. any old teamfight script blocks starting
  reset(); live([[301, `${PY} ${TF}\\dungeon_fight.py --run deadmines`]]);
  r = j(await K['guard:start'](null, 'heal', {}));
  check('old dungeon_fight blocks start', r.ok === false && r.error.includes('dungeon_fight.py PID 301') && !st.spawn.length, r);

  // C. module ids by own key only
  reset();
  const n0 = st.ps.length;
  for (const bad of ['constructor', '__proto__', 'toString', 'hasOwnProperty']) {
    const a = j(await K['guard:start'](null, bad, {}));
    const b = j(await K['guard:stop'](null, bad));
    check(`id ${bad} refused`, a.ok === false && b.ok === false && /未知模块/.test(a.error) && /未知模块/.test(b.error), [a, b]);
  }
  check('bad ids: no query, no stop file, no spawn', st.ps.length === n0 && !st.spawn.length
    && !fs.readdirSync(path.join(proj, 'logs')).some((f) => f.endsWith('.stop')), [st.ps.length - n0, st.spawn]);
  check('isDaemon', S.isDaemon('heal') && !S.isDaemon('constructor') && !S.isDaemon(undefined));
  check('toPid', S.toPid(12) === 12 && S.toPid(0) === null && S.toPid('12') === null && S.toPid(2 ** 60) === null);

  // D. opts: only a real boolean dryRun counts
  reset();
  r = j(await K['guard:start'](null, 'heal', { dryRun: 'yes', extra: ['--evil'] }));
  check('start heal: collector, common, heal', r.ok && j(st.spawn).map((s) => s.split(' --')[0]).join() === 'collector,common,decide Owenheal', st.spawn);
  check('dryRun "yes" is not a dry run', !st.spawn.some((s) => s.includes('--dry-run') || s.includes('--evil')), st.spawn);
  r = j(await K['guard:start'](null, 'frost', { dryRun: true }));
  check('dryRun true, collector / common not started twice', r.ok && st.spawn.length === 4 && st.spawn[3].startsWith('decide Owenfrost') && st.spawn[3].includes('--dry-run'), st.spawn);
  // stop all: stop files, then the processes go
  setTimeout(() => { for (const k of st.kids) st.alive.delete(k.pid); }, 20);
  httpCalls.length = 0;
  r = j(await K['guard:stopAll']());
  check('stop all: the long move is told to stop first', httpCalls.some((c) => c.method === 'POST' && c.path === '/api/longmove/stop'), httpCalls);
  check('stop all: that stop says exit, how stop_all (loot+ stops its walkers first, B; the service goes on)', httpCalls.some((c) => c.path === '/api/longmove/stop' && c.body === '{"exit":true,"how":"stop_all"}'), httpCalls);
  const stops = fs.readdirSync(path.join(proj, 'logs')).filter((f) => f.endsWith('.stop')).sort();
  check('stop all', r.ok && stops.join() === 'collector.stop,common.stop,decide_Owenfrost.stop,decide_Owenheal.stop', [r, stops]);
  for (const f of stops) fs.rmSync(path.join(proj, 'logs', f));

  // E. two starts at once run one after the other: one collector, one common
  reset();
  const [e1, e2] = j(await Promise.all([K['guard:start'](null, 'tank', {}), K['guard:start'](null, 'rogue', {})]));
  check('serialized starts', e1.ok && e2.ok && j(st.spawn).map((s) => s.split(' --')[0]).join() === 'collector,common,decide Owentank,decide Owenblade', st.spawn);

  // F. one query at a time, shared; a query begun before a process change is not reused by a fresh call
  reset(); live(both);
  let ps0 = st.ps.length;
  st.psMax = 0;
  await Promise.all([S.listProcesses(true), S.listProcesses(true), K['proc:list']()]);
  check('concurrent queries share one', st.ps.length - ps0 === 1 && st.psMax === 1, [st.ps.length - ps0, st.psMax]);
  ps0 = st.ps.length;
  const p1 = S.listProcesses(true);
  S.procChanged();
  const p2 = S.listProcesses(true);
  await Promise.all([p1, p2]);
  check('after a change: a new query, still one at a time', st.ps.length - ps0 === 2 && st.psMax === 1, [st.ps.length - ps0, st.psMax]);

  // config:save: the python path must exist
  const bad1 = j(K['config:save'](null, { projectDir: proj, python: path.join(proj, 'no-python.exe') }));
  const bad2 = j(K['config:save'](null, { projectDir: proj, python: 'python' }));
  const good = j(K['config:save'](null, { projectDir: proj, python: process.execPath }));
  check('config:save checks python', bad1.ok === false && /找不到 Python/.test(bad1.error) && bad2.ok === false && good.ok === true
    && S.getConfig().python === process.execPath, [bad1, bad2, good]);

  // G0. a live longmove pid in its pid file: no second service is started (its HTTP may be slow, 2026-12-12)
  reset();
  st.alive.add(77001);
  fs.writeFileSync(path.join(proj, 'logs', 'longmove.pid'), '77001 2026-12-12T00:00:00Z');
  const before = st.kids.length;
  const ens = j(await S.ensureLongmove());
  check('longmove pid file alive: nothing spawned', st.kids.length === before && ens.ok === true && ens.pid === 77001, [ens, st.spawn]);
  fs.rmSync(path.join(proj, 'logs', 'longmove.pid'));
  st.alive.delete(77001);

  // G. quit with the long move's service running (review-lootplus-code-followup-20261209 item 1, Supervisor
  // msg_bba252347100): its stop says exit (loot+ stops the members it sent walking first, B, then the move), and
  // only after that answer its stop file is written; the service still not gone is killed
  reset();
  httpCalls.length = 0;
  const mv = j(await K['longmove:open']()); // the fake http never answers: the service is spawned and stays "running"
  const mover = st.kids.find((k) => /-m longmove serve/.test(k.cl));
  check('quit: a long move service was started for it', mv.ok === false && !!mover, [mv, st.spawn]);
  const stopFile = path.join(proj, 'logs', 'longmove.stop');
  if (fs.existsSync(stopFile)) fs.rmSync(stopFile);
  let prevented = false;
  check('quit: the app has its before-quit handler', typeof appOn['before-quit'] === 'function', Object.keys(appOn));
  appOn['before-quit']({ preventDefault() { prevented = true; } });
  for (let i = 0; i < 400 && !st.quit; i++) await new Promise((r) => setTimeout(r, 5));
  const quitStop = httpCalls.find((c) => c.method === 'POST' && c.path === '/api/longmove/stop');
  check('quit: the long move is told to stop with exit first', prevented && st.quit && !!quitStop && quitStop.body === '{"exit":true}', [prevented, st.quit, httpCalls]);
  // 50 ms, not 1 ms (commander msg_b3ab7318e7be): Linux file timestamps come from the kernel's coarse clock, a few ms
  // behind Date.now(), so a stop file written after the stop could read as older (about every second run here)
  check('quit: its stop file after that stop', !!quitStop && fs.existsSync(stopFile) && fs.statSync(stopFile).mtimeMs >= quitStop.at - 50,
    [fs.existsSync(stopFile), quitStop && fs.existsSync(stopFile) ? fs.statSync(stopFile).mtimeMs - quitStop.at : null]);
  check('quit: the service still there is killed', !!mover && st.taskkill.includes(mover.pid), st.taskkill);
  fs.rmSync(proj, { recursive: true, force: true });
  fs.rmSync(userData, { recursive: true, force: true });
}

// ---------------------------------------------------------------- --detach-children (wow commander msg_ab4131096c7a):
// the collector, common and the guards start with no --parent-pid, in their own session, their output straight to
// their files, and the app's quit leaves them running; without the flag: as before. Nothing is started for real.
async function detachChecks() {
  const { EventEmitter } = require('events');
  const { PassThrough } = require('stream');
  const run = async (argv, scopeRc = 1) => {
    const st = { alive: new Set([99990]), spawns: [], unref: 0, quit: false, probes: [] };
    const cp = {
      spawnSync(cmd, args) { st.probes.push([cmd, ...args]); return { status: scopeRc, stderr: scopeRc ? 'Failed to connect to bus' : '' }; },
      execFile(cmd, args, opts, cb) {
        if (typeof opts === 'function') { cb = opts; opts = {}; }
        setImmediate(() => cb(null, cmd === 'ps' ? '' : '[]', ''));
      },
      spawn(cmd, args, opts) {
        const child = new EventEmitter();
        child.pid = 6000 + st.spawns.length;
        child.exitCode = null;
        child.stdout = new PassThrough();
        child.stderr = new PassThrough();
        child.unref = () => { st.unref++; };
        st.alive.add(child.pid);
        st.spawns.push({ args, opts });
        return child;
      },
    };
    const proc = { pid: 99990, env: {}, argv, execPath: process.execPath, platform: 'linux',
      kill(pid, sig) { if (!st.alive.has(pid)) { const e = new Error('ESRCH'); e.code = 'ESRCH'; throw e; } if (sig && sig !== 0) st.alive.delete(pid); return true; } };
    const userData = fs.mkdtempSync(path.join(os.tmpdir(), 'hga-det-'));
    const appOn = {};
    const handlers = {};
    const electron = { app: { on(ev, f) { appOn[ev] = f; }, getPath: () => userData, setPath() {}, whenReady: () => new Promise(() => {}), quit() { st.quit = true; } },
      BrowserWindow: function BrowserWindow() {}, ipcMain: { handle: (n, f) => { handlers[n] = f; } } };
    const fast = (fn, ms, ...a) => setTimeout(fn, Math.min(ms || 0, 5), ...a);
    const sandbox = { require: (m) => (m === 'electron' ? electron : m === 'child_process' ? cp : m === 'http' ? fakeHttp : require(m)), process: proc, console, URL,
      __dirname: appDir, setTimeout: fast, setInterval: () => 0, clearInterval() {}, setImmediate, Buffer, SharedArrayBuffer, Int32Array, Atomics };
    const S = vm.runInNewContext(`${fs.readFileSync(path.join(appDir, 'main.js'), 'utf8')}
;({ setConfig: (c) => { config = { ...config, ...c }; }, config: () => config, spawnDaemon, DETACH, children, classify })`, sandbox, { filename: 'main.js' });
    const proj = fs.mkdtempSync(path.join(os.tmpdir(), 'hga-detp-'));
    for (const d of ['collector', 'common', 'decide', 'data', 'logs']) fs.mkdirSync(path.join(proj, d), { recursive: true });
    for (const d of ['collector', 'common', 'decide']) fs.writeFileSync(path.join(proj, d, '__main__.py'), '');
    S.setConfig({ projectDir: proj });
    const r = j(S.spawnDaemon('collector', {}));
    const sp = st.spawns[0];
    const dryRun = j(S.spawnDaemon('heal', { dryRun: true }));
    const second = j(S.spawnDaemon('common', {})); // review-own-scope 4: the probe result is reused
    const sp2 = st.spawns[1];
    const owner = j(S.classify({ ProcessId: 6000, ParentProcessId: 1, CommandLine: '/usr/bin/python3 -m collector --quiet', Created: '' })).owner;
    let prevented = false;
    if (appOn['before-quit']) appOn['before-quit']({ preventDefault() { prevented = true; } });
    for (let i = 0; i < 100 && prevented && !st.quit; i++) await new Promise((res) => setTimeout(res, 5));
    const out = { r, sp, sp2, second, st, S, proj, prevented, dryRun, owner, stopFile: fs.existsSync(path.join(proj, 'logs', 'collector.stop')) };
    fs.rmSync(userData, { recursive: true, force: true });
    return out;
  };
  const d = await run(['electron', '.', '--start-all', '--detach-children']);
  check('detach: the flag is read', d.S.DETACH === true);
  check('detach: no --parent-pid', d.r.ok && !d.sp.args.includes('--parent-pid'), d.sp && d.sp.args);
  check('detach: its own session, its output straight to its files', d.sp.opts.detached === true && Array.isArray(d.sp.opts.stdio)
    && typeof d.sp.opts.stdio[1] === 'number' && typeof d.sp.opts.stdio[2] === 'number' && d.st.unref === 2, d.sp && d.sp.opts);
  check('detach: the quit leaves it running (no stop file, not killed)', !d.prevented && !d.stopFile && d.st.alive.has(d.sp && 6000),
    [d.prevented, d.stopFile, [...d.st.alive]]);
  check('detach: a dry run is refused (it would be left running, review-detach-blind 2)', d.dryRun.ok === false
    && /不能和演练模式一起用/.test(d.dryRun.error) && d.st.spawns.length === 2, d.dryRun);
  check('detach: listed as running on its own, not "ends with the app" (review-detach-blind 3)', d.owner === 'detached', d.owner);
  check('detach: no systemd scope -> started as before, probed once', d.sp.args[0] === '-m' && d.st.probes.length === 1
    && d.st.probes[0].join(' ') === 'systemd-run --user --scope --quiet --collect true', [d.sp.args, d.st.probes]);
  fs.rmSync(d.proj, { recursive: true, force: true });
  // own scope (msg_9ed6fbffbb3c): systemd-run --user --scope wraps the module, one probe for all
  const o = await run(['electron', '.', '--start-all', '--detach-children'], 0);
  const oa = o.sp.args;
  check('own scope: systemd-run --user --scope --collect --unit=wow-collector-<time> -- python -m collector',
    oa.slice(0, 4).join(' ') === '--user --scope --quiet --collect' && /^--unit=wow-collector-\d+$/.test(oa[4]) && oa[5] === '--'
    && oa.slice(7).join(' ') === '-m collector --quiet' && o.r.args.join(' ') === '-m collector --quiet', oa);
  check('own scope: still detached, own files, one probe', o.sp.opts.detached === true && typeof o.sp.opts.stdio[1] === 'number'
    && o.st.probes.length === 1 && o.owner === 'detached', [o.sp.opts, o.st.probes]);
  check('own scope: the second module reuses the probe, its own unit, the python path after --', o.second.ok && o.st.probes.length === 1
    && /^--unit=wow-common-\d+$/.test(o.sp2.args[4]) && o.sp.args[6] === o.S.config().python && o.sp2.args.slice(7).join(' ') === '-m common --quiet', [o.sp2.args, o.st.probes]);
  fs.rmSync(o.proj, { recursive: true, force: true });
  const a = await run(['electron', '.', '--start-all']);
  check('attached (no flag): --parent-pid as before', a.S.DETACH === false && a.sp.args.includes('--parent-pid')
    && a.sp.args[a.sp.args.indexOf('--parent-pid') + 1] === '99990', a.sp && a.sp.args);
  check('attached: piped, not detached', a.sp.opts.detached !== true && a.sp.opts.stdio[1] === 'pipe' && a.st.unref === 0, a.sp && a.sp.opts);
  check('attached: the quit stops it (its stop file)', a.prevented && a.stopFile, [a.prevented, a.stopFile]);
  check('attached: owner child, a dry run as before', a.owner === 'child' && a.dryRun.ok === true, [a.owner, a.dryRun]);
  check('attached: no systemd-run, no probe', a.st.probes.length === 0 && a.sp.args[0] === '-m', [a.st.probes, a.sp.args]);
  fs.rmSync(a.proj, { recursive: true, force: true });
  const mainSrc = fs.readFileSync(path.join(appDir, 'main.js'), 'utf8');
  check('detach: the long move still follows the app (--parent-pid kept there)',
    /spawn\(config\.python, \['-m', 'longmove', 'serve', '--quiet', '--parent-pid', String\(process\.pid\)\]/.test(mainSrc));
}

// ---------------------------------------------------------------- main.js on Linux, with stubs: ps instead of
// PowerShell / CIM, SIGKILL to the process tree instead of taskkill. Nothing is listed or killed for real.
async function linuxChecks() {
  const UPY = '/usr/bin/python3';
  const st = { alive: new Set([99990]), killed: [], ps: [], psErr: null };
  let table = []; // [pid, ppid, etimes, args]
  const cp = {
    execFile(cmd, args, opts, cb) {
      if (typeof opts === 'function') { cb = opts; opts = {}; }
      if (cmd !== 'ps') throw new Error(`unexpected execFile ${cmd}`);
      st.ps.push(args.join(' '));
      const rows = table.filter((r) => st.alive.has(r[0]));
      const out = args.join(' ').includes('args=') ? rows.map((r) => `${String(r[0]).padStart(7)} ${String(r[1]).padStart(7)} ${String(r[2]).padStart(7)} ${r[3]}`)
        : rows.map((r) => `${String(r[0]).padStart(7)} ${String(r[1]).padStart(7)}`);
      setImmediate(() => (st.psErr ? cb(new Error(st.psErr), '', st.psErr) : cb(null, out.join('\n') + '\n', '')));
    },
    spawn() { throw new Error('unexpected spawn'); },
  };
  const fakeProcess = { pid: 99990, env: {}, argv: [], execPath: process.execPath, platform: 'linux',
    kill(pid, sig) {
      if (!st.alive.has(pid)) { const e = new Error('ESRCH'); e.code = 'ESRCH'; throw e; }
      if (sig === 'SIGKILL') { st.killed.push(pid); st.alive.delete(pid); } else if (sig !== 0) throw new Error(`signal ${sig}`);
      return true;
    } };
  const userData = fs.mkdtempSync(path.join(os.tmpdir(), 'hga-user-'));
  const handlers = {};
  const electron = { app: { on() {}, getPath: () => userData, setPath() {}, whenReady: () => new Promise(() => {}), quit() {} },
    BrowserWindow: function BrowserWindow() {}, ipcMain: { handle: (n, f) => { handlers[n] = f; } } };
  const fast = (fn, ms, ...a) => setTimeout(fn, Math.min(ms || 0, 5), ...a);
  const sandbox = { require: (m) => (m === 'electron' ? electron : m === 'child_process' ? cp : m === 'http' ? fakeHttp : require(m)), process: fakeProcess, console, URL,
    __dirname: appDir, setTimeout: fast, setInterval: () => 0, clearInterval() {}, setImmediate, Buffer, SharedArrayBuffer, Int32Array, Atomics };
  const S = vm.runInNewContext(`${fs.readFileSync(path.join(appDir, 'main.js'), 'utf8')}
;({ setConfig: (c) => { config = { ...config, ...c }; }, getConfig: () => config, listProcesses, procChanged, psRows, PS_ARGS, IS_WIN, DEFAULTS })`,
  sandbox, { filename: 'main.js' });
  const K = handlers;
  const proj = fs.mkdtempSync(path.join(os.tmpdir(), 'hga-linux-'));
  for (const d of ['collector', 'common', 'decide', 'data', 'logs']) fs.mkdirSync(path.join(proj, d), { recursive: true });
  for (const d of ['collector', 'common', 'decide']) fs.writeFileSync(path.join(proj, d, '__main__.py'), '');
  S.setConfig({ projectDir: proj, legacyDir: path.join(proj, 'teamfight') });

  check('linux: not windows', S.IS_WIN === false);
  check('linux: default python is a unix path', S.DEFAULTS.python.startsWith('/') && !/\.exe$/i.test(S.DEFAULTS.python), S.DEFAULTS.python);
  check('linux: ps lists full command lines', j(S.PS_ARGS).join(' ') === '-ww -e -o pid=,ppid=,etimes=,args=', S.PS_ARGS);
  // the ps filter: python programs only, the four kinds only
  const pr = j(S.psRows([
    '    101       1      60 /usr/bin/python3 -m collector --quiet --parent-pid 99990',
    '    102       1       5 python3.12 -m decide Owenheal --quiet',
    '    103       1       5 /usr/bin/bash -c python3 -m collector', // not a python program
    '    104       1       5 /usr/bin/python3 -m http.server', // python, but none of the four
    '    105       1       5 /home/u/venv/bin/python /home/u/wow/teamfight/team_fight.py',
    'garbage',
  ].join('\n'), Date.UTC(2026, 11, 12, 0, 1, 0)));
  check('linux: ps rows filtered', pr.map((r) => r.ProcessId).join() === '101,102,105', pr);
  check('linux: ps row fields', pr[0] && pr[0].ParentProcessId === 1 && pr[0].Created === '2026-12-12T00:00:00.000Z'
    && pr[0].CommandLine === '/usr/bin/python3 -m collector --quiet --parent-pid 99990', pr[0]);

  // the query classifies like on Windows
  table = [[101, 1, 60, `${UPY} -m collector --quiet --parent-pid 99990`], [102, 1, 60, `${UPY} -m common --quiet --parent-pid 99990`],
    [103, 1, 60, `${UPY} -m decide Owenheal --quiet --parent-pid 99990`], [104, 103, 30, '/usr/bin/sleep 100'], // a child of the guard
    [202, 1, 60, `${UPY} /home/u/wow/teamfight/team_fight.py --target defend`]];
  for (const r of table) st.alive.add(r[0]);
  const listed = j(await S.listProcesses(true));
  check('linux: query classifies', listed.map((x) => `${x.pid}:${x.daemon}`).join() === '101:collector,102:common,103:heal,202:legacy'
    && listed.find((x) => x.pid === 202).script === 'team_fight.py', listed);

  // kill all: the modules and their children, never the old script
  let r = j(await K['guard:kill'](null, undefined));
  check('linux: kill all = SIGKILL to the module trees', r.ok && st.killed.join() === '101,102,103,104' && st.alive.has(202), [r, st.killed]);
  // one old script by its pid
  st.killed.length = 0;
  r = j(await K['guard:kill'](null, 202));
  check('linux: kill an old script by its pid', r.ok && st.killed.join() === '202', [r, st.killed]);
  // a pid not in the list is never killed
  st.killed.length = 0; st.alive.add(4242); table.push([4242, 1, 1, '/usr/bin/vim']);
  r = j(await K['guard:kill'](null, 4242));
  check('linux: a pid not in the list is refused', r.ok === false && !st.killed.length, r);
  // ps fails: start all is refused, nothing is killed
  st.psErr = 'ps: boom';
  const bAll = j(await K['guard:startAll'](null, {}));
  check('linux: query failed, startAll refused', bAll.ok === false && bAll.failed[0].id === 'query' && /ps: boom/.test(bAll.failed[0].error), bAll);
  st.psErr = null;
  // config:save asks for a unix path
  const bad = j(K['config:save'](null, { projectDir: proj, python: '/no/such/python3' }));
  check('linux: config:save hint', bad.ok === false && /python3 的完整路径/.test(bad.error), bad);
  fs.rmSync(proj, { recursive: true, force: true });
  fs.rmSync(userData, { recursive: true, force: true });
}

// ---- the panes with the real logs (stub DOM): first load, then lines one batch at a time
(async () => {
  try { await processChecks(); } catch (e) { check('process checks run', false, e.stack); }
  try { await linuxChecks(); } catch (e) { check('linux checks run', false, e.stack); }
  try { await detachChecks(); } catch (e) { check('detach checks run', false, e.stack); }
  let threw = null;
  try {
    onLines({ lines: realLines.slice(0, Math.max(1, realLines.length - 20)), reset: true });
    for (let i = Math.max(1, realLines.length - 20); i < realLines.length; i += 3) onLines({ lines: realLines.slice(i, i + 3), reset: false });
  } catch (e) { threw = e; }
  check('panes take the real logs', !threw, threw && threw.stack);
  check('full pane rows', R.P.all.groups.length > 0 && R.P.all.groups.length <= R.allRows.length && R.P.all.groups.every((x) => x.el && x.x), R.P.all.groups.length);
  check('full pane keeps at most MAX_ALL', R.allRows.length <= R.MAX_ALL, R.allRows.length);
  check('key pane only key rows', R.P.key.groups.every((x) => x.f.key), R.P.key.groups.length);
  const k = R.keyRows.find((x) => x.g_all);
  if (k) {
    R.locate(k);
    check('locate marks the full-pane row', k.g_all.el.className.split(' ').includes('flash'), k.g_all.el.className);
  }
  // past the cap: the oldest lines and their rows go, the page never holds more than MAX_ALL rows
  const many = [];
  for (let i = 0; i < R.MAX_ALL + 600; i++) {
    many.push({ raw: '', src: 'heal', daemon: 'heal', member: 'Owenheal', rec: { t: new Date(Date.UTC(2026, 11, 4, 12, 0, 0) + i * 100).toISOString(),
      action: { do: 'move', pos: [i, 0, 0] }, by: `Owenheal/C_fight/${i % 2 ? 'C3_safe_spot' : 'walk_off'}`, result: { ok: true, ms: 1 } } });
  }
  try { for (let i = 0; i < many.length; i += 250) onLines({ lines: many.slice(i, i + 250), reset: false }); } catch (e) { threw = e; }
  check('cap: no error', !threw, threw && threw.stack);
  check('cap: lines', R.allRows.length === R.MAX_ALL, R.allRows.length);
  check('cap: page rows', R.P.all.groups.length <= R.MAX_ALL && R.P.all.groups[0].endSeq >= R.allRows[0].seq
    && R.P.all.groups.every((x) => !x.dead), [R.P.all.groups.length, R.P.all.groups[0]?.endSeq, R.allRows[0]?.seq]);

  // module strip and process summary from a status of the temp project and fake processes
  fakeProcs = [...legacy, { ...P0, pid: 7, daemon: 'heal', owner: 'external', label: '治疗' }, { ...P0, pid: 8, daemon: 'heal', owner: 'child', label: '治疗' }];
  try { await R.refresh(); await R.refreshProcs(); } catch (e) { threw = e; }
  check('refresh runs', !threw, threw && threw.stack);
  check('7 module blocks', Object.keys(R.cards).length === 7, Object.keys(R.cards));
  const heal = R.cards.heal;
  check('module block: processes not in the pid file', heal && /有进程/.test(heal.st.textContent) && /2 个进程/.test(heal.st.textContent)
    && /外部启动/.test(heal.st.textContent) && heal.el.className.includes('dup') && heal.go.disabled === true && heal.sp.disabled === false, heal && [heal.st.textContent, heal.el.className]);
  const coll = R.cards.collector;
  check('module block: not running', coll && coll.st.textContent.startsWith('未运行') && coll.el.className.includes('s-') && coll.go.disabled === false && coll.sp.disabled === true, coll && [coll.st.textContent, coll.el.className]);
  check('process summary warns', els['#procs'].classList.contains('warn') && /旧版/.test(els['#proc-warn'].textContent) && /4 个在运行/.test(els['#proc-summary'].textContent),
    [els['#procs'].className, els['#proc-summary'].textContent, els['#proc-warn'].textContent]);

  // top bar alert (wow commander 2026-12-12 C): a guard not live while the long move walks or a member fights
  const G = (mode, running = true) => ({ id: 'heal', label: '治疗', infra: false, running, mode });
  const INF = { id: 'collector', label: '采集', infra: true, running: false, mode: null };
  const col = (fighting) => ({ ageS: 1, fighting });
  check('alert: all live, moving and fighting -> none', R.guardAlert({ daemons: [G('live'), INF], longmove: 'moving', collector: col(['Owentank']) }) === '');
  check('alert: dry but idle -> none', R.guardAlert({ daemons: [G('dry')], longmove: 'idle', collector: col([]) }) === '');
  const a1 = R.guardAlert({ daemons: [G('dry'), INF], longmove: 'moving', collector: col([]) });
  check('alert: dry while the long move walks', /长途移动在走/.test(a1) && /治疗（演练）/.test(a1) && !/采集/.test(a1), a1);
  const a2 = R.guardAlert({ daemons: [G(null, false)], longmove: null, collector: col(['Owenblade']) });
  check('alert: stopped guard while a member fights', /Owenblade 在战斗/.test(a2) && /治疗（没在运行）/.test(a2), a2);
  check('alert: an old collector record does not count', R.guardAlert({ daemons: [G('dry')], longmove: null, collector: { ageS: 60, fighting: ['Owenblade'] } }) === '');
  // the collector read nobody for 3 records in a row: a red block and an alert line (commander msg_aec226122a6e)
  const RUN = { id: 'collector', label: '采集', infra: true, running: true, mode: 'live' };
  const rc = (rounds, ageS = 1) => ({ ageS, pollS: 1, fighting: [], allFailRounds: rounds, allFailS: rounds * 1, firstError: "Owentank：connect: KeyError: 'wow_owenzb is not in /x/mcp.json'" });
  check('read fail: 2 rounds -> none', R.readFail({ daemons: [RUN], collector: rc(2) }) === null);
  check('read fail: an old record -> none', R.readFail({ daemons: [RUN], collector: rc(9, 60) }) === null);
  check('read fail: collector not running -> none', R.readFail({ daemons: [{ ...RUN, running: false }], collector: rc(9) }) === null);
  const ra = R.readFailAlert({ daemons: [RUN], collector: rc(3) });
  check('read fail: alert names rounds and the error', /连续 3 轮一个人都读不到/.test(ra) && /wow_owenzb is not in/.test(ra), ra);
  // members off the main's map for 5 s or more: a red line in the top bar (commander msg_f81c2d4d0d70 (3))
  const oc = (offS, ageS = 1) => ({ ageS, pollS: 1, main: 'Owentank', mainMap: 369,
    offMap: [{ name: 'Owenheal', map: 0, zone: 'Dun Morogh', flying: false, offS }, { name: 'Owenfrost', map: 0, zone: null, flying: true, offS }] });
  check('off map: under 5 s -> none', R.offMapAlert({ collector: oc(4.9) }) === '');
  check('off map: an old record -> none', R.offMapAlert({ collector: oc(30, 60) }) === '');
  check('off map: none off -> none', R.offMapAlert({ collector: { ageS: 1, pollS: 1, offMap: [] } }) === '' && R.offMapAlert({ collector: { ageS: 1 } }) === '');
  const oa = R.offMapAlert({ collector: oc(5) });
  check('off map: the alert', oa === '⚠ Owenheal（map 0 Dun Morogh）、Owenfrost（map 0，在飞行） 不在同一张图：主力 Owentank 在 map 369，队伍分开了', oa);
  check('manual hint: 20 s or more', R.manualHint({ manualS: 20 }) === '手动移动中：没有长途移动的前方危险检查' && R.manualHint({ manualS: 19.9 }) === ''
    && R.manualHint({ manualS: null }) === '' && R.manualHint({}) === '');
  const keep = { collector: realStatus.collector, daemons: realStatus.daemons };
  realStatus.collector = { ...(keep.collector || {}), ...rc(5), seq: 9, ok: 0, total: 5, failed: [], mobs: 0 };
  realStatus.daemons = keep.daemons.map((d) => (d.id === 'collector' ? { ...d, running: true, pid: 4242, mode: 'live', heartbeatAge: 1 } : d));
  try { await R.refresh(); } catch (e) { threw = e; }
  const cb = R.cards.collector;
  check('read fail: collector block red with the error', !threw && cb.el.className.includes('s-blind') && /连续 5 轮读不到任何人/.test(cb.st.textContent)
    && /wow_owenzb/.test(cb.el.title), threw ? threw.stack : [cb.el.className, cb.st.textContent]);
  check('read fail: top alert shown', els['#alert'].classList.contains('show') && /一个人都读不到/.test(els['#alert'].textContent), els['#alert'].textContent);
  Object.assign(realStatus, keep);
  try { await R.refresh(); } catch (e) { threw = e; }
  check('alert element follows refresh', !threw && els['#alert'] && typeof els['#alert'].textContent === 'string', threw && threw.stack);
  realStatus.collector = { ...(keep.collector || {}), ...rc(1), seq: 10, ok: 5, total: 5, failed: [], mobs: 0,
    bags: [{ name: 'Owenfrost', free: 2, total: 58, level: 'low' }, { name: 'Owenheal', free: 9, total: 58, level: 'ok' }] };
  realStatus.daemons = keep.daemons.map((d) => (d.id === 'collector' ? { ...d, running: true, pid: 4242, mode: 'live', heartbeatAge: 1 } : d));
  try { await R.refresh(); } catch (e) { threw = e; }
  check('collector card shows the bags line', !threw && R.cards.collector.bg.textContent === '包裹：1 人快满（最少 Owenfrost 2/58）'
    && R.cards.collector.bg.className === 'bags low', threw ? threw.stack : R.cards.collector.bg.textContent);
  Object.assign(realStatus, keep);
  try { await R.refresh(); } catch (e) { threw = e; }

  // main.js: the 会话 panel's read (GET 127.0.0.1:8771/api/orca/sessions); the collector down is an error, not "none"
  {
    const url = `${M.sightingsUrl()}api/orca/sessions`;
    let r = j(await H['orca:sessions']());
    check('orca:sessions: collector down -> ok false', r.ok === false && /连不上采集/.test(r.error) && httpCalls.some((c) => c.path === url), r);
    httpAnswers[url] = { status: 200, body: JSON.stringify({ sessions: [{ handle: 'term_09c83348-b7ba-43f1-a328-35d3367235b5', role: 'commander', events: ['all'] }] }) };
    r = j(await H['orca:sessions']());
    check('orca:sessions: the list', r.ok === true && r.sessions.length === 1 && r.sessions[0].role === 'commander', r);
    httpAnswers[url] = { status: 404, body: 'not found' };
    r = j(await H['orca:sessions']());
    check('orca:sessions: an old collector (404)', r.ok === false && /HTTP 404/.test(r.error), r);
    httpAnswers[url] = { status: 200, body: '<html>' };
    r = j(await H['orca:sessions']());
    check('orca:sessions: not JSON', r.ok === false && /不是 JSON/.test(r.error), r);
    delete httpAnswers[url];
    // 发送模拟消息: JSON, no Origin, simulate true; checks before the post
    const nurl = `${M.sightingsUrl()}api/orca/notify`;
    httpAnswers[nurl] = { status: 200, body: JSON.stringify({ ok: true, results: [{ handle: 'term_09c83348-b7ba-43f1-a328-35d3367235b5', ok: true, message_id: 'msg_z', t: 1 }] }) };
    r = j(await H['orca:simulate'](null, { handle: 'term_09c83348-b7ba-43f1-a328-35d3367235b5', event: 'idle', subject: '', text: 'hi' }));
    const call = httpCalls.filter((c) => c.path === nurl).pop();
    const sent = JSON.parse(call.body);
    check('orca:simulate: the post', r.ok && r.results[0].message_id === 'msg_z' && call.method === 'POST' && call.headers['Content-Type'] === 'application/json'
      && !('Origin' in call.headers) && sent.simulate === true && sent.subject === '模拟消息测试' && sent.event === 'idle' && sent.text === 'hi', [r, call]);
    httpAnswers[nurl] = { status: 404, body: JSON.stringify({ ok: false, error: 'term_x 没有注册', code: 404 }) };
    r = j(await H['orca:simulate'](null, { handle: 'term_09c83348-b7ba-43f1-a328-35d3367235b5', event: 'idle', text: 'hi' }));
    check('orca:simulate: 404 passes the reason', r.ok === false && r.error === 'term_x 没有注册', r);
    const before = httpCalls.length;
    for (const bad of [{ event: 'all', text: 'x' }, { event: 'idle', text: ' ' }, { event: 'idle', text: 'x', handle: 'term_x' }, null]) {
      r = j(await H['orca:simulate'](null, bad));
      check(`orca:simulate refuses ${JSON.stringify(bad)}`, r.ok === false && httpCalls.length === before, r);
    }
    delete httpAnswers[nurl];
  }
  // the collector card's 包裹 line (wow commander msg_c45577553b67 item 2)
  {
    check('bags line: no read yet', R.bagsLine({ bags: [] }) === null && R.bagsLine(null) === null);
    const bl = j(R.bagsLine({ bags: [{ name: 'Owentank', free: 3, total: 56, level: 'low' }, { name: 'Owenfrost', free: 2, total: 58, level: 'low' },
      { name: 'Owenheal', free: 20, total: 58, level: 'ok' }] }));
    check('bags line: how many low, the fewest', bl.low === true && bl.text === '包裹：2 人快满（最少 Owenfrost 2/58）'
      && bl.tip.includes('Owentank 3/56（快满）') && bl.tip.includes('Owenheal 20/58'), bl);
    const ok = j(R.bagsLine({ bags: [{ name: 'A', free: 10, total: 16, level: 'ok' }] }));
    check('bags line: all with room', ok.low === false && ok.text === '包裹：都有空位（最少 A 10/16）', ok);
    const snapDir = fs.mkdtempSync(path.join(os.tmpdir(), 'hga-bags-'));
    fs.mkdirSync(path.join(snapDir, 'data'), { recursive: true });
    fs.writeFileSync(path.join(snapDir, 'data', 'snapshot.json'), JSON.stringify({ seq: 3, ts: Date.now() / 1000, ok: ['A'], members: {
      A: { ok: true, bags: { free: 2, total: 16, level: 'low', age_s: 5 } }, B: { ok: true, bags: null }, C: { ok: true, bags: { free: 'x', total: 16 } } } }));
    const keepDir = M.getConfig().projectDir;
    M.setConfig({ projectDir: snapDir });
    const mc = j(M.collectorNow());
    M.setConfig({ projectDir: keepDir });
    check('collectorNow: bags from the snapshot (unread / bad ones left out)', mc && JSON.stringify(mc.bags) === JSON.stringify([{ name: 'A', free: 2, total: 16, level: 'low', ageS: 5 }]), mc && mc.bags);
    const cc = R.cards.collector;
    check('collector card has its bags line element', cc && cc.bg && typeof cc.bg.textContent === 'string');
  }
  try { await simChecks; } catch (e) { check('simulate checks ran', false, e.stack); }
  fs.rmSync(tmp, { recursive: true, force: true });
  console.log(`${passed} passed, ${failed} failed (${lines} real log lines, ${other} without a format, ${realGroups.length} rows after folding)`);
  process.exit(failed ? 1 : 0);
})();
