#!/usr/bin/env bash
# ==============================================================================
# NARI v2.2 — AWS thejoeun-main-01 원클릭 설치 · 갱신 스크립트
#
#   sudo bash scripts/install-or-update.sh                 # 설치/갱신 1회
#   sudo bash scripts/install-or-update.sh --dry-run       # 점검만 (변경 없음)
#   sudo bash scripts/install-or-update.sh --enable-timer 30   # 30분 자동 pull 타이머 등록
#
# 원칙
#  - /srv/nari/music/ · /srv/nari/lyrics/ · /srv/nari/server/requests.json · /srv/nari/.secret_path
#    는 절대 삭제·덮어쓰지 않는다 (전/후 지문을 비교해, 달라졌으면 즉시 롤백).
#  - 바뀌는 것은 web/ · server/server.py · server/playlist.json 뿐.
#  - padota / thejoeungolf 서비스·설정은 건드리지 않으며, 전/후 활성 상태를 비교해 검증한다.
#  - 비밀 토큰(/srv/nari/.secret_path, /root/nari_url.txt)은 화면에 출력하지 않는다.
#  - nginx 는 /nari/<TOKEN>/ location 의 limit_except 만 점검·갱신하고,
#    nginx -t 실패 시 백업으로 즉시 롤백한다.
# ==============================================================================
set -Eeuo pipefail
umask 022

NARI_ROOT="${NARI_ROOT:-/srv/nari}"
APP_UNIT="${NARI_APP_UNIT:-nari}"
APP_HOST="${NARI_APP_HOST:-127.0.0.1}"
APP_PORT="${NARI_APP_PORT:-8793}"
APP_USER="${NARI_APP_USER:-nari}"
NGINX_DIRS="${NARI_NGINX_DIRS:-/etc/nginx/sites-enabled /etc/nginx/conf.d /etc/nginx/sites-available}"
AUTO_SRC="${NARI_AUTO_SRC:-/opt/nari-app}"
GH_TOKEN_FILE="${NARI_GH_TOKEN_FILE:-/etc/nari-app/github.token}"
TOKEN_FILE="$NARI_ROOT/.secret_path"
URL_FILE="${NARI_URL_FILE:-/root/nari_url.txt}"
BACKUP_ROOT="$NARI_ROOT/backups"
SKIP_SERVICE="${NARI_SKIP_SERVICE:-0}"
SKIP_NGINX="${NARI_SKIP_NGINX:-0}"

DRY_RUN=0
QUIET=0
DO_PULL=0
ENABLE_TIMER=0
TIMER_MIN=30
STAMP="$(date +%Y%m%d-%H%M%S)"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SRC_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

# 보호 대상 — 이 네 가지는 절대 지우거나 덮어쓰지 않는다.
PROT_PATHS=(
  "$NARI_ROOT/music"
  "$NARI_ROOT/lyrics"
  "$NARI_ROOT/server/requests.json"
  "$NARI_ROOT/.secret_path"
)

log()  { [ "$QUIET" = 1 ] || echo "[nari] $*"; }
ok()   { [ "$QUIET" = 1 ] || echo "[nari] OK  $*"; }
warn() { echo "[nari] WARN $*" >&2; }
die()  { echo "[nari] FAIL $*" >&2; exit 1; }

usage() {
  sed -n '2,20p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
}

while [ $# -gt 0 ]; do
  case "$1" in
    --source)       [ $# -ge 2 ] || die "--source 값이 필요합니다"; SRC_DIR="$(cd "$2" && pwd)"; shift 2 ;;
    --auto-pull)    DO_PULL=1; shift ;;
    --enable-timer) ENABLE_TIMER=1
                    if [ $# -ge 2 ] && [[ "$2" =~ ^[0-9]+$ ]]; then TIMER_MIN="$2"; shift; fi
                    shift ;;
    --timer-minutes) TIMER_MIN="$2"; shift 2 ;;
    --dry-run)      DRY_RUN=1; shift ;;
    --no-nginx)     SKIP_NGINX=1; shift ;;
    --quiet)        QUIET=1; shift ;;
    -h|--help)      usage; exit 0 ;;
    *)              die "알 수 없는 옵션: $1 (도움말: --help)" ;;
  esac
done

if [ "$TIMER_MIN" -lt 5 ] || [ "$TIMER_MIN" -gt 60 ]; then
  TIMER_MIN=30
fi

# ---- 0. root 확인 (로컬 샌드박스 테스트 NARI_SKIP_SERVICE=1 일 때만 예외) --------
if [ "$(id -u)" != 0 ] && [ "$SKIP_SERVICE" != 1 ]; then
  die "sudo 로 실행해 주세요:  sudo bash $0"
fi

TMPD="$(mktemp -d)"
trap 'rm -rf "$TMPD"' EXIT

# ---- 1. 소스 점검 -------------------------------------------------------------
for f in web/index.html web/app.js web/app.css web/manifest.json web/sw.js \
         server/server.py data/playlist.json scripts/install-or-update.sh; do
  [ -f "$SRC_DIR/$f" ] || die "소스 파일 누락: $SRC_DIR/$f"
done
[ -d "$NARI_ROOT" ] || die "$NARI_ROOT 가 없습니다 — NARI 기본 배포(v2.0/v2.1)가 먼저 되어 있어야 합니다."
[ -f "$NARI_ROOT/server/server.py" ] || die "$NARI_ROOT/server/server.py 가 없습니다 — 기존 NARI 배포를 확인해 주세요."

NEW_COUNT="$(python3 -c 'import json,sys; d=json.load(open(sys.argv[1],encoding="utf-8")); print(len(d) if isinstance(d,list) else len(d.get("tracks",[])))' "$SRC_DIR/data/playlist.json")"
[ "${NEW_COUNT:-0}" -ge 1 ] || die "data/playlist.json 이 비어 있습니다."
log "소스: $SRC_DIR (playlist ${NEW_COUNT}곡) → 대상: $NARI_ROOT"

# ---- 2. (선택) --auto-pull ----------------------------------------------------
if [ "$DO_PULL" = 1 ]; then
  if [ -d "$AUTO_SRC/.git" ]; then
    log "git pull --ff-only ($AUTO_SRC)"
    export GIT_TERMINAL_PROMPT=0
    if [ -s "$GH_TOKEN_FILE" ]; then
      # git credential helper (임시 700 파일) — 토큰 값은 출력하지 않는다
      cred_tmp="$TMPD/git-cred"
      printf '#!/usr/bin/env bash\n[ "${1:-}" = get ] || exit 0\n[ -s %q ] || exit 0\necho username=x-access-token\necho "password=$(cat %q)"\n' "$GH_TOKEN_FILE" "$GH_TOKEN_FILE" > "$cred_tmp"
      chmod 700 "$cred_tmp"
      git -C "$AUTO_SRC" -c "credential.helper=$cred_tmp" pull --ff-only || warn "git pull 실패 — 현재 체크아웃으로 계속합니다"
    else
      git -C "$AUTO_SRC" pull --ff-only || warn "git pull 실패(토큰 파일 없음) — 현재 체크아웃으로 계속합니다"
    fi
    SRC_DIR="$AUTO_SRC"
  else
    warn "--auto-pull: $AUTO_SRC 가 git 체크아웃이 아니어서 건너뜁니다"
  fi
fi

# ---- 3. 보호 대상 · 서비스 지문 스냅샷 -----------------------------------------
snapshot_protected() {
  local out="$1" p
  : > "$out"
  for p in "${PROT_PATHS[@]}"; do
    if [ -d "$p" ]; then
      local files_sum nfiles
      files_sum="$(find "$p" -xdev -type f -printf '%p %s %T@\n' 2>/dev/null | LC_ALL=C sort | sha256sum | awk '{print $1}')"
      nfiles="$(find "$p" -xdev -type f 2>/dev/null | wc -l | tr -d ' ')"
      echo "DIR  $p  $files_sum  files=$nfiles" >> "$out"
    elif [ -f "$p" ]; then
      echo "FILE $p  $(sha256sum "$p" | awk '{print $1}')  size=$(stat -c%s "$p")" >> "$out"
    else
      echo "NONE $p" >> "$out"
    fi
  done
}

snapshot_services() {
  local out="$1" u units
  : > "$out"
  if [ "$SKIP_SERVICE" = 1 ]; then echo "SKIP" >> "$out"; return 0; fi
  units="$(systemctl list-units --type=service --all --no-legend --no-pager 2>/dev/null | awk '{print $1}' | grep -E '(padota|joeun)' | LC_ALL=C sort || true)"
  for u in $units; do
    echo "$u $(systemctl is-active "$u" 2>/dev/null || true)" >> "$out"
  done
  echo "nginx $(systemctl is-active nginx 2>/dev/null || true)" >> "$out"
}

snapshot_nginx() {
  local out="$1" f
  : > "$out"
  for f in $(ls /etc/nginx/nginx.conf 2>/dev/null || true); do
    [ -f "$f" ] && echo "$(sha256sum "$f" | awk '{print $1}') $f" >> "$out"
  done
}

snapshot_protected "$TMPD/protected.before"
snapshot_services "$TMPD/services.before"
snapshot_nginx "$TMPD/nginx.before"

log "보호 대상 스냅샷:"
while IFS= read -r line; do log "  $line"; done < "$TMPD/protected.before"

if [ "$DRY_RUN" = 1 ]; then
  ok "dry-run: 아무것도 바꾸지 않고 종료했습니다. (실제 적용: sudo bash $0)"
  exit 0
fi

# ---- 4. 백업 ------------------------------------------------------------------
BACKUP_DIR="$BACKUP_ROOT/$STAMP"
mkdir -p "$BACKUP_DIR/web" "$BACKUP_DIR/server"
[ -f "$NARI_ROOT/server/server.py" ] && cp -a "$NARI_ROOT/server/server.py" "$BACKUP_DIR/server/server.py"
[ -f "$NARI_ROOT/server/playlist.json" ] && cp -a "$NARI_ROOT/server/playlist.json" "$BACKUP_DIR/server/playlist.json"
if [ -d "$NARI_ROOT/web" ]; then cp -a "$NARI_ROOT/web/." "$BACKUP_DIR/web/" 2>/dev/null || true; fi
chmod -R go-rwx "$BACKUP_DIR" 2>/dev/null || true
log "백업: $BACKUP_DIR"

# ---- 5. 원자적 파일 반영 도우미 -------------------------------------------------
atomic_install() {   # src dst mode
  local src="$1" dst="$2" mode="$3" tmp
  tmp="$(dirname "$dst")/.$(basename "$dst").new.$$"
  install -m "$mode" "$src" "$tmp"
  if id "$APP_USER" >/dev/null 2>&1; then chown "$APP_USER" "$tmp" 2>/dev/null || true; fi
  mv -f "$tmp" "$dst"
}

install_web_tree() {  # from_dir
  local from="$1" rel
  mkdir -p "$NARI_ROOT/web"
  while IFS= read -r rel; do
    rel="${rel#./}"
    mkdir -p "$NARI_ROOT/web/$(dirname "$rel")"
    atomic_install "$from/$rel" "$NARI_ROOT/web/$rel" 0644
  done < <(cd "$from" && find . -type f | LC_ALL=C sort)
}

rollback() {
  warn "롤백: 백업($BACKUP_DIR)으로 이전 버전을 되돌립니다"
  if [ -f "$BACKUP_DIR/server/server.py" ]; then atomic_install "$BACKUP_DIR/server/server.py" "$NARI_ROOT/server/server.py" 0644; fi
  if [ -f "$BACKUP_DIR/server/playlist.json" ]; then atomic_install "$BACKUP_DIR/server/playlist.json" "$NARI_ROOT/server/playlist.json" 0644; fi
  if [ -d "$BACKUP_DIR/web" ]; then install_web_tree "$BACKUP_DIR/web" || true; fi
  if [ "$SKIP_SERVICE" != 1 ]; then
    systemctl restart "$APP_UNIT" 2>/dev/null || true
    sleep 1
  fi
}

apply_files() {
  log "web/ 반영 ($(cd "$SRC_DIR/web" && find . -type f | wc -l | tr -d ' ') files)"
  install_web_tree "$SRC_DIR/web"
  atomic_install "$SRC_DIR/server/server.py" "$NARI_ROOT/server/server.py" 0644
  atomic_install "$SRC_DIR/data/playlist.json" "$NARI_ROOT/server/playlist.json" 0644
  ok "web/ · server/server.py · server/playlist.json 반영 완료 (music/ lyrics/ requests.json .secret_path 미변경)"
}

# ---- 6. systemd override 보강 (환경 변수만, 기존 값은 유지) ---------------------
ensure_override() {
  [ "$SKIP_SERVICE" = 1 ] && return 0
  local dir="/etc/systemd/system/${APP_UNIT}.service.d"
  local file="$dir/override.conf"
  local -a want=(
    "Environment=NARI_HOST=$APP_HOST"
    "Environment=NARI_WEB=$NARI_ROOT/web"
    "Environment=NARI_REQUESTS=$NARI_ROOT/server/requests.json"
    "Environment=NARI_MUSIC=$NARI_ROOT/music"
    "Environment=NARI_LYRICS=$NARI_ROOT/lyrics"
    "ReadWritePaths=$NARI_ROOT/server"
  )
  local -a need=()
  local line
  if [ ! -f "$file" ]; then
    mkdir -p "$dir"
    {
      echo "[Service]"
      for line in "${want[@]}"; do echo "$line"; done
    } > "$file"
    chmod 644 "$file"
    log "systemd override 생성: $file"
  else
    for line in "${want[@]}"; do
      grep -qsxF "$line" "$file" || need+=("$line")
    done
    if [ "${#need[@]}" -gt 0 ]; then
      cp -a "$file" "$BACKUP_DIR/override.conf"
      if ! grep -qs '^\[Service\]' "$file"; then echo "[Service]" >> "$file"; fi
      for line in "${need[@]}"; do echo "$line" >> "$file"; done
      log "systemd override 보강: ${#need[@]}개 항목 추가"
    fi
  fi
  systemctl daemon-reload
}

# ---- 7. nginx: /nari/<TOKEN>/ location 의 limit_except GET POST 점검·갱신 --------
NGINX_RESULT="skipped"
nginx_edit_block() {   # file token  → exit 0 이미 OK / 10 수정됨 / 4 수동 필요 / 2,3 찾기 실패
  python3 - "$1" "$2" <<'PY'
import re, sys
path, token = sys.argv[1], sys.argv[2]
src = open(path, encoding='utf-8').read()
lines = src.splitlines(keepends=True)
pat = re.compile(r'^\s*location\s+(\^~\s+)?/nari/' + re.escape(token) + r'/(\s*)\{')
idx = None
for i, ln in enumerate(lines):
    if pat.search(ln):
        idx = i
        break
if idx is None:
    print("NOT_FOUND"); sys.exit(2)
depth = 0
end = None
for j in range(idx, len(lines)):
    depth += lines[j].count('{') - lines[j].count('}')
    if depth <= 0 and '{' in ''.join(lines[idx:j + 1]):
        end = j
        break
if end is None:
    print("UNCLOSED"); sys.exit(3)
block = lines[idx:end + 1]
le_idx, le_methods = None, None
for k, ln in enumerate(block):
    m = re.search(r'limit_except\s+([A-Za-z ]+?)\s*\{', ln)
    if m:
        le_idx, le_methods = k, m.group(1).split()
        break
if le_methods is None:
    indent = re.match(r'^(\s*)', lines[idx]).group(1) + '    '
    block.insert(1, indent + 'limit_except GET POST { deny all; }\n')
    print("ADDED_LIMIT_EXCEPT")
    lines[idx:end + 1] = block
    open(path, 'w', encoding='utf-8').write(''.join(lines))
    sys.exit(10)
if 'POST' in le_methods and 'GET' in le_methods:
    print("OK_GET_POST"); sys.exit(0)
if le_methods == ['GET']:
    if not any('deny all' in l for l in block[le_idx:le_idx + 3]):
        print("UNEXPECTED_LIMIT_EXCEPT"); sys.exit(4)
    ind = re.match(r'^(\s*)', block[le_idx]).group(1)
    block[le_idx] = ind + 'limit_except GET POST { deny all; }\n'
    print("UPDATED_GET_TO_GET_POST")
    lines[idx:end + 1] = block
    open(path, 'w', encoding='utf-8').write(''.join(lines))
    sys.exit(10)
print("NEEDS_MANUAL:" + ",".join(le_methods)); sys.exit(4)
PY
}

ensure_nginx_post() {
  [ "$SKIP_NGINX" = 1 ] && { warn "nginx 점검 건너뜀(--no-nginx)"; return 0; }
  local token=""
  if [ -f "$TOKEN_FILE" ]; then token="$(tr -d ' \r\n' < "$TOKEN_FILE")"; fi
  if [ -z "$token" ] && [ -f "$URL_FILE" ]; then
    token="$(sed -n 's#.*/nari/\([A-Za-z0-9_-]\{8,\}\)/\{0,1\}$#\1#p' "$URL_FILE" | head -1 | tr -d ' \r\n')"
  fi
  if [ -z "$token" ] || ! [[ "$token" =~ ^[A-Za-z0-9_-]+$ ]]; then
    warn "비밀 경로 토큰을 읽지 못해 nginx 자동 점검을 건너뜁니다(수동 확인 필요)"
    NGINX_RESULT="manual_token_missing"
    return 0
  fi
  local -a files=()
  while IFS= read -r f; do [ -n "$f" ] && files+=("$f"); done < <(
    grep -rlE "location[[:space:]]+(\^~[[:space:]]+)?/nari/$token/" $NGINX_DIRS 2>/dev/null \
      | while IFS= read -r p; do readlink -f "$p"; done | LC_ALL=C sort -u | grep -vE '\.(bak|nari-bak)' || true
  )
  if [ "${#files[@]}" -eq 0 ]; then
    warn "nginx 에서 /nari/<TOKEN>/ location 블록을 찾지 못했습니다 (수동 확인 필요)"
    NGINX_RESULT="manual_block_missing"
    return 0
  fi
  local f real rc out backup
  for f in "${files[@]}"; do
    real="$(readlink -f "$f")"
    backup="${real}.nari-bak.${STAMP}"
    cp -a "$real" "$backup"            # ★ 수정 전 원본을 먼저 백업 (롤백용)
    set +e
    out="$(nginx_edit_block "$real" "$token" 2>&1)"
    rc=$?
    set -e
    case "$rc" in
      0)
        rm -f "$backup"
        ok "nginx: $(basename "$real") 의 /nari/<TOKEN>/ 가 이미 limit_except GET POST"
        NGINX_RESULT="ok" ;;
      10)
        log "nginx 수정($out) → nginx -t 검사"
        if nginx -t >/dev/null 2>&1; then
          systemctl reload nginx
          ok "nginx: limit_except GET POST 반영 + reload 완료 (백업: $(basename "$backup"))"
          NGINX_RESULT="updated"
        else
          cp -a "$backup" "$real"
          warn "nginx -t 실패 → nginx 설정을 수정 전 백업으로 자동 롤백했습니다 (변경 없음)"
          NGINX_RESULT="rolled_back"
        fi ;;
      *)
        cp -a "$backup" "$real"
        rm -f "$backup"
        warn "nginx 자동 수정 불가($out) — 수동 확인 필요: location ^~ /nari/<TOKEN>/ { limit_except GET POST { deny all; } ... }"
        NGINX_RESULT="manual:$out" ;;
    esac
  done
  # 정확 일치 /request location 이 있는지 (참고 정보, 토큰 미출력)
  if grep -rqE "location[[:space:]]+=[[:space:]]+/nari/$token/request" $NGINX_DIRS 2>/dev/null; then
    log "nginx: exact location = /nari/<TOKEN>/request 있음 (POST /request 예외)"
  else
    log "nginx: exact /request location 없음 — 위 prefix limit_except GET POST 가 POST /request 를 허용"
  fi
}

# ---- 8. 보건 점검 --------------------------------------------------------------
health_check() {
  local base="http://$APP_HOST:$APP_PORT" fail=0 code hdrs count
  if ! systemctl is-active --quiet "$APP_UNIT"; then
    warn "nari.service 가 active 가 아닙니다"; return 1
  fi
  local i
  for i in $(seq 1 30); do
    if curl -fsS -m 2 -o /dev/null "$base/index.html" 2>/dev/null; then break; fi
    sleep 0.3
  done
  code="$(curl -s -m 5 -o /dev/null -w '%{http_code}' "$base/index.html" || true)"
  [ "$code" = 200 ] && ok "127.0.0.1:$APP_PORT/index.html → 200" || { warn "index.html → $code"; fail=1; }
  code="$(curl -s -m 5 -o /dev/null -w '%{http_code}' "$base/manifest.json" || true)"
  [ "$code" = 200 ] && ok "manifest.json → 200" || { warn "manifest.json → $code"; fail=1; }
  code="$(curl -s -m 5 -o /dev/null -w '%{http_code}' "$base/app.js" || true)"
  [ "$code" = 200 ] && ok "app.js → 200" || { warn "app.js → $code"; fail=1; }
  code="$(curl -s -m 5 -o /dev/null -w '%{http_code}' "$base/icon-512.png" || true)"
  [ "$code" = 200 ] && ok "icon-512.png → 200" || { warn "icon-512.png → $code"; fail=1; }
  hdrs="$(curl -s -m 5 -D - -o /dev/null "$base/index.html" || true)"
  if echo "$hdrs" | grep -qi 'content-security-policy:.*frame-src https://www.youtube-nocookie.com https://www.youtube.com'; then
    ok "CSP frame-src(공식 YouTube 임베드) 반영"
  else
    warn "CSP frame-src 미반영"; fail=1
  fi
  code="$(curl -s -m 5 -o /dev/null -w '%{http_code}' "$base/requests" || true)"
  [ "$code" = 200 ] && ok "/requests → 200" || { warn "/requests → $code"; fail=1; }
  code="$(curl -s -m 5 -o /dev/null -w '%{http_code}' "$base/stream/__nari_missing_probe__.mp3" || true)"
  [ "$code" = 404 ] && ok "없는 음원 /stream → 404 (준비 중 판별 정상)" || { warn "없는 음원 /stream → $code (404 기대)"; fail=1; }
  count="$(curl -s -m 8 "$base/playlist.json" | python3 -c 'import json,sys; d=json.load(sys.stdin); print(len(d) if isinstance(d,list) else len(d.get("tracks",[])))' 2>/dev/null || echo err)"
  if [ "$count" = "$NEW_COUNT" ]; then ok "playlist.json → ${count}곡 (새 목록 반영)"; else warn "playlist.json 곡 수 $count (기대 $NEW_COUNT)"; fail=1; fi
  return $fail
}

# ---- 9. 자동 갱신 타이머 (선택) --------------------------------------------------
install_timer() {
  [ "$SKIP_SERVICE" = 1 ] && { warn "타이머 등록은 서비스 환경에서만 가능합니다"; return 0; }
  local wrapper="/usr/local/bin/nari-app-update"
  local cred="/usr/local/bin/nari-git-credential"
  cat > "$cred" <<'CRED'
#!/usr/bin/env bash
# git credential helper — GitHub 읽기 전용 토큰 파일 사용 (git 이 "get" 으로 호출)
[ "${1:-}" = "get" ] || exit 0
TOKEN_FILE="${NARI_GH_TOKEN_FILE:-/etc/nari-app/github.token}"
[ -s "$TOKEN_FILE" ] || exit 0
echo username=x-access-token
echo "password=$(cat "$TOKEN_FILE")"
CRED
  chmod 700 "$cred"
  cat > "$wrapper" <<EOF
#!/usr/bin/env bash
# NARI 자동 갱신 (systemd timer) — git pull --ff-only 후 install-or-update.sh --source
set -uo pipefail
LOG=/var/log/nari-app-update.log
exec >>"\$LOG" 2>&1
echo "[\$(date -Is)] start"
[ -d "$AUTO_SRC/.git" ] || { echo "no checkout: $AUTO_SRC"; exit 0; }
if [ -s "$GH_TOKEN_FILE" ]; then
  export GIT_TERMINAL_PROMPT=0
  git -C "$AUTO_SRC" -c "credential.helper=$cred" pull --ff-only || { echo "pull failed"; exit 0; }
else
  git -C "$AUTO_SRC" pull --ff-only || { echo "pull failed (no token file $GH_TOKEN_FILE)"; exit 0; }
fi
bash "$AUTO_SRC/scripts/install-or-update.sh" --source "$AUTO_SRC" --no-nginx --quiet || echo "install failed"
EOF
  chmod 755 "$wrapper"
  cat > /etc/systemd/system/nari-app-update.service <<EOF
[Unit]
Description=NARI app auto update (git pull --ff-only + install-or-update.sh)
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
ExecStart=$wrapper
EOF
  cat > /etc/systemd/system/nari-app-update.timer <<EOF
[Unit]
Description=NARI app auto update timer (every ${TIMER_MIN} min)

[Timer]
OnBootSec=2min
OnUnitActiveSec=${TIMER_MIN}min
Persistent=true
Unit=nari-app-update.service

[Install]
WantedBy=timers.target
EOF
  systemctl daemon-reload
  systemctl enable --now nari-app-update.timer
  ok "자동 갱신 타이머 등록: nari-app-update.timer (${TIMER_MIN}분마다, $AUTO_SRC 체크아웃 필요)"
  log "  로그: /var/log/nari-app-update.log · 토큰(읽기전용): $GH_TOKEN_FILE (chmod 600)"
}

# ==============================================================================
# 실행
# ==============================================================================
RESTARTED=0
ensure_nginx_post

if [ "$SKIP_SERVICE" != 1 ]; then
  ensure_override
fi

apply_files

# 적용 직후 1차 보호 지문 확인 — 달라졌으면 즉시 롤백
snapshot_protected "$TMPD/protected.after_files"
if ! diff -q "$TMPD/protected.before" "$TMPD/protected.after_files" >/dev/null; then
  warn "보호 대상(music/ lyrics/ requests.json .secret_path)이 변했습니다!"
  rollback
  die "보호 대상 변경 감지 — 이전 버전으로 롤백했습니다."
fi
ok "보호 대상 미변경 확인 (music/ · lyrics/ · requests.json · .secret_path)"

if [ "$SKIP_SERVICE" != 1 ]; then
  log "nari.service 재시작"
  systemctl restart "$APP_UNIT"
  RESTARTED=1
  if ! health_check; then
    warn "보건 점검 실패 → 롤백"
    rollback
    die "설치 실패로 이전 버전으로 되돌렸습니다."
  fi
else
  warn "NARI_SKIP_SERVICE=1 — systemd 재시작·HTTP 점검은 건너뜀 (로컬 샌드박스)"
fi

# 최종 확인: 보호 대상 불변 + padota/thejoungolf 서비스 불변
snapshot_protected "$TMPD/protected.final"
diff -q "$TMPD/protected.before" "$TMPD/protected.final" >/dev/null || { rollback; die "보호 대상 최종 지문 불일치 — 롤백"; }

snapshot_services "$TMPD/services.after"
if [ "$SKIP_SERVICE" != 1 ]; then
  if diff -q "$TMPD/services.before" "$TMPD/services.after" >/dev/null; then
    ok "기존 서비스(padota·thejoeungolf·nginx) 활성 상태 무변경 확인"
  else
    warn "기존 서비스 상태가 달라졌습니다 — 아래 비교를 확인해 주세요 (이 스크립트는 해당 서비스를 건드리지 않습니다)"
    diff -u "$TMPD/services.before" "$TMPD/services.after" >&2 || true
    die "기존 서비스 상태 변경 감지"
  fi
fi

if [ "$ENABLE_TIMER" = 1 ]; then
  install_timer
fi

# ---- 10. 성공 요약 -------------------------------------------------------------
if [ "$QUIET" != 1 ]; then
  echo
  echo "=============================================================="
  echo " NARI v2.2 설치·갱신 완료 (playlist ${NEW_COUNT}곡)"
  echo "  백업: $BACKUP_DIR"
  echo "  nginx: $NGINX_RESULT"
  echo "  서비스: $APP_UNIT $(systemctl is-active "$APP_UNIT" 2>/dev/null || echo '(skip)')"
  echo "  성공 판정 문구: NARI_INSTALL_OK v2.2 playlist=${NEW_COUNT}"
  echo "--------------------------------------------------------------"
  echo " 자동 갱신(선택):"
  echo "  1) sudo mkdir -p /etc/nari-app && sudo tee /etc/nari-app/github.token >/dev/null  # GitHub 읽기전용 토큰 붙여넣기"
  echo "  2) sudo chmod 600 /etc/nari-app/github.token"
  echo "  3) sudo git clone https://github.com/Greentreexx1/nari-app $AUTO_SRC"
  echo "  4) sudo bash $AUTO_SRC/scripts/install-or-update.sh --enable-timer 30"
  echo "  또는 cron: */30 * * * * root /usr/local/bin/nari-app-update"
  echo "=============================================================="
fi
echo "NARI_INSTALL_OK v2.2 playlist=${NEW_COUNT}"
