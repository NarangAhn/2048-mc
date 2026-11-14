(function () {
  'use strict';

  var SIZE = 4;
  var WIN_VALUE = 2048;
  var MOVE_MS = 110;
  var STORAGE_BEST = 'game2048.best';
  var STORAGE_STATE = 'game2048.state';

  var tilesEl = document.getElementById('tiles');
  var boardEl = document.getElementById('board');
  var scoreEl = document.getElementById('score');
  var bestEl = document.getElementById('best');
  var overlayEl = document.getElementById('overlay');
  var overlayTitle = document.getElementById('overlay-title');
  var overlaySub = document.getElementById('overlay-sub');
  var keepGoingBtn = document.getElementById('keep-going');
  var undoBtn = document.getElementById('undo');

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
    save(STORAGE_STATE, JSON.stringify(snapshot()));
  }

  // ---------- Game flow ----------
  function newGame() {
    grid = emptyGrid();
    score = 0;
    won = false;
    keepPlaying = false;
    over = false;
    history = null;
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
  }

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
    if (e.touches.length === 1) e.preventDefault();
  }, { passive: false });

  // ---------- Input: keyboard ----------
  var KEYS = {
    ArrowUp: 0, ArrowRight: 1, ArrowDown: 2, ArrowLeft: 3,
    w: 0, d: 1, s: 2, a: 3, W: 0, D: 1, S: 2, A: 3
  };
  document.addEventListener('keydown', function (e) {
    if (e.metaKey || e.ctrlKey || e.altKey) return;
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
    getState: function () { return { cells: snapshot().cells, score: score, over: over, won: won }; },
    setCells: function (cells, s) { restore({ cells: cells, score: s || 0 }); history = null; clearTiles(); hideOverlay(); render(); }
  };
})();
