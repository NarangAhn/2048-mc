/**
 * 2048 순위표 – 구글 시트 연결용 Google Apps Script
 *
 * 시트의 '기록' 탭에 [일자, 이름, 점수] 를 한 줄씩 저장하고,
 * 점수가 높은 순서로 순위를 돌려줍니다.
 */

// 구글 시트 주소의 /d/ 와 /edit 사이에 있는 글자를 넣으세요.
var SHEET_ID = '';
var SHEET_NAME = '기록';
var TIME_ZONE = 'Asia/Seoul';
var MAX_NAME = 12;
var MAX_SCORE = 100000000;

function getSheet_() {
  var ss = SHEET_ID ? SpreadsheetApp.openById(SHEET_ID) : SpreadsheetApp.getActiveSpreadsheet();
  var sh = ss.getSheetByName(SHEET_NAME);
  if (!sh) {
    sh = ss.insertSheet(SHEET_NAME);
    sh.appendRow(['일자', '이름', '점수']);
    sh.setFrozenRows(1);
  }
  return sh;
}

function json_(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj))
    .setMimeType(ContentService.MimeType.JSON);
}

function list_(limit) {
  var sh = getSheet_();
  var n = sh.getLastRow() - 1;
  if (n < 1) return [];
  var rows = sh.getRange(2, 1, n, 3).getValues();
  var records = [];
  for (var i = 0; i < rows.length; i++) {
    var date = rows[i][0], name = rows[i][1], score = Number(rows[i][2]);
    if (name === '' || !(score > 0)) continue;
    if (date instanceof Date) date = Utilities.formatDate(date, TIME_ZONE, 'yyyy-MM-dd');
    date = String(date).replace(/^'/, '');
    records.push({ date: date, name: String(name), score: score, i: i });
  }
  records.sort(function (a, b) { return (b.score - a.score) || (a.i - b.i); });
  return records.slice(0, limit).map(function (r) {
    return { date: r.date, name: r.name, score: r.score };
  });
}

// 순위표 보기
function doGet(e) {
  var limit = Math.min(Math.max(Number(e && e.parameter && e.parameter.limit) || 10, 1), 100);
  try {
    return json_({ ok: true, records: list_(limit) });
  } catch (err) {
    return json_({ ok: false, error: String(err) });
  }
}

// 기록 저장
function doPost(e) {
  var lock = LockService.getScriptLock();
  try {
    lock.waitLock(10000);
    var data = JSON.parse((e && e.postData && e.postData.contents) || '{}');
    // 이름: 공백 정리, 길이 제한, 수식으로 해석되지 않도록 앞의 = + - @ 제거
    var name = String(data.name || '').replace(/\s+/g, ' ').trim().replace(/^[=+\-@]+/, '').slice(0, MAX_NAME);
    var score = Math.floor(Number(data.score));
    if (!name) return json_({ ok: false, error: 'name required' });
    if (!(score > 0) || score > MAX_SCORE) return json_({ ok: false, error: 'invalid score' });

    var date = Utilities.formatDate(new Date(), TIME_ZONE, 'yyyy-MM-dd');
    // 앞의 ' 는 시트가 일자를 글자 그대로 보관하게 합니다
    getSheet_().appendRow(["'" + date, name, score]);
    return json_({ ok: true, entry: { date: date, name: name, score: score }, records: list_(10) });
  } catch (err) {
    return json_({ ok: false, error: String(err) });
  } finally {
    lock.releaseLock();
  }
}
