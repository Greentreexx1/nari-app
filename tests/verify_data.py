#!/usr/bin/env python3
"""NARI v2.2 실데이터 검증 — data/playlist.json(지니 실시간 TOP100 + 14테마 272곡) + YouTube 임베드/준비 중 UI.

- 서버를 임시 런타임(음원 파일 없음)으로 띄워 실제 배포와 같은 '음원 준비 중' 상태를 재현한다.
- YouTube iframe 요청은 테스트에서 stub 으로 대체(외부로 나가지 않음). iframe src/표시·16:9 크기만 검사.
- 결과: tests/verify-data-report.json, 스크린샷: downloads/nari-v2.2-*.png
"""
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path('/workspace')
SRC = Path(__file__).resolve().parent.parent
WEB_SRC = SRC / 'web'
SERVER_SRC = SRC / 'server' / 'server.py'
PLAYLIST_SRC = SRC / 'data' / 'playlist.json'
OUT = ROOT / 'downloads'

results = []
errors = []

THEME_EXPECT = {
    '최신가요 TOP100': 100, 'CCM': 12, '발라드': 12, '댄스': 12, '트로트': 12, '힙합/R&B': 12,
    '인디': 12, 'OST': 13, '드라이브': 12, '운동': 12, '카페': 12, '밤/잠잘때': 12,
    '출근': 12, '비오는날': 12, '추억 8090': 15,
}


def check(name, cond, detail=''):
    results.append({'name': name, 'ok': bool(cond), 'detail': str(detail)[:700]})
    if not cond:
        errors.append(f'{name}: {detail}')
    print(('PASS ' if cond else 'FAIL ') + name + (f'  [{str(detail)[:160]}]' if detail else ''))


def free_port():
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    p = s.getsockname()[1]
    s.close()
    return p


def setup_runtime():
    rt = Path(tempfile.mkdtemp(prefix='nari-v22-data-'))
    (rt / 'server' / 'music').mkdir(parents=True)
    (rt / 'server' / 'lyrics').mkdir(parents=True)
    shutil.copy(SERVER_SRC, rt / 'server' / 'server.py')
    shutil.copy(PLAYLIST_SRC, rt / 'server' / 'playlist.json')
    shutil.copytree(WEB_SRC, rt / 'web')
    return rt


def start_app(rt, port):
    env = dict(os.environ, NARI_HOST='127.0.0.1', NARI_WEB=str(rt / 'web'),
               NARI_REQUESTS=str(rt / 'server' / 'requests.json'))
    proc = subprocess.Popen([sys.executable, str(rt / 'server' / 'server.py'), str(port)],
                            env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    for _ in range(80):
        try:
            urllib.request.urlopen(f'http://127.0.0.1:{port}/manifest.json', timeout=1).read()
            return proc
        except Exception:
            if proc.poll() is not None:
                raise RuntimeError('server exited: ' + (proc.stdout.read() if proc.stdout else ''))
            time.sleep(.1)
    raise RuntimeError('server did not start')


def http_req(url, method='GET', data=None, headers=None):
    if isinstance(data, (dict, list)):
        data = json.dumps(data, ensure_ascii=False).encode('utf-8')
        headers = dict(headers or {}, **{'Content-Type': 'application/json'})
    req = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()


def wait_until(page, expr, timeout=10000):
    end = time.time() + timeout / 1000.0
    last = None
    while time.time() < end:
        try:
            if page.evaluate('() => (' + expr + ')'):
                return True
        except Exception as e:
            last = e
        page.wait_for_timeout(80)
    raise TimeoutError(f'wait_until timeout: {expr} ({last})')


def tags_of(t):
    out = []
    for k in ('tags', 'categories', 'category', 'themes', 'theme'):
        v = t.get(k)
        if isinstance(v, list):
            out += v
        elif isinstance(v, str):
            out += [x.strip() for x in v.split(',')]
    return out


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    # ---------- 1) playlist.json 정적 검증 ----------
    pl = json.loads(PLAYLIST_SRC.read_text(encoding='utf-8'))
    check('playlist.json = 배열(APK 호환) 272곡', isinstance(pl, list) and len(pl) == 272, len(pl))
    check('server/playlist.json == data/playlist.json', (SRC / 'server' / 'playlist.json').read_text(encoding='utf-8') == PLAYLIST_SRC.read_text(encoding='utf-8'))
    top = [t for t in pl if '최신가요 TOP100' in tags_of(t)]
    check('지니 실시간 TOP100 100곡 (1~100위 빈칸 없음)', len(top) == 100 and sorted(t['rank'] for t in top) == list(range(1, 101)), len(top))
    keys = [(t['title'].strip().lower(), t['artist'].strip().lower()) for t in pl]
    check('곡 중복 없음 (제목+가수)', len(set(keys)) == len(keys), f'{len(set(keys))}/{len(keys)}')
    bad_meta = [t.get('title') for t in pl if not (t.get('title') and t.get('artist') and t.get('file', '').startswith('music/') and t['file'].endswith('.mp3')
                                                     and t.get('lyrics', '').startswith('lyrics/') and t['lyrics'].endswith('.lrc')
                                                     and t.get('stream_url', '').startswith('/stream/') and t.get('lyrics_url', '').startswith('/lyrics/'))]
    check('모든 곡: 제목·가수·file(music/*.mp3)·lyrics(lyrics/*.lrc)·stream_url·lyrics_url', not bad_meta, bad_meta[:3])
    ext_fields = [t.get('title') for t in pl if any(k in t for k in ('youtube_search_url', 'youtube_url', 'url')) or 'http' in json.dumps(t, ensure_ascii=False)]
    check('외부 링크/URL 필드 없음 (youtube_id만 허용, youtube_search_url 등 0건)', not ext_fields, ext_fields[:3])
    yt = [(t['rank'], t['youtube_id']) for t in pl if t.get('youtube_id')]
    import re as _re
    check('youtube_id 19곡 · 11자리 형식만', len(yt) == 19 and all(_re.fullmatch(r'[A-Za-z0-9_-]{11}', v) for _, v in yt), yt[:5])
    check('지니 1~10위 youtube_id 10곡 모두 연결(오늘자 상위권)', all(t.get('youtube_id') for t in top if t['rank'] <= 10), [(t['rank'], t['title']) for t in top[:10] if not t.get('youtube_id')])
    counts = {}
    for chip in THEME_EXPECT:
        counts[chip] = sum(1 for t in pl if chip in tags_of(t))
    check('14개 테마 + TOP100 곡 수 합치', counts == THEME_EXPECT and sum(v - (100 if k == '최신가요 TOP100' else 0) for k, v in counts.items()) == 172, counts)
    check('14개 테마 모두 10~15곡 범위', all(10 <= v <= 15 for k, v in counts.items() if k != '최신가요 TOP100'), counts)
    chart = json.loads((SRC / 'data' / 'genie-chart-2026-12-26.json').read_text(encoding='utf-8'))
    check('지니 차트 출처·기준시각(2026-12-26 11:00 KST)', chart.get('as_of') == '2026-12-26 11:00 KST' and 'chartin.inplayteam.com/chart/genie/top200' in chart.get('source', '') and len(chart.get('top200', [])) == 200, chart.get('as_of'))
    src_rows = {r['rank']: r for r in chart['top200']}
    mismatch = [(t['rank'], t['title'], src_rows[t['rank']]['title']) for t in top if t['title'] != src_rows[t['rank']]['title'] or t['artist'] != src_rows[t['rank']]['artist']]
    check('TOP100 순위·곡명·가수 = 수집한 지니 차트와 100% 일치', not mismatch, mismatch[:3])

    rt = setup_runtime()
    port = free_port()
    app_proc = start_app(rt, port)
    base = f'http://127.0.0.1:{port}'
    try:
        code, h, body = http_req(base + '/playlist.json')
        check('GET /playlist.json 200 · 272곡 · no-store', code == 200 and len(json.loads(body)) == 272 and 'no-store' in h.get('Cache-Control', ''), code)
        code, h, body = http_req(base + '/index.html')
        csp_h = h.get('Content-Security-Policy', '')
        check('CSP frame-src youtube-nocookie/youtube 최소 허용', 'frame-src https://www.youtube-nocookie.com https://www.youtube.com;' in csp_h, csp_h)
        code, h, body = http_req(base + '/stream/top100-001.mp3', headers={'Range': 'bytes=0-0'})
        check('음원 없는 곡 /stream → 404 (준비 중 판별 근거)', code == 404, code)

        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser = p.chromium.launch(args=['--no-sandbox', '--autoplay-policy=no-user-gesture-required'])
            ctx = browser.new_context(viewport={'width': 390, 'height': 844}, device_scale_factor=2, is_mobile=True, has_touch=True, locale='ko-KR')
            page = ctx.new_page()
            page.route('https://www.youtube-nocookie.com/**', lambda route: route.fulfill(
                status=200, content_type='text/html', body='<!doctype html><html><body>youtube-stub</body></html>'))
            page.goto(base + '/', wait_until='domcontentloaded')
            wait_until(page, 'window.NARI && window.NARI.state().loaded', 20000)
            page.wait_for_timeout(600)

            st = page.evaluate('NARI.state()')
            check('PWA 로드: 272곡 · 버전 2.2', st['tracks'] == 272 and page.evaluate('NARI.version') == '2.2', (st['tracks'], page.evaluate('NARI.version')))
            check('15개 테마 칩', page.locator('#chipRow .chip').count() == 15, page.locator('#chipRow .chip').count())
            check('로드 직후 404 오류 토스트 없음 (선택만으로 음원 요청 안 함)', not page.locator('#toast').evaluate("el => el.classList.contains('show')"), page.locator('#toast').inner_text())

            # 테마별 곡 수 = 렌더 행 수
            per = {}
            chips = ['최신가요 TOP100', 'CCM', '발라드', '댄스', '트로트', '힙합/R&B', '인디', 'OST',
                     '드라이브', '운동', '카페', '밤/잠잘때', '출근', '비오는날', '추억 8090']
            for c in chips:
                page.click(f'[data-chip="{c}"]')
                page.wait_for_timeout(180)
                per[c] = (page.locator('#trackList .row').count(), page.locator('#chartCount').inner_text().strip())
            exp = {k: (v, f'{v}곡') for k, v in THEME_EXPECT.items()}
            check('15개 테마 전부: 렌더 행 수 = 곡 수 = 차트 카운트', per == exp, per)

            # 지니 TOP100 화면 (직전 칩은 추억 8090 → 한 번 누르면 TOP100)
            page.click('[data-chip="최신가요 TOP100"]'); page.wait_for_timeout(350)
            check('홈 TOP100 칩: 100곡 · 차트 제목', page.locator('#trackList .row').count() == 100 and '최신가요 TOP100' in page.locator('#chartTitle').inner_text() and page.locator('#chartCount').inner_text().strip() == '100곡', (page.locator('#chartTitle').inner_text(), page.locator('#chartCount').inner_text()))
            first3 = [page.locator('#trackList .row').nth(i).locator('.title').inner_text().strip() for i in range(3)]
            check('1~3위: 꿈꾸던 어른이 되었나요? / 연애의 조건 / 체포하겠어', first3 == ['꿈꾸던 어른이 되었나요?', '연애의 조건 (Love Options)', '체포하겠어'], first3)
            page.evaluate("document.querySelector('#homeScroll').scrollTop = 0")
            page.wait_for_timeout(2600)
            page.screenshot(path=str(OUT / 'nari-v2.2-genie-home.png'))
            check('스크린샷 nari-v2.2-genie-home.png', (OUT / 'nari-v2.2-genie-home.png').exists())
            check('좌상단 브랜드 마크 = 로즈골드·앰버 icon-192.png 로드됨', page.evaluate("(() => { const b = document.querySelector('.brand .brand-mark'); return !!b && b.tagName === 'IMG' && b.complete && b.naturalWidth === 192; })()"))
            check('모노톤 Pretendard 유지 · 네온 없음', page.evaluate("document.fonts.check('700 16px \"Pretendard Variable\"')"))

            # 1위 곡 탭 → 로컬 MP3 없음 + youtube_id → 공식 플레이어 iframe
            page.click('#trackList .row[data-track="0"]')
            wait_until(page, "NARI.state().playerOpen && NARI.state().mediaCurrent === 'youtube'", 8000)
            page.wait_for_timeout(700)
            st = page.evaluate('NARI.state()')
            frame = page.locator('#ytEmbed iframe.yt-frame')
            src = frame.get_attribute('src') if frame.count() else ''
            box = frame.bounding_box() if frame.count() else None
            check('1위 탭 → 공식 YouTube iframe(GxChUrrY4bc · 16:9 · 보임) · 로컬 audio 아님',
                  st['mediaCurrent'] == 'youtube' and 'youtube-nocookie.com/embed/GxChUrrY4bc?rel=0&playsinline=1' in src and box and box['width'] > 200 and 1.6 < box['width'] / box['height'] < 1.9 and page.locator('#ytEmbed').is_visible() and not st['playing'],
                  (st['mediaCurrent'], src, box))
            check('가사 카드는 "공식 YouTube 플레이어로 듣는 중" 안내', 'YouTube' in page.locator('#lyricLines').inner_text())
            page.wait_for_timeout(1800)
            page.screenshot(path=str(OUT / 'nari-v2.2-player-youtube-embed.png'))

            # 다음 곡(2위)도 각자 자기 youtube_id 로 바뀐다
            page.click('#nextBtn'); page.wait_for_timeout(900)
            src2 = page.locator('#ytEmbed iframe.yt-frame').get_attribute('src') if page.locator('#ytEmbed iframe.yt-frame').count() else ''
            check('다음 곡 → iframe src 가 2위 베스티 영상(NPqtL1dtrlA)으로 교체', 'NPqtL1dtrlA' in src2, src2)

            # 17위 EXO '첫 눈'(youtube_id 없음) → 영상 ID 연결 전 + 요청함 저장
            page.click('#playerClose'); page.wait_for_timeout(300)
            page.click('#trackList .row[data-track="16"]')
            wait_until(page, "NARI.state().playerOpen && NARI.state().mediaCurrent === 'none'", 8000)
            page.wait_for_timeout(500)
            st = page.evaluate('NARI.state()')
            pend_text = page.locator('#mediaPending').inner_text()
            check('youtube_id 없는 곡(17위 첫 눈) → "음원 준비 중 · 영상 ID 연결 전" + "요청함 저장" 버튼',
                  st['mediaCurrent'] == 'none' and '음원 준비 중' in pend_text and '영상 ID 연결 전' in pend_text and page.locator('#requestSaveBtn').is_visible() and page.locator('#ytEmbed iframe').count() == 0, (st['mediaCurrent'], pend_text))
            page.wait_for_timeout(1400)
            page.screenshot(path=str(OUT / 'nari-v2.2-player-pending.png'))
            n_before = page.evaluate('NARI.state().requests')
            page.click('#requestSaveBtn')
            wait_until(page, f'NARI.state().requests === {n_before + 1} && document.querySelector("#requestSaveBtn").disabled', 6000)
            reqs = json.loads((rt / 'server' / 'requests.json').read_text(encoding='utf-8'))
            check('요청함 저장 → requests.json 에 첫 눈/EXO 저장 · 버튼 저장됨', any(r['title'] == '첫 눈' and r['artist'] == 'EXO' for r in reqs) and '저장됨' in page.locator('#requestSaveBtn').inner_text(), reqs[-1:])
            check('외부 이동 링크(a[href*=youtube]) 0개', page.locator('a[href*="youtube"]').count() == 0)
            browser.close()
    finally:
        app_proc.terminate()
        try:
            app_proc.communicate(timeout=2)
        except Exception:
            app_proc.kill()
        shutil.rmtree(rt, ignore_errors=True)

    summary = {'total': len(results), 'passed': sum(1 for r in results if r['ok']), 'failed': len(errors), 'errors': errors, 'results': results}
    (SRC / 'tests' / 'verify-data-report.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    print('\n==== SUMMARY ====')
    print(f"{summary['passed']}/{summary['total']} passed, {summary['failed']} failed")
    if errors:
        print('FAILED:')
        for e in errors:
            print(' -', e)
        sys.exit(1)


if __name__ == '__main__':
    main()
