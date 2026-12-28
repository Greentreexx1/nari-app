#!/usr/bin/env python3
"""NARI (나리) v2.2 — PWA + 개인 음악 스트리밍 서버 (단일 파일).

v2.2
- CSP frame-src 로 공식 YouTube 임베드(https://www.youtube-nocookie.com, https://www.youtube.com)만 허용
  (로컬 MP3가 아직 없는 곡을 앱 안 16:9 공식 플레이어로 들을 수 있게. 추출·다운로드·광고 우회 없음)
- Referrer-Policy: strict-origin-when-cross-origin — 교차 출처(YouTube)에는 origin만 전달되어
  /nari/<TOKEN>/ 경로(토큰)는 노출되지 않는다.

새 기능 (v2.1)
- GET  /                 또는 /index.html : NARI PWA 앱(index.html) 서빙
- GET  /manifest.json /sw.js /app.css /app.js /icon-*.png /fonts/PretendardVariable.woff2 : PWA 앱 셸 정적 서빙
- GET  /playlist.json    : 기존과 동일한 JSON (기존 APK v1.4/v2.0 100% 호환)
- GET  /stream/<파일명>  : music/ 폴더의 mp3 (Range 지원, 탐색 가능)
- GET  /lyrics/<파일명>  : lyrics/ 폴더의 .lrc/.txt
- GET  /requests         : 추가 요청 목록 (읽기 전용)
- POST /request          : {"title","artist","need_lyrics","note"} → requests.json 대기열 저장

주의
- 이 서버는 유튜브·멜론 등 외부에서 음원이나 가사를 내려받거나 추출하지 않는다.
  /request 는 '대기열 메모'만 저장한다. 운영자가 직접 소유한 MP3 / 합법 CC 음원과
  .lrc 를 music/ · lyrics/ 에 넣으면 차트에 반영된다.
- 앱 셸과 API 는 모두 상대 경로(./)를 쓰므로 Nginx 의 /nari/<TOKEN>/ 아래에서 그대로 동작한다.
  서버는 토큰이나 외부 주소를 출력/노출하지 않는다.

사용법
  python3 server.py [포트]        (기본 8793)
  - 로컬 테스트: NARI_HOST=127.0.0.1 python3 server.py 8793
  - AWS: /srv/nari/server/server.py, /srv/nari/web/*, NARI_HOST=127.0.0.1 NARI_WEB=/srv/nari/web
환경변수
  NARI_HOST      바인딩 주소 (기본 127.0.0.1)
  NARI_WEB       PWA 정적 폴더 (기본: server.py 상위 폴더의 web/)
  NARI_MUSIC     음원 폴더 (기본: server.py 옆 music/ — 상위 폴더에만 있으면 그곳. AWS=/srv/nari/music)
  NARI_LYRICS    가사 폴더 (기본: server.py 옆 lyrics/ — 상위 폴더에만 있으면 그곳. AWS=/srv/nari/lyrics)
  NARI_PLAYLIST  playlist.json 경로 (기본: server.py 옆 playlist.json)
  NARI_REQUESTS  요청 저장 파일 (기본: <server.py 폴더>/requests.json)
"""
import json
import os
import re
import sys
import threading
from datetime import datetime, timezone, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlparse

BASE = os.path.dirname(os.path.abspath(__file__))
PARENT = os.path.dirname(BASE)


def _resolve_dir(env_key, folder):
    """music/·lyrics/ 폴더 결정.
    - NARI_MUSIC / NARI_LYRICS 환경변수 우선
    - AWS 배치(/srv/nari/server/server.py + /srv/nari/music)처럼 상위 폴더에만 있으면 상위를 쓴다
    - 로컬 개발(server/music)처럼 server.py 옆에 있으면 그곳을 쓴다
    """
    env = os.environ.get(env_key)
    if env:
        return env
    parent_dir = os.path.join(PARENT, folder)
    here_dir = os.path.join(BASE, folder)
    if os.path.isdir(parent_dir) and not os.path.isdir(here_dir):
        return parent_dir
    return here_dir


MUSIC_DIR = _resolve_dir("NARI_MUSIC", "music")
LYRICS_DIR = _resolve_dir("NARI_LYRICS", "lyrics")
PLAYLIST_FILE = os.environ.get("NARI_PLAYLIST", os.path.join(BASE, "playlist.json"))
REQUESTS_FILE = os.environ.get("NARI_REQUESTS", os.path.join(BASE, "requests.json"))
WEB_DIR = os.environ.get("NARI_WEB", os.path.abspath(os.path.join(BASE, "..", "web")))
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else int(os.environ.get("NARI_PORT", "8793"))
HOST = os.environ.get("NARI_HOST", "127.0.0.1")

MAX_BODY = 8192          # 요청 본문 최대 8KB
MAX_TITLE = 120
MAX_ARTIST = 80
MAX_NOTE = 300
MAX_REQUESTS = 500
KST = timezone(timedelta(hours=9))

# 앱 셸: 정확한 경로만 허용 (경로 탈출·임의 파일 열람 차단)
STATIC_ROUTES = {
    "/": ("index.html", "text/html; charset=utf-8", "no-cache"),
    "/index.html": ("index.html", "text/html; charset=utf-8", "no-cache"),
    "/manifest.json": ("manifest.json", "application/manifest+json; charset=utf-8", "no-cache"),
    "/sw.js": ("sw.js", "text/javascript; charset=utf-8", "no-store, no-cache, must-revalidate"),
    "/app.css": ("app.css", "text/css; charset=utf-8", "no-cache"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8", "no-cache"),
    "/fonts/PretendardVariable.woff2": ("fonts/PretendardVariable.woff2", "font/woff2", "public, max-age=604800"),
    "/fonts/OFL.txt": ("fonts/OFL.txt", "text/plain; charset=utf-8", "public, max-age=604800"),
    "/icon-192.png": ("icon-192.png", "image/png", "public, max-age=3600"),
    "/icon-512.png": ("icon-512.png", "image/png", "public, max-age=3600"),
    "/icon-512-maskable.png": ("icon-512-maskable.png", "image/png", "public, max-age=3600"),
    "/favicon.ico": ("icon-192.png", "image/png", "public, max-age=3600"),
}
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
       "font-src 'self'; img-src 'self' data: https://image.genie.co.kr https://cdnimg.melon.co.kr; media-src 'self'; connect-src 'self'; manifest-src 'self'; "
       "frame-src https://www.youtube-nocookie.com https://www.youtube.com; "
       "worker-src 'self'; frame-ancestors 'none'; base-uri 'self'")

_req_lock = threading.Lock()


def safe_file(root, name):
    """root 안의 실제 파일만 반환. '..', 절대경로, 심볼릭 링크 탈출은 None."""
    if not name or "\x00" in name:
        return None
    try:
        root_real = os.path.realpath(root)
        full = os.path.realpath(os.path.join(root_real, name))
        if os.path.commonpath([root_real, full]) != root_real:
            return None
        if not os.path.isfile(full):
            return None
        return full
    except (ValueError, OSError):
        return None


def auto_playlist():
    tracks = []
    if os.path.isdir(MUSIC_DIR):
        for i, name in enumerate(sorted(os.listdir(MUSIC_DIR)), start=1):
            if name.lower().endswith(".mp3"):
                title = os.path.splitext(name)[0]
                track = {"rank": i, "title": title, "artist": "", "stream_url": "/stream/" + name}
                lrc = title + ".lrc"
                if os.path.isfile(os.path.join(LYRICS_DIR, lrc)):
                    track["lyrics_url"] = "/lyrics/" + lrc
                tracks.append(track)
    return tracks


def clean_text(value, max_len):
    """제어문자 제거 + 공백 정리 + 길이 제한. 문자열이 아니면 None."""
    if value is None:
        return ""
    if not isinstance(value, str):
        return None
    s = re.sub(r"[\x00-\x1f\x7f]+", " ", value)
    s = re.sub(r"\s+", " ", s).strip()
    if len(s) > max_len:
        s = s[:max_len].rstrip()
    return s


def load_requests():
    if not os.path.isfile(REQUESTS_FILE):
        return []
    try:
        with open(REQUESTS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            data = data.get("requests", [])
        if not isinstance(data, list):
            return []
        out = []
        for item in data:
            if isinstance(item, dict) and isinstance(item.get("title"), str):
                out.append(item)
        return out
    except Exception:
        return []


def save_requests(items):
    """원자적 저장: 같은 폴더의 임시 파일에 쓴 뒤 os.replace."""
    folder = os.path.dirname(REQUESTS_FILE)
    if folder and not os.path.isdir(folder):
        os.makedirs(folder, exist_ok=True)
    tmp = REQUESTS_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, REQUESTS_FILE)


def now_iso():
    return datetime.now(KST).isoformat(timespec="seconds")


class Handler(BaseHTTPRequestHandler):
    server_version = "NariServer/2.2"
    sys_version = ""
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        # 요청 본문·제목은 로그에 남기지 않는다(개인 정보 최소화)
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    # ---------- helpers ----------
    def _security_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Robots-Tag", "noindex, nofollow")
        # 교차 출처(YouTube iframe)에는 origin만 전달 → /nari/<TOKEN>/ 경로(토큰) 비노출
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")

    def send_json(self, code, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self._security_headers()
        self.end_headers()
        self.wfile.write(body)

    def send_error_json(self, code, message):
        self.send_json(code, {"ok": False, "error": message})

    def send_simple(self, code, content_type, body, cache_control):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache_control)
        self._security_headers()
        if content_type.startswith("text/html"):
            self.send_header("Content-Security-Policy", CSP)
            self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(body)

    # ---------- GET ----------
    def do_GET(self):
        path = unquote(urlparse(self.path).path)
        if path in STATIC_ROUTES:
            self.send_static(path)
        elif path == "/playlist.json":
            self.send_playlist()
        elif path == "/requests":
            self.handle_requests_list()
        elif path.startswith("/stream/"):
            self.send_stream(path[len("/stream/"):])
        elif path.startswith("/lyrics/"):
            self.send_lyrics(path[len("/lyrics/"):])
        else:
            self.send_error_json(404, "not found")

    def send_static(self, route):
        filename, content_type, cache_control = STATIC_ROUTES[route]
        full = safe_file(WEB_DIR, filename)
        if not full:
            self.send_error_json(404, "app shell file not found")
            return
        try:
            with open(full, "rb") as f:
                body = f.read()
        except OSError:
            self.send_error_json(404, "not found")
            return
        if filename == "sw.js":
            # 서비스 워커는 항상 최신본을 검사하도록
            cache_control = "no-store, no-cache, must-revalidate"
        self.send_simple(200, content_type, body, cache_control)

    def send_playlist(self):
        if os.path.isfile(PLAYLIST_FILE):
            with open(PLAYLIST_FILE, "rb") as f:
                body = f.read()
        else:
            body = json.dumps(auto_playlist(), ensure_ascii=False).encode("utf-8")
        self.send_simple(200, "application/json; charset=utf-8", body, "no-store")

    def handle_requests_list(self):
        with _req_lock:
            items = load_requests()
        self.send_json(200, items)

    def send_lyrics(self, name):
        name = os.path.basename(name)
        if not name.lower().endswith((".lrc", ".txt")):
            self.send_error_json(404, "not found")
            return
        full = safe_file(LYRICS_DIR, name)
        if not full:
            self.send_error_json(404, "not found")
            return
        with open(full, "rb") as f:
            body = f.read()
        self.send_simple(200, "text/plain; charset=utf-8", body, "no-store")

    def send_stream(self, name):
        # 경로 탈출 방지: 파일명만 허용 + realpath 확인
        name = os.path.basename(name)
        if not name.lower().endswith(".mp3"):
            self.send_error_json(404, "not found")
            return
        full = safe_file(MUSIC_DIR, name)
        if not full:
            self.send_error_json(404, "not found")
            return
        size = os.path.getsize(full)
        start, end = 0, size - 1
        range_header = self.headers.get("Range", "")
        m = re.match(r"bytes=(\d*)-(\d*)", range_header)
        partial = False
        if m and (m.group(1) or m.group(2)):
            if m.group(1):
                start = int(m.group(1))
            if m.group(2):
                end = min(int(m.group(2)), size - 1)
            if start > end or start >= size:
                self.send_response(416)
                self.send_header("Content-Range", "bytes */%d" % size)
                self._security_headers()
                self.end_headers()
                return
            partial = True
        length = end - start + 1
        self.send_response(206 if partial else 200)
        self.send_header("Content-Type", "audio/mpeg")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-store")
        if partial:
            self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, size))
        self._security_headers()
        self.end_headers()
        with open(full, "rb") as f:
            f.seek(start)
            remaining = length
            while remaining > 0:
                chunk = f.read(min(65536, remaining))
                if not chunk:
                    break
                try:
                    self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError):
                    break
                remaining -= len(chunk)

    # ---------- POST ----------
    def do_POST(self):
        path = unquote(urlparse(self.path).path)
        if path != "/request":
            self.send_error_json(404, "not found")
            return
        self.handle_request_create()

    def _read_body(self):
        """Content-Length 검증 후 본문 반환. 실패하면 None (응답은 이미 전송)."""
        cl = self.headers.get("Content-Length")
        if cl is None:
            self.send_error_json(411, "Content-Length required")
            self.close_connection = True
            return None
        try:
            length = int(cl)
        except ValueError:
            self.send_error_json(400, "invalid Content-Length")
            self.close_connection = True
            return None
        if length <= 0:
            self.send_error_json(400, "empty body")
            self.close_connection = True
            return None
        if length > MAX_BODY:
            self.send_error_json(413, "body too large (max 8192 bytes)")
            self.close_connection = True
            return None
        try:
            raw = self.rfile.read(length)
        except Exception:
            self.close_connection = True
            return None
        if len(raw) != length:
            self.send_error_json(400, "incomplete body")
            self.close_connection = True
            return None
        return raw

    def handle_request_create(self):
        raw = self._read_body()
        if raw is None:
            return
        try:
            data = json.loads(raw.decode("utf-8"))
        except Exception:
            self.send_error_json(400, "invalid JSON")
            return
        if not isinstance(data, dict):
            self.send_error_json(400, "JSON object expected")
            return

        title = clean_text(data.get("title"), MAX_TITLE)
        artist = clean_text(data.get("artist", ""), MAX_ARTIST)
        note = clean_text(data.get("note", ""), MAX_NOTE)
        need_lyrics = data.get("need_lyrics", False)
        if isinstance(need_lyrics, str):
            need_lyrics = need_lyrics.strip().lower() in ("1", "true", "yes", "y", "on")
        need_lyrics = bool(need_lyrics)

        if title is None or artist is None or note is None:
            self.send_error_json(400, "text fields must be strings")
            return
        if not title:
            self.send_error_json(400, "title is required")
            return

        with _req_lock:
            items = load_requests()
            # 같은 곡(제목+가수)의 대기 중 요청이 이미 있으면 중복 저장하지 않는다
            for existing in items:
                if (str(existing.get("title", "")).strip().lower() == title.lower()
                        and str(existing.get("artist", "")).strip().lower() == artist.lower()
                        and str(existing.get("status", "pending")) == "pending"):
                    self.send_json(200, {"ok": True, "duplicate": True, "request": existing})
                    return
            if len(items) >= MAX_REQUESTS:
                # 상한 초과: 완료된 요청을 먼저 정리하고, 그래도 가득 차면 거절
                items = [it for it in items if str(it.get("status", "pending")) != "done"]
                if len(items) >= MAX_REQUESTS:
                    self.send_error_json(429, "request queue is full")
                    return
            new_id = 1
            for it in items:
                try:
                    new_id = max(new_id, int(it.get("id", 0)) + 1)
                except Exception:
                    pass
            entry = {
                "id": new_id,
                "title": title,
                "artist": artist,
                "need_lyrics": need_lyrics,
                "note": note,
                "status": "pending",
                "created_at": now_iso(),
            }
            items.append(entry)
            try:
                save_requests(items)
            except Exception:
                self.send_error_json(500, "cannot save request (check write permission)")
                return
        self.send_json(201, {"ok": True, "request": entry})


if __name__ == "__main__":
    os.makedirs(MUSIC_DIR, exist_ok=True)
    os.makedirs(LYRICS_DIR, exist_ok=True)
    print("NARI server v2.2 PWA: http://%s:%d  (app / · playlist /playlist.json · 요청 /request, /requests)" % (HOST, PORT))
    print("  web: %s" % WEB_DIR)
    print("  music: %s" % MUSIC_DIR)
    print("  requests: %s" % REQUESTS_FILE)
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
