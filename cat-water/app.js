{
const $ = id => document.getElementById(id);
const esc = s => String(s).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
const pad = n => String(n).padStart(2, '0');
const ymd = d => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
const hm = d => `${pad(d.getHours())}:${pad(d.getMinutes())}`;
const today = () => ymd(new Date());
const shift = (day, n) => { const [y, m, d] = day.split('-').map(Number); return ymd(new Date(y, m - 1, d + n, 12)); };
const week = day => '일월화수목금토'[new Date(day + 'T12:00').getDay()];
const r1 = n => Math.round(n * 10) / 10;
const newId = () => Date.now().toString(36) + Math.random().toString(36).slice(2, 8);
const KIND = { drink: '마신 물', bowl: '그릇에서 마신 물', food: '습식사료 수분' };
const FUR = { cheese: ['치즈', '#dd6a20'], gray: ['고등어', '#7d7f86'], black: ['검정', '#33292a'], white: ['하양', '#f0cdbd'] };
const ML_PER_KG = 50, HIGH_PER_KG = 100;

/* 데이터: cats[id] = {name, kg, goal, fur, made}
   months["<고양이>_<YYYY-MM>"] = {cat, items: {<id>: {ml, kind, day, time, memo} | null}}  (null = 지운 기록) */
const data = { cats: {}, months: {} };
const ui = { cat: null, day: null, tab: 'drink', range: 7 }; // day null = 항상 오늘
let store = null;

/* ---------- 저장소 ---------- */
const KEY = 'catwater:v1';
const readLocal = k => { try { return JSON.parse(localStorage.getItem(k)); } catch { return null; } };
const writeLocal = (k, v) => localStorage.setItem(k, JSON.stringify(v));

function localStore() {
  const load = () => { const d = readLocal(KEY); data.cats = d?.cats || {}; data.months = d?.months || {}; };
  const commit = change => {
    load(); // 다른 탭에서 저장한 내용 위에 더한다
    change();
    try { writeLocal(KEY, data); } catch (e) { load(); render(); throw e; }
    render();
  };
  load();
  addEventListener('storage', e => { if (e.key === KEY) { load(); render(); } });
  return {
    async putCat(id, v) { commit(() => { data.cats[id] = v; }); },
    async dropCat(id) { commit(() => { delete data.cats[id]; for (const k in data.months) if (data.months[k].cat === id) delete data.months[k]; }); },
    async putItem(cat, month, id, v) { commit(() => { (data.months[`${cat}_${month}`] ||= { cat, items: {} }).items[id] = v; }); },
  };
}

function dbStore(db, onReady, onFail) {
  const got = {};
  let timer = setTimeout(() => onFail('아직 기록을 불러오지 못했어요. 인터넷 연결을 확인해 주세요.'), 10000);
  for (const name of ['cats', 'months']) db.collection(name).onSnapshot(s => {
    data[name] = Object.fromEntries(s.docs.map(d => [d.id, d.data()]));
    if (!s.metadata.fromCache) got[name] = true;
    if (got.cats && got.months) { clearTimeout(timer); onReady(); }
    render();
  }, () => { clearTimeout(timer); onFail('기록에 연결할 수 없어요. 페이지를 다시 열어 주세요.'); });
  // 같은 문서는 한 번에 하나씩만 쓴다
  const tail = {};
  const queue = (path, job) => { const p = (tail[path] || Promise.resolve()).catch(() => {}).then(job); tail[path] = p; return p; };
  return {
    putCat: (id, v) => queue('cats/' + id, () => db.doc('cats/' + id).set(v)),
    async dropCat(id) {
      for (const k of Object.keys(data.months).filter(k => data.months[k].cat === id)) await queue('months/' + k, () => db.doc('months/' + k).delete());
      await queue('cats/' + id, () => db.doc('cats/' + id).delete());
    },
    putItem(cat, month, id, v) {
      const path = `months/${cat}_${month}`, ref = db.doc(path);
      return queue(path, async () => {
        const snap = await ref.get();
        // update는 합치기라서 가족이 동시에 적은 다른 기록을 지우지 않는다
        if (snap.exists) await ref.update({ items: { [id]: v } });
        else await ref.set({ cat, items: { [id]: v } });
      });
    },
  };
}

/* ---------- 계산 ---------- */
const cat = () => data.cats[ui.cat];
const day = () => ui.day || today();
const goalOf = c => c.goal || Math.round(c.kg * ML_PER_KG);
const itemsOf = id => Object.values(data.months).filter(m => m.cat === id)
  .flatMap(m => Object.entries(m.items || {}).filter(([, v]) => v).map(([i, v]) => ({ id: i, ...v })));
const total = list => r1(list.reduce((s, i) => s + i.ml, 0));
const catIds = () => Object.keys(data.cats).sort((a, b) => (data.cats[a].made || 0) - (data.cats[b].made || 0));

/* ---------- 화면 ---------- */
let ready = false;
function render() {
  const ids = catIds();
  if (!data.cats[ui.cat]) ui.cat = ids[0] || null;
  const c = cat(), d = day(), t = today();
  $('cats').innerHTML = ids.map(i => `<button data-c="${esc(i)}" aria-pressed="${i === ui.cat}">${esc(data.cats[i].name)}</button>`).join('')
    + (c ? '<button id="edit">정보 수정</button>' : '') + (ready ? '<button id="add">고양이 추가</button>' : '');
  $('rec').hidden = $('lower').hidden = !c || !ready;
  $('setup').hidden = !!c && ready;
  if (ready && !c) {
    $('setuph').textContent = '어떤 고양이와 함께 사나요?';
    $('setupp').textContent = '이름과 체중을 알려주면 하루 목표를 계산해 드려요.';
    $('first').hidden = false;
  }
  $('daytext').innerHTML = `${d === t ? '오늘 ' : d === shift(t, -1) ? '어제 ' : ''}(${week(d)})<br>${d}`;
  $('daypick').value = d; $('daypick').max = t;
  $('next').disabled = d >= t; $('today').hidden = d === t;

  const all = c ? itemsOf(ui.cat) : [], byDay = {};
  for (const i of all) (byDay[i.day] ||= []).push(i);
  const list = (byDay[d] || []).sort((a, b) => b.time.localeCompare(a.time)), sum = total(list);
  const goal = c ? goalOf(c) : 0, pct = goal ? Math.min(1, sum / goal) : 0;
  $('sum').textContent = sum;
  $('left').textContent = !c ? '' : sum >= goal ? `목표 ${goal}ml를 채웠어요` : `목표 ${goal}ml까지 ${r1(goal - sum)}ml 남았어요`;
  $('fill').style.transform = `translateY(${sum ? 296 - pct * 292 : 320}px)`;
  $('catt').textContent = c ? `${c.name}: 목표의 ${Math.round(goal ? sum / goal * 100 : 0)}%` : '물이 차오르는 고양이';
  document.documentElement.style.setProperty('--fur', (FUR[c?.fur] || FUR.cheese)[1]);
  const high = c && sum >= c.kg * HIGH_PER_KG;
  $('warn').hidden = !high;
  if (high) $('warn').textContent = `이날 총량이 체중 1kg당 ${Math.round(sum / c.kg)}ml예요. 잘못 적은 기록이 없는데 이런 날이 이어지면 동물병원에 상담해 주세요.`;
  if (!c) return;

  $('logh').textContent = d === t ? '오늘 기록' : `${d} 기록`;
  $('logs').innerHTML = list.map(i => `<li><time>${esc(i.time)}</time><div><b>${esc(i.ml)}ml</b> ${esc(KIND[i.kind] || '')}${i.memo ? `<br><span class="hint">${esc(i.memo)}</span>` : ''}</div><button data-e="${esc(i.id)}">수정</button><button data-d="${esc(i.id)}">삭제</button></li>`).join('')
    || '<li class="empty">아직 기록이 없어요. 위에서 마신 양을 눌러 보세요.</li>';
  tabs(); chart(byDay, goal, d, t);
}

function tabs() {
  for (const b of $('tabs').children) b.setAttribute('aria-pressed', b.dataset.t === ui.tab);
  for (const p of document.querySelectorAll('[data-p]')) p.hidden = p.dataset.p !== ui.tab;
  hint();
}

// 지금 입력한 값으로 계산되는 기록. 아직 부족하면 {msg}
function draft() {
  const v = id => $(id).value === '' ? NaN : +$(id).value;
  if (ui.tab === 'drink') return v('ml') > 0 ? { ml: r1(v('ml')) } : { msg: '숫자 버튼은 누르면 바로 기록돼요.' };
  if (ui.tab === 'bowl') {
    const a = v('b0'), b = v('b1');
    if (isNaN(a) || isNaN(b)) return { msg: '저울로 잰 물 1g은 1ml예요. 그릇 무게는 빼고 적어 주세요.' };
    if (b >= a) return { msg: '남은 양이 처음 양보다 적어야 해요.' };
    return { ml: r1(a - b), memo: `${a}ml에서 ${b}ml 남음` };
  }
  const g = v('g'), w = v('wet');
  if (!(g > 0) || !(w > 0 && w <= 100)) return { msg: '수분 함량은 사료 포장의 성분표에 있어요.' };
  return { ml: r1(g * w / 100), memo: `사료 ${g}g, 수분 ${w}%` };
}
function hint() {
  const x = draft();
  $('hint').textContent = x.msg || (ui.tab === 'drink' ? '' : `${x.ml}ml로 기록돼요.`);
}

function chart(byDay, goal, d, t) {
  const n = ui.range, days = Array.from({ length: n }, (_, i) => shift(t, i - n + 1));
  const rows = days.map(k => ({ k, on: !!byDay[k], ml: total(byDay[k] || []), food: total((byDay[k] || []).filter(i => i.kind === 'food')) }));
  const on = rows.filter(r => r.on), top = Math.max(goal * 1.15, ...rows.map(r => r.ml)), best = rows.reduce((a, b) => b.ml > a.ml ? b : a);
  for (const b of $('range').children) b.setAttribute('aria-pressed', +b.dataset.r === n);
  $('stat').innerHTML = on.length ? `<span>기록한 날 평균 <b>${r1(on.reduce((s, r) => s + r.ml, 0) / on.length)}ml</b></span><span>목표 달성 <b>${on.filter(r => r.ml >= goal).length}일</b> / 기록 ${on.length}일</span>` : '<span>이 기간에는 기록이 없어요.</span>';
  const say = r => `${r.k} (${week(r.k)}) ${r.on ? `${r.ml}ml, 마신 물 ${r1(r.ml - r.food)}ml, 사료 수분 ${r.food}ml` : '기록 없음'}`;
  $('chart').innerHTML = `<div class="goal" style="bottom:${goal / top * 100}%"><span>목표 ${goal}ml</span></div>`
    + rows.map(r => `<button data-day="${r.k}" aria-pressed="${r.k === d}" aria-label="${say(r)}"><i style="height:${r.ml / top * 100}%"></i>${r === best && r.ml ? `<em style="bottom:${r.ml / top * 100}%">${r.ml}</em>` : ''}</button>`).join('');
  $('xs').className = n > 7 ? 'x m' : 'x';
  $('xs').innerHTML = days.map((k, i) => `<span>${n > 7 ? ((n - 1 - i) % 7 === 3 ? k.slice(5) : '') : `${week(k)}<br>${+k.slice(8)}일`}</span>`).join('');
  $('tip').textContent = '막대를 누르면 그날 기록을 볼 수 있어요.';
  for (const b of $('chart').querySelectorAll('button')) b.onpointerenter = b.onfocus = () => { $('tip').textContent = b.getAttribute('aria-label'); };
  $('tb').innerHTML = [...rows].reverse().filter(r => r.on).map(r => `<tr><td>${r.k}</td><td>${r1(r.ml - r.food)}</td><td>${r.food}</td><td>${r.ml}</td></tr>`).join('');
}

/* ---------- 동작 ---------- */
let undo = null, toastT;
function toast(msg, back) {
  $('tmsg').textContent = msg; undo = back || null; $('tundo').hidden = !back; $('toast').hidden = false;
  clearTimeout(toastT); toastT = setTimeout(() => { $('toast').hidden = true; }, 6000);
}
async function run(job) {
  try { await job(); return true; }
  catch (e) { console.error(e); toast('저장하지 못했어요. 기록 권한과 저장 공간을 확인해 주세요.'); return false; }
}
const put = (c, i, v) => store.putItem(c, i.day.slice(0, 7), i.id, v);
const body = ({ id, ...v }) => v;

async function add(x, kind) {
  const c = ui.cat, i = { id: newId(), ml: x.ml, kind, day: day(), time: $('at').value || hm(new Date()), memo: x.memo || '' };
  if (!await run(() => put(c, i, body(i)))) return false;
  toast(`${i.ml}ml 기록했어요`, () => put(c, i, null));
  $('at').value = '';
  return true;
}
$('quick').innerHTML = [10, 20, 30, 50].map(n => `<button type="button" data-q="${n}">${n}ml</button>`).join('');
$('quick').onclick = e => { const q = e.target.closest('[data-q]')?.dataset.q; if (q) add({ ml: +q }, 'drink'); };
let busy = false;
$('form').onsubmit = async e => {
  e.preventDefault();
  const x = draft(), tab = ui.tab;
  if (x.msg) { $('hint').textContent = tab === 'drink' ? '마신 양을 적어 주세요.' : x.msg; return; }
  if (busy) return;
  busy = true;
  if (await add(x, tab)) for (const id of { drink: ['ml'], bowl: ['b1'], food: ['g'] }[tab]) $(id).value = '';
  busy = false; remember(); hint();
};
$('form').oninput = hint;
$('form').noValidate = true;
$('tabs').onclick = e => { const t = e.target.dataset.t; if (t) { ui.tab = t; remember(); tabs(); } };
$('range').onclick = e => { if (e.target.dataset.r) { ui.range = +e.target.dataset.r; remember(); render(); } };
const go = d => { ui.day = d >= today() ? null : d; render(); };
$('prev').onclick = () => go(shift(day(), -1));
$('next').onclick = () => go(shift(day(), 1));
$('today').onclick = () => go(today());
$('daypick').onchange = e => { if (e.target.value) go(e.target.value); };
$('daypick').onclick = e => { try { e.target.showPicker(); } catch { /* 화살표로 이동 가능 */ } };
$('chart').onclick = e => {
  const d = e.target.closest('[data-day]')?.dataset.day;
  if (d) { go(d); const b = $('chart').querySelector(`[data-day="${d}"]`); b.focus({ preventScroll: true }); $('tip').textContent = b.getAttribute('aria-label'); }
};
$('tundo').onclick = () => { const u = undo; $('toast').hidden = true; if (u) run(u); };

let editing = null;
$('logs').onclick = e => {
  const id = e.target.dataset.e || e.target.dataset.d, c = ui.cat, i = id && itemsOf(c).find(x => x.id === id);
  if (!i) return;
  if (e.target.dataset.d) return run(() => put(c, i, null)).then(ok => ok && toast(`${i.ml}ml 기록을 지웠어요`, () => put(c, i, body(i))));
  editing = { c, i };
  $('eml').value = i.ml; $('eday').value = i.day; $('eday').max = today(); $('etime').value = i.time;
  $('dlog').showModal();
};
$('flog').onsubmit = async e => {
  e.preventDefault();
  const { c, i } = editing, ml = r1(+$('eml').value), n = { ...i, ml, day: $('eday').value, time: $('etime').value, memo: ml === i.ml ? i.memo : '' };
  const ok = await run(async () => {
    await put(c, n, body(n)); // 새 달에 먼저 적고 옛 달에서 지워야 중간에 끊겨도 기록이 남는다
    if (n.day.slice(0, 7) !== i.day.slice(0, 7)) await put(c, i, null);
  });
  if (ok) { $('dlog').close(); toast('고쳤어요'); }
};

$('furs').innerHTML = Object.entries(FUR).map(([k, [n, c]]) => `<label><input type="radio" name="fur" value="${k}" id="fur-${k}" style="--c:${c}">${n}</label>`).join('');
let catId = null, sure = false;
function openCat(id) {
  catId = id; sure = false;
  const c = data.cats[id];
  $('dcath').textContent = c ? '고양이 정보' : '고양이 등록';
  $('cname').value = c?.name || ''; $('ckg').value = c?.kg || ''; $('cgoal').value = c?.goal || '';
  $('fur-' + (FUR[c?.fur] ? c.fur : 'cheese')).checked = true;
  $('cdel').hidden = !c; $('cdel').textContent = '삭제'; $('cmsg').textContent = ''; auto();
  $('dcat').showModal();
}
const auto = () => { const k = +$('ckg').value; $('cgoal').placeholder = k > 0 ? `자동: ${Math.round(k * ML_PER_KG)}` : ''; };
$('ckg').oninput = auto;
$('first').onclick = () => openCat(null);
$('cats').onclick = e => {
  const b = e.target.closest('button');
  if (!b) return;
  if (b.id === 'add') openCat(null); else if (b.id === 'edit') openCat(ui.cat);
  else { ui.cat = b.dataset.c; remember(); render(); }
};
$('fcat').onsubmit = async e => {
  e.preventDefault();
  const name = $('cname').value.trim();
  if (!name) { $('cmsg').textContent = '이름을 적어 주세요.'; return; }
  const id = catId || newId();
  const v = { name, kg: +$('ckg').value, goal: +$('cgoal').value || 0, fur: document.querySelector('[name=fur]:checked').value, made: data.cats[id]?.made || Date.now() };
  catId = id; // 두 번 눌러도 한 마리만 생기게
  if (await run(() => store.putCat(id, v))) { ui.cat = id; remember(); render(); $('dcat').close(); }
  else $('cmsg').textContent = '저장하지 못했어요.';
};
$('cdel').onclick = async () => {
  if (!sure) { sure = true; $('cdel').textContent = '정말 삭제'; $('cmsg').textContent = '이 고양이의 기록이 모두 지워지고 되돌릴 수 없어요.'; return; }
  if (await run(() => store.dropCat(catId))) { $('dcat').close(); toast('삭제했어요'); }
};
for (const b of document.querySelectorAll('[data-x]')) b.onclick = () => b.closest('dialog').close();

$('copy').onclick = async () => {
  const rows = catIds().flatMap(c => itemsOf(c).map(i => [i.day, i.time, data.cats[c].name.replace(/^[=+\-@]/, "'$&"), KIND[i.kind] || '', i.ml]))
    .sort((a, b) => (a[0] + a[1]).localeCompare(b[0] + b[1]));
  const text = [['날짜', '시각', '고양이', '구분', 'ml'], ...rows].map(r => r.join('\t')).join('\n');
  try { await navigator.clipboard.writeText(text); toast(`기록 ${rows.length}건을 복사했어요`); }
  catch { toast('복사하지 못했어요. 브라우저에서 복사를 허용해 주세요.'); }
};

/* ---------- 이 기기에서만 기억하는 편의 설정 ---------- */
const PREF = 'catwater:ui';
function remember() {
  try { writeLocal(PREF, { cat: ui.cat, tab: ui.tab, range: ui.range, b0: $('b0').value, wet: $('wet').value }); } catch { /* 없어도 동작 */ }
}
const pref = readLocal(PREF) || {};
if (pref.cat) ui.cat = pref.cat;
if (KIND[pref.tab]) ui.tab = pref.tab;
if (pref.range === 30) ui.range = 30;
if (pref.b0) $('b0').value = pref.b0;
if (pref.wet) $('wet').value = pref.wet;

/* ---------- 시작 ---------- */
const hot = window.claude?.hot;
const FIELDS = ['ml', 'b0', 'b1', 'g', 'wet', 'at', 'cname', 'ckg', 'cgoal', 'eml', 'eday', 'etime'];
hot?.snapshot?.(() => ({ ui: { ...ui }, f: FIELDS.map(i => [i, $(i).value]), fur: document.querySelector('[name=fur]:checked')?.value,
  dlg: $('dcat').open ? 'dcat' : $('dlog').open ? 'dlog' : null, catId, editing }));
hot?.ready?.(s => {
  if (!s?.ui) return;
  Object.assign(ui, s.ui);
  if (s.dlg === 'dcat') openCat(s.catId);
  if (s.dlg === 'dlog') { editing = s.editing; $('dlog').showModal(); }
  for (const [i, v] of s.f) $(i).value = v;
  if (FUR[s.fur]) $('fur-' + s.fur).checked = true;
  render();
});

function useLocal(note) { store = localStore(); ready = true; $('where').textContent = note; render(); }
render();
if (window.claude?.use) {
  window.claude.use('db').then(db => {
    if (!db) return useLocal('지금은 온라인 저장소를 쓸 수 없어 이 기기의 브라우저에만 저장돼요.');
    $('where').textContent = '기록은 온라인에 저장되어 다른 기기에서도 이어서 쓸 수 있어요.';
    store = dbStore(db, () => { ready = true; }, msg => {
      if (ready) return toast(msg);
      $('setuph').textContent = '연결을 기다리는 중'; $('setupp').textContent = msg;
    });
  });
} else useLocal('기록은 이 기기의 브라우저에만 저장돼요. 방문 기록을 지우면 함께 사라질 수 있으니 가끔 복사해 두세요.');

// 자정이 지나면 오늘로 넘어간다
let seen = today();
const tick = () => { if (seen !== today()) { seen = today(); render(); } };
setInterval(tick, 30000);
document.addEventListener('visibilitychange', tick);
}
