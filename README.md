# NARI (나리) v2.2 — 개인 음악 PWA + 서버

광고 0% 개인 음악 스트리밍 앱. **로즈골드 · 앰버 스튜디오 웨이브** 아이콘, 모노톤 Pretendard UI,
**지니(Genie) 실시간 TOP100(2026-12-26 11:00 KST 기준) + 14개 테마 272곡** 메타데이터,
로컬 MP3가 없을 때를 위한 **공식 YouTube 플레이어 임베드(16:9 iframe)**를 갖췄습니다.
비공개 저장소이며 음원(MP3)·가사(LRC)·토큰은 저장소에 넣지 않습니다.

> **합법 범위**: 오디오 추출·다운로드·광고 우회·숨김 재생 코드는 없습니다.
> 로컬 음원(`/srv/nari/music/*.mp3`)이 있으면 `<audio>`로 재생하고, 없을 때만
> `playlist.json`에 **확인된 `youtube_id`** 가 있는 곡을 `https://www.youtube-nocookie.com/embed/<ID>?rel=0&playsinline=1`
> 공식 iframe(화면에 보이는 16:9)으로 보여 줍니다. ID가 없는 곡은 **"음원 준비 중 · 영상 ID 연결 전"**
> 안내와 **"요청함 저장"** 버튼만 표시합니다. 외부로 나가는 링크(`YouTube에서 열기` 등)는 두지 않았습니다.

---

## 1. 저장소 구성

```
web/                         PWA 앱 셸 (index.html · app.css · app.js · manifest.json · sw.js · icon-*.png · fonts/)
server/server.py             단일 파일 HTTP 서버 (PWA 정적 + /playlist.json + /stream + /lyrics + /request(s))
data/playlist.json           272곡 메타데이터 (지니 TOP100 100곡 + 14개 테마 172곡)
data/genie-chart-2026-12-26.json   수집한 지니 실시간 TOP200 원본 (출처·기준시각 포함)
server/playlist.json         data/playlist.json 과 동일 (배포 시 /srv/nari/server/playlist.json 로 반영)
scripts/install-or-update.sh AWS 원클릭 설치·갱신 스크립트
tools/build_playlist.py      playlist.json 빌더 (지니 차트 원본 + 테마 목록 → JSON)
tools/make_icons.py          로즈골드·앰버 아이콘 생성기 (1024 원본 → 192/512/maskable)
tests/verify.py              v2.1 기능 회귀 + v2.2(YouTube 임베드·요청함 저장·CSP) 검증 (119개)
tests/verify_data.py         실데이터 검증 (지니 TOP100·14테마·임베드·스크린샷) (30개)
tests/verify-report.json · tests/verify-data-report.json   최근 실행 결과
```

`.gitignore` 로 음원(`*.mp3`), 가사(`*.lrc`), `requests.json`, `.secret_path`, `nari_url.txt`,
키스토어(`*.keystore`, `*.jks`), 빌드 산출물을 제외합니다.

---

## 2. 데이터 (`data/playlist.json`)

- **최신가요 TOP100 — 100곡 (지니 실시간 TOP200 1~100위)**
  - 수집: 2026-12-26 11:39 KST, 공개 차트 페이지 <https://chartin.inplayteam.com/chart/genie/top200>
    (기준 시각 `2026.12.26 11:00`). 원본 200위는 `data/genie-chart-2026-12-26.json`.
  - 1위 꿈꾸던 어른이 되었나요?(머무르) · 2위 연애의 조건(베스티) · 3위 체포하겠어(아일릿) ·
    4위 NEON(A2O & A2O LITE) · 5위 퇴사할게여(소연) …
- **14개 테마 — 총 172곡 (테마당 12~15곡)**

  | 테마 | 곡 수 | 테마 | 곡 수 |
  | --- | --- | --- | --- |
  | CCM | 12 | 드라이브 | 12 |
  | 발라드 | 12 | 운동 | 12 |
  | 댄스 | 12 | 카페 | 12 |
  | 트로트 | 12 | 밤/잠잘때 | 12 |
  | 힙합/R&B | 12 | 출근 | 12 |
  | 인디 | 12 | 비오는날 | 12 |
  | OST | 13 | 추억 8090 | 15 |

  앱의 테마 탭은 v2.1부터 쓰는 15개 칩(`최신가요 TOP100` + 위 14개) 그대로입니다.
  팝송·밴드·집중/공부 성격의 곡은 각각 드라이브·카페·운동·인디·밤/잠잘때 안에 포함했습니다.

- **곡 항목 형식**

  ```json
  {
    "rank": 1,
    "title": "꿈꾸던 어른이 되었나요?",
    "artist": "머무르",
    "categories": ["최신가요 TOP100"],
    "file": "music/top100-001.mp3",
    "lyrics": "lyrics/top100-001.lrc",
    "stream_url": "/stream/top100-001.mp3",
    "lyrics_url": "/lyrics/top100-001.lrc",
    "youtube_id": "GxChUrrY4bc"
  }
  ```

  - 파일 이름은 `top100-001.mp3`(TOP100), `ccm-01.mp3`·`ballad-01.mp3`…(테마) 처럼 ASCII 로 고정했습니다.
    같은 이름의 `.lrc` 를 `/srv/nari/lyrics/` 에 넣으면 싱크 가사가 붙습니다.
  - `youtube_id` 는 **공식 채널/공식 MV·Official Audio 가 확인된 19곡**에만 넣었습니다
    (지니 1~16위, 18~20위 — 17위 EXO '첫 눈'은 공식 영상이 확인되지 않아 비움).
    임베드 가능 여부는 YouTube oEmbed 응답으로 확인했고, 추측 ID 는 넣지 않았습니다.

---

## 3. 앱 동작 (v2.2)

| 상황 | 동작 |
| --- | --- |
| 로컬 MP3 있음 | 기존 `<audio>` 재생 · LRC 싱크 가사 · 시크바/셔플/반복 |
| MP3 없음 + `youtube_id` 있음 | 플레이어 안에 **공식 YouTube iframe(16:9)** 표시 · 가사 카드에 "공식 YouTube 플레이어로 듣는 중" 안내 |
| MP3 없음 + `youtube_id` 없음 | **"음원 준비 중 · 영상 ID 연결 전"** + **"요청함 저장"** 버튼 (`POST ./request`, 중복 방지, 저장 후 "요청함 저장됨 ✓") |
| 플레이어 닫기 | iframe 제거 (숨김 재생 없음) |

- 서버 `CSP`: `frame-src https://www.youtube-nocookie.com https://www.youtube.com;` 만 추가 허용.
- `Referrer-Policy: strict-origin-when-cross-origin` — 교차 출처에는 origin 만 전달되어 `/nari/<TOKEN>/` 경로(토큰)는 노출되지 않습니다.
- 브랜드: 좌상단 로고는 로즈골드·앰버 앱 아이콘(`icon-192.png`), 텍스트는 모노톤 Pretendard. 로딩 중에는 같은 아이콘과 "차트를 불러오는 중…" 문구를 보여 줍니다.
- 서비스 워커: `nari-shell-v2.2.0` (앱 셸만 캐시, `/playlist.json`·`/stream`·`/lyrics`·`/request(s)` 는 no-store).

---

## 4. 로컬 실행 · 테스트

```bash
# 서버만 띄우기 (기본 127.0.0.1:8793)
python3 server/server.py 8793
# → http://127.0.0.1:8793/ , /playlist.json , /manifest.json

# 검증 (Playwright Chromium 필요 · ffmpeg 로 테스트용 사인톤 MP3 생성)
python3 tests/verify.py        # v2.1 회귀 + v2.2 기능 → tests/verify-report.json
python3 tests/verify_data.py   # 데이터·스크린샷 → tests/verify-data-report.json, downloads/nari-v2.2-*.png
```

로컬 레이아웃: `server/music/`, `server/lyrics/`, `server/playlist.json` (server.py 옆).
AWS 레이아웃: `/srv/nari/server/server.py` + `/srv/nari/{music,lyrics}` + `/srv/nari/web` + `/srv/nari/server/playlist.json`.
서버는 `NARI_MUSIC`·`NARI_LYRICS` 환경변수가 없으면 상위 폴더에만 `music/`·`lyrics/` 가 있는지 보고 자동으로 고릅니다.

---

## 5. AWS 설치 · 갱신 (`thejoeun-main-01`)

### 5.1 딱 1번 — 설치

1. `nari-app-v2.2.tar.gz` 를 AWS 터미널에 올립니다 → `/tmp/nari-app-v2.2.tar.gz`
2. AWS 터미널에 붙여넣기:

```bash
sudo rm -rf /opt/nari-app && sudo mkdir -p /opt/nari-app && sudo tar -xzf /tmp/nari-app-v2.2.tar.gz -C /opt/nari-app && sudo bash /opt/nari-app/scripts/install-or-update.sh
```

성공 판정 문구:

```
NARI_INSTALL_OK v2.2 playlist=272
```

함께 출력되는 확인 줄: `OK  127.0.0.1:8793/index.html → 200`, `OK  playlist.json → 272곡 (새 목록 반영)`,
`OK  CSP frame-src(공식 YouTube 임베드) 반영`, `OK  보호 대상 미변경 확인 (music/ · lyrics/ · requests.json · .secret_path)`,
`OK  기존 서비스(padota·thejoeungolf·nginx) 활성 상태 무변경 확인`.

### 5.2 스크립트가 하는 일 / 하지 않는 일

**하는 일**
- `web/` · `server/server.py` · `server/playlist.json` 만 **원자적으로**(임시 파일 → `mv`) 교체
- 교체 전 `server.py`·`playlist.json`·`web/` 를 `/srv/nari/backups/<시각>/` 에 백업
- systemd override(`/etc/systemd/system/nari.service.d/override.conf`)에 환경변수(`NARI_MUSIC`, `NARI_LYRICS` 등) **빠진 것만** 보강
- nginx `/nari/<TOKEN>/` location 의 `limit_except` 를 `limit_except GET POST { deny all; }` 로 점검·갱신
  (수정 전 백업 → `nginx -t` 실패 시 자동 롤백, 성공 시 `reload`)
- `nari.service` 재시작 → `127.0.0.1:8793` HTTP 200 · playlist 곡 수 · CSP · `/requests` · 없는 음원 404 검증
- 실패 시 백업으로 자동 롤백

**절대 하지 않는 일**
- `/srv/nari/music/`, `/srv/nari/lyrics/`, `/srv/nari/server/requests.json`, `/srv/nari/.secret_path` 삭제·수정 (전/후 지문 비교로 검증)
- `padota` / `thejoeungolf` 서비스·설정 변경 (전/후 활성 상태 비교로 검증)
- 토큰 출력 (`.secret_path`·`/root/nari_url.txt` 값은 화면에 찍지 않음)

옵션: `--dry-run`(점검만), `--no-nginx`, `--source DIR`, `--auto-pull`, `--enable-timer [분]`, `--quiet`.

### 5.3 자동 갱신 (선택) — 5~60분마다 `git pull` + 재설치

비공개 저장소이므로 서버에 **읽기 전용 GitHub 토큰**이 필요합니다.

```bash
sudo mkdir -p /etc/nari-app && sudo tee /etc/nari-app/github.token >/dev/null   # Fine-grained PAT (Contents: Read-only)
sudo chmod 600 /etc/nari-app/github.token
sudo git clone https://github.com/Greentreexx1/nari-app /opt/nari-app
sudo bash /opt/nari-app/scripts/install-or-update.sh --enable-timer 30
```

- 등록되는 것: `/usr/local/bin/nari-app-update`, `nari-app-update.service`, `nari-app-update.timer` (30분 간격, 5~60분 조정 가능)
- 로그: `/var/log/nari-app-update.log`
- cron 으로 하려면: `*/30 * * * * root /usr/local/bin/nari-app-update`

### 5.4 되돌리기

```bash
ls -1 /srv/nari/backups/                     # 시각별 백업
sudo cp -a /srv/nari/backups/<시각>/server/server.py /srv/nari/server/server.py
sudo cp -a /srv/nari/backups/<시각>/server/playlist.json /srv/nari/server/playlist.json
sudo cp -a /srv/nari/backups/<시각>/web/. /srv/nari/web/
sudo systemctl restart nari && systemctl is-active nari
```

nginx 는 수정 시 `site.conf.nari-bak.<시각>` 백업이 남습니다(수정한 경우에만).

---

## 6. 검증 결과 (2026-12-26)

| 항목 | 결과 |
| --- | --- |
| `tests/verify.py` (v2.1 회귀 + v2.2 YouTube 임베드·요청함 저장·CSP·아이콘) | **119 / 119 PASS** |
| `tests/verify_data.py` (지니 TOP100 100곡 일치 · 14테마 곡 수 · TOP100 화면 · 임베드 · 요청함 저장) | **30 / 30 PASS** |
| 스크린샷 | `downloads/nari-v2.2-genie-home.png`, `downloads/nari-v2.2-player-youtube-embed.png`, `downloads/nari-v2.2-player-pending.png` |
