# 2048

아이폰 Safari에서 플레이할 수 있는 2048 퍼즐 게임입니다.

## 기능
- 같은 숫자 타일 합치기 (2 → 4 → 8 … → 2048, 그 이상도 가능)
- 점수 계산 · 최고 점수 저장 (앱을 닫아도 유지)
- 스와이프(터치) 조작, 컴퓨터에서는 방향키/WASD
- 새 게임, 한 번 되돌리기(↶)
- 2048 달성 / 게임 오버 화면, 진행 중인 게임 자동 저장
- 홈 화면에 추가하면 앱처럼 전체 화면으로 실행

## 파일 구성
| 파일 | 역할 |
|---|---|
| `index.html` | 화면 구조 |
| `style.css` | 디자인 |
| `game.js` | 게임 규칙과 터치 조작 |
| `manifest.json`, `icon*.png`, `icon.svg` | 홈 화면 아이콘 |

## 아이폰으로 배포하기 (GitHub Pages, 무료)
1. 아이폰 Safari에서 github.com 에 로그인 → 이 저장소(`2048-mc`)로 이동
2. 저장소가 **비공개(Private)** 라면 **Settings → General → 맨 아래 Danger Zone → Change visibility → Public** 으로 바꿉니다
   (무료 계정은 공개 저장소에서만 Pages를 쓸 수 있어요)
3. **Settings → Pages** 로 이동
4. **Source: Deploy from a branch** 선택
5. **Branch** 에서 게임 코드가 있는 브랜치 선택, 폴더는 **/(root)** → **Save**
6. 1~3분 기다린 뒤 Pages 화면을 새로고침하면 위쪽에 주소가 나타납니다:
   `https://<아이디>.github.io/2048-mc/`
7. 그 주소를 Safari에서 열면 바로 플레이!

### 홈 화면에 앱처럼 추가
Safari에서 게임 주소를 연 상태로 **공유 버튼(□↑) → 홈 화면에 추가** 를 누르세요.
