'use strict';
const $ = (s) => document.querySelector(s);
const PHASE = { idle: '空闲', moving: '移动中', arrived: '已到达', stopped: '已停止' };
const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

function say(text, bad) {
  const m = $('#msg');
  m.hidden = !text;
  m.className = 'box' + (bad ? ' err' : '');
  m.textContent = text || '';
}

async function post(path, body) {
  try {
    const r = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) });
    return await r.json();
  } catch (e) {
    return { ok: false, error: `连不上长途移动服务：${e.message || e}` };
  }
}

function segRows(segs, cur) {
  $('#segs').innerHTML = (segs || []).map((s) => `<tr class="${cur === s.n ? 'cur' : ''}"><td>${s.n}</td><td>${esc(s.kind_zh || s.kind)}</td>`
    + `<td>${esc(s.from)}</td><td>${esc(s.to)}</td><td>${s.yd ?? ''}</td><td>${s.seconds ?? ''}</td><td>${esc(s.check || '')}</td></tr>`).join('');
}

function planSegs(plan) {
  const zh = { walk: '步行', fly: '飞行', boat: '坐船', link: '连接', hearth: '炉石' };
  return (plan.segments || []).map((s) => ({ n: s.n, kind_zh: zh[s.kind] || s.kind, from: (s.from || {}).name, to: (s.to || {}).name,
    yd: s.yd, seconds: s.seconds, check: (s.check || {}).state }));
}

async function refresh() {
  let st;
  try { st = await (await fetch('/api/longmove')).json(); } catch (e) { $('#state').textContent = '连不上长途移动服务'; return; }
  const seg = st.segment;
  $('#state').innerHTML = `<span class="phase ${esc(st.phase)}">${esc(PHASE[st.phase] || st.phase)}</span>`
    + (st.to ? ` → ${esc(st.to)}` : '') + (st.main ? `（主力 ${esc(st.main)}）` : '')
    + (seg ? `<br>第 ${seg.n} / ${st.segments.length} 段：${esc(seg.kind_zh)} ${esc(seg.from)} → ${esc(seg.to)}${st.fly_stage ? `（${esc(st.fly_stage)}）` : ''}` : '')
    + (st.wait ? `<br>等待：${esc(st.wait)}` : '') + (st.why ? `<br>${esc(st.why)}` : '')
    + (st.swim ? `<br>游泳：${esc(st.swim)}` : '')   // W6a: 按水面 z X 游（review-breath-w6a-20261209 item 10）
    + (st.split ? '<br><span class="err">队伍分开了：有人已经在天上</span>' : '')
    + (st.strikes ? `<br>卡住次数：${st.strikes}` : '')
    + ((st.warnings || []).length ? `<br><span class="warn">${st.warnings.map(esc).join('<br>')}</span>` : '');
  if (st.phase === 'moving' || (st.segments || []).length) segRows(st.segments, seg && seg.n);
  $('#events').textContent = (st.events || []).slice().reverse().map((e) => {
    const { event, t, ...rest } = e;
    return `${new Date(t * 1000).toLocaleTimeString()} ${event} ${JSON.stringify(rest)}`;
  }).join('\n');
  $('#start').disabled = st.phase === 'moving';
  $('#stop').disabled = st.phase !== 'moving';
}

$('#plan').onclick = async () => {
  const to = $('#to').value.trim();
  if (!to) return say('先填目的地', true);
  say('规划中（会用 path_plan 验证步行段，可能要几秒）…');
  const r = await post('/api/longmove/plan', { to });
  if (!r.ok) return say(r.error || '规划失败', true);
  say(`约 ${r.total_s} 秒，${(r.segments || []).length} 段` + ((r.warnings || []).length ? '；' + r.warnings.join('；') : ''));
  segRows(planSegs(r), null);
};
$('#start').onclick = async () => {
  const to = $('#to').value.trim();
  if (!to) return say('先填目的地', true);
  say('规划并出发…');
  const r = await post('/api/longmove/start', { to });
  if (!r.ok) return say(r.error || '出发失败', true);
  say('已出发');
  refresh();
};
$('#stop').onclick = async () => {
  const r = await post('/api/longmove/stop', {});
  if (!r.ok) say(r.error || '停止失败', true);
  else say(r.phase === 'stopping' ? '正在停止（下一轮生效，主力停在原地）' : '没有在移动');
  refresh();
};
refresh();
setInterval(refresh, 1000);
