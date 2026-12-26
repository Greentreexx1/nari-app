#!/usr/bin/env python3
"""NARI v2.2 playlist.json 빌더.

- 최신가요 TOP100: 지니(Genie) 실시간 TOP200 공개 차트(2026-12-26 11:00 KST 기준)에서
  1~100위의 순위·곡명·가수를 그대로 옮긴다. (출처: https://chartin.inplayteam.com/chart/genie/top200)
- 나머지 14개 테마: 앱의 실제 테마 칩 이름(CCM, 발라드, 댄스, 트로트, 힙합/R&B, 인디, OST,
  드라이브, 운동, 카페, 밤/잠잘때, 출근, 비오는날, 추억 8090)에 대표 곡 메타데이터를 채운다.
- youtube_id: 공식 YouTube 채널/공식 MV·Official Audio 임베드가 확인된 곡만 기록한다.
  (확인되지 않은 곡은 넣지 않는다 — 추측 ID 금지)
- 음원 파일은 포함하지 않는다. 파일 이름 규칙만 기록한다:
    music/<name>.mp3  → stream_url "/stream/<name>.mp3"
    lyrics/<name>.lrc → lyrics_url "/lyrics/<name>.lrc"
"""
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DATA = os.path.join(ROOT, "data")

CHART_SOURCE = "https://chartin.inplayteam.com/chart/genie/top200"
CHART_ASOF = "2026-12-26 11:00 KST"
TOP100 = "최신가요 TOP100"

# 지니 실시간 TOP100 (2026-12-26 11:00) 중 공식 YouTube 영상 임베드가 확인된 곡.
# 17위 EXO '첫 눈'은 공식 영상이 확인되지 않아 비워 두었다.
YT_IDS = {
    1: "GxChUrrY4bc",    # 머무르 — 꿈꾸던 어른이 되었나요? (머무르 MEOMURU 공식)
    2: "NPqtL1dtrlA",    # 베스티 — 연애의 조건 (1theK Official MV)
    3: "V2V9-9VhYJo",    # 아일릿 — 체포하겠어 (HYBE LABELS Official MV)
    4: "D968qfUZMUE",    # A2O LITE — NEON (A2O WORLD Official Video)
    5: "7mDDM0eBWR0",    # 소연 — 퇴사할게여 (i-dle Official Music Video)
    6: "yXQViqx6GMY",    # Mariah Carey — All I Want For Christmas Is You (Official Video)
    7: "35w8SrlepLc",    # 최유리 — 생각을 멈추다 보면 (최유리 공식 채널 Live)
    8: "XPUOHpkRAxg",    # 조선힙합 — 마음의 숲 (조선힙합 공식 채널)
    9: "9XttLI0oH0I",    # RESCENE — LOVE ATTACK (Official MV)
    10: "pey3E47eSc8",   # RESCENE — With (Official MV)
    11: "Jxgbfc89hNI",   # 아이오아이 — 갑자기 (STONE MUSIC MV)
    12: "-q_S27LbNKU",   # ATEEZ — BAD (KQ ENTERTAINMENT Official MV)
    13: "NbKH4iZqq1Y",   # WOODZ — Drowning (WOODZ - Topic 공식 오디오)
    14: "jnXxxKZ57Tw",   # Ariana Grande — Santa Tell Me (Official Audio)
    15: "U6BDbXIah-Y",   # CORTIS — REDRED (HYBE LABELS Official MV)
    16: "bMhDJ0S0OBA",   # 아일릿 — It's Me (HYBE LABELS Official MV)
    18: "h0KIWaUEIgQ",   # 한로로 — 사랑하게 될 거야 (한로로 공식 채널 MV)
    19: "rsNhWkC4neE",   # IVE — Looks Can Kill (STARSHIP MV)
    20: "VVO05mYGFY8",   # 태연 — 만찬가 (1theK MV)
}

# 14개 테마: (파일 접두사, [(곡명, 가수), ...])
THEMES = [
    ("ccm", "CCM", [
        ("은혜", "손경민"),
        ("주 은혜임을", "마커스워십"),
        ("그 사랑", "마커스워십"),
        ("호산나", "마커스워십"),
        ("주님의 은혜 넘치네", "마커스워십"),
        ("오직 예수 뿐이네", "마커스워십"),
        ("주님 마음 내게 주소서", "마커스워십"),
        ("선한 능력으로", "마커스워십"),
        ("내 모습 이대로", "제이어스"),
        ("시편 139편", "제이어스"),
        ("주 신실하심 놀라워", "어노인팅"),
        ("나 같은 죄인 살리신", "찬송가"),
    ]),
    ("ballad", "발라드", [
        ("기억의 습작", "전람회"),
        ("너에게로 또다시", "변진섭"),
        ("보고 싶다", "김범수"),
        ("그 중에 그대를 만나", "이선희"),
        ("이별택시", "김연우"),
        ("체념", "빅마마"),
        ("총 맞은 것처럼", "백지영"),
        ("사랑 안해", "백지영"),
        ("숨", "박효신"),
        ("해줄 수 없는 일", "박효신"),
        ("인연", "이선희"),
        ("미안해요", "거미"),
    ]),
    ("dance", "댄스", [
        ("Gee", "소녀시대"),
        ("Tell Me", "원더걸스"),
        ("Sorry, Sorry", "슈퍼주니어"),
        ("Fantastic Baby", "BIGBANG"),
        ("강남스타일", "싸이"),
        ("위아래", "EXID"),
        ("CHEER UP", "TWICE"),
        ("DDU-DU DDU-DU", "BLACKPINK"),
        ("LOVE DIVE", "IVE"),
        ("Hype Boy", "NewJeans"),
        ("Next Level", "aespa"),
        ("WANNABE", "ITZY"),
    ]),
    ("trot", "트로트", [
        ("테스형!", "나훈아"),
        ("아모르파티", "김연자"),
        ("찐이야", "영탁"),
        ("무조건", "박상철"),
        ("사랑의 배터리", "홍진영"),
        ("초혼", "장윤정"),
        ("어머나", "장윤정"),
        ("안동역에서", "진성"),
        ("보릿고개", "진성"),
        ("동백아가씨", "이미자"),
        ("님과 함께", "남진"),
        ("막걸리 한잔", "영탁"),
    ]),
    ("hiphop-rnb", "힙합/R&B", [
        ("Fly", "에픽하이"),
        ("Fan", "에픽하이"),
        ("눈, 코, 입", "태양"),
        ("Only Look At Me", "태양"),
        ("D (Half Moon)", "딘"),
        ("인스타그램", "딘"),
        ("양화대교", "자이언티"),
        ("No Make Up", "자이언티"),
        ("썸 (Some)", "소유 & 정기고"),
        ("주지마", "로꼬 & 화사"),
        ("팔레트 (Palette)", "아이유"),
        ("Dali, Van, Picasso", "빈지노"),
    ]),
    ("indie", "인디", [
        ("우주를 줄게", "볼빨간사춘기"),
        ("여행", "볼빨간사춘기"),
        ("Square (2017)", "백예린"),
        ("우주를 건너", "백예린"),
        ("도망가자", "선우정아"),
        ("좋니", "윤종신"),
        ("너였다면", "정승환"),
        ("끝", "권진아"),
        ("운이 좋았지", "권진아"),
        ("널 사랑하지 않아", "어반자카파"),
        ("애상", "10CM"),
        ("싸늘하다", "장기하와 얼굴들"),
    ]),
    ("ost", "OST", [
        ("My Destiny", "린"),
        ("썸데이", "김동희"),
        ("첫눈처럼 너에게 가겠다", "에일리"),
        ("Stay With Me", "찬열 & 펀치"),
        ("Beautiful", "크러쉬"),
        ("시간을 거슬러", "린"),
        ("시작", "가호"),
        ("돌덩이", "하현우"),
        ("괜찮아, 사랑이야", "크러쉬"),
        ("Always", "윤미래"),
        ("이 사랑", "다비치"),
        ("최고의 행운", "첸"),
        ("다시 너를", "매드 클라운 & 김나영"),
    ]),
    ("drive", "드라이브", [
        ("Take Me Home, Country Roads", "John Denver"),
        ("Don't Stop Believin'", "Journey"),
        ("Mr. Brightside", "The Killers"),
        ("On Top of the World", "Imagine Dragons"),
        ("Wake Me Up", "Avicii"),
        ("아로하", "조정석"),
        ("단발머리", "조용필"),
        ("비행기", "거북이"),
        ("다시 여기 바닷가", "싹쓰리"),
        ("해변의 여인", "쿨"),
        ("좋은 날", "아이유"),
        ("고백", "델리스파이스"),
    ]),
    ("workout", "운동", [
        ("Eye of the Tiger", "Survivor"),
        ("Stronger", "Kanye West"),
        ("Till I Collapse", "Eminem"),
        ("Can't Hold Us", "Macklemore & Ryan Lewis"),
        ("Believer", "Imagine Dragons"),
        ("Dynamite", "방탄소년단"),
        ("Kill This Love", "BLACKPINK"),
        ("불타오르네 (FIRE)", "방탄소년단"),
        ("뱅뱅뱅 (BANG BANG BANG)", "BIGBANG"),
        ("MIC Drop", "방탄소년단"),
        ("Lose Yourself", "Eminem"),
        ("Power", "EXO"),
    ]),
    ("cafe", "카페", [
        ("Put Your Records On", "Corinne Bailey Rae"),
        ("Don't Know Why", "Norah Jones"),
        ("Sunday Morning", "Maroon 5"),
        ("Bubbly", "Colbie Caillat"),
        ("Better Together", "Jack Johnson"),
        ("Lucky", "Jason Mraz & Colbie Caillat"),
        ("봄 사랑 벚꽃 말고", "HIGH4 & 아이유"),
        ("스물다섯, 스물하나", "자우림"),
        ("라일락", "아이유"),
        ("밤편지", "아이유"),
        ("벚꽃 엔딩", "버즈"),
        ("Sunflower", "Post Malone & Swae Lee"),
    ]),
    ("night", "밤/잠잘때", [
        ("River Flows in You", "이루마"),
        ("Kiss the Rain", "이루마"),
        ("Nuvole Bianche", "Ludovico Einaudi"),
        ("Experience", "Ludovico Einaudi"),
        ("Comptine d'un autre été", "Yann Tiersen"),
        ("Clair de Lune", "Claude Debussy"),
        ("Nocturne Op.9 No.2", "쇼팽"),
        ("Gymnopédie No.1", "Erik Satie"),
        ("Merry Christmas Mr. Lawrence", "류이치 사카모토"),
        ("Aqua", "류이치 사카모토"),
        ("Weightless", "Marconi Union"),
        ("인생의 회전목마 (Merry-Go-Round of Life)", "히사이시 조"),
    ]),
    ("commute", "출근", [
        ("Here Comes the Sun", "The Beatles"),
        ("Walking on Sunshine", "Katrina and the Waves"),
        ("Best Day of My Life", "American Authors"),
        ("Happy", "Pharrell Williams"),
        ("Good Time", "Owl City & Carly Rae Jepsen"),
        ("Mr. Blue Sky", "Electric Light Orchestra"),
        ("9 to 5", "Dolly Parton"),
        ("Don't Stop Me Now", "Queen"),
        ("I Got You (I Feel Good)", "James Brown"),
        ("Morning Train (Nine to Five)", "Sheena Easton"),
        ("달리기", "윤하"),
        ("기분 좋은 날", "김완선"),
    ]),
    ("rainy", "비오는날", [
        ("Rainy Days and Mondays", "Carpenters"),
        ("Singin' in the Rain", "Gene Kelly"),
        ("Rhythm of the Rain", "The Cascades"),
        ("November Rain", "Guns N' Roses"),
        ("Set Fire to the Rain", "Adele"),
        ("비와 당신", "박중훈"),
        ("비 오는 날의 수채화", "권인하"),
        ("비 오는 거리", "이승훈"),
        ("우산", "윤하"),
        ("Rainism", "비"),
        ("비가 오는 날엔", "비스트"),
        ("Rain On Me", "Lady Gaga & Ariana Grande"),
    ]),
    ("retro", "추억 8090", [
        ("회상", "터보"),
        ("잘못된 만남", "김건모"),
        ("핑계", "김건모"),
        ("서시", "신성우"),
        ("이별의 그늘", "윤상"),
        ("가려진 시간 사이로", "윤상"),
        ("꿈에", "조덕배"),
        ("그대 내게 다시", "변진섭"),
        ("이별공식", "R.ef"),
        ("커플", "젝스키스"),
        ("To Heaven", "조성모"),
        ("중독된 사랑", "조장혁"),
        ("아름다운 구속", "김종서"),
        ("걱정 말아요 그대", "전인권"),
        ("너의 의미", "산울림"),
    ]),
]

YT_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")


def track_entry(rank, title, artist, categories, name, youtube_id=None):
    entry = {
        "rank": rank,
        "title": title,
        "artist": artist,
        "categories": categories,
        "file": f"music/{name}.mp3",
        "lyrics": f"lyrics/{name}.lrc",
        "stream_url": f"/stream/{name}.mp3",
        "lyrics_url": f"/lyrics/{name}.lrc",
    }
    if youtube_id:
        assert YT_RE.match(youtube_id), youtube_id
        entry["youtube_id"] = youtube_id
    return entry


def build():
    with open(os.path.join(DATA, "genie-chart-2026-12-26.json"), encoding="utf-8") as f:
        chart = json.load(f)
    rows = sorted(chart["top200"], key=lambda r: r["rank"])
    top100 = [r for r in rows if 1 <= r["rank"] <= 100]
    assert len(top100) == 100, len(top100)

    playlist = []
    for r in top100:
        name = f"top100-{r['rank']:03d}"
        playlist.append(track_entry(r["rank"], r["title"], r["artist"], [TOP100], name, YT_IDS.get(r["rank"])))

    seen = {(t["title"].strip().lower(), t["artist"].strip().lower()) for t in playlist}
    for prefix, chip, songs in THEMES:
        for i, (title, artist) in enumerate(songs, start=1):
            key = (title.strip().lower(), artist.strip().lower())
            if key in seen:
                raise SystemExit(f"duplicate song across themes: {title} — {artist}")
            seen.add(key)
            name = f"{prefix}-{i:02d}"
            playlist.append(track_entry(i, title, artist, [chip], name))

    os.makedirs(DATA, exist_ok=True)
    os.makedirs(os.path.join(ROOT, "server"), exist_ok=True)
    text = json.dumps(playlist, ensure_ascii=False, indent=1)
    with open(os.path.join(DATA, "playlist.json"), "w", encoding="utf-8") as f:
        f.write(text)
    with open(os.path.join(ROOT, "server", "playlist.json"), "w", encoding="utf-8") as f:
        f.write(text)

    counts = {TOP100: len(top100)}
    for _, chip, songs in THEMES:
        counts[chip] = len(songs)
    print("total tracks:", len(playlist))
    print("youtube_id:", sum(1 for t in playlist if t.get("youtube_id")))
    for k, v in counts.items():
        print(f"  {k}: {v}")


if __name__ == "__main__":
    build()
