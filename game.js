(function () {
  'use strict';

  var SIZE = 4;
  var WIN_VALUE = 2048;
  var MOVE_MS = 110;
  var STORAGE_BEST = 'game2048.best';
  var STORAGE_STATE = 'game2048.state';
  var STORAGE_RECORDS = 'game2048.records';
  var STORAGE_NAME = 'game2048.name';
  var TOP_N = 10;
  var API_URL = (window.LEADERBOARD_URL || '').trim();

  var tilesEl = document.getElementById('tiles');
  var boardEl = document.getElementById('board');
  var scoreEl = document.getElementById('score');
  var bestEl = document.getElementById('best');
  var overlayEl = document.getElementById('overlay');
  var overlayTitle = document.getElementById('overlay-title');
  var overlaySub = document.getElementById('overlay-sub');
  var keepGoingBtn = document.getElementById('keep-going');
  var undoBtn = document.getElementById('undo');
  var recordForm = document.getElementById('record-form');
  var recordName = document.getElementById('record-name');
  var recordDate = document.getElementById('record-date');
  var recordSave = document.getElementById('record-save');
  var recordMsg = document.getElementById('record-msg');
  var rankingEl = document.getElementById('ranking');
  var rankList = document.getElementById('rank-list');
  var rankStatus = document.getElementById('rank-status');
  var rankSource = document.getElementById('rank-source');

  var grid;           // grid[r][c] = tile object or null
  var score = 0;
  var best = 0;
  var won = false;    // reached 2048 already
  var keepPlaying = false;
  var over = false;
  var nextId = 1;
  var history = null; // one-step undo snapshot
  var busy = false;   // true while a move animation runs
  var tileEls = {};   // id -> DOM element
  var recordDone = false; // this game's score was already saved to the ranking

  // ---------- Storage (safe in private mode) ----------
  function load(key) {
    try { return window.localStorage.getItem(key); } catch (e) { return null; }
  }
  function save(key, value) {
    try { window.localStorage.setItem(key, value); } catch (e) { /* ignore */ }
  }

  // ---------- Helpers ----------
  function emptyGrid() {
    var g = [];
    for (var r = 0; r < SIZE; r++) {
      g.push([]);
      for (var c = 0; c < SIZE; c++) g[r].push(null);
    }
    return g;
  }

  function emptyCells() {
    var cells = [];
    for (var r = 0; r < SIZE; r++)
      for (var c = 0; c < SIZE; c++)
        if (!grid[r][c]) cells.push({ r: r, c: c });
    return cells;
  }

  function addRandomTile() {
    var cells = emptyCells();
    if (!cells.length) return;
    var cell = cells[Math.floor(Math.random() * cells.length)];
    grid[cell.r][cell.c] = {
      id: nextId++,
      value: Math.random() < 0.9 ? 2 : 4,
      r: cell.r,
      c: cell.c,
      isNew: true
    };
  }

  function snapshot() {
    return {
      cells: grid.map(function (row) { return row.map(function (t) { return t ? t.value : 0; }); }),
      score: score,
      won: won,
      keepPlaying: keepPlaying
    };
  }

  function restore(snap) {
    grid = emptyGrid();
    for (var r = 0; r < SIZE; r++)
      for (var c = 0; c < SIZE; c++)
        if (snap.cells[r][c]) grid[r][c] = { id: nextId++, value: snap.cells[r][c], r: r, c: c };
    score = snap.score;
    won = !!snap.won;
    keepPlaying = !!snap.keepPlaying;
    over = false;
  }

  function saveState() {
    var s = snapshot();
    s.recordDone = recordDone;
    save(STORAGE_STATE, JSON.stringify(s));
  }

  // ---------- Game flow ----------
  function newGame() {
    grid = emptyGrid();
    score = 0;
    won = false;
    keepPlaying = false;
    over = false;
    history = null;
    recordDone = false;
    clearTiles();
    addRandomTile();
    addRandomTile();
    hideOverlay();
    render();
    saveState();
  }

  function clearTiles() {
    tilesEl.innerHTML = '';
    tileEls = {};
  }

  // direction: 0 = up, 1 = right, 2 = down, 3 = left
  var VECTORS = [{ r: -1, c: 0 }, { r: 0, c: 1 }, { r: 1, c: 0 }, { r: 0, c: -1 }];

  function move(direction) {
    if (busy || over || (won && !keepPlaying)) return;

    var vec = VECTORS[direction];
    var before = snapshot();
    var moved = false;
    var gained = 0;
    var removed = []; // tiles that slide into a merge and disappear

    // Clear per-move flags
    for (var r = 0; r < SIZE; r++)
      for (var c = 0; c < SIZE; c++)
        if (grid[r][c]) { grid[r][c].isNew = false; grid[r][c].merged = false; }

    // Traverse from the side we are moving towards
    var rows = [0, 1, 2, 3], cols = [0, 1, 2, 3];
    if (vec.r === 1) rows.reverse();
    if (vec.c === 1) cols.reverse();

    rows.forEach(function (r) {
      cols.forEach(function (c) {
        var tile = grid[r][c];
        if (!tile) return;

        // Find farthest empty position
        var pr = r, pc = c;
        var nr = r + vec.r, nc = c + vec.c;
        while (nr >= 0 && nr < SIZE && nc >= 0 && nc < SIZE && !grid[nr][nc]) {
          pr = nr; pc = nc;
          nr += vec.r; nc += vec.c;
        }

        var target = (nr >= 0 && nr < SIZE && nc >= 0 && nc < SIZE) ? grid[nr][nc] : null;

        if (target && target.value === tile.value && !target.merged) {
          // Merge: tile slides onto target, target doubles
          grid[r][c] = null;
          tile.r = nr; tile.c = nc;
          removed.push(tile);
          target.value *= 2;
          target.merged = true;
          gained += target.value;
          if (target.value === WIN_VALUE && !won) won = true;
          moved = true;
        } else if (pr !== r || pc !== c) {
          grid[r][c] = null;
          grid[pr][pc] = tile;
          tile.r = pr; tile.c = pc;
          moved = true;
        }
      });
    });

    if (!moved) return;

    history = before;
    score += gained;
    if (score > best) { best = score; save(STORAGE_BEST, String(best)); }
    addRandomTile();

    busy = true;
    render(removed);
    if (gained) showScoreAdd(gained);

    setTimeout(function () {
      removed.forEach(function (t) {
        var el = tileEls[t.id];
        if (el && el.parentNode) el.parentNode.removeChild(el);
        delete tileEls[t.id];
      });
      busy = false;
    }, MOVE_MS + 20);

    if (!movesAvailable()) over = true;
    saveState();
    checkEnd();
  }

  function movesAvailable() {
    for (var r = 0; r < SIZE; r++) {
      for (var c = 0; c < SIZE; c++) {
        var t = grid[r][c];
        if (!t) return true;
        if (c + 1 < SIZE && grid[r][c + 1] && grid[r][c + 1].value === t.value) return true;
        if (r + 1 < SIZE && grid[r + 1][c] && grid[r + 1][c].value === t.value) return true;
      }
    }
    return false;
  }

  function checkEnd() {
    if (won && !keepPlaying) {
      setTimeout(function () {
        showOverlay('🎉 2048 달성!', '점수 ' + score.toLocaleString() + '점 · 더 높은 숫자에 도전해 볼까요?', true);
      }, MOVE_MS + 250);
    } else if (over) {
      setTimeout(function () {
        showOverlay('게임 오버', '최종 점수 ' + score.toLocaleString() + '점', false);
        maybeOfferRecord();
      }, MOVE_MS + 250);
    }
  }

  function undo() {
    if (!history || busy) return;
    restore(history);
    history = null;
    clearTiles();
    hideOverlay();
    render();
    saveState();
  }

  // ---------- Rendering ----------
  function tileClass(t) {
    var cls = 'tile ' + (t.value > 2048 ? 'vbig' : 'v' + t.value);
    if (t.isNew) cls += ' new';
    if (t.merged) cls += ' merged';
    return cls;
  }

  function placeTile(el, t) {
    el.style.setProperty('--x', t.c);
    el.style.setProperty('--y', t.r);
  }

  function render(removed) {
    var alive = {};

    for (var r = 0; r < SIZE; r++) {
      for (var c = 0; c < SIZE; c++) {
        var t = grid[r][c];
        if (!t) continue;
        alive[t.id] = true;
        var el = tileEls[t.id];
        if (!el) {
          el = document.createElement('div');
          var inner = document.createElement('div');
          inner.className = 'tile-inner';
          el.appendChild(inner);
          tilesEl.appendChild(el);
          tileEls[t.id] = el;
        }
        el.className = tileClass(t);
        // Restart the pop animation on repeated merges
        if (t.merged) { el.firstChild.style.animation = 'none'; void el.offsetWidth; el.firstChild.style.animation = ''; }
        el.firstChild.textContent = t.value;
        placeTile(el, t);
      }
    }

    (removed || []).forEach(function (t) {
      var el = tileEls[t.id];
      if (!el) return;
      alive[t.id] = true;
      el.className = 'tile merged-away ' + (t.value > 2048 ? 'vbig' : 'v' + t.value);
      placeTile(el, t);
    });

    Object.keys(tileEls).forEach(function (id) {
      if (!alive[id]) {
        var el = tileEls[id];
        if (el.parentNode) el.parentNode.removeChild(el);
        delete tileEls[id];
      }
    });

    scoreEl.textContent = score.toLocaleString();
    bestEl.textContent = best.toLocaleString();
    undoBtn.disabled = !history;
  }

  function showScoreAdd(n) {
    var add = document.createElement('span');
    add.className = 'score-add';
    add.textContent = '+' + n;
    scoreEl.parentNode.appendChild(add);
    setTimeout(function () { if (add.parentNode) add.parentNode.removeChild(add); }, 700);
  }

  function showOverlay(title, sub, canContinue) {
    overlayTitle.textContent = title;
    overlaySub.textContent = sub;
    keepGoingBtn.hidden = !canContinue;
    overlayEl.hidden = false;
  }

  function hideOverlay() {
    overlayEl.hidden = true;
    recordForm.hidden = true;
  }

  // ---------- Ranking (Google Sheet or this device) ----------
  function pad(n) { return (n < 10 ? '0' : '') + n; }
  function today() {
    var d = new Date();
    return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate());
  }

  function sortRecords(list) {
    // highest score first; equal scores keep the earlier record first
    return list
      .map(function (r, i) { return { r: r, i: i }; })
      .sort(function (a, b) { return (b.r.score - a.r.score) || (a.i - b.i); })
      .map(function (x) { return x.r; });
  }

  function cleanRecords(list) {
    if (!Array.isArray(list)) return [];
    return list.filter(function (r) {
      return r && typeof r.name === 'string' && isFinite(Number(r.score));
    }).map(function (r) {
      return { date: String(r.date || ''), name: r.name, score: Number(r.score) };
    });
  }

  function localRecords() {
    var list;
    try { list = JSON.parse(load(STORAGE_RECORDS)); } catch (e) { list = null; }
    return sortRecords(cleanRecords(list));
  }

  function withTimeout(promise, ms) {
    return new Promise(function (resolve, reject) {
      var t = setTimeout(function () { reject(new Error('timeout')); }, ms);
      promise.then(function (v) { clearTimeout(t); resolve(v); },
                   function (e) { clearTimeout(t); reject(e); });
    });
  }

  function parseResponse(res) {
    if (!res.ok) throw new Error('HTTP ' + res.status);
    return res.json().then(function (data) {
      if (!data || data.ok !== true) throw new Error((data && data.error) || 'server error');
      return sortRecords(cleanRecords(data.records)).slice(0, TOP_N);
    });
  }

  var cachedRecords = null;

  function fetchRecords() {
    if (!API_URL) {
      cachedRecords = localRecords().slice(0, TOP_N);
      return Promise.resolve(cachedRecords);
    }
    var url = API_URL + (API_URL.indexOf('?') < 0 ? '?' : '&') + 'limit=' + TOP_N + '&t=' + Date.now();
    return withTimeout(fetch(url, { method: 'GET', cache: 'no-store' }), 12000)
      .then(parseResponse)
      .then(function (list) { cachedRecords = list; return list; });
  }

  function submitRecord(name, value) {
    var rec = { date: today(), name: name, score: value };
    if (!API_URL) {
      var all = localRecords();
      all.push(rec);
      all = sortRecords(all).slice(0, 100);
      save(STORAGE_RECORDS, JSON.stringify(all));
      cachedRecords = all.slice(0, TOP_N);
      return Promise.resolve({ records: cachedRecords, entry: rec });
    }
    // text/plain keeps this a "simple" request that Google Apps Script accepts
    return withTimeout(fetch(API_URL, {
      method: 'POST',
      headers: { 'Content-Type': 'text/plain;charset=utf-8' },
      body: JSON.stringify({ name: name, score: value })
    }), 15000)
      .then(function (res) {
        if (!res.ok) throw new Error('HTTP ' + res.status);
        return res.json().then(function (data) {
          if (!data || data.ok !== true) throw new Error((data && data.error) || 'server error');
          var list = sortRecords(cleanRecords(data.records)).slice(0, TOP_N);
          cachedRecords = list;
          var entry = data.entry ? { date: String(data.entry.date), name: String(data.entry.name), score: Number(data.entry.score) } : rec;
          return { records: list, entry: entry };
        });
      });
  }

  function qualifies(list, value) {
    if (value <= 0) return false;
    if (!list) return true; // couldn't load the ranking: still let the player save
    if (list.length < TOP_N) return true;
    return value > list[list.length - 1].score;
  }

  function maybeOfferRecord() {
    if (recordDone || score <= 0) return;
    var value = score;
    fetchRecords().then(null, function () { return null; }).then(function (list) {
      if (!over || score !== value || recordDone) return; // game changed meanwhile
      if (!qualifies(list, value)) return;
      recordDate.textContent = today();
      recordName.value = load(STORAGE_NAME) || '';
      recordMsg.textContent = '';
      recordMsg.className = 'record-msg';
      recordSave.disabled = false;
      recordForm.hidden = false;
    });
  }

  recordForm.addEventListener('submit', function (e) {
    e.preventDefault();
    var name = recordName.value.replace(/\s+/g, ' ').trim().slice(0, 12);
    if (!name) {
      recordMsg.textContent = '이름을 입력해 주세요';
      recordMsg.className = 'record-msg error';
      return;
    }
    recordSave.disabled = true;
    recordMsg.textContent = '저장 중…';
    recordMsg.className = 'record-msg';
    recordName.blur();
    var value = score;
    submitRecord(name, value).then(function (result) {
      recordDone = true;
      save(STORAGE_NAME, name);
      saveState();
      recordForm.hidden = true;
      openRanking(result.records, result.entry);
    }, function () {
      recordSave.disabled = false;
      recordMsg.textContent = '저장 실패 · 인터넷 연결을 확인하고 다시 눌러 주세요';
      recordMsg.className = 'record-msg error';
    });
  });

  function renderRanking(list, highlight) {
    rankList.innerHTML = '';
    var marked = false;
    list.forEach(function (r, i) {
      var li = document.createElement('li');
      var isMe = !marked && highlight && r.name === highlight.name && r.score === highlight.score && r.date === highlight.date;
      if (isMe) { li.className = 'me'; marked = true; }
      var medal = ['🥇', '🥈', '🥉'][i];
      [
        ['rank-no', medal || String(i + 1)],
        ['rank-date', r.date],
        ['rank-name', r.name],
        ['rank-score', r.score.toLocaleString()]
      ].forEach(function (cell) {
        var span = document.createElement('span');
        span.className = cell[0];
        span.textContent = cell[1];
        li.appendChild(span);
      });
      rankList.appendChild(li);
    });
    rankStatus.textContent = list.length ? '' : '아직 기록이 없어요. 첫 번째 주인공이 되어 보세요!';
    var meEl = rankList.querySelector('.me');
    if (meEl && meEl.scrollIntoView) meEl.scrollIntoView({ block: 'nearest' });
  }

  function openRanking(list, highlight) {
    rankingEl.hidden = false;
    rankSource.textContent = API_URL ? '구글 시트에 저장된 전체 기록 · 상위 ' + TOP_N + '명' : '이 기기에만 저장된 기록 · 상위 ' + TOP_N + '명';
    if (list) { renderRanking(list, highlight); return; }
    rankList.innerHTML = '';
    rankStatus.textContent = '불러오는 중…';
    fetchRecords().then(function (l) {
      if (!rankingEl.hidden) renderRanking(l, null);
    }, function () {
      if (!rankingEl.hidden) rankStatus.textContent = '순위표를 불러오지 못했어요. 인터넷 연결을 확인해 주세요.';
    });
  }

  function closeRanking() { rankingEl.hidden = true; }

  document.getElementById('open-ranking').addEventListener('click', function () { openRanking(null, null); });
  document.getElementById('ranking-close').addEventListener('click', closeRanking);
  rankingEl.addEventListener('click', function (e) { if (e.target === rankingEl) closeRanking(); });

  // ---------- Input: touch ----------
  var startX = 0, startY = 0, tracking = false;

  boardEl.addEventListener('touchstart', function (e) {
    if (e.touches.length !== 1) { tracking = false; return; }
    tracking = true;
    startX = e.touches[0].clientX;
    startY = e.touches[0].clientY;
  }, { passive: true });

  boardEl.addEventListener('touchmove', function (e) {
    e.preventDefault(); // stop page scroll / bounce while swiping
  }, { passive: false });

  boardEl.addEventListener('touchend', function (e) {
    if (!tracking) return;
    tracking = false;
    var t = e.changedTouches[0];
    handleSwipe(t.clientX - startX, t.clientY - startY);
  });

  // Mouse / pen fallback (desktop testing)
  var pointerDown = null;
  boardEl.addEventListener('pointerdown', function (e) {
    if (e.pointerType === 'touch') return;
    pointerDown = { x: e.clientX, y: e.clientY };
  });
  window.addEventListener('pointerup', function (e) {
    if (!pointerDown || e.pointerType === 'touch') return;
    handleSwipe(e.clientX - pointerDown.x, e.clientY - pointerDown.y);
    pointerDown = null;
  });

  function handleSwipe(dx, dy) {
    var ax = Math.abs(dx), ay = Math.abs(dy);
    if (Math.max(ax, ay) < 24) return; // too short to count as a swipe
    if (ax > ay) move(dx > 0 ? 1 : 3);
    else move(dy > 0 ? 2 : 0);
  }

  // Prevent iOS page scrolling elsewhere on the screen while playing
  document.addEventListener('touchmove', function (e) {
    if (e.target.closest && e.target.closest('.scrollable')) return; // allow ranking list scroll
    if (e.touches.length === 1) e.preventDefault();
  }, { passive: false });

  // ---------- Input: keyboard ----------
  var KEYS = {
    ArrowUp: 0, ArrowRight: 1, ArrowDown: 2, ArrowLeft: 3,
    w: 0, d: 1, s: 2, a: 3, W: 0, D: 1, S: 2, A: 3
  };
  document.addEventListener('keydown', function (e) {
    if (e.metaKey || e.ctrlKey || e.altKey) return;
    if (!rankingEl.hidden) { if (e.key === 'Escape') closeRanking(); return; }
    if (e.target && e.target.tagName === 'INPUT') return; // typing a name
    if (KEYS.hasOwnProperty(e.key)) {
      e.preventDefault();
      move(KEYS[e.key]);
    }
  });

  // ---------- Buttons ----------
  document.getElementById('new-game').addEventListener('click', newGame);
  document.getElementById('try-again').addEventListener('click', newGame);
  undoBtn.addEventListener('click', undo);
  keepGoingBtn.addEventListener('click', function () {
    keepPlaying = true;
    hideOverlay();
    saveState();
  });

  // ---------- Start ----------
  best = parseInt(load(STORAGE_BEST), 10) || 0;

  var saved = null;
  try { saved = JSON.parse(load(STORAGE_STATE)); } catch (e) { saved = null; }

  if (saved && Array.isArray(saved.cells) && saved.cells.length === SIZE) {
    restore(saved);
    recordDone = !!saved.recordDone;
    render();
    if (!movesAvailable()) { over = true; checkEnd(); }
    else if (won && !keepPlaying) checkEnd();
  } else {
    newGame();
  }

  // Expose a tiny API for automated testing
  window.__game2048 = {
    move: move,
    newGame: newGame,
    getState: function () { return { cells: snapshot().cells, score: score, over: over, won: won, recordDone: recordDone }; },
    setCells: function (cells, s) { restore({ cells: cells, score: s || 0 }); history = null; recordDone = false; clearTiles(); hideOverlay(); render(); }
  };
})();
