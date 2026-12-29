"""바꿀 수 있는 설정값 모음. 비밀번호 같은 비밀정보는 절대 여기에 적지 마세요."""

MACD_FAST, MACD_SLOW, MACD_SIGNAL = 12, 26, 9

HISTORY_YEARS = 5          # 내려받을 일봉 기간
MIN_WEEKS = 150            # 주봉이 이보다 적으면 '미검증'

# 누락 검증
RECENT_SESSIONS = 15       # 최근 N거래일은 하루도 빠지면 안 됨
MAX_MISSING_RATIO = 0.02   # 전체 기간 허용 누락 비율
MIN_FRESH_RATIO = 0.80     # 기준일 데이터가 있는 종목이 이 비율보다 적으면 '데이터 미확보'

# 다운로드(호출 제한 대응)
BATCH_SIZE = 40
BATCH_PAUSE_SEC = 3.0
THREADS = 4
MAX_ATTEMPTS = 4
BACKOFF_BASE_SEC = 15.0

NASDAQ_TOP_N = 300
INCLUDE_ADR = True         # 보통주를 기초로 한 미국예탁증서(ASML, ARM 등)를 포함할지

# 자동 실행은 장 마감 후 이 시간 안의 거래일만 처리 (그보다 오래됐으면 휴장일로 판단)
MAX_AGE_HOURS_SCHEDULED = 12
CLOSE_BUFFER_MIN = 30      # 마감 직후 데이터가 확정되기를 기다리는 여유 시간

SMOKE_TICKERS = {
    "KR": [("005930", "삼성전자"), ("000660", "SK하이닉스"), ("005380", "현대차"),
           ("035420", "NAVER"), ("105560", "KB금융")],
    "US": [("AAPL", "Apple"), ("MSFT", "Microsoft"), ("NVDA", "NVIDIA"),
           ("JPM", "JPMorgan Chase"), ("BRK-B", "Berkshire Hathaway B")],
}

# 달력 라이브러리(exchange_calendars)에 빠져 있는 휴장일 보정.
# 2026-07-17은 실제 KRX 지수 거래일과 대조해 확인함.
# 2027-07-19는 제헌절 대체공휴일이라 미리 넣은 것(거래소 공지로 재확인 필요).
EXTRA_HOLIDAYS = {"KR": ["2026-07-17", "2027-07-19"], "US": []}
