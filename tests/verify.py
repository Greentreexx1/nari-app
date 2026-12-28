#!/usr/bin/env python3
"""NARI PWA v2.1 자동 검증 + 모바일 390x844 스크린샷.
- 서버(127.0.0.1:임시포트) + 비밀경로 프록시(/nari/TESTTOKEN/)를 띄워 상대경로 동작까지 검증
- 외부로 나가는 요청 없음, 실제 토큰/계정/비밀값 없음
"""
import base64
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path('/workspace')
SRC = Path(__file__).resolve().parent.parent
WEB_SRC = SRC / 'web'
SERVER_SRC = SRC / 'server' / 'server.py'
OLD_SERVER = ROOT / 'work' / 'nari-v2' / 'music-player' / 'server'
OUT = ROOT / 'downloads'
TOKEN_FOR_TEST = 'TESTTOKEN'  # 가짜 값. 실제 배포 토큰이 아님.

results = []
errors = []
note = []


def check(name, cond, detail=''):
    results.append({'name': name, 'ok': bool(cond), 'detail': str(detail)[:600]})
    if not cond:
        errors.append(f'{name}: {detail}')
    print(('PASS ' if cond else 'FAIL ') + name + (f'  [{str(detail)[:180]}]' if detail else ''))


def free_port():
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    p = s.getsockname()[1]
    s.close()
    return p


def setup_runtime():
    rt = Path(tempfile.mkdtemp(prefix='nari-pwa-verify-'))
    (rt / 'server' / 'music').mkdir(parents=True)
    (rt / 'server' / 'lyrics').mkdir(parents=True)
    shutil.copy(SERVER_SRC, rt / 'server' / 'server.py')
    shutil.copytree(WEB_SRC, rt / 'web')
    shutil.copy(OLD_SERVER / 'playlist.json', rt / 'server' / 'playlist.json')
    for f in (OLD_SERVER / 'lyrics').glob('*.lrc'):
        shutil.copy(f, rt / 'server' / 'lyrics' / f.name)
    # 테스트용 30초 사인톤 MP3 (패키지에는 포함하지 않음)
    mp3 = rt / 'server' / 'music' / 'example1.mp3'
    subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-y', '-f', 'lavfi',
                    '-i', 'sine=frequency=220:sample_rate=44100:duration=30',
                    '-af', 'volume=0.12,afade=t=in:st=0:d=1,afade=t=out:st=29:d=1',
                    '-codec:a', 'libmp3lame', '-b:a', '64k', str(mp3)], check=True)
    shutil.copy(mp3, rt / 'server' / 'music' / 'example2.mp3')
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


class ProxyHandler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    app_port = None

    def log_message(self, *a):
        pass

    def _forward(self, method):
        prefix = '/nari/' + TOKEN_FOR_TEST
        if not (self.path == prefix or self.path.startswith(prefix + '/')):
            body = b'{"ok":false}'
            self.send_response(404)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        rest = self.path[len(prefix):] or '/'
        target = f'http://127.0.0.1:{self.app_port}{rest}'
        headers = {}
        for k in ('Content-Type', 'Content-Length', 'Range'):
            if self.headers.get(k):
                headers[k] = self.headers[k]
        body = None
        if method == 'POST':
            n = int(self.headers.get('Content-Length', '0'))
            body = self.rfile.read(n)
        req = urllib.request.Request(target, data=body, headers=headers, method=method)
        try:
            resp = urllib.request.urlopen(req, timeout=10)
        except urllib.error.HTTPError as e:
            resp = e
        except Exception:
            self.send_response(502)
            self.send_header('Content-Length', '0')
            self.end_headers()
            return
        data = resp.read()
        self.send_response(resp.status)
        for k, v in resp.getheaders():
            if k.lower() in ('transfer-encoding', 'connection', 'content-length', 'server', 'date'):
                continue
            self.send_header(k, v)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Connection', 'close')
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self):
        self._forward('GET')

    def do_POST(self):
        self._forward('POST')


def wait_until(page, expr, timeout=8000):
    """CSP(unsafe-eval 금지)에서도 동작하는 폴링 대기."""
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


def http_req(url, method='GET', data=None, headers=None):
    if isinstance(data, (dict, list)):
        data = json.dumps(data, ensure_ascii=False).encode('utf-8')
        headers = dict(headers or {}, **{'Content-Type': 'application/json'})
    req = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()


def png_dim(body):
    import struct as _struct
    return _struct.unpack('>II', body[16:24])


def icon_warm_pixels(body):
    """로즈골드·앰버 아이콘인지: R−B 차이가 큰 따뜻한 픽셀 수 (v2.1 흑백 아이콘은 0)."""
    import io as _io
    from PIL import Image
    im = Image.open(_io.BytesIO(body)).convert('RGB')
    return sum(1 for r, g, b in im.getdata() if r - b > 30)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    rt = setup_runtime()
    app_port, proxy_port = free_port(), free_port()
    app_proc = start_app(rt, app_port)
    ProxyHandler.app_port = app_port
    proxy = ThreadingHTTPServer(('127.0.0.1', proxy_port), ProxyHandler)
    threading.Thread(target=proxy.serve_forever, daemon=True).start()
    base = f'http://127.0.0.1:{proxy_port}/nari/{TOKEN_FOR_TEST}/'
    direct = f'http://127.0.0.1:{app_port}'
    proc = None
    try:
        # ---------- API basic ----------
        code, h, body = http_req(direct + '/')
        check('GET / → PWA index.html (not JSON)', code == 200 and body.lstrip().startswith(b'<!DOCTYPE html>') and 'text/html' in h.get('Content-Type', ''), f'{code} {h.get("Content-Type")}')
        check('app shell security headers', h.get('X-Robots-Tag') == 'noindex, nofollow' and h.get('X-Content-Type-Options') == 'nosniff' and "default-src 'self'" in h.get('Content-Security-Policy', ''), str({k: h.get(k) for k in ('X-Robots-Tag', 'X-Content-Type-Options')}))
        csp_h = h.get('Content-Security-Policy', '')
        check('v2.2 CSP: frame-src 공식 YouTube(nocookie·youtube)만 허용 + frame-ancestors none',
              "frame-src https://www.youtube-nocookie.com https://www.youtube.com;" in csp_h and "frame-ancestors 'none'" in csp_h
              and all(x not in csp_h for x in ('*', 'frame-src *', 'unsafe-eval')), csp_h)
        check('v2.2 Referrer-Policy strict-origin-when-cross-origin (교차 출처에 origin만·토큰 비노출)',
              h.get('Referrer-Policy') == 'strict-origin-when-cross-origin', h.get('Referrer-Policy'))

        manifest = json.loads(http_req(direct + '/manifest.json')[2])
        check('manifest name/short_name', manifest.get('name') == 'NARI' and manifest.get('short_name') == 'NARI')
        check('manifest standalone + portrait', manifest.get('display') == 'standalone' and manifest.get('orientation') == 'portrait')
        check('manifest relative start_url/scope', manifest.get('start_url') == './' and manifest.get('scope') == './')
        check('manifest theme/background #0B0E14', manifest.get('theme_color') == '#0B0E14' and manifest.get('background_color') == '#0B0E14', manifest.get('theme_color'))
        icons = {i['sizes'] + ':' + i['purpose']: i['src'] for i in manifest.get('icons', [])}
        check('manifest icons 192/512/maskable', '192x192:any' in icons and '512x512:any' in icons and '512x512:maskable' in icons, icons)

        code, h, body = http_req(direct + '/sw.js')
        check('GET /sw.js 200 JS + no-store', code == 200 and 'javascript' in h.get('Content-Type', '') and 'no-store' in h.get('Cache-Control', ''), f'{code} {h.get("Cache-Control")}')
        for route, needle in [('/app.css', 'hero'), ('/app.js', 'mediaSession'), ('/icon-192.png', b'\x89PNG'), ('/icon-512.png', b'\x89PNG'), ('/icon-512-maskable.png', b'\x89PNG')]:
            code, h, body = http_req(direct + route)
            ok = code == 200 and ((needle in body.decode('utf-8', 'ignore')) if isinstance(needle, str) else body.startswith(needle))
            check(f'GET {route} 200', ok, code)
        code, h, body = http_req(direct + '/fonts/PretendardVariable.woff2')
        check('GET /fonts/PretendardVariable.woff2 200 font/woff2 (wOF2)', code == 200 and body[:4] == b'wOF2' and 'font/woff2' in h.get('Content-Type', '') and len(body) > 500000, f'{code} {h.get("Content-Type")} {len(body)}')
        code, h, body = http_req(direct + '/fonts/OFL.txt')
        check('GET /fonts/OFL.txt 200 (Pretendard OFL 라이선스)', code == 200 and b'Open Font License' in body, code)

        # ---- self-hosted Pretendard + no serif fallback + no neon (정적 검사) ----
        css_text = http_req(direct + '/app.css')[2].decode('utf-8')
        idx_text = http_req(direct + '/index.html')[2].decode('utf-8')
        js_text = http_req(direct + '/app.js')[2].decode('utf-8')
        check('app.css @font-face PretendardVariable.woff2 (relative ./fonts/)', '@font-face' in css_text and 'Pretendard Variable' in css_text and 'url("./fonts/PretendardVariable.woff2")' in css_text and 'font-display: block' in css_text)
        import re as _re
        css_nocomment = _re.sub(r'/\*.*?\*/', '', css_text, flags=_re.S)
        check('app.css: no standalone serif font-family (only sans-serif)', len(_re.findall(r'(?<!sans-)serif', css_nocomment)) == 0 and css_nocomment.find('sans-serif') > 0, _re.findall(r'.{0,20}(?<!sans-)serif.{0,10}', css_nocomment)[:3])
        neon_tokens = ['3CE5C6', '2EE6C8', '2CC9AF', '0FA3B1', 'FF7E76', 'FF7A66', 'FF6B5B', '0E8F8A', '0E9F9A']
        all_src = (css_text + idx_text + js_text + http_req(direct + '/manifest.json')[2].decode('utf-8') + http_req(direct + '/sw.js')[2].decode('utf-8')).upper()
        hits = [t for t in neon_tokens if t in all_src]
        check('형광 민트·네온 hex 0건 (app.css/index.html/app.js/manifest/sw)', len(hits) == 0, hits)
        code, h, body = http_req(direct + '/playlist.json')
        pl = json.loads(body)
        check('GET /playlist.json JSON (APK compatible)', code == 200 and isinstance(pl, list) and len(pl) == 6 and 'no-store' in h.get('Cache-Control', ''), f'{code} {len(pl) if isinstance(pl, list) else type(pl)}')
        code, h, body = http_req(direct + '/stream/example1.mp3', headers={'Range': 'bytes=0-99'})
        check('GET /stream Range 206 audio/mpeg', code == 206 and h.get('Content-Type') == 'audio/mpeg' and len(body) == 100 and h.get('Accept-Ranges') == 'bytes', f'{code} len={len(body)}')
        code, h, body = http_req(direct + '/lyrics/example1.lrc')
        check('GET /lyrics 200 text/plain', code == 200 and '재생 위치에 맞춰' in body.decode('utf-8') and 'text/plain' in h.get('Content-Type', ''), code)
        code, h, body = http_req(direct + '/requests')
        check('GET /requests initial []', code == 200 and json.loads(body) == [], body[:80])

        # path escape / method 제한
        for bad in ['/..%2fserver%2fserver.py', '/%2e%2e/server.py', '/app.js/../../server.py', '/web/../server/server.py']:
            code, h, body = http_req(direct + bad)
            check(f'path escape blocked {bad}', code == 404, code)
        code, h, body = http_req(direct + '/requests', method='POST', data={'title': 'x'})
        check('POST /requests rejected 404', code == 404, code)

        # ---------- Browser (mobile 390x844) ----------
        from playwright.sync_api import sync_playwright
        console_errors = []
        with sync_playwright() as p:
            browser = p.chromium.launch(args=['--no-sandbox', '--autoplay-policy=no-user-gesture-required'])
            ctx = browser.new_context(viewport={'width': 390, 'height': 844}, device_scale_factor=2, is_mobile=True, has_touch=True, locale='ko-KR')
            page = ctx.new_page()
            page.on('console', lambda m: console_errors.append(m.text) if m.type == 'error' else None)
            page.on('pageerror', lambda e: console_errors.append('PAGEERROR ' + str(e)))
            page.goto(base, wait_until='networkidle')
            wait_until(page, 'window.NARI && window.NARI.state().loaded')
            page.wait_for_timeout(500)

            st = page.evaluate('NARI.state()')
            check('PWA loaded 6 tracks via token path', st['loaded'] and st['tracks'] == 6 and st['loadError'] == '', st)
            check('no sidebar; app fills 390x844', page.evaluate("!document.querySelector('.side') && (()=>{const r=document.querySelector('.app').getBoundingClientRect(); return Math.round(r.width)===390 && Math.round(r.height)===844})()"))
            check('15 theme chips', page.locator('#chipRow .chip').count() == 15, page.locator('#chipRow .chip').count())
            check('chart rows 6 (APK playlist)', page.locator('#trackList .row').count() == 6, page.locator('#trackList .row').count())
            check('default Korean calendar theme', page.evaluate("NARI.state().themeMode==='auto' && document.documentElement.dataset.theme===NARI.calendarTheme(new Date().toISOString())"))
            page.click('.js-gear'); page.click('[data-settheme="A"]'); page.click('#settingsClose'); page.wait_for_timeout(400)
            # ---- 실제 렌더 폰트 확인 (CDP platform fonts) ----
            page.evaluate('document.fonts.ready')
            page.wait_for_timeout(200)
            face = page.evaluate("[...document.fonts].map(f => ({family: f.family.replace(/\"/g,''), status: f.status})).filter(f => f.family === 'Pretendard Variable')")
            check('Pretendard Variable woff2 loaded (FontFace status=loaded)', len(face) >= 1 and all(f['status'] == 'loaded' for f in face) and page.evaluate("document.fonts.check('700 16px \"Pretendard Variable\"')"), face)
            cdp = ctx.new_cdp_session(page)
            cdp.send('DOM.enable'); cdp.send('CSS.enable')
            def platform_fonts(sel):
                doc = cdp.send('DOM.getDocument', {'depth': -1})
                nid = cdp.send('DOM.querySelector', {'nodeId': doc['root']['nodeId'], 'selector': sel})['nodeId']
                return cdp.send('CSS.getPlatformFontsForNode', {'nodeId': nid})['fonts']
            f_title = platform_fonts('#trackList .row .title')
            f_hero = platform_fonts('#heroTitle')
            f_mark = platform_fonts('.wordmark')
            f_sub = platform_fonts('.brand-sub')
            all_f = f_title + f_hero + f_mark + f_sub
            check('Korean text rendered with Pretendard Variable (isCustomFont, no serif fallback)',
                  len(all_f) > 0 and all(f.get('isCustomFont') and f.get('familyName') == 'Pretendard Variable' for f in all_f)
                  and not any(('Serif' in f.get('familyName', '') or 'Unifont' in f.get('familyName', '')) for f in all_f),
                  {'title': f_title, 'hero': f_hero, 'wordmark': f_mark, 'sub': f_sub})
            stack = page.evaluate("getComputedStyle(document.documentElement).fontFamily")
            check('font stack: Pretendard Variable first, sans-serif last (no serif)', stack.strip('"').startswith('Pretendard Variable') and stack.strip().endswith('sans-serif') and 'serif,' not in stack and ' Georgia' not in stack, stack)
            tokA = page.evaluate("(() => { const c = getComputedStyle(document.documentElement); return ['--bg','--surface','--accent','--sub','--coral','--play-bg','--chip-active-bg','--eq','--hero-play-bg'].map(k => c.getPropertyValue(k).trim()); })()")
            check('테마 A 토큰: bg #0B0E14 · surface #141821 · accent/sub 화이트·슬레이트 · heart #E05252', tokA == ['#0B0E14', '#141821', '#FFFFFF', '#8E97A8', '#E05252', '#FFFFFF', '#FFFFFF', '#FFFFFF', '#FFFFFF'], tokA)
            comp = page.evaluate("(() => { const g = (s) => getComputedStyle(document.querySelector(s)); const bm = document.querySelector('.brand .brand-mark'); return { heroPlay: g('.hero-play').backgroundColor, heroPlayFg: g('.hero-play').color, brandMark: bm ? {tag: bm.tagName, src: bm.getAttribute('src'), w: bm.naturalWidth, h: bm.naturalHeight, rounded: g('.brand-mark').borderRadius} : null, brandColor: g('.wordmark').color }; })()")
            check('테마 A 실제 색: 히어로 재생 버튼 화이트 원형 · 로즈골드·앰버 아이콘 브랜드 마크(icon-192.png) · 워드마크 화이트', comp['heroPlay'] == 'rgb(255, 255, 255)' and comp['heroPlayFg'] == 'rgb(11, 14, 20)' and comp['brandColor'] == 'rgb(255, 255, 255)' and comp['brandMark'] and comp['brandMark']['tag'] == 'IMG' and comp['brandMark']['src'] == './icon-192.png' and comp['brandMark']['w'] == 192 and comp['brandMark']['h'] == 192, comp)
            check('v2.2 앱 아이콘: 로즈골드·앰버 웨이브 192/512/maskable PNG + 따뜻한 색(로즈·앰버) 픽셀 존재',
                  png_dim(http_req(direct + '/icon-192.png')[2]) == (192, 192) and png_dim(http_req(direct + '/icon-512.png')[2]) == (512, 512)
                  and png_dim(http_req(direct + '/icon-512-maskable.png')[2]) == (512, 512) and icon_warm_pixels(http_req(direct + '/icon-192.png')[2]) > 500,
                  icon_warm_pixels(http_req(direct + '/icon-192.png')[2]))
            check('manifest link resolves under token path', page.evaluate("new URL(document.querySelector('link[rel=manifest]').href).pathname") == f'/nari/{TOKEN_FOR_TEST}/manifest.json')
            check('no token shown in page text', TOKEN_FOR_TEST not in page.locator('body').inner_text())

            # service worker + caches
            sw = page.evaluate("""async () => {
              const reg = await navigator.serviceWorker.ready;
              const keys = await caches.keys();
              const c = await caches.open('nari-shell-v2.2.5');
              const urls = (await c.keys()).map(r => new URL(r.url).pathname);
              return {scope: reg.scope, active: reg.active && reg.active.scriptURL, controller: !!navigator.serviceWorker.controller, keys, urls};
            }""")
            check('service worker registered + active + controlling', sw['controller'] and sw['active'] and sw['scope'].endswith(f'/nari/{TOKEN_FOR_TEST}/'), sw)
            check('sw cache name nari-shell-v2.2.5', 'nari-shell-v2.2.5' in sw['keys'], sw['keys'])
            shell_ok = all(any(u.endswith(x) for u in sw['urls']) for x in ('/index.html', '/app.css', '/app.js', '/manifest.json', '/icon-192.png', '/icon-512.png', '/icon-512-maskable.png', '/fonts/PretendardVariable.woff2'))
            check('sw caches app shell + Pretendard font only', shell_ok and not any(('/playlist.json' in u or '/stream/' in u or '/lyrics/' in u or u.endswith('/request') or u.endswith('/requests')) for u in sw['urls']), sw['urls'])

            # initial screenshot
            page.screenshot(path=str(OUT / 'nari-pwa-A-home-fresh.png'))

            # settings / themes
            page.click('.js-gear')
            wait_until(page, 'NARI.state().settingsOpen')
            page.wait_for_timeout(300)
            check('settings has 13 theme options', page.locator('#themeOptions .topt').count() == 13)
            page.screenshot(path=str(OUT / 'nari-pwa-A-settings.png'))
            page.click('[data-settheme="B"]')
            page.wait_for_timeout(120)
            check('theme B immediate + saved + meta #0A0A0B', page.evaluate("document.documentElement.dataset.theme==='B' && localStorage.getItem('nari.theme.v21')==='B' && document.querySelector('#themeColorMeta').content==='#0A0A0B'"))
            tokB = page.evaluate("(() => { const c = getComputedStyle(document.documentElement); return ['--bg','--surface','--accent','--sub','--play-bg','--eq'].map(k => c.getPropertyValue(k).trim()); })()")
            check('테마 B 토큰: bg #0A0A0B · surface #161618 · 무채색 화이트·#8A8A91', tokB == ['#0A0A0B', '#161618', '#FFFFFF', '#8A8A91', '#FFFFFF', '#FFFFFF'], tokB)
            page.click('#settingsClose')
            page.wait_for_timeout(1700)
            page.screenshot(path=str(OUT / 'nari-pwa-B-home.png'))

            page.click('.js-gear'); page.wait_for_timeout(220)
            page.click('[data-settheme="C"]'); page.wait_for_timeout(120)
            check('theme C meta #F7F7F9', page.evaluate("document.documentElement.dataset.theme==='C' && document.querySelector('#themeColorMeta').content==='#F7F7F9' && localStorage.getItem('nari.theme.v21')==='C'"))
            tokC = page.evaluate("(() => { const c = getComputedStyle(document.documentElement); return ['--bg','--surface','--text','--accent','--play-bg','--coral'].map(k => c.getPropertyValue(k).trim()); })()")
            check('테마 C 토큰: bg #F7F7F9 · surface #FFFFFF · text/control #111113 · heart #DC4A4A', tokC == ['#F7F7F9', '#FFFFFF', '#111113', '#111113', '#111113', '#DC4A4A'], tokC)
            page.click('#settingsClose'); page.wait_for_timeout(1700)
            page.screenshot(path=str(OUT / 'nari-pwa-C-home.png'))

            page.reload(wait_until='networkidle')
            wait_until(page, 'window.NARI && window.NARI.state().loaded')
            page.wait_for_timeout(400)
            check('theme persists after reload (C)', page.evaluate("document.documentElement.dataset.theme==='C' && document.querySelector('#themeColorMeta').content==='#F7F7F9'"))
            page.click('.js-gear'); page.wait_for_timeout(200)
            page.click('[data-settheme="A"]'); page.wait_for_timeout(100)
            page.click('#settingsClose'); page.wait_for_timeout(1700)
            check('theme back to A', page.evaluate("document.documentElement.dataset.theme==='A'"))

            # browse + chip
            page.click('[data-tab="browse"]'); page.wait_for_timeout(300)
            check('browse has 15 theme cards', page.locator('#browseGrid .theme-card').count() == 15)
            page.screenshot(path=str(OUT / 'nari-pwa-A-browse.png'))
            page.click('[data-browse-chip="CCM"]'); page.wait_for_timeout(300)
            st = page.evaluate('NARI.state()')
            check('browse theme chip filters home', st['tab'] == 'home' and st['chip'] == 'CCM' and page.locator('#trackList .row').count() == 1 and 'CCM' in page.locator('#chartTitle').inner_text(), f"{st['tab']} {st['chip']} rows={page.locator('#trackList .row').count()}")
            page.click('#chartAll'); page.wait_for_timeout(250)
            check('전체보기 clears chip', page.evaluate("NARI.state().chip===''") and page.locator('#trackList .row').count() == 6)

            # like + library
            page.click('[data-like="1"]'); page.wait_for_timeout(160)
            check('like saved to localStorage + aria', page.evaluate("NARI.state().likes.length===1 && JSON.parse(localStorage.getItem('nari.likes.v21')).length===1") and page.locator('[data-like="1"]').get_attribute('aria-pressed') == 'true')
            check('liked heart is muted red #E05252', page.evaluate("getComputedStyle(document.querySelector('[data-like=\"1\"]')).color") == 'rgb(224, 82, 82)', page.evaluate("getComputedStyle(document.querySelector('[data-like=\"1\"]')).color"))
            page.click('[data-tab="library"]'); page.wait_for_timeout(350)
            check('library shows liked song', page.locator('#libraryBody .row').count() == 1 and '예시 곡 2' in page.locator('#libraryBody').inner_text())
            page.screenshot(path=str(OUT / 'nari-pwa-A-library.png'))
            page.click('[data-tab="home"]'); page.wait_for_timeout(200)

            # search: lyrics body match + 0 result request flow
            page.click('#searchToggle'); page.wait_for_timeout(250)
            page.fill('#searchInput', '보라색으로'); page.wait_for_timeout(450)
            heads = page.locator('.search-head').inner_text()
            check('search matches lyrics body (shared lrc → 3곡)', page.locator('#searchPanel .search-result-list .row').count() == 3 and '3곡' in heads and '예시 곡 1' in page.locator('#searchPanel .search-result-list').inner_text(), heads)
            page.fill('#searchInput', '존재하지 않는 신곡'); page.wait_for_timeout(500)
            check('search 0 result → empty card + request form', page.locator('.empty-card').count() == 1 and page.locator('#reqForm').count() == 1 and page.locator('#reqTitle').input_value() == '존재하지 않는 신곡')
            ff = page.locator('#reqForm .ffoot').inner_text()
            check('request form has 순수 음원 기준 · 가사 싱크 notice', '순수 음원 기준 · 가사 싱크' in ff and '유튜브' in ff, ff)
            page.screenshot(path=str(OUT / 'nari-pwa-A-search-empty.png'))

            page.fill('#reqArtist', '테스트 가수')
            before = page.locator('#reqLyrics').get_attribute('aria-pressed')
            page.click('#reqLyrics'); mid = page.locator('#reqLyrics').get_attribute('aria-pressed')
            page.click('#reqLyrics'); after = page.locator('#reqLyrics').get_attribute('aria-pressed')
            check('need_lyrics checkbox toggles', before == 'true' and mid == 'false' and after == 'true', f'{before}/{mid}/{after}')
            page.fill('#reqNote', '라이브 버전도 부탁해요')
            page.evaluate("""() => { const sc=document.querySelector('#homeScroll'); const f=document.querySelector('#reqForm'); const r=f.getBoundingClientRect(); sc.scrollTop += r.top - 118; }""")
            page.wait_for_timeout(200)
            page.screenshot(path=str(OUT / 'nari-pwa-A-search-request.png'))
            page.click('#reqSubmit')
            wait_until(page, 'NARI.state().requests >= 1 && document.querySelector("#reqStatus").textContent.includes("요청을 보냈어요")', 5000)
            page.wait_for_timeout(250)
            check('POST /request 201 reflected in UI list', page.locator('#searchReqMount .req-item').count() == 1 and '존재하지 않는 신곡' in page.locator('#searchReqMount .req-item').inner_text() and '가사 포함' in page.locator('#searchReqMount .req-item').inner_text())
            page.evaluate("""() => { const sc=document.querySelector('#homeScroll'); const m=document.querySelector('#searchReqMount'); const r=m.getBoundingClientRect(); sc.scrollTop += r.top - 105; }""")
            page.wait_for_timeout(200)
            page.screenshot(path=str(OUT / 'nari-pwa-A-search-sent.png'))

            # requests file + API checks
            req_file = json.loads((rt / 'server' / 'requests.json').read_text(encoding='utf-8'))
            check('requests.json saved atomically (1 item)', len(req_file) == 1 and req_file[0]['title'] == '존재하지 않는 신곡' and req_file[0]['artist'] == '테스트 가수' and req_file[0]['need_lyrics'] is True and req_file[0]['note'] == '라이브 버전도 부탁해요' and req_file[0]['status'] == 'pending', req_file)
            code, h, body = http_req(direct + '/requests')
            check('GET /requests reflects POST', code == 200 and json.loads(body)[0]['title'] == '존재하지 않는 신곡', code)
            code, h, body = http_req(direct + '/request', method='POST', data={'title': '존재하지 않는 신곡', 'artist': '테스트 가수', 'need_lyrics': True, 'note': ''})
            dup = json.loads(body)
            check('duplicate POST → 200 duplicate', code == 200 and dup.get('duplicate') is True and len(json.loads((rt / 'server' / 'requests.json').read_text(encoding='utf-8'))) == 1, f'{code} {dup}')
            code, h, body = http_req(direct + '/request', method='POST', data=b'{bad', headers={'Content-Type': 'application/json'})
            check('invalid JSON → 400', code == 400, code)
            code, h, body = http_req(direct + '/request', method='POST', data={'title': '', 'artist': '', 'note': ''})
            check('empty title → 400', code == 400, code)
            code, h, body = http_req(direct + '/request', method='POST', data=b'{"title":"' + b'a' * 9000 + b'"}', headers={'Content-Type': 'application/json'})
            check('body > 8KB → 413', code == 413, code)
            code, h, body = http_req(direct + '/request', method='POST', data={'title': 123})
            check('non-string title → 400', code == 400, code)

            # library request list
            page.click('[data-tab="library"]'); page.wait_for_timeout(400)
            check('library shows requests list', page.locator('#libraryReqMount .req-item').count() == 1 and '존재하지 않는 신곡' in page.locator('#libraryReqMount').inner_text())
            page.click('[data-tab="home"]'); page.wait_for_timeout(250)

            # LRC [offset] parser (다음 스티어링: 표준 태그 유지, 수동 미세조정 UI 없음)
            off = page.evaluate("NARI.parseLrc('[ti:x]\\n[offset:+500]\\n[00:01.00]첫 줄\\n[00:02.50]둘째 줄')")
            check('LRC [offset:+500] added (1000→1500, 2500→3000)', off['offset'] == 500 and off['synced'] and off['lines'][0]['time'] == 1500 and off['lines'][1]['time'] == 3000, off)
            off2 = page.evaluate("NARI.parseLrc('[offset:-250]\\n[00:00.10]앞부분')")
            check('LRC negative offset clamps at 0', off2['offset'] == -250 and off2['lines'][0]['time'] == 0, off2)
            check('no manual lyric fine-tune UI', page.locator('text=-0.5s').count() == 0 and page.locator('text=+0.5s').count() == 0)

            # player + lyrics tap + controls + Media Session
            page.click('#trackList .row[data-track="0"]')
            wait_until(page, 'NARI.state().playerOpen')
            page.wait_for_timeout(1400)
            st = page.evaluate('NARI.state()')
            check('full player opens + pure audio playing', st['playerOpen'] and st['playing'] and page.locator('#player').is_visible(), st)
            check('player has synced lyric lines', page.locator('#lyricLines .line[data-time]').count() >= 5, page.locator('#lyricLines .line[data-time]').count())
            check('player foot says pure audio/no MV', '순수 음원' in page.locator('.pfoot').inner_text() and '영상/MV' in page.locator('.pfoot').inner_text())
            page.screenshot(path=str(OUT / 'nari-pwa-A-player.png'))
            ms = page.evaluate("() => ({has: 'mediaSession' in navigator, title: navigator.mediaSession && navigator.mediaSession.metadata && navigator.mediaSession.metadata.title, state: navigator.mediaSession && navigator.mediaSession.playbackState})")
            if ms['has']:
                check('Media Session metadata title/state', ms['title'] == '예시 곡 1' and ms['state'] == 'playing', ms)
            else:
                note.append('mediaSession API not available in headless Chromium; handler wiring skipped')
            # next / prev
            page.click('#nextBtn'); page.wait_for_timeout(450)
            check('next button changes track', page.evaluate('NARI.state().current') == 1 and page.locator('#playerTitle').inner_text() == '예시 곡 2')
            page.click('#prevBtn'); page.wait_for_timeout(450)
            check('prev button returns track', page.evaluate('NARI.state().current') == 0 and page.locator('#playerTitle').inner_text() == '예시 곡 1')
            # full-screen lyrics, then a line tap seeks within the song.
            small_lyric_height = page.locator('#lyricLines').bounding_box()['height']
            page.click('#lyricExpand'); page.wait_for_timeout(200)
            check('full lyrics expand, keeps playback controls', page.evaluate('NARI.state().lyricsExpanded') and not page.locator('#bigArtWrap').is_visible() and page.locator('#playerPlay').is_visible() and page.locator('#lyricLines').bounding_box()['height'] > small_lyric_height)
            target_line = page.locator('#lyricLines .line[data-time="7000"]')
            target_text = target_line.inner_text()
            target_line.click()
            page.wait_for_timeout(350)
            now_text = page.locator('#lyricLines .now').inner_text()
            check('lyric tap seeks + highlights line', target_text in now_text, f'{target_text!r} vs {now_text!r}')
            page.click('#lyricExpand')
            check('lyrics collapse restores album art', not page.evaluate('NARI.state().lyricsExpanded') and page.locator('#bigArtWrap').is_visible())
            page.click('#shuffleBtn'); check('shuffle toggles', page.evaluate('NARI.state().shuffle') is True)
            page.click('#shuffleBtn')
            page.click('#repeatBtn'); r1 = page.evaluate('NARI.state().repeat')
            page.click('#repeatBtn'); r2 = page.evaluate('NARI.state().repeat'); one_visible = page.locator('#repeatOne').is_visible()
            page.click('#repeatBtn'); r3 = page.evaluate('NARI.state().repeat')
            check('repeat cycles off→all→one→off', r1 == 'all' and r2 == 'one' and r3 == 'off' and one_visible, f'{r1}/{r2}/{r3}/{one_visible}')
            page.click('#playerLike'); page.wait_for_timeout(150)
            check('player like toggles', page.evaluate('NARI.state().likes.length') == 2)
            page.click('#playerLike'); page.wait_for_timeout(150)
            page.click('#playerClose'); page.wait_for_timeout(350)
            check('player close returns home', page.evaluate('!NARI.state().playerOpen') and page.locator('#view-home').is_visible())
            # final A home screenshot with eq + liked heart (스크롤 맨 위, 토스트 사라진 뒤)
            page.evaluate("document.querySelector('#homeScroll').scrollTop = 0")
            page.wait_for_timeout(1700)
            page.screenshot(path=str(OUT / 'nari-pwa-A-home.png'))
            check('no browser console errors before offline test', len(console_errors) == 0, console_errors[:5])

            # dynamic cache re-check after API traffic
            urls2 = page.evaluate("""async () => { const c = await caches.open('nari-shell-v2.2.5'); return (await c.keys()).map(r => new URL(r.url).pathname); }""")
            check('dynamic URLs never enter SW cache', not any(('/playlist.json' in u or '/stream/' in u or '/lyrics/' in u or u.endswith('/request') or u.endswith('/requests')) for u in urls2), urls2)

            # offline app shell test
            err_before_offline = len(console_errors)
            ctx.set_offline(True)
            page.reload(wait_until='domcontentloaded')
            wait_until(page, 'window.NARI && window.NARI.state().loaded', 10000)
            page.wait_for_timeout(500)
            off_state = page.evaluate('NARI.state()')
            check('offline: app shell opens from SW cache; chart fetch reports error', off_state['loaded'] and bool(off_state['loadError']) and page.locator('.wordmark').first.is_visible(), off_state)
            ctx.set_offline(False)
            page.reload(wait_until='networkidle')
            wait_until(page, 'window.NARI && window.NARI.state().loaded && !window.NARI.state().loadError', 10000)
            page.wait_for_timeout(300)
            check('online reload recovers chart', page.evaluate('NARI.state().tracks') == 6)
            err_after_offline = len(console_errors)

            # =====================================================================
            # 100+곡 전체 렌더링 + 길게 눌러(450ms) 테마별 순서 편집·저장 (스티어링 추가 요청)
            # =====================================================================
            CHIPS = ['최신가요 TOP100', 'CCM', '발라드', '댄스', '트로트', '힙합/R&B', '인디', 'OST',
                     '드라이브', '운동', '카페', '밤/잠잘때', '출근', '비오는날', '추억 8090']
            OTHERS = [c for c in CHIPS if c not in ('최신가요 TOP100', '발라드', '카페')]
            big = []
            for i in range(1, 101):
                tags = ['최신가요 TOP100', OTHERS[(i - 1) % len(OTHERS)]]
                if i % 5 == 0:
                    tags.append(OTHERS[(i * 3) % len(OTHERS)])
                big.append({'rank': i, 'title': f'TOP 곡 {i:03d}', 'artist': '가수 이름', 'categories': tags,
                            'stream_url': '/stream/example1.mp3', 'lyrics_url': '/lyrics/example1.lrc'})
            for i in range(1, 31):
                big.append({'rank': 100 + i, 'title': f'발라드 곡 {i:03d}', 'artist': '가수 이름',
                            'categories': ['발라드', '카페'],
                            'stream_url': '/stream/example1.mp3', 'lyrics_url': '/lyrics/example1.lrc'})

            def tags_of(t):
                out = []
                for k in ('tags', 'categories', 'category', 'themes', 'theme'):
                    v = t.get(k)
                    if isinstance(v, list): out += v
                    elif isinstance(v, str): out += [x.strip() for x in v.split(',')]
                return out

            def expected_count(chip):
                return sum(1 for t in big if chip in tags_of(t))

            pl_path = rt / 'server' / 'playlist.json'
            orig_playlist = pl_path.read_text(encoding='utf-8')
            pl_path.write_text(json.dumps(big, ensure_ascii=False), encoding='utf-8')

            def long_press(locator, ms=520):
                box = locator.bounding_box()
                cx, cy = box['x'] + box['width'] * 0.42, box['y'] + box['height'] / 2
                page.mouse.move(cx, cy)
                page.mouse.down()
                page.wait_for_timeout(ms)
                page.mouse.up()
                page.wait_for_timeout(260)

            page.reload(wait_until='networkidle')
            wait_until(page, 'window.NARI && window.NARI.state().loaded', 10000)
            page.wait_for_timeout(500)
            check('빅 차트 130곡 로드 (TOP100 100 + 발라드 30, 제한 없음)', page.evaluate('NARI.state().tracks') == 130, page.evaluate('NARI.state().tracks'))

            # 15개 테마 모두: 제한 없이 해당 테마 곡 전체 렌더링
            per_theme = []
            for c in CHIPS:
                page.click(f'[data-chip="{c}"]')
                page.wait_for_timeout(220)
                rows = page.locator('#trackList .row').count()
                cnt_text = page.locator('#chartCount').inner_text().strip()
                per_theme.append((c, expected_count(c), rows, cnt_text))
            theme_ok = all(exp == rows and cnt_text == f'{exp}곡' and exp > 0 for (c, exp, rows, cnt_text) in per_theme)
            check('15개 테마 전체: 테마 곡 수 == 렌더 행 수 (제한 없음, 100곡 포함)', theme_ok and per_theme[0][1] == 100 and per_theme[0][2] == 100, per_theme)

            # TOP100 다시 선택 (현재 chip 은 마지막 테마 → 다른 칩을 누르면 전환)
            page.click('[data-chip="최신가요 TOP100"]')
            page.wait_for_timeout(300)
            check('TOP100 칩 → 100곡 모두 표시', page.locator('#trackList .row').count() == 100 and page.locator('#chartCount').inner_text().strip() == '100곡', page.locator('#chartCount').inner_text())

            # 길게 누르기 → 순서 편집 모드
            first_row = page.locator('#trackList .row').first
            long_press(first_row)
            st = page.evaluate('NARI.state()')
            check('곡 행 길게 누르기(≈450ms) → 순서 편집 모드 진입 (재생 안 됨)', st['editing'] is True and st['playerOpen'] is False and st['orderTheme'] == '최신가요 TOP100' and page.locator('#orderBar').is_visible() and page.locator('#trackList .row.editing').count() == 100, st)
            check('편집 모드 컨트롤: 위·아래 버튼 100개 + 드래그 핸들 100개 + 초기화·완료', page.locator('#trackList .row.editing .mv[data-move="up"]').count() == 100 and page.locator('#trackList .row.editing .mv[data-move="down"]').count() == 100 and page.locator('#trackList .row.editing .drag').count() == 100 and page.locator('#orderDone').is_visible() and page.locator('#orderReset').is_visible() and page.locator('#trackList .row.editing .heart').count() == 0)
            page.wait_for_timeout(2200)   # 토스트 사라진 뒤 편집 모드 스크린샷
            page.screenshot(path=str(OUT / 'nari-pwa-A-order-edit.png'))

            # 아래로 두 번 → TOP 곡 001 이 3번째로
            page.locator('#trackList .row.editing').first.locator('[data-move="down"]').click()
            page.wait_for_timeout(160)
            page.locator('#trackList .row.editing').nth(1).locator('[data-move="down"]').click()
            page.wait_for_timeout(160)
            titles = [page.locator('#trackList .row').nth(i).locator('.title').inner_text() for i in range(4)]
            check('아래로 버튼: 001 → 3번째 (002, 003, 001, 004)', titles == ['TOP 곡 002', 'TOP 곡 003', 'TOP 곡 001', 'TOP 곡 004'], titles)
            order_key = 'nari_order_최신가요 TOP100'
            saved = page.evaluate(f"JSON.parse(localStorage.getItem({json.dumps(order_key)}) || 'null')")
            check('localStorage nari_order_<테마> 즉시 저장 (100키)', isinstance(saved, list) and len(saved) == 100 and saved[:3] == ['top 곡 002|가수 이름', 'top 곡 003|가수 이름', 'top 곡 001|가수 이름'], (saved or [])[:3])

            # 위로 한 번 → 001 이 2번째로
            page.locator('#trackList .row.editing').nth(2).locator('[data-move="up"]').click()
            page.wait_for_timeout(160)
            titles = [page.locator('#trackList .row').nth(i).locator('.title').inner_text() for i in range(3)]
            saved = page.evaluate(f"JSON.parse(localStorage.getItem({json.dumps(order_key)}) || 'null')")
            check('위로 버튼: 001 → 2번째, 저장 갱신', titles == ['TOP 곡 002', 'TOP 곡 001', 'TOP 곡 003'] and saved[:3] == ['top 곡 002|가수 이름', 'top 곡 001|가수 이름', 'top 곡 003|가수 이름'], (titles, (saved or [])[:3]))

            # 다시 아래로 → 002, 003, 001 유지 후 완료
            page.locator('#trackList .row.editing').nth(1).locator('[data-move="down"]').click()
            page.wait_for_timeout(160)
            page.click('#orderDone')
            page.wait_for_timeout(220)
            check('완료 → 편집 모드 종료, 순서 유지', page.evaluate('NARI.state().editing') is False and not page.locator('#orderBar').is_visible() and page.locator('#trackList .row.editing').count() == 0 and 'TOP 곡 002' in page.locator('#trackList .row').first.inner_text())

            # 다시 열어도(새로고침) 사용자 정렬 순서 유지
            page.reload(wait_until='networkidle')
            wait_until(page, 'window.NARI && window.NARI.state().loaded', 10000)
            page.wait_for_timeout(400)
            page.click('[data-chip="최신가요 TOP100"]')
            page.wait_for_timeout(300)
            titles = [page.locator('#trackList .row').nth(i).locator('.title').inner_text() for i in range(3)]
            check('새로고침·다시 열기 후에도 TOP100 사용자 순서 유지 (002, 003, 001)', titles == ['TOP 곡 002', 'TOP 곡 003', 'TOP 곡 001'], titles)

            # 재생 순서도 사용자 정렬 순서를 따름
            page.locator('#trackList .row').first.click()
            wait_until(page, 'NARI.state().playerOpen')
            page.wait_for_timeout(500)
            t0 = page.locator('#playerTitle').inner_text()
            page.click('#nextBtn')
            page.wait_for_timeout(350)
            t1 = page.locator('#playerTitle').inner_text()
            check('재생(다음 곡)도 사용자 정렬 순서 유지 (002 → 003)', t0 == 'TOP 곡 002' and t1 == 'TOP 곡 003', (t0, t1))
            page.click('#playerClose')
            page.wait_for_timeout(300)

            # 초기화 버튼 → 저장 순서 삭제 + 기본 순서 복귀
            long_press(page.locator('#trackList .row').first)
            check('재진입: 길게 누르기로 다시 편집 모드', page.evaluate('NARI.state().editing') is True)
            page.click('#orderReset')
            page.wait_for_timeout(220)
            titles = [page.locator('#trackList .row').nth(i).locator('.title').inner_text() for i in range(3)]
            gone = page.evaluate(f"localStorage.getItem({json.dumps(order_key)})")
            check('초기화 → localStorage 삭제 + 기본 순서(001, 002, 003) 복귀', gone is None and titles == ['TOP 곡 001', 'TOP 곡 002', 'TOP 곡 003'], (gone, titles))
            page.click('#orderDone')
            page.wait_for_timeout(200)

            # 다른 테마(발라드)도: 길게 누르기 → 순서 변경 → 테마별 저장 → 새로고침 유지
            page.click('[data-chip="발라드"]')
            page.wait_for_timeout(300)
            check('발라드 테마: 30곡 전체 표시', page.locator('#trackList .row').count() == 30 and page.locator('#chartCount').inner_text().strip() == '30곡', page.locator('#chartCount').inner_text())
            long_press(page.locator('#trackList .row').first)
            st = page.evaluate('NARI.state()')
            check('발라드 테마도 길게 누르기 → 순서 편집 모드', st['editing'] is True and st['orderTheme'] == '발라드' and page.locator('#trackList .row.editing').count() == 30, st)
            page.locator('#trackList .row.editing').first.locator('[data-move="down"]').click()
            page.wait_for_timeout(180)
            bkey = 'nari_order_발라드'
            bsaved = page.evaluate(f"JSON.parse(localStorage.getItem({json.dumps(bkey)}) || 'null')")
            check('다른 테마(발라드) 별도 키 nari_order_발라드 저장', isinstance(bsaved, list) and len(bsaved) == 30 and bsaved[0] == '발라드 곡 002|가수 이름' and bsaved[1] == '발라드 곡 001|가수 이름', (bsaved or [])[:2])
            check('TOP100 키는 발라드 편집에 영향 없음(삭제된 상태 유지)', page.evaluate(f"localStorage.getItem({json.dumps(order_key)})") is None)
            page.click('#orderDone')
            page.wait_for_timeout(200)
            page.reload(wait_until='networkidle')
            wait_until(page, 'window.NARI && window.NARI.state().loaded', 10000)
            page.wait_for_timeout(400)
            page.click('[data-chip="발라드"]')
            page.wait_for_timeout(300)
            titles = [page.locator('#trackList .row').nth(i).locator('.title').inner_text() for i in range(3)]
            check('발라드 순서 새로고침 후 유지 (002, 001, 003)', titles == ['발라드 곡 002', '발라드 곡 001', '발라드 곡 003'], titles)
            page.click('[data-chip="최신가요 TOP100"]')
            page.wait_for_timeout(250)
            check('TOP100 은 기본 순서 유지 (테마별 독립)', 'TOP 곡 001' in page.locator('#trackList .row').first.inner_text())

            # 칩 전환 시 편집 모드 자동 종료
            long_press(page.locator('#trackList .row').first)
            page.click('[data-chip="카페"]')
            page.wait_for_timeout(260)
            check('다른 칩 선택 시 편집 모드 자동 종료', page.evaluate('NARI.state().editing') is False and not page.locator('#orderBar').is_visible())

            # 원래 6곡 playlist 복원
            pl_path.write_text(orig_playlist, encoding='utf-8')
            page.reload(wait_until='networkidle')
            wait_until(page, 'window.NARI && window.NARI.state().loaded', 10000)
            page.wait_for_timeout(300)
            check('원래 6곡 playlist 복원 후 정상', page.evaluate('NARI.state().tracks') == 6 and page.locator('#trackList .row').count() == 6, page.evaluate('NARI.state().tracks'))
            check('no browser console errors (after order-edit tests, offline egress 제외)', len(console_errors) == err_after_offline, console_errors[err_after_offline:][:5])

            # =====================================================================
            # v2.2: 로컬 MP3 없음 → 공식 YouTube iframe 임베드 / youtube_id 없음 → "영상 ID 연결 전" + "요청함 저장"
            # =====================================================================
            v22_tracks = [
                {'rank': 1, 'title': '로컬 곡', 'artist': '나리', 'categories': ['최신가요 TOP100'],
                 'stream_url': '/stream/example1.mp3', 'lyrics_url': '/lyrics/example1.lrc'},
                {'rank': 2, 'title': '유튜브 곡', 'artist': '나리밴드', 'categories': ['최신가요 TOP100'],
                 'file': 'music/top100-002.mp3', 'lyrics': 'lyrics/top100-002.lrc',
                 'stream_url': '/stream/top100-002.mp3', 'lyrics_url': '/lyrics/top100-002.lrc',
                 'youtube_id': 'GxChUrrY4bc'},
                {'rank': 3, 'title': '준비 중 곡', 'artist': '나리송', 'categories': ['최신가요 TOP100'],
                 'file': 'music/top100-003.mp3', 'lyrics': 'lyrics/top100-003.lrc',
                 'stream_url': '/stream/top100-003.mp3', 'lyrics_url': '/lyrics/top100-003.lrc'},
            ]
            # 테스트 중 외부(YouTube)로 나가는 요청은 작은 stub 으로 대체 — iframe src/표시만 검사
            pl_path.write_text(json.dumps(v22_tracks, ensure_ascii=False), encoding='utf-8')
            page.reload(wait_until='domcontentloaded')
            wait_until(page, 'window.NARI && window.NARI.state().loaded', 10000)
            page.wait_for_timeout(400)
            page.route('https://www.youtube-nocookie.com/**', lambda route: route.fulfill(
                status=200, content_type='text/html', body='<!doctype html><html><body>youtube-stub</body></html>'))
            check('v2.2 playlist 3곡 로드 (로컬 1 · youtube_id 1 · youtube_id 없음 1)', page.evaluate('NARI.state().tracks') == 3, page.evaluate('NARI.state().tracks'))

            # 1) 로컬 MP3 있는 곡 → 기존 <audio> 재생, iframe 없음
            page.click('#trackList .row[data-track="0"]')
            wait_until(page, 'NARI.state().playerOpen')
            page.wait_for_timeout(900)
            st = page.evaluate('NARI.state()')
            check('v2.2 로컬 MP3 있는 곡은 기존 <audio>로 재생 + iframe 없음', st['playing'] and st['mediaCurrent'] == 'local' and page.locator('#ytEmbed iframe').count() == 0 and page.locator('#bigArtWrap').is_visible() and not page.locator('#mediaPending').is_visible(), st)

            # 2) MP3 없음 + youtube_id 있음 → 공식 YouTube iframe 임베드(보이는 16:9)
            page.click('#playerClose'); page.wait_for_timeout(300)
            page.click('#trackList .row[data-track="1"]')
            wait_until(page, "NARI.state().playerOpen && NARI.state().mediaCurrent === 'youtube'", 6000)
            page.wait_for_timeout(600)
            st = page.evaluate('NARI.state()')
            frame = page.locator('#ytEmbed iframe.yt-frame')
            src = frame.get_attribute('src') if frame.count() else ''
            box = frame.bounding_box() if frame.count() else None
            emb_visible = page.locator('#ytEmbed').is_visible()
            check('v2.2 MP3 없음 + youtube_id → 공식 youtube-nocookie iframe 임베드(보이는 16:9)',
                  st['mediaCurrent'] == 'youtube' and frame.count() == 1
                  and src.startswith('https://www.youtube-nocookie.com/embed/GxChUrrY4bc?rel=0&playsinline=1')
                  and emb_visible and box is not None and box['width'] > 200 and 1.6 < (box['width'] / box['height']) < 1.9
                  and not page.locator('#bigArtWrap').is_visible() and not page.locator('#mediaPending').is_visible()
                  and page.locator('a[href*="youtube"]').count() == 0,
                  (st.get('mediaCurrent'), src, box))
            embed_ok = page.evaluate("(() => { const f = document.querySelector('#ytEmbed iframe.yt-frame'); if (!f) return null; return {allow: f.getAttribute('allow') || '', ref: f.getAttribute('referrerpolicy') || '', vis: !!(f.offsetWidth && f.offsetHeight), hidden: f.closest('[hidden]') !== null}; })()")
            check('v2.2 iframe: 보임(숨김 아님) · allowfullscreen/allow · referrerpolicy=strict-origin-when-cross-origin· 외부 이동 링크 없음',
                  embed_ok and embed_ok['vis'] and not embed_ok['hidden'] and 'autoplay' in embed_ok['allow'] and 'encrypted-media' in embed_ok['allow'] and embed_ok['ref'] == 'strict-origin-when-cross-origin'
                  and frame.get_attribute('allowfullscreen') is not None, embed_ok)
            page.screenshot(path=str(OUT / 'nari-v2.2-player-youtube-embed.png'))

            # 3) MP3 없음 + youtube_id 없음 → "음원 준비 중 · 영상 ID 연결 전" + "요청함 저장" 버튼
            page.click('#nextBtn')
            wait_until(page, "NARI.state().playerOpen && NARI.state().mediaCurrent === 'none'", 6000)
            page.wait_for_timeout(400)
            st = page.evaluate('NARI.state()')
            pend_text = page.locator('#mediaPending').inner_text()
            check('v2.2 MP3 없음 + youtube_id 없음 → "음원 준비 중 · 영상 ID 연결 전" + "요청함 저장" 버튼',
                  st['mediaCurrent'] == 'none' and page.locator('#mediaPending').is_visible() and '음원 준비 중' in pend_text and '영상 ID 연결 전' in pend_text
                  and page.locator('#requestSaveBtn').is_visible() and '요청함 저장' in page.locator('#requestSaveBtn').inner_text()
                  and page.locator('#ytEmbed iframe').count() == 0 and not page.locator('#bigArtWrap').is_visible(), (st.get('mediaCurrent'), pend_text))
            page.screenshot(path=str(OUT / 'nari-v2.2-player-pending.png'))

            before_req = page.evaluate('NARI.state().requests')
            page.click('#requestSaveBtn')
            wait_until(page, f'NARI.state().requests === {before_req + 1} && document.querySelector("#requestSaveBtn").disabled', 6000)
            page.wait_for_timeout(250)
            btn_text = page.locator('#requestSaveBtn').inner_text()
            reqs = json.loads((rt / 'server' / 'requests.json').read_text(encoding='utf-8'))
            saved_req = [r for r in reqs if r.get('title') == '준비 중 곡' and r.get('artist') == '나리송']
            check('요청함 저장 버튼 → POST /request 저장 + 버튼 "요청함 저장됨 ✓"',
                  len(saved_req) == 1 and saved_req[0]['status'] == 'pending' and saved_req[0]['need_lyrics'] is False and '요청함 저장됨' in btn_text and page.locator('#requestSaveBtn').is_disabled(),
                  (btn_text, saved_req))
            check('요청함 저장 후 상태 문구 + 중복 저장 방지(버튼 비활성)',
                  '요청함에 저장돼 있어요' in page.locator('#requestSaveStatus').inner_text() and page.locator('#requestSaveBtn').is_disabled())

            # 4) 플레이어를 닫으면 임베드/iframe 을 내려 소리가 계속 나지 않게 한다
            page.click('#playerClose'); page.wait_for_timeout(300)
            check('v2.2 플레이어 닫기 → 임베드 iframe 제거(숨김 재생 방지)', page.locator('#ytEmbed iframe').count() == 0, page.locator('#ytEmbed iframe').count())

            browser.close()
    finally:
        try:
            proxy.shutdown()
        except Exception:
            pass
        app_proc.terminate()
        try:
            out = app_proc.communicate(timeout=2)[0]
        except Exception:
            app_proc.kill(); out = ''
        shutil.rmtree(rt, ignore_errors=True)

    summary = {'total': len(results), 'passed': sum(1 for r in results if r['ok']), 'failed': len(errors), 'errors': errors, 'notes': note, 'results': results}
    (SRC / 'tests' / 'verify-report.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    print('\n==== SUMMARY ====')
    print(f"{summary['passed']}/{summary['total']} passed, {summary['failed']} failed")
    if errors:
        print('FAILED:')
        for e in errors:
            print(' -', e)
        sys.exit(1)


if __name__ == '__main__':
    main()
