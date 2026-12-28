/* ==========================================================================
   NARI v2.1 PWA — standalone music player
   - 상대 경로(./) 전용 → /nari/<TOKEN>/ 아래 어디서든 동작
   - 순수 오디오(.mp3) 전용, 영상/MV 없음. 광고 0%, 유튜브/외부 음원 추출 코드 없음.
   - LRC 표준 [offset:±ms] 태그 반영 (수동 미세조정 UI 없음)
   ========================================================================== */
(function () {
  'use strict';

  const PREF_THEME = 'nari.theme.v21';
  const PREF_LIKES = 'nari.likes.v21';
  const PREF_ORDER = 'nari_order_';        // 테마별 사용자 정렬 순서: nari_order_<테마>
  const ALL_THEME = 'all';                 // 칩 없이 보는 전체 차트의 정렬 키
  const LONG_PRESS_MS = 450;               // 곡 행 길게 누르기 → 순서 편집 모드
  const THEME_COLORS = { A:'#0B0E14', B:'#0A0A0B', C:'#F7F7F9', W:'#161F2B', X:'#132621', N:'#181F31', L:'#342127', S:'#272230', M:'#1E3026', U:'#132E36', F:'#32291E', T:'#33281F' };
  const THEMES = {
    A: { name: '딥 네이비', desc: '딥 네이비 + 순백 컨트롤, 절제된 모노톤 (기본)' },
    B: { name: '옵시디언 블랙', desc: '완전 무채색 다크, 화이트 컨트롤' },
    C: { name: '에디토리얼 라이트', desc: '소프트 화이트, 다크 잉크 컨트롤' },
    W: { name: '겨울 새벽', desc: '아이스 블루 · 딥 슬레이트' },
    X: { name: '크리스마스', desc: '포레스트 그린 · 샴페인 골드' },
    N: { name: '신년', desc: '미드나이트 네이비 · 골드' },
    L: { name: '설날', desc: '자주빛 · 달빛 아이보리' },
    S: { name: '봄', desc: '라벤더 · 차분한 블러시' },
    M: { name: '가정의 달', desc: '세이지 그린 · 부드러운 크림' },
    U: { name: '여름', desc: '딥 오션 · 페일 민트' },
    F: { name: '가을', desc: '웜 브라운 · 앰버' },
    T: { name: '추석', desc: '달빛 골드 · 적갈색' }
  };

  // Calendar uses Korean civil time and Dangi lunar calendar. No network or tracking.
  const KST_DATE = new Intl.DateTimeFormat('en-CA', {timeZone:'Asia/Seoul',year:'numeric',month:'numeric',day:'numeric'});
  function kstParts(date) {
    const parts = KST_DATE.formatToParts(date);
    const n = (k) => Number(parts.find((p)=>p.type===k).value);
    return {year:n('year'),month:n('month'),day:n('day')};
  }
  function nearLunarDay(date, month, day, radius) {
    try {
      const fmt = new Intl.DateTimeFormat('en-u-ca-dangi',{timeZone:'Asia/Seoul',month:'numeric',day:'numeric'});
      if (fmt.resolvedOptions().calendar!=='dangi') return false;
      for (let i=-radius;i<=radius;i++) {
        const p=fmt.formatToParts(new Date(date.getTime()+i*86400000));
        const m=p.find(x=>x.type==='month')?.value, d=p.find(x=>x.type==='day')?.value;
        if (m===String(month)&&d===String(day)) return true;
      }
    } catch (_) {}
    return false;
  }
  function calendarTheme(date=new Date()) {
    const {month:m,day:d}=kstParts(date);
    if(m===12 && d>=20) return 'X';
    if(m===1 && d<=10) return 'N';
    if((m===1||m===2) && nearLunarDay(date,1,1,3)) return 'L';
    if((m===9||m===10||m===8) && nearLunarDay(date,8,15,3)) return 'T';
    if(m===5) return 'M';
    if(m>=3 && m<=4) return 'S';
    if(m>=6 && m<=8) return 'U';
    if(m>=9 && m<=11) return 'F';
    return 'W';
  }
  const CHIPS = [
    '최신가요 TOP100', 'CCM', '발라드', '댄스', '트로트', '힙합/R&B', '인디', 'OST',
    '드라이브', '운동', '카페', '밤/잠잘때', '출근', '비오는날', '추억 8090'
  ];
  const CHIP_DESC = {
    '최신가요 TOP100': '지금 가장 많이 듣는 노래',
    'CCM': '마음을 가라앉히는 찬양',
    '발라드': '감성 가득한 목소리',
    '댄스': '리듬에 몸을 맡기고',
    '트로트': '흥과 정을 담은 선율',
    '힙합/R&B': '그루브한 비트',
    '인디': '새롭게 발견하는 목소리',
    'OST': '장면을 기억하는 음악',
    '드라이브': '창밖을 스치는 선율',
    '운동': '템포를 올려서',
    '카페': '커피 한 잔과 함께',
    '밤/잠잘때': '하루의 끝에',
    '출근': '하루의 시작',
    '비오는날': '빗소리와 어울리는',
    '추억 8090': '그 시절 그 노래'
  };
  // pal-0..pal-5 와 짝을 이루는 전체화면 플레이어 앰비언트 색 (RGB) — 저채도 스튜디오 그레이 톤
  const PALETTES = [
    { a: [128, 136, 150], b: [74, 80, 92], c: [18, 21, 28] },
    { a: [138, 120, 104], b: [82, 68, 58], c: [22, 19, 17] },
    { a: [110, 122, 148], b: [62, 70, 92], c: [18, 22, 32] },
    { a: [128, 114, 138], b: [72, 62, 82], c: [22, 19, 26] },
    { a: [114, 128, 118], b: [64, 74, 68], c: [18, 22, 20] },
    { a: [140, 128, 108], b: [80, 72, 60], c: [22, 20, 17] }
  ];
  const MAX_TITLE = 120, MAX_ARTIST = 80, MAX_NOTE = 300;
  // v2.2: 로컬 MP3가 아직 없고 youtube_id가 확인된 곡만 공식 YouTube 플레이어를 임베드한다.
  //    extraction/다운로드/광고 우회/숨김 재생 없음 — 화면 안에 보이는 16:9 iframe만 사용.
  const YT_EMBED_BASE = 'https://www.youtube-nocookie.com/embed/';
  const YT_EMBED_PARAMS = '?rel=0&playsinline=1&autoplay=1&enablejsapi=1&cc_load_policy=0';

  function ytFrameEl() {
    const wrap = $('#ytFrameWrap');
    return wrap ? wrap.querySelector('iframe.yt-frame') : null;
  }
  function ytCmd(func) {
    const fr = ytFrameEl();
    if (!fr || !fr.contentWindow) return false;
    try {
      fr.contentWindow.postMessage(JSON.stringify({ event: 'command', func, args: [] }), 'https://www.youtube-nocookie.com');
      return true;
    } catch (_) {
      return false;
    }
  }

  const $ = (sel, root) => (root || document).querySelector(sel);
  const $$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));
  const esc = (v) => String(v == null ? '' : v).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const icon = (name, cls) => `<svg class="ic${cls ? ' ' + cls : ''}" aria-hidden="true"><use href="#i-${name}"></use></svg>`;
  const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));

  const state = {
    theme: 'W', themeMode: 'auto',
    tracks: [], loaded: false, loadError: '',
    tab: 'home',
    chip: '',
    query: '', searchOpen: false,
    current: 0, playing: false, shuffle: false, repeat: 'off',
    currentTime: 0, duration: 0, seeking: false, pendingSeek: null,
    likes: new Set(),
    orders: {},                 // { [theme]: [trackKey, ...] }  → localStorage nari_order_<theme>
    editing: false,             // 순서 편집 모드
    dragKey: null,
    requests: [], requestsLoaded: false, requestsError: false,
    submitting: false, reqStatus: '', reqStatusError: false,
    reqNeedLyrics: true, reqDrafts: null,
    settingsOpen: false, playerOpen: false, lyricsExpanded: false,
    lyricsCache: new Map(),
    media: {},                  // track.key → 'local' | 'youtube' | 'none' | 'error' (로컬 MP3 확인 결과)
    mediaProbe: {},             // track.key → true (확인 요청 진행 중)
    reqSaving: false,
    heroIdx: 0,
    swState: 'pending'
  };

  let audio = null;
  let playerAmbientEl = null;
  let lyricRaf = null;
  let toastTimer = null;
  let searchRefreshTimer = null;
  let lyricRefreshTimer = null;
  let mediaPosLast = 0;
  let lpSuppressUntil = 0;   // 길게 누르기 직후 손을 떼며 발생하는 click 1회만 무시

  // ---------------------------------------------------------------- storage --
  function loadTheme() {
    try {
      if (!localStorage.getItem('nari_calendar_theme_v1')) {
        localStorage.setItem('nari_calendar_theme_v1','1');
        localStorage.setItem(PREF_THEME,'auto');
        return 'auto';
      }
      const t=localStorage.getItem(PREF_THEME);
      return t==='auto'||THEMES[t] ? t : 'auto';
    } catch (_) { return 'auto'; }
  }
  function loadLikes() {
    try {
      const raw = JSON.parse(localStorage.getItem(PREF_LIKES) || '[]');
      return Array.isArray(raw) ? raw.filter((x) => typeof x === 'string') : [];
    } catch (_) { return []; }
  }
  function persistLikes() {
    try { localStorage.setItem(PREF_LIKES, JSON.stringify(Array.from(state.likes))); } catch (_) {}
  }
  // ------------------------------------------------------------ custom order --
  // 테마별 사용자 정렬 순서: localStorage 'nari_order_<테마>' (JSON 배열: trackKey)
  function themeKey() { return state.chip || ALL_THEME; }
  function loadOrders() {
    const out = {};
    try {
      for (let i = 0; i < localStorage.length; i++) {
        const k = localStorage.key(i);
        if (!k || !k.startsWith(PREF_ORDER)) continue;
        try {
          const arr = JSON.parse(localStorage.getItem(k) || 'null');
          if (Array.isArray(arr)) out[k.slice(PREF_ORDER.length)] = arr.filter((x) => typeof x === 'string');
        } catch (_) {}
      }
    } catch (_) {}
    return out;
  }
  function saveOrderKeys(theme, keys) {
    if (!keys || !keys.length) return;
    state.orders[theme] = keys.slice();
    try { localStorage.setItem(PREF_ORDER + theme, JSON.stringify(keys)); } catch (_) {}
  }
  function clearOrder(theme) {
    delete state.orders[theme];
    try { localStorage.removeItem(PREF_ORDER + theme); } catch (_) {}
  }
  function applyOrder(list, theme) {
    const saved = state.orders[theme];
    if (!saved || !saved.length) return list.slice();
    const pos = new Map();
    saved.forEach((k, i) => { if (!pos.has(k)) pos.set(k, i); });
    return list.slice().sort((a, b) => {
      const ia = pos.has(a.key) ? pos.get(a.key) : 1e9;
      const ib = pos.has(b.key) ? pos.get(b.key) : 1e9;
      if (ia !== ib) return ia - ib;
      return a.idx - b.idx;
    });
  }
  function orderedVisible() { return applyOrder(visibleTracks(), themeKey()); }

  function applyTheme(mode, persist) {
    if(mode!=='auto'&&!THEMES[mode]) mode='auto';
    const theme=mode==='auto'?calendarTheme():mode;
    state.themeMode=mode; state.theme=theme;
    document.documentElement.dataset.theme=theme;
    const meta=$('#themeColorMeta'); if(meta) meta.setAttribute('content',THEME_COLORS[theme]);
    const scheme=document.querySelector('meta[name="color-scheme"]');
    if(scheme) scheme.setAttribute('content',theme==='C'?'light':'dark');
    if(persist) { try { localStorage.setItem(PREF_THEME,mode); } catch (_) {} }
    setTodayLabel(); renderThemeOptions();
  }
  function refreshCalendarTheme() {
    if(state.themeMode==='auto'&&state.theme!==calendarTheme()) applyTheme('auto',false);
    else setTodayLabel();
  }

  // ------------------------------------------------------------------ utils --
  function toast(message, ms) {
    const el = $('#toast'); if (!el) return;
    el.textContent = message;
    el.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.remove('show'), ms || 2400);
  }
  function fmtTime(sec) {
    if (!isFinite(sec) || sec < 0) sec = 0;
    sec = Math.floor(sec);
    const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
    return h > 0 ? `${h}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}` : `${m}:${String(s).padStart(2, '0')}`;
  }
  function formatReqDate(value) {
    const s = String(value || '').replace('T', ' ');
    return s.length >= 16 ? s.slice(0, 16) : s;
  }
  function isReducedMotion() {
    return window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  }

  // Relative asset URL: server playlist may say "/stream/x.mp3" (root-absolute for APK).
  // Under /nari/<TOKEN>/ we must resolve to "./stream/x.mp3" and never leak/duplicate token.
  function assetUrl(raw) {
    if (!raw) return '';
    let s = String(raw).trim();
    if (!s) return '';
    if (/^[a-z][a-z0-9+.-]*:/i.test(s)) {
      try {
        const u = new URL(s, location.href);
        if (u.origin !== location.origin) return ''; // 외부 주소는 재생/요청하지 않는다
        s = u.pathname;
      } catch (_) { return ''; }
    }
    s = s.replace(/^\/+/, '');
    // 이미 비밀 경로가 포함돼 돌아온 경우엔 상대 경로로 줄인다
    const here = location.pathname.replace(/\/[^/]*$/, '').replace(/^\/+/, '').replace(/\/+$/, '');
    if (here && (s === here || s.startsWith(here + '/'))) s = s.slice(here.length).replace(/^\/+/, '');
    return './' + s.replace(/^\.\//, '');
  }
  function absAsset(rel) { try { return new URL(rel, location.href).href; } catch (_) { return ''; } }
  function coverUrl(raw) {
    try {
      const u = new URL(String(raw || ''), location.href);
      if (u.origin === location.origin && /(?:^|[/])artwork[/]/.test(u.pathname)) return u.href;
      if (u.protocol !== 'https:' || u.username || u.password) return '';
      if (u.hostname === 'image.genie.co.kr' && /\/img_album\//i.test(u.pathname)) return u.href;
      if (u.hostname === 'cdnimg.melon.co.kr' && /\/album\/images\//i.test(u.pathname)) return u.href;
    } catch (_) {}
    return '';
  }
  function albumImageHtml(t) {
    return t && (t.artworkThumbUrl || t.artworkUrl) ? '<img class="album-cover" src="' + esc(t.artworkThumbUrl || t.artworkUrl) + '" alt="" referrerpolicy="no-referrer" loading="lazy" decoding="async">' : '';
  }
  function setCover(el, t) {
    if (!el) return;
    const u = t && t.artworkUrl || '';
    const existing = el.querySelector('.album-cover');
    if (existing && existing.getAttribute('src') === u) return;
    if (existing) existing.remove();
    el.classList.remove('has-cover');
    if (!u) return;
    const im = document.createElement('img');
    im.className = 'album-cover';
    im.alt = ''; im.referrerPolicy = 'no-referrer'; im.decoding = 'async';
    im.addEventListener('load', () => { if (im.isConnected) el.classList.add('has-cover'); });
    im.addEventListener('error', () => { if (im.isConnected) { im.hidden = true; el.classList.remove('has-cover'); } });
    el.appendChild(im);
    im.src = u;
  }


  // v2.2 media helpers ------------------------------------------------------------------
  function normalizeYtId(v) {
    const s = String(v == null ? '' : v).trim();
    return /^[A-Za-z0-9_-]{11}$/.test(s) ? s : '';
  }
  // 아직 확인 전(또는 로컬 MP3 있음)이면 'local'로 두고 <audio> 재생을 시도한다.
  function mediaMode(track) {
    if (!track) return 'local';
    return state.media[track.key] || 'local';
  }

  // ------------------------------------------------------------------- LRC ---
  function stripCaptionCues(raw) {
    return String(raw == null ? '' : raw)
      .replace(/\[(?:\s*)(?:음악|노래|박수|웃음|환호|효과음|간주|반주|music|applause|laughter|cheering|instrumental)(?:\s*)\]/giu, '')
      .replace(/【(?:\s*)(?:음악|노래|박수|웃음|환호|효과음|간주|반주)(?:\s*)】/gu, '')
      .replace(/\(\s*(?:light cheerful music|music|applause|instrumental)\s*\)/giu, '');
  }

  function parseLrc(raw) {
    const text = stripCaptionCues(raw).replace(/^\uFEFF/, '');
    const rawLines = text.split(/\r\n|\r|\n/);
    let offsetMs = 0;
    for (const line of rawLines) {
      const m = line.match(/^\s*\[offset:\s*([+-]?\d+)\s*\]\s*$/i);
      if (m) offsetMs += parseInt(m[1], 10) || 0;
    }
    const tsRe = /\[(\d{1,3}):(\d{2})(?:[.:](\d{1,3}))?\]/g;
    const timed = [];
    const plain = [];
    let sawTimestamp = false;
    for (const line of rawLines) {
      if (/^\s*\[(ti|ar|al|by|length|offset|re|ve):/i.test(line)) continue;
      tsRe.lastIndex = 0;
      const hits = [];
      let m;
      while ((m = tsRe.exec(line)) !== null) {
        const min = parseInt(m[1], 10), sec = parseInt(m[2], 10);
        const frac = m[3] ? parseInt((m[3] + '000').slice(0, 3), 10) : 0;
        const ms = Math.max(0, (min * 60 + sec) * 1000 + frac + offsetMs);
        hits.push(ms);
      }
      const body = line.replace(tsRe, '').replace(/^\s*>>\s*/, '').replace(/^\s*♪\s*|\s*♪\s*$/g, '').replace(/\s+/g, ' ').trim();
      if (hits.length) {
        sawTimestamp = true;
        for (const ms of hits) timed.push({ time: ms, text: body });
      } else if (body) {
        plain.push({ time: null, text: body });
      }
    }
    let lines;
    let synced = sawTimestamp && timed.length > 0;
    if (synced) {
      timed.sort((a, b) => a.time - b.time);
      // 같은 시각 중복은 한 번만
      lines = timed.filter((it, i) => i === 0 || it.time !== timed[i - 1].time || it.text !== timed[i - 1].text);
    } else {
      lines = plain;
    }
    return { lines, synced, offset: offsetMs, raw: text };
  }

  function ensureLyrics(track) {
    if (!track || !track.lyricsUrl) return null;
    let entry = state.lyricsCache.get(track.lyricsUrl);
    if (!entry) {
      entry = { status: 'loading', lines: [], synced: false, offset: 0, raw: '' };
      state.lyricsCache.set(track.lyricsUrl, entry);
      fetch(track.lyricsUrl, { cache: 'no-store' })
        .then((res) => { if (!res.ok) throw new Error('HTTP ' + res.status); return res.text(); })
        .then((raw) => { Object.assign(entry, parseLrc(raw), { status: 'ready' }); })
        .catch(() => { entry.status = 'error'; })
        .finally(() => scheduleLyricRefresh(track.lyricsUrl));
    }
    return entry;
  }
  function lyricsRawFor(track) {
    if (!track || !track.lyricsUrl) return '';
    const e = state.lyricsCache.get(track.lyricsUrl);
    return (e && e.raw) ? e.raw : '';
  }
  function scheduleLyricRefresh(url) {
    // 현재 곡 가사 다시 그리기 (로딩 중이었던 경우)
    const cur = state.tracks[state.current];
    if (cur && cur.lyricsUrl === url && state.playerOpen) renderLyrics();
    if (state.searchOpen && state.query.trim()) {
      clearTimeout(searchRefreshTimer);
      searchRefreshTimer = setTimeout(() => { if (state.searchOpen) renderSearch(); }, 90);
    }
  }
  function preloadAllLyrics() {
    const queue = state.tracks.filter((t) => t.lyricsUrl && mediaMode(t) === 'local').slice();
    let active = 0;
    const pump = () => {
      while (active < 4 && queue.length) {
        const t = queue.shift();
        active++;
        const entry = ensureLyrics(t);
        if (!entry) { active--; continue; }
        if (entry.status === 'loading') {
          const wait = setInterval(() => {
            if (entry.status !== 'loading') { clearInterval(wait); active--; pump(); }
          }, 80);
        } else { active--; }
      }
    };
    pump();
  }

  // ------------------------------------------------------------------ data ---
  function trackKey(title, artist) { return (String(title || '') + '|' + String(artist || '')).trim().toLowerCase(); }
  function collectTags(t) {
    const out = [];
    const add = (v) => {
      if (Array.isArray(v)) v.forEach(add);
      else if (typeof v === 'string') v.split(/[,·]/).map((s) => s.trim()).filter(Boolean).forEach((s) => {
        out.push(s);                                  // 원문 태그 유지 (예: '힙합/R&B', '밤/잠잘때')
        if (s.includes('/')) s.split('/').map((x) => x.trim()).filter(Boolean).forEach((x) => out.push(x));
      });
    };
    add(t.tags); add(t.categories); add(t.category); add(t.themes); add(t.theme);
    return Array.from(new Set(out));
  }
  async function loadPlaylist() {
    state.loaded = false; state.loadError = '';
    renderTrackList(); renderHero();
    try {
      const res = await fetch('./playlist.json', { cache: 'no-store' });
      if (!res.ok) throw new Error('HTTP ' + res.status);
      const data = await res.json();
      const list = Array.isArray(data) ? data : (data && Array.isArray(data.tracks) ? data.tracks : []);
      state.media = {}; state.mediaProbe = {};
      state.tracks = list.filter((t) => t && typeof t.title === 'string' && t.title.trim()).map((t, i) => {
        const title = String(t.title).trim();
        const artist = String(t.artist == null ? '' : t.artist).trim() || 'NARI';
        return {
          idx: i,
          rank: Number.isFinite(Number(t.rank)) && Number(t.rank) > 0 ? Number(t.rank) : i + 1,
          title, artist,
          tags: collectTags(t),
          streamUrl: assetUrl(t.stream_url || t.streamUrl || t.url),
          lyricsUrl: assetUrl(t.lyrics_url || t.lyricsUrl || ''),
          artworkUrl: coverUrl(t.artwork_url || t.artworkUrl || ''),
          artworkThumbUrl: coverUrl(t.artwork_thumb_url || t.artwork_url || t.artworkUrl || ''),
          album: typeof t.album === 'string' ? t.album : '',
          youtubeId: normalizeYtId(t.youtube_id || t.youtubeId || ''),
          file: typeof t.file === 'string' ? t.file : '',
          palette: i % 6,
          key: trackKey(title, artist)
        };
      });
      state.loaded = true;
      state.current = state.tracks.length ? clamp(state.current, 0, state.tracks.length - 1) : 0;
      state.heroIdx = 0;
      if (state.tracks.length) selectTrack(state.current, false, { force: true });
      renderAll();
      if (state.tracks.length) {
        preloadAllLyrics();
        if (state.tracks[state.current].lyricsUrl) ensureLyrics(state.tracks[state.current]);
      }
      updateMediaSessionMetadata();
    } catch (err) {
      state.loaded = true;
      state.loadError = (err && err.message) ? err.message : 'network error';
      state.tracks = [];
      renderAll();
    }
  }
  function visibleTracks() {
    if (!state.chip) return state.tracks;
    return state.tracks.filter((t) => t.tags.includes(state.chip));
  }
  // 제한 없이 해당 테마 전체(100곡 이상도 그대로) + 사용자 정렬 순서 적용
  function orderedVisible() { return applyOrder(visibleTracks(), themeKey()); }
  function tracksForChip(chip) { return state.tracks.filter((t) => t.tags.includes(chip)); }
  function currentTrack() { return state.tracks[state.current] || null; }
  function isLiked(track) { return !!(track && state.likes.has(track.key)); }

  async function loadRequests() {
    try {
      const res = await fetch('./requests', { cache: 'no-store' });
      if (!res.ok) throw new Error('HTTP ' + res.status);
      const data = await res.json();
      const list = Array.isArray(data) ? data : (data && Array.isArray(data.requests) ? data.requests : []);
      state.requests = list.filter((r) => r && typeof r.title === 'string');
      state.requestsError = false;
    } catch (_) {
      state.requestsError = true;
    }
    state.requestsLoaded = true;
    updateRequestMounts();
    renderSettingsInfo();
    return !state.requestsError;
  }

  // --------------------------------------------------------------- renderers --
  function renderThemeOptions() {
    const mount = $('#themeOptions'); if (!mount) return;
    mount.innerHTML = ['auto',...Object.keys(THEMES)].map((k) => {
      const t=k==='auto'?{name:'계절 자동 테마',desc:'현재 '+THEMES[calendarTheme()].name+' · 한국 날짜에 맞춰 자동 전환'}:THEMES[k];
      return `<button class="topt${state.themeMode === k ? ' active' : ''}" type="button" data-settheme="${k}" aria-pressed="${state.themeMode === k}">
        <span class="sw ${k==='auto'?calendarTheme():k}" aria-hidden="true"></span>
        <span class="tinfo"><b>${esc(t.name)}</b><span>${esc(t.desc)}</span></span>
        <span class="tick" aria-hidden="true">${icon('check')}</span>
      </button>`;
    }).join('');
  }

  function rowHtml(t, opts) {
    opts = opts || {};
    const cur = t.idx === state.current;
    const playing = cur && state.playing;
    const liked = isLiked(t);
    const tag = opts.showTag ? `<span class="row-tag">${esc(opts.showTag)}</span>` : '';
    const artGlyph = '<svg class="art-glyph" viewBox="0 0 24 24" aria-hidden="true"><use href="#i-music"></use></svg>';
    if (opts.editing) {
      const pos = opts.pos || 0;
      const total = opts.total || 0;
      const dragging = opts.dragging ? ' dragging' : '';
      return `<div class="row editing${cur ? ' current' : ''}${dragging}" data-track="${t.idx}" data-key="${esc(t.key)}" aria-label="${esc(t.title)} — ${esc(t.artist)}, ${pos + 1}번째">
        <div class="rank${pos < 3 ? ' top' : ''}">${pos + 1}</div>
        <div class="art pal-${t.palette}">${albumImageHtml(t)}${artGlyph}</div>
        <div class="txt"><div class="title">${esc(t.title)}${tag}</div><div class="artist">${esc(t.artist)}</div></div>
        <button class="mv" type="button" data-move="up" data-track="${t.idx}" aria-label="${esc(t.title)} 위로 이동"${pos === 0 ? ' disabled' : ''}>${icon('up')}</button>
        <button class="mv" type="button" data-move="down" data-track="${t.idx}" aria-label="${esc(t.title)} 아래로 이동"${pos === total - 1 ? ' disabled' : ''}>${icon('down')}</button>
        <span class="drag" aria-hidden="true" title="끌어서 이동">${icon('grip')}</span>
      </div>`;
    }
    return `<div class="row${cur ? ' current' : ''}" data-track="${t.idx}" role="button" tabindex="0" aria-label="${esc(t.title)} — ${esc(t.artist)}${cur ? ', 현재 선택됨' : ''}">
      <div class="rank${t.rank <= 3 ? ' top' : ''}">${esc(t.rank)}</div>
      <div class="art pal-${t.palette}">${albumImageHtml(t)}${artGlyph}</div>
      <div class="txt"><div class="title">${esc(t.title)}${tag}</div><div class="artist">${esc(t.artist)}</div></div>
      ${playing ? '<div class="eq" aria-hidden="true"><i></i><i></i><i></i><i></i></div>' : ''}
      <button class="heart${liked ? ' on' : ''}" type="button" data-like="${t.idx}" aria-label="${liked ? '좋아요 해제' : '좋아요'}" aria-pressed="${liked}">${icon(liked ? 'heart-fill' : 'heart')}</button>
    </div>`;
  }

  function renderChips() {
    const mount = $('#chipRow'); if (!mount) return;
    mount.innerHTML = CHIPS.map((c) => `<button class="chip${state.chip === c ? ' active' : ''}" type="button" data-chip="${esc(c)}" aria-pressed="${state.chip === c}">${esc(c)}</button>`).join('');
  }

  function renderHero() {
    const art = $('#heroArt'), title = $('#heroTitle'), artist = $('#heroArtist'), hero = $('#heroCard');
    if (!art || !title || !artist || !hero) return;
    const t = state.tracks[state.heroIdx] || state.tracks[0];
    if (t) {
      art.className = `art pal-${t.palette} hero-art${art.classList.contains('has-cover') ? ' has-cover' : ''}`;
      setCover(art, t);
      title.textContent = t.title;
      artist.textContent = t.artist;
      hero.setAttribute('aria-label', `오늘의 추천 곡 ${t.title} 듣기`);
      hero.removeAttribute('aria-disabled');
    } else if (state.loadError) {
      title.textContent = '차트를 불러오지 못했어요';
      artist.textContent = '아래 새로고침을 눌러 주세요';
      hero.setAttribute('aria-disabled', 'true');
    } else if (state.loaded) {
      title.textContent = '아직 등록된 곡이 없어요';
      artist.textContent = '서버 music 폴더에 곡을 넣어 주세요';
      hero.setAttribute('aria-disabled', 'true');
    } else {
      title.textContent = '불러오는 중…';
      artist.textContent = 'NARI';
    }
  }

  function renderTrackList() {
    const mount = $('#trackList'); if (!mount) return;
    const chartTitle = $('#chartTitle'), chartCount = $('#chartCount'), chartAll = $('#chartAll');
    if (!state.loaded) {
      if (chartTitle) chartTitle.textContent = '실시간 TOP 100';
      if (chartCount) chartCount.textContent = '';
      mount.innerHTML = '<div class="skeleton-brand"><img src="./icon-192.png" width="28" height="28" alt=""><span>차트를 불러오는 중…</span></div><div class="skeleton-row"></div><div class="skeleton-row"></div><div class="skeleton-row"></div><div class="skeleton-row"></div>';
      return;
    }
    if (state.loadError) {
      if (chartTitle) chartTitle.textContent = '차트';
      if (chartCount) chartCount.textContent = '';
      mount.innerHTML = `<div class="load-box"><h3>차트를 불러오지 못했어요</h3><p>서버 연결을 확인한 뒤 다시 시도해 주세요.<br>(${esc(state.loadError)})</p><button class="retry-btn" type="button" id="retryPlaylist">${icon('refresh')}다시 불러오기</button></div>`;
      return;
    }
    const list = orderedVisible();   // 제한 없음(100곡 이상도 전체) + 테마별 사용자 정렬 순서
    const editing = state.editing && list.length > 1;
    const bar = $('#orderBar'); if (bar) bar.hidden = !editing;
    if (chartTitle) chartTitle.textContent = state.chip ? `${state.chip} 차트` : (state.tracks.length > 100 ? '전체 차트' : '실시간 TOP 100');
    if (chartCount) chartCount.textContent = `${list.length}곡`;
    if (chartAll) chartAll.innerHTML = state.chip ? `전체 보기 ${icon('chevron-right', 'more-ic')}` : `둘러보기 ${icon('chevron-right', 'more-ic')}`;
    if (!list.length) {
      mount.innerHTML = `<div class="lib-empty">${state.chip ? `‘${esc(state.chip)}’ 테마에 등록된 곡이 아직 없어요.<br>다른 테마를 골라보거나 칩을 한 번 더 눌러 전체 차트를 보세요.` : '아직 등록된 곡이 없어요.'}</div>`;
      return;
    }
    mount.innerHTML = editing
      ? list.map((t, i) => rowHtml(t, { editing: true, pos: i, total: list.length, dragging: state.dragKey === t.key })).join('')
      : list.map((t) => rowHtml(t)).join('');
  }

  function renderBrowse() {
    const mount = $('#browseGrid'); if (!mount) return;
    mount.innerHTML = CHIPS.map((c, i) => {
      const count = tracksForChip(c).length;
      return `<button class="theme-card pal-${i % 6}${state.chip === c ? ' is-selected' : ''}" type="button" data-browse-chip="${esc(c)}" aria-pressed="${state.chip === c}">
        <span class="theme-count">${count}곡</span>
        <span class="theme-swatch" aria-hidden="true">${icon('music')}</span>
        <span class="theme-name">${esc(c)}</span>
        <span class="theme-desc">${esc(CHIP_DESC[c] || '')}</span>
      </button>`;
    }).join('');
  }

  function renderLibrary() {
    const mount = $('#libraryBody'); if (!mount) return;
    const liked = state.tracks.filter(isLiked);
    let html = `<div class="lib-hero">
      <div class="orb" aria-hidden="true">${icon('bookmark')}</div>
      <div><h1>${liked.length ? `${liked.length}곡을 좋아요로 모았어요` : '내가 좋아하는 음악을 모아요'}</h1>
      <p>좋아요는 이 기기에, 추가 요청은 서버 대기열에 저장돼요.</p></div>
    </div>`;
    html += `<div class="section-head"><div class="section-title"><h2>좋아요한 곡</h2><span class="cnt">${liked.length}곡</span></div></div>`;
    if (liked.length) {
      html += `<div class="track-list">${liked.map((t) => rowHtml(t)).join('')}</div>`;
    } else if (!state.loaded) {
      html += '<div class="lib-empty">차트를 불러오는 중…</div>';
    } else {
      html += '<div class="lib-empty">아직 좋아요한 곡이 없어요.<br>곡 옆 하트를 누르면 여기에 모여요.</div>';
    }
    html += `<div id="libraryReqMount">${requestsSectionHtml('library')}</div>`;
    mount.innerHTML = html;
  }

  function requestsSectionHtml(mode) {
    const all = state.requests.slice().sort((a, b) => (Number(b.id) || 0) - (Number(a.id) || 0));
    const limit = mode === 'search' ? 5 : all.length;
    const list = all.slice(0, limit);
    const hidden = all.length - list.length;
    let html = `<div class="req-section${mode === 'library' ? ' lib-req' : ''}">
      <div class="req-head"><b>추가 요청함</b><span class="req-n">${all.length}</span>
      <button class="req-refresh" type="button" data-refresh-req aria-label="요청 목록 새로고침">${icon('refresh')}</button></div>`;
    if (state.requestsError) {
      html += '<div class="req-empty">요청 목록을 불러오지 못했어요. 새로고침을 눌러 다시 시도해 주세요.</div>';
    } else if (!state.requestsLoaded) {
      html += '<div class="req-empty">요청 목록을 불러오는 중…</div>';
    } else if (!list.length) {
      html += `<div class="req-empty">${mode === 'search' ? '아직 서버에 남긴 요청이 없어요. 없는 곡은 검색 결과에서 바로 요청할 수 있어요.' : '아직 추가 요청이 없어요. 검색에서 없는 곡을 찾으면 바로 요청할 수 있어요.'}</div>`;
    } else {
      for (const r of list) {
        const done = String(r.status || 'pending') === 'done';
        const artist = String(r.artist || '').trim();
        const note = String(r.note || '').trim();
        const sub = [artist, note].filter(Boolean).join(' · ');
        html += `<div class="req-item">
          <div class="req-l1"><span class="badge ${done ? 'done' : 'pending'}">${done ? '완료' : '대기'}</span>
          <span class="req-title">${esc(r.title || '')}</span>${r.need_lyrics ? '<span class="req-tag">가사 포함</span>' : ''}</div>
          ${sub ? `<div class="req-sub">${esc(sub)}</div>` : ''}
          <div class="req-date">${esc(formatReqDate(r.created_at))}</div>
        </div>`;
      }
      if (hidden > 0) html += `<div class="req-empty">내 보관함에 ${hidden}건 더 있어요.</div>`;
    }
    html += '</div>';
    return html;
  }

  function updateRequestMounts() {
    const sm = $('#searchReqMount');
    if (sm) sm.innerHTML = requestsSectionHtml('search');
    const lm = $('#libraryReqMount');
    if (lm) lm.innerHTML = requestsSectionHtml('library');
    const settingsOpen = state.settingsOpen;
    if (settingsOpen) renderSettingsInfo();
    const cur = currentTrack();
    if (cur && mediaMode(cur) === 'none') updatePendingPanel(cur);
  }

  function requestFormHtml(q) {
    const drafts = state.reqDrafts;
    const titleVal = drafts ? drafts.title : q;
    const artistVal = drafts ? drafts.artist : '';
    const noteVal = drafts ? drafts.note : '';
    return `<div class="form-card" id="reqForm">
      <div class="fh">${icon('plus')}서버에 추가 요청</div>
      <div class="fsub">찾는 곡이 없어요. 요청을 남기면 서버 관리자가 확인한 뒤 추가해요.</div>
      <div class="flabel">곡명 *</div>
      <input class="finput" id="reqTitle" type="text" maxlength="${MAX_TITLE}" value="${esc(titleVal)}" placeholder="곡명" autocomplete="off" enterkeyhint="next">
      <div class="flabel">가수</div>
      <input class="finput" id="reqArtist" type="text" maxlength="${MAX_ARTIST}" value="${esc(artistVal)}" placeholder="가수 이름 (선택)" autocomplete="off">
      <button class="fcheck" id="reqLyrics" type="button" aria-pressed="${state.reqNeedLyrics ? 'true' : 'false'}"><span class="box" aria-hidden="true">${icon('check')}</span>가사(.lrc) 포함 요청</button>
      <div class="flabel">메모</div>
      <textarea class="farea" id="reqNote" maxlength="${MAX_NOTE}" placeholder="예: 라이브 버전도 같이 부탁해요 (선택)">${esc(noteVal)}</textarea>
      <button class="submit" id="reqSubmit" type="button">${icon('plus')}서버에 추가 요청</button>
      <div class="fstatus${state.reqStatusError ? ' error' : ''}" id="reqStatus">${esc(state.reqStatus)}</div>
      <div class="ffoot"><b>순수 음원 기준 · 가사 싱크</b>로 요청해요. 영상·MV 없이 합법 음원(.mp3)과 가사(.lrc)만 사용하며, 유튜브·외부 사이트에서 음원이나 가사를 가져오지 않아요. 관리자가 서버에 추가하면 차트에 나타나요.</div>
    </div>`;
  }

  function searchMatch(track, ql) {
    const hay = `${track.title} ${track.artist} ${track.tags.join(' ')} ${lyricsRawFor(track)}`.normalize('NFC').toLowerCase();
    return hay.includes(ql);
  }

  function renderSearch() {
    const panel = $('#searchPanel'), home = $('#homePanel');
    if (!panel || !home) return;
    if (!state.searchOpen) {
      panel.hidden = true; home.hidden = false; panel.innerHTML = '';
      return;
    }
    // 사용자가 요청 폼에 입력하던 내용은 가사 로딩 등으로 다시 그릴 때 보존
    const existingForm = $('#reqForm');
    if (existingForm) {
      state.reqDrafts = {
        title: ($('#reqTitle') || {}).value || '',
        artist: ($('#reqArtist') || {}).value || '',
        note: ($('#reqNote') || {}).value || ''
      };
    }
    home.hidden = true; panel.hidden = false;
    const q = state.query.trim();
    const ql = q.normalize('NFC').toLowerCase();
    const results = q ? state.tracks.filter((t) => searchMatch(t, ql)) : state.tracks;
    let html = `<div class="search-head"><b>${q ? `‘${esc(q)}’ 검색 결과` : '전체 곡'}</b><span>${results.length}곡</span></div>`;
    if (q) html += '<div class="search-hint">곡명·가수·테마·가사 본문에서 실시간으로 찾았어요.</div>';
    if (results.length) {
      html += `<div class="search-result-list">${results.map((t) => rowHtml(t)).join('')}</div>`;
    } else if (q && !state.loaded) {
      html += '<div class="lib-empty">차트를 불러오는 중…</div>';
    } else if (q && state.loadError) {
      html += `<div class="lib-empty">차트를 불러오지 못해 검색할 수 없어요.<br>${esc(state.loadError)}</div>`;
    } else if (q) {
      html += `<div class="empty-card">
        <div class="orb" aria-hidden="true">${icon('search')}</div>
        <h3>‘${esc(q)}’에 대한 검색 결과가 없어요</h3>
        <p>가수명·테마 등 다른 키워드로 찾아보거나,<br>아래에서 서버에 곡과 가사를 추가 요청해 보세요.</p>
      </div>${requestFormHtml(q)}`;
    }
    html += `<div id="searchReqMount">${requestsSectionHtml('search')}</div>`;
    panel.innerHTML = html;
  }

  function renderMini() {
    const t = currentTrack();
    const miniArt = $('#miniArt'), miniTitle = $('#miniTitle'), miniArtist = $('#miniArtist'), miniPlay = $('#miniPlay');
    if (!t) {
      if (miniTitle) miniTitle.textContent = 'NARI';
      if (miniArtist) miniArtist.textContent = state.loadError ? '차트 연결을 확인해 주세요' : '곡을 골라보세요';
      if (miniArt) { miniArt.className = 'art pal-0 mini-art'; setCover(miniArt, null); }
    } else {
      if (miniArt) { const cl = miniArt.classList.contains('has-cover'); miniArt.className = `art pal-${t.palette} mini-art${cl ? ' has-cover' : ''}`; setCover(miniArt, t); }
      if (miniTitle) miniTitle.textContent = t.title;
      if (miniArtist) miniArtist.textContent = t.artist;
    }
    if (miniPlay) {
      miniPlay.innerHTML = icon(state.playing ? 'pause' : 'play');
      miniPlay.setAttribute('aria-label', state.playing ? '일시정지' : '재생');
    }
    updateProgressUI();
  }

  function renderPlayerLike() {
    const t = currentTrack();
    const btn = $('#playerLike'); if (!btn) return;
    const liked = isLiked(t);
    btn.classList.toggle('on', liked);
    btn.setAttribute('aria-pressed', String(liked));
    btn.setAttribute('aria-label', liked ? '좋아요 해제' : '좋아요');
    btn.innerHTML = icon(liked ? 'heart-fill' : 'heart');
  }

  function clearYoutubeEmbed() {
    const wrap = $('#ytFrameWrap');
    if (wrap) { wrap.innerHTML = ''; delete wrap.dataset.videoId; }
  }

  // 플레이어 상단 영역: 로컬 아트 / 공식 YouTube 임베드(16:9) / 음원 준비 중 안내 중 하나만 보인다.
  function setLyricsExpanded(expanded) {
    const t = currentTrack();
    if (expanded && (!t || mediaMode(t) !== 'local' || !t.lyricsUrl)) return;
    state.lyricsExpanded = !!expanded;
    const player = $('#player'), btn = $('#lyricExpand'), title = $('#playerTitle'), close = $('#playerClose');
    if (player) player.classList.toggle('lyrics-expanded', state.lyricsExpanded);
    if (btn) {
      btn.textContent = state.lyricsExpanded ? '앨범 보기' : '전체 가사';
      btn.setAttribute('aria-expanded', String(state.lyricsExpanded));
    }
    if (close) close.setAttribute('aria-label', state.lyricsExpanded ? '전체 가사 닫기' : '플레이어 닫기');
    if (title) title.setAttribute('aria-live', 'polite');
    requestAnimationFrame(() => updateLyricHighlight(true));
  }

  function syncMediaPanels(t) {
    const bigWrap = $('#bigArtWrap'), yt = $('#ytEmbed'), wrap = $('#ytFrameWrap'), pend = $('#mediaPending');
    const mode = t ? mediaMode(t) : 'local';
    if (mode !== 'local' && state.lyricsExpanded) setLyricsExpanded(false);
    const lyricExpand = $('#lyricExpand'); if (lyricExpand) lyricExpand.hidden = mode !== 'local' || !t || !t.lyricsUrl;
    if (bigWrap) bigWrap.hidden = mode !== 'local';
    if (yt) yt.hidden = mode !== 'youtube';
    if (pend) pend.hidden = mode !== 'none';
    if (mode === 'youtube' && state.playerOpen && t && t.youtubeId) {
      if (wrap && wrap.dataset.videoId !== t.youtubeId) {
        wrap.dataset.videoId = t.youtubeId;
        state.playing = true;
        wrap.innerHTML = `<iframe class="yt-frame" src="${YT_EMBED_BASE}${t.youtubeId}${YT_EMBED_PARAMS}" title="${esc(t.title)} — ${esc(t.artist)} 공식 YouTube 플레이어" referrerpolicy="strict-origin-when-cross-origin" allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share" allowfullscreen></iframe>`;
      }
    } else if (wrap && (wrap.innerHTML || wrap.dataset.videoId)) {
      wrap.innerHTML = '';
      delete wrap.dataset.videoId;
    }
    if (mode === 'none' && t) updatePendingPanel(t);
  }

  function renderPlayer() {
    const player = $('#player'); if (!player) return;
    const t = currentTrack();
    const bigArt = $('#bigArt');
    if (!t) {
      $('#playerTitle').textContent = 'NARI';
      $('#playerArtist').textContent = '곡을 골라보세요';
      if (bigArt) { bigArt.className = 'art pal-0 bigart'; setCover(bigArt, null); }
      syncMediaPanels(null);
      return;
    }
    if (bigArt) { const cl = bigArt.classList.contains('has-cover'); bigArt.className = `art pal-${t.palette} bigart${cl ? ' has-cover' : ''}`; setCover(bigArt, t); }
    $('#playerTitle').textContent = t.title;
    $('#playerArtist').textContent = t.artist;
    if (playerAmbientEl) {
      const p = PALETTES[t.palette % PALETTES.length];
      playerAmbientEl.style.setProperty('--amb-a', p.a.join(','));
      playerAmbientEl.style.setProperty('--amb-b', p.b.join(','));
      playerAmbientEl.style.setProperty('--amb-c', p.c.join(','));
    }
    syncMediaPanels(t);
    renderPlayerLike();
    renderLyrics();
    renderProgressControls();
    syncPlaybackUI();
  }

  function renderLyrics() {
    const linesEl = $('#lyricLines'), statusEl = $('#lyricStatus');
    if (!linesEl || !statusEl) return;
    const t = currentTrack();
    if (!t) {
      statusEl.textContent = '';
      linesEl.innerHTML = '<div class="no-lyric">곡을 골라주세요.</div>';
      linesEl.dataset.renderKey = '';
      return;
    }
    // v2.2: 로컬 MP3가 아직 없는 곡(YouTube 임베드/준비 중)은 가사 대신 안내를 보여 준다.
    const mode = mediaMode(t);
    if (mode === 'youtube' || mode === 'none') {
      statusEl.textContent = '가사 준비 중';
      const pendingKey = t.key + '|pending-' + mode;
      if (linesEl.dataset.renderKey !== pendingKey) {
        linesEl.dataset.renderKey = pendingKey;
        linesEl.innerHTML = `<div class="no-lyric">${mode === 'youtube' ? '공식 YouTube 플레이어로 듣는 중이에요.<br>로컬 음원과 가사(.lrc)가 준비되면 여기에 싱크 가사가 표시돼요.' : '음원이 준비되면 여기에 싱크 가사가 표시돼요.'}</div>`;
        linesEl.scrollTop = 0;
      }
      return;
    }
    const entry = ensureLyrics(t);
    let status = '싱크 가사', html = '', key = '';
    if (!t.lyricsUrl) {
      status = '가사 없음';
      html = '<div class="no-lyric">이 곡은 아직 등록된 가사가 없어요.</div>';
      key = t.key + '|none';
    } else if (!entry || entry.status === 'loading') {
      status = '가사 불러오는 중';
      html = '<div class="no-lyric">가사를 불러오는 중…</div>';
      key = t.key + '|loading';
    } else if (entry.status === 'error') {
      status = '가사 없음';
      html = '<div class="no-lyric">가사를 불러오지 못했어요.</div>';
      key = t.key + '|error';
    } else if (!entry.lines.length) {
      status = '가사 없음';
      html = '<div class="no-lyric">이 곡은 아직 등록된 가사가 없어요.</div>';
      key = t.key + '|empty';
    } else if (entry.synced) {
      status = '싱크 가사';
      html = entry.lines.map((ln) => `<div class="line${ln.text ? '' : ' instrumental'}" data-time="${ln.time}" role="button" tabindex="0">${esc(ln.text || '')}</div>`).join('');
      key = t.key + '|sync';
    } else {
      status = '가사';
      html = entry.lines.map((ln) => `<div class="line">${esc(ln.text)}</div>`).join('');
      key = t.key + '|plain';
    }
    statusEl.textContent = status;
    if (linesEl.dataset.renderKey !== key) {
      linesEl.dataset.renderKey = key;
      linesEl.innerHTML = html;
      linesEl.scrollTop = 0;
    }
    updateLyricHighlight(true);
  }

  function renderProgressControls() {
    const shuffleBtn = $('#shuffleBtn'), repeatBtn = $('#repeatBtn'), repeatOne = $('#repeatOne');
    if (shuffleBtn) {
      shuffleBtn.classList.toggle('is-on', state.shuffle);
      shuffleBtn.setAttribute('aria-pressed', String(state.shuffle));
    }
    if (repeatBtn) {
      repeatBtn.classList.toggle('is-on', state.repeat !== 'off');
      repeatBtn.setAttribute('aria-pressed', String(state.repeat !== 'off'));
      repeatBtn.setAttribute('aria-label', state.repeat === 'one' ? '한 곡 반복' : state.repeat === 'all' ? '전체 반복' : '반복 꺼짐');
    }
    if (repeatOne) repeatOne.hidden = state.repeat !== 'one';
    updateProgressUI();
  }

  function updateProgressUI() {
    const seek = $('#seek'), curEl = $('#curTime'), totalEl = $('#totalTime'), miniProg = $('#miniProgress');
    const dur = state.duration, cur = state.currentTime;
    const pct = dur > 0 ? clamp(cur / dur * 100, 0, 100) : 0;
    if (seek) {
      seek.style.setProperty('--p', pct.toFixed(2) + '%');
      if (!state.seeking) seek.value = String(Math.round(pct * 10));
      seek.disabled = !(dur > 0);
    }
    if (curEl) curEl.textContent = fmtTime(cur);
    if (totalEl) totalEl.textContent = fmtTime(dur);
    if (miniProg) miniProg.style.width = pct.toFixed(2) + '%';
  }

  function syncPlaybackUI() {
    const player = $('#player'), miniPlay = $('#miniPlay'), playerPlay = $('#playerPlay'), playerState = $('#playerState');
    const app = $('#app');
    if (app) app.classList.toggle('player-open', state.playerOpen);
    if (player) player.classList.toggle('is-playing', !!state.playing);
    if (miniPlay) {
      miniPlay.innerHTML = icon(state.playing ? 'pause' : 'play');
      miniPlay.setAttribute('aria-label', state.playing ? '일시정지' : '재생');
    }
    if (playerPlay) {
      playerPlay.innerHTML = icon(state.playing ? 'pause' : 'play');
      playerPlay.setAttribute('aria-label', state.playing ? '일시정지' : '재생');
    }
    if (playerState) playerState.textContent = state.playing ? '지금 재생 중' : '일시정지';
    if ('mediaSession' in navigator) {
      try { navigator.mediaSession.playbackState = state.playing ? 'playing' : 'paused'; } catch (_) {}
    }
  }

  function renderSettingsInfo() {
    const status = $('#serverStatus'), tc = $('#settingsTrackCount'), rc = $('#settingsReqCount');
    if (status) {
      if (!state.loaded) { status.className = 'ok'; status.innerHTML = '<i class="dot"></i>연결 중'; }
      else if (state.loadError) { status.className = 'bad'; status.innerHTML = '<i class="dot bad"></i>연결 안 됨'; }
      else { status.className = 'ok'; status.innerHTML = '<i class="dot"></i>연결됨'; }
    }
    if (tc) tc.textContent = state.loaded && !state.loadError ? `${state.tracks.length}곡` : '—';
    if (rc) rc.textContent = !state.requestsLoaded ? '—' : (state.requestsError ? '불러오기 실패' : `${state.requests.length}건`);
  }

  function renderAll() {
    renderChips();
    renderHero();
    renderTrackList();
    renderBrowse();
    renderLibrary();
    renderSearch();
    renderMini();
    renderPlayer();
    renderSettingsInfo();
  }

  // --------------------------------------------------------------- playback --
  function setAudioSource(track) {
    if (!audio) return;
    state.currentTime = 0; state.duration = 0; state.playing = false;
    const mode = mediaMode(track);
    if (track && track.streamUrl && (mode === 'local' || mode === 'error')) {
      if (audio.getAttribute('src') !== track.streamUrl) {
        audio.setAttribute('src', track.streamUrl);
        try { audio.load(); } catch (_) {}
      }
    } else {
      audio.removeAttribute('src');
      try { audio.load(); } catch (_) {}
    }
  }

  function stopLocalAudio() {
    state.playing = false;
    state.currentTime = 0; state.duration = 0;
    if (!audio) return;
    try { audio.pause(); } catch (_) {}
    if (audio.getAttribute('src')) {
      audio.removeAttribute('src');
      try { audio.load(); } catch (_) {}
    }
  }

  let failureToastKey = '';
  // 로컬 MP3 재생이 실패하면 실제로 파일이 없는지(404) 한 번만 확인해서
  //   youtube_id 있음 → 'youtube' (공식 iframe 임베드), 없음 → 'none' (영상 ID 연결 전 · 요청함 저장)
  //   으로 전환한다. 파일이 있는데 일시적으로 실패한 경우는 상태를 남기지 않고 다시 시도할 수 있게 한다.
  function handlePlaybackFailure(track) {
    if (!track) return;
    state.playing = false;
    syncPlaybackUI();
    renderTrackList();
    const known = state.media[track.key];
    if (known === 'youtube' || known === 'none') return;
    if (known === 'error') {
      delete state.media[track.key];
      if (failureToastKey !== track.key) {
        failureToastKey = track.key;
        toast('음원을 잠시 불러오지 못했어요. 다시 눌러 주세요.', 2600);
      }
      return;
    }
    if (state.mediaProbe[track.key]) return;
    if (!track.streamUrl) {
      state.media[track.key] = track.youtubeId ? 'youtube' : 'none';
      afterMediaResolved(track);
      return;
    }
    state.mediaProbe[track.key] = true;
    fetch(track.streamUrl, { headers: { Range: 'bytes=0-0' }, cache: 'no-store' })
      .then((res) => {
        if (res.status === 404) state.media[track.key] = track.youtubeId ? 'youtube' : 'none';
        else if (res.ok) state.media[track.key] = 'error';   // 파일은 있는데 브라우저가 못 읽은 경우
        else state.media[track.key] = 'error';
      })
      .catch(() => { /* 네트워크 오류: 상태를 남기지 않는다 */ })
      .finally(() => {
        state.mediaProbe[track.key] = false;
        if (currentTrack() !== track) return;
        afterMediaResolved(track);
      });
  }

  function afterMediaResolved(track) {
    const mode = mediaMode(track);
    if (mode === 'error') delete state.media[track.key];
    if (mode === 'youtube' || mode === 'none') stopLocalAudio();
    renderPlayer(); renderLyrics(); renderTrackList(); renderMini();
    if (mode === 'youtube') toast('로컬 음원 준비 중 · 공식 YouTube 플레이어로 열었어요', 2200);
    else if (mode === 'none') toast('음원 준비 중 · 영상 ID 연결 전', 2200);
    else if (mode === 'error') toast('음원을 불러오지 못했어요. 잠시 후 다시 시도해 주세요.', 2600);
  }

  function selectTrack(index, autoplay, opts) {
    opts = opts || {};
    const t = state.tracks[index];
    if (!t) return;
    const changed = index !== state.current || opts.force;
    state.current = index;
    if (changed) {
      // 자동재생이 아닌 선택(첫 로드 등)에서는 <audio> 소스를 미리 받지 않는다 —
      //   아직 서버에 없는 곡이 로드 직후 404 를 내지 않게 하기 위해서.
      if (autoplay) setAudioSource(t); else stopLocalAudio();
      updateMediaSessionMetadata();
      if (t.lyricsUrl && mediaMode(t) === 'local') ensureLyrics(t);
      renderPlayer();
    } else if (t.lyricsUrl && mediaMode(t) === 'local' && !state.lyricsCache.has(t.lyricsUrl)) {
      ensureLyrics(t);
    }
    renderMini();
    renderTrackList();
    renderHero();
    if (state.searchOpen) renderSearch();
    if (state.tab === 'library') renderLibrary();
    if (autoplay) playCurrent();
    else { syncPlaybackUI(); renderProgressControls(); }
  }

  function playCurrent() {
    const t = currentTrack();
    if (!t) { toast('재생할 곡이 없어요'); return; }
    const mode = mediaMode(t);
    if (mode === 'youtube') {
      if (!state.playerOpen) { openPlayer(); return; }
      if (ytCmd('playVideo')) {
        state.playing = true;
        syncPlaybackUI();
        renderTrackList();
      } else {
        toast('공식 YouTube 플레이어 안에서 재생을 눌러 주세요', 1900);
      }
      return;
    }
    if (mode === 'none') {
      if (!state.playerOpen) openPlayer();
      else toast('음원 준비 중 · 영상 ID 연결 전', 1900);
      return;
    }
    if (!t.streamUrl) { toast('이 곡은 음원 주소가 없어요'); return; }
    if (!audio.getAttribute('src')) {
      audio.setAttribute('src', t.streamUrl);
      try { audio.load(); } catch (_) {}
    }
    let p;
    try { p = audio.play(); } catch (_) { p = null; }
    if (p && typeof p.catch === 'function') {
      p.catch((err) => {
        if (err && err.name === 'AbortError') return;
        if (err && err.name === 'NotAllowedError') { state.playing = false; syncPlaybackUI(); renderTrackList(); return; }
        // 아직 서버에 없는 곡이면 오류 토스트 대신 실제 404 여부를 확인해 YouTube 임베드/준비 중 상태로 바꾼다.
        handlePlaybackFailure(currentTrack());
      });
    }
  }

  function togglePlay() {
    if (!audio) return;
    const t = currentTrack();
    const mode = t ? mediaMode(t) : 'local';
    if (mode === 'none') { playCurrent(); return; }
    if (mode === 'youtube') {
      if (!state.playerOpen) { openPlayer(); return; }
      if (state.playing) {
        ytCmd('pauseVideo');
        state.playing = false;
      } else {
        ytCmd('playVideo');
        state.playing = true;
      }
      syncPlaybackUI();
      renderTrackList();
      return;
    }
    if (audio.paused) playCurrent();
    else audio.pause();
  }

  function nextTrack(auto) {
    // 재생(다음/이전)도 사용자가 바꾼 테마 순서를 그대로 따른다
    const list = orderedVisible();
    const len = list.length;
    if (!len) return;
    const curPos = list.findIndex((t) => t.idx === state.current);
    let pos;
    if (state.shuffle && len > 1) {
      do { pos = Math.floor(Math.random() * len); } while (pos === curPos);
    } else {
      pos = (curPos + 1) % len;
    }
    if (auto && !state.shuffle && pos === 0 && state.repeat === 'off') {
      state.playing = false; state.currentTime = state.duration;
      syncPlaybackUI(); updateProgressUI(); renderTrackList(); return;
    }
    selectTrack(list[pos].idx, true);
  }

  function prevTrack() {
    const list = orderedVisible();
    if (!list.length) return;
    if (audio && audio.currentTime > 3) {
      audio.currentTime = 0; state.currentTime = 0;
      updateLyricHighlight(true); updateProgressUI();
      return;
    }
    const curPos = list.findIndex((t) => t.idx === state.current);
    const pos = curPos <= 0 ? list.length - 1 : curPos - 1;
    selectTrack(list[pos].idx, true);
  }

  function toggleShuffle() {
    state.shuffle = !state.shuffle;
    renderProgressControls();
    toast(state.shuffle ? '셔플 켜짐' : '셔플 꺼짐', 1300);
  }
  function cycleRepeat() {
    state.repeat = state.repeat === 'off' ? 'all' : state.repeat === 'all' ? 'one' : 'off';
    if (audio) audio.loop = state.repeat === 'one';
    renderProgressControls();
    toast(state.repeat === 'off' ? '반복 꺼짐' : state.repeat === 'all' ? '전체 반복' : '한 곡 반복', 1300);
  }
  function toggleLike(index) {
    const t = state.tracks[index];
    if (!t) return;
    if (state.likes.has(t.key)) state.likes.delete(t.key); else state.likes.add(t.key);
    persistLikes();
    renderTrackList();
    if (state.searchOpen) renderSearch();
    if (state.tab === 'library') renderLibrary();
    renderPlayerLike();
  }

  // ------------------------------------------------------------ order edit ---
  // 곡 행을 450ms 길게 누르면 순서 편집 모드. 바뀐 순서는 테마별 localStorage(nari_order_<테마>)에 즉시 저장.
  function enterOrderEdit() {
    if (state.editing) return true;
    const list = orderedVisible();
    if (list.length < 2) { toast('순서를 바꾸려면 곡이 2곡 이상 필요해요', 1800); return false; }
    state.editing = true;
    renderTrackList();
    try { if (navigator.vibrate) navigator.vibrate(12); } catch (_) {}
    toast('순서 편집 — 위·아래로 옮긴 뒤 완료를 눌러요', 2000);
    return true;
  }
  function exitOrderEdit() {
    if (!state.editing) return;
    state.editing = false; state.dragKey = null;
    renderTrackList();
  }
  function moveTrackByStep(trackIdx, dir) {
    const list = orderedVisible();
    const i = list.findIndex((t) => t.idx === trackIdx);
    const j = i + dir;
    if (i < 0 || j < 0 || j >= list.length) return;
    const tmp = list[i]; list[i] = list[j]; list[j] = tmp;
    saveOrderKeys(themeKey(), list.map((t) => t.key));
    renderTrackList();
    const btn = $(`#trackList .row[data-track="${trackIdx}"] .mv[data-move="${dir > 0 ? 'down' : 'up'}"]`);
    if (btn && !btn.disabled) { try { btn.focus({ preventScroll: true }); } catch (_) {} }
  }
  function resetCurrentOrder() {
    clearOrder(themeKey());
    renderTrackList();
    toast('기본 순서로 되돌렸어요', 1400);
  }

  // 끌어서 이동 (터치 핸들 ⋮⋮)
  let dragState = null;
  function dragReposition(y) {
    if (!dragState) return;
    const { row, list } = dragState;
    const others = $$('.row[data-track]', list).filter((r) => r !== row);
    let before = null;
    for (const r of others) {
      const rc = r.getBoundingClientRect();
      if (y < rc.top + rc.height / 2) { before = r; break; }
    }
    if (before) { if (row.nextElementSibling !== before) list.insertBefore(row, before); }
    else if (list.lastElementChild !== row) list.appendChild(row);
  }
  function dragPump() {
    if (!dragState) return;
    const sc = $('#homeScroll');
    if (sc) {
      const r = sc.getBoundingClientRect();
      const y = dragState.lastY;
      const edge = 76;
      let dy = 0;
      if (y < r.top + edge) dy = -Math.min(16, (r.top + edge - y) / 3);
      else if (y > r.bottom - edge) dy = Math.min(16, (y - (r.bottom - edge)) / 3);
      if (dy) { sc.scrollTop += dy; dragReposition(dragState.lastY); }
    }
    dragState.raf = requestAnimationFrame(dragPump);
  }
  function dragStart(e, handle) {
    const row = handle.closest('#trackList .row[data-track]');
    const list = $('#trackList');
    if (!row || !list || !state.editing || dragState) return;
    e.preventDefault();
    dragState = { row, list, pointerId: e.pointerId, lastY: e.clientY, raf: 0 };
    state.dragKey = row.dataset.key || '';
    row.classList.add('dragging');
    try { handle.setPointerCapture(e.pointerId); } catch (_) {}
    dragState.raf = requestAnimationFrame(dragPump);
  }
  function dragMove(e) {
    if (!dragState || e.pointerId !== dragState.pointerId) return;
    dragState.lastY = e.clientY;
    dragReposition(e.clientY);
  }
  function dragEnd(e) {
    if (!dragState) return;
    if (e && e.pointerId !== undefined && e.pointerId !== dragState.pointerId) return;
    cancelAnimationFrame(dragState.raf);
    dragState.row.classList.remove('dragging');
    const keys = $$('#trackList .row[data-track]').map((r) => r.dataset.key || '');
    dragState = null; state.dragKey = null;
    if (keys.length && keys.every(Boolean)) saveOrderKeys(themeKey(), keys);
    renderTrackList();
  }

  function updateLyricHighlight(forceScroll) {
    const linesEl = $('#lyricLines'); if (!linesEl) return;
    const t = currentTrack(); if (!t || !t.lyricsUrl) return;
    const entry = state.lyricsCache.get(t.lyricsUrl);
    if (!entry || !entry.synced || !entry.lines.length) return;
    const lineEls = $$('.line[data-time]', linesEl);
    if (!lineEls.length) return;
    const nowMs = (state.currentTime || 0) * 1000 + 30;
    let active = -1;
    for (let i = 0; i < lineEls.length; i++) {
      const tm = Number(lineEls[i].dataset.time);
      if (tm <= nowMs) active = i; else break;
    }
    let changed = linesEl.dataset.activeLine !== String(active);
    if (changed) {
      linesEl.dataset.activeLine = String(active);
      lineEls.forEach((el, i) => {
        el.classList.toggle('past', active >= 0 && i < active);
        el.classList.toggle('now', i === active);
      });
    }
    if (active >= 0 && (changed || forceScroll)) {
      const line = lineEls[active];
      const lr = line.getBoundingClientRect();
      const cr = linesEl.getBoundingClientRect();
      const top = linesEl.scrollTop + (lr.top - cr.top) - (cr.height / 2 - lr.height / 2);
      if (linesEl.scrollTo) linesEl.scrollTo({ top: Math.max(0, top), behavior: (forceScroll || isReducedMotion()) ? 'auto' : 'smooth' });
      else linesEl.scrollTop = Math.max(0, top);
    }
  }

  function seekToTime(seconds) {
    if (!audio) return;
    const dur = state.duration;
    if (!(dur > 0)) return;
    const target = clamp(seconds, 0, dur);
    try { audio.currentTime = target; } catch (_) {}
    state.currentTime = target;
    updateProgressUI();
    updateLyricHighlight(true);
    setMediaPositionState();
  }

  // ------------------------------------------------------------ media session
  function updateMediaSessionMetadata() {
    if (!('mediaSession' in navigator) || !('MediaMetadata' in window)) return;
    const t = currentTrack(); if (!t) return;
    const icon192 = absAsset('./icon-192.png'), icon512 = absAsset('./icon-512.png');
    try {
      navigator.mediaSession.metadata = new MediaMetadata({
        title: t.title,
        artist: t.artist,
        album: t.album || 'NARI',
        artwork: t.artworkUrl ? [{src: t.artworkUrl}] : [
          { src: icon192, sizes: '192x192', type: 'image/png' },
          { src: icon512, sizes: '512x512', type: 'image/png' }
        ]
      });
    } catch (_) {}
  }
  function setMediaPositionState() {
    if (!('mediaSession' in navigator) || !navigator.mediaSession.setPositionState) return;
    const dur = state.duration;
    if (!(dur > 0) || !isFinite(dur)) return;
    try {
      navigator.mediaSession.setPositionState({
        duration: dur,
        playbackRate: audio && audio.playbackRate ? audio.playbackRate : 1,
        position: clamp(state.currentTime || 0, 0, dur)
      });
    } catch (_) {}
  }
  function setupMediaSession() {
    if (!('mediaSession' in navigator)) return;
    const safeSet = (action, handler) => { try { navigator.mediaSession.setActionHandler(action, handler); } catch (_) {} };
    safeSet('play', () => { playCurrent(); });
    safeSet('pause', () => { if (audio) audio.pause(); });
    safeSet('previoustrack', () => { prevTrack(); });
    safeSet('nexttrack', () => { nextTrack(false); });
    safeSet('seekto', (details) => {
      if (!details) return;
      if (typeof details.seekTime === 'number') seekToTime(details.seekTime);
    });
    safeSet('seekbackward', (details) => { seekToTime((state.currentTime || 0) - ((details && details.seekOffset) || 10)); });
    safeSet('seekforward', (details) => { seekToTime((state.currentTime || 0) + ((details && details.seekOffset) || 10)); });
    safeSet('stop', () => { if (audio) audio.pause(); });
  }

  // ----------------------------------------------------------------- audio ---
  function setupAudio() {
    audio = new Audio();
    audio.preload = 'metadata';
    audio.setAttribute('playsinline', '');

    audio.addEventListener('play', () => {
      state.playing = true;
      const cur = currentTrack();
      if (cur && audio.getAttribute('src')) state.media[cur.key] = 'local';
      syncPlaybackUI();
      renderTrackList();
      setMediaPositionState();
    });
    audio.addEventListener('pause', () => {
      state.playing = false;
      syncPlaybackUI();
      renderTrackList();
    });
    audio.addEventListener('loadedmetadata', () => {
      state.duration = isFinite(audio.duration) ? audio.duration : 0;
      renderProgressControls();
      setMediaPositionState();
    });
    audio.addEventListener('durationchange', () => {
      state.duration = isFinite(audio.duration) ? audio.duration : 0;
      renderProgressControls();
    });
    audio.addEventListener('timeupdate', () => {
      state.currentTime = audio.currentTime || 0;
      if (!state.duration && isFinite(audio.duration)) state.duration = audio.duration;
      updateProgressUI();
      updateLyricHighlight(false);
      const now = Date.now();
      if (now - mediaPosLast > 1000) { mediaPosLast = now; setMediaPositionState(); }
    });
    audio.addEventListener('seeked', () => {
      state.currentTime = audio.currentTime || 0;
      updateProgressUI();
      updateLyricHighlight(true);
    });
    audio.addEventListener('ended', () => {
      if (state.repeat === 'one') { audio.currentTime = 0; playCurrent(); return; }
      nextTrack(true);
    });
    audio.addEventListener('error', () => {
      if (!audio.getAttribute('src')) return;
      handlePlaybackFailure(currentTrack());
    });
  }

  // --------------------------------------------------------------- overlays --
  function pushOverlayState(kind) {
    try { history.pushState({ nariOverlay: kind }, ''); } catch (_) {}
  }
  function consumeOverlayHistory(kind, fromPop) {
    if (fromPop) return;
    try { if (history.state && history.state.nariOverlay === kind) history.back(); } catch (_) {}
  }
  function openPlayer() {
    if (!currentTrack()) { toast('먼저 곡을 골라주세요'); return; }
    if (state.playerOpen) return;
    state.playerOpen = true;
    const p = $('#player'); if (p) p.hidden = false;
    renderPlayer();
    syncPlaybackUI();
    pushOverlayState('player');
    updateLyricHighlight(true);
  }
  function closePlayer(fromPop) {
    if (!state.playerOpen) return;
    state.playerOpen = false;
    setLyricsExpanded(false);
    const p = $('#player'); if (p) p.hidden = true;
    clearYoutubeEmbed();   // 플레이어를 닫으면 임베드도 내려서 소리가 계속 나지 않게 한다
    syncPlaybackUI();
    consumeOverlayHistory('player', fromPop);
  }
  function openSettings() {
    if (state.settingsOpen) return;
    state.settingsOpen = true;
    renderThemeOptions(); renderSettingsInfo();
    const b = $('#settingsBackdrop'); if (b) b.hidden = false;
    pushOverlayState('settings');
    loadRequests();
  }
  function closeSettings(fromPop) {
    if (!state.settingsOpen) return;
    state.settingsOpen = false;
    const b = $('#settingsBackdrop'); if (b) b.hidden = true;
    consumeOverlayHistory('settings', fromPop);
  }
  function toggleSearch(force) {
    const open = typeof force === 'boolean' ? force : !state.searchOpen;
    if (state.editing) exitOrderEdit();
    state.searchOpen = open;
    const bar = $('#searchBar'), toggle = $('#searchToggle'), input = $('#searchInput');
    if (bar) bar.hidden = !open;
    if (toggle) {
      toggle.classList.toggle('accent', open);
      toggle.setAttribute('aria-expanded', String(open));
    }
    if (!open) {
      state.query = '';
      if (input) input.value = '';
      if (bar) bar.classList.remove('has-value');
      state.reqStatus = ''; state.reqStatusError = false; state.reqDrafts = null;
    } else {
      if (bar) bar.classList.toggle('has-value', !!state.query);
      loadRequests();
      setTimeout(() => { if (input) input.focus({ preventScroll: true }); }, 60);
    }
    renderSearch();
    const hs = $('#homeScroll'); if (hs) hs.scrollTop = 0;
  }
  function switchTab(tab) {
    if (!['home', 'browse', 'library'].includes(tab)) return;
    if (state.editing) exitOrderEdit();
    if (tab !== 'home' && state.searchOpen) {
      state.searchOpen = false; state.query = '';
      const bar = $('#searchBar'), input = $('#searchInput'), toggle = $('#searchToggle');
      if (bar) bar.hidden = true;
      if (input) input.value = '';
      if (toggle) { toggle.classList.remove('accent'); toggle.setAttribute('aria-expanded', 'false'); }
      renderSearch();
    }
    state.tab = tab;
    $$('.view').forEach((v) => {
      const on = v.id === `view-${tab}`;
      v.hidden = !on;
      v.classList.toggle('is-active', on);
    });
    $$('.nav-tab').forEach((b) => {
      const on = b.dataset.tab === tab;
      b.classList.toggle('is-active', on);
      if (on) b.setAttribute('aria-current', 'page'); else b.removeAttribute('aria-current');
    });
    if (tab === 'library') { renderLibrary(); loadRequests(); }
    if (tab === 'browse') renderBrowse();
  }

  // ------------------------------------------------------------ request form --
  function setReqStatus(message, isError) {
    state.reqStatus = message; state.reqStatusError = !!isError;
    const el = $('#reqStatus');
    if (el) { el.textContent = message; el.classList.toggle('error', !!isError); }
  }
  async function submitRequest() {
    if (state.submitting) return;
    const titleEl = $('#reqTitle'), artistEl = $('#reqArtist'), noteEl = $('#reqNote');
    const title = titleEl ? titleEl.value.trim() : '';
    const artist = artistEl ? artistEl.value.trim() : '';
    const note = noteEl ? noteEl.value.trim() : '';
    if (!title) {
      setReqStatus('곡명을 입력해 주세요.', true);
      if (titleEl) titleEl.focus();
      return;
    }
    if (title.length > MAX_TITLE || artist.length > MAX_ARTIST || note.length > MAX_NOTE) {
      setReqStatus('입력 길이를 조금만 줄여 주세요.', true);
      return;
    }
    state.submitting = true;
    const btn = $('#reqSubmit');
    if (btn) { btn.disabled = true; btn.innerHTML = `${icon('refresh')}보내는 중…`; }
    setReqStatus('요청을 보내는 중…', false);
    try {
      const res = await fetch('./request', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ title, artist, need_lyrics: !!state.reqNeedLyrics, note })
      });
      let data = null;
      try { data = await res.json(); } catch (_) {}
      if (res.status === 201 || (res.status === 200 && data && data.duplicate)) {
        const duplicate = !!(data && data.duplicate);
        state.submitting = false;
        state.reqStatus = duplicate ? '이미 대기 중인 요청이에요 ✓' : '요청을 보냈어요 ✓ 서버가 확인하면 차트에 추가돼요';
        state.reqStatusError = false;
        state.reqDrafts = null;
        renderSearch();
        await loadRequests();
        renderSettingsInfo();
        return;
      }
      if (res.status === 403) throw new Error('서버가 요청 접수를 막아 두었어요. (403)');
      if (res.status === 404) throw new Error('서버에 요청 기능이 없어요. (404)');
      if (res.status === 413) throw new Error('요청 내용이 너무 길어요.');
      throw new Error(`요청을 보내지 못했어요. (${res.status})`);
    } catch (err) {
      state.submitting = false;
      const msg = (err && /Failed to fetch|NetworkError|Load failed/i.test(err.message || ''))
        ? '서버에 연결할 수 없어요. 네트워크를 확인해 주세요.'
        : ((err && err.message) || '요청을 보내지 못했어요.');
      setReqStatus(msg, true);
    } finally {
      state.submitting = false;
      const b = $('#reqSubmit');
      if (b) { b.disabled = false; b.innerHTML = `${icon('plus')}서버에 추가 요청`; }
    }
  }

  // v2.2: 로컬 MP3도 없고 youtube_id도 아직 없는 곡 — 플레이어 안 "요청함 저장" 버튼
  function trackRequestPending(track) {
    if (!track) return false;
    const ttl = String(track.title).trim().toLowerCase();
    const art = String(track.artist).trim().toLowerCase();
    return state.requests.some((r) => String(r.title || '').trim().toLowerCase() === ttl
      && String(r.artist || '').trim().toLowerCase() === art
      && String(r.status || 'pending') !== 'done');
  }
  function updatePendingPanel(track) {
    const btn = $('#requestSaveBtn'), status = $('#requestSaveStatus'), sub = $('#mediaPendingSub');
    if (sub) sub.textContent = '영상 ID 연결 전 · 요청함에 저장해 두면 관리자가 확인해요';
    const saved = trackRequestPending(track);
    if (btn) {
      btn.disabled = saved || state.reqSaving;
      btn.classList.toggle('is-saved', saved);
      btn.textContent = state.reqSaving ? '저장하는 중…' : (saved ? '요청함 저장됨 ✓' : '요청함 저장');
    }
    if (status) status.textContent = saved ? '요청함에 저장돼 있어요' : '';
  }
  async function saveCurrentTrackRequest() {
    const t = currentTrack();
    if (!t || state.reqSaving || trackRequestPending(t)) return;
    state.reqSaving = true;
    updatePendingPanel(t);
    try {
      const res = await fetch('./request', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ title: t.title, artist: t.artist, need_lyrics: false, note: '음원 준비 중 · 영상 ID 연결 전' })
      });
      let data = null;
      try { data = await res.json(); } catch (_) {}
      if (res.status === 201 || (res.status === 200 && data && data.duplicate)) {
        await loadRequests();
        toast(data && data.duplicate ? '이미 요청함에 있어요' : '요청함에 저장했어요 ✓', 1800);
      } else if (res.status === 403) {
        toast('서버가 요청 접수를 막아 두었어요 (403)', 2400);
      } else if (res.status === 404) {
        toast('서버에 요청 기능이 없어요 (404)', 2400);
      } else {
        toast(`요청을 저장하지 못했어요 (${res.status})`, 2400);
      }
    } catch (_) {
      toast('서버에 연결할 수 없어요', 2200);
    } finally {
      state.reqSaving = false;
      if (currentTrack() && currentTrack().key === t.key) updatePendingPanel(t);
    }
  }

  // ---------------------------------------------------------------- events ---
  function bindEvents() {
    document.addEventListener('load', (e) => {
      const im = e.target;
      if (im instanceof HTMLImageElement && im.classList.contains('album-cover')) im.parentElement?.classList.add('has-cover');
    }, true);
    document.addEventListener('error', (e) => {
      const im = e.target;
      if (im instanceof HTMLImageElement && im.classList.contains('album-cover')) {
        im.hidden = true; im.parentElement?.classList.remove('has-cover');
      }
    }, true);
    document.addEventListener('click', (e) => {
      const target = e.target;
      if (!(target instanceof Element)) return;
      // 길게 누르기로 편집 모드에 들어간 직후, 손을 떼며 발생하는 click 1회만 무시
      if (lpSuppressUntil && Date.now() <= lpSuppressUntil && !target.closest('.order-bar') && !target.closest('.mv') && !target.closest('.drag')) {
        lpSuppressUntil = 0;
        return;
      }

      const mvBtn = target.closest('[data-move]');
      if (mvBtn) {
        moveTrackByStep(Number(mvBtn.dataset.track), mvBtn.dataset.move === 'up' ? -1 : 1);
        return;
      }
      if (target.closest('#orderDone')) { exitOrderEdit(); toast('순서를 저장했어요', 1300); return; }
      if (target.closest('#orderReset')) { resetCurrentOrder(); return; }

      const themeBtn = target.closest('[data-settheme]');
      if (themeBtn) {
        applyTheme(themeBtn.dataset.settheme, true);
        const t = THEMES[state.theme];
        if (t) toast(`테마 · ${t.name}`, 1400);
        return;
      }
      if (target.closest('#settingsClose') || target.id === 'settingsBackdrop') { closeSettings(false); return; }
      if (target.closest('.js-gear')) { openSettings(); return; }

      const tabBtn = target.closest('.nav-tab[data-tab]');
      if (tabBtn) { switchTab(tabBtn.dataset.tab); return; }

      const refreshBtn = target.closest('[data-refresh-req]');
      if (refreshBtn) { loadRequests().then((ok) => toast(ok ? '요청 목록을 새로 불러왔어요' : '요청 목록을 불러오지 못했어요', 1500)); return; }

      const retryPl = target.closest('#retryPlaylist');
      if (retryPl) { loadPlaylist(); return; }

      const chip = target.closest('[data-chip]');
      if (chip) {
        if (state.editing) exitOrderEdit();
        const c = chip.dataset.chip;
        state.chip = state.chip === c ? '' : c;
        renderChips(); renderHero(); renderTrackList(); renderBrowse();
        const sc = $('#homeScroll'); if (sc) sc.scrollTo({ top: 0, behavior: isReducedMotion() ? 'auto' : 'smooth' });
        return;
      }
      const browseChip = target.closest('[data-browse-chip]');
      if (browseChip) {
        if (state.editing) exitOrderEdit();
        state.chip = state.chip === browseChip.dataset.browseChip ? '' : browseChip.dataset.browseChip;
        renderChips(); renderHero(); renderTrackList(); renderBrowse();
        switchTab('home');
        const sc = $('#homeScroll'); if (sc) sc.scrollTop = 0;
        return;
      }
      if (target.closest('#searchToggle')) { toggleSearch(); return; }
      if (target.closest('#searchClear')) {
        state.query = '';
        const input = $('#searchInput'); if (input) { input.value = ''; input.focus(); }
        const bar = $('#searchBar'); if (bar) bar.classList.remove('has-value');
        state.reqStatus = ''; state.reqStatusError = false; state.reqDrafts = null;
        renderSearch();
        return;
      }
      if (target.closest('#chartAll')) {
        if (state.chip) {
          if (state.editing) exitOrderEdit();
          state.chip = '';
          renderChips(); renderHero(); renderTrackList(); renderBrowse();
        } else switchTab('browse');
        return;
      }

      // 좋아요 버튼을 행 클릭보다 먼저 처리
      const likeBtn = target.closest('[data-like]');
      if (likeBtn) {
        toggleLike(Number(likeBtn.dataset.like));
        return;
      }

      if (target.closest('#heroCard')) {
        if (state.editing) exitOrderEdit();
        const t = state.tracks[state.heroIdx] || state.tracks[0];
        if (t) { selectTrack(t.idx, true); openPlayer(); }
        else if (state.loadError) loadPlaylist();
        return;
      }

      const trackEl = target.closest('[data-track]');
      if (trackEl) {
        if (state.editing) return;   // 편집 중에는 행 탭으로 재생하지 않는다
        const idx = Number(trackEl.dataset.track);
        selectTrack(idx, true);
        openPlayer();
        return;
      }

      if (target.closest('#miniPrev')) { e.stopPropagation(); prevTrack(); return; }
      if (target.closest('#miniPlay')) { e.stopPropagation(); togglePlay(); return; }
      if (target.closest('#miniNext')) { e.stopPropagation(); nextTrack(false); return; }
      if (target.closest('#miniPlayer')) { openPlayer(); return; }

      if (target.closest('#lyricExpand') || target.closest('#bigArtWrap')) {
        setLyricsExpanded(!state.lyricsExpanded); return;
      }
      if (target.closest('#playerClose')) { if (state.lyricsExpanded) setLyricsExpanded(false); else closePlayer(false); return; }
      if (target.closest('#playerPlay')) { togglePlay(); return; }
      if (target.closest('#prevBtn')) { prevTrack(); return; }
      if (target.closest('#nextBtn')) { nextTrack(false); return; }
      if (target.closest('#shuffleBtn')) { toggleShuffle(); return; }
      if (target.closest('#repeatBtn')) { cycleRepeat(); return; }
      if (target.closest('#playerLike')) { toggleLike(state.current); return; }

      const lineEl = target.closest('.line[data-time]');
      if (lineEl) {
        if (!state.lyricsExpanded) { setLyricsExpanded(true); return; }
        if (lineEl.classList.contains('instrumental')) return;
        const ms = Number(lineEl.dataset.time);
        if (isFinite(ms)) seekToTime(ms / 1000);
        return;
      }

      if (target.closest('#reqLyrics')) {
        state.reqNeedLyrics = !state.reqNeedLyrics;
        const btn = $('#reqLyrics');
        if (btn) btn.setAttribute('aria-pressed', String(state.reqNeedLyrics));
        return;
      }
      if (target.closest('#reqSubmit')) { submitRequest(); return; }
      if (target.closest('#requestSaveBtn')) { saveCurrentTrackRequest(); return; }
    });

    // ---- long-press(450ms) → 순서 편집 모드 / 핸들 드래그 ----
    let lpTimer = null, lpOrigin = null, lpGestureFired = false;
    const cancelLongPress = () => { if (lpTimer) { clearTimeout(lpTimer); lpTimer = null; } lpOrigin = null; };

    document.addEventListener('pointerdown', (e) => {
      const target = e.target instanceof Element ? e.target : null;
      if (!target) return;
      const handle = target.closest('#trackList .row .drag');
      if (handle && state.editing) { dragStart(e, handle); return; }
      if (state.editing) return;
      if (target.closest('button')) return;
      const row = target.closest('#trackList .row[data-track]');
      if (!row) return;
      if (e.pointerType === 'mouse' && e.button !== 0) return;
      lpOrigin = { x: e.clientX, y: e.clientY };
      lpGestureFired = false;
      clearTimeout(lpTimer);
      lpTimer = setTimeout(() => {
        lpTimer = null; lpOrigin = null;
        lpGestureFired = true;
        enterOrderEdit();
      }, LONG_PRESS_MS);
    }, true);

    document.addEventListener('pointermove', (e) => {
      if (dragState) { dragMove(e); return; }
      if (lpTimer && lpOrigin && (Math.abs(e.clientX - lpOrigin.x) > 10 || Math.abs(e.clientY - lpOrigin.y) > 10)) cancelLongPress();
    }, true);

    const onPointerDone = (e) => {
      cancelLongPress();
      if (lpGestureFired) { lpSuppressUntil = Date.now() + 180; lpGestureFired = false; }
      if (dragState) dragEnd(e);
    };
    document.addEventListener('pointerup', onPointerDone, true);
    document.addEventListener('pointercancel', onPointerDone, true);
    document.addEventListener('contextmenu', (e) => {
      const t = e.target instanceof Element ? e.target : null;
      if (t && t.closest('#trackList .row[data-track]')) e.preventDefault();
    });

    document.addEventListener('keydown', (e) => {
      const t = e.target;
      if (e.key === 'Escape') {
        if (state.editing) { exitOrderEdit(); return; }
        if (state.settingsOpen) { closeSettings(false); return; }
        if (state.playerOpen) { if (state.lyricsExpanded) setLyricsExpanded(false); else closePlayer(false); return; }
        if (state.searchOpen) { toggleSearch(false); return; }
      }
      if (e.key === 'Enter' || e.key === ' ') {
        if (!(t instanceof Element)) return;
        if (t.matches('#heroCard') || t.matches('#miniPlayer') || t.matches('.row[data-track]') || t.matches('.line[data-time]')) {
          if (t.matches('button')) return;
          e.preventDefault();
          t.click();
        }
      }
    });

    const input = $('#searchInput');
    if (input) input.addEventListener('input', (e) => {
      state.query = e.target.value || '';
      state.reqStatus = ''; state.reqStatusError = false; state.reqDrafts = null;
      const bar = $('#searchBar'); if (bar) bar.classList.toggle('has-value', !!state.query);
      renderSearch();
    });

    const seek = $('#seek');
    if (seek) {
      seek.addEventListener('input', () => {
        state.seeking = true;
        const dur = state.duration;
        if (dur > 0) {
          const target = (Number(seek.value) / 1000) * dur;
          state.currentTime = target;
          if (audio) { try { audio.currentTime = target; } catch (_) {} }
          updateProgressUI();
          updateLyricHighlight(true);
        }
      });
      const endSeek = () => { state.seeking = false; updateProgressUI(); };
      seek.addEventListener('change', endSeek);
      seek.addEventListener('pointerup', endSeek);
      seek.addEventListener('touchend', endSeek);
      seek.addEventListener('keyup', endSeek);
    }

    window.addEventListener('popstate', (e) => {
      const overlay = e.state && e.state.nariOverlay;
      if (state.settingsOpen && overlay !== 'settings') closeSettings(true);
      if (state.playerOpen && overlay !== 'player') closePlayer(true);
    });
    document.addEventListener('visibilitychange', () => {
      if (!document.hidden) { refreshCalendarTheme(); if(state.searchOpen) renderSearch(); }
    });
  }

  // ------------------------------------------------------------- service worker
  function registerServiceWorker() {
    if (!('serviceWorker' in navigator)) { state.swState = 'unsupported'; return; }
    const doRegister = () => {
      navigator.serviceWorker.register('./sw.js', { scope: './' })
        .then((reg) => {
          state.swState = reg.active ? 'ready' : 'registered';
          document.documentElement.dataset.sw = 'registered';
          if (!reg.active) reg.addEventListener('updatefound', () => { state.swState = 'registered'; });
        })
        .catch((err) => {
          state.swState = 'error';
          document.documentElement.dataset.sw = 'error';
          if (window.console && console.warn) console.warn('[NARI] service worker registration failed:', err);
        });
    };
    if (document.readyState === 'complete') doRegister();
    else window.addEventListener('load', doRegister, { once: true });
  }

  // -------------------------------------------------------------------- init --
  function setTodayLabel() {
    const el = $('#todayLabel'); if (!el) return;
    let dateText = '';
    try {
      const f = new Intl.DateTimeFormat('ko-KR', {timeZone:'Asia/Seoul', month: 'long', day: 'numeric' });
      dateText = f.format(new Date());
    } catch (_) {}
    el.textContent = `${dateText || '나리'} · ${THEMES[state.theme]?.name || '실시간 차트'} · 실시간 차트`;
  }

  function init() {
    applyTheme(loadTheme(), false);
    state.likes = new Set(loadLikes());
    state.orders = loadOrders();
    setTodayLabel();
    setInterval(refreshCalendarTheme,60000);
    setupAudio();
    setupMediaSession();
    playerAmbientEl = $('#player');
    bindEvents();
    renderThemeOptions();
    renderChips();
    renderBrowse();
    renderSearch();
    try { history.replaceState({ nariOverlay: null }, ''); } catch (_) {}
    registerServiceWorker();
    loadPlaylist();
    loadRequests();
  }

  // 테스트·진단용 최소 공개 API (비밀값 없음)
  window.NARI = Object.freeze({
    version: '2.2.5',
    calendarTheme: (iso)=>calendarTheme(new Date(iso)),
    parseLrc,
    state: () => {
      const cur = currentTrack();
      const mediaCounts = {};
      Object.keys(state.media).forEach((k) => { const v = state.media[k]; mediaCounts[v] = (mediaCounts[v] || 0) + 1; });
      return { theme: state.theme, themeMode:state.themeMode, loaded: state.loaded, loadError: state.loadError, tracks: state.tracks.length, current: state.current, playing: state.playing, tab: state.tab, chip: state.chip, query: state.query, searchOpen: state.searchOpen, shuffle: state.shuffle, repeat: state.repeat, likes: Array.from(state.likes), requests: state.requests.length, requestsError: state.requestsError, playerOpen: state.playerOpen, lyricsExpanded: state.lyricsExpanded, settingsOpen: state.settingsOpen, swState: state.swState, editing: state.editing, orderTheme: state.chip || 'all', orderKeys: Object.keys(state.orders), mediaCurrent: cur ? mediaMode(cur) : '', youtubeId: cur ? (cur.youtubeId || '') : '', mediaCounts };
    }
  });

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init, { once: true });
  else init();
})();
