// Renderer: module strip, start / stop, process summary (table on demand), two log panes. All log text goes in via
// textContent (no HTML). Log formats: logs/collector.jsonl, logs/common.jsonl, logs/decide_<member>.jsonl, the
// "backoff", "deck_breath", "deck_all_off", "deck_handoff" and "deck_handoff_back" lines of logs/longmove.jsonl (main.js
// LONGMOVE_ONLY: no other line of it) and loot+'s key lines of
// logs/lootplus.jsonl (main.js LOOT_ONLY).
const $ = (s) => document.querySelector(s);
const MAX_ALL = 4000; // log lines kept for the full pane (the page shows at most as many rows)
const MAX_KEY = 2000;
const KEY_GAP_S = 15; // key pane: repeats of one member fold only when this close together
// key events, derived from the module logs (the modules write no separate key-event log)
const KEY_LABEL = { danger: '濒危救治', spot: '安全站位', breath: '水下呼吸', flee: '逃跑的怪', travel: '赶路不还手', retreat: '大撤退', polymorph: '变羊', trade: '交水', failed: '动作失败', death: '死亡/复活', main: '主力切换', bags: '包裹', loot: '拾取', idle: '静止', bagsfull: '包裹快满', blind: '守护看不到人', error: '错误' };
const KEY_TIP = { danger: '治疗的极速治疗、法师和盗贼的保命、骑士的保治疗', spot: '治疗、法师、盗贼的安全站位：选点（为什么、从哪到哪、轨迹第几个点、候选点淘汰原因）、找不到点、到位、到位 3 秒后复查、放弃的点；治疗看不到人时的跟随和停止跟随',
  breath: '水下无法呼吸（每个角色）：提示（开始憋气）→ 重要（剩 30 秒内）→ 警告（剩 20 秒内，主动上浮，每 5 秒再报一次）；水下卡住（10 秒没动 1 码：不再重发跟随；脱战或赶路不还手时剩 30 秒内就提前上浮，站着打架时不算；开关 breath_main_above 打开时（默认关），主力在它上面的水面能呼吸就不等 30 秒）；上浮前先停跟随；上浮方式（先去水平 8 码外、剩的气游得到的干地（最多比自己高 4 码，队友正站着的点 8 码）：自己的来路 / 站在干地上的队友 / 主力的来路；都没有才原地垂直往上，一次憋气最多试一次；再回最后能呼吸的点（游得到才算）、任何一个不在正上方的干地，最后才是游不到的回气点；什么都不知道就先不动、每 3 秒再找）、恢复呼吸；浮上来以后出水之前不发服务器跟随（走到主力站的位置），出水了再跟；主力还在水里时不跟随、不走向主力，先上岸，在岸上等主力出水再跟；等满 60 秒记一条关键事件，之后每 60 秒最多再记一条；在船、电车上（守护只观察）气在掉：每次一条；长途移动：开船后船上有人在水下掉气（甲板下），每人每趟一条',
  flee: '残血逃跑的怪（坦克、骑士、盗贼、法师）：开始逃跑时前方 20 码内有没有别的怪、近战追不追、追的判断变了、不再逃跑；近战停手是一条 stop_attack 动作',
  travel: '赶路时被怪打（公共模块统一判断，2026-12-06）：全队开始不还手、为什么恢复开打（被打的人低于 50%、3 只怪、精英、主力停下）、这场战斗结束（甩掉了 / 打完了）；近战停手是一条 stop_attack 动作',
  retreat: '大撤退（公共模块统一判断，2026-12-06）：开始（威胁、门槛、队伍实力、每只怪的分量）、不撤的原因、结束（脱离战斗 / 来路用完 / 走不动 / 撤了 20 秒同一只怪还在打同一个人）；各人来路走完、冰霜新星、停止攻击、撤退中的瞬发治疗、有人被 3 只以上围着打且血低于 50% 时治疗停下照常加血',
  trade: '法师给牧师、骑士交水（2026-12-08，默认关，decide/config.json water_handoff）：开始（给谁、几瓶、双方的水和空格）、成交、取消 / 超时（原因、在哪一步、多久不再给）；收方核对没过（原因、是否取消了交易）',
  loot: '战后拾取 loot+（lootplus，默认关）：每轮的汇总、待人工分配、让位、停止、需要卖店、拾取方式警告（loot 永远不销毁物品；旧日志里的清理行照样显示）',
  idle: '静止（采集，collector/idle.py）：有人 N 码内超过 T 秒没动（默认 3 码、180 秒；飞行、坐船、死亡、战斗中不算），每次站住只报一次，多人合并，至少隔 60 秒；同时发给订阅 idle 的 Orca 会话（只显示，不做动作）',
  bagsfull: '包裹快满 / 已满（采集，collector/bagwatch.py）：有人包裹空格 ≤ 阈值（默认 4 格，可按角色设）算快满，0 格算已满；快满报一次、变成已满再报一次，空格回到阈值 + 2 以上才重新算；多人合并，和静止共用限频；同时发给订阅 bags 的 Orca 会话（只显示，不做动作）',
  blind: '守护看不到人（采集，collector/blind.py）：采集连续 3 秒以上一个人都读不到（服务器忙、502、掉线），守护这时不行动；一次只出一条开始、一条结束（带总时长和原因）；10 秒以上另外发给订阅 blind 的 Orca 会话（只显示，不做动作）',
  failed: '服务器没接受的动作', error: '读取失败、规则错误、技能没配置、进程退出；公共模块某一步（来路记录、赶路不还手、大撤退）出错（本轮关掉那一步，五个守护照常收到文件；恢复正常的那一行在完整日志里）' };
const SRC_LABEL = { collector: '采集', common: '共享', heal: '治疗', tank: '坦克', paladin: '骑士', frost: '法师', rogue: '盗贼', longmove: '长途', lootplus: '拾取', grind: '刷怪' };
// row types of the full pane (format() sets f.type)
const TYPE_LABEL = { act: '动作', fail: '失败', hold: '等待', event: '事件', sys: '系统' };
const TYPE_TIP = { act: '守护发出的动作（含演练）', fail: '没成功的动作、读取失败、规则错误、进程退出',
  hold: '决策树停在哪个节点（本轮不动作），节点变了才记一行', event: '死亡/复活、主力切换、读取恢复、只观察', sys: '启动、停止、每分钟统计、设置变化' };
const HEALER = 'Owenheal';
// decision-tree nodes (decide/trees/*.py): the `by` path of an action, e.g. Owenheal/C_fight/C2_danger
const NODE = {
  A_breath: '上浮换气', A_no_pos: '读不到位置', B_out_of_combat: '脱战', C_fight: '战斗', casting: '施法中', C0_casting: '施法中',
  // A_breath's case table (decide/trees/breath.py TABLE, 2026-12-09 W1-W3, Supervisor msg_9405d7109706); the bare
  // A_breath above stays for older log lines
  unfollow: '上浮前先停跟随', surface_first: '开始上浮', surface_refused: '被拒：换下一种', surface_wait: '上浮中：等 3 秒',
  surface_unjudged: '上浮中：读数太旧，照原样重发', surface_there: '到了那个点：等到了以后读的呼吸条再判', surface_stalled: '没进展：换下一种', surface_on: '上浮中：照原样重发',
  heal_below_70: '补血', follow_main: '跟随主力', C1_retreat: '开打退后（已去掉）', C2_danger: '极速治疗', C2_mana_potion: '法力药水', C3_safe_spot: '安全站位',
  // a follow believed on that does not move it while the main walks off (decide/trees/shared.py follow_stalled,
  // Supervisor msg_e36503f2ceac B)
  follow_stalled: '跟随没带动：马上重发',
  stop_follow: '停止跟随', C1_sight_follow: '跟过去看到人', C4_heal: '常规治疗', C5_shadow_word_pain: '负面状态', C6_nothing: '无事可做',
  C2_survive: '保命', C3_group: '群体', walk_off: '离开近战', frost_nova: '冰霜新星', refresh_sheep: '续羊', polymorph: '变羊',
  C3_walk_off_sight: '冰环后撤点看不到就少退',
  flamestrike: '烈焰风暴', C4_line_of_sight: '视线', C4_nuke: '输出', C5_rescue: '解救队友',
  C3_rescue: '解救治疗', C3_control: '控制和群攻', C4_flee: '打逃跑的怪', stop_chase: '不追逃跑的怪', C0_stop_chase: '不追逃跑的怪',
  interrupt: '打断', R_retreat: '大撤退', walk: '往回走', T_travel: '赶路不还手', stop_attack: '停止攻击', instant_heal: '瞬发治疗',
  // held in place in a retreat (decide/trees/shared.py retreat_group rooted, Supervisor 2026-12-08 msg_1f58903c6869;
  // behind the switch retreat_rooted in decide/config.json, off by default)
  rooted: '被定身', stunned: '昏迷中不动', unread: '读不到状态，等定身时间到', hit_back: '原地反击', nuke: '原地输出',
  // 撤退 b: someone mobbed in a retreat, the healer heals as in a fight (decide/trees/healer.py MOBBED, scorecard #4);
  // instants on the mobbed between the legs (itself mobbed, the main beyond 30 yd, 8 s used: msg_f64cda038366)
  mobbed_heal: '有人被围：照常加血', mobbed_instant: '有人被围：边走边放瞬发', self_guard: '自己挨打：先护自己',
  // a ROOTED row's cast bar read out once the root is over; a bar of the retreat's start on a mobbed teammate kept as
  // 撤退 b's (decide/trees/shared.py rooted_bar_group, healer.py MOBBED adopt_bar; Supervisor msg_b6ee00c67622)
  rooted_bar: '定身时读的条：读完再走', adopt_bar: '撤退开始时的条给被围的人：接着读完',
  // tank
  drop_sheep: '不打羊', lock_out_of_view: '锁定目标看不见', no_target: '没有目标', taunt: '嘲讽', attack: '攻击', threat: '拉仇恨',
  hit: '在打', chase: '追目标', wait_coming: '等怪过来', wait_for_member: '等队友带怪', step_out: '上前接怪',
  far_lock: '远处的目标', in_instance: '副本里等怪过来', next_in_fight: '接着打下一只', coming: '等怪过来',
  on_healer: '去救治疗', near_mob: '改打贴身的怪', healer_far: '离治疗太远原地等', other_wait: '先等 4 秒再上前', instance_on_member: '副本里怪不过来：上前',
  outranked: '换打更危险的怪：上前', outranked_blocked: '换来的怪走不过去：放掉',
  // only sheep left (decide/trees/tank.py sheep_only, Supervisor msg_b282b61c5973 G1): the tank opens on one at once,
  // the rule in melee reach (C_fight/sheep_only) and the far-lock row (C_fight/far_lock/sheep_only), in an instance too;
  // the far-lock row sheep_blocked: that walk would pull a mob (or end too far from Owenheal), no order (the user's rule
  // "走不通就等", review-sheep-only-20261211 low 1)
  sheep_only: '只剩被变羊的怪：开打', sheep_blocked: '只剩被变羊的怪：走过去会惊怪，原地等',
  // an attacker only a member's status lists (decide/trees/tank.py FAR_LOCK, Supervisor msg_a988fd77cfd8 F3,
  // msg_172a340b7198 2): instances by id within 8 yd of its member; continents without a position 30 yd, 4 s
  unseen: '只在队员 status 里、没坐标：30 码内等 4 秒再按 id 攻击', hidden_on_member: '副本里只在 status 里、贴着队员：按 id 攻击',
  // paladin
  drop_controlled: '不打被控的怪', rescue: '解围治疗', save_healer: '保治疗', hammer_of_justice: '制裁之锤', hold: '保持',
  buffs: '加 buff', assist: '协助主力', idle: '待命', wait_threat: '等坦克仇恨', seal: '圣印', judgement: '审判',
  emergency_heal: '应急治疗', heal: '加血', heal_healer: '给治疗加血', self_save: '自救',
  // its own cast bar: only its self-save may cut it (C, Supervisor msg_93b5c09eaa35, 2026-12-09)
  C0_self_save: '读条中自救',
  // rogue
  C0_drop_controlled: '不打被控的怪', C1_survive: '保命', C2_interrupt: '打断', C3_protect_healer: '保护治疗', gouge: '凿击',
  walk_to_mob: '走向怪', C4_threat: '降仇恨', C5_assist: '协助主力', target_asleep: '目标被控', leash: '太远不追',
  // the mage's mana (decide/trees/mage.py, 2026-12-08)
  rest: '回蓝', drinking: '喝水中', conjure_more: '多造水', drink: '喝水', conjure: '造水', regen: '站着回蓝', restock: '备水',
  C5_wand: '蓝不够：魔杖或等',
  // the water hand-off (decide/trees/mage.py GIVE, decide/trees/handoff.py RECEIVE, 2026-12-08)
  W_handoff: '交水', handoff: '给水', cancel: '取消交易', offer: '放水', accept: '核对后接受', confirm: '确认成交', wait: '等对方', open: '开交易',
};
const DANGER_NODES = ['C2_danger', 'C2_survive', 'save_healer', 'C1_survive', 'emergency_heal', 'heal_healer', 'self_save'];
const allRows = []; // formatted rows {t, type, cls, label, text, parts, key, who, by, sig, daemon, member, seq, raw}
const keyRows = [];
const whoSeen = new Set();
const cutoff = { all: localStorage.getItem('clear-all') || '', key: localStorage.getItem('clear-key') || '' };
const after = (f, pane) => !cutoff[pane] || !f.t || String(f.t) > cutoff[pane];
let lastStatus = null;

// view choices, remembered across restarts
const store = {
  get: (k, d) => { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; } },
  set: (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* full / disabled */ } },
};
const hide = { who: new Set(store.get('ui-hide-who', [])), type: new Set(store.get('ui-hide-type', [])), kind: new Set(store.get('ui-hide-kind', [])) };
let fold = store.get('ui-fold', true) !== false;
let query = '';

// ---------------------------------------------------------------- formatting
const pad = (n, w = 2) => String(n).padStart(w, '0');
const hhmmss = (t) => {
  if (!t) return '';
  const d = new Date(t);
  return isNaN(d) ? String(t).slice(11, 23) : `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}.${Math.floor(d.getMilliseconds() / 100)}`;
};
const secs = (t) => (t ? Date.parse(t) / 1000 : NaN);

const nodePath = (by) => String(by || '').split('/').slice(1).map((p) => NODE[p] || p).join(' › ');
const nodeLast = (by) => { const p = String(by || '').split('/'); return NODE[p[p.length - 1]] || p[p.length - 1] || ''; };
const who = (id, name) => (name || (id != null ? `#${String(id).slice(-6)}` : ''));
const xyz = (p) => (Array.isArray(p) ? `(${p.map((v) => Math.round(v)).join(', ')})` : '');

function actText(a) {
  if (!a || typeof a !== 'object') return '';
  switch (a.do) {
    case 'cast': {
      const fb = (a.fallback || []).map((o) => o && o.spell).filter(Boolean);
      return `施放 ${a.spell}${a.target != null ? ' → ' + who(a.target, a.target_name) : ''}${a.target_pos ? ' @' + xyz(a.target_pos) : ''}`
        + (fb.length ? `（备选 ${fb.join('、')}）` : '');
    }
    case 'attack': return `攻击 ${who(a.target, a.target_name)}`;
    case 'stop_attack': return '停止攻击';
    case 'move': return `移动到 ${xyz(a.pos)}`;
    case 'follow': return `跟随 ${who(a.target, a.target_name)}`;
    case 'stop_follow': return '停止跟随';
    case 'use_item': {
      const fb = (a.fallback || []).map((o) => o && o.item).filter(Boolean);
      return `使用 ${a.item}` + (fb.length ? `（备选 ${fb.join('、')}）` : '');
    }
    // the water hand-off's trade actions (decide/execute.py TRADE, 2026-12-08)
    case 'trade_open': return `开交易 → ${who(a.target, a.target_name)}`;
    case 'trade_offer': return `放进交易窗口：物品 ${a.item}${a.count != null ? ` × ${a.count}（拆叠）` : '（整叠）'} → ${who(a.partner, a.partner_name)}`;
    case 'trade_accept_if': {
      const e = a.expect || {};
      const got = (e.get || []).map((x) => `${x.name || x.item} ≤ ${x.count}`).join('、');
      const give = (e.give || []).map((x) => `${x.name || x.item} ≤ ${x.count}`).join('、');
      return `核对交易后接受（对方 ${e.partner_name || who(e.partner)}；收 ${got || '无'}；给 ${give || '无'}${a.step === 'confirm' ? '；确认成交' : ''}）`;
    }
    case 'trade_cancel': return `取消交易 → ${who(a.partner, a.partner_name)}`;
    default: return JSON.stringify(a);
  }
}

const WHY = { cooldown: '冷却', gcd: '公共冷却', gcd_stuck: '公共冷却不走，换下一个', power: '缺蓝/怒/能量', target: '目标问题', transport: '连接出错，后面的不再试', other: '失败', absent: '包里没有',
  // Supervisor msg_01d4ec619ba4 A1 / A3 / A4 (decide/execute.py classify): casting something, its school locked out, the server busy
  busy: '正在施法，这一轮不再试，整轮等', school: '法术系被锁', server_busy: '服务器忙，不锁，换下一个' };
const DETAIL = { sight: '视线被挡', range: '距离不够', facing: '没面对目标', invalid: '目标无效' };
// same_target (A2): a spell before it on the same target was refused for sight / an invalid target this round;
// invalid_on (Supervisor msg_dd11195372cd option B): a type-restricted spell (Polymorph ...) the server called this mob,
// or 2 mobs of its name, an invalid target for ("by" id / name); school: its school was reported locked out this round
const SKIP = { not_ready: '未就绪', unknown: '未学会', disabled: '技能文件里禁用', same_target: '同一目标刚失败，跳过',
  invalid_on: '对这种怪无效，跳过', school: '同系被锁，跳过' };
const INVALID_BY = { id: '这只怪被拒过', name: '同名怪被拒过 2 只' };
const TRIED_HOLD = { gcd: '公共冷却', busy: '正在施法' };   // what holds every spell of the guard (skip not_ready with "hold")
const failText = (t) => `${DETAIL[t.detail] || WHY[t.why] || t.why}${t.marked === 'type' ? '（类型限制，这只怪不再放，链接着试）' : ''}${t.left_ms != null ? ` ${t.left_ms} 毫秒` : ''}${t.lock_s != null ? `，锁 ${t.lock_s} 秒` : ''}`;
const skipText = (t) => `${SKIP[t.skip] || t.skip}${t.hold ? `：${TRIED_HOLD[t.hold] || t.hold}` : ''}${t.after ? `（${DETAIL[t.after] || t.after}）` : ''}${t.by ? `（${INVALID_BY[t.by] || t.by}）` : ''}${t.school ? `（${t.school}）` : ''}`;
// the spells (or bag items) the executor tried, in order: [{c, s}] (c = c-ok / c-bad / c-skip / c-dry)
const triedParts = (r) => (r.tried || []).map((t) => { const n = t.spell || t.item; return (t.ok ? { c: 'c-ok', s: `${n}✓` } : t.dry_run ? { c: 'c-dry', s: `${n}` }
  : t.skip ? { c: 'c-skip', s: `${n}(${skipText(t)})` } : { c: 'c-bad', s: `${n}(${failText(t)})` }); });
function resultText(r) {
  if (!r) return '';
  const tried = triedParts(r).map((p) => p.s).join(' → ');
  if (r.ok === null || r.dry_run) return `演练，未发送${tried ? '：' + tried : ''}`;
  if (r.ok) return `成功${tried ? '：' + tried : ''}${r.ms != null ? `（${r.ms} ms）` : ''}`;
  return `失败：${tried || r.error || ''}`;
}
// the result as display parts: a badge, the chain of tried spells (left out when it only repeats the action's spell)
function resultParts(r, a) {
  if (!r) return [];
  const chain = triedParts(r).map((p, i) => ({ c: p.c, s: (i ? '→ ' : '') + p.s }));
  const plain = chain.length === 1 && a && (r.tried[0] || {}).spell === a.spell && r.ok !== false;
  const out = [r.ok === null || r.dry_run ? { c: 'badge dry', s: '演练' } : r.ok ? { c: 'badge ok', s: '✓' } : { c: 'badge bad', s: '✗ 失败' }];
  if (!plain) out.push(...chain);
  if (r.ok === false && !chain.length && r.error) out.push({ c: 'c-bad', s: String(r.error) });
  if (r.ok && r.ms != null) out.push({ c: 'ms', s: `${r.ms} ms` });
  return out;
}
// what makes two actions of one member "the same" for folding: action, spell, target (not the position of a move),
// node, and the result with its chain of tried spells
function actionSig(a, by, r) {
  const st = !r ? '-' : r.ok === null || r.dry_run ? 'dry' : r.ok ? 'ok' : 'bad';
  const chain = (r && r.tried || []).map((t) => `${t.spell}/${t.ok ? 1 : t.dry_run ? 'd' : t.skip || t.detail || t.why || ''}`).join(',');
  return `${a.do}|${a.spell || ''}|${a.do === 'move' ? '' : a.target ?? ''}|${by || ''}|${st}|${chain}|${r && r.ok === false ? r.error || '' : ''}`;
}

// the MCP connections of a minute summary (mcp_conn, collector/mcp.py keep-alive, Supervisor msg_e81509ec6635): new
// TCP+TLS connections this process opened, of how many requests, and why each one was opened
const CONN_WHY = { first: '新会话', idle: '空闲太久', closed: '服务器已断开', server_close: '服务器要求断开', error: '出错后', retry: '发送失败重发', proxy: '走代理不复用' };
const BACKOFF_WHY = { open_files: '服务器文件句柄用完：Too many open files', http_502: '502 Bad Gateway' };
function connText(c) {
  if (!c || typeof c !== 'object') return '';
  const why = Object.entries(c.why || {}).map(([k, v]) => `${CONN_WHY[k] || k} ${v}`).join('、');
  // a kept connection that answered nothing at all (review item 4): the server closed it as the request came
  const idle = Array.isArray(c.mid_idle_s) && c.mid_idle_s.length === 2
    ? `，当时空闲 ${c.mid_idle_s[0] === c.mid_idle_s[1] ? c.mid_idle_s[0] : c.mid_idle_s.join('–')} 秒` : '';
  const mid = c.closed_mid_request ? `；请求发出时连接正好被服务器断开 ${c.closed_mid_request} 次${idle}` : '';
  return `新建 MCP 连接 ${c.connects ?? 0} 次（${c.requests ?? 0} 个请求${c.reconnects ? `，重连 ${c.reconnects}` : ''}${why ? `；${why}` : ''}${mid}）`;
}
// the minute summary's backoff (collector/runner.py backoff_summary, review item 7): rounds in it, how many read the
// looks only, how long the one still on has lasted
function backoffSummary(b) {
  if (!b || typeof b !== 'object') return '';
  const held = b.held_rounds ? `，其中 ${b.held_rounds} 轮只读 look（额外读取每 ${b.extra_s ?? '?'} 秒一次）` : '，没人脱战，额外读取照常';
  return b.since_s != null ? `，退避中（已 ${Math.round(b.since_s)} 秒；这一分钟 ${b.rounds ?? '?'} 轮${held}）`
    : `，退避了 ${b.rounds ?? '?'} 轮${held}，已结束`;
}
const EXTRA_ZH = { status: 'status', wide: '宽视野', quest: '只看 NPC 的 look', bags: '包裹', qlog: '任务日志', equip: '装备', skills: '技能' };
// the minute summary's round timing (collector/runner.py, small-11 D): the longest time from one round's start to the
// next one's, and a round's time after its reads (the record, the snapshot write, the sightings, the summary); only
// what the line has (a collector before small-11 has neither)
function roundTiming(s) {
  const gap = s.gap_ms_max != null ? `，相邻两轮开始最多相隔 ${s.gap_ms_max} ms` : '';
  const post = s.post_ms_avg != null ? `，读完以后（写记录、整理、统计）每轮平均 ${s.post_ms_avg} ms、最慢 ${s.post_ms_max} ms` : '';
  return gap + post;
}
// loot+ phase 0 (collector/runner.py, collector/party_items.py): the quest_log / equipment / skills reads by their
// tool name (items_error / recovered lines), and the four switches of collector/config.json (0 = off) on the start,
// config and summary lines
const ITEMS_ZH = { quest_log: '任务日志', equipment: '装备', skills: '技能' };
const LOOTPLUS_TUN = [['loot_window_s', '尸体窗口'], ['quests_s', '任务日志'], ['equip_s', '装备'], ['skills_s', '技能']];
function lootplusTun(c, was, each) {
  // c: the start line or a config line's new values; was: the old values (a config line) or null; each: '每人每' or '每'.
  // Only the keys the line has: nothing for a line of the collector before loot+
  const now = (k, name, v) => (k === 'loot_window_s' ? (v ? `${name} ${v} 秒` : `${name}关`) : v ? `${name}${each} ${v} 秒` : `不读${name}`);
  const before = (k, v) => (k === 'loot_window_s' ? (v ? ` ${v} 秒` : '关') : v ? `每 ${v} 秒` : '不读');
  return LOOTPLUS_TUN.filter(([k]) => c[k] != null).map(([k, name]) => {
    const prev = was ? was[k] ?? 0 : c[k];   // a key the old values lack: it was off (0, the default)
    return `，${now(k, name, c[k])}${prev !== c[k] ? `（原来${before(k, prev)}）` : ''}`;
  }).join('');
}
// the minute summary's loot+ phase 0 counts (collector/runner.py lootplus_summary): the quest_log / equipment /
// skills reads, the data/party_items.json writes that failed, the corpse window
function lootplusSummary(s) {
  const it = s.items && typeof s.items === 'object' ? `，读任务日志 / 装备 / 技能 ${s.items.reads ?? 0} 次${s.items.failed ? `（失败 ${s.items.failed}）` : ''}`
    + `${s.items.write_failed ? `，party_items.json 写入失败 ${s.items.write_failed} 次（文件被别的程序占着，30 秒后再试）` : ''}` : '';
  const w = s.loot_window && typeof s.loot_window === 'object'
    ? `，尸体窗口开了 ${s.loot_window.rounds ?? 0} 轮（去掉 alive 的 look ${s.loot_window.corpse_looks ?? 0} 次，其中满 40 的 ${s.loot_window.full ?? 0} 次）` : '';
  return it + w;
}
// the minute summary's mob target trace (collector/mobtrace.py, Supervisor msg_3430340156c4 D): lines written to
// logs/mobtrace.jsonl in the fight rounds of this minute, and the writes that failed (the round went on)
function mobtraceSummary(s) {
  const m = s.mobtrace;
  if (!m || typeof m !== 'object') return '';
  return `，怪物目标追踪 ${m.lines ?? 0} 行${m.failed ? `（写入失败 ${m.failed} 次${m.error ? '：' + m.error : ''}）` : ''}`;
}

// an Orca terminal handle cut for a row: term_ and the first 8 of its uuid (the full one on hover in the 会话 panel)
function shortHandle(h) { return typeof h === 'string' && /^term_[0-9a-f]{8}-/.test(h) ? h.slice(0, 13) + '…' : String(h ?? '?'); }

function formatCollector(r, t) {
  if (r.started) return { t, type: 'sys', cls: 'c-event', label: '启动', text: `每 ${r.poll_s} 秒读一次 ${(r.members || []).length} 人的 look，status（${(r.status_fields || []).join('/')}）每人每 ${r.status_s} 秒一次，怪物范围 ${r.range_yd} 码${r.bags_s ? `，包裹每人每 ${r.bags_s} 秒看一次（≤ ${r.bags_low_free} 格提醒）` : r.bags_s === 0 ? '，不看包裹' : ''}${lootplusTun(r, null, '每人每')}${r.sightings ? '，视野缓存 ' + r.sightings : ''}${r.parent_pid ? '' : '（不是应用启动的）'}` };
  if (r.summary) {
    const s = r.summary;
    const lf = typeof s.look_failed === 'object' && s.look_failed ? Object.entries(s.look_failed).map(([n, c]) => `${n} ${c}`).join('、') : s.look_failed || '';
    return { t, type: 'sys', cls: 'c-event', label: '统计', text: `${s.seconds} 秒 ${s.rounds} 轮，每秒 ${s.calls_per_s} 次调用（look ${s.look}，status ${s.status}${s.wide_look != null ? `，宽视野 look ${s.wide_look}` : ''}），每轮平均 ${s.round_ms_avg} ms、最慢 ${s.round_ms_max} ms${roundTiming(s)}`
      + `${lf ? '，look 失败 ' + lf : ''}${s.timeouts ? '，超时 ' + s.timeouts + ' 人次' : ''}${s.status_failed ? '，status 失败 ' + s.status_failed : ''}${s.write_failed ? '，写入失败 ' + s.write_failed : ''}${s.errors ? '，出错 ' + s.errors : ''}${s.bags ? `，看包裹 ${s.bags} 次${s.bags_failed ? `（失败 ${s.bags_failed}）` : ''}` : ''}${lootplusSummary(s)}${mobtraceSummary(s)}${backoffSummary(s.backoff)}${s.mcp_conn ? '，' + connText(s.mcp_conn) : ''}` };
  }
  // the standing-still watch and the Orca sessions (collector/idle.py, collector/orca.py; commander msg_67bb4cbac3b0):
  // an idle alert is the key event 静止 (display only); sends, registrations and their errors are plain rows
  if (r.idle === 'alert') {
    const ms = Array.isArray(r.members) ? r.members : [];
    const st = r.state || {};
    const who = ms.map((x) => `${x.name || '?'} 在 ${x.zone || '?'}${Array.isArray(x.pos) ? ` (${x.pos.slice(0, 3).map((v) => Math.round(v)).join(',')})` : ''} ${x.still_s ?? '?'} 秒没动`).join('；');
    const to = Array.isArray(r.sent_to) ? r.sent_to : [];
    const drop = Array.isArray(r.dropped) ? r.dropped : [];
    const sent = to.length ? `，已发给 ${to.map(shortHandle).join('、')}` : drop.length ? '' : '，没有会话订阅 idle（没发）';
    const dropped = drop.length ? `，${drop.map(shortHandle).join('、')} 在退避中没发` : '';
    return { t, type: 'event', cls: 'c-incident', label: '静止', key: 'idle', who: ms.length === 1 ? ms[0].name : null,
      text: `${who || '?'}（travel ${st.travel || '?'}，longmove ${st.longmove || '?'}，grind ${st.grind ? '在跑' : '没在跑'}）${sent}${dropped}` };
  }
  if (r.idle === 'config') {
    const c = r.config || {};
    const per = c.members && Object.keys(c.members).length ? `；单独设置 ${Object.entries(c.members).map(([n, v]) => `${n} ${v.distance_yd ?? c.distance_yd} 码 ${v.after_s ?? c.after_s} 秒`).join('、')}` : '';
    return { t, type: 'sys', cls: 'c-event', label: '静止', key: null,
      text: `静止检测${c.enabled === false ? '关闭' : '开启'}：${c.distance_yd ?? '?'} 码内超过 ${c.after_s ?? '?'} 秒算静止，两条消息至少隔 ${c.min_gap_s ?? '?'} 秒${c.report_combat ? '，战斗中也报' : ''}${c.report_dead ? '，死亡也报' : ''}${per}` };
  }
  // the bag watch (collector/bagwatch.py; commander msg_23e599596ca3): low / full is the key event 包裹快满 (display only)
  if (r.bags_watch === 'alert') {
    const ms = Array.isArray(r.members) ? r.members : [];
    const full = ms.some((x) => x.level === 'full');
    const who = ms.map((x) => `${x.name || '?'} ${x.level === 'full' ? '已满' : '快满'}：剩 ${x.free ?? '?'}/${x.total ?? '?'} 格（≤ ${x.low_free ?? '?'} 格算快满），在 ${x.zone || '?'}${Array.isArray(x.pos) ? ` (${x.pos.slice(0, 3).map((v) => Math.round(v)).join(',')})` : ''}`).join('；');
    const to = Array.isArray(r.sent_to) ? r.sent_to : [];
    const drop = Array.isArray(r.dropped) ? r.dropped : [];
    const sent = to.length ? `，已发给 ${to.map(shortHandle).join('、')}` : drop.length ? '' : '，没有会话订阅 bags（没发）';
    const dropped = drop.length ? `，${drop.map(shortHandle).join('、')} 在退避中没发` : '';
    return { t, type: 'event', cls: full ? 'c-error' : 'c-incident', label: full ? '包裹已满' : '包裹快满', key: 'bagsfull',
      who: ms.length === 1 ? ms[0].name : null, text: `${who || '?'}${sent}${dropped}` };
  }
  if (r.bags_watch === 'config') {
    const c = r.config || {};
    const per = c.members && Object.keys(c.members).length ? `；单独设置 ${Object.entries(c.members).map(([n, v]) => `${n} ${v.low_free ?? c.low_free} 格`).join('、')}` : '';
    return { t, type: 'sys', cls: 'c-event', label: '包裹快满', key: null,
      text: `包裹快满检测${c.enabled === false ? '关闭' : '开启'}：空格 ≤ ${c.low_free ?? '?'} 格算快满，0 格算已满${per}` };
  }
  if (r.bags_watch_error) return { t, type: 'fail', cls: 'c-error', label: '包裹快满', key: 'error', text: `包裹快满检测出错（不影响采集）：${r.bags_watch_error}` };
  // collector/blind.py (wow commander msg_0e06f5859ea9): the party unseen 3 s and more is the key event 守护看不到人
  if (r.blind === 'begin' || r.blind === 'end' || r.blind === 'tell') {
    const zh = { busy: '服务器忙', not_in_world: '掉线', '502': '游戏接口 502', timeout: '超时', other: '其他' };
    const cs = Object.entries(r.causes || {}).sort((a, b) => b[1] - a[1]).map(([c, k]) => `${zh[c] || c} ${k}`).join('、');
    if (r.blind === 'begin') return { t, type: 'event', cls: 'c-error', label: '守护看不到人', key: 'blind',
      text: `采集已经 ${r.after_s ?? '?'} 秒一个人都读不到（${cs || '?'}），守护这时不行动` };
    if (r.blind === 'tell') {
      const to = Array.isArray(r.sent_to) ? r.sent_to : [];
      return { t, type: 'event', cls: 'c-error', label: '守护看不到人', key: 'blind',
        text: `已经 ${r.after_s ?? '?'} 秒看不到人${to.length ? `，已通知 ${to.map(shortHandle).join('、')}` : ''}${Array.isArray(r.dropped) && r.dropped.length ? `，${r.dropped.map(shortHandle).join('、')} 在退避中没发` : ''}${!to.length && !(Array.isArray(r.dropped) && r.dropped.length) ? '，没有会话订阅 blind（没发）' : ''}` };
    }
    return { t, type: 'event', cls: 'c-event', label: '守护看不到人', key: 'blind',
      text: `恢复：共 ${r.after_s ?? '?'} 秒看不到人（${cs || '?'}）${r.told ? '，已通知过会话' : ''}` };
  }
  if (r.blind_error) return { t, type: 'fail', cls: 'c-error', label: '守护看不到人', key: 'error', text: `看不到人检测出错（不影响采集）：${r.blind_error}` };
  if (r.idle_error) return { t, type: 'fail', cls: 'c-error', label: '静止', key: 'error', text: `静止检测出错（不影响采集）：${r.idle_error}` };
  if (r.orca === 'register') return { t, type: 'sys', cls: 'c-event', label: '会话', key: null,
    text: `${r.updated ? '更新' : '注册'}会话 ${shortHandle(r.handle)}：${r.role || '?'}，收 ${(r.events || []).join('、') || '?'}` };
  if (r.orca === 'unregister') return { t, type: 'sys', cls: 'c-event', label: '会话', key: null, text: `注销会话 ${shortHandle(r.handle)}` };
  const sim = r.simulate ? '模拟' : '';
  if (r.orca_send === 'ok') return { t, type: 'event', cls: 'c-event', label: '会话', key: null,
    text: `${r.event || '?'} ${sim}消息已发给 ${shortHandle(r.handle)}${r.message_id ? `（${r.message_id}）` : ''}` };
  if (r.orca_send === 'failed') return { t, type: 'fail', cls: 'c-error', label: '会话', key: null,
    text: `${r.event || '?'} ${sim}消息发给 ${shortHandle(r.handle)} 失败：${r.error || '?'}${r.fails != null ? `（连续 ${r.fails} 次，${Math.round(r.backoff_s ?? 0)} 秒内不再发给它）` : '（会话已注销）'}` };
  if (r.orca_send === 'dropped') {
    const why = { backoff: '在退避中', unregistered: '已经注销', close: `采集退出时还在队列里（${r.count ?? '?'} 条）` }[r.why] || '在退避中（或队列满）';
    return { t, type: 'event', cls: 'c-incident', label: '会话', key: null,
      text: `${r.event ? r.event + ' ' : ''}${sim}消息没发给 ${(r.handles || []).map(shortHandle).join('、') || '?'}：${why}` };
  }
  if (r.orca_error) return { t, type: 'fail', cls: 'c-error', label: '会话', key: 'error', text: `会话出错（不影响采集）：${r.orca_error}` };
  if (r.config) return { t, type: 'sys', cls: 'c-event', label: '设置', text: `轮询 ${r.config.poll_s} 秒，status 每 ${r.config.status_s} 秒，范围 ${r.config.range_yd} 码（原来 ${r.was?.poll_s} 秒 / ${r.was?.status_s} 秒 / ${r.was?.range_yd} 码）${r.config.bags_s ? `，包裹每 ${r.config.bags_s} 秒、≤ ${r.config.bags_low_free} 格提醒` : r.config.bags_s === 0 ? '，不看包裹' : ''}${r.config.bags_s != null ? `（原来${r.was?.bags_s ? ` ${r.was.bags_s} 秒、${r.was?.bags_low_free} 格` : '不看'}）` : ''}${lootplusTun(r.config, r.was, '每')}` };
  if (r.config_error) return { t, type: 'fail', cls: 'c-error', label: '设置', text: `collector/config.json 读不了：${r.config_error}`, key: 'error' };
  if (r.sightings_error) return { t, type: 'fail', cls: 'c-error', label: '视野缓存', text: `视野缓存出错（不影响采集）：${r.sightings_error}（第 ${r.count} 次）`, key: 'error' };
  if (r.sightings_http_error) return { t, type: 'fail', cls: 'c-error', label: '视野缓存', text: `视野缓存网页开不了（端口 ${r.port}，可能被占用）：${r.sightings_http_error}；采集照常`, key: 'error' };
  // the backoff (collector/runner.py BACKOFF_POLL_S, Supervisor msg_e81509ec6635; what it slows: msg_06198deb6b23):
  // the backend's sidecar out of file handles ("Too many open files") or a 502 -> the extra reads (status, the wide
  // look, the NPC-only look, bags) at most every 3 s while nobody fights, the looks every round as always, until 60 s
  // without one. A line without extra_s is from the first version (one round every 3 s)
  if (r.backoff === 'start') {
    const at = r.member ? `：${r.member}${r.call ? ' ' + r.call : ''}${r.late ? '（超过截止时间后才回来的）' : ''} 出错：${r.error || '?'}` : '';
    const what = (Array.isArray(r.slowed) ? r.slowed : []).map((k) => EXTRA_ZH[k] || k).join('、') || '额外读取';
    const text = r.extra_s == null
      ? `后端出错（${BACKOFF_WHY[r.why] || r.why || '?'}），采集放慢到每 ${r.poll_s ?? '?'} 秒一轮，${r.clear_s ?? '?'} 秒不再出这种错就回到每 ${r.configured_s ?? '?'} 秒${at}`
      : `后端出错（${BACKOFF_WHY[r.why] || r.why || '?'}），采集的额外读取（${what}）放慢到每 ${r.extra_s} 秒一次（有人在战斗时照常${r.combat ? '，现在就有人在打，脱战后才放慢' : ''}），每人的 look 照常每 ${r.poll_s ?? '?'} 秒一轮；${r.clear_s ?? '?'} 秒不再出这种错就恢复${at}`;
    return { t, type: 'event', cls: 'c-incident', label: '退避', key: 'error', who: r.member || null, text };
  }
  if (r.backoff === 'end') return { t, type: 'event', cls: 'c-event', label: '退避', key: null,
    text: r.held_rounds == null
      ? `后端 ${r.clear_s ?? '?'} 秒没再出这种错，采集回到每 ${r.poll_s ?? '?'} 秒一轮（放慢了 ${r.after_s ?? '?'} 秒，其间 ${r.error_rounds ?? '?'} 轮出错）`
      : `后端 ${r.clear_s ?? '?'} 秒没再出这种错，采集的额外读取恢复照常（退避了 ${r.after_s ?? '?'} 秒，其间 ${r.error_rounds ?? '?'} 轮出错，${r.held_rounds} 轮只读了 look）` };
  if (r.member && r.life) return { t, type: 'event', cls: r.life === 'died' ? 'c-error' : 'c-event', label: '成员', text: `${r.member} ${r.life === 'died' ? '死亡' : '复活'}`, key: 'death', who: r.member };
  if (r.member && r.bags) {
    const low = r.bags === 'low';
    return { t, type: 'event', cls: low ? 'c-incident' : 'c-event', label: '包裹', key: 'bags', who: r.member,
      text: low ? `${r.member} 包裹快满了：只剩 ${r.free}/${r.total} 格（≤ ${r.low_free} 格就提醒）`
        : r.recovered ? `${r.member} 包裹又能看了：剩 ${r.free}/${r.total} 格` : `${r.member} 包裹又有空位了：剩 ${r.free}/${r.total} 格` };
  }
  if (r.member && r.bags_error) return { t, type: 'fail', cls: 'c-error', label: '包裹', key: 'bags', who: r.member,
    text: `${r.member} 看不了包裹：${r.bags_error}（${r.again_s ?? '?'} 秒后再试，沿用上次的读数）` };
  // loot+ phase 0 (collector/runner.py learn_items): a quest_log / equipment / skills read that fails (the first of a
  // run) and the next good one. Only data/party_items.json misses it: no failed member, no key event (review
  // lootplus-p0-20261209 item 1: these fell into the member branch below, "读取失败：undefined")
  if (r.member && r.items_error) return { t, type: 'fail', cls: 'c-error', label: '队员物品', key: null, who: r.member,
    text: `${r.member} 读不了${ITEMS_ZH[r.read] || r.read || '队员物品'}：${r.items_error}（${r.again_s ?? '?'} 秒后再试，沿用上次的读数）` };
  // collector/questparty.py's quest rate lines (commander msg_19e7353a3420: 19:53 the five's "turnin" of Raptor Mastery
  // fell into the member branch below, "读取失败：undefined" as key errors): a turn-in is a plain event; another kind
  // shows its fields as they are, no error either
  if (r.member && r.questrate != null) {
    if (r.questrate === 'turnin') {
      return { t, type: 'event', cls: 'c-event', label: '任务', key: null, who: r.member,
        text: `${r.member} 交了任务 ${r.title || '?'}${r.quest != null ? `（${r.quest}）` : ''}` };
    }
    const { t: _t, member: _m, ...rest } = r;
    return { t, type: 'event', cls: 'c-event', label: '任务', key: null, who: r.member, text: `${r.member} 任务记录：${JSON.stringify(rest)}` };
  }
  if (r.member && r.items && r.recovered) return { t, type: 'event', cls: 'c-event', label: '队员物品', key: null, who: r.member,
    text: `${r.member} 又能读${ITEMS_ZH[r.items] || r.items}了` };
  if (r.member) {
    const ok = r.state === 'ok';
    return { t, type: ok ? 'event' : 'fail', cls: ok ? 'c-event' : 'c-error', label: '成员', text: ok ? `${r.member} 恢复读取` : `${r.member} 读取失败：${r.state}`, key: ok ? null : 'error', who: r.member };
  }
  return null;
}

// the long move (logs/longmove.jsonl): main.js passes only its "backoff" lines, when it starts / stops following the
// collector's backoff (longmove/engine.py _follow_backoff, Supervisor msg_c559a8784f0f): its own game calls each
// member's at least pace_s apart meanwhile; one line a minute at most (flips: changes in between, late_s: how late);
// and its "deck_breath" lines (engine.py _deck_check, small-3 item 2): a member counted aboard a ship whose breath
// drains while it sails (nothing can move him then), one a member a ride, a key event 水下呼吸; and its "deck_all_off"
// lines (engine.py _all_off_watch, extra fix round item 3, Supervisor msg_2269fa712ca3): someone was still under the
// deck just before it sailed, so all five were told to get off it to wait for the next one (fix round item 4, once a
// trip), and a status read after that shows them all off (ok) or the ship left without that (ok false: who still
// showed aboard), a key event 水下呼吸; the "deck_leave" line of the order itself stays on the long move's page; follow-up
// 2 (review-small3-followup2-20261210, Supervisor msg_0c11013bce27 / msg_e1df68322981): ok only once the ship sailed
// settle s with nobody back on it (sail_s), retaken: shown off, then aboard again; a wait on the pier ship_wait_yd off
// the ship (to, off_yd); and its "deck_handoff" lines (engine.py _handoff): one in the water beside the docked ship whose
// board_transport did not take him back twice, his breath draining, handed to the guards (handoff in deck_all_off:
// the others left the ship for him), a key event 水下呼吸; and its "deck_handoff_back" lines (engine.py _handoff_back,
// fix round 4 item 1): a fresh status read after the handoff says he is aboard again, the handoff is over and the long
// move sees to him as to anyone aboard (review-small3-followup4-20261210 low 2), a key event 水下呼吸; and its
// "sheep_read" lines (G2, longmove/sheep.py SheepWatch; review-sheep-only-20261211 nit 4): the guards' marks could not
// be read (a bad file, a file being replaced, the folder): failed, the first read of a streak (known: the sheep still
// counted, the readable files' and the last good read's); gave_up, the reads past READ_TRIES (3): as if none were left
// where it cannot read; a key event 错误 (读取失败); loot+ writes the same two (formatLoot)
const sheepRead = (r, t, who, held, wait) => (r.how === 'gave_up'
  ? { t, type: 'fail', cls: 'c-error', label: '变羊标记', key: 'error',
    text: `${who}连续 ${r.fails ?? '?'} 次读不到变羊标记：不再为读不到的标记等，当作那里没有羊（${r.error || '?'}）` }
  : { t, type: 'fail', cls: 'c-incident', label: '变羊标记', key: 'error',
    text: `${who}读不到变羊标记（${r.error || '?'}）：${r.known ? `还知道的 ${r.known} 只羊照算，${held}` : `${wait}，连着几次读不到就当作没有羊`}` });
const DECK_WHY = { swimming: '在游泳', low: '比主力低 1.5 码以上（甲板下）', off: '显示不在船上', breath: '呼吸条在掉',
  handoff: '在船边水下上不了船，交给了守护' };
function formatLongmove(r, t) {
  if (r.event === 'deck_all_off') {
    const list = (x) => (Array.isArray(x) && x.length ? x.join('、') : '');
    const hand = Array.isArray(r.handoff) ? r.handoff : [];
    const under = (Array.isArray(r.members) ? r.members : []).filter((n) => !hand.includes(n));
    const lead = [under.length ? `船上 ${under.join('、')} 在甲板下掉气` : '', hand.length ? `${hand.join('、')} 在船边水下上不了船（交给了守护）` : '']
      .filter(Boolean).join('，') || '船上 ? 在甲板下掉气';
    const all = hand.length && !under.length ? '其余的人' : '全员';
    const why = Object.entries(r.why && typeof r.why === 'object' ? r.why : {})
      .map(([n, w]) => `${n} ${(Array.isArray(w) ? w : []).map((x) => DECK_WHY[x] || x).join('、')}`).join('；');
    const failed = list(r.failed) ? `；${list(r.failed)} 的 leave_transport 第一次没成功，又发了` : '';
    if (r.ok === false) {
      const parts = [list(r.aboard) ? `${list(r.aboard)} 还在船上${list(r.retaken) ? `（${list(r.retaken)} 下来以后又被带回了船上）` : ''}` : '',
        list(r.unseen) ? `${list(r.unseen)} 下船后没有新的状态` : '']
        .filter(Boolean).join('，');
      return { t, type: 'event', cls: 'c-error', label: '呼吸', key: 'breath', who: (r.aboard || r.members || [])[0] || null,
        text: `${lead}，开船前叫了${all}下船，没能确认都下来了：${parts || '?'}`
          + `（叫下船时还有 ${r.sails_in ?? '?'} 秒开船，过了 ${r.after_s ?? '?'} 秒${r.sailed ? '，船已经开了' : ''}${why ? `；${why}` : ''}）${failed}` };
    }
    const where = r.how === 'pier'
      ? (r.to ? `不知道岸上的点，在码头离船 ${r.off_yd ?? '?'} 码的地方 ${xyz(r.to)} 等下一班` : '不知道岸上的点，在码头原地等下一班')
      : r.to ? `下一班在岸上 ${xyz(r.to)} 等${r.dry_yd != null ? `（离码头 ${r.dry_yd} 码）` : ''}` : '等下一班';
    const seen = r.sail_s != null ? `船开走 ${r.sail_s} 秒后的状态显示都不在船上、没人被带回船上` : `${r.after_s ?? '?'} 秒后的状态显示都不在船上`;
    return { t, type: 'event', cls: 'c-error', label: '呼吸', key: 'breath', who: (r.members || [])[0] || null,
      text: `${lead}，开船前${all}下船了（还有 ${r.sails_in ?? '?'} 秒开船时叫的，${seen}`
        + `${why ? `；${why}` : ''}），${where}${failed}；这一趟只做这一次` };
  }
  if (r.event === 'deck_handoff') {
    const then = r.then === 'all_off' ? '；开船前其余的人下船，等下一班'
      : r.then === 'split' ? '；这一趟已经叫过全员下船或不知道什么时候开船：船开走就按分开停下' : '';
    const move = r.moved ? `（这一轮叫他 move_to 去岸上 ${xyz(r.to)}）`
      : r.to ? `（去岸上 ${xyz(r.to)} 的 move_to 还没发出去，下一轮再发）` : '';
    return { t, type: 'event', cls: 'c-error', label: '呼吸', key: 'breath', who: r.member || null,
      text: `${r.member || '?'} 在船边水下，${r.boards ?? '?'} 次 board_transport 都没让他上船，呼吸条在掉（剩 ${r.left_s ?? '?'} 秒）：`
        + `交给守护上浮，这一班长途移动不再给他发命令${move}${then}${r.sails_in != null ? `（离开船还有 ${r.sails_in} 秒）` : ''}` };
  }
  if (r.event === 'deck_handoff_back') {
    const also = (Array.isArray(r.why) ? r.why : []).map((x) => DECK_WHY[x] || x).join('、');
    return { t, type: 'event', cls: 'c-incident', label: '呼吸', key: 'breath', who: r.member || null,
      text: `${r.member || '?'} 又在船上了（交给守护 ${r.after_s ?? '?'} 秒后，新的状态显示他在船上${also ? `，${also}` : ''}）：`
        + `交出结束，长途移动照常管他（开船前检查照常修他）${r.at ? `，在 ${xyz(r.at)}` : ''}` };
  }
  if (r.event === 'deck_breath') {
    const also = (Array.isArray(r.why) ? r.why : []).filter((x) => x !== 'breath').map((x) => DECK_WHY[x] || x).join('、');
    const why = r.state === 'moving' ? '船在开，动不了他'
      : r.state ? '已经不在上船的码头，不再动他' : '看不到船（换了大陆地图以后），动不了他';
    return { t, type: 'event', cls: 'c-error', label: '呼吸', key: 'breath', who: r.member || null,
      text: `船上 ${r.member || '?'} 在水下掉气（剩 ${r.left_s ?? '?'} 秒）：${why}，这一趟只记这一次${also ? `；还${also}` : ''}`
        + `${r.at ? `，在 ${xyz(r.at)}` : ''}${r.main_z != null ? `（主力 z ${r.main_z}）` : ''}` };
  }
  if (r.event === 'sheep_read') return sheepRead(r, t, '长途移动', '等它们被杀了（或变羊到期）再走', '先等一下');
  // its stops, dives, strikes and the unmeasured pier's dry end (commander msg_1bfdbec8e649 b1: 13:21:50 Coral Shark and
  // 13:22:36 the main out of air stopped it, neither showed here); stop and dive are key events, stuck is not
  if (r.event === 'stop') {
    return { t, type: 'fail', cls: 'c-error', label: '长途停下', key: 'error',
      text: `长途移动停下${r.segment != null ? `（第 ${r.segment} 段` : '（'}${r.after_s != null ? `，出发 ${Math.round(r.after_s)} 秒后` : ''}）：${r.why || '?'}`
        + `${r.split ? '；队伍分开停下' : ''}` };
  }
  if (r.event === 'dive') {
    return { t, type: 'event', cls: 'c-error', label: '呼吸', key: 'breath',
      text: `长途移动：主力第 ${r.n ?? '?'} 次潜到水下 ${xyz(r.at)}${r.air ? `，上次有气的点 ${xyz(r.air)}` : ''}${r.floor ? '（按水面高度走）' : ''}` };
  }
  if (r.event === 'stuck') {
    return { t, type: 'event', cls: 'c-incident', label: '卡住', key: null,
      text: `长途移动：主力在 ${xyz(r.at)} 卡住（第 ${r.strike ?? '?'} 次${r.how === 'still' ? '，没有动' : r.how ? `，${r.how}` : ''}），`
        + `发的点 ${xyz(r.sent)}${r.route_left_yd != null ? `，路线还剩 ${r.route_left_yd} 码` : ''}` };
  }
  if (r.event === 'dock_wet') {
    return { t, type: 'event', cls: 'c-error', label: '码头', key: 'breath',
      text: `长途移动：${r.name || '码头'} 的码头点是船在水上的停靠点 ${xyz(r.pier)}（没有实测的栈桥点），路线在 ${xyz(r.wet)} 下到水里；`
        + `停在最后一个干燥的路点 ${xyz(r.at)}（离停船点 ${r.pier_yd ?? '?'} 码），到了就交回执行者` };
  }
  // its refused game calls (commander msg_f81c2d4d0d70 (3): 17:13:55-17:15:08, 24 move_to to the flying Owenfrost):
  // a run of the same member, tool and error folds into one row ×N (placer: foldAs stands in for the member)
  if (r.event === 'call_failed') {
    const err = String(r.error || '?').replace(new RegExp(`^${r.tool || ''}: (ERR )?`), '');
    const a = r.args && r.args.x != null ? ` ${xyz([r.args.x, r.args.y, r.args.z])}` : '';
    return { t, type: 'fail', cls: 'c-error', label: '长途调用', key: 'error', who: r.member || null,
      text: `长途移动给 ${r.member || '?'} 的 ${r.tool || '?'}${a} 被拒绝：${err}`,
      foldAs: `longmove:${r.member || ''}`, sig: `call_failed|${r.member || ''}|${r.tool || ''}|${err}` };
  }
  // commander msg_81c854748ec7: the asked end 15+ yd above / below the walk's start or the plan's end, < 50 yd across
  if (r.event === 'end_level') {
    return { t, type: 'event', cls: 'c-incident', label: '终点高度', key: 'error',
      text: `长途移动${r.segment != null ? `第 ${r.segment} 段` : ''}：${r.why || `终点 ${xyz(r.end)} 和 ${xyz(r.ref_pos)} 高度差 ${r.dz ?? '?'} 码，确认 z`}` };
  }
  // msg_7aad48169489 (2): shallow water, the walk swims on instead of the W5 wait; off / no: the wait as before
  if (r.event === 'shallow_swim') {
    const WHY = { no_surface: '不知道水面', deep_here: '主力离水面超过 2 码', deep_ahead: '前面的路线比水面低 3 码以上', air: '有人的气不到 40 秒', no_progress: '3 秒没前进 2 码' };
    const wet = Object.entries(r.wet || {}).map(([n, v]) => `${n}${v != null ? ` ${v} 秒` : ''}`).join('、');
    const facts = `${r.ref_z != null ? `水面参考 z ${r.ref_z}` : ''}${r.at ? `，主力 ${xyz(r.at)}` : ''}${wet ? `；掉气：${wet}` : ''}`;
    if (r.state === 'on') return { t, type: 'event', cls: 'c-event', label: '浅水', key: 'breath', text: `长途移动：浅水，不停下等，沿水面继续游（${facts}）` };
    if (r.state === 'done') return { t, type: 'event', cls: 'c-event', label: '浅水', key: null, text: `长途移动：浅水游过去了，大家都能呼吸（${r.after_s ?? '?'} 秒）` };
    return { t, type: 'event', cls: 'c-incident', label: '浅水', key: 'breath',
      text: `长途移动：${r.state === 'off' ? '浅水游泳中止' : '不按浅水游'}（${WHY[r.why] || r.why || '?'}），照旧停下等人浮上来（${facts}）` };
  }
  if (r.event === 'ride_astray') {
    const who = Object.entries(r.members || {}).map(([n, w]) => `${n}（${w}）`).join('、') || '?';
    return { t, type: 'event', cls: 'c-error', label: '分开', key: 'error',
      text: `长途移动：${who} 不在${r.kind === 'tram' ? '地铁站' : '码头'}（这次乘坐的地图 map ${r.ride_map ?? '?'}，阶段 ${r.stage || '?'}）：等他回来，不给他发 move_to、不上车，60 秒还不在就停下` };
  }
  if (r.event !== 'backoff') return null;
  const more = `${r.flips ? `；这一分钟里还变过 ${r.flips} 次` : ''}${r.late_s ? `；${r.late_s} 秒前就变了（一分钟只记一行）` : ''}`;
  if (r.backoff === 'start') {
    const since = r.since ? hhmmss(r.since).slice(0, 8) : '';
    return { t, type: 'event', cls: 'c-incident', label: '退避', key: null,
      text: `长途移动跟着采集器退避（${BACKOFF_WHY[r.why] || r.why || '?'}${since ? '，采集 ' + since + ' 起' : ''}）：自己的读和移动命令每人至少隔 ${r.pace_s ?? '?'} 秒，`
        + `忙时只重发一次${r.phase === 'moving' ? '；正在移动，会走得慢一些' : ''}${more}` };
  }
  if (r.backoff === 'end') {
    const why = r.how === 'stale' ? '采集的记录不新鲜（采集没在运行？），当作没有退避' : '采集器的退避结束了';
    return { t, type: 'event', cls: 'c-event', label: '退避', key: null,
      text: `${why}，长途移动回到平常的节奏（跟了 ${r.after_s ?? '?'} 秒）${more}` };
  }
  return null;
}

// grind's key lines (main.js grindKey; commander msg_7a83e9aaab8d): started / stopped, a new center, no fit mob for 60 s
// or more, a fight's trouble. Display only
function formatGrind(r, t) {
  const mob = (m) => (m ? `${m.name || m.id || '?'}${m.level != null ? `（${m.level} 级）` : ''}` : '?');
  if (r.started === true) {
    const c = r.cfg || {};
    return { t, type: 'sys', cls: 'c-event', label: '刷怪', key: null,
      text: `刷怪开始${Array.isArray(r.center) ? `：中心 ${xyz(r.center)}` : ''}${c.radius_yd != null ? `，半径 ${c.radius_yd} 码` : ''}${c.level_above != null ? `，最多比主力高 ${c.level_above} 级` : ''}` };
  }
  if (r.stopped != null) {
    return { t, type: 'sys', cls: 'c-event', label: '刷怪', key: null,
      text: `刷怪停止（${typeof r.stopped === 'string' ? r.stopped : '?'}）：拉 ${r.pulls ?? '?'} 只、打 ${r.fights ?? '?'} 场、杀 ${r.kills ?? '?'} 只` };
  }
  if (r.center != null || r.move_to_center != null) {
    const how = r.center ?? r.move_to_center;
    const where = r.to ? String(r.to).replace(/^\d+:/, '') : r.at ? xyz(r.at) : '';
    const text = how === 'move' ? `没有合适的怪，换第 ${r.center_n ?? '?'} 个中心：去 ${where}${r.ok === false ? `（发不出去：${r.error || '?'}）` : ''}`
      : how === 'start' ? `走回刷怪中心 ${where}${r.from_yd != null ? `（离中心 ${r.from_yd} 码）` : ''}`
        : how === 'arrived' ? `到了刷怪中心 ${where}` : how === 'not_arrived' ? `没走到刷怪中心：${r.why || '?'}` : `中心：${how}`;
    return { t, type: 'event', cls: how === 'not_arrived' || r.ok === false ? 'c-incident' : 'c-event', label: '刷怪', key: how === 'not_arrived' ? 'error' : null, text };
  }
  if (typeof r.wait === 'string') {
    return { t, type: 'event', cls: 'c-incident', label: '刷怪', key: null, text: `刷怪 ${r.no_target_s ?? '?'} 秒没有合适的怪：${r.wait.replace(/^没有合适的怪：/, '')}` };
  }
  // commander msg_79054a65455f / msg_2e5d2ee3bf10: after the wait, two mobs pulled together
  if (Array.isArray(r.pull_pair)) {
    const two = r.pull_pair.map((x) => `${(x && x.name) || '?'}${x && x.level != null ? `（${x.level} 级${x.yd != null ? `，离主力 ${x.yd} 码` : ''}）` : ''}`).join(' + ');
    return { t, type: 'event', cls: 'c-incident', label: '刷怪', key: null,
      text: `空等${r.waited_s != null ? ` ${r.waited_s} 秒` : ''}后拉 2 只一组：${two || '?'}${r.apart_yd != null ? `，两只相距 ${r.apart_yd} 码` : ''}` };
  }
  if (r.fight === 'trouble' || r.fight === 'end') {
    const what = r.fight === 'trouble' ? r.what : (typeof r.trouble === 'string' ? r.trouble : r.trouble && (r.trouble.what || JSON.stringify(r.trouble)));
    return { t, type: 'event', cls: 'c-incident', label: '刷怪', key: 'error',
      text: `刷怪的这一场不正常${r.mob ? `（${mob(r.mob)}${r.s != null ? `，${r.s} 秒` : ''}）` : ''}：${what || '?'}${r.abnormal_in_a_row ? `；连续 ${r.abnormal_in_a_row} 场` : ''}` };
  }
  return null;
}

function formatCommon(r, t) {
  if (r.started) return { t, type: 'sys', cls: 'c-event', label: '启动', text: `主力顺序 ${(r.lead_order || []).join(' > ')}，主力至少保持 ${r.main_hold_s} 秒，来路每张地图最多 ${r.trail_max_points} 个点${r.trail_same_yd != null ? `（隔 ${r.trail_same_yd} 码${r.trail_climb_yd != null ? `、上下 ${r.trail_climb_yd} 码` : ''}记一个）` : ''}` };
  if ('main' in r && 'was' in r) return { t, type: 'event', cls: 'c-incident', label: '主力', text: `主力 ${r.was || '无'} → ${r.main || '无'}${r.why ? '（' + r.why + '）' : ''}`, key: 'main', who: r.main || r.was };
  if (r.config) return { t, type: 'sys', cls: 'c-event', label: '设置', text: `common/config.json 改了：${JSON.stringify(r.config)}` };
  if (r.config_error) return { t, type: 'fail', cls: 'c-error', label: '设置', text: `common/config.json 读不了：${r.config_error}`, key: 'error' };
  if (r.stage_error || r.stage_ok) return stageText(r, t);
  if (r.retreat) return formatRetreat(r, t, null);
  // one line per member, all at one moment (202 lines in 15 minutes, commander msg_483546fe01a4 b1): `join` folds the
  // lines of one cut (same time, point, counts) into one row naming everybody (placer)
  if (r.trail_cut) {
    const rest = `走了回头路：来路去掉 ${r.dropped} 个点，回到 ${xyz(r.back_to)}，还剩 ${r.left} 个点`;
    return { t, type: 'sys', cls: 'c-tick', label: '来路', text: `${r.trail_cut} ${rest}`, who: r.trail_cut,
      join: `trail_cut|${t}|${r.map ?? ''}|${xyz(r.back_to)}|${r.dropped}|${r.left}`, joinName: r.trail_cut, joinRest: rest };
  }
  // a member's own map flips back and forth (common/flips.py, Supervisor msg_1a21e54db47f D): one line an episode, nothing stops
  if (r.map_flip) return { t, type: 'event', cls: 'c-incident', label: '位置', key: 'error', who: r.map_flip,
    text: `${r.map_flip} ${r.text || '位置在两地来回跳，像传送没走完，建议炉石（刚进出副本可忽略）'}（${r.within_s ?? '?'} 秒内地图换了 ${r.changes ?? '?'} 次：${(r.maps || []).join(' ↔ ') || '?'}；现在地图 ${r.map ?? '?'} ${xyz(r.pos)}；守护照常决策）` };
  if (r.travel) return { t, type: 'event', cls: r.travel === 'release' ? 'c-incident' : 'c-event', label: '赶路', text: travelText(r), key: 'travel', who: r.main || null };
  return null;
}

// a stage of module 2 that raised (common/pipeline.py, Supervisor msg_9e5b77e04755 "某一步出错只关掉那一步 ... 让我们能看到"):
// switched off for that round, the five guard files written all the same; the first line of a run of failures, then one
// a minute with the count (key events "错误"), and stage_ok when it works again (the full pane only, as the collector's
// "恢复读取")
const STAGE_ZH = { trail: '来路记录', map_flip: '地图来回跳检查', travel: '赶路不还手', retreat: '大撤退' };
const STAGE_STATE = { travel: { idle: '没在赶路', travelling: '赶路中', hold: '不还手中', released: '已恢复开打', fight: '在打' },
  retreat: { idle: '没在撤', retreat: '撤退中', done: '这一波撤完了' } };
function stageText(r, t) {
  if (r.stage_ok) return { t, type: 'event', cls: 'c-event', label: '恢复', key: null,
    text: `${STAGE_ZH[r.stage_ok] || r.stage_ok}恢复正常（之前连续 ${r.count ?? '?'} 轮出错、${r.failing_s ?? '?'} 秒）` };
  const s = r.stage_error;
  const errs = r.members && typeof r.members === 'object' ? r.members : {};   // trail: member -> its error
  const who = Object.keys(errs);
  const off = s === 'trail' ? `本轮没记 ${who.join('、') || '?'} 的点（原来的点留着）`
    : s === 'travel' ? '本轮不还手关掉、照常打' : s === 'retreat' ? '本轮不撤退' : '本轮关掉这一步';
  // state: what the stage was doing when it failed (on later lines of the run: the new start it made, not shown)
  const was = r.count > 1 || !r.state ? '' : `（出错时${(STAGE_STATE[s] || {})[r.state] || r.state}）`;
  const again = s === 'travel' || s === 'retreat' ? `；下一轮从头判断${was}` : '';
  const at = Array.isArray(r.at) && r.at.length ? ' @ ' + r.at.join(' → ') : '';
  const n = r.count > 1 ? `（连续第 ${r.count} 轮、${r.failing_s} 秒，每分钟记一条）` : '';
  const error = who.length > 1 ? who.map((m) => `${m} ${errs[m]}`).join('；') : `${r.error || '?'}${at}`;
  return { t, type: 'fail', cls: 'c-error', label: '错误', key: 'error', who: who[0] || null,
    text: `${STAGE_ZH[s] || s}出错：${off}，其余照常写给五个守护${again}：${error}${n}` };
}
// the whole party retreats (common/retreat.py, decide/trees/shared.py r_walk): module 2's lines and the guards' legs
const RETREAT_END = { 'out of combat': '脱离战斗了', 'no more points': '来路的点用完了，原地开打', stuck: '主力走不动了，原地开打', 'no main': '没有主力' };
// 撤退 a (common/retreat.py "chased", Supervisor msg_55b3a13596e0, scorecard 2026-12-08 #3): the same mob still on the
// same member after retreat_chase_s (since msg_f64cda038366 only within 10 yd of him; each mob's yd when the line has it)
const chaserList = (ms) => (ms || []).map((m) => `${m.name || m.id}${m.yd != null ? `（${m.yd} 码）` : ''}`).join('、') || '?';
// never abandon the chased (common/retreat.py _never_abandon, wow commander 2026-12-13 msg_a9c2fea8663b / msg_53472a2633aa)
const HELD_KIND = { root: '定住', stun: '昏迷' };
const HELD_END = { winnable: '能打', 'held too long': '被定住太久', 'hp low': '血太低' };
function retreatNeverAbandon(r) {
  const who = r.member || '?';
  if (r.how === 'chased_normal') {
    return `能打（${r.winnable_why || '?'}）：${chaserList(r.mobs)} 追着 ${who} 打了 ${r.chase_s ?? '?'} 秒、他在掉血，回头开打`;
  }
  const held = `${who} 被 ${r.aura || '?'} ${HELD_KIND[r.held] || r.held || '?'}挨打 ${r.held_s ?? '?'} 秒（血 ${r.hp_pct ?? '?'}%）`;
  return `${held}，${HELD_END[r.why] || r.why || '?'}${r.winnable ? '' : '（不算能打）'}：回头开打，不丢下他`;
}
function retreatChased(r) {
  return `撤了 ${r.chase_s ?? '?'} 秒还没甩掉：${chaserList(r.mobs)} 一直在打 ${r.member || '?'}，回头开打`;
}
// ... withheld while a mob fighting the party is too strong (longmove's danger line: a normal mob 7+ levels above the
// party, an elite / rare / boss or an NPC 3+; msg_f64cda038366 decision 4), or is a hostile NPC guard of any level
// (longmove's danger_guards_all, msg_fc2927e4bdde no. 2: strongest.any_level, guards)
const RANK_ZH = { elite: '精英', rare: '稀有', rare_elite: '稀有精英', rareelite: '稀有精英', boss: '首领', worldboss: '首领' };
function retreatWithheld(r) {
  const s = r.strongest || {};
  const kind = s.any_level ? '敌对守卫' : RANK_ZH[s.rank] || (s.npc ? 'NPC' : '普通怪');
  const why = s.any_level ? '守卫不论等级都算' : `比队伍平均 ${r.party_level ?? '?'} 级高 ${s.over ?? '?'} 级，门槛 ${s.line ?? '?'} 级`;
  // the follow-up review item 1: a strong mob seen within the last 5 s still withholds it (seen_s_ago)
  const ago = s.seen_s_ago > 0 ? `，${s.seen_s_ago} 秒前还在打` : '';
  const more = r.too_strong > 1 ? `等 ${r.too_strong} 只` : '';
  const guards = (r.guards || []).filter((g) => g.id !== s.id);
  const also = !s.any_level && guards.length ? `，还有敌对守卫 ${guards.map((g) => `${g.name || g.id}（${g.level ?? '?'} 级）`).join('、')}` : '';
  return `撤了 ${r.chase_s ?? '?'} 秒，${chaserList(r.mobs)} 还追着 ${r.member || '?'} 打，但 ${s.name || s.id || '?'}（${s.level ?? '?'} 级${kind}，${why}${ago}）${more}太强${also}：不回头打，接着撤`;
}
// 撤退 b (decide/trees/healer.py mobbed_track, scorecard #4): why the healer's fight heals in a retreat are over
const MOBBED_WHY = { hp: '血量回到 50% 以上', mobs: '围着打的怪少于 3 只', gone: '人不在了', far: '离开 40 码外' };
// ... and why it does not stand to cast (healer.stand_why, msg_f64cda038366 / review-retreat-ab item 2; hit:
// msg_fc2927e4bdde no. 1, Owenheal itself hit by any mob)
const MOBBED_STAND = { self: '治疗自己被围，边走边放瞬发', hit: '治疗自己在挨打，边走边放瞬发', main_far: '主力在 30 码外，边走边放瞬发', cap: '这次撤退已停下读条 8 秒，边走边放瞬发',
  danger_first: '先救急别人，边走边放瞬发', no_main: '没有主力，边走边放瞬发', no_mate: '边走边放瞬发' };
function mobbedText(r) {
  const head = `撤退中 ${r.member} 被 ${r.mobs} 只怪围着打、血量 ${r.hp ?? '?'}%（${r.yd ?? '?'} 码${r.main_yd != null ? `，主力 ${r.main_yd} 码` : ''}）`;
  if (r.stand == null || r.stand === 'yes') return `${head}：治疗停下照常加血，可以读条`;
  return `${head}：${MOBBED_STAND[r.stand] || r.stand}`;
}
function mobbedEnd(r) {
  const stood = r.stood_s != null ? `，站着读条 ${r.stood_s} 秒` : '';
  if (r.why === 'retreat_over') return `照常加血时撤退结束了（${r.after_s} 秒${stood}）`;
  return `不再停下加血（${MOBBED_WHY[r.why] || r.why || '?'}，${r.after_s} 秒${stood}），接着往回走`;
}
function retreatSkip(w) {
  const s = String(w || '');
  if (s.startsWith('in an instance')) return '在副本里（或地图读不到）：副本里怪不脱战';
  if (s.startsWith('no way back')) return '主力在这张地图上没有来路';
  if (s.startsWith('mobs on the way back: ')) return '来路上有怪过来：' + s.slice('mobs on the way back: '.length);
  if (s === 'no main') return '没有主力';
  return s || '?';
}
const mobList = (ms) => (ms || []).slice(0, 4).map((m) => `${m.name}${m.how === 'coming' ? '（追来）' : ''}×${m.w}`).join('、');
// why a stuck retreat walk does not (or no longer) head for a member (decide/trees/shared.py stuck_target)
const STUCK_TO_WHY = { missing: '记录里没有它', dead: '它死了', ghost: '它是鬼魂', not_in_retreat: '它不在这次撤退里',
  unread: '读不到它', off: '开关关了', flying: '它在飞行', transport: '它在船上', map: '它在别的地图', far: '它离得太远' };
// what a stuck_skip / stuck_to line says about the stuck leg (shared.stuck_facts): how far in how long, debuffs, hp
function stuckFacts(r) {
  const parts = [];
  if (r.leg_s != null) parts.push(`${r.leg_s} 秒走了 ${r.moved_yd} 码`);
  if ((r.debuffs || []).length) parts.push('身上：' + r.debuffs.join('、'));
  if (r.hp != null) parts.push(`血量 ${r.hp}%，${r.hit_by ?? 0} 只怪在打它`);
  return parts.length ? `（${parts.join('，')}）` : '';
}
function retreatText(r) {
  switch (r.retreat) {
    case 'start': return `大撤退：威胁 ${r.score}，门槛 ${r.line}（队伍实力 ${r.strength}/${r.full}），${(r.mobs || []).length} 只怪：${mobList(r.mobs)}`;
    case 'skip': return `威胁 ${r.score} 到了门槛 ${r.line}，但不撤：${retreatSkip(r.why)}`;
    case 'tick': return `撤退中 ${r.after_s} 秒：威胁 ${r.score}，在打 ${r.chasers ?? 0} 只、追来 ${r.coming ?? 0} 只，主力还剩 ${r.main_left ?? '?'} 个点${r.chased ? `，同一只怪追着 ${r.chased} 打了 ${r.chased_s} 秒` : ''}`;
    case 'end': return `大撤退结束：${r.how === 'chased' ? retreatChased(r) : r.how === 'held' || r.how === 'chased_normal' ? retreatNeverAbandon(r) : RETREAT_END[r.how] || r.how}（${r.after_s} 秒，主力退了 ${r.main_moved_yd ?? '?'} 码${(r.dead || []).length ? '，倒下：' + r.dead.join('、') : ''}）`;
    case 'assess': return `这一波威胁最高 ${r.peak}，门槛 ${r.line}（${r.ratio ?? '?'} 倍），${r.retreated ? '撤了' : '没撤'}${(r.mobs || []).length ? '：' + mobList(r.mobs) : ''}`;
    case 'hold_for': return `${r.member || '?'} 被 ${r.aura || '?'} ${HELD_KIND[r.held] || r.held || '?'}挨打（血 ${r.hp_pct ?? '?'}%，不算能打：${r.winnable_why || '?'}）：其余的人在他 ${r.yd ?? 30} 码内等，最多 15 秒或他的血低于 25% 就回头打`;
    case 'hold_for_end': return `不再等 ${r.member || '?'}（${r.why === 'free or not hit' ? '他能走了或不再挨打' : r.why || '?'}），接着撤`;
    case 'hold_back': return `离 ${r.member || '?'} ${r.yd ?? '?'} 码，走回到他附近 ${xyz(r.to)} 等他`;
    case 'leg': return `往回走第 ${r.leg}/${r.legs} 个点：${r.yd} 码（血量 ${r.hp ?? '?'}%，${r.hit_by ?? 0} 只怪在打它）`;
    case 'done': return `来路走完了（${r.legs} 个点，${r.after_s} 秒），原地等`;
    case 'stuck_skip': return `第 ${r.leg}/${r.legs} 个点走不过去${stuckFacts(r)}，跳过${r.not_to ? `（不朝 ${r.not_to.member} 走：${STUCK_TO_WHY[r.not_to.why] || r.not_to.why}）` : ''}`;
    case 'stuck_to': return `第 ${r.leg}/${r.legs} 个点走不过去${stuckFacts(r)}，改朝 ${r.member} 走（${r.member_yd} 码）`;
    case 'stuck_to_arrived': return `走到 ${r.member} 身边了（撤退第 ${r.after_s} 秒，血量 ${r.hp ?? '?'}%，${r.hit_by ?? 0} 只怪在打它），原地等`;
    case 'stuck_to_end': return `不再朝 ${r.member} 走（${STUCK_TO_WHY[r.why] || r.why || '?'}），回到自己的来路`;
    case 'frost_nova': return `撤退前先放冰霜新星：${(r.mobs || []).join('、')}`;
    case 'rooted': return `${r.kind === 'stun' ? '被昏迷' : '被定身'}（${r.aura}）：${r.to ? `朝 ${r.to} 走的路` : `第 ${r.leg}/${r.legs} 个点`}不跳、不换路，${r.kind === 'stun' ? '原地不动' : '原地打身边的怪或治疗'}（血量 ${r.hp ?? '?'}%，${r.hit_by ?? 0} 只怪在打它）`;
    case 'rooted_end': return r.why === 'retreat_over' ? `撤退在 ${r.aura} 结束前就停了（定住 ${r.after_s} 秒）` : `${r.aura} 结束（${r.after_s} 秒），接着往回走`;
    case 'mobbed': return mobbedText(r);
    case 'mobbed_end': return mobbedEnd(r);
    case 'mobbed_cap': return `撤退中停下读条满 ${r.stood_s ?? '?'} 秒（上限 ${r.cap_s ?? '?'} 秒）：不再停下，接着往回走，边走边给 ${r.member || '?'} 放瞬发`;
    case 'chase_withheld': return retreatWithheld(r);
    default: return `大撤退：${r.retreat}`;
  }
}
function formatRetreat(r, t, who) {
  const key = ['start', 'skip', 'end', 'done', 'frost_nova', 'rooted', 'rooted_end', 'mobbed', 'mobbed_end', 'mobbed_cap', 'chase_withheld',
    'hold_for', 'hold_for_end', 'hold_back'].includes(r.retreat) ? 'retreat' : null;
  const type = ['leg', 'tick', 'assess'].includes(r.retreat) ? 'sys' : 'event';
  const cls = ['start', 'stuck_skip', 'stuck_to', 'rooted', 'mobbed', 'hold_for'].includes(r.retreat) ? 'c-incident' : type === 'sys' ? 'c-tick' : 'c-event';
  // a wave far below the retreat line, no retreat (one line a fight, 19 in 15 minutes; commander msg_ba445030eadb):
  // quiet, the full log shows it only while a search runs (allVisible)
  const quiet = r.retreat === 'assess' && !r.retreated && typeof r.ratio === 'number' && r.ratio < ASSESS_SHOW_RATIO;
  return { t, type, cls, label: '大撤退', text: (r.dry_run ? '【演练】' : '') + retreatText(r), key, who: who || r.main || null,
    ...(quiet ? { quiet: true } : {}) };
}
const ASSESS_SHOW_RATIO = 0.5; // retreat assess lines from half the retreat line up (or a retreat) are shown
// travelling, hold fire (common/travel.py): hold / release / end / fight lines in common.jsonl
function travelWhy(w) {
  const s = String(w || '').replace(/[:,] fought$/, '');
  let m;
  if ((m = s.match(/^(.+) below ([\d.]+) %$/))) return `被打的 ${m[1]} 血量低于 ${m[2]}%`;
  if ((m = s.match(/^(.+) hp unknown$/))) return `被打的 ${m[1]} 血量读不到`;
  if ((m = s.match(/^not seen, rank unknown: (.+)$/))) return `有怪没人看得见、不知道是不是精英：${m[1]}`;
  if ((m = s.match(/^(\S+) attacks (.+)$/))) return `主力 ${m[1]} 自己在打 ${m[2]}`;
  if ((m = s.match(/^(\S+)'s position unknown (\d+) s$/))) return `主力 ${m[1]} 的位置 ${m[2]} 秒读不到`;
  if ((m = s.match(/^((?:\S+ (?:dead|ghost|unreadable|missing)(?:, )?)+)$/))) return `有人倒下或读不到：${m[1].replace(/ dead/g, ' 死亡').replace(/ ghost/g, ' 灵魂').replace(/ unreadable/g, ' 读不到').replace(/ missing/g, ' 不在')}`;
  // common/travel.py: a living member in combat or attacked on another map (or with its map unknown)
  if ((m = s.match(/^((?:\S+ fights on map (?:\d+|unknown)(?:, )?)+)$/))) return `有人在别的地图上打仗：${m[1].replace(/ fights on map unknown/g, '（地图读不到）').replace(/ fights on map (\d+)/g, '（地图 $1）').replace(/, /g, '、')}`;
  if ((m = s.match(/^(\d+) mobs on the party \(fight at (\d+)\)$/))) return `${m[1]} 只怪在打队伍（${m[2]} 只就开打）`;
  if ((m = s.match(/^elite: (.+)$/))) return `有精英：${m[1]}`;
  if ((m = s.match(/^(\S+) stopped \((\d+) s without walking\)$/))) return `主力 ${m[1]} 停下了（${m[2]} 秒没走）`;
  if ((m = s.match(/^(\S+) had stopped \(([\d.]+) yd\/s\)$/))) return `主力 ${m[1]} 已经停下（最后一步每秒 ${m[2]} 码）`;
  if (/^travelling in an instance/.test(s)) return '在副本里（或地图读不到）：副本里怪不脱战，不能甩';
  if (s === 'no main') return '没有主力';
  return s || '?';
}
function travelText(r) {
  const mobs = (r.mobs || []).join('、');
  if (r.travel === 'hold') return `赶路中被怪打，全队不还手：主力 ${r.main || '?'} 每秒 ${r.speed_yd_s ?? '?'} 码，${r.attackers ?? 0} 只怪${mobs ? '（' + mobs + '）' : ''}`;
  if (r.travel === 'release') return r.hold_why ? `赶路中被怪打，当场就开打：${travelWhy(r.why)}` : `恢复开打：${travelWhy(r.why)}（不还手了 ${r.held_s ?? 0} 秒）`;
  if (r.travel === 'fight') return `赶路中被怪打，没有不还手：${travelWhy(r.why)}${mobs ? '（' + mobs + '）' : ''}`;
  if (r.travel === 'end') return r.how === 'outran' ? `这场战斗结束：甩掉了（不还手 ${r.held_s ?? 0} 秒）` : `这场战斗结束：打完了（先不还手 ${r.held_s ?? 0} 秒，战斗 ${r.fight_s ?? 0} 秒${r.released ? '，开打原因：' + travelWhy(r.released) : ''}）`;
  return `赶路：${r.travel}`;
}

// ---------------------------------------------------------------- safe-spot lines (decide/trees/spotlog.py)
const SPOT_RULE = { C3_safe_spot: '治疗安全点', C2_survive: '法师保命后撤', C3_walk_off: '法师冰环后撤', C4_threat: '盗贼靠向坦克',
  'C2_danger/los': '治疗看不到濒危的人', 'C2_danger/approach': '治疗走近濒危的人', 'C4_heal/los': '治疗看不到要加血的人',
  'C4_heal/approach': '治疗走近要加血的人', C4_los: '法师看不到目标，换位置', C4_step_in: '法师走近到射程内',
  'C3_rescue/step_in': '法师走近去救治疗', 'C5_wand/step_in': '法师走近到魔杖射程' };
const SPOT_HOW = { arrived: '到位', stuck: '走不动（卡住），算到位', timeout: '12 秒没走到，算到位' };
const SPOT_DROP = { other_map: '不同地图', anchor_far: '离主力超过 30 码', anchor_range: '离治疗不在 15–30 码', void: '靠近作废的点',
  ground_aoe: '在地面技能里', fight_mob: '离在打的怪太近', idle_mob: '离没开打/被控的怪太近', idle_path: '路线经过没开打的怪', here: '就在脚下',
  anchor: '离锚点太远', far_from_target: '离目标（盗贼：离坦克）太远', mob_side: '比坦克更靠近怪', near_target: '离目标太近（会进近战）',
  other_level: '不在同一层（高度差超过 6 码）', not_less: '没比作废的点（或现在站的地方，取近的）近 5 码（量到放冰霜新星的地方）', anchor_out: '离锚点超过 30 码',
  anchor_near: '离锚点不到 8 码（有怪在打法师，不把它带到治疗身上）', past_nova: '在放冰霜新星的地方另一边（要穿过战斗）',
  path_fight: '直线走过去离在打的怪不到 12 码（要穿过战斗）',
  not_joined: '队友这条轨迹和自己走过的路接不上（没有交汇点）', detour: '要绕路（沿走过的路走过去比直线远太多）' };
const SPOT_SRC = { own: '自己轨迹', trail: '队友轨迹', member: '队友站位' };
const SPOT_FALLBACK = { Fade: '放渐隐（Fade）', 'heal where it stands': '原地治疗', 'Frost Nova': '放冰霜新星', 'Fire Blast': '放火焰冲击',
  'fight on from here': '原地继续打', stay: '原地不动', 'no walk': '不走', 'the rules below': '不走，交给后面的规则', 'the next one': '不走，看下一个人' };
function spotWhy(w) {
  const s = String(w || '');
  const fixed = { attacked: '被怪打', 'still attacked 6 s after the last pick': '上次选点 6 秒后还在被打，换点', 'a mob casts at it': '被怪的读条瞄准',
    'in a hostile ground area': '站在敌方地面技能里', 'after Frost Nova': '放完冰霜新星', 'fight over': '战斗结束',
    'no line of sight to the main from there': '那里看不到主力', 'walk stuck': '走不过去',
    'no line of sight to the main or its target from there': '那里看不到主力，也看不到目标',
    'not reached in 12 s, no sight to the main or its target': '12 秒没走到，停下的地方也看不到主力和目标',
    'casts refused for sight there': '在那里施法被视线挡住',
    'walk off less: no sight from there': '那里看不到主力和目标，少退一点',
    'walk off less: no anchor': '要少退，但没有锚点（Owenheal 不在、主力是自己），不找点',
    'travel hold': '赶路不还手接手了（跟着主力走），不再去这个点',
    'walking elsewhere': '改走别处了（别的规则的走位、停下读条）', 'not walking there any more': '不再往那走了（移动被拒或已停下）',
    'map changed': '换了地图（进出副本）', teleported: '被传送了', replaced: '换成接着走之前的点' };
  if (fixed[s]) return fixed[s];
  const tail = { 'no line of sight': '看不到他', 'out of range': '离得太远' };
  let k = /^no sight to the main or its target there for (\d+) rounds$/.exec(s);
  if (k) return `到位后复查：那里连续 ${k[1]} 轮看不到主力，也看不到要打的怪`;
  k = /^danger (\S+) (\d+)% \(3 s: (-?\d+)%\): (no line of sight|out of range)$/.exec(s);
  if (k) return `${k[1]} 濒危 ${k[2]}%（3 秒后约 ${k[3]}%），${tail[k[4]]}`;
  k = /^(\S+) (\d+)%: (no line of sight|out of range)$/.exec(s);
  if (k) return `${k[1]} ${k[2]}% 要加血，${tail[k[3]]}`;
  k = /^no sight on (.+)$/.exec(s);
  if (k) return `看不到目标 ${k[1]}`;
  k = /^(nuke|wand|rescue Owenheal from|assist \S+:?) ?(.*): out of range$/.exec(s);
  if (k && k[1] === 'wand') return `蓝不够，用魔杖打 ${k[2]}，够不着`;
  if (k) return `${k[1].startsWith('rescue') ? '救治疗要打' : '要打'} ${k[2]}，离得太远`;
  let m = /^hp (\d+)%, (\S+) (\d+) yd away(, out of its sight)?$/.exec(s);
  if (m) return `血量 ${m[1]}%，离 ${m[2]} ${m[3]} 码${m[4] ? '，看不到它' : ''}`;
  m = /^no line of sight to (\S+)$/.exec(s);
  if (m) return `那里看不到 ${m[1]}`;
  m = /^(.*) on me$/.exec(s);
  if (m) return `${m[1]} 在打它`;
  return s;
}
const spotNames = (list) => ((list || []).length ? list.map((h) => h.name || who(h.id)).join('、') : '没有');
function spotCands(c) {
  if (!c) return '';
  const drop = (d) => Object.entries(d || {}).map(([k, n]) => `${SPOT_DROP[k] || k} ${n}`).join('、');
  const src = Object.entries(c.sources || {}).map(([k, n]) => `${SPOT_SRC[k] || k} ${n}`).join('、');
  let s = `候选 ${c.looked} 个${src ? '（' + src + '）' : ''}、合格 ${c.ok} 个${Object.keys(c.dropped || {}).length ? '，淘汰：' + drop(c.dropped) : ''}`;
  if (c.sight_hint != null) s += `；合格的里 ${c.sight_hint} 个靠近看得到主力或目标的地方（优先选）`;
  if (c.near_anchor) s += `；锚点周围 ${c.near_anchor.radius_yd} 码的圈上 ${c.near_anchor.looked} 个点、合格 ${c.near_anchor.ok} 个${Object.keys(c.near_anchor.dropped || {}).length ? '，淘汰：' + drop(c.near_anchor.dropped) : ''}`;
  if (c.path_check) {
    const p = c.path_check;
    s += p.asked === false ? `；寻路核对 ${xyz(p.to)}：这轮没问（每 10 秒最多问一次，或演练）`
      : `；寻路核对 ${xyz(p.to)}：${p.error ? `出错（${p.error}）` : `${p.status || '?'}，${p.total_yd ?? '?'} 码（上限 ${p.limit_yd ?? '?'} 码）`}，${p.ok ? '采用' : '不采用'}${p.cached ? '（用缓存的回答）' : ''}`;
  }
  return s;
}
function spotSource(r) {
  const c = r.candidates || {};
  const pk = c.picked || {};
  if (r.source === 'own') return `自己走过的轨迹第 ${c.trail_n ?? pk.n ?? '?'} 个点（1 = 最近）`;
  if (r.source === 'trail' && pk.member) {
    // a point path_plan took back (spot_path_check): its route length, not the walked lines' estimate (review-spot-trail-cd-20261211 item 7)
    const pc = c.path_check;
    const how = pc && pc.ok && pc.total_yd != null ? `（寻路 ${pc.total_yd} 码）`
      : (pk.way_yd != null ? `（沿走过的路约 ${pk.way_yd} 码）` : '');
    return `${pk.member} 走过的轨迹第 ${pk.n ?? '?'} 个点${how}`;
  }
  if (r.source === 'member') return `${pk.member || (r.anchor || {}).name || '队友'} 现在站的位置`;
  if (r.source === 'trail') return `自己轨迹的第 ${c.trail_n ?? '?'} 个点（1 = 最近）`;
  if (r.source === 'near_anchor') return `${(r.anchor || {}).name || '锚点'}周围的圈上`;
  if (r.source === 'beside_tank') return '坦克身旁 3 码、背向怪的一侧';
  if (r.source === 'circle') return `${(r.anchor || {}).name || ((r.target || {}).name) || '目标'}周围 ${c.radius_yd ?? '?'} 码的圈上`;
  if (r.source === 'line_to_seer') return `目标和看得到它的 ${(r.anchor || {}).name || '队友'}之间的连线上`;
  return r.source || '';
}
function spotTrigger(tr) {
  if (!tr) return '';
  const parts = [`打它的：${spotNames(tr.hit_by)}`];
  if ((tr.cast_at_me || []).length) parts.push(`对它读条：${tr.cast_at_me.map((x) => `${x.name || who(x.id)}${x.spell ? '（' + x.spell + '）' : ''}`).join('、')}`);
  if (tr.ground_aoe) parts.push('站在敌方地面技能里');
  if (tr.hp != null) parts.push(`血量 ${tr.hp}%`);
  return parts.join('，');
}
function spotState(r) {
  const a = r.anchor || {};
  const mob = r.nearest_fight_mob;
  return [`还在打它的：${spotNames(r.hit_by)}`, r.hp != null ? `血量 ${r.hp}%` : '',
    a.name ? `离 ${a.name} ${a.yd ?? '?'} 码${a.sees === false ? '，看不到它' : a.sees ? '，看得到' : ''}` : '',
    mob ? `最近在打的怪 ${mob.name || who(mob.id)} ${mob.yd} 码` : ''].filter(Boolean).join('，');
}
const FOLLOW_END = { 'sees him': '看到他了，停下加血', close: '已经到他身边 5 码内', timeout: '跟了 10 秒还看不到，放弃，8 秒内不再跟他',
  refused: '服务器拒绝跟随，8 秒内不再跟他', broken: '被别的动作打断（安全点、停下读条）', gone: '他死了或不在附近', 'fight over': '战斗结束' };
// since 2026-12-10 the sight follow is a walk to where he stands, re-sent as he moves (how "walk", Supervisor
// msg_e36503f2ceac A: the server follow did not move the healer); the texts above stay for the older lines
const WALK_END = { ...FOLLOW_END, timeout: '走了 10 秒还看不到，放弃，8 秒内不再去找他', refused: '服务器拒绝走过去，8 秒内不再去找他',
  // review-small2-followup-20261210 item 1 (Supervisor msg_19a5fe3bbf60): at the point it walked to, he farther on
  arrived: '走到了他刚才站的点，他已经走开（5 码外），这次结束，可以马上再走过去',
  // Supervisor msg_7336a6783da6 (2), review-small2-followup2-20261210: walks to him one after another, 20 s without seeing him
  'gave up': '一次接一次走向他，连续 20 秒都没看到他，放弃，8 秒内不再去找他' };
function followEnd(w, walk) {
  const k = /^switch to (\S+)$/.exec(String(w || ''));
  if (k) return walk ? `改去找 ${k[1]}` : `改去跟 ${k[1]}`;
  return (walk ? WALK_END : FOLLOW_END)[w] || w || '';
}
function spotText(r) {
  const rule = SPOT_RULE[r.rule] || r.rule || '';
  const a = r.anchor || {};
  const mob = r.nearest_fight_mob;
  const walk = r.how === 'walk';
  switch (r.spot) {
    case 'follow':
      if (walk) return `${rule}：${spotWhy(r.why)}（${spotTrigger(r.trigger)}）→ 走到 ${r.target} 站的位置 ${xyz(r.to)}（相距 ${r.yd ?? '?'} 码），在 ${xyz(r.at)}；他走动就跟着重发，不用服务器跟随`;
      return `${rule}：${spotWhy(r.why)}（${spotTrigger(r.trigger)}）→ 跟随 ${r.target}（相距 ${r.yd ?? '?'} 码），在 ${xyz(r.at)}；不选点，服务器带过去`;
    case 'follow_end':
      return `${rule}：${walk ? '不再走向' : '停止跟随'} ${r.target}：${followEnd(r.why, walk)}（${walk ? '走' : '跟'}了 ${r.after_s ?? '?'} 秒${r.chase_s != null ? `，这一串共 ${r.chase_s} 秒` : ''}${r.yd != null ? `，相距 ${r.yd} 码` : ''}`
        + `${r.sees === true ? '，看得到他' : r.sees === false ? '，看不到他' : ''}${r.hp != null ? `，自己血量 ${r.hp}%` : ''}），在 ${xyz(r.at)}`;
    case 'pick':
      return `${rule}：${spotWhy(r.why)}（${spotTrigger(r.trigger)}）→ 从 ${xyz(r.from)} 去 ${xyz(r.to)}，走 ${r.walk_yd} 码；`
        + `${spotSource(r)}${a.name ? `；这个点离 ${a.name} ${a.yd_from_spot ?? '?'} 码` : ''}${r.target ? `，离目标 ${r.target.name || who(r.target.id)} ${r.target.yd_from_spot} 码` : ''}`
        + `${mob ? `，离最近在打的怪 ${mob.name || who(mob.id)} ${mob.yd} 码` : ''}`
        + `${r.candidates ? '；' + spotCands(r.candidates) : ''}${r.replaces ? `；换掉 ${r.replaces.after_s} 秒前选的 ${xyz(r.replaces.to)}（${r.replaces.arrived ? '已到位' : '没到位'}）` : ''}`;
    case 'none':
      if (r.follow) return `${rule}：${spotWhy(r.why)}，刚跟随失败或超时，暂不再跟（${spotTrigger(r.trigger)}），在 ${xyz(r.at)}；改为：${SPOT_FALLBACK[r.fallback] || r.fallback || '无'}`;
      if (!r.candidates) return `${rule}：${spotWhy(r.why)}（${spotTrigger(r.trigger)}），在 ${xyz(r.at)}；改为：${SPOT_FALLBACK[r.fallback] || r.fallback || '无'}`;
      return `${rule}：没有合格的真实点位（${spotWhy(r.why)}；${spotTrigger(r.trigger)}），在 ${xyz(r.at)}；${spotCands(r.candidates)}；改为：${SPOT_FALLBACK[r.fallback] || r.fallback || '无'}`;
    case 'arrived':
      return `${rule}：${SPOT_HOW[r.how] || r.how}，用时 ${r.after_s} 秒，离点 ${r.gap_yd} 码；${spotState(r)}`;
    case 'check':
      return `${rule}：到位 ${r.after_arrival_s} 秒后复查：${spotState(r)}`;
    case 'void':
      return `${rule}：放弃 ${xyz(r.to)}（${spotWhy(r.why)}），下次换别的点`;
    case 'away':
      return `${rule}：越走离点越远！点在 ${xyz(r.to)}，现在在 ${xyz(r.at)}，离点 ${r.gap_yd} 码（最近时 ${r.closest_yd} 码，选点后 ${r.after_s} 秒）`
        + `，服务器可能在绕路（换地图、传送不会记成这一行）；${spotState(r)}`;
    case 'end':
      if (r.why && r.why !== 'fight over') return `${rule}：没走到 ${xyz(r.to)} 就结束了：${spotWhy(r.why)}（选点后 ${r.after_s} 秒${r.gap_yd != null ? '，离点 ' + r.gap_yd + ' 码' : ''}）`;
      return `${rule}：战斗结束，${r.arrived ? '已到位' : '没到位'}（选点后 ${r.after_s} 秒）`;
    case 'resume':
      return `${rule}：接着走向之前选的点 ${xyz(r.to)}（还差 ${r.gap_yd} 码）`;
    case 'log_error':
      return `站位日志出错（${r.where}）：${r.error}；不影响决策，这个点不再跟踪`;
    // commander msg_c80c16075d5c (2): moved too often with the same mob on him: stand and fight a while
    case 'hold':
      return `${rule}：${spotWhy(r.why)}，${r.window_s ?? '?'} 秒内已经换位 ${r.moves ?? '?'} 次：原地打 ${r.hold_s ?? '?'} 秒（交给坦克嘲讽），之后才再走位`
        + `${r.hp != null ? `；自己血量 ${r.hp}%` : ''}${r.at ? `，在 ${xyz(r.at)}` : ''}`;
    default:
      return `${rule}：${r.spot}`;
  }
}
function formatSpot(r, t, member) {
  const bad = r.spot === 'none' || r.spot === 'void' || r.spot === 'away' || r.spot === 'log_error' || (r.spot === 'check' && (r.hit_by || []).length > 0)
    || (r.spot === 'follow_end' && ['timeout', 'refused', 'gave up'].includes(r.why));
  return { t, type: 'event', cls: bad ? 'c-error' : 'c-incident', label: '站位', text: (r.dry_run ? '【演练】' : '') + spotText(r), key: 'spot', who: member };
}

// ---------------------------------------------------------------- under-water breath lines (decide/trees/breath.py)
const BREATH_LEVEL = { 1: '提示', 2: '重要', 3: '警告' };
// W2 (Supervisor msg_9405d7109706, 2026-12-09): a third way, out of the water; since review-breath-w1-w5-20261209
// item 1 two ways (shore_main, shore_own); the one "shore" stays for older log lines. small-4 A (Supervisor
// msg_5486c43a8f97, 2026-12-10 Duskwood): a dry point 8 yd off first (dry_own / dry_member / dry_main), up at most once,
// then air, then any dry point at another x, y (dry_any), last the air point out of reach (air_far,
// review-small4-followup-20261210 medium 2); none: no way known (shore_main / shore_own stay for old lines)
const BREATH_HOW = { up: '原地垂直往上（高 30 码）', air: '回到最后能呼吸的点', shore: '去岸上（不在水里的点）',
  shore_main: '去主力站的位置（不在水里）', shore_own: '去自己待过的岸边点（不在水里）',
  dry_own: '去自己来路上的干地', dry_member: '去站在干地上的队友那里', dry_main: '去主力来路上的干地',
  dry_any: '去知道的任何一个干地（不在正上方）', air_far: '回到最后能呼吸的点（算着游不到，但没有别的点了）', none: '没有知道的出水点' };
const BREATH_WHY = { first: '开始上浮', refused: '服务器拒绝了上一步', no_progress: '3 秒没往上走、也没靠近', found: '找到了出水点' };
const BREATH_SKIP = { here: '就在脚下', none: '没有', near: '都在正上方，水平不到 8 码', high: '比自己高 4 码以上（桥面这种）', far: '剩的气游不到', failed: '试过不行',
  tried: '已经试过一次', map: '在别的地图上（或不知道是哪张图）' };   // map: Supervisor msg_8cbe952e2525, the air point's map
// the height cap follows the point's source (Supervisor msg_b573c176f050 (1) / msg_f00e1f36899d,
// review-small4-followup-20261210 low 3): a teammate's point 8 yd, the trails 4 yd
const breathSkip = (h, w) => (w === 'high' && h === 'dry_member' ? '队友站的点比自己高 8 码以上' : BREATH_SKIP[w] || w);
const BREATH_CLS = { notice: 'c-event', important: 'c-incident', warning: 'c-error', surface: 'c-incident', ok: 'c-event', log_error: 'c-error',
  stuck: 'c-incident', unfollow: 'c-incident', dry: 'c-event', aboard: 'c-error', ashore: 'c-event', no_follow_high: 'c-event', shore_wait: 'c-event', main_wait: 'c-incident' };
function breathText(r, member) {
  const left = r.left_s != null ? `剩 ${r.left_s} 秒${r.max_s ? `（满 ${r.max_s} 秒）` : ''}` : '';
  const where = r.at ? `，在 ${xyz(r.at)}` : '';
  const held = r.no_air_s != null ? `，已憋气 ${r.no_air_s} 秒` : '';
  const better = r.from && r.stage && r.from > r.stage ? `（从${BREATH_LEVEL[r.from] || r.from}好转，气变长了）` : '';
  const how = (h) => BREATH_HOW[h] || h || '?';
  const sh = r.shallow && typeof r.shallow === 'object' ? `，${r.shallow.air_age_s ?? '?'} 秒前在 ${r.shallow.air_yd ?? '?'} 码外能呼吸` : '';
  const early = r.early ? (r.main_up ? '（卡住提前：主力在上面的水面能呼吸）' : r.shallow ? `（浅水卡住提前${sh}）` : '（卡住提前）') : ''; // msg_7aad48169489 (1)   // W6a item 4: main_up (switch breath_main_above, default off)
  const ref = r.to_ref || {};
  const across = ref.yd_2d != null ? `，水平 ${ref.yd_2d} 码` : '';
  const shore = ref.source === 'main' ? `（主力 ${ref.member || '?'} 站的位置，${ref.yd ?? '?'} 码）`
    : ref.source === 'own_dry' ? `（自己 ${ref.age_s ?? '?'} 秒前待过、不在水里的点，${ref.yd ?? '?'} 码${across}）`
    : ref.source === 'member' ? `（${ref.member || '?'} 站在干地上，${ref.yd ?? '?'} 码${across}）`
    : ref.source === 'main_dry' ? `（主力 ${ref.member || '?'} ${ref.age_s ?? '?'} 秒前待过、不在水里的点，${ref.yd ?? '?'} 码${across}）` : '';
  const skipped = r.skipped && typeof r.skipped === 'object' && Object.keys(r.skipped).length
    ? `；跳过 ${Object.entries(r.skipped).map(([h, w]) => `${how(h)}（${breathSkip(h, w)}）`).join('、')}` : '';
  switch (r.breath) {
    case 'notice': return `【提示】在水下，无法呼吸：${left}${where}${better}`;
    case 'important': return `【重要】气不多了：${left}${held}${where}${better}`;
    case 'warning':
      if (r.again) return `【警告】还在憋气，快溺水了：${left}${held}${where}；正在上浮：${how(r.how)}，已发 ${r.sends ?? '?'} 次，升了 ${r.risen_yd ?? '?'} 码`;
      return `【警告】快溺水了：${left}${held}${where}，主动上浮`;
    // W3: stuck under water (in water, the bar draining, moved < 1 yd in 10 s); the line is not written while it stands
    // in a fight, it is in a travel hold (review-breath-w1-w5-followup-20261209 low 2)
    case 'stuck': return `【水下卡住】${r.still_s ?? '?'} 秒只动了 ${r.moved_yd ?? '?'} 码：${left}${where}；不再重发跟随，剩 30 秒内就提前上浮（脱战或赶路不还手时；开关 breath_main_above 打开时，主力在它上面的水面能呼吸就不等 30 秒）`;
    // W1: the stop_follow before the first way up
    case 'unfollow': return `上浮前先停跟随${early}：${left}${where}${r.following ? '' : '（守护不知道有跟随，照样停）'}`;
    case 'surface':
      if (r.how === 'none') {
        return `上浮：${BREATH_WHY[r.why] || '再找一次'}${early} → 没有知道的出水点（8 码外够得着的干地、能呼吸的点都没有，正上方已试过），先不动，每 3 秒再找（${left}）${skipped}`;
      }
      return `上浮：${BREATH_WHY[r.why] || '再发一次'}${early} → ${how(r.how)}${shore}，从 ${xyz(r.from)} 到 ${xyz(r.to)}（${left}）`
        + `${r.progress_yd != null ? `；上一段只走了 ${r.progress_yd} 码` : ''}${r.error ? `；服务器：${r.error}` : ''}${r.air_age_s != null ? `；那个点是 ${r.air_age_s} 秒前待过的` : ''}${skipped}`
        + `${r.again ? '；知道的点都试过了，再试一遍' : ''}${r.reach_yd != null ? `；剩的气够游 ${r.reach_yd} 码` : ''}`;
    case 'ok': return `能呼吸了：憋气 ${r.no_air_s ?? '?'} 秒，最少剩 ${r.low_s ?? '?'} 秒${r.surfaced ? `，主动上浮${early}（${r.how ? `最后是${how(r.how)}，` : ''}发了 ${r.sends ?? '?'} 次，升了 ${r.risen_yd ?? '?'} 码）` : '，没用上浮'}${where}`
      + `${r.follow_wait ? (r.main_wet ? '；主力还在水里：不跟随、不走向主力，先上岸等它出水' : '；出水之前不发服务器跟随，离主力远了就走到主力站的位置') : ''}`;
    // review-breath-w1-w5-20261209 item 2: the follow wait after a surfacing is over; small-4 B: main_wait_s, the wait
    // ashore for a main in the water
    case 'dry': return `出水了（不在水里，呼吸条没了或满了${r.main_wait_s != null ? '，主力也出水了' : ''}）：恢复服务器跟随；等了 ${r.after_s ?? '?'} 秒，期间走向主力 ${r.walks ?? 0} 次`
      + `${r.main_wait_s != null ? `，在岸上等主力出水 ${r.main_wait_s} 秒` : ''}${r.ashore_walks ? `，上岸走了 ${r.ashore_walks} 次` : ''}${where}`;
    // small-4 B (Supervisor msg_5486c43a8f97, 2026-12-10 08:40:49): just surfaced, the main still in the water
    case 'ashore': return `浮上来了，主力 ${r.main || '?'} 还在水里：不跟随、不走向主力，先上岸：走到${r.source === 'member' ? `站在干地上的 ${r.member || '?'} 那里` : '自己待过的干地'} ${xyz(r.to)}（${r.yd ?? '?'} 码）${where}`;
    // wow commander 2026-12-13 msg_5fc309f1d59c (2): under water, the main on dry ground 5+ yd above: no follow
    case 'no_follow_high': return `在水下掉气，主力 ${r.main || '?'} 在干地上、高 ${r.up_yd ?? '?'} 码：不跟随，`
      + `${r.to ? `走到${r.source === 'member' ? `站在干地上的 ${r.member || '?'} 那里` : r.source === 'main_dry' ? `主力 ${r.member || '?'} 待过的干地` : '自己待过的干地'} ${xyz(r.to)}（${r.yd ?? '?'} 码）` : '没有能游到的干地点：原地不动，等上浮'}`
      + `${r.left_s != null ? `；剩 ${r.left_s} 秒气` : ''}${skipped}${where}`;
    case 'shore_wait': return `上岸了，主力 ${r.main || '?'} 还在水里：在岸上等它出水再跟随（浮上来 ${r.after_s ?? '?'} 秒）${where}`;
    // Supervisor msg_a7f6798a3bf4 (2): the key event of that wait, after 60 s, then at most one every 60 s
    case 'main_wait': return `【等主力出水】${member || '?'} ${r.ashore ? '在岸上' : '浮在水面（没有上岸的点）'}等主力 ${r.main || '?'} 出水，已等 ${r.wait_s ?? '?'} 秒`
      + `${r.main_yd != null ? `（离主力 ${r.main_yd} 码）` : ''}：不跟随、不走向主力，主力出水才跟（第 ${r.n ?? '?'} 次提醒，每 60 秒最多一次）${where}`;
    // small-3 item 3 (decide/gate.py transport's note): aboard a transport the guard only watches; its own bar drains
    case 'aboard': return `【船上】在交通工具上无法呼吸${r.level ? `（${r.level}）` : ''}：${left}${where}；在船、电车上守护只观察、不动作（不能移动），这一次只记这一条`;
    case 'log_error': return `呼吸日志出错（不影响决策）：${r.error || ''}`;
    default: return `呼吸：${r.breath}`;
  }
}
// commander msg_39a7304723dc (3): a member's run of "ashore" lines (a new point each, 7 in 8 s at 17:59 Westfall) folds
// into one row ×N, its own stream (foldAs) beside the member's actions, whose move rows come between them
function formatBreath(r, t, member) {
  const f = { t, type: 'event', cls: BREATH_CLS[r.breath] || 'c-event', label: '呼吸', text: (r.dry_run ? '【演练】' : '') + breathText(r, member), key: 'breath', who: member };
  return r.breath === 'ashore' ? { ...f, foldAs: `${member || ''}:ashore`, sig: 'breath|ashore' } : f;
}

// ---------------------------------------------------------------- rotation lines (decide/trees/shared.py self_buff_check,
// party_buff_verify: a buff on a teammate carries target = his name, 2026-12-08)
function formatRotation(r, t, member) {
  const dry = r.dry_run ? '【演练】' : '';
  const on = r.target && r.target !== member ? ` → ${r.target}` : '';
  if (r.rotation === 'buff_landed') {
    return { t, type: 'event', cls: 'c-event', label: '技能', text: `${dry}${r.spell}${on} 上身了${r.after_misses ? `（之前连续 ${r.after_misses} 次没上身）` : ''}`, who: member };
  }
  if (r.rotation === 'buff_missed') {
    return { t, type: 'event', cls: 'c-incident', label: '技能', text: `${dry}${r.spell}${on} 服务器接受了但没上身（连续第 ${r.misses ?? '?'} 次），${r.retry_in_s ?? '?'} 秒内不再放`, who: member };
  }
  const mana = MANA_ROTATION[r.rotation];
  if (mana) return { t, type: 'event', cls: mana.cls, label: '回蓝', text: dry + mana.text(r), who: member };
  return { t, type: 'event', cls: 'c-event', label: '技能', text: `${dry}技能：${r.rotation} ${r.spell || ''}`.trim(), who: member };
}
// the mage's mana lines (decide/trees/mage.py, Supervisor 2026-12-08): the rest out of combat, the wand in a fight
const REST_END = { full: '喝满了', combat: '进入战斗', main_far: '主力离开 40 码以上、蓝已到 70%：停下不喝，去跟上' };
const WAND_STATE = { ok: '用魔杖射击', none: '没有魔杖：站着等蓝', out_of_range: '魔杖够不着：走近（没有合适的点就站着等）', walking: '在走：停下才能用魔杖' };
// why it stands in the rest (decide/trees/mage.py regen_why, review-mage-mana-20261208 item 8)
const REGEN_WHY = {
  mana: (r) => `没有水，蓝 ${r.mana ?? '?'} 不够造水（Conjure Water 要 ${r.conjure_cost ?? '?'}）`,
  bags_full: () => '没有水，包满了，造不了水',
  not_ready: () => '没有水，Conjure Water 现在用不了（技能文件关了或刚被拒）',
  no_spell: () => '没有水，也不会 Conjure Water',
  held: () => '包里有水但现在喝不了（服务器刚拒绝过），不造水',
  other: () => '没有水，现在不能造水',
};
const MANA_ROTATION = {
  rest_start: { cls: 'c-event', text: (r) => `回蓝开始（${r.why === 'drinking' ? '在喝水' : '脱战蓝低于 40%'}）：蓝 ${r.mana ?? '?'}%（${r.cur ?? '?'}/${r.max ?? '?'}），`
    + `包里水 ${r.water ?? '?'} 瓶${r.known ? '' : '（包裹还没读到）'}${r.main_yd != null ? `，离主力 ${r.main_yd} 码` : ''}；喝满、进入战斗、或主力离开 40 码且蓝到 70% 才停` },
  rest_end: { cls: 'c-event', text: (r) => `回蓝结束：${REST_END[r.why] || r.why}（用时 ${r.after_s ?? '?'} 秒，蓝 ${r.mana ?? '?'}%，水 ${r.water ?? '?'} 瓶）` },
  rest_regen: { cls: 'c-incident', text: (r) => `${REGEN_WHY[r.why] ? REGEN_WHY[r.why](r) : r.known === false ? '没有水，也不会 Conjure Water'
    : `没有水，蓝 ${r.mana ?? '?'} 不够造水（Conjure Water 要 ${r.conjure_cost ?? '?'}）`}：站着回蓝，不施法、不跟随` },
  drink_missed: { cls: 'c-incident', text: (r) => `喝水没生效（服务器接受了，状态里没有喝水光环，连续第 ${r.misses ?? '?'} 次）：${r.retry_in_s ?? '?'} 秒后再喝` },
  mana_short: { cls: 'c-incident', text: (r) => `战斗中蓝不够：${r.mana ?? '?'}/${r.max ?? '?'}，最便宜的 ${(r.cheapest || {}).spell || '?'} 要 ${(r.cheapest || {}).cost ?? '?'}；`
    + `${WAND_STATE[r.wand] || r.wand}${r.target ? `（目标 ${r.target}）` : ''}；不发明知会被拒的施法` },
  no_wand: { cls: 'c-error', text: (r) => `魔杖射击被拒（${r.error || '?'}）：${r.retry_in_s ?? '?'} 秒内不再用魔杖` },
};

// ---------------------------------------------------------------- fleeing-mob lines (decide/trees/shared.py fleeing)
const FLEE_END = { gone: '死了或看不见了', target: '又有目标了，按正常的怪打', controlled: '被控住了', hp: '血量回到 30% 以上', fought_long_ago: '10 秒没打队员，不再算这场战斗的怪' };
// why a round's second decision was not sent (decide/pairing.py)
const SECOND_SKIP = { nothing: '没有动作', first_failed: '第一个失败', other: '喝水吃药等', repeat: '重复', cast_bar: '第一个在读条', two_spells: '两个技能', short_gcd: '公共冷却只有一轮', moving_breaks_cast_bar: '移动后读条', two_movements: '两个移动', error: '出错' };
function fleeText(r) {
  const name = r.name || r.mob || '?';
  const ahead = (r.danger || []).map((d) => `${d.name}（离它的去路 ${d.yd} 码）`).join('、');
  const decide = r.chase ? '前方 20 码内没有别的怪：近战照常追' : `前方有 ${ahead || '别的怪'}：近战不追，只让远程打`;
  switch (r.flee) {
    case 'start': return `${name}（${r.hp ?? '?'}%）逃跑，${r.speed ?? '?'} 码/秒，离我 ${r.yd ?? '?'} 码；${decide}`;
    case 'chase': case 'no_chase': return `${name} 还在逃（${r.hp ?? '?'}%），判断变了：${decide}`;
    case 'end': return `${name} 不再算逃跑：${FLEE_END[r.why] || r.why || '?'}`;
    default: return `逃跑：${r.flee} ${name}`;
  }
}
function formatFlee(r, t, member) {
  const cls = r.flee === 'end' ? 'c-event' : r.chase ? 'c-event' : 'c-incident';
  return { t, type: 'event', cls, label: '逃跑', text: (r.dry_run ? '【演练】' : '') + fleeText(r), key: 'flee', who: member };
}

// ---------------------------------------------------------------- the no-target watch (decide/notarget.py, Supervisor
// msg_a988fd77cfd8 F2): its own character in a fight, its tree with nothing to hit for 5 s (a log line, no action)
const NO_TARGET_WHY = { tank_target_not_fighting: '坦克的目标没在打队伍', no_main: '没有主力', idle: '没有可打的怪',
  dead: '上一个锁定死了', gone: '上一个锁定看不见了', fled: '上一个锁定逃跑了（前方有怪，不追）', controlled: '上一个锁定被控住了',
  not_fighting: '上一个锁定不打队员了', fight_over: '上一场打完了', outrank_blocked: 'G1 换来的锁定走不过去',
  sheep_yield: '只剩羊时锁定的羊放掉了（又有能打的怪、有凿击，或走过去会惊怪）' };
function noTargetText(r) {
  const n = r.no_target || {};
  const mobs = (n.attackers || []).map((a) => `${a.name || who(a.id) || '?'}（打 ${a.on || '?'}${a.seen === false ? '，只在 status 里' : ''}`
    + `${a.listed === false ? '，不在本守护的怪物列表里' : ''}${a.dead ? '，服务器说已死' : ''}）`).join('、') || '?';
  const why = n.why ? `，${NO_TARGET_WHY[n.why] || n.why}` : '';
  return `${n.attacked ? '被攻击' : '战斗中'} ${n.since_s ?? '?'} 秒没有目标（${nodePath(n.node) || '?'}${why}）：在打队伍的有 ${mobs}；只记日志，不改动作`;
}
function formatNoTarget(r, t, member) {
  return { t, type: 'event', cls: 'c-incident', label: '没目标', text: (r.dry_run ? '【演练】' : '') + noTargetText(r), key: null, who: member };
}

// ---------------------------------------------------------------- the water hand-off lines (decide/trees/mage.py,
// decide/trees/handoff.py, 2026-12-08): the giver's (to) and the receiver's (from)
const TRADE_STEP = { opening: '等对方开窗', offered: '等对方核对接受', accepted: '等成交', seen: '刚看到', opened: '窗口已开' };
const TRADE_CANCEL = { switch_off: '开关关了', fight: '进入战斗', retreat: '大撤退', travel_hold: '赶路不还手', main_walking: '主力开始走',
  receiver_gone: '收方死了或离开了', declined: '收方没接受', moved: '有人移动了 3 码以上', drinking: '有人在喝水', open_timeout: '10 秒没开窗',
  accept_timeout: '10 秒没接受', timeout: '20 秒没成交', open_failed: '开不了交易', offer_failed: '放不进去', check_failed: '自己这边核对没过',
  accept_closed: '接受前窗口关了', accept_transport: '接受或确认时连接出错', accept_status: '接受或确认时读不懂交易窗口', accept_busy: '接受或确认时发现是别人的交易',
  accept_accept: '服务器拒绝了接受', accept_failed: '接受失败', accept_error: '接受出错' };
// a receiver's "end": what the mage's file said about that hand-off (its why, else its state; gone: no word of it)
const TRADE_END = { gone: '法师那边的单子没了', done: '法师说成交了（我这边没接受过）', opening: '法师还在等开窗', offered: '法师放好了水', accepted: '法师已接受', cancel: '取消了', timeout: '超时了' };
const TRADE_START = { after_gift: '刚给过他，等他下一次包裹读数', after_reset: '记忆清空过（死亡、读不到、重启），等他和法师的下一次包裹读数', backoff: '刚失败过，退避中',
  receiver_live: '他的守护没在真实运行（停着或演练），不开交易窗口', main_walking: '主力在走', receiver_here: '他不在（死了或离开了）',
  receiver_drinking: '他在喝水', moving: '有人在动（上一轮移动 ≥ 1 码）', distance: '距离超过 8 码', party_hp: '有人血量低于 70%（先补血）',
  receiver_bags: '他包里没有空格', item: '没有可给的水（或包裹读数里没有它的物品 id）', spare: '自己的水不够（自留 4 瓶）', split: '要拆叠但自己包里没有空格' };
const TRADE_DECLINE = { busy: '在和别人交易，没碰', closed: '交易窗口没开', status: '读不懂交易窗口（trade_status），没碰', declined: '核对没过，已取消',
  interact: 'interact 被拒', accept: 'trade_accept 被拒', transport: '连接出错', error: '出错' };
function tradeText(r) {
  const n = (x) => x ?? '?';
  const giver = r.to != null;
  switch (r.trade) {
    case 'start': return `开始给 ${r.to} 水：${n(r.count)} 瓶 ${r.name || '?'}（${r.split ? '拆叠' : '整叠'}；他有 ${n(r.his_water)} 瓶、${n(r.his_free)} 格空，我有 ${n(r.my_water)} 瓶、${n(r.my_free)} 格空，相距 ${n(r.yd)} 码）`;
    case 'opened': return giver ? `${r.to} 开了交易窗口（${n(r.after_s)} 秒）`
      : `交易窗口开了：${r.how === 'already' ? '服务器已经替双方开好，没再 interact' : r.how === 'interact' ? '对法师 interact 回去' : '演练，未发送'}（${n(r.after_s)} 秒）`;
    case 'offered': return `放进 ${n(r.count)} 瓶 ${r.name || '?'}${r.whole ? '（整叠）' : ''}，等 ${r.to} 核对接受（${n(r.after_s)} 秒）`;
    case 'seen': return `${r.from} 要给我 ${n(r.count)} 瓶 ${r.name || '?'}`;
    case 'accepted': return `核对通过，已接受 ${r.from} 的水（${n(r.count)} 瓶${r.how === 'already' ? '，之前已接受' : ''}）`;
    case 'done': return giver ? `成交：给了 ${r.to} ${n(r.count)} 瓶 ${r.name || '?'}（用时 ${n(r.after_s)} 秒）`
      : `成交：收到 ${r.from} 的 ${n(r.count)} 瓶 ${r.name || '?'}（用时 ${n(r.after_s)} 秒）`;
    case 'cancel': case 'timeout':
      return `交水${r.trade === 'timeout' ? '超时' : '取消'}：${TRADE_CANCEL[r.why] || r.why || '?'}${r.detail ? `（${r.detail}）` : ''}，在「${TRADE_STEP[r.step] || r.step || '?'}」这一步；`
        + (r.given === 'unsure' ? `自己已经接受过，可能已经成交：按给了 ${n(r.count)} 瓶记账，等 ${r.to} 下一次包裹读数再说`
          : `${n(r.retry_in_s)} 秒内不再给 ${r.to}（连续第 ${n(r.failures)} 次）`);
    case 'skip': return `想给 ${r.to} 水但现在不给：${TRADE_START[r.rule] || r.rule || '?'}${r.detail ? `（${r.detail}）` : ''}`;
    case 'declined': return `没接受 ${r.from} 的水：${TRADE_DECLINE[r.why] || r.why || '?'}${(r.reasons || []).length ? `（${r.reasons.join('；')}）` : ''}`
      + `${r.step === 'open' ? '，开窗这一步' : ''}${r.cancelled ? '，交易已取消' : ''}${r.error && !(r.reasons || []).length ? `：${r.error}` : ''}`;
    case 'end': return `交水结束（法师那边：${TRADE_CANCEL[r.why] || TRADE_END[r.why] || r.why || '?'}${r.unsure ? '，可能已经成交' : ''}），我这边停在「${TRADE_STEP[r.was] || r.was || '?'}」`;
    case 'stopped': {
      const res = r.result;
      return `守护退出时有交水在进行（和 ${r.with || '?'}，在「${TRADE_STEP[r.step] || r.step || '?'}」这一步）：${res ? (res.ok ? '已取消交易' : `取消失败（${res.error || '?'}）`) : '演练，未发送'}`;
    }
    case 'file_error': return `交接文件读不了，当作没有交接：${String(r.file || '').split(/[\\/]/).pop()}（${r.error || '?'}）`;
    default: return `交水：${r.trade}`;
  }
}
function formatTrade(r, t, member) {
  const bad = ['cancel', 'timeout', 'declined', 'end', 'stopped'].includes(r.trade);
  const cls = r.trade === 'file_error' ? 'c-error' : bad ? 'c-incident' : r.trade === 'skip' ? 'c-tick' : 'c-event';
  const key = ['start', 'done', 'cancel', 'timeout', 'declined', 'stopped'].includes(r.trade) ? 'trade' : r.trade === 'file_error' ? 'error' : null;
  return { t, type: r.trade === 'skip' ? 'sys' : r.trade === 'file_error' ? 'fail' : 'event', cls, label: '交水',
    text: (r.dry_run ? '【演练】' : '') + tradeText(r), key, who: member };
}

// ---------------------------------------------------------------- events reads after its own casts (decide/castwatch.py,
// Supervisor msg_93b5c09eaa35): a cast the server accepted, then reported failed
const CAST_FAIL_KIND = { bounced: '目标身上已有更强的效果（按 buff 已在处理，不立即重放）', interrupted: '读条被打断', other: '服务器报失败' };
const CAST_CANCEL = { gcd: '公共冷却等待', cast_bar: '读条等待', gcd_backstop: '执行器的公共冷却兜底', own_cooldown: '技能冷却标记',
  // what a tree takes back of its own (review-events-d item 3, Supervisor msg_5cce61623b71 / msg_47c5b9dc2542)
  sheep_mark: '羊标记（别的守护不再当它被羊）', stun_mark: '眩晕标记', forbearance: '自己 Divine Protection 的 60 秒 Forbearance 窗口',
  renew_timer: '给他的 Renew 计时（可以马上再放）', shield_timer: '给他的盾计时（不再当他有虚弱灵魂）',
  // Supervisor msg_777e679c135d (review-events-d-followup F3)
  loh_cooldown: 'Lay on Hands 的 1 小时冷却记录（留给治疗最后 15%）', dot_mark: 'Shadow Word: Pain 的 dot 标记（法师可以羊它）',
  swp_timer: '给它的 Shadow Word: Pain 计时（可以再上）',
  // the rogue's builder (Backstab / Sinister Strike) that failed after all: its point goes again (msg_01d4ec619ba4 batch 1 R)
  combo_point: '它加上的 1 个连击点（盗贼不再算它）' };
// the same spell failing on the same target again (Supervisor msg_b58c6bbc6e8c item 2): what waits wait_s instead
const CAST_WAITED = { renew_timer: '给他的 Renew', shield_timer: '给他的盾', swp_timer: '给它的 Shadow Word: Pain' };
// why a read only cleared the queue (its lines are of unknown age: they match nothing)
const DRAIN_WHY = { start: '守护刚启动', stop: '只观察结束', read_error: '上次读 events 失败', full: '上次清旧行读满了 30 行' };
const CAST_IGNORED = { not_pending: '不是在等结果的那个技能', ambiguous: '同名技能上一次的读条也可能报这一行，不算', repeat: '同一次读到的第二行',
  start: '守护刚启动 4 秒内，可能是上一个进程的读条报的，不算' };
function formatCastFailed(r, t, member) {
  const read = r.read === 'mid' ? '（读条中途读到）' : '';
  if (r.ignored) {
    return { t, type: 'sys', cls: 'c-tick', label: 'events', text: `events 里的施法失败没算：${r.cast_failed}（${r.reason || '?'}）：${CAST_IGNORED[r.ignored] || r.ignored}${r.pending ? `；在等 ${r.pending} 的结果` : ''}${read}`, who: member };
  }
  const cancelled = (r.cancelled || []).map((k) => CAST_CANCEL[k] || k).join('、') || '没有还在跑的等待';
  const waited = (r.waited || []).map((k) => CAST_WAITED[k] || k).join('、');
  const repeat = r.repeat ? `；同一技能对同一目标连续失败${waited ? `：${waited} ${r.wait_s ?? '?'} 秒后再放，不马上重放` : ''}` : '';
  return { t, type: 'event', cls: 'c-incident', label: '施法失败',
    text: `${r.cast_failed} 服务器接受后又报失败：${CAST_FAIL_KIND[r.kind] || r.kind || '?'}（${r.reason || '?'}），施法后 ${r.after_s ?? '?'} 秒${read}；取消 ${cancelled}${repeat}`,
    key: 'failed', who: member };
}
// ---------------------------------------------------------------- its own cast bar as the teammates' looks show it
// (decide/trees/shared.py follow_cast_bar / cut_cast_bar / drop_cast_bar, A, Supervisor msg_93b5c09eaa35 / msg_d1208f0117a9): the server's bar moved the wait
const BAR_HOW = { idle: '没在读条', other: '在读别的技能', done: '已读完' };
function castBarText(r) {
  const bar = r.spell ? `${r.spell} 读条` : '读条';
  const after = r.after_s != null ? `（施法后 ${r.after_s} 秒）` : '';
  switch (r.cast_bar) {
    case 'pushed':
      // lag_s (Supervisor msg_4671cefcdf99): that reading's look latency; up to lag_s + 0.1 s is latency, not a pushback
      return `${bar}被推迟${after}：${r.viewer || '队友'} 看到还剩 ${r.left_ms ?? '?'} 毫秒（${r.read_age_s ?? '?'} 秒前读到${r.lag_s != null ? `，读数延迟 ${r.lag_s} 秒` : ''}），读条等待延长 ${r.by_s ?? '?'} 秒，还要等 ${r.wait_s ?? '?'} 秒${r.capped ? '（到上限：施法时间 + 2 秒）' : ''}`;
    case 'ended': {
      const how = [...new Set((r.how || []).map((h) => BAR_HOW[h] || h))].join(' / ') || '没在读条';
      return `${bar}已结束${after}：连续两轮队友看到它${how}${r.other ? `（${r.other}）` : ''}，提前 ${r.early_s ?? '?'} 秒不再等`;
    }
    case 'unseen':
      return `${bar}${after}：没有队友看得到它，按自己的计时等（还剩 ${r.left_s ?? '?'} 秒）`;
    case 'cut':
      return `${bar}被自己的 ${r.by || '?'} 顶掉${after}（公共冷却过后服务器受理新施法会打断读条），读条等待结束（原本还剩 ${r.left_s ?? '?'} 秒）`;
    case 'dropped': {
      // shared.drop_cast_bar (Supervisor msg_d1208f0117a9): the retreat's walk went at once and its move cut the bar;
      // root_end (msg_b6ee00c67622): a bar of the retreat's start that a hold kept, dropped by the walk after the hold;
      // held "stun": that hold was a stun (review-castbar-followups-20261209 item 1)
      const why = r.why === 'retreat' ? '大撤退开始马上走'
        : r.why === 'root_end' ? `${r.held === 'stun' ? '昏迷' : '定身'}结束马上走（撤退开始时就在读的条）` : (r.why || '移动');
      return `${bar}丢掉${after}：${why}，移动打断了读条，读条等待结束（原本还剩 ${r.left_s ?? '?'} 秒）`;
    }
    case 'adopted':
      // healer.b_adopt (Supervisor msg_b6ee00c67622): kept as 撤退 b's bar, read out, its rest counted in the 8 s
      return `${bar}${after}：目标 ${r.member || '?'}（${r.hp ?? '?'}%）被围、治疗能站，当作撤退 b 的读条读完，不重读（还剩 ${r.left_s ?? '?'} 秒，算进 8 秒站立）`;
    default:
      return `读条：${r.cast_bar}`;
  }
}
function formatCastBar(r, t, member) {
  const quiet = r.cast_bar === 'unseen';
  return { t, type: quiet ? 'sys' : 'event', cls: quiet ? 'c-tick' : 'c-event', label: '读条',
    text: (r.dry_run ? '【演练】' : '') + castBarText(r), who: member };
}
function eventsSummary(e) {
  if (!e) return '';
  const m = Object.entries(e.matched || {}).map(([k, v]) => `${k} ${v}`).join('、');
  return `；读 events ${e.calls ?? 0} 次${e.errors ? `（失败 ${e.errors}）` : ''}${e.drains ? `，其中清旧行 ${e.drains} 次` : ''}${m ? `，施法失败 ${m}` : ''}${e.ignored ? `，没算的失败行 ${e.ignored}` : ''}${e.expired ? `，没来得及读 ${e.expired}` : ''}${e.skipped ? `，读失败后暂停中没读 ${e.skipped}` : ''}`;
}

// loot+ (logs/lootplus.jsonl, lootplus/runner.py; docs/design-loot-plus-20261209.md 7.1): every line is {loot: <kind>};
// main.js passes its key lines only (LOOT_ONLY: summary, yield, stop, unsure, manual, destroy, method, auto_off, error,
// need_vendor, sheep_read). loot+ never destroys an item (Supervisor msg_6391c15f140f): no new destroy / plan_diff line
// is written, old ones still format; a need_vendor line: nobody in the party has room (5.3), "需要卖店", and its end;
// sheep_read: the guards' marks could not be read (sheepRead, as the long move's)
const LOOT_WHY = { auto: '自动', api: '按请求', longmove: '长途移动', auto_retry: '自动重试' };
const LOOT_REFUSE = { off: '开关没开（mode 或 parts.loot 不是 live）', auto_off: '连续出错已自动关闭', held: '有人手动锁住了', yielding: '正在给舵手让位',
  backoff: '后端退避中', fighting: '有人在战斗（或刚打完不到 5 秒）', retreat: '大撤退中或刚撤退完', travel: '模块 2 的赶路状态不是 idle', longmove: '长途移动在走',
  main: '主力死了 / 在飞 / 在船上 / 不在大陆', running: '已经在一轮里', stale: '记录或模块 2 的输出不新鲜',
  // G2 (Supervisor msg_b282b61c5973): a sheep the guards' marks show is still alive (or the marks cannot be read, 3 reads at most)
  sheep: '还有被变羊的怪没杀' };
const LOOT_HOW = { done: '完成', nodata: '采集器没有给尸体数据', look_full: '视野满了', timeout: '超时', off: '开关关了', error: '出错', exit: '服务退出', stop_all: '一键停止', kill_all: '结束全部', longmove: '长途移动接管',
  fighting: '有人开打', retreat: '大撤退', travel: '赶路状态变了', held: '手动锁', yield: '让位', stale: '数据不新鲜', unread: '读不到', main: '主力换人', stop: '停止',
  sheep: '还有被变羊的怪没杀' };
const LOOT_LEVEL = { off: '关', dryrun: '演练', live: '开' };
const LOOT_RULE = { A1: '灰', A2: '空包', A3: '材料' };
// Supervisor msg_beb3531da368: equipment (class armor / weapon) with its quality, a corpse with its level, as the
// summary's text (lootplus/plan.py quality_tag / corpse_text); not known: left out (no "[?]", no "(L?)")
const LOOT_QUALITY = { 0: '灰', 1: '白', 2: '绿', 3: '蓝', 4: '紫' };
const lootTag = (i) => (i && ['armor', 'weapon'].includes(i.class) && Number.isInteger(i.quality) && LOOT_QUALITY[i.quality]
  ? `[${LOOT_QUALITY[i.quality]}] ` : '');
const lootCorpse = (r, name) => (Number.isInteger(r.level) && r.level > 0 ? `${name} (L${r.level})` : name);
const lootItems = (xs) => (Array.isArray(xs) ? xs : []).map((i) => {
  const n = (i && (i.name || i.id)) ?? '?';
  const q = i && i.quest;
  if (q) return `${lootTag(i)}${n}（Q${q.quest} ${q.have}→${Math.min((q.have ?? 0) + (i.count || 1), q.need ?? Infinity)}/${q.need}）`;
  return lootTag(i) + (i && i.count > 1 ? `${n} x${i.count}` : String(n));
}).join('、');
const lootMoney = (c) => { if (!(c > 0)) return ''; const g = Math.floor(c / 10000), s = Math.floor(c / 100) % 100, k = c % 100;
  return [[g, '金'], [s, '银'], [k, '铜']].filter(([v]) => v).map(([v, u]) => `${v} ${u}`).join(' '); };
function formatLoot(r, t) {
  const run = r.run != null ? `#${r.run} ` : '';
  const who = r.who || null;
  const q = (v) => (v === undefined || v === null || v === '' ? '?' : v);
  const corpse = r.corpse || q(r.id);
  const item = r.name || q(r.item);
  switch (r.loot) {
    case 'config': {
      const lv = r.levels || {};
      const part = (k, zh) => `${zh}${LOOT_LEVEL[(lv[k] || {}).level] || (lv[k] || {}).level || '?'}`;
      const cap = Object.values(lv).map((x) => x && x.capped).find(Boolean);
      return { t, type: 'sys', cls: 'c-event', label: '设置', text: `loot+ 开关：mode ${r.mode ?? '?'}，自动${r.auto ? '开' : '关'}，长途移动交给它${r.longmove_delegate ? '开' : '关'}；`
        + `${part('loot', '拾取')}${lv.clear ? ' / ' + part('clear', '清理') : ''} / ${part('gear', '装备')}${cap ? `（${cap}）` : ''}${r.auto_off ? '；已自动关闭' : ''}${(r.problems || []).length ? '；配置问题：' + r.problems.join('、') : ''}` };
    }
    // small-10 c (Supervisor msg_0cf42666e8ec): an automatic run's retry after a yield says which one, after which run's yield
    case 'start': return { t, type: 'event', cls: 'c-event', label: '开始', key: null,
      text: `拾取 ${run}开始（${LOOT_WHY[r.why] || r.why || '?'}${r.retry ? ` ${q(r.retry.n)}/${q(r.retry.max)}，#${q(r.retry.after_run)} 让位 ${q(r.retry.after_yield)} 之后` : ''}${r.dry_run ? '，演练' : ''}）：${(r.corpses || []).length} 具尸体${r.corpses_from === 'sightings' ? '（来自视野缓存）' : ''}${r.requested ? '，已请求采集器的尸体窗口' : ''}${r.by ? `（${r.by}）` : ''}` };
    case 'refuse': return { t, type: 'event', cls: 'c-tick', label: '拒绝', key: null,
      text: `${LOOT_WHY[r.reason] || r.reason || ''}拾取没开始：${LOOT_REFUSE[r.why] || r.why || '?'}${r.by ? `（${r.by} 请求的）` : ''}` };
    case 'corpse': {
      const body = lootCorpse(r, corpse);
      if (r.dry_run) return { t, type: 'act', cls: 'c-tick', label: '拾取', who, text: `演练：${q(r.who)} 会去捡 ${body}${r.escort ? `（${r.escort} 陪走）` : ''}` };
      if (r.ok === false) return { t, type: 'fail', cls: 'c-error', label: '拾取', who, text: `${q(r.who)} 捡 ${body} 失败：${r.error || '?'}${r.lost ? '（回答丢了，没重发）' : ''}` };
      const got = [lootMoney(r.gold), lootItems(r.items)].filter(Boolean).join('、');
      const left = (r.remaining || []).map((x) => `${x.name || x.id}${x.reason ? `（${x.reason === 'bags_full' ? '包满' : x.reason}）` : ''}`).join('、');
      return { t, type: 'act', cls: 'c-event', label: '拾取', who, text: `${q(r.who)} 拾 ${body}：${got || '没东西'}${left ? `；留在尸体上：${left}` : ''}${(r.master_loot || []).length ? `；待分配 ${r.master_loot.length} 件` : ''}` };
    }
    // Supervisor msg_adabd22f49ee (b): who is sent after the first looter for a share of his own, who not, and why
    case 'after': {
      const sent = (r.sent || []).map((x) => x.why || `派 ${x.who}`);
      const not = (r.not_sent || []).map((x) => `${x.who} ${x.why || '不派'}`);
      return { t, type: 'event', cls: 'c-tick', label: '之后的人', key: null, who,
        text: `${lootCorpse(r, corpse)} 之后的人：${[...sent, ...not].join('；') || '没有'}${r.learning ? `（学习期，已连续 ${r.learning.misses ?? '?'}/${r.learning.of ?? '?'} 具没人拾到按人掉的东西${r.learning.sent ? `，这一轮已派 ${r.learning.sent} 具` : ''}）` : ''}` };
    }
    case 'escort': {
      if (r.hit) return { t, type: 'event', cls: 'c-incident', label: '陪走', key: null, text: `陪走中有人被打：模块 2 过了 ${r.release_s ?? '?'} 秒才放开` };
      const p = Array.isArray(r.point) ? xyz(r.point) : '';
      return { t, type: 'act', cls: 'c-tick', label: '陪走', who, text: `陪 ${q(r.who)} 去 ${corpse}：第 ${r.step ?? '?'}/${r.of ?? '?'} 步 → ${p}${(r.resent || []).length ? `，补发 ${r.resent.join('、')}` : ''}${r.guard_follow ? '，守护发了 follow' : ''}${r.y ? `，触发 ${r.y}` : ''}${r.main_off_yd != null ? `，主力离点 ${r.main_off_yd} 码` : ''}` };
    }
    case 'skip': {
      const bag = /包满/.test(String(r.why || ''));
      return { t, type: 'event', cls: bag ? 'c-incident' : 'c-tick', label: '没捡', key: bag ? 'bags' : null, who,
        text: `${r.who ? r.who + '：' : ''}${r.corpse ? r.corpse + ' ' : ''}${r.why || '?'}${r.dry_run ? '（演练）' : ''}${r.capped ? `（${r.capped}）` : ''}` };
    }
    case 'destroy': {
      const what = `${r.name || q(r.id)}${r.count > 1 ? ` x${r.count}` : ''}`;
      const tier = r.tier === 'sell' ? '，可以卖档' : r.tier === 'cheap' ? '，便宜档' : '';
      return { t, type: r.dry_run ? 'event' : 'act', cls: r.dry_run ? 'c-tick' : 'c-incident', label: '清理', key: 'loot', who,
        text: `${r.dry_run ? '演练：会删' : '删了'} ${q(r.who)} 的 ${what}（${LOOT_RULE[r.rule] || r.rule || '?'}${tier}，单价 ${r.sell ?? '?'} 铜，为了 ${r.purpose || '?'}，${q(r.from)}:${q(r.slot)}）`
          + `${r.capped ? `；${r.capped}` : ''}${r.stale_inputs ? `；过期的输入：${r.stale_inputs.join('、')}` : ''}${r.dry_run && r.counted ? '；计入给 Supervisor 的 30 条' : ''}` };
    }
    case 'need_vendor': return r.end
      ? { t, type: 'event', cls: 'c-event', label: '卖店', key: null, text: String(r.text || '不再需要卖店') }
      : { t, type: 'event', cls: 'c-incident', label: '需要卖店', key: 'bags',
        text: String(r.text || `需要卖店：五个人的空格都不够这次拾取（要 ${r.need ?? '?'} 格）`) };
    case 'plan_diff': return { t, type: 'event', cls: 'c-incident', label: '清理', key: null, who,
      text: `${q(r.who)} 现读背包后的清理计划和演练的不一样：演练 ${(r.dry_run_plan || []).length} 叠，现在 ${(r.live_plan || []).length} 叠` };
    case 'assign':
    case 'unsure': return { t, type: 'act', cls: r.unsure || r.loot === 'unsure' ? 'c-incident' : 'c-event', label: r.loot === 'unsure' ? '拿不准' : '分配', key: r.loot === 'unsure' ? 'loot' : null,
      text: `${r.dry_run ? '演练：会把' : '把'} ${item} 分给 ${r.to || '?'}（${r.rule || '?'}${r.for_sale ? '，拿去卖' : ''}${r.spare ? '，备用' : ''}）${r.why ? '：' + r.why : ''}${r.capped ? `（${r.capped}）` : ''}` };
    case 'manual': {
      const gave = (r.forgone || []).map((x) => `${x.who}${(x.items || []).length ? `（${x.items.join('、')}）` : ''}`).join('、');
      return { t, type: 'event', cls: 'c-incident', label: '待人工分配', key: 'loot',
        text: `待人工分配：${item}（尸体 ${r.corpse_name || r.corpse || '?'}${r.suggest ? `，建议给 ${r.suggest}` : ''}）${r.why ? '：' + r.why : ''}${gave ? `；放弃的任务份额：${gave}` : ''}` };
    }
    case 'method': return { t, type: 'event', cls: 'c-incident', label: '拾取方式', key: 'loot', who,
      text: `${r.who ? r.who + ' 的 loot 回答里有 ' : ''}${r.why === 'rolling' ? 'roll（队伍拾取）' : r.why === 'round_robin' ? '轮流拾取的剩余物品' : r.why === 'master_loot' ? '队长分配的物品（master_loot）' : r.why || '?'}：${r.text || '拾取方式不是自由拾取'}` };
    case 'yield': return { t, type: 'event', cls: r.end ? 'c-event' : 'c-incident', label: '让位', key: r.end ? null : 'loot', who,
      text: r.end ? `${q(r.kind)} 让位结束（${q(r.who)} 站住了）` : `给舵手让位（${q(r.kind)}）：${r.why || r.who || '?'}${r.until ? `，到 ${hhmmss(r.until).slice(0, 8)}` : ''}` };
    case 'hold': return { t, type: 'event', cls: 'c-event', label: '手动锁', key: null,
      text: r.released ? `${r.by || '?'} 解除了拾取的手动锁${r.was && r.was !== r.by ? `（原来是 ${r.was} 锁的）` : ''}` : `${r.by || '?'} 锁住拾取 ${r.s ?? '?'} 秒${r.until ? `，到 ${hhmmss(r.until).slice(0, 8)}` : ''}${r.why ? `：${r.why}` : ''}` };
    case 'stop': return { t, type: 'event', cls: r.how === 'done' ? 'c-event' : 'c-incident', label: '停止', key: r.how === 'done' ? null : 'loot',
      text: `拾取 ${run}结束：${LOOT_HOW[r.how] || r.how || '?'}${r.why && r.why !== LOOT_HOW[r.how] ? `（${r.why}）` : ''}${r.kind === 'B' ? `，停下了 ${(r.halted || []).join('、') || '没人'}` : ''}` };
    case 'auto_off': return { t, type: 'fail', cls: 'c-error', label: '自动关闭', key: 'error',
      text: `loot+ 连续出错 ${r.count ?? 3} 次，自己变 off（改 mode 或重启才恢复）：${r.error || '?'}` };
    case 'summary': return { t, type: 'event', cls: r.how === 'done' ? 'c-event' : 'c-incident', label: '汇总', key: 'loot', text: String(r.text || `拾取 ${run}结束`) };
    case 'stats': {
      const calls = Object.entries(r.calls || {}).map(([k, v]) => `${k} ${v}`).join('、') || '没有';
      const e = r.escort || {};
      return { t, type: 'sys', cls: 'c-event', label: '统计', text: `loot+ ${Math.round((r.seconds ?? 3600) / 60)} 分钟：调用 ${calls}；推到下一轮 退避 ${r.held ?? 0}、预算 ${r.over_budget ?? 0}、推迟 ${r.deferred ?? 0}，回答丢了 ${r.lost ?? 0}`
        + `；陪走 ${e.steps ?? 0} 步、补发 ${e.resends ?? 0}、偏离 ${e.deviations ?? 0}、被打 ${e.hit ?? 0}${e.hit_max_s != null ? `（最久 ${e.hit_max_s} 秒）` : ''}${r.dry_counted ? `；演练会删 ${r.dry_counted} 条` : ''}`
        + `${r.refused ? `；拒绝了 ${r.refused} 次销毁调用（loot 永远不销毁物品）` : ''}` };
    }
    case 'error': return { t, type: 'fail', cls: 'c-error', label: '错误', key: 'error', text: `loot+ 出错（第 ${r.count ?? '?'} 次）：${r.error || '?'}` };
    case 'sheep_read': return sheepRead(r, t, 'loot+ ', '杀完再去捡', '先不去捡');
    default: return null;
  }
}

function formatGuard(r, t, member) {
  if (r.spot) return formatSpot(r, t, member);
  if (r.trade) return formatTrade(r, t, member);
  if (r.breath) return formatBreath(r, t, member);
  if (r.rotation) return formatRotation(r, t, member);
  if (r.flee) return formatFlee(r, t, member);
  if (r.no_target) return formatNoTarget(r, t, member);
  if (r.retreat) return formatRetreat(r, t, member);
  if (r.cast_failed) return formatCastFailed(r, t, member);
  if (r.cast_bar) return formatCastBar(r, t, member);
  if (r.events === 'read_error') {
    const what = r.read === 'drain' ? '这次是清旧行的读，下次再清' : `${r.pending ? r.pending + ' 的' : '这次施法的'}等待照旧`;
    return { t, type: 'fail', cls: 'c-error', label: 'events', text: `读 events 失败（第 ${r.count ?? '?'} 次）：${r.error || '?'}；${what}${r.backoff_s != null ? `，${Math.round(r.backoff_s)} 秒内不再读` : ''}`, who: member };
  }
  if (r.events === 'drained') {
    const fl = (r.failures || []).map((x) => `${x.spell}（${x.key}）`).join('、');
    return { t, type: 'sys', cls: 'c-tick', label: 'events', text: `清掉 events 里的旧行（${DRAIN_WHY[r.why] || r.why || '?'}）：${r.lines ?? '?'} 行${fl ? `，其中施法失败 ${fl}${r.failures_n ? ` 等 ${r.failures_n} 条` : ''}` : ''}，都不算${r.pending ? `；${r.pending} 这次的结果不再读` : ''}`, who: member };
  }
  if (r.action) {
    const res = r.result;
    const failed = res && res.ok === false;
    const spell = String(r.action.spell || '');
    const key = failed ? 'failed' : DANGER_NODES.some((n) => String(r.by).includes(n)) ? 'danger' : /polymorph/i.test(spell) ? 'polymorph'
      : /\/(C0_)?stop_chase$|\/C4_flee$/.test(String(r.by)) ? 'flee' : /\/T_travel\//.test(String(r.by)) ? 'travel' : /\/R_retreat\//.test(String(r.by)) && r.action.do !== 'move' ? 'retreat' : null;
    const path = nodePath(r.by);
    const why = r.action.why != null ? String(r.action.why) : '';
    const act = actText(r.action);
    const second = r.second ? '同一轮第二个动作：' : '';
    return { t, type: failed ? 'fail' : 'act', cls: failed ? 'c-error' : res && res.ok === null ? 'c-tick' : 'c-event', label: nodeLast(r.by) || '动作',
      text: `${second}${act}${res ? ' → ' + resultText(res) : ''}${why ? '（' + why + '）' : ''} · ${path}`,
      parts: [{ c: 'act', s: second + act }, ...resultParts(res, r.action), { c: 'tail', s: [why, path].filter(Boolean).join(' · ') }],
      key, who: member, by: String(r.by || ''), sig: actionSig(r.action, r.by, res) + (r.second ? '|second' : '') };
  }
  if (r.hold) return { t, type: 'hold', cls: 'c-tick', label: '等待', text: `${nodePath(r.hold)}：本轮不动作`, tick: true, who: member, by: String(r.hold), sig: `hold|${r.hold}` };
  if (r.observe) {
    const ST = { dead: '死亡', ghost: '灵魂状态', unreadable: '读不到状态', unknown: '状态未知', paused_legacy: '旧版 teamfight 脚本在运行', flying: '飞行中（坐飞行点）', transport: '在船、飞艇、电车或电梯上', no_position: '读不到自己的位置' };
    const end = r.observe === 'end';
    if (r.forgot) return { t, type: 'event', cls: 'c-error', label: '观察', text: r.text || `${ST[r.observe] || r.observe} ${r.after_s ?? '?'} 秒：清空决策树记忆和标记`, key: null, who: member };
    const old = (r.legacy || []).map((x) => `${String(x.file || '').split(/[\\/]/).pop()} PID ${x.pid}`).join('、');
    const endText = r.was === 'no_position' ? '又读到位置了，接着决策（记忆保留）' : r.was === 'flying' ? '落地了，重新开始决策（记忆保留）' : r.was === 'transport' ? '下了交通工具，重新开始决策（记忆保留）' : r.was === 'paused_legacy' ? '旧版脚本已不在，重新开始决策' : r.was === 'unreadable' ? '又读到了，接着决策（记忆保留）' : '恢复存活，重新开始决策';
    // a stop of 3 s or less reads no events to clear them (Supervisor msg_b58c6bbc6e8c item 1; older lines have no drain)
    const short = end && r.drain === false ? `（只停了 ${r.pause_s ?? '?'} 秒，events 不清旧行）` : '';
    return { t, type: 'event', cls: end ? 'c-event' : 'c-error', label: '观察', text: end ? endText + short : `${ST[r.observe] || r.observe}：只观察，不做任何动作${old ? '（' + old + '）' : ''}`,
      key: end || r.observe === 'unreadable' || r.observe === 'flying' || r.observe === 'transport' || r.observe === 'no_position' ? null : r.observe === 'paused_legacy' ? 'error' : 'death', who: member };
  }
  if (r.follow) {
    const res = r.result;
    const text = r.follow === 'kept' ? (r.why || '退出时没有停止跟随') : `退出时停止服务器跟随：${res ? (res.ok ? '成功' : `失败（${res.error || '?'}）`) : '?'}`;
    return { t, type: res && res.ok === false ? 'fail' : 'sys', cls: res && res.ok === false ? 'c-error' : 'c-event', label: '跟随', text, who: member };
  }
  if (r.marks_error) return { t, type: 'fail', cls: 'c-error', label: '标记', text: `${r.text || '标记文件读不了'}：${String(r.file || '').split(/[\\/]/).pop()}（${r.marks_error}）`, key: 'error', who: member };
  if (r.spellbook) return { t, type: 'sys', cls: 'c-event', label: '技能书', text: `技能书更新（共 ${r.spells ?? '?'} 个）：新增 ${(r.new || []).join('、') || '-'}`, who: member };
  if (r.started) {
    const sk = r.skills || {};
    const skill = sk.error ? `技能文件读不了（${sk.error}），所有技能都可用`
      : `技能文件启用 ${sk.enabled ?? '?'} 个${(sk.not_learned || []).length ? '，还没学会 ' + sk.not_learned.join('、') : ''}${(sk.unconfigured || []).length ? '，没配置 ' + sk.unconfigured.join('、') : ''}`;
    const mode = r.execute === 'dry_run' ? '演练模式（不发送）' : r.execute === 'live' ? '实战模式' : '只决策';
    return { t, type: 'sys', cls: 'c-event', label: '启动', text: `${mode}，${r.self}${r.server ? `（${r.server}）` : ''}，技能书 ${r.spells ?? '?'} 个，${skill}${r.parent_pid ? '' : '（不是应用启动的）'}` };
  }
  if (r.skills === 'unconfigured') return { t, type: 'fail', cls: 'c-error', label: '技能', text: r.text || `没配置的技能：${(r.names || []).join('、')}`, key: 'error', who: member };
  if (r.rule_errors) return { t, type: 'fail', cls: 'c-error', label: '规则错误', text: `${[].concat(r.rule_errors).map((e) => (typeof e === 'string' ? e : JSON.stringify(e))).join('\n')}（第 ${r.count} 次）`, key: 'error', who: member };
  if (r.summary) {
    const s = r.summary;
    const q = (v) => v ?? '?';
    return { t, type: 'sys', cls: 'c-event', label: '统计', text: `${q(s.seconds)} 秒 ${q(s.passes)} 轮决策，动作 ${q(s.actions)}${s.failed != null ? `（失败 ${s.failed}）` : ''}${s.second ? `，其中同一轮第二个动作 ${s.second}` : ''}${s.second_skip && Object.keys(s.second_skip).length ? `（没发出的第二次决策：${Object.entries(s.second_skip).map(([k, v]) => `${SECOND_SKIP[k] || k} ${v}`).join('、')}）` : ''}，观察 ${q(s.observe)}；决策最慢 ${q(s.decide_ms_max)} ms${s.exec_ms_max != null ? `，执行最慢 ${s.exec_ms_max} ms` : ''}；采集到决策平均 ${q(s.latency_ms_avg)} ms、最慢 ${q(s.latency_ms_max)} ms${eventsSummary(s.events)}${s.mcp_conn ? '；' + connText(s.mcp_conn) : ''}` };
  }
  return null;
}

function format(line) {
  const r = line.rec;
  if (!r) return { t: '', type: 'fail', cls: 'c-error', label: '原始', text: line.raw };
  const t = r.t;
  const f = line.daemon === 'collector' ? formatCollector(r, t) : line.daemon === 'common' ? formatCommon(r, t)
    : line.daemon === 'longmove' ? formatLongmove(r, t) : line.daemon === 'lootplus' ? formatLoot(r, t)
    : line.daemon === 'grind' ? formatGrind(r, t) : formatGuard(r, t, line.member);
  if (f) return f;
  if (r.round_error) return { t, type: 'fail', cls: 'c-error', label: '错误', text: `${r.round_error}${r.count ? `（第 ${r.count} 次）` : ''}${Array.isArray(r.at) && r.at.length ? ' @ ' + r.at.join(' → ') : ''}`, key: 'error', who: line.member };
  if (r.exit) return { t, type: 'fail', cls: 'c-error', label: '退出', text: r.exit === 'parent_gone' ? `启动它的应用（PID ${r.parent_pid}）已不在，自动退出` : r.exit, key: 'error', who: line.member };
  if (r.interrupted) return { t, type: 'sys', cls: 'c-event', label: '中断', text: 'Ctrl+C' };
  if (r.stopped) {
    const n = r.rounds ?? r.records ?? r.passes;
    return { t, type: 'sys', cls: 'c-event', label: '停止', text: `已退出${n != null ? `（共 ${n} 轮）` : ''}` };
  }
  const { t: _t, ...rest } = r;
  return { t, type: 'sys', cls: '', label: '其他', text: JSON.stringify(rest) };
}

// ---------------------------------------------------------------- folding (no DOM)
// A member's row that repeats its previous one (same actionSig, e.g. a follow / move re-sent every few rounds) is merged
// into it: the count goes up, the time range grows, the row shows the latest details. A wait at the node of the action
// just shown (the guard waits between two re-sends) is absorbed into it. Any other row of that member ends the run,
// except its minute summary. gapS > 0: only merge rows at most that many seconds apart.
// A row with `join` (trail_cut: one line per member at one moment) goes into the last such row with the same join key:
// one row naming every member ("Owentank、Owenheal 走了回头路…"), not a count.
function placer(on, gapS) {
  const last = new Map(); // member -> its last group
  let joined = null; // the last group of rows with a join key
  return (f) => {
    if (on && f.join && joined && !joined.dead && joined.join === f.join) {
      if (!joined.names.includes(f.joinName)) joined.names.push(f.joinName);
      joined.lastF = { ...f, text: `${joined.names.join('、')} ${f.joinRest}`, parts: undefined };
      joined.endT = f.t; joined.endSeq = f.seq;
      return { group: joined, merged: true };
    }
    const m = f.foldAs || f.member || null; // foldAs: rows folding as their own stream (longmove's call_failed, ashore)
    const g = m ? last.get(m) : null;
    if (on && g && !g.dead && (!gapS || secs(f.t) - secs(g.endT) <= gapS)) {
      if (f.sig && g.sig === f.sig) { g.count++; g.lastF = f; g.endT = f.t; g.endSeq = f.seq; return { group: g, merged: true }; }
      if (f.tick && !g.tick && g.by && g.by === f.by) { g.holds++; g.endSeq = f.seq; return { group: g, absorbed: true }; }
    }
    const n = { f, lastF: f, count: 1, holds: 0, sig: f.sig || null, by: f.by || null, tick: !!f.tick, firstSeq: f.seq, endSeq: f.seq,
      endT: f.t, el: null, x: null, gen: 0 };
    if (f.join) { n.join = f.join; n.names = [f.joinName]; joined = n; }
    if (m && !(f.type === 'sys' && f.label === '统计')) last.set(m, n);
    return { group: n, merged: false };
  };
}

// ---------------------------------------------------------------- log panes
function allVisible(f) {
  if (hide.who.has(f.daemon) || hide.type.has(f.type)) return false;
  if (!query) return !f.quiet;
  if (f.hay === undefined) f.hay = `${SRC_LABEL[f.daemon] || ''} ${f.member || ''} ${f.label} ${f.text}`.toLowerCase();
  return f.hay.includes(query);
}
function keyVisible(f) {
  const w = $('#key-who').value;
  return !!f.key && !hide.kind.has(f.key) && (!w || f.who === w);
}

const P = {
  all: { id: 'all', rows: allRows, max: MAX_ALL, gap: 0, visible: allVisible, empty: '暂无日志' },
  key: { id: 'key', rows: keyRows, max: MAX_KEY, gap: KEY_GAP_S, visible: keyVisible, empty: '暂无关键事件' },
};
for (const p of Object.values(P)) {
  Object.assign(p, { box: $('#' + p.id), jump: $(`#${p.id}-jump`), groups: [], pending: [], dirty: new Set(), follow: true, fresh: 0, gen: 0,
    lastTop: 0, place: placer(fold, p.gap) });
  // auto-scroll while the view is at the bottom. Scrolling up (wheel, scrollbar, keys, a key-event jump) pauses it and
  // the jump button counts the new rows; back at the bottom it follows again. A layout change alone never pauses it.
  p.box.onscroll = () => {
    const b = p.box;
    if (b.scrollHeight - b.scrollTop - b.clientHeight < 30) { p.follow = true; p.fresh = 0; } else if (b.scrollTop < p.lastTop - 2) p.follow = false;
    p.lastTop = b.scrollTop;
    jumpBtn(p);
  };
  p.jump.onclick = () => { p.follow = true; p.fresh = 0; toBottom(p); jumpBtn(p); };
  if (typeof ResizeObserver !== 'undefined') new ResizeObserver(() => { if (p.follow) toBottom(p); }).observe(p.box);
}

const span = (c, s) => { const e = document.createElement('span'); if (c) e.className = c; if (s != null) e.textContent = s; return e; };

function fill(g) {
  const f = g.lastF;
  const parts = (f.parts || [{ c: 'txt', s: f.text }]).filter((q) => q.s);
  const els = parts.filter((q) => q.c !== 'tail').map((q) => span(q.c, q.s));
  if (g.count > 1) {
    const r = span('rep', `×${g.count} · 至 ${hhmmss(g.endT)}`);
    r.title = `同一动作连续 ${g.count} 次${g.holds ? `，中间在同一节点等待 ${g.holds} 次` : ''}：${hhmmss(g.f.t)} – ${hhmmss(g.endT)}（显示的是最后一次的细节）`;
    els.push(r);
  }
  for (const q of parts) if (q.c === 'tail') els.push(span(q.c, q.s)); // why / node path, muted, last
  g.x.replaceChildren(...els);
}

function rowEl(p, g) {
  const f0 = g.f;
  const f = g.lastF;
  const el = document.createElement('div');
  el.className = `ln t-${f.type || 'sys'}${f.key ? ' k-' + f.key : ''}${p.id === 'key' && f.who === HEALER ? ' healer' : ''}`;
  el.dataset.who = f.daemon || '';
  const t = span('t', hhmmss(f0.t));
  if (f0.raw) t.title = String(f0.raw).slice(0, 1500); // the original log line
  const w = span('who r-' + (f.daemon || 'x'), SRC_LABEL[f.daemon] || f.daemon || '?');
  if (f.member) w.title = f.member;
  const k = p.id === 'key' ? span('k kb-' + f.key, KEY_LABEL[f.key] || f.label) : span('k', f.label);
  k.title = f.by ? nodePath(f.by) || f.by : f.label;
  g.x = span('x');
  el.append(t, w, k, g.x);
  g.el = el;
  g.gen = p.gen;
  fill(g);
  if (p.id === 'key') { el.title = '点击：在全量日志里定位到这一行'; el.onclick = () => locate(g.f); }
  return el;
}

function placeholder(p) {
  const e = document.createElement('div');
  e.className = 'empty';
  e.textContent = p.rows.length ? '没有符合筛选条件的日志' : p.empty;
  p.box.appendChild(e);
}
function toBottom(p) { p.box.scrollTop = p.box.scrollHeight; p.lastTop = p.box.scrollTop; }
function jumpBtn(p) {
  p.jump.classList.toggle('hidden', p.follow);
  p.jump.textContent = p.fresh ? `↓ ${p.fresh} 条新日志` : '↓ 回到最新';
}

// a new row for pane p: folded into an earlier one or queued for the next flush
function add(p, f) {
  if (!p.visible(f)) return;
  const r = p.place(f);
  f['g_' + p.id] = r.group;
  if (r.merged || r.absorbed) { if (r.group.el) p.dirty.add(r.group); } else p.pending.push(r.group);
}

function flush(p) {
  for (const g of p.dirty) if (g.el) fill(g);
  p.dirty.clear();
  if (p.pending.length) {
    const frag = document.createDocumentFragment();
    for (const g of p.pending) { frag.appendChild(rowEl(p, g)); p.groups.push(g); }
    if (p.groups.length === p.pending.length) p.box.replaceChildren(); // the placeholder
    p.box.appendChild(frag);
    if (!p.follow) p.fresh += p.pending.length;
    p.pending = [];
  }
  trim(p);
  if (p.follow) toBottom(p);
  jumpBtn(p);
}

// drop rows past the cap; rows still being folded into stay. Scrolled up: keep the view where it is.
function trim(p) {
  const min = p.rows.length ? p.rows[0].seq : Infinity;
  let n = 0;
  while (n < p.groups.length && (p.groups[n].endSeq < min || p.groups.length - n > p.max)) n++;
  if (!n) return;
  const h = p.follow ? 0 : p.box.scrollHeight;
  for (const g of p.groups.splice(0, n)) { g.dead = true; if (g.el) g.el.remove(); } // dropped: nothing folds into it any more
  if (!p.follow) p.box.scrollTop -= h - p.box.scrollHeight;
  if (!p.groups.length) placeholder(p);
}

function rerender(p) {
  p.gen++;
  p.place = placer(fold, p.gap);
  p.groups = [];
  p.pending = [];
  p.dirty.clear();
  p.fresh = 0;
  for (const f of p.rows) {
    if (!p.visible(f)) continue;
    const r = p.place(f);
    f['g_' + p.id] = r.group;
    if (!r.merged && !r.absorbed) p.groups.push(r.group);
  }
  const frag = document.createDocumentFragment();
  for (const g of p.groups) frag.appendChild(rowEl(p, g));
  p.box.replaceChildren(frag);
  if (!p.groups.length) placeholder(p);
  if (p.follow) toBottom(p);
  jumpBtn(p);
}

// a key event -> its row in the full pane (or the nearest shown row before it when filters hide it)
let flashed = null;
function locate(f) {
  const p = P.all;
  let g = f.g_all;
  let near = false;
  if (!g || g.gen !== p.gen || !g.el || !g.el.isConnected) {
    g = null;
    near = true;
    let lo = 0;
    let hi = p.groups.length - 1;
    while (lo <= hi) {
      const mid = (lo + hi) >> 1;
      if (p.groups[mid].firstSeq <= f.seq) { g = p.groups[mid]; lo = mid + 1; } else hi = mid - 1;
    }
  }
  if (!g || !g.el) { say(`全量日志里没有 ${hhmmss(f.t)} 这一行（已清理、被筛选掉，或超出保留的 ${MAX_ALL} 条）`, false); return; }
  if (flashed) flashed.classList.remove('flash');
  flashed = g.el;
  g.el.classList.add('flash');
  setTimeout(() => { if (flashed === g.el) { g.el.classList.remove('flash'); flashed = null; } }, 2500);
  g.el.scrollIntoView({ block: 'center' });
  if (near) say(`${hhmmss(f.t)} 这一行在全量日志里被筛选隐藏了，已定位到它之前最近的一行`, true);
}

function cap(rows, max) { if (rows.length > max) rows.splice(0, rows.length - max); }

// filter chips: click = show / hide, right click = only this one (right click again = all)
const chips = { who: {}, type: {}, kind: {} };
function makeChips(box, kind, labels, cls, tips) {
  for (const [k, label] of Object.entries(labels)) {
    const el = document.createElement('button');
    el.className = `chip ${cls}`;
    el.dataset[kind] = k;
    const n = span('n', '');
    el.append(document.createTextNode(label), n);
    el.title = `${tips[k] ? tips[k] + '\n' : ''}点击：显示 / 隐藏；右键：只看它（再右键恢复全部）`;
    el.onclick = () => toggleChip(kind, k, false);
    el.oncontextmenu = (e) => { e.preventDefault(); toggleChip(kind, k, true); };
    chips[kind][k] = { el, n };
    box.appendChild(el);
  }
  paintChips(kind);
}
function paintChips(kind) { for (const [k, c] of Object.entries(chips[kind])) c.el.classList.toggle('on', !hide[kind].has(k)); }
function toggleChip(kind, k, solo) {
  const set = hide[kind];
  const keys = Object.keys(chips[kind]);
  if (solo) {
    const only = !set.has(k) && keys.every((x) => x === k || set.has(x));
    set.clear();
    if (!only) for (const x of keys) if (x !== k) set.add(x);
  } else if (set.has(k)) set.delete(k);
  else set.add(k);
  store.set('ui-hide-' + kind, [...set]);
  paintChips(kind);
  rerender(kind === 'kind' ? P.key : P.all);
  counts();
}
makeChips($('#all-who'), 'who', SRC_LABEL, 'role', {});
for (const k of Object.keys(SRC_LABEL)) chips.who[k].el.classList.add('r-' + k);
makeChips($('#all-type'), 'type', TYPE_LABEL, 'type', TYPE_TIP);
makeChips($('#key-kinds'), 'kind', KEY_LABEL, 'kind', KEY_TIP);
for (const k of Object.keys(KEY_LABEL)) chips.kind[k].el.classList.add('kc-' + k);

function counts() {
  const shown = P.all.groups.length;
  $('#all-count').textContent = `共 ${allRows.length} 条${shown !== allRows.length ? ` · 显示 ${shown} 行` : ''}`;
  const by = {};
  for (const f of allRows) by[f.type] = (by[f.type] || 0) + 1;
  for (const [k, c] of Object.entries(chips.type)) { c.n.textContent = String(by[k] || 0); c.el.classList.toggle('hot', k === 'fail' && by[k] > 0); }
  const kn = {};
  for (const f of keyRows) kn[f.key] = (kn[f.key] || 0) + 1;
  for (const [k, c] of Object.entries(chips.kind)) { c.n.textContent = String(kn[k] || 0); c.el.classList.toggle('hot', (k === 'danger' || k === 'error' || k === 'failed') && kn[k] > 0); }
  $('#key-count').textContent = `共 ${keyRows.length} 条`;
}

function addWho(name) {
  if (!name || whoSeen.has(name)) return;
  whoSeen.add(name);
  const o = document.createElement('option'); o.value = name; o.textContent = name; $('#key-who').appendChild(o);
}

let seq = 0;
window.guard.onLines(({ lines, reset }) => {
  if (reset) { allRows.length = 0; keyRows.length = 0; }
  for (const line of lines) {
    const f = format(line);
    f.daemon = line.daemon;
    f.member = line.member || null;
    f.seq = ++seq;
    f.raw = line.raw;
    if (after(f, 'all')) { allRows.push(f); if (!reset) add(P.all, f); }
    if (f.key && after(f, 'key')) { addWho(f.who); keyRows.push(f); if (!reset) add(P.key, f); }
  }
  cap(allRows, MAX_ALL);
  cap(keyRows, MAX_KEY);
  if (reset) { rerender(P.all); rerender(P.key); } else { flush(P.all); flush(P.key); }
  counts();
});

// ---------------------------------------------------------------- status and controls
let sayTimer = null;
function say(text, ok) {
  const m = $('#msg');
  $('#msg-text').textContent = text || '';
  m.className = 'msg' + (text ? ' show ' + (ok ? 'ok' : 'bad') : '');
  clearTimeout(sayTimer);
  if (text && ok) sayTimer = setTimeout(() => say(''), 15000); // errors stay until closed
}
$('#msg-x').onclick = () => say('');

const label = (id) => (lastStatus?.daemons.find((d) => d.id === id) || {}).label || ({ legacy: '旧版脚本', query: '进程查询' }[id] || id);

// top bar alert (wow commander 2026-12-12 C; the 09:48 wipe: a long move walked into mobs with all five guards in
// --dry-run): a guard that is not running live while the long move walks or a member fights -> one line, else ''
function guardAlert(s) {
  const off = (s.daemons || []).filter((d) => !d.infra && !(d.running && d.mode !== 'dry'));
  if (!off.length) return '';
  const moving = s.longmove === 'moving';
  const fighting = (s.collector && s.collector.ageS < 10 && s.collector.fighting) || [];
  if (!moving && !fighting.length) return '';
  const who = off.map((d) => `${d.label}${d.running ? '（演练）' : '（没在运行）'}`).join('、');
  const what = [moving ? '长途移动在走' : '', fighting.length ? `${fighting.join('、')} 在战斗` : ''].filter(Boolean).join('，');
  return `⚠ ${what}，但守护 ${who} 不在实战：打架没人加血、拉怪、输出`;
}

// the collector runs but read nobody for READ_FAIL_ROUNDS records in a row (lizard brain 2026-12-13, commander
// msg_aec226122a6e: five "connect: KeyError ... is not in mcp.json" for 13 minutes while its block stayed green and
// every guard sat at observe=unreadable): -> the first member's error, else null. An old record does not count.
const READ_FAIL_ROUNDS = 3;
function readFail(s) {
  const c = s && s.collector;
  const run = (s && s.daemons || []).find((d) => d.id === 'collector');
  if (!c || !run || !run.running || !(c.ageS < Math.max(3, 2.5 * (c.pollS || 1))) || !((c.allFailRounds || 0) >= READ_FAIL_ROUNDS)) return null;
  return { rounds: c.allFailRounds, seconds: c.allFailS, error: c.firstError || '没有错误信息' };
}

function readFailAlert(s) {
  const f = readFail(s);
  return f ? `⚠ 采集连续 ${f.rounds} 轮一个人都读不到${f.seconds != null ? `（${f.seconds} 秒）` : ''}，守护全部看不见游戏：${f.error}` : '';
}

// members not on the main's map for OFF_MAP_S or more (commander msg_f81c2d4d0d70 (3); main.js offMap): one red line in
// the top bar with each one's map, the main's map, flying; a fresh record only (a ride's entrance flips maps for a moment)
const OFF_MAP_S = 5;
function offMapAlert(s) {
  const c = s && s.collector;
  if (!c || !(c.ageS < Math.max(3, 2.5 * (c.pollS || 1))) || !Array.isArray(c.offMap)) return '';
  const off = c.offMap.filter((x) => (x.offS || 0) >= OFF_MAP_S);
  if (!off.length) return '';
  const who = off.map((x) => `${x.name}（map ${x.map}${x.zone ? ' ' + x.zone : ''}${x.flying ? '，在飞行' : ''}）`).join('、');
  return `⚠ ${who} 不在同一张图：主力${c.main ? ' ' + c.main + ' ' : ''}在 map ${c.mainMap ?? '?'}，队伍分开了`;
}

// commander msg_289d382a1192: the party walked by hand MANUAL_HINT_S or more (main.js manualMove: the main moves, the
// long move does not walk, grind does not run): a grey line under the top bar; display only
const MANUAL_HINT_S = 20;
function manualHint(s) {
  return s && typeof s.manualS === 'number' && s.manualS >= MANUAL_HINT_S ? '手动移动中：没有长途移动的前方危险检查' : '';
}

async function refresh() {
  const s = await window.guard.status();
  lastStatus = s;
  renderCards(s);
  const alert = [readFailAlert(s), offMapAlert(s), guardAlert(s)].filter(Boolean).join('\n');
  $('#alert').textContent = alert;
  $('#alert').classList.toggle('show', !!alert);
  const hint = manualHint(s);
  $('#hint').textContent = hint;
  $('#hint').classList.toggle('show', !!hint);
  const stopped = s.daemons.filter((d) => d.stopFile).map((d) => d.label);
  const c = s.collector;
  const live = c && c.ageS < Math.max(3, 2.5 * (c.pollS || 1));
  const failedNames = c && Array.isArray(c.failed) ? c.failed.filter((x) => typeof x === 'string') : [];
  $('#sub').textContent = (live
    ? `采集第 ${c.seq} 轮（${c.ageS} 秒前）· ${c.ok}/${c.total} 人读到${failedNames.length ? '（读不到 ' + failedNames.join('、') + '）' : ''} · 怪 ${c.mobs} 只${c.main !== undefined ? ' · 主力 ' + (c.main || '无') : ''}`
    : '采集：没有新记录') + (stopped.length ? ' · 停止文件存在：' + stopped.join('、') : '');
  $('#sub').classList.toggle('live', !!live);
  for (const [id, v] of [['#poll-s', s.settings.pollS], ['#status-s', s.settings.statusS]]) {
    const el = $(id);
    if (document.activeElement !== el && !el.classList.contains('dirty')) el.value = v;
  }
  $('#foot').textContent = `项目 ${s.config.projectDir} · 日志 ${s.files.logs} · 设置 ${s.files.collectorConfig}`
    + s.daemons.filter((d) => !d.scriptExists).map((d) => ` · 找不到 ${d.paths.module}`).join('');
  if (!$('#cfg-dir').value) { $('#cfg-dir').value = s.config.projectDir; $('#cfg-py').value = s.config.python; }
}

// module strip: one small block per module (state colour, name, state text, start / stop)
const cards = {};
function makeCard(d) {
  const el = document.createElement('div');
  el.dataset.d = d.id;
  const dot = span('dot');
  const info = span('info');
  const l1 = span('l1');
  l1.append(span('nm', d.label), span('who', d.who));
  const st = span('st', '');
  const bg = span('bags', '');   // the collector's card only (bagsLine)
  info.append(l1, st, bg);
  const go = document.createElement('button'); go.className = 'go'; go.textContent = '▶'; go.title = `启动${d.label}`;
  const sp = document.createElement('button'); sp.className = 'stop'; sp.textContent = '■'; sp.title = `停止${d.label}`;
  go.onclick = () => busy(go, async () => {
    say(`启动${d.label}中…${d.infra ? '' : '（读技能书）'}`, true);
    const r = await window.guard.start(d.id, { dryRun: $('#opt-dry').checked });
    const inf = (r.infra || []).map((x) => (x.ok ? `${label(x.id)}也已启动 PID ${x.pid}` : `${label(x.id)}启动失败：${x.error}${x.tail ? '\n' + x.tail : ''}`)).join('；');
    say(r.ok ? `${d.label}已启动 PID ${r.pid}：${r.args.join(' ')}${inf ? '；' + inf : ''}` : `${d.label}启动失败：${r.error}${r.tail ? '\n' + r.tail : ''}${inf ? '\n' + inf : ''}`, r.ok);
  });
  sp.onclick = () => busy(sp, async () => {
    if (d.infra && procs.some((x) => x.daemon && !['collector', 'common', 'legacy'].includes(x.daemon))
      && !confirm(`守护都靠${d.label}的文件做决策。停掉它，正在运行的守护会停下等待。继续？`)) return;
    say(`已写${d.label}的停止文件，等它自己退出（最多 15 秒）…`, true);
    const r = await window.guard.stop(d.id);
    say(r.ok ? (r.already ? `${d.label}本来就没有在运行` : `${d.label}已停止（PID ${r.pids.join(', ')}）`) : r.error, r.ok);
  });
  el.append(dot, info, go, sp);
  return { el, st, go, sp, bg };
}

// the collector card's 包裹 line (wow commander msg_c45577553b67 item 2, display only): how many are low by the
// collector's bags_low_free (the snapshot's level), and who has the fewest free slots; null: no bag read yet
function bagsLine(c) {
  const bs = c && Array.isArray(c.bags) ? c.bags : [];
  if (!bs.length) return null;
  const low = bs.filter((b) => b.level === 'low');
  const min = bs.reduce((a, b) => (b.free < a.free ? b : a));
  const all = bs.map((b) => `${b.name} ${b.free}/${b.total}${b.level === 'low' ? '（快满）' : ''}`).join('\n');
  return { low: low.length > 0, text: `包裹：${low.length ? `${low.length} 人快满` : '都有空位'}（最少 ${min.name} ${min.free}/${min.total}）`,
    tip: `每人包裹空格 / 总格（采集最近一次读到的；快满按 collector/config.json 的 bags_low_free）：\n${all}` };
}

function renderCards(s) {
  const box = $('#daemons');
  for (const d of s.daemons) {
    let c = cards[d.id];
    if (!c) { c = cards[d.id] = makeCard(d); box.appendChild(c.el); }
    const mine = procs.filter((x) => x.daemon === d.id);
    const ext = mine.filter((x) => x.owner === 'external').length;
    const stale = d.running && d.heartbeatAge != null && d.heartbeatAge > 30;
    const blind = d.id === 'collector' ? readFail(s) : null;
    const state = !d.running ? (mine.length ? 'other' : d.stalePidFile ? 'dead' : 'off') : blind ? 'blind' : stale ? 'stale' : d.mode === 'dry' ? 'dry' : 'on';
    c.el.className = `mod s-${state} r-${d.id}${mine.length > 1 ? ' dup' : ''}${ext ? ' ext' : ''}`;
    const text = {
      off: '未运行', dead: '未运行 · 上次异常退出', other: `有进程 · PID ${mine.map((x) => x.pid).join(', ')}`,
      stale: `${d.heartbeatAge} 秒没有新数据`, dry: `演练中 · PID ${d.pid}`, on: `运行中 · PID ${d.pid}`,
      blind: blind ? `连续 ${blind.rounds} 轮读不到任何人 · ${blind.error}` : '',
    }[state] + (mine.length > 1 ? ` · ${mine.length} 个进程！` : '') + (ext ? ' · 外部启动' : '');
    c.st.textContent = text;
    const bl = d.id === 'collector' && d.running ? bagsLine(s.collector) : null;
    if (c.bg) {
      c.bg.textContent = bl ? bl.text : '';
      c.bg.className = 'bags' + (bl && bl.low ? ' low' : '');
      c.bg.title = bl ? bl.tip : '';
    }
    c.el.title = [`${d.label}（${d.who}）：${text}`,
      d.running ? `模式：${d.mode === 'dry' ? '演练（不操作游戏）' : '实战'}` : '',
      blind ? `第一条错误：${blind.error}` : '',
      d.heartbeatAge != null ? `心跳：${d.heartbeatAge} 秒前（${d.paths.pulse}）` : '',
      mine.length ? `进程：${mine.map((x) => `PID ${x.pid}（${OWNER[x.owner] || x.owner}）`).join('、')}` : '',
      d.stopFile ? `停止文件存在：${d.paths.stop}` : '',
      `模块：${d.paths.module}${d.scriptExists ? '' : '（找不到）'}`, `日志：${d.paths.log}`].filter(Boolean).join('\n');
    c.go.disabled = mine.length > 0 || d.running || !d.scriptExists;
    c.sp.disabled = !mine.length && !d.running;
  }
}

async function busy(btn, fn) {
  btn.disabled = true;
  try { await fn(); } finally { await refresh(); await refreshProcs(); }
}

for (const id of ['#poll-s', '#status-s']) $(id).oninput = () => $(id).classList.add('dirty');
$('#poll-apply').onclick = async () => {
  const r = await window.guard.setPoll(Number($('#poll-s').value), Number($('#status-s').value));
  if (r.ok) for (const id of ['#poll-s', '#status-s']) $(id).classList.remove('dirty');
  say(r.ok ? `已设置：每 ${r.pollS} 秒读一次 5 人的 look，每人的 status 每 ${r.statusS} 秒一次（立即生效）` : r.error, r.ok);
  refresh();
};

$('#btn-start-all').onclick = () => busy($('#btn-start-all'), async () => {
  const dry = $('#opt-dry').checked;
  say(`一键启动中：采集 → 共享信息 → 没在运行的守护${dry ? '（守护用演练模式）' : ''}…`, true);
  const r = await window.guard.startAll({ dryRun: dry });
  if (r.already) { say('采集、共享信息和五个守护都已在运行', true); return; }
  const ok = r.started.map((x) => `${label(x.id)} ${x.pid}`).join('、');
  const bad = r.failed.map((x) => `${label(x.id)}：${x.error}${x.tail ? '\n' + x.tail : ''}`).join('；');
  const ab = (r.aborted || []).length ? `\n没有启动：${r.aborted.map(label).join('、')}（前面的模块没起来）` : '';
  say(`${ok ? '已启动 ' + ok : ''}${r.skipped.length ? `（${r.skipped.map(label).join('、')} 本来就在运行）` : ''}${bad ? '\n失败：' + bad : ''}${ab}`, r.ok);
});

$('#btn-stop-all').onclick = () => busy($('#btn-stop-all'), async () => {
  say('一键停止：已写全部停止文件，等守护、共享信息和采集自己退出（最多 15 秒）…', true);
  const r = await window.guard.stopAll();
  say(r.ok ? (r.already ? '本来就没有模块在运行' : `已全部停止（PID ${r.pids.join(', ')}）`) : r.error, r.ok);
});

$('#btn-kill').onclick = () => busy($('#btn-kill'), async () => {
  // only this project's modules, the very list the dialog shows; old teamfight scripts are ended one by one in the table
  const mods = procs.filter((x) => x.daemon !== 'legacy');
  const legacyN = procs.length - mods.length;
  if (!mods.length) { say('没有本项目的模块进程可结束' + (legacyN ? `（旧版 teamfight 脚本 ${legacyN} 个，在进程表里逐个结束）` : ''), false); return; }
  if (!confirm(`强制结束本项目的全部模块进程（${mods.map((x) => `${x.label || x.daemon} PID ${x.pid}`).join('、')}）？\n正在做的动作会立刻中断。`
    + (legacyN ? `\n旧版 teamfight 脚本（${legacyN} 个）不在其中，要在进程表里逐个结束。` : ''))) return;
  const r = await window.guard.kill({ pids: mods.map((x) => x.pid) });
  const sk = r.skipped?.length ? `；PID ${r.skipped.join(', ')} 已不在或不是本项目的模块，没有结束` : '';
  say(r.ok ? `已强制结束 PID ${r.pids.join(', ') || '（无）'}${r.cleared?.length ? '，清理了 ' + r.cleared.join('、') : ''}${sk}` : `强制结束失败：${r.error || JSON.stringify(r.results)}`, r.ok);
});

// ---------------------------------------------------------------- processes: one-line summary, table on demand
let procs = [];
const OWNER = { child: '本应用子进程（关闭应用时自动结束）', detached: '本应用启动、独立运行（--detach-children：关闭应用不会结束它）',
  other_app: '另一个应用窗口的子进程', external: '外部启动（关闭应用不会结束它）' };

function td(text, cls) { const e = document.createElement('td'); e.textContent = text; if (cls) e.className = cls; return e; }

// the summary line and its warnings (old guards running, one module twice, processes this app did not start)
function procSummary(list) {
  const mods = list.filter((x) => x.daemon !== 'legacy');
  const legacy = list.filter((x) => x.daemon === 'legacy');
  const own = (o) => mods.filter((x) => x.owner === o).length;
  const parts = [['本应用', own('child')], ['独立运行', own('detached')], ['其他窗口', own('other_app')], ['外部', own('external')],
    ['旧版', legacy.length]].filter(([, n]) => n);
  const text = list.length ? `${list.length} 个在运行（${parts.map(([k, n]) => `${k} ${n}`).join(' · ')}）` : '没有模块在运行';
  const per = mods.reduce((m, x) => ((m[x.daemon] = (m[x.daemon] || 0) + 1), m), {});
  const dup = Object.entries(per).filter(([, n]) => n > 1).map(([id, n]) => `${label(id)} ${n} 个`);
  const ext = mods.filter((x) => x.owner !== 'child' && x.owner !== 'detached').length;
  const det = mods.filter((x) => x.owner === 'detached').length;
  const warn = [
    legacy.length ? `⚠ ${legacy.length} 个旧版 teamfight 脚本在运行：新模块不会启动，先结束它们（强制结束全部不含它们，在表里逐个结束）` : '',
    dup.length ? `⚠ 同一个模块有多个进程（${dup.join('、')}），会互相抢操作` : '',
    ext ? `${ext} 个不是本应用启动的，关闭本应用不会结束它们` : '',
    det ? `${det} 个独立运行（--detach-children）：关闭本应用不会结束它们，要停请点一键停止` : '',
  ].filter(Boolean);
  const tip = [...warn, legacy.length ? `旧版：${legacy.map((x) => `${x.script || x.label} PID ${x.pid}`).join('、')}` : ''].filter(Boolean).join('\n');
  return { text, warn, tip, bad: !!(legacy.length || dup.length) };
}

async function refreshProcs() { renderProcs(await window.guard.processes()); }

function renderProcs(list) {
  procs = list;
  const body = $('#proc-rows');
  body.replaceChildren();
  for (const x of procs) {
    const tr = document.createElement('tr');
    if (x.daemon === 'legacy') tr.className = 'legacy';
    tr.append(td(x.label || x.daemon), td(String(x.pid)), td(x.mode === 'dry' ? '演练' : '实战'),
      td(x.created ? new Date(x.created).toLocaleString('zh-CN', { hour12: false }) : '?'),
      td(OWNER[x.owner] || x.owner, 'own-' + x.owner));
    const c = td(x.cmd, 'cmd'); c.title = x.cmd; tr.append(c);
    const k = document.createElement('td');
    const b = document.createElement('button'); b.className = 'btn small danger'; b.textContent = '结束';
    b.onclick = async () => {
      if (!confirm(`强制结束 PID ${x.pid}（${x.label}）？`)) return;
      const r = await window.guard.kill(x.pid);
      say(r.ok ? `已结束 PID ${x.pid}${r.cleared?.length ? '，清理了 ' + r.cleared.join('、') : ''}` : `结束失败：${r.error || JSON.stringify(r.results)}`, r.ok);
      refresh();
    };
    k.append(b); tr.append(k); body.append(tr);
  }
  if (!procs.length) {
    const tr = document.createElement('tr'); tr.className = 'none';
    const c = td('没有模块在运行'); c.colSpan = 7; tr.append(c); body.append(tr);
  }
  const sum = procSummary(procs);
  $('#proc-summary').textContent = sum.text;
  $('#proc-warn').textContent = sum.warn.join('；');
  $('#proc-warn').title = sum.tip;
  $('#procs').classList.toggle('warn', sum.bad);
  const mods = procs.filter((x) => x.daemon !== 'legacy');
  $('#btn-kill').disabled = !mods.length;
  $('#btn-stop-all').disabled = !mods.length;
  $('#btn-start-all').disabled = lastStatus ? lastStatus.daemons.every((d) => d.running || procs.some((x) => x.daemon === d.id)) : false;
  if (lastStatus) renderCards(lastStatus);
}
function toggleProcs() {
  const closed = $('#procs').classList.toggle('closed');
  $('#proc-caret').textContent = closed ? '▸' : '▾';
  $('#proc-hint').textContent = closed ? '展开' : '收起';
}
$('#proc-toggle').onclick = toggleProcs;
$('#proc-toggle').onkeydown = (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); toggleProcs(); } };
window.guard.onProcChanged(() => refreshProcs());

// ---- the 会话 panel (commander msg_047cc16917c9): the Orca sessions registered in the collector, read only (register /
// unregister with python3 -m collector.orca); every 10 s. The collector down: 读取失败 and why, never an empty table
const ORCA_REFRESH_MS = 10000;
const clock = (sec) => (Number.isFinite(sec) && sec > 0 ? new Date(sec * 1000).toLocaleString('zh-CN', { hour12: false }) : '');
function sessionRow(x, nowS) {
  const st = x.send || {};
  const last = st.last;
  const until = Number(st.until) > nowS ? clock(Number(st.until)) : '';
  return {
    handle: shortHandle(x.handle), full: String(x.handle ?? '?'), role: x.role || '?', events: (x.events || []).join('、') || '?',
    registered: clock(Number(x.registered_t)) || '?',
    last: last ? `${clock(Number(last.t))} ${last.ok ? '成功' : '失败：' + (last.error || '?')}` : '还没发过', lastOk: last ? !!last.ok : null,
    until: until ? `${until}（连续失败 ${st.fails ?? '?'} 次）` : '', dropped: String(st.dropped || 0),
  };
}
// 发送模拟消息 (commander msg_4aadfe710fe6): a button a session and one for every subscriber; a small form (subject,
// text, event); main.js posts it to the collector, which puts 【采集自动通知·模拟】 first (shown, not editable) and
// answers when sent. The result stays next to the button (kept across the 10 s refresh)
const SIM_SUBJECT = '模拟消息测试';
const simText = (d = new Date()) => `【模拟】这是一条模拟消息，用于验证发送链路。时间 ${d.toISOString().slice(0, 19).replace('T', ' ')}Z。不需要处理。`;
const simResults = {}; // handle or '*' -> {ok, text}
let simTarget; // the form's target: a handle, null = every subscriber, undefined = closed
let lastSessions = null;
function simResultText(x) {
  return x.ok ? `已发送 ${x.message_id || '(没有 message id)'}（${clock(Number(x.t)) || '?'}）` : `失败：${x.error || '?'}`;
}
function openSim(handle) {
  simTarget = handle;
  $('#orca-form-to').textContent = handle ? `发给 ${handle}（不管它订阅了哪些事件）` : '发给订阅了所选事件的全部会话（每个会话 10 秒内只能发一条）';
  $('#orca-form-event').value = 'idle';
  $('#orca-form-subject').value = SIM_SUBJECT;
  $('#orca-form-text').value = simText();
  $('#orca-form-send').disabled = false;
  $('#orca-form').classList.remove('hidden');
  if ($('#orca').classList.contains('closed')) toggleSessions();
}
function closeSim() { simTarget = undefined; $('#orca-form').classList.add('hidden'); }
async function sendSim() {
  if (simTarget === undefined) return null;
  const target = simTarget;
  const key = target || '*';
  const a = { event: $('#orca-form-event').value, subject: $('#orca-form-subject').value, text: $('#orca-form-text').value, handle: target };
  $('#orca-form-send').disabled = true;
  simResults[key] = { ok: null, text: '发送中…' };
  if (lastSessions) renderSessions(lastSessions);
  let r;
  try { r = window.guard.orcaSimulate ? await window.guard.orcaSimulate(a) : { ok: false, error: '这个窗口的程序太旧，重启控制台后才有' }; }
  catch (e) { r = { ok: false, error: String(e && e.message || e) }; }
  if (!r || !r.ok) simResults[key] = { ok: false, text: `失败：${(r && r.error) || '?'}` };
  else {
    for (const x of r.results) simResults[x.handle] = { ok: !!x.ok, text: simResultText(x) };
    if (!target) {
      const good = r.results.filter((x) => x.ok).length;
      simResults['*'] = { ok: good === r.results.length, text: `${a.event}：${good}/${r.results.length} 个发送成功` };
    }
  }
  const top = simResults['*'];
  $('#orca-sim-all-result').textContent = top ? top.text : '';
  $('#orca-sim-all-result').className = 'sim-result' + (top && top.ok === true ? ' good' : top && top.ok === false ? ' bad' : '');
  if (simTarget === target) closeSim();   // review-batch2 item 6: a form opened for another row meanwhile stays
  if (lastSessions) renderSessions(lastSessions);
  return r;
}
function renderSessions(r, nowS = Date.now() / 1000) {
  lastSessions = r;
  const body = $('#orca-rows');
  body.replaceChildren();
  const bad = !r || !r.ok;
  if (bad) {
    const tr = document.createElement('tr'); tr.className = 'none';
    const c = td(`读取失败：${(r && r.error) || '?'}`, 'bad'); c.colSpan = 8; tr.append(c); body.append(tr);
    $('#orca-summary').textContent = '读取失败';
    $('#orca-warn').textContent = (r && r.error) || '';
    $('#orca').classList.add('warn');
    return null;
  }
  const rows = r.sessions.map((x) => sessionRow(x, nowS));
  for (const x of rows) {
    const tr = document.createElement('tr');
    const h = td(x.handle, 'handle'); h.title = x.full;
    tr.append(h, td(x.role), td(x.events), td(x.registered), td(x.last, x.lastOk === false ? 'bad' : x.lastOk ? 'good' : ''),
      td(x.until, x.until ? 'bad' : ''), td(x.dropped, x.dropped !== '0' ? 'bad' : ''));
    const k = document.createElement('td');
    const b = document.createElement('button'); b.className = 'btn small'; b.textContent = '发送模拟消息';
    b.title = `给 ${x.full} 发一条模拟消息（先填表）`;
    b.onclick = () => openSim(x.full);
    const res = simResults[x.full];
    const sp = document.createElement('span'); sp.className = 'sim-result' + (res && res.ok === true ? ' good' : res && res.ok === false ? ' bad' : '');
    sp.textContent = res ? ` ${res.text}` : '';
    k.append(b, sp); tr.append(k);
    body.append(tr);
  }
  if (!rows.length) {
    const tr = document.createElement('tr'); tr.className = 'none';
    const c = td('没有注册的会话（python3 -m collector.orca register <handle> <role>）'); c.colSpan = 8; tr.append(c); body.append(tr);
  }
  const backoff = rows.filter((x) => x.until).length;
  $('#orca-summary').textContent = rows.length ? `${rows.length} 个会话` : '没有会话';
  $('#orca-warn').textContent = backoff ? `${backoff} 个在退避中` : '';
  $('#orca').classList.toggle('warn', !!backoff);
  return rows;
}
async function refreshSessions() {
  let r;
  try { r = window.guard.orcaSessions ? await window.guard.orcaSessions() : { ok: false, error: '这个窗口的程序太旧，重启控制台后才有' }; }
  catch (e) { r = { ok: false, error: String(e && e.message || e) }; }
  return renderSessions(r);
}
function toggleSessions() {
  const closed = $('#orca').classList.toggle('closed');
  $('#orca-caret').textContent = closed ? '▸' : '▾';
  $('#orca-hint').textContent = closed ? '展开' : '收起';
  if (!closed) refreshSessions();
}
$('#orca-toggle').onclick = toggleSessions;
$('#orca-sim-all').onclick = (e) => { if (e && e.stopPropagation) e.stopPropagation(); openSim(null); };
$('#orca-form-send').onclick = () => sendSim();
$('#orca-form-cancel').onclick = () => closeSim();
$('#orca-toggle').onkeydown = (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); toggleSessions(); } };
$('#btn-settings').onclick = () => $('#settings').classList.toggle('hidden');
$('#btn-longmove').onclick = async () => {
  say('打开长途移动…', true);
  const r = window.guard.openLongmove ? await window.guard.openLongmove() : { ok: false, error: '这个窗口的程序太旧，重启控制台后才有' };
  say(r && r.ok ? '' : (r && r.error) || '打不开长途移动', !!(r && r.ok));
};
$('#btn-sightings').onclick = async () => {
  const r = window.guard.openSightings ? await window.guard.openSightings() : { ok: false, error: '这个窗口的程序太旧，重启控制台后才有' };
  if (!r || !r.ok) say((r && r.error) || '打不开视野缓存', false);
};
$('#cfg-save').onclick = async () => {
  const r = await window.guard.saveConfig({ projectDir: $('#cfg-dir').value, python: $('#cfg-py').value });
  say(r.ok ? '已保存，日志已重新加载' : r.error, r.ok);
  refresh();
};

// ---------------------------------------------------------------- filters, search, clearing
let qTimer = null;
$('#all-q').oninput = () => {
  clearTimeout(qTimer);
  qTimer = setTimeout(() => { query = $('#all-q').value.trim().toLowerCase(); rerender(P.all); counts(); }, 150);
};
$('#all-q').onkeydown = (e) => { if (e.key === 'Escape') { $('#all-q').value = ''; query = ''; rerender(P.all); counts(); } };
$('#all-fold').checked = fold;
$('#all-fold').onchange = () => { fold = $('#all-fold').checked; store.set('ui-fold', fold); rerender(P.all); rerender(P.key); counts(); };
$('#key-who').onchange = () => { rerender(P.key); counts(); };
document.addEventListener('keydown', (e) => {
  if ((e.ctrlKey || e.metaKey) && String(e.key).toLowerCase() === 'f') { e.preventDefault(); $('#all-q').focus(); $('#all-q').select(); }
});
// clearing is remembered (localStorage): rows older than the clear stay hidden after a reload / restart; restore undoes it
function clearPane(pane) {
  cutoff[pane] = new Date().toISOString();
  localStorage.setItem('clear-' + pane, cutoff[pane]);
  P[pane].rows.length = 0;
  rerender(P[pane]);
  counts();
  say(`已清理${pane === 'key' ? '关键' : '全量'}日志（${hhmmss(cutoff[pane])} 之前的不再显示，点「恢复」可找回）`, true);
}
function restorePane(pane) {
  cutoff[pane] = '';
  localStorage.removeItem('clear-' + pane);
  window.guard.subscribe(); // re-reads the log tail; the other pane keeps its own cut-off
  say(`已恢复${pane === 'key' ? '关键' : '全量'}日志`, true);
}
$('#all-clear').onclick = () => clearPane('all');
$('#key-clear').onclick = () => clearPane('key');
$('#all-restore').onclick = () => restorePane('all');
$('#key-restore').onclick = () => restorePane('key');

window.guard.subscribe();
refresh().then(refreshProcs);
setInterval(refresh, 2000);
setInterval(refreshProcs, 4000);
refreshSessions();
setInterval(refreshSessions, ORCA_REFRESH_MS);
