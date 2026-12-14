// Main process: starts / stops the modules of this project (wow-formal-control) and streams their logs to the window.
//   collector  python -m collector         reads the five characters every poll_s -> data/snapshot.json
//   common     python -m common            indicators, main, trails -> data/guards/<member>.json
//   5 guards   python -m decide <member>   one decision a round, the ONE action carried out by the guard itself
// It never talks to the game. Each module runs as a child of this app with --parent-pid (it exits by itself when the
// app is gone) and is stopped when the app quits. Starting a guard starts the collector and common first when they
// are not running; stopping the last guard stops them too. Stop = the module's stop file (logs/<name>.stop); force
// kill only on an explicit click (or if a child ignores its stop file at quit).
// The old teamfight scripts (any python process whose command line names teamfight: the guards, the poller,
// team_fight / dungeon_fight / farm ...) are listed as well: nothing is started while one of them runs, two
// controllers for one character would fight over it. They are only ended one by one (by PID), never by "kill all".
// start / startAll / stop / kill run one after another (a promise queue), each on a fresh process query; a query
// that fails is an error for them, never "nothing is running".
const { app, BrowserWindow, ipcMain } = require('electron');
const { spawn, execFile, spawnSync } = require('child_process');
const fs = require('fs');
const os = require('os');
const path = require('path');

// Windows: processes via PowerShell / CIM, killed with taskkill. Linux (and other Unix): ps and SIGKILL.
const IS_WIN = process.platform === 'win32';

const APP_NAME = 'WOW-蜥蜴脑'; // the console's name (user 2026-12-06): window title, page header, productName, shortcut
// productName renames the app, and with it Electron's default userData folder: keep the settings where they were
// (%APPDATA%\heal-guard-app\config.json). Must run before ready.
app.setPath('userData', path.join(app.getPath('appData'), 'heal-guard-app'));

const HERE = path.resolve(__dirname, '..'); // this app lives in the project (a packaged build does not)
// Linux: the first python 3 found on the usual paths
const unixPython = () => ['/usr/bin/python3', '/usr/local/bin/python3', '/usr/bin/python'].find((p) => fs.existsSync(p)) || '/usr/bin/python3';
const DEFAULTS = IS_WIN ? {
  projectDir: fs.existsSync(path.join(HERE, 'collector', '__main__.py')) ? HERE : 'C:\\Users\\Administrator\\Desktop\\wow-formal-control',
  python: 'C:\\Program Files\\Python312\\python.exe',
  legacyDir: 'C:\\Users\\Administrator\\Desktop\\wow\\teamfight', // only to list / kill the old guards
} : {
  projectDir: fs.existsSync(path.join(HERE, 'collector', '__main__.py')) ? HERE : path.join(os.homedir(), 'wow-formal-control'),
  python: unixPython(),
  legacyDir: path.join(os.homedir(), 'wow', 'teamfight'),
};
const POLL_RANGE = [1, 60]; // collector/config.json poll_s (collector/config.py TUNABLES)
const STATUS_RANGE = [1, 600]; // collector/config.json status_s

function guard(member, label) {
  return { label, who: member, member, args: ['decide', member], base: `decide_${member}`, pulse: ['data', 'decisions', `${member}.json`] };
}
// one entry per module: `python -m <args>` from the project root; logs/<base>.jsonl / .pid / .stop; `pulse` is the file
// it rewrites every round (its age is the heartbeat)
const DAEMONS = {
  collector: { label: '采集', who: '5 人', args: ['collector'], base: 'collector', pulse: ['data', 'snapshot.json'], infra: true },
  common: { label: '共享信息', who: '5 人', args: ['common'], base: 'common', pulse: ['data', 'guards', 'Owentank.json'], infra: true },
  heal: guard('Owenheal', '治疗'),
  tank: guard('Owentank', '坦克'),
  paladin: guard('Owenlight', '骑士'),
  frost: guard('Owenfrost', '法师'),
  rogue: guard('Owenblade', '盗贼'),
};
const esc = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
for (const d of Object.values(DAEMONS)) d.re = new RegExp(`(^|\\s)-m\\s+${d.args.map(esc).join('\\s+')}(\\s|$)`);
const INFRA = Object.keys(DAEMONS).filter((k) => DAEMONS[k].infra); // start order: collector, then common
const GUARDS = Object.keys(DAEMONS).filter((k) => !DAEMONS[k].infra);
const isDaemon = (id) => typeof id === 'string' && Object.hasOwn(DAEMONS, id); // not "constructor", "__proto__" ...
// the old teamfight scripts known by name (their pid files are in teamfight/logs); any other python command line that
// names teamfight is old as well
const LEGACY = ['party_poller.py', 'heal_guard.py', 'tank_guard.py', 'paladin_guard.py', 'frost_guard.py', 'rogue_guard.py'];
const TAIL_BYTES = 2 * 1024 * 1024; // first load: the last 2 MB of each log
const POLL_MS = 700;

let win = null;
let config = { ...DEFAULTS };
const configPath = () => path.join(app.getPath('userData'), 'config.json');

function loadConfig() {
  let saved = {};
  try { saved = JSON.parse(fs.readFileSync(configPath(), 'utf8')); } catch { /* first run */ }
  // only the paths are the app's own; poll / status live in the project's config files
  config = { ...DEFAULTS, ...(saved.projectDir ? { projectDir: saved.projectDir } : {}), ...(saved.python ? { python: saved.python } : {}),
    ...(saved.legacyDir ? { legacyDir: saved.legacyDir } : {}) };
}

function saveConfig() {
  fs.mkdirSync(path.dirname(configPath()), { recursive: true });
  const { projectDir, python, legacyDir } = config;
  fs.writeFileSync(configPath(), JSON.stringify({ projectDir, python, legacyDir }, null, 2));
}

const P = (...parts) => path.join(config.projectDir, ...parts);
const files = () => ({ collectorConfig: P('collector', 'config.json'),
  snapshot: P('data', 'snapshot.json'), mainFile: P('data', 'guards', 'Owentank.json'), logs: P('logs') });

// a whole number in [lo, hi], or null
function whole(x, [lo, hi]) {
  const n = Number(x);
  return Number.isInteger(n) && n >= lo && n <= hi ? n : null;
}

function readText(p) { try { return fs.readFileSync(p, 'utf8'); } catch { return null; } }
function readJson(p) { try { return JSON.parse(fs.readFileSync(p, 'utf8')); } catch { return null; } }
function tailText(p, n = 1200) { const t = readText(p); return t ? t.slice(-n) : ''; }

// replace a file the modules re-read (rename over the old one; retried while a reader has it open)
function writeAtomic(f, text) {
  const tmp = `${f}.tmp${process.pid}`;
  try {
    fs.writeFileSync(tmp, text);
    for (let i = 0; i < 6; i++) {
      try { fs.renameSync(tmp, f); return true; } catch { /* a module is reading it: try again */ }
      Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 30);
    }
    fs.rmSync(tmp, { force: true });
  } catch { /* project dir missing */ }
  return false;
}

// ---- settings: the project's own file is the truth (the collector re-reads its config every round: no restart).
// The fight-start back-off of the healer and the mage (decide/config.json retreat_yd) was dropped on 2026-12-04.
function projectSettings() {
  const c = readJson(files().collectorConfig) || {};
  return { pollS: c.poll_s ?? 1, statusS: c.status_s ?? 2 };
}

// poll_s / status_s in collector/config.json: only those two numbers change, the rest of the file keeps its layout
function writeCollectorConfig(pollS, statusS) {
  const f = files().collectorConfig;
  const text = readText(f);
  if (text === null) return false;
  let next = text;
  for (const [k, v] of [['poll_s', pollS], ['status_s', statusS]]) {
    const re = new RegExp(`("${k}"\\s*:\\s*)-?\\d+(\\.\\d+)?`);
    next = re.test(next) ? next.replace(re, `$1${v}`) : null;
    if (next === null) break;
  }
  try {
    const parsed = JSON.parse(next);
    if (parsed.poll_s !== pollS || parsed.status_s !== statusS) throw new Error('mismatch');
  } catch {
    const raw = JSON.parse(text);
    next = JSON.stringify({ ...raw, poll_s: pollS, status_s: statusS }, null, 2) + '\n';
  }
  return next === text || writeAtomic(f, next);
}

// rounds in a row in which the collector read nobody (lizard brain 2026-12-13, commander msg_aec226122a6e: all five
// "connect: KeyError ... is not in mcp.json" for 13 minutes while the block stayed green): counted by record seq
// (records this app saw: the window may poll slower than the rounds) and since when (the first such record's ts)
const readFail = { seq: null, rounds: 0, since: null };

// members not on the main's map (lizard brain 2026-12-13, commander msg_f81c2d4d0d70 (3): 17:13 Deeprun Tram, Owenheal
// and Owenfrost flipped back to map 0 while the other three were in the tram (map 369), seen only in common's log):
// name -> since when (ms) it is off; the main's map, or with no main the map most members are on
const offSince = new Map();
function offMap(d, mainName, nowMs = Date.now()) {
  const ms = Object.entries(d.members || {}).filter(([, v]) => v && v.ok !== false && v.map != null);
  const count = new Map();
  for (const [, v] of ms) count.set(v.map, (count.get(v.map) || 0) + 1);
  const main = ms.find(([n]) => n === mainName);
  const want = main ? main[1].map : [...count.entries()].sort((x, y) => y[1] - x[1])[0]?.[0];
  const off = ms.filter(([, v]) => want != null && v.map !== want);
  for (const n of [...offSince.keys()]) if (!off.some(([m]) => m === n)) offSince.delete(n);
  for (const [n] of off) if (!offSince.has(n)) offSince.set(n, nowMs);
  return { mainMap: want ?? null, offMap: off.map(([n, v]) => ({ name: n, map: v.map, zone: v.zone || null, flying: v.flying === true,
    offS: Math.round((nowMs - offSince.get(n)) / 100) / 10 })) };
}

// what the collector is doing now, from its last record; who is main, from common's file
function collectorNow() {
  const d = readJson(files().snapshot);
  if (!d) return null;
  const m = readJson(files().mainFile);
  const okN = (d.ok || []).length;
  const total = Object.keys(d.members || {}).length;
  if (d.seq !== readFail.seq) {
    const none = total > 0 && !okN;
    const restarted = readFail.seq == null || !(d.seq > readFail.seq); // a new collector counts from 1 again
    readFail.rounds = none ? (restarted ? 1 : readFail.rounds + 1) : 0;
    readFail.since = none ? (readFail.rounds === 1 ? d.ts : readFail.since) : null;
    readFail.seq = d.seq;
  }
  // the first member's error of this record (e.g. "connect: KeyError: 'wow_owenzb is not in .../mcp.json'")
  const firstError = Object.entries(d.members || {}).map(([n, v]) => (v && v.ok === false && v.error ? `${n}：${String(v.error).slice(0, 300)}` : null))
    .find(Boolean) || null;
  return { seq: d.seq, ageS: Math.round((Date.now() / 1000 - d.ts) * 10) / 10, pollS: d.poll_s, statusS: d.status_s, ms: d.round_ms,
    ok: okN, total, failed: d.failed || [], mobs: (d.mobs || []).length, allFailRounds: readFail.rounds,
    allFailS: readFail.since != null ? Math.max(0, Math.round(Date.now() / 1000 - readFail.since)) : null, firstError,
    main: m && m.main ? m.main.name ?? null : undefined, ...offMap(d, m && m.main ? m.main.name : null),
    mainPos: (() => { const v = (d.members || {})[m && m.main ? m.main.name : '']; return v && Array.isArray(v.pos) ? v.pos : null; })(),
    ts: d.ts,
    // msg_c45577553b67 item 2: every member's last bag read (the collector card's 包裹 line)
    bags: Object.entries(d.members || {}).map(([n, v]) => {
      const b = v && v.bags;
      return b && Number.isInteger(b.free) && Number.isInteger(b.total) ? { name: n, free: b.free, total: b.total, level: b.level || null, ageS: b.age_s ?? null } : null;
    }).filter(Boolean),
    fighting: Object.entries(d.members || {}).filter(([, v]) => v && v.combat === true).map(([k]) => k) };
}

// the long move's phase for the top bar's guard alert (wow commander 2026-12-12 C): status() is synchronous, so it
// answers the last phase read and starts a new read when that is older than 2 s (null: not known / not running)
const moveSeen = { t: 0, phase: null, busy: false };
function longmovePhase() {
  if (!moveSeen.busy && Date.now() - moveSeen.t > 2000) {
    moveSeen.busy = true;
    longmoveState(longmoveUrl()).then((st) => { moveSeen.phase = st && typeof st.phase === 'string' ? st.phase : null; },
      () => { moveSeen.phase = null; }).finally(() => { moveSeen.t = Date.now(); moveSeen.busy = false; });
  }
  return moveSeen.phase;
}

function paths(id) {
  const d = DAEMONS[id];
  return {
    root: config.projectDir,
    module: P(d.args[0], '__main__.py'),
    log: P('logs', `${d.base}.jsonl`),
    pid: P('logs', `${d.base}.pid`),
    stop: P('logs', `${d.base}.stop`),
    out: P('logs', `${d.base}-app.out`),
    err: P('logs', `${d.base}-app.err`),
    pulse: P(...d.pulse),
  };
}

function pidAlive(pid) {
  if (!pid) return false;
  try { process.kill(pid, 0); } catch (e) { return e.code === 'EPERM'; } // signal 0 only tests existence
  if (!IS_WIN) { // Linux: a killed process stays a zombie until its parent reaps it; that is not running
    try { const s = fs.readFileSync(`/proc/${pid}/stat`, 'utf8'); if (s.slice(s.lastIndexOf(')') + 2, s.lastIndexOf(')') + 3) === 'Z') return false; } catch { /* no /proc */ }
  }
  return true;
}

function daemonStatus(id) {
  const p = paths(id);
  const pid = parseInt((readText(p.pid) || '').trim().split(/\s+/)[0], 10) || null;
  const running = pidAlive(pid);
  let heartbeatAge = null;
  try { heartbeatAge = Math.round((Date.now() - fs.statSync(p.pulse).mtimeMs) / 1000); } catch { /* none yet */ }
  const mode = running ? (children.get(pid)?.mode || procCache.rows.find((x) => x.pid === pid)?.mode || 'live') : null;
  return {
    id, label: DAEMONS[id].label, who: DAEMONS[id].who, infra: !!DAEMONS[id].infra, running, pid: running ? pid : null, mode,
    stalePidFile: !!pid && !running, heartbeatAge, stopFile: fs.existsSync(p.stop), scriptExists: fs.existsSync(p.module), paths: p,
  };
}

// the party walked by hand (commander msg_289d382a1192): the main moves (MANUAL_MOVE_YD or more over the last
// MANUAL_WINDOW_S of collector records) while the long move does not walk (not "moving") and grind does not run
// (logs/grind.pid alive): since when (ms), for the renderer's grey hint; display only
const MANUAL_MOVE_YD = 3, MANUAL_WINDOW_S = 3;
const manual = { track: [], since: null };
function grindRunning() {
  const pid = parseInt((readText(P('logs', 'grind.pid')) || '').trim().split(/\s+/)[0], 10) || null;
  return pidAlive(pid);
}
function manualMove(c, phase, grind, nowMs = Date.now()) {
  const fresh = c && c.ageS < 10 && Array.isArray(c.mainPos) && typeof c.ts === 'number';
  if (!fresh) { manual.track = []; manual.since = null; return null; }
  const tr = manual.track;
  if (!tr.length || tr[tr.length - 1].ts !== c.ts) tr.push({ ts: c.ts, pos: c.mainPos });
  while (tr.length && c.ts - tr[0].ts > MANUAL_WINDOW_S + 1) tr.shift();
  const old = tr.find((x) => c.ts - x.ts >= MANUAL_WINDOW_S - 0.5);
  const moving = !!old && Math.hypot(...[0, 1, 2].map((k) => (c.mainPos[k] ?? 0) - (old.pos[k] ?? 0))) >= MANUAL_MOVE_YD;
  if (moving && phase !== 'moving' && !grind) {
    if (manual.since == null) manual.since = nowMs;
  } else if (!moving || phase === 'moving' || grind) manual.since = null;
  return manual.since == null ? null : Math.round((nowMs - manual.since) / 100) / 10;
}

function status() {
  const collector = collectorNow();
  const longmove = longmovePhase();
  return {
    daemons: Object.keys(DAEMONS).map(daemonStatus), config, settings: projectSettings(), files: files(),
    children: [...children.keys()], appPid: process.pid, collector, longmove,
    manualS: manualMove(collector, longmove, grindRunning()),
  };
}

// ---- modules as children of this app. When the app quits it stops every child (stop file, then kill). If the app
// dies without quitting, each module sees its --parent-pid gone and exits by itself within a second.
// --detach-children (wow commander msg_ab4131096c7a, the user's authority: 2026-12-14 00:02 a Wayland drop closed the
// app and took the collector, common and the five guards with it; the five died unguarded): the collector, common and
// the guards start with no --parent-pid, in their own session, their output straight to their files (no pipe through
// this process), and outlive the app: its quit leaves them running (a stop file stops them, or 一键停止 of a console
// opened again, which lists them as external). The long move still follows the app. Without the flag: as before (the
// rule "a module never outlives the app" holds only then).
const DETACH = process.argv.includes('--detach-children');
// review-detach-blind 2: a dry-run guard left running would be taken for "already running" by a later live start
const DETACH_DRY_ERROR = '--detach-children 不能和演练模式一起用：演练的守护会在控制台退出后留下，之后实战启动会把它当成"已在运行"跳过';
const children = new Map(); // pid -> { child, id, mode, startedAt, detached }
// own systemd scope (wow commander msg_9ed6fbffbb3c): on Linux a --detach-children module still sat in the console's
// app-*.scope, so stopping that scope ended it. With systemd-run --user --scope each one gets its own scope
// (wow-<module>-<time>.scope, removed when it exits); systemd-run execs the module itself, so the pid stays the same.
// Probed once (systemd-run --user --scope true); if that fails (no user manager / bus) the module starts as before
// and the reason goes to the console log (tried again a minute later). It does not help when the whole user manager stops (session end without
// linger): that ends every scope.
let ownScope = null; // null: not probed yet; else { ok, why }
function scopeWrap() {
  if (!DETACH || IS_WIN) return null;
  // review-own-scope 1: a failure (e.g. the user bus not up yet) is tried again after a minute, a success is kept
  if (ownScope === null || (!ownScope.ok && Date.now() - ownScope.at > 60000)) {
    try {
      const r = spawnSync('systemd-run', ['--user', '--scope', '--quiet', '--collect', 'true'], { timeout: 5000, windowsHide: true, encoding: 'utf8' });
      ownScope = r.status === 0 ? { ok: true } : { ok: false, why: r.error ? String(r.error) : `退出码 ${r.status}：${String(r.stderr || '').trim()}` };
    } catch (e) { ownScope = { ok: false, why: String(e) }; }
    ownScope.at = Date.now();
    if (!ownScope.ok) console.error(`[detach] systemd-run --user --scope 不可用，模块留在控制台的 scope 里：${ownScope.why}`);
  }
  return ownScope.ok ? ownScope : null;
}

function notify() { if (win && !win.isDestroyed()) win.webContents.send('proc:changed'); }

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// spawn one module as our child (no checks); the returned run gets .exited when it ends
function spawnDaemon(id, opts = {}) {
  const p = paths(id);
  if (!fs.existsSync(p.module)) return { ok: false, id, error: `找不到模块 ${p.module}` };
  try { fs.rmSync(p.stop, { force: true }); } catch { /* ignore */ }
  const dry = !!opts.dryRun && !DAEMONS[id].infra; // collector and common only read: no dry mode
  if (dry && DETACH) return { ok: false, id, error: DETACH_DRY_ERROR };
  const args = ['-m', ...DAEMONS[id].args, '--quiet', ...(DETACH ? [] : ['--parent-pid', String(process.pid)])];
  if (dry) args.push('--dry-run');
  fs.mkdirSync(path.dirname(p.out), { recursive: true });
  let child;
  let fds = null;
  try {
    if (DETACH) { // its own files: nothing breaks when this process (its pipes) goes
      fds = [fs.openSync(p.out, 'a')];
      fds.push(fs.openSync(p.err, 'a'));   // review-detach-blind 8: the first one is closed in finally if this throws
      const unit = `wow-${id}-${Date.now()}`;
      const [cmd, argv] = scopeWrap() ? ['systemd-run', ['--user', '--scope', '--quiet', '--collect', `--unit=${unit}`, '--', config.python, ...args]]
        : [config.python, args];
      child = spawn(cmd, argv, { cwd: config.projectDir, windowsHide: true, detached: true,
        stdio: ['ignore', fds[0], fds[1]], env: { ...process.env, PYTHONIOENCODING: 'utf-8' } });
    } else {
      child = spawn(config.python, args, { cwd: config.projectDir, windowsHide: true, stdio: ['ignore', 'pipe', 'pipe'],
        env: { ...process.env, PYTHONIOENCODING: 'utf-8' } });
    }
  } catch (e) {
    return { ok: false, id, error: String(e) };
  } finally {
    if (fds) for (const fd of fds) { try { fs.closeSync(fd); } catch { /* the child has its own copies */ } }
  }
  if (DETACH) child.unref();
  else {
    child.stdout.pipe(fs.createWriteStream(p.out, { flags: 'a' }));
    child.stderr.pipe(fs.createWriteStream(p.err, { flags: 'a' }));
  }
  const run = { ok: true, id, pid: child.pid, args, exited: null };
  children.set(child.pid, { child, id, mode: dry ? 'dry' : 'live', startedAt: new Date().toISOString(), detached: DETACH });
  child.on('exit', (code) => { run.exited = code; children.delete(child.pid); procChanged(); notify(); });
  child.on('error', (e) => { run.exited = String(e); children.delete(child.pid); procChanged(); notify(); });
  procChanged();
  notify();
  return run;
}

// after the start-up wait: did it survive?
function settle(run) {
  if (!run.ok) return run;
  if (run.exited !== null) {
    const p = paths(run.id);
    return { ok: false, id: run.id, error: `${DAEMONS[run.id].label}进程立即退出（${run.exited}）`, tail: tailText(p.err) || tailText(p.out) };
  }
  return { ok: true, id: run.id, pid: run.pid, args: run.args };
}

// start `ids` in order: collector, common (each must survive its first second: the collector refuses to run beside the
// old poller), then the guards together (they read their spellbook at start)
async function launch(ids, opts) {
  const res = [];
  for (const id of INFRA.filter((i) => ids.includes(i))) {
    const run = spawnDaemon(id, opts);
    if (run.ok) await sleep(1000);
    const r = settle(run);
    res.push(r);
    if (!r.ok) return { res, aborted: ids.filter((i) => !DAEMONS[i].infra) };
  }
  const runs = GUARDS.filter((i) => ids.includes(i)).map((i) => spawnDaemon(i, opts));
  if (runs.length) await sleep(2500);
  res.push(...runs.map(settle));
  return { res, aborted: [] };
}

function legacyError(rows) {
  return `旧版 teamfight 脚本还在运行（${rows.map((x) => `${x.script} PID ${x.pid}`).join('、')}），会和新守护抢着操作角色。先在 teamfight 那边停掉，或在进程表里逐个结束它们`;
}

// a fresh process list for start / stop / kill; a failed query is an error, never "nothing runs"
async function freshProcs() {
  try { return { rows: await listProcesses(true) }; } catch (e) {
    return { error: `查不到进程列表（${String(e && e.message || e).slice(0, 200)}），为安全起见这次不做操作，稍后再试` };
  }
}

async function start(id, opts = {}) {
  if (!isDaemon(id)) return { ok: false, error: `未知模块 ${id}` };
  const q = await freshProcs();
  if (q.error) return { ok: false, id, error: q.error };
  const procs = q.rows;
  const legacy = procs.filter((x) => x.daemon === 'legacy');
  if (legacy.length) return { ok: false, error: legacyError(legacy) };
  const mine = procs.filter((x) => x.daemon === id);
  if (mine.length) return { ok: false, error: `${DAEMONS[id].label}已在运行（PID ${mine.map((x) => x.pid).join(', ')}），先结束它` };
  const need = DAEMONS[id].infra ? [] : INFRA.filter((i) => !procs.some((x) => x.daemon === i)); // a guard needs their files
  const { res, aborted } = await launch([...need, id], opts);
  const main = res.find((r) => r.id === id) || { ok: false, id, error: `没有启动：${res.find((r) => !r.ok)?.error || '?'}` };
  return { ...main, infra: res.filter((r) => r.id !== id), aborted };
}

// one click: collector, common and every guard that is not running yet
async function startAll(opts = {}) {
  const q = await freshProcs();
  if (q.error) return { ok: false, started: [], failed: [{ id: 'query', error: q.error }], skipped: [], aborted: [] };
  const procs = q.rows;
  const legacy = procs.filter((x) => x.daemon === 'legacy');
  if (legacy.length) return { ok: false, started: [], failed: [{ id: 'legacy', error: legacyError(legacy) }], skipped: [], aborted: [] };
  const running = new Set(procs.map((x) => x.daemon));
  const ids = Object.keys(DAEMONS).filter((id) => !running.has(id));
  if (!ids.length) return { ok: true, already: true, started: [], failed: [], skipped: [...running], aborted: [] };
  const { res, aborted } = await launch(ids, opts);
  return { ok: res.every((r) => r.ok) && !aborted.length, started: res.filter((r) => r.ok).map((r) => ({ id: r.id, pid: r.pid })),
    failed: res.filter((r) => !r.ok), skipped: [...running].filter((x) => isDaemon(x)), aborted };
}

async function stop(id, waitS = 15) {
  // a stop file stops every process of that module; wait for all of them. No id = everything (one-click stop).
  if (id !== null && !isDaemon(id)) return { ok: false, error: `未知模块 ${id}`, pids: [] };
  if (id === null) await longmoveStop('stop_all'); // the long move first: it stops the main while the collector still reads
  const q = await freshProcs();
  if (q.error) return { ok: false, error: q.error, pids: [] };
  const all = q.rows.filter((x) => isDaemon(x.daemon));
  let ids = id ? [id] : Object.keys(DAEMONS);
  if (id && !DAEMONS[id].infra && !all.some((x) => GUARDS.includes(x.daemon) && x.daemon !== id)) ids = [id, ...INFRA]; // the last guard
  const procs = all.filter((x) => ids.includes(x.daemon));
  if (!procs.length) return { ok: true, already: true, pids: [] };
  for (const i of new Set(procs.map((x) => x.daemon))) fs.writeFileSync(paths(i).stop, new Date().toISOString());
  for (let i = 0; i < waitS * 2; i++) {
    await sleep(500);
    if (!procs.some((x) => pidAlive(x.pid))) { procChanged(); notify(); return { ok: true, pids: procs.map((x) => x.pid) }; }
  }
  return { ok: false, pids: procs.filter((x) => pidAlive(x.pid)).map((x) => x.pid),
    error: `${waitS} 秒内没有退出（可能在等 MCP 响应），可以再等或强制结束` };
}

// Windows: taskkill /T /F. Linux: SIGKILL to the process and everything under it (the same tree taskkill /T ends),
// then up to 3 s for it to be gone. -> { error } (null when the signal went out)
function killTree(pid) {
  if (IS_WIN) {
    return new Promise((resolve) => execFile('taskkill', ['/PID', String(pid), '/T', '/F'], (e, _so, se) => resolve({ error: e ? String(se || e).trim() : null })));
  }
  return new Promise((resolve) => {
    execFile('ps', ['-e', '-o', 'pid=,ppid='], { timeout: 15000, env: { ...process.env, LC_ALL: 'C' } }, async (_e, so) => {
      const kids = new Map(); // ppid -> [pid]
      for (const line of String(so || '').split('\n')) {
        const m = /^\s*(\d+)\s+(\d+)/.exec(line);
        if (m) { if (!kids.has(+m[2])) kids.set(+m[2], []); kids.get(+m[2]).push(+m[1]); }
      }
      const tree = [pid];
      for (let i = 0; i < tree.length; i++) for (const k of kids.get(tree[i]) || []) if (!tree.includes(k)) tree.push(k);
      let error = null;
      for (const p of tree) {
        try { process.kill(p, 'SIGKILL'); } catch (e) { if (p === pid && e.code !== 'ESRCH') error = `kill ${p}: ${e.code || e.message}`; }
      }
      for (let i = 0; i < 30 && pidAlive(pid); i++) await sleep(100);
      resolve({ error });
    });
  });
}

function killPid(row) {
  const { pid } = row;
  return killTree(pid).then(({ error }) => {
    // a killed process never runs its finally: clear its pid file (and an old guard's team lock) if it held them
    const cleared = [];
    if (!pidAlive(pid)) {
      const pf = isDaemon(row.daemon) ? paths(row.daemon).pid
        : row.script ? path.join(config.legacyDir, 'logs', row.script.replace(/\.py$/, '.pid')) : null;
      const lock = row.daemon === 'legacy' ? path.join(config.legacyDir, '.lock') : null;
      for (const f of [pf, lock].filter(Boolean)) {
        if ((readText(f) || '').trim().split(/\s+/)[0] === String(pid)) { fs.rmSync(f, { force: true }); cleared.push(path.basename(f)); }
      }
    }
    procChanged();
    notify();
    return { ok: !pidAlive(pid), pid, cleared, error };
  });
}

// a positive whole PID, or null
function toPid(v) { return typeof v === 'number' && Number.isSafeInteger(v) && v > 0 ? v : null; }

// Force kill (Windows taskkill /T /F, Linux SIGKILL to the tree), always against a fresh process query:
//   kill(pid)            that one process (a module or an old teamfight script: the per-row button)
//   kill({ pids: [...] }) "kill all" with the list its confirm dialog showed: only those that are still this project's
//                         modules now (list ∩ fresh query ∩ not old); the old scripts are never ended this way
//   kill()               every module process of this project, never an old script
async function forceKill(arg) {
  if (arg === undefined || arg === null || (typeof arg === 'object' && Array.isArray(arg.pids))) await longmoveStop('kill_all');
  let want = null;
  let single = null;
  if (arg !== undefined && arg !== null) {
    if (typeof arg === 'object' && Array.isArray(arg.pids)) {
      want = arg.pids.map(toPid);
      if (!want.length) return { ok: false, error: '没有要结束的 PID', pids: [] };
      if (want.includes(null)) return { ok: false, error: `PID 必须是正整数：${JSON.stringify(arg.pids).slice(0, 120)}`, pids: [] };
    } else {
      single = toPid(arg);
      if (single === null) return { ok: false, error: `PID 必须是正整数：${String(arg).slice(0, 40)}`, pids: [] };
    }
  }
  const q = await freshProcs();
  if (q.error) return { ok: false, error: q.error, pids: [] };
  const procs = q.rows;
  let targets;
  if (single !== null) {
    targets = procs.filter((x) => x.pid === single);
    if (!targets.length) return { ok: false, error: `PID ${single} 不是守护进程（或已经退出）`, pids: [] }; // never kill anything else
  } else {
    targets = procs.filter((x) => isDaemon(x.daemon) && (!want || want.includes(x.pid)));
  }
  const skipped = want ? want.filter((p) => !targets.some((x) => x.pid === p)) : [];
  const res = [];
  for (const x of targets) res.push(await killPid(x));
  return { ok: res.every((r) => r.ok), results: res, pids: targets.map((x) => x.pid), skipped, cleared: res.flatMap((r) => r.cleared) };
}

// every python process running one of the modules (ours or started elsewhere) or an old teamfight script, via CIM.
// The command line is filtered in the query itself (only these four kinds come back, not every python process on
// the machine); one query runs at a time and callers share it. A query that began before this app started or
// ended a process is not shared with a fresh call: that call waits for it and runs its own. Cached 3 s for the
// window's periodic refresh.
const procCache = { t: 0, rows: [] };
const proc = { gen: 0, query: null }; // gen: bumped on every start / end of a process this app knows of
function procChanged() { proc.gen++; procCache.t = 0; }
const CIM_FILTER = "Name like 'python%' and (CommandLine like '%-m collector%' or CommandLine like '%-m common%'"
  + " or CommandLine like '%-m decide%' or CommandLine like '%teamfight%')";
const CIM_CMD = `Get-CimInstance Win32_Process -ErrorAction Stop -Filter "${CIM_FILTER}" | `
  + 'Select-Object ProcessId, ParentProcessId, CommandLine, @{n="Created";e={$_.CreationDate.ToUniversalTime().ToString("o")}} | ConvertTo-Json -Compress';

function classify(r) {
  const cl = String(r.CommandLine);
  const m = cl.match(/--parent-pid\s+(\d+)/);
  const kid = children.get(r.ProcessId);
  // review-detach-blind 3: a --detach-children child outlives this app: say so (closing the app does not stop it)
  const owner = kid ? (kid.detached ? 'detached' : 'child') : (m && pidAlive(+m[1]) ? 'other_app' : 'external');
  const base = { pid: r.ProcessId, ppid: r.ParentProcessId, created: r.Created, cmd: cl, owner, parentPid: m ? +m[1] : null,
    mode: /--dry-run/.test(cl) ? 'dry' : 'live' };
  const id = Object.keys(DAEMONS).find((k) => DAEMONS[k].re.test(cl));
  if (id) return { ...base, daemon: id, label: DAEMONS[id].label };
  if (/teamfight/i.test(cl)) { // any old teamfight script (guards, poller, team_fight, dungeon_fight, farm ...)
    const script = LEGACY.find((s) => cl.includes(s)) || (cl.match(/([^\\/\s"']+\.py)/i) || [])[1] || 'teamfight';
    return { ...base, daemon: 'legacy', script, label: `旧版 ${script}` };
  }
  return null;
}

// Linux: `ps` lists every process (pid, ppid, seconds since start, full command line); the same filter as CIM_FILTER
// is applied here: the program is python*, the command line names one of the four kinds (case-insensitive like CIM)
const PS_ARGS = ['-ww', '-e', '-o', 'pid=,ppid=,etimes=,args='];
const PS_FILTER = /-m collector|-m common|-m decide|teamfight/i;
function psRows(text, now = Date.now()) {
  const rows = [];
  for (const line of String(text || '').split('\n')) {
    const m = /^\s*(\d+)\s+(\d+)\s+(\d+)\s+(.+)$/.exec(line);
    if (!m) continue;
    const cl = m[4].trim();
    if (!/^python/i.test(path.basename(cl.split(/\s/)[0])) || !PS_FILTER.test(cl)) continue;
    rows.push({ ProcessId: +m[1], ParentProcessId: +m[2], CommandLine: cl, Created: new Date(now - +m[3] * 1000).toISOString() });
  }
  return rows;
}

function runQuery() {
  if (!IS_WIN) {
    return new Promise((resolve, reject) => {
      execFile('ps', PS_ARGS, { timeout: 15000, maxBuffer: 16 * 1024 * 1024, env: { ...process.env, LC_ALL: 'C' } }, (e, so, se) => {
        if (e) { reject(new Error(String(se || e.message || e).trim().split(/\r?\n/)[0] || 'ps failed')); return; }
        resolve(psRows(so).map(classify).filter(Boolean));
      });
    });
  }
  return new Promise((resolve, reject) => {
    execFile('powershell', ['-NoProfile', '-NonInteractive', '-Command', CIM_CMD], { windowsHide: true, timeout: 15000 }, (e, so, se) => {
      if (e) { reject(new Error(String(se || e.message || e).trim().split(/\r?\n/)[0] || 'powershell failed')); return; }
      let rows;
      try { rows = String(so || '').trim() ? [].concat(JSON.parse(so)) : []; } catch { reject(new Error('进程查询的输出不是 JSON')); return; }
      resolve(rows.filter((r) => r && r.CommandLine).map(classify).filter(Boolean));
    });
  });
}

function queryProcesses() {
  if (proc.query && proc.query.gen === proc.gen) return proc.query.promise; // one at a time, shared
  const before = proc.query ? proc.query.promise.catch(() => null) : Promise.resolve();
  const gen = proc.gen;
  const promise = before.then(runQuery).then((rows) => {
    if (gen === proc.gen) { procCache.t = Date.now(); procCache.rows = rows; }
    return rows;
  }).finally(() => { if (proc.query && proc.query.promise === promise) proc.query = null; });
  proc.query = { gen, promise };
  return promise;
}

// fresh: start / stop / kill (rejects when the query fails); otherwise the window's list, cached rows on a failure
function listProcesses(fresh = false) {
  if (fresh) return queryProcesses();
  if (Date.now() - procCache.t < 3000) return Promise.resolve(procCache.rows);
  return queryProcesses().catch(() => procCache.rows);
}

// start / startAll / stop / kill one after another: two clicks never both see "the collector is not running"
let queue = Promise.resolve();
function serial(fn) {
  const run = queue.then(fn, fn);
  queue = run.catch(() => null);
  return run;
}

// quit: stop our children first (their stop files, up to 8 s), then kill whatever is left of them
let quitting = false;
app.on('before-quit', (e) => {
  const mover = moveChild && moveChild.exitCode === null ? moveChild : null;
  if (quitting) return;
  if (![...children.values()].some((c) => !c.detached) && !mover) { longmoveOutbox(); return; } // e.g. the service had crashed
  e.preventDefault();
  quitting = true;
  (async () => {
    if (mover) { // the long move first, while the collector still reads (its stop halts the main; exit: loot+'s
      // walkers first), then its stop file
      await longmoveStop('exit');
      try { fs.writeFileSync(path.join(config.projectDir, 'logs', 'longmove.stop'), new Date().toISOString()); } catch { /* */ }
      for (let i = 0; i < 6 && mover.exitCode === null; i++) await sleep(500);
      if (mover.exitCode === null) await killPid({ pid: mover.pid, daemon: 'longmove' });
    }
    longmoveOutbox(); // after the service is gone (or when it was not running): what it could not send
    // --detach-children: they outlive the app (msg_ab4131096c7a); only attached ones are stopped
    const kids = [...children.entries()].filter(([, c]) => !c.detached).map(([pid, c]) => ({ pid, daemon: c.id }));
    for (const id of new Set(kids.map((k) => k.daemon))) { try { fs.writeFileSync(paths(id).stop, new Date().toISOString()); } catch { /* */ } }
    for (let i = 0; i < 16 && kids.some((k) => pidAlive(k.pid)); i++) await sleep(500);
    for (const k of kids.filter((x) => pidAlive(x.pid))) await killPid(k);
    app.quit();
  })();
});

// ---- log tail: every module log, merged by time. A guard's action names its target by id: the name is added from
// the collector's latest record (members and mobs it has seen).
const names = new Map(); // id -> name
let namesKey = null;
function refreshNames() {
  let st;
  try { st = fs.statSync(files().snapshot); } catch { return; }
  if (st.mtimeMs === namesKey) return;
  const d = readJson(files().snapshot);
  if (!d) return; // caught mid-replace: next time
  namesKey = st.mtimeMs;
  for (const [n, m] of Object.entries(d.members || {})) if (m && m.id != null) names.set(String(m.id), n);
  for (const m of d.mobs || []) {
    if (m && m.id != null && m.name) { names.delete(String(m.id)); names.set(String(m.id), m.name); }
  }
  while (names.size > 5000) names.delete(names.keys().next().value);
}

function annotate(rec) {
  const a = rec && rec.action;
  if (!a || typeof a !== 'object') return;
  const name = (t) => (t != null ? names.get(String(t)) : undefined);
  if (name(a.target)) a.target_name = name(a.target);
  for (const o of Array.isArray(a.fallback) ? a.fallback : []) if (o && name(o.target)) o.target_name = name(o.target);
}

function parseLines(t, text) {
  const all = (t.partial + text).split(/\r?\n/);
  t.partial = all.pop();
  const out = [];
  for (const raw of all) {
    if (!raw.trim()) continue;
    let rec = null;
    try { rec = JSON.parse(raw); } catch { /* keep the raw line */ }
    out.push({ raw, rec });
  }
  return out;
}

function readFrom(file, start, end) {
  const fd = fs.openSync(file, 'r');
  try {
    const buf = Buffer.alloc(end - start);
    fs.readSync(fd, buf, 0, buf.length, start);
    return buf.toString('utf8');
  } finally { fs.closeSync(fd); }
}

function send(lines, reset = false) {
  if (win && !win.isDestroyed() && (lines.length || reset)) win.webContents.send('log:lines', { lines, reset });
}

// the long move's log (longmove/ is no module of DAEMONS): only its "backoff" lines, when it starts / stops following
// the collector's backoff (longmove/engine.py _follow_backoff, Supervisor msg_c559a8784f0f), and its "deck_breath"
// lines, a member under a sailing ship's deck whose breath drains (engine.py _deck_check, small-3 item 2: one a member a
// ride, a key event 水下呼吸), and its "deck_all_off" lines, all five off the ship before it sails because someone was
// still under its deck, once a status read after the leave shows them off or the ship left without that (engine.py
// _last_resort / _all_off_watch, fix round item 4, Supervisor msg_cd24e1ad16cd; extra fix round item 3,
// msg_2269fa712ca3: once a trip, a key event 水下呼吸; the "deck_leave" order line itself stays on its page; follow-up 2
// item 2, Supervisor msg_0c11013bce27: ok only once it sailed settle s with nobody back on it), and its "deck_handoff"
// lines, one in the water beside the docked ship whose board_transport did not take him back twice and whose breath
// drains, handed to the guards (engine.py _handoff, follow-up 2 item 3, Supervisor msg_e1df68322981: a key event
// 水下呼吸), and its "deck_handoff_back" lines, that handoff over because a fresh status says he is aboard again
// (engine.py _handoff_back, fix round 4 item 1; review-small3-followup4-20261210 low 2: else the console's
// deck_handoff "不再给他发命令" stood uncorrected), and its "sheep_read" lines, the guards' marks could not be read
// while it checks for a live sheep (longmove/sheep.py SheepWatch: failed, the first of a streak; gave_up, it goes on as if
// none were left; review-sheep-only-20261211 nit 4); the rest stays on its page
// loot+ (lootplus/runner.py, docs/design-loot-plus-20261209.md 7.2): its key lines only (an escort step is not one),
// and a skip line whose reason says the bags are full (renderer: the bags event; review-lootplus-host-20261209 item 8)
// destroy: old logs only (loot+ never destroys an item: Supervisor msg_6391c15f140f); need_vendor: nobody has room;
// sheep_read: as the long move's (review-sheep-only-20261211 nit 4)
const LOOT_ONLY = ['summary', 'yield', 'stop', 'unsure', 'manual', 'destroy', 'method', 'auto_off', 'error', 'need_vendor', 'sheep_read'];
const lootKey = (rec) => !!rec && (LOOT_ONLY.includes(rec.loot) || (rec.loot === 'skip' && /包满/.test(String(rec.why || ''))));
const LONGMOVE_ONLY = ['backoff', 'deck_breath', 'deck_all_off', 'deck_handoff', 'deck_handoff_back', 'sheep_read',
  'stop', 'dive', 'stuck', 'dock_wet', // those four: commander msg_1bfdbec8e649 b1
  'call_failed', 'ride_astray', // its refused game calls, folded in the renderer, and a ride's member away (msg_f81c2d4d0d70)
  'end_level', // a walk's end on another level than its start / the plan's end (msg_81c854748ec7)
  'shallow_swim']; // the shallow-water swim on / off / no / done (msg_7aad48169489 (2))
// grind (grind/runner.py; commander msg_7a83e9aaab8d): its key lines only: started / stopped, a new center (center,
// move_to_center), no fit mob for 60 s or more (a wait with no_target_s >= 60, one every 30 s), a fight's trouble
const grindKey = (rec) => !!rec && (rec.started === true || rec.stopped != null || rec.center != null || rec.move_to_center != null
  || Array.isArray(rec.pull_pair) // a pair pulled after the wait (commander msg_2e5d2ee3bf10)
  || (typeof rec.wait === 'string' && typeof rec.no_target_s === 'number' && rec.no_target_s >= 60)
  || rec.fight === 'trouble' || (rec.fight === 'end' && rec.trouble != null));
const EXTRA_LOGS = [{ src: 'longmove', base: 'longmove', only: (rec) => !!rec && LONGMOVE_ONLY.includes(rec.event) },
  { src: 'lootplus', base: 'lootplus', only: lootKey }, { src: 'grind', base: 'grind', only: grindKey }];
function sources() {
  return [...Object.keys(DAEMONS).map((id) => ({ src: id, file: paths(id).log })),
    ...EXTRA_LOGS.map((x) => ({ src: x.src, file: P('logs', `${x.base}.jsonl`), only: x.only }))];
}
const tails = [];
let tailTimer = null;

function readNew(t, initial) {
  let size;
  try { size = fs.statSync(t.file).size; } catch { return []; }
  if (size < t.offset) { t.offset = 0; t.partial = ''; } // truncated / replaced
  if (size <= t.offset) return [];
  const from = initial ? Math.max(0, size - TAIL_BYTES) : t.offset;
  let text = readFrom(t.file, from, size);
  if (initial && from > 0) text = text.slice(text.indexOf('\n') + 1); // drop the cut first line
  t.offset = size;
  const member = (DAEMONS[t.src] || {}).member || null;
  return parseLines(t, text).filter((l) => !t.only || t.only(l.rec)).map((l) => {
    if (member) annotate(l.rec);
    return { ...l, src: t.src, daemon: t.src, member };
  });
}

function collect(initial) {
  refreshNames();
  const lines = tails.flatMap((t) => readNew(t, initial));
  lines.sort((a, b) => String(a.rec?.t || '').localeCompare(String(b.rec?.t || '')));
  return lines;
}

function startTail() {
  stopTail();
  tails.length = 0;
  for (const s of sources()) tails.push({ ...s, offset: 0, partial: '' });
  send(collect(true), true);
  tailTimer = setInterval(() => send(collect(false)), POLL_MS);
}

function stopTail() { if (tailTimer) clearInterval(tailTimer); tailTimer = null; }

// ---- IPC (the renderer is trusted, but its arguments are still checked: module ids by own key, opts reduced to dryRun)
const startOpts = (opts) => ({ dryRun: !!opts && typeof opts === 'object' && opts.dryRun === true });
ipcMain.handle('guard:status', () => status());
ipcMain.handle('guard:start', (_e, id, opts) => serial(() => start(String(id), startOpts(opts))));
ipcMain.handle('guard:startAll', (_e, opts) => serial(() => startAll(startOpts(opts))));
ipcMain.handle('guard:stop', (_e, id) => serial(() => stop(id ? String(id) : null)));
ipcMain.handle('guard:stopAll', () => serial(() => stop(null)));
ipcMain.handle('guard:kill', (_e, arg) => serial(() => forceKill(arg)));
ipcMain.handle('proc:list', () => listProcesses());
ipcMain.handle('log:subscribe', () => { startTail(); return { files: sources().map((s) => s.file) }; });
ipcMain.handle('poll:set', (_e, pollS, statusS) => {
  const p = whole(pollS, POLL_RANGE);
  const s = whole(statusS, STATUS_RANGE);
  if (p === null) return { ok: false, error: `轮询周期要填 ${POLL_RANGE[0]}-${POLL_RANGE[1]} 的整数秒` };
  if (s === null) return { ok: false, error: `status 周期要填 ${STATUS_RANGE[0]}-${STATUS_RANGE[1]} 的整数秒` };
  let ok = false;
  try { ok = writeCollectorConfig(p, s); } catch { ok = false; }
  return { ok, pollS: p, statusS: s, error: ok ? null : `写不了 ${files().collectorConfig}` };
});
ipcMain.handle('config:save', (_e, c) => {
  const next = { ...config, projectDir: String(c?.projectDir || '').trim(), python: String(c?.python || '').trim() };
  if (!next.projectDir || !next.python) return { ok: false, error: '路径不能为空' };
  if (!fs.existsSync(path.join(next.projectDir, 'collector', '__main__.py'))) return { ok: false, error: `不是项目目录（没有 collector 模块）：${next.projectDir}` };
  let pyFile = false;
  try { pyFile = path.isAbsolute(next.python) && fs.statSync(next.python).isFile(); } catch { pyFile = false; }
  if (!pyFile) return { ok: false, error: `找不到 Python：${next.python}（${IS_WIN ? '填 python.exe 的完整路径' : '填 python3 的完整路径，比如 /usr/bin/python3'}）` };
  config = next;
  saveConfig();
  startTail();
  return { ok: true, config };
});

// ---- the sightings page (collector/sightings_http.py): what the five saw in the last 10 minutes, served by the
// collector on 127.0.0.1:<sightings_port of collector/config.json, default 8771>. An owned window of the main one: it
// closes with it, and it never becomes the process's "main window" (the restart recipe closes that one).
let sightWin = null;
function sightingsUrl() {
  const c = readJson(files().collectorConfig) || {};
  const port = Number.isInteger(c.sightings_port) ? c.sightings_port : 8771;
  return port > 0 ? `http://127.0.0.1:${port}/` : null;
}
async function openSightings() {
  const url = sightingsUrl();
  if (!url) return { ok: false, error: 'collector/config.json 里 sightings_port 是 0：视野缓存关着' };
  if (sightWin && !sightWin.isDestroyed()) { sightWin.show(); sightWin.focus(); return { ok: true, url }; }
  sightWin = new BrowserWindow({ width: 1400, height: 860, title: '视野缓存（最近 10 分钟）', backgroundColor: '#14171c', parent: win || undefined,
    webPreferences: { contextIsolation: true, nodeIntegration: false, sandbox: true } });
  sightWin.setMenuBarVisibility(false);
  sightWin.on('closed', () => { sightWin = null; });
  try {
    await sightWin.loadURL(url);
    return { ok: true, url };
  } catch (e) {
    const msg = `打不开 ${url}：采集没在运行，或者还是旧版本（重启采集后才有视野缓存）。`;
    sightWin.loadURL('data:text/html;charset=utf-8,' + encodeURIComponent(`<body style="background:#14171c;color:#d8dde5;font:14px sans-serif;padding:24px">${msg}</body>`));
    return { ok: false, url, error: msg };
  }
}
ipcMain.handle('sightings:open', () => openSightings());

// ---- the Orca sessions (collector/orca.py, commander msg_047cc16917c9): GET /api/orca/sessions of the collector, read
// only. -> {ok, sessions} or {ok: false, error} (the collector down or too old: the panel says 读取失败, not "none")
function orcaSessions() {
  const base = sightingsUrl();
  if (!base) return Promise.resolve({ ok: false, error: 'collector/config.json 里 sightings_port 是 0：采集的 HTTP 服务关着' });
  return new Promise((resolve) => {
    const req = require('http').get(`${base}api/orca/sessions`, { timeout: 1500 }, (res) => {
      let body = '';
      res.setEncoding('utf8');
      res.on('data', (c) => { body += c; });
      res.on('end', () => {
        if (res.statusCode !== 200) return resolve({ ok: false, error: `HTTP ${res.statusCode}（采集还是旧版本？重启后才有会话）` });
        try {
          const j = JSON.parse(body);
          resolve(Array.isArray(j.sessions) ? { ok: true, sessions: j.sessions } : { ok: false, error: '回答里没有 sessions' });
        } catch { resolve({ ok: false, error: '回答不是 JSON' }); }
      });
    });
    req.on('error', (e) => resolve({ ok: false, error: `连不上采集（${base}）：${e.code || e.message}` }));
    req.on('timeout', () => { req.destroy(); resolve({ ok: false, error: '采集 1.5 秒没回答' }); });
  });
}
ipcMain.handle('orca:sessions', () => orcaSessions());
// 发送模拟消息 (commander msg_4aadfe710fe6): POST /api/orca/notify {simulate: true} from this main process (JSON, no
// Origin), never orca from the renderer. The collector adds 【采集自动通知·模拟】 and answers once each is sent (up to
// 16 sessions, each up to 10 s plus 5 s to reap a timed-out orca: 240 s; the wait 300 s, review-batch2 item 2). -> {ok, results: [{handle, ok, message_id?, t, error?}]} or {ok: false, error}
const SIM_EVENTS = ['idle', 'grind', 'longmove', 'bags'];
const HANDLE_RE = /^term_[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
function orcaSimulate(a) {
  const base = sightingsUrl();
  if (!base) return Promise.resolve({ ok: false, error: '采集的 HTTP 服务关着（sightings_port 是 0）' });
  const o = a && typeof a === 'object' ? a : {};
  if (o.handle != null && !(typeof o.handle === 'string' && HANDLE_RE.test(o.handle))) return Promise.resolve({ ok: false, error: 'handle 不对' });
  if (!SIM_EVENTS.includes(o.event)) return Promise.resolve({ ok: false, error: `事件只能是 ${SIM_EVENTS.join('、')}` });
  if (typeof o.text !== 'string' || !o.text.trim()) return Promise.resolve({ ok: false, error: '正文不能为空' });
  const body = JSON.stringify({ event: o.event, text: o.text.slice(0, 3900), subject: typeof o.subject === 'string' && o.subject.trim() ? o.subject.slice(0, 80) : '模拟消息测试',
    simulate: true, ...(o.handle ? { handle: o.handle } : {}) });
  return new Promise((resolve) => {
    let u;
    try { u = new URL(`${base}api/orca/notify`); } catch { resolve({ ok: false, error: '采集地址不对' }); return; }
    const req = require('http').request(u, { method: 'POST', timeout: 300000, headers: { 'Content-Type': 'application/json', 'Content-Length': Buffer.byteLength(body) } }, (res) => {
      let txt = '';
      res.setEncoding('utf8');
      res.on('data', (c) => { txt += c; });
      res.on('end', () => {
        let j = null;
        try { j = JSON.parse(txt); } catch { /* */ }
        if (j && j.ok && Array.isArray(j.results)) resolve({ ok: true, results: j.results });
        else resolve({ ok: false, error: (j && j.error) || `HTTP ${res.statusCode}${res.statusCode === 404 ? '（没注册，或采集还是旧版本）' : ''}` });
      });
    });
    req.on('error', (e) => resolve({ ok: false, error: `连不上采集（${base}）：${e.code || e.message}` }));
    req.on('timeout', () => { req.destroy(); resolve({ ok: false, error: '采集 300 秒没回答（可能还在发）' }); });
    req.end(body);
  });
}
ipcMain.handle('orca:simulate', (_e, a) => orcaSimulate(a));

// ---- 长途移动 (longmove/: python -m longmove serve, 127.0.0.1:<port of longmove/config.json, default 8772): plans with
// the route module and walks the five. Started on first use as this app's child (--parent-pid: it exits with the
// app; at quit it also gets its stop file, so a running move stops the main first). Its own page in an owned window.
let moveWin = null;
let moveChild = null;
function longmoveUrl() {
  const c = readJson(path.join(config.projectDir, 'longmove', 'config.json')) || {};
  const port = Number.isInteger(c.port) && c.port > 0 ? c.port : 8772;
  return `http://127.0.0.1:${port}/`;
}
function longmoveState(url) { // -> its state (with service {pid, parent_pid}) or null
  return new Promise((resolve) => {
    const req = require('http').get(`${url}api/longmove`, { timeout: 800 }, (res) => {
      let body = '';
      res.setEncoding('utf8');
      res.on('data', (c) => { body += c; });
      res.on('end', () => { try { resolve(res.statusCode === 200 ? JSON.parse(body) : null); } catch { resolve(null); } });
    });
    req.on('error', () => resolve(null));
    req.on('timeout', () => { req.destroy(); resolve(null); });
  });
}
async function httpOk(url) {
  const st = await longmoveState(url);
  if (!st) return false;
  const pp = st.service && st.service.parent_pid; // one left by a closed console exits within a second: not usable
  return !(Number.isInteger(pp) && pp !== process.pid && !pidAlive(pp));
}
// POST stop to a running long move (the main stops where it stands at its next tick); waits a moment when one was
// moving, so that tick still has the collector's data. how (the quit 'exit', 一键停止全部 'stop_all', 结束全部
// 'kill_all'): {"exit": true}, loot+ first stops the members it sent walking, as at the service's exit
// (review-lootplus-code-followup-20261209 item 1, Supervisor msg_bba252347100); "how" (msg_b3ad6ef05219) tells its
// stop line which, "exit" only when the service exits. Never throws.
function longmoveStop(how = null) {
  return new Promise((resolve) => {
    let u;
    try { u = new URL(`${longmoveUrl()}api/longmove/stop`); } catch { resolve(false); return; }
    const req = require('http').request(u, { method: 'POST', timeout: 1500, headers: { 'Content-Type': 'application/json' } }, (res) => {
      let body = '';
      res.setEncoding('utf8');
      res.on('data', (c) => { body += c; });
      res.on('end', () => {
        let r = null;
        try { r = JSON.parse(body); } catch { /* */ }
        if (r && r.phase === 'stopping') sleep(1500).then(() => resolve(true)); else resolve(false);
      });
    });
    req.on('error', () => resolve(false));
    req.on('timeout', () => { req.destroy(); resolve(false); });
    req.end(!how ? '{}' : JSON.stringify(how === 'exit' ? { exit: true } : { exit: true, how }));
  });
}
// the service's own pid file names a live longmove process: it runs (its HTTP may just be slow to answer: an 800 ms
// timeout under a busy server made this app start a second one, which failed on the port, 2026-12-12)
function longmovePidRunning() {
  const pid = parseInt((readText(path.join(config.projectDir, 'logs', 'longmove.pid')) || '').trim().split(/\s+/)[0], 10) || null;
  if (!pid || !pidAlive(pid)) return null;
  if (!IS_WIN) {
    try { if (!/longmove/.test(fs.readFileSync(`/proc/${pid}/cmdline`, 'utf8'))) return null; } catch { /* no /proc: trust the pid */ }
  }
  return pid;
}
async function ensureLongmove() {
  const url = longmoveUrl();
  if (await httpOk(url)) return { ok: true, url };
  const running = longmovePidRunning();
  if (running) return { ok: true, url, pid: running };
  if (!moveChild || moveChild.exitCode !== null) {
    let err = '';
    const logs = path.join(config.projectDir, 'logs');
    try { fs.unlinkSync(path.join(logs, 'longmove.stop')); } catch { /* none */ }
    moveChild = spawn(config.python, ['-m', 'longmove', 'serve', '--quiet', '--parent-pid', String(process.pid)],
      { cwd: config.projectDir, windowsHide: true, stdio: ['ignore', 'ignore', 'pipe'], env: { ...process.env, PYTHONIOENCODING: 'utf-8' } });
    moveChild.stderr.on('data', (b) => {
      err = (err + b.toString()).slice(-600);
      try { fs.mkdirSync(logs, { recursive: true }); fs.appendFileSync(path.join(logs, 'longmove-app.err'), b); } catch { /* */ }
    });
    moveChild.on('error', (e) => { err = String(e); });
    moveChild.errText = () => err;
  }
  for (let i = 0; i < 24; i++) {
    await sleep(250);
    if (await httpOk(url)) return { ok: true, url };
    if (moveChild.exitCode !== null) break;
  }
  return { ok: false, url, error: `长途移动服务没起来：${(moveChild.errText && moveChild.errText().trim()) || '等了 6 秒没有回应'}` };
}
async function openLongmove() {
  const r = await ensureLongmove();
  if (!r.ok) return r;
  if (moveWin && !moveWin.isDestroyed()) { moveWin.show(); moveWin.focus(); return r; }
  moveWin = new BrowserWindow({ width: 1100, height: 820, title: '长途移动', backgroundColor: '#14171c', parent: win || undefined,
    webPreferences: { contextIsolation: true, nodeIntegration: false, sandbox: true } });
  moveWin.setMenuBarVisibility(false);
  moveWin.on('closed', () => { moveWin = null; });
  try { await moveWin.loadURL(r.url); } catch (e) { return { ok: false, url: r.url, error: `打不开 ${r.url}：${e.message}` }; }
  return r;
}
ipcMain.handle('longmove:open', () => openLongmove());
// At quit, after the long move's service ended (or was killed): notify messages it could not send yet (a move's
// end notice; data/longmove/notify_outbox.json, user 2026-12-07 "异常要处理呀") go out from a detached
// `python -m longmove outbox`, which outlives this app. Nothing left: nothing started. Never throws.
function longmoveOutbox() {
  try {
    const list = JSON.parse(fs.readFileSync(path.join(config.projectDir, 'data', 'longmove', 'notify_outbox.json'), 'utf8'));
    if (!Array.isArray(list) || !list.length) return false;
    const p = spawn(config.python, ['-m', 'longmove', 'outbox', '--quiet'], { cwd: config.projectDir, detached: true,
      windowsHide: true, stdio: 'ignore', env: { ...process.env, PYTHONIOENCODING: 'utf-8' } });
    p.on('error', () => { /* python missing: the next start of the service sends it */ });
    p.unref();
    return true;
  } catch { return false; }
}
app.on('will-quit', () => {
  if (moveChild && moveChild.exitCode === null) {
    try { fs.writeFileSync(path.join(config.projectDir, 'logs', 'longmove.stop'), new Date().toISOString()); } catch { /* it exits with --parent-pid anyway */ }
  }
});

app.whenReady().then(() => {
  loadConfig();
  win = new BrowserWindow({
    width: 1500, height: 940, title: APP_NAME,
    backgroundColor: '#0f1115',
    webPreferences: { preload: path.join(__dirname, 'preload.js'), contextIsolation: true, nodeIntegration: false, sandbox: true },
  });
  win.setMenuBarVisibility(false);
  win.loadFile(path.join(__dirname, 'renderer', 'index.html'));
  // the long move's service runs from the start, so the executor agents can use its API without a click; when it
  // exits (its stop file: a new version is put live that way, or a crash) it is started again, at most every 30 s
  ensureLongmove().then((r) => { if (!r.ok) console.error(r.error); }, (e) => console.error(String(e)));
  let moveRestartT = 0;
  setInterval(() => {
    if (quitting || !moveChild || moveChild.exitCode === null || Date.now() - moveRestartT < 30000) return;
    moveRestartT = Date.now();
    ensureLongmove().then((r) => { if (!r.ok) console.error(r.error); }, (e) => console.error(String(e)));
  }, 5000);
  win.on('closed', () => { stopTail(); win = null; });
  // electron . --start-all [--dry-run]: launch and start every module, as the 一键启动 button does
  const dryRun = process.argv.includes('--dry-run');
  if (process.argv.includes('--start-all')) win.webContents.once('did-finish-load', () => serial(() => startAll({ dryRun })).then(() => notify()));
});

app.on('window-all-closed', () => app.quit()); // before-quit stops the module children
