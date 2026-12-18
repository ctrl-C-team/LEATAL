import json
import os
import random
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta

API_TIMEOUT = 8
USER_AGENT = "LEATAL-Moderation/1.0"

ALLOWED_TYPES = ("word", "icebreaker", "challenge", "tip")
ALLOWED_STATUSES = ("cho_duyet", "da_duyet", "luu_tru")

DEFAULT_ICEBREAKER_HINTS = [
    '"To be honest, I think..."',
    '"In my experience, ..."',
    '"What I really enjoy is..."',
]

DEFAULT_HOME_SEEDS = {
    "icebreaker": [
        {
            "loai_noi_dung": "icebreaker",
            "tieu_de_en": '"If you could live in any city for a year, where would you go and why?"',
            "tieu_de_vi": '"Nếu bạn có thể sống ở bất kỳ thành phố nào trong một năm, bạn sẽ chọn nơi nào và vì sao?"',
            "noi_dung_en": "",
            "noi_dung_vi": "",
            "du_lieu_phu": {
                "topic": "lifestyle",
                "hints": [
                    '"I\'ve always dreamed of..."',
                    '"What I love most about it is..."',
                    '"Honestly, it\'s because..."',
                ],
            },
            "nguon": "mac_dinh",
            "trang_thai": "da_duyet",
        },
        {
            "loai_noi_dung": "icebreaker",
            "tieu_de_en": '"What is a small habit that has made your daily life much better?"',
            "tieu_de_vi": '"Thói quen nhỏ nào đã giúp cuộc sống hằng ngày của bạn tốt hơn rất nhiều?"',
            "noi_dung_en": "",
            "noi_dung_vi": "",
            "du_lieu_phu": {
                "topic": "daily life",
                "hints": [
                    '"Recently, I started..."',
                    '"It really helps me stay..."',
                    '"At first it was hard, but..."',
                ],
            },
            "nguon": "mac_dinh",
            "trang_thai": "da_duyet",
        },
        {
            "loai_noi_dung": "icebreaker",
            "tieu_de_en": '"If you had a free weekend with no work or study, how would you spend it?"',
            "tieu_de_vi": '"Nếu có một cuối tuần hoàn toàn rảnh rỗi không công việc hay học tập, bạn sẽ làm gì?"',
            "noi_dung_en": "",
            "noi_dung_vi": "",
            "du_lieu_phu": {
                "topic": "weekend",
                "hints": [
                    '"I would probably..."',
                    '"Nothing beats..."',
                    '"I\'d love to catch up on..."',
                ],
            },
            "nguon": "mac_dinh",
            "trang_thai": "da_duyet",
        },
        {
            "loai_noi_dung": "icebreaker",
            "tieu_de_en": '"What movie, book, or song could you recommend to anyone without hesitation?"',
            "tieu_de_vi": '"Bộ phim, cuốn sách hoặc bài hát nào bạn có thể giới thiệu ngay cho bất kỳ ai?"',
            "noi_dung_en": "",
            "noi_dung_vi": "",
            "du_lieu_phu": {
                "topic": "entertainment",
                "hints": [
                    '"You should definitely check out..."',
                    '"The reason it stuck with me is..."',
                    '"It gave me a fresh perspective on..."',
                ],
            },
            "nguon": "mac_dinh",
            "trang_thai": "da_duyet",
        },
    ],
    "tip": [
        {
            "loai_noi_dung": "tip",
            "tieu_de_en": "How to start a 1-on-1 call naturally in the first 30 seconds",
            "tieu_de_vi": "Cách mở đầu cuộc gọi 1-1 không bị ngượng trong 30 giây đầu",
            "noi_dung_en": 'Go beyond "How are you?" with 3 warm openers that help both of you relax right away.',
            "noi_dung_vi": 'Thay vì chỉ hỏi "How are you?", hãy dùng 3 mẫu câu nhẹ nhàng giúp cả hai bắt nhịp ngay lập tức.',
            "du_lieu_phu": {
                "topic": "openers",
                "read_minutes": "2",
                "icon": "😊",
                "details_en": [
                    '"Hey! How has your day been going so far?"',
                    '"Nice to meet you! Where are you calling from today?"',
                    '"Is this your first call today?"',
                ],
                "details_vi": [
                    '"Hey! How has your day been going so far?" — Hôm nay của bạn đến giờ thế nào rồi?',
                    '"Nice to meet you! Where are you calling from today?" — Rất vui được gặp bạn! Bạn đang gọi từ đâu thế?',
                    '"Is this your first call today?" — Đây có phải cuộc gọi đầu tiên trong ngày của bạn không?',
                ],
            },
            "nguon": "mac_dinh",
            "trang_thai": "da_duyet",
        },
        {
            "loai_noi_dung": "tip",
            "tieu_de_en": "Polite ways to ask someone to repeat when you miss a word",
            "tieu_de_vi": "Hỏi lại thế nào cho lịch sự khi nghe không kịp?",
            "noi_dung_en": "Never feel shy when you miss a phrase. Use these natural expressions like a native speaker.",
            "noi_dung_vi": "Đừng ngại nói mình chưa nghe rõ. Đây là những cách hỏi lại tự nhiên như người bản xứ.",
            "du_lieu_phu": {
                "topic": "listening",
                "read_minutes": "2",
                "icon": "👂",
                "details_en": [
                    '"Sorry, could you say that again a bit slower?"',
                    '"I didn\'t quite catch the last part. Could you repeat it?"',
                    '"Do you mean...?"',
                ],
                "details_vi": [
                    '"Sorry, could you say that again a bit slower?" — Xin lỗi, bạn có thể nói lại chậm hơn một chút được không?',
                    '"I didn\'t quite catch the last part. Could you repeat it?" — Mình chưa bắt kịp đoạn cuối, bạn nhắc lại giúp mình nhé?',
                    '"Do you mean...?" — Ý bạn là... phải không?',
                ],
            },
            "nguon": "mac_dinh",
            "trang_thai": "da_duyet",
        },
        {
            "loai_noi_dung": "tip",
            "tieu_de_en": '5 natural alternatives to "I think" for smoother speaking',
            "tieu_de_vi": '5 cụm từ thay thế "I think" giúp bạn nói tự nhiên hơn',
            "noi_dung_en": "Refresh how you share personal opinions so your English sounds flexible and confident.",
            "noi_dung_vi": "Làm mới cách nêu quan điểm cá nhân để câu nói mượt mà, linh hoạt và giàu sắc thái hơn.",
            "du_lieu_phu": {
                "topic": "fluency",
                "read_minutes": "3",
                "icon": "✨",
                "details_en": [
                    '"In my view, ..."',
                    '"From my perspective, ..."',
                    '"I\'d say that..."',
                    '"Honestly, I feel like..."',
                    '"It seems to me that..."',
                ],
                "details_vi": [
                    '"In my view, ..." — Theo quan điểm của mình...',
                    '"From my perspective, ..." — Từ góc nhìn của mình...',
                    '"I\'d say that..." — Mình cho rằng...',
                    '"Honestly, I feel like..." — Thật lòng thì mình cảm thấy...',
                    '"It seems to me that..." — Với mình thì có vẻ như...',
                ],
            },
            "nguon": "mac_dinh",
            "trang_thai": "da_duyet",
        },
    ],
}

CONTENT_COLUMNS = (
    "ma_noi_dung",
    "loai_noi_dung",
    "tieu_de_en",
    "tieu_de_vi",
    "noi_dung_en",
    "noi_dung_vi",
    "du_lieu_phu",
    "nguon",
    "trang_thai",
    "ngay_bat_dau",
    "ngay_ket_thuc",
    "ma_nguoi_tao",
    "ma_nguoi_duyet",
    "ly_do_luu_tru",
    "ngay_tao",
    "ngay_duyet",
    "ngay_cap_nhat",
)
CONTENT_SELECT_SQL = ", ".join(CONTENT_COLUMNS)

# Danh sách từ khóa cảnh báo cơ bản (có thể mở rộng thêm)
SENSITIVE_KEYWORDS = (
    "gambling", "casino", "violence", "weapon", "suicide", "nsfw", "porn",
    "cờ bạc", "bạo lực", "vũ khí", "tự tử", "khiêu dâm",
)


def _now_str():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _today_str():
    return datetime.now().strftime("%Y-%m-%d")


def _is_pg(conn):
    if "psycopg" in type(conn).__module__.lower():
        return True
    return any(
        "psycopg" in type(v).__module__.lower()
        for v in getattr(conn, "__dict__", {}).values()
    )


def _safe_url(url):
    text = (url or "").strip()
    if text.startswith("//"):
        text = "https:" + text
    return text if text.startswith(("http://", "https://")) else ""


def _parse_meta(raw):
    if isinstance(raw, dict):
        return raw
    try:
        parsed = json.loads(raw or "{}")
        return parsed if isinstance(parsed, dict) else {}
    except (TypeError, ValueError):
        return {}


def _row_to_dict(row):
    if not row:
        return None
    item = {col: row[idx] for idx, col in enumerate(CONTENT_COLUMNS)}
    item["meta"] = _parse_meta(item.get("du_lieu_phu"))
    return item


def _http_get_json(url, params=None):
    if params:
        url = f"{url}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=API_TIMEOUT) as resp:
            if resp.status != 200:
                return None
            return json.loads(resp.read().decode("utf-8"))
    except (
        urllib.error.URLError,
        urllib.error.HTTPError,
        TimeoutError,
        OSError,
        ValueError,
    ):
        return None


def _http_post_json(url, payload, headers=None, timeout=15):
    body = json.dumps(payload).encode("utf-8")
    req_headers = {"User-Agent": USER_AGENT, "Content-Type": "application/json"}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, data=body, headers=req_headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status not in (200, 201):
                return None
            return json.loads(resp.read().decode("utf-8"))
    except (
        urllib.error.URLError,
        urllib.error.HTTPError,
        TimeoutError,
        OSError,
        ValueError,
    ):
        return None


def _call_gemini_json(prompt):
    """Gọi Gemini API (nếu có GEMINI_API_KEY trong .env) để sinh JSON có cấu trúc."""
    api_key = (os.getenv("GEMINI_API_KEY") or "").strip()
    if not api_key:
        return None

    primary_model = (os.getenv("GEMINI_MODEL") or "gemini-3.5-flash-lite").strip()
    models_to_try = [primary_model]
    if "gemini-3.8-flash" not in models_to_try:
        models_to_try.append("gemini-3.8-flash")

    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json"},
    }
    for model in models_to_try:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{urllib.parse.quote(model)}:generateContent"
        resp = _http_post_json(url, payload, headers={"x-goog-api-key": api_key})
        if not isinstance(resp, dict):
            continue
        candidates = resp.get("candidates") or []
        if not candidates:
            continue
        parts = (candidates[0].get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip()
        if not text:
            continue
        if text.startswith("```"):
            text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.IGNORECASE).strip()
        try:
            return json.loads(text)
        except ValueError:
            continue
    return None


def _collect_meta_texts(meta):
    texts = []
    for key in ("hints", "details_en", "details_vi"):
        val = meta.get(key)
        if isinstance(val, list):
            texts.extend(str(v) for v in val if v)
    return texts


def check_sensitive_flags(*texts):
    joined = " ".join((t or "").lower() for t in texts)
    flags = []
    for kw in SENSITIVE_KEYWORDS:
        if " " in kw:
            matched = kw in joined
        else:
            matched = re.search(rf"\b{re.escape(kw)}\b", joined) is not None
        if matched:
            flags.append(kw)
    return flags


# ------------------------------------------------------------------
# 1. CSDL: tương thích SQLite & PostgreSQL
# ------------------------------------------------------------------
def ensure_default_home_content(conn):
    """Nạp 1 lần các câu hỏi mở & mẹo giao tiếp mặc định vào DB để KĐV quản lý được."""
    for loai in ("icebreaker", "tip"):
        row = conn.execute(
            "SELECT COUNT(*) FROM noi_dung_trang_chu WHERE loai_noi_dung = ?",
            (loai,),
        ).fetchone()
        if row and row[0] == 0:
            for item in DEFAULT_HOME_SEEDS.get(loai, ()):
                create_content_item(conn, item)


def ensure_home_content_schema(conn):
    pk_def = "SERIAL PRIMARY KEY" if _is_pg(conn) else "INTEGER PRIMARY KEY AUTOINCREMENT"
    conn.execute(f"""
        CREATE TABLE IF NOT EXISTS noi_dung_trang_chu (
            ma_noi_dung {pk_def},
            loai_noi_dung VARCHAR(30) NOT NULL,
            tieu_de_en TEXT NOT NULL DEFAULT '',
            tieu_de_vi TEXT NOT NULL DEFAULT '',
            noi_dung_en TEXT NOT NULL DEFAULT '',
            noi_dung_vi TEXT NOT NULL DEFAULT '',
            du_lieu_phu TEXT NOT NULL DEFAULT '{{}}',
            nguon VARCHAR(30) NOT NULL DEFAULT 'thu_cong',
            trang_thai VARCHAR(20) NOT NULL DEFAULT 'cho_duyet',
            ngay_bat_dau VARCHAR(10) DEFAULT '',
            ngay_ket_thuc VARCHAR(10) DEFAULT '',
            ma_nguoi_tao INTEGER,
            ma_nguoi_duyet INTEGER,
            ly_do_luu_tru TEXT NOT NULL DEFAULT '',
            ngay_tao TEXT NOT NULL,
            ngay_duyet TEXT DEFAULT '',
            ngay_cap_nhat TEXT NOT NULL
        )
    """)
    conn.execute("""
        CREATE INDEX IF NOT EXISTS idx_ndtc_trang_thai_loai
        ON noi_dung_trang_chu (trang_thai, loai_noi_dung)
    """)
    conn.commit()
    ensure_default_home_content(conn)


# ------------------------------------------------------------------
# 2. Nhóm 4 API gợi ý (chỉ gọi khi KĐV bấm nút, không gọi ở Trang chủ)
# ------------------------------------------------------------------
def fetch_words_by_topic(topic="communication", limit=15):
    """Datamuse API: gợi ý từ vựng liên quan theo chủ đề."""
    data = _http_get_json("https://api.datamuse.com/words", {"ml": topic, "max": limit})
    if not isinstance(data, list):
        return []
    return [
        w["word"].strip().lower()
        for w in data
        if isinstance(w, dict) and w.get("word", "").isalpha() and len(w["word"]) >= 4
    ]


def fetch_dictionary_info(word):
    """Free Dictionary API: lấy IPA, từ loại, nghĩa EN, ví dụ và audio."""
    clean_word = urllib.parse.quote((word or "").strip().lower())
    if not clean_word:
        return None
    data = _http_get_json(f"https://api.dictionaryapi.dev/api/v2/entries/en/{clean_word}")
    if not isinstance(data, list) or not data:
        return None

    entry = data[0]
    ipa = (entry.get("phonetic") or "").strip()
    audio_url = ""
    for p in entry.get("phonetics", []) or []:
        if not ipa and p.get("text"):
            ipa = p["text"].strip()
        if not audio_url and p.get("audio"):
            audio_url = _safe_url(p["audio"])

    meanings = entry.get("meanings", []) or []
    meaning = meanings[0] if meanings else {}
    part_of_speech = (meaning.get("partOfSpeech") or "").strip()
    defs = meaning.get("definitions", []) or []
    def_obj = defs[0] if defs else {}

    return {
        "word": (entry.get("word") or word).strip(),
        "ipa": ipa,
        "part_of_speech": part_of_speech,
        "audio_url": audio_url,
        "definition_en": (def_obj.get("definition") or "").strip(),
        "example_en": (def_obj.get("example") or "").strip(),
    }


def fetch_bilingual_example(word):
    """Tatoeba API: tìm câu ví dụ thực tế song ngữ Anh - Việt."""
    data = _http_get_json(
        "https://tatoeba.org/en/api_v0/search",
        {"from": "eng", "to": "vie", "query": word, "orphans": "no"},
    )
    if not isinstance(data, dict):
        return "", ""

    for item in data.get("results", []) or []:
        en_text = (item.get("text") or "").strip()
        if not en_text:
            continue
        for group in item.get("translations", []) or []:
            entries = group if isinstance(group, list) else [group]
            for trans in entries:
                if isinstance(trans, dict) and trans.get("lang") == "vie" and trans.get("text"):
                    return en_text, trans["text"].strip()
    return "", ""


def translate_en_to_vi(text):
    """MyMemory API: dịch nháp Anh -> Việt."""
    clean = (text or "").strip()[:450]
    if not clean:
        return ""
    data = _http_get_json(
        "https://api.mymemory.translated.net/get",
        {"q": clean, "langpair": "en|vi"},
    )
    if not isinstance(data, dict):
        return ""
    if str(data.get("responseStatus", 200)) != "200":
        return ""
    translated = (data.get("responseData") or {}).get("translatedText") or ""
    return translated.strip()


def generate_word_draft(topic="communication", custom_word=None):
    """Kết hợp Datamuse + Free Dictionary + Tatoeba + MyMemory tạo bản nháp 'cho_duyet'."""
    sources = []
    if custom_word and custom_word.strip():
        candidates = [custom_word.strip().lower()]
    else:
        candidates = fetch_words_by_topic(topic or "communication")
        if candidates:
            sources.append("datamuse")
            random.shuffle(candidates)

    if not candidates:
        return None

    dict_info = None
    for candidate in candidates[:5]:
        info = fetch_dictionary_info(candidate)
        if info and info["definition_en"]:
            dict_info = info
            sources.append("free_dictionary")
            break

    if not dict_info:
        return None

    word = dict_info["word"]
    ex_en, ex_vi = fetch_bilingual_example(word)
    if ex_en and ex_vi:
        sources.append("tatoeba")
    else:
        ex_en = dict_info["example_en"]
        ex_vi = translate_en_to_vi(ex_en) if ex_en else ""
        if ex_vi:
            sources.append("mymemory")

    meaning_vi = translate_en_to_vi(dict_info["definition_en"])
    if meaning_vi and "mymemory" not in sources:
        sources.append("mymemory")

    flags = check_sensitive_flags(word, dict_info["definition_en"], meaning_vi, ex_en, ex_vi)
    return {
        "loai_noi_dung": "word",
        "tieu_de_en": word,
        "tieu_de_vi": meaning_vi,
        "noi_dung_en": ex_en or dict_info["definition_en"],
        "noi_dung_vi": ex_vi or meaning_vi,
        "du_lieu_phu": {
            "ipa": dict_info["ipa"],
            "part_of_speech": dict_info["part_of_speech"],
            "audio_url": dict_info["audio_url"],
            "definition_en": dict_info["definition_en"],
            "topic": (topic or "").strip(),
            "api_sources": sources,
            "canh_bao": flags,
        },
        "nguon": "api_goi_y",
        "trang_thai": "cho_duyet",
    }


def _normalize_title_key(text):
    return (text or "").strip().strip('"').strip("'").lower()


def fetch_tatoeba_questions(keyword="communication", limit=15):
    """Tatoeba API: tìm câu hỏi tiếng Anh (kết thúc bằng '?') kèm bản dịch tiếng Việt nếu có."""
    data = _http_get_json(
        "https://tatoeba.org/en/api_v0/search",
        {"from": "eng", "to": "vie", "query": keyword, "orphans": "no"},
    )
    if not isinstance(data, dict):
        return []

    questions = []
    for item in data.get("results", []) or []:
        en_text = (item.get("text") or "").strip()
        if not en_text or not en_text.endswith("?") or not (20 <= len(en_text) <= 140):
            continue
        vi_text = ""
        for group in item.get("translations", []) or []:
            entries = group if isinstance(group, list) else [group]
            for trans in entries:
                if isinstance(trans, dict) and trans.get("lang") == "vie" and trans.get("text"):
                    vi_text = trans["text"].strip()
                    break
            if vi_text:
                break
        questions.append((en_text, vi_text))
        if len(questions) >= limit:
            break
    return questions


def fetch_advice_slips(keyword=None, limit=8):
    """Advice Slip API (free, no auth): lấy lời khuyên giao tiếp/cuộc sống ngắn gọn."""
    slips = []
    seen = set()
    clean_kw = (keyword or "").strip()
    if clean_kw:
        data = _http_get_json(f"https://api.adviceslip.com/advice/search/{urllib.parse.quote(clean_kw)}")
        if isinstance(data, dict):
            for item in data.get("slips", []) or []:
                text = (item.get("advice") or "").strip()
                if text and text.lower() not in seen:
                    seen.add(text.lower())
                    slips.append(text)
                    if len(slips) >= limit:
                        return slips

    # Bổ sung từ endpoint ngẫu nhiên nếu từ khóa không đủ kết quả
    for _ in range(max(limit * 2, 6)):
        if len(slips) >= limit:
            break
        data = _http_get_json("https://api.adviceslip.com/advice")
        text = ((data or {}).get("slip") or {}).get("advice") if isinstance(data, dict) else ""
        text = (text or "").strip()
        if text and text.lower() not in seen:
            seen.add(text.lower())
            slips.append(text)
    return slips


def _build_icebreaker_draft(en_text, vi_text, topic, hints, sources):
    clean_en = (en_text or "").strip()
    if not clean_en.startswith('"'):
        clean_en = f'"{clean_en}"'
    clean_vi = (vi_text or "").strip()
    if clean_vi and not clean_vi.startswith('"'):
        clean_vi = f'"{clean_vi}"'
    clean_hints = [str(h).strip() for h in (hints or []) if str(h).strip()][:4] or list(DEFAULT_ICEBREAKER_HINTS)
    flags = check_sensitive_flags(clean_en, clean_vi, *clean_hints)
    return {
        "loai_noi_dung": "icebreaker",
        "tieu_de_en": clean_en,
        "tieu_de_vi": clean_vi,
        "noi_dung_en": "",
        "noi_dung_vi": "",
        "du_lieu_phu": {
            "hints": clean_hints,
            "topic": (topic or "").strip(),
            "api_sources": sources,
            "canh_bao": flags,
        },
        "nguon": "api_goi_y",
        "trang_thai": "cho_duyet",
    }


def generate_icebreaker_drafts(topic="communication", count=5, exclude_titles=None, keyword=None):
    """Kéo hàng loạt câu hỏi mở luyện nói 1-1: ưu tiên Gemini API, fallback Datamuse + Tatoeba + AdviceSlip + MyMemory."""
    existing = {_normalize_title_key(t) for t in (exclude_titles or ())}
    focus = (keyword or topic or "communication").strip()
    drafts = []

    # 1. Nguồn ưu tiên: Gemini API (nếu đã cấu hình GEMINI_API_KEY)
    gemini_prompt = (
        f'Generate {count} natural, engaging 1-on-1 English speaking ice-breaker questions '
        f'about the topic "{focus}" for Vietnamese learners. '
        'Return a JSON array of objects, each with keys: '
        '"question_en" (single open-ended English question), '
        '"question_vi" (natural Vietnamese translation), '
        '"hints" (array of 3 short conversational English sentence starters like "I\'ve always...").'
    )
    ai_items = _call_gemini_json(gemini_prompt)
    if isinstance(ai_items, list):
        for item in ai_items:
            if len(drafts) >= count:
                break
            if not isinstance(item, dict):
                continue
            q_en = (item.get("question_en") or "").strip()
            q_vi = (item.get("question_vi") or "").strip()
            key = _normalize_title_key(q_en)
            if not q_en or not key or key in existing:
                continue
            existing.add(key)
            drafts.append(
                _build_icebreaker_draft(q_en, q_vi, focus, item.get("hints"), ["gemini"])
            )

    if len(drafts) >= count:
        return drafts

    # 2. Fallback free APIs không cần key: Datamuse + Tatoeba (lọc câu hỏi '?') + MyMemory
    search_terms = [focus]
    if not keyword:
        related = fetch_words_by_topic(focus, limit=8)
        random.shuffle(related)
        search_terms.extend(related[:5])

    for term in search_terms:
        if len(drafts) >= count:
            break
        for q_en, q_vi in fetch_tatoeba_questions(term, limit=6):
            if len(drafts) >= count:
                break
            key = _normalize_title_key(q_en)
            if not key or key in existing:
                continue
            sources = ["datamuse", "tatoeba"] if not keyword and term != focus else ["tatoeba"]
            if not q_vi:
                q_vi = translate_en_to_vi(q_en)
                if q_vi:
                    sources.append("mymemory")
            existing.add(key)
            drafts.append(_build_icebreaker_draft(q_en, q_vi, focus, DEFAULT_ICEBREAKER_HINTS, sources))

    # 3. Nếu vẫn chưa đủ số lượng: dùng Advice Slip API + MyMemory chuyển thành câu hỏi thảo luận
    if len(drafts) < count:
        for advice in fetch_advice_slips(focus, limit=count - len(drafts) + 2):
            if len(drafts) >= count:
                break
            q_en = f"Do you agree with this advice: '{advice}' Why or why not?"
            key = _normalize_title_key(q_en)
            if key in existing:
                continue
            q_vi = translate_en_to_vi(q_en)
            sources = ["adviceslip", "mymemory"] if q_vi else ["adviceslip"]
            existing.add(key)
            drafts.append(
                _build_icebreaker_draft(
                    q_en,
                    q_vi,
                    focus,
                    ['"I completely agree because..."', '"In my case, ..."', '"On the other hand, ..."'],
                    sources,
                )
            )

    return drafts


def _build_tip_draft(title_en, title_vi, desc_en, desc_vi, read_minutes, icon, details_en, details_vi, topic, sources):
    clean_en = (title_en or "").strip()
    clean_vi = (title_vi or "").strip()
    clean_desc_en = (desc_en or "").strip()
    clean_desc_vi = (desc_vi or "").strip()
    clean_det_en = [str(x).strip() for x in (details_en or []) if str(x).strip()][:6]
    clean_det_vi = [str(x).strip() for x in (details_vi or []) if str(x).strip()][:6]
    mins = str(read_minutes or "2").strip()
    if not mins.isdigit():
        mins = "2"
    flags = check_sensitive_flags(clean_en, clean_vi, clean_desc_en, clean_desc_vi, *clean_det_en, *clean_det_vi)
    return {
        "loai_noi_dung": "tip",
        "tieu_de_en": clean_en,
        "tieu_de_vi": clean_vi,
        "noi_dung_en": clean_desc_en,
        "noi_dung_vi": clean_desc_vi,
        "du_lieu_phu": {
            "topic": (topic or "").strip(),
            "read_minutes": mins,
            "icon": (icon or "💡").strip() or "💡",
            "details_en": clean_det_en,
            "details_vi": clean_det_vi,
            "api_sources": sources,
            "canh_bao": flags,
        },
        "nguon": "api_goi_y",
        "trang_thai": "cho_duyet",
    }


def generate_tip_drafts(topic="communication", count=3, exclude_titles=None, keyword=None):
    """Kéo hàng loạt mẹo giao tiếp thực chiến: ưu tiên Gemini API, fallback AdviceSlip + Tatoeba + MyMemory."""
    existing = {_normalize_title_key(t) for t in (exclude_titles or ())}
    focus = (keyword or topic or "communication").strip()
    drafts = []

    # 1. Nguồn ưu tiên: Gemini API (nếu đã cấu hình GEMINI_API_KEY)
    gemini_prompt = (
        f'Generate {count} practical 1-on-1 English speaking tips about "{focus}" for Vietnamese learners. '
        'Return a JSON array of objects, each with keys: '
        '"title_en", "title_vi", "desc_en" (1-2 short sentences), "desc_vi" (Vietnamese summary), '
        '"read_minutes" ("2" or "3"), "icon" (single emoji like "💬" or "✨"), '
        '"details_en" (array of 3-4 practical English example phrases/tips), '
        '"details_vi" (array of 3-4 corresponding Vietnamese explanations with the English phrase quoted).'
    )
    ai_items = _call_gemini_json(gemini_prompt)
    if isinstance(ai_items, list):
        for item in ai_items:
            if len(drafts) >= count:
                break
            if not isinstance(item, dict):
                continue
            t_en = (item.get("title_en") or "").strip()
            key = _normalize_title_key(t_en)
            if not t_en or not key or key in existing:
                continue
            existing.add(key)
            drafts.append(
                _build_tip_draft(
                    t_en,
                    item.get("title_vi"),
                    item.get("desc_en"),
                    item.get("desc_vi"),
                    item.get("read_minutes", "2"),
                    item.get("icon", "💡"),
                    item.get("details_en"),
                    item.get("details_vi"),
                    focus,
                    ["gemini"],
                )
            )

    if len(drafts) >= count:
        return drafts

    # 2. Fallback free APIs không cần key: Advice Slip + Tatoeba + MyMemory
    icons = ("💡", "💬", "🗣️", "✨", "🎧")
    slips = fetch_advice_slips(focus, limit=count - len(drafts) + 2)
    for idx, slip in enumerate(slips):
        if len(drafts) >= count:
            break
        key = _normalize_title_key(slip)
        if not key or key in existing:
            continue

        slip_vi = translate_en_to_vi(slip)
        sources = ["adviceslip"]
        if slip_vi:
            sources.append("mymemory")

        details_en = [f'Tip: "{slip}"']
        details_vi = [f'Gợi ý: "{slip_vi or slip}"']

        # Ghép thêm câu ví dụ song ngữ từ Tatoeba liên quan đến chủ đề
        ex_en, ex_vi = fetch_bilingual_example(focus)
        if ex_en:
            sources.append("tatoeba")
            details_en.append(f'Example: "{ex_en}"')
            details_vi.append(f'Ví dụ: "{ex_en}" — {ex_vi or translate_en_to_vi(ex_en) or ""}'.rstrip(" —"))

        existing.add(key)
        drafts.append(
            _build_tip_draft(
                slip,
                slip_vi or slip,
                f"Apply this practical reminder when speaking about {focus}.",
                f"Áp dụng gợi ý này khi luyện giao tiếp chủ đề {focus}.",
                "2",
                icons[idx % len(icons)],
                details_en,
                details_vi,
                focus,
                sources,
            )
        )

    return drafts


# ------------------------------------------------------------------
# 3. CRUD kiểm duyệt & kho lưu trữ ('luu_tru')
# ------------------------------------------------------------------
def create_content_item(conn, data, ma_nguoi_tao=None):
    loai = data.get("loai_noi_dung", "word")
    if loai not in ALLOWED_TYPES:
        raise ValueError(f"Loại nội dung không hợp lệ: {loai}")

    trang_thai = data.get("trang_thai", "cho_duyet")
    if trang_thai not in ALLOWED_STATUSES:
        trang_thai = "cho_duyet"

    meta = _parse_meta(data.get("du_lieu_phu"))
    if meta.get("audio_url"):
        meta["audio_url"] = _safe_url(meta["audio_url"])
    flags = check_sensitive_flags(
        data.get("tieu_de_en"),
        data.get("tieu_de_vi"),
        data.get("noi_dung_en"),
        data.get("noi_dung_vi"),
        *_collect_meta_texts(meta),
    )
    meta["canh_bao"] = flags

    now = _now_str()
    conn.execute(
        """
        INSERT INTO noi_dung_trang_chu (
            loai_noi_dung, tieu_de_en, tieu_de_vi, noi_dung_en, noi_dung_vi,
            du_lieu_phu, nguon, trang_thai, ngay_bat_dau, ngay_ket_thuc,
            ma_nguoi_tao, ma_nguoi_duyet, ly_do_luu_tru, ngay_tao, ngay_duyet, ngay_cap_nhat
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            loai,
            (data.get("tieu_de_en") or "").strip(),
            (data.get("tieu_de_vi") or "").strip(),
            (data.get("noi_dung_en") or "").strip(),
            (data.get("noi_dung_vi") or "").strip(),
            json.dumps(meta, ensure_ascii=False),
            (data.get("nguon") or "thu_cong").strip(),
            trang_thai,
            (data.get("ngay_bat_dau") or "").strip(),
            (data.get("ngay_ket_thuc") or "").strip(),
            ma_nguoi_tao,
            ma_nguoi_tao if trang_thai == "da_duyet" else None,
            (data.get("ly_do_luu_tru") or "").strip(),
            now,
            now if trang_thai == "da_duyet" else "",
            now,
        ),
    )
    conn.commit()


def list_content_items(conn, trang_thai="cho_duyet", loai_noi_dung="all"):
    sql = f"SELECT {CONTENT_SELECT_SQL} FROM noi_dung_trang_chu WHERE 1=1"
    params = []
    if trang_thai in ALLOWED_STATUSES:
        sql += " AND trang_thai = ?"
        params.append(trang_thai)
    if loai_noi_dung in ALLOWED_TYPES:
        sql += " AND loai_noi_dung = ?"
        params.append(loai_noi_dung)
    sql += " ORDER BY ngay_cap_nhat DESC, ma_noi_dung DESC"
    cur = conn.execute(sql, tuple(params))
    return [_row_to_dict(r) for r in cur.fetchall()]


def get_content_item(conn, ma_noi_dung):
    cur = conn.execute(
        f"SELECT {CONTENT_SELECT_SQL} FROM noi_dung_trang_chu WHERE ma_noi_dung = ?",
        (ma_noi_dung,),
    )
    return _row_to_dict(cur.fetchone())


def update_content_item(conn, ma_noi_dung, data):
    existing = get_content_item(conn, ma_noi_dung)
    if not existing:
        return False

    loai = data.get("loai_noi_dung", existing["loai_noi_dung"])
    if loai not in ALLOWED_TYPES:
        loai = existing["loai_noi_dung"]

    meta = existing["meta"].copy()
    if "du_lieu_phu" in data:
        meta.update(_parse_meta(data.get("du_lieu_phu")))
    if meta.get("audio_url"):
        meta["audio_url"] = _safe_url(meta["audio_url"])

    tieu_de_en = (data.get("tieu_de_en", existing["tieu_de_en"]) or "").strip()
    tieu_de_vi = (data.get("tieu_de_vi", existing["tieu_de_vi"]) or "").strip()
    noi_dung_en = (data.get("noi_dung_en", existing["noi_dung_en"]) or "").strip()
    noi_dung_vi = (data.get("noi_dung_vi", existing["noi_dung_vi"]) or "").strip()
    meta["canh_bao"] = check_sensitive_flags(
        tieu_de_en,
        tieu_de_vi,
        noi_dung_en,
        noi_dung_vi,
        *_collect_meta_texts(meta),
    )

    conn.execute(
        """
        UPDATE noi_dung_trang_chu
        SET loai_noi_dung = ?, tieu_de_en = ?, tieu_de_vi = ?,
            noi_dung_en = ?, noi_dung_vi = ?, du_lieu_phu = ?,
            ngay_bat_dau = ?, ngay_ket_thuc = ?, ngay_cap_nhat = ?
        WHERE ma_noi_dung = ?
        """,
        (
            loai,
            tieu_de_en,
            tieu_de_vi,
            noi_dung_en,
            noi_dung_vi,
            json.dumps(meta, ensure_ascii=False),
            (data.get("ngay_bat_dau", existing["ngay_bat_dau"]) or "").strip(),
            (data.get("ngay_ket_thuc", existing["ngay_ket_thuc"]) or "").strip(),
            _now_str(),
            ma_noi_dung,
        ),
    )
    conn.commit()
    return True


def update_content_status(conn, ma_noi_dung, trang_thai, ma_nguoi_duyet=None, ly_do_luu_tru=""):
    if trang_thai not in ALLOWED_STATUSES:
        raise ValueError(f"Trạng thái không hợp lệ: {trang_thai}")
    now = _now_str()
    ngay_duyet = now if trang_thai == "da_duyet" else ""
    conn.execute(
        """
        UPDATE noi_dung_trang_chu
        SET trang_thai = ?, ma_nguoi_duyet = ?, ly_do_luu_tru = ?,
            ngay_duyet = CASE WHEN ? = 'da_duyet' THEN ? ELSE ngay_duyet END,
            ngay_cap_nhat = ?
        WHERE ma_noi_dung = ?
        """,
        (
            trang_thai,
            ma_nguoi_duyet,
            (ly_do_luu_tru or "").strip(),
            trang_thai,
            ngay_duyet,
            now,
            ma_noi_dung,
        ),
    )
    conn.commit()


def delete_content_item(conn, ma_noi_dung):
    conn.execute("DELETE FROM noi_dung_trang_chu WHERE ma_noi_dung = ?", (ma_noi_dung,))
    conn.commit()


def count_by_status(conn):
    counts = {"cho_duyet": 0, "da_duyet": 0, "luu_tru": 0}
    cur = conn.execute(
        "SELECT trang_thai, COUNT(*) FROM noi_dung_trang_chu GROUP BY trang_thai"
    )
    for row in cur.fetchall():
        if row[0] in counts:
            counts[row[0]] = row[1]
    return counts


# ------------------------------------------------------------------
# 4. Đọc dữ liệu đã duyệt cho Trang chủ (Safe Fallback, không gọi API)
# ------------------------------------------------------------------
def _is_active_today(item, today):
    start = (item.get("ngay_bat_dau") or "").strip()
    end = (item.get("ngay_ket_thuc") or "").strip()
    if start and start > today:
        return False
    if end and end < today:
        return False
    return True


def _week_bounds(today=None):
    """Trả về (tuan_iso, monday_dt, days_left_in_week) theo tuần ISO hiện tại (Thứ 2 -> Chủ nhật)."""
    if today:
        try:
            ref_date = datetime.strptime(today[:10], "%Y-%m-%d").date()
        except ValueError:
            ref_date = datetime.now().date()
    else:
        ref_date = datetime.now().date()

    iso_year, iso_week, _ = ref_date.isocalendar()
    monday_date = ref_date - timedelta(days=ref_date.weekday())
    monday_dt = datetime.combine(monday_date, datetime.min.time())
    days_left = max(1, 7 - ref_date.weekday())
    return f"{iso_year}-W{iso_week:02d}", monday_dt, days_left


def _pick_cycle_items(rows, target_day, limit, cycle_mode="day"):
    """Chọn mục theo lịch cố định (ưu tiên) và xoay vòng tự động theo ngày hoặc tuần ISO."""
    try:
        ref_date = datetime.strptime(target_day, "%Y-%m-%d").date()
    except ValueError:
        ref_date = datetime.now().date()

    if cycle_mode == "week":
        iso_year, iso_week, _ = ref_date.isocalendar()
        cycle_index = iso_year * 53 + iso_week
    else:
        cycle_index = ref_date.toordinal()

    pinned = [
        r for r in rows
        if ((r.get("ngay_bat_dau") or "").strip() or (r.get("ngay_ket_thuc") or "").strip())
        and _is_active_today(r, target_day)
    ]
    pool = [
        r for r in rows
        if not (r.get("ngay_bat_dau") or "").strip() and not (r.get("ngay_ket_thuc") or "").strip()
    ]

    picked = list(pinned[:limit])
    needed = limit - len(picked)
    if needed > 0 and pool:
        if len(pool) <= needed:
            offset = cycle_index % len(pool)
            picked.extend(pool[offset:] + pool[:offset])
        else:
            start = (cycle_index * needed) % len(pool)
            picked.extend(pool[(start + i) % len(pool)] for i in range(needed))

    return picked if picked else rows[:limit]


def get_approved_home_bundle(conn, today=None):
    target_day = today or _today_str()
    bundle = {"word": None, "icebreakers": [], "challenge": None, "tips": []}
    limits = {"word": 1, "icebreaker": 4, "challenge": 1, "tip": 3}

    for loai, limit in limits.items():
        order_clause = "ma_noi_dung ASC" if loai in ("icebreaker", "challenge", "tip") else "ngay_cap_nhat DESC, ma_noi_dung DESC"
        cur = conn.execute(
            f"""
            SELECT {CONTENT_SELECT_SQL}
            FROM noi_dung_trang_chu
            WHERE trang_thai = 'da_duyet' AND loai_noi_dung = ?
            ORDER BY {order_clause}
            LIMIT 100
            """,
            (loai,),
        )
        rows = [_row_to_dict(r) for r in cur.fetchall()]
        if not rows:
            continue

        if loai in ("icebreaker", "tip"):
            picked = _pick_cycle_items(rows, target_day, limit, cycle_mode="day")
        elif loai == "challenge":
            picked = _pick_cycle_items(rows, target_day, limit, cycle_mode="week")
        else:
            scheduled = [r for r in rows if _is_active_today(r, target_day)]
            picked = (scheduled if scheduled else rows)[:limit]

        if loai == "word":
            bundle["word"] = picked[0]
        elif loai == "icebreaker":
            bundle["icebreakers"] = picked
        elif loai == "challenge":
            bundle["challenge"] = picked[0]
        elif loai == "tip":
            bundle["tips"] = picked

    return bundle

def generate_word_drafts(topic="communication", count=10, exclude_words=None):
    """Kéo nhiều bản nháp từ vựng cùng lúc (mặc định 10 từ), bỏ qua từ đã tồn tại."""
    existing = {(w or "").strip().lower() for w in (exclude_words or ())}
    candidates = fetch_words_by_topic(topic or "communication", limit=max(30, count * 4))
    if not candidates:
        return []

    random.shuffle(candidates)
    drafts = []
    for candidate in candidates:
        if len(drafts) >= count:
            break
        if candidate in existing:
            continue
        draft = generate_word_draft(topic=topic, custom_word=candidate)
        if draft:
            if "datamuse" not in draft["du_lieu_phu"]["api_sources"]:
                draft["du_lieu_phu"]["api_sources"].insert(0, "datamuse")
            drafts.append(draft)
            existing.add(draft["tieu_de_en"].strip().lower())
    return drafts


def pin_content_for_today(conn, ma_noi_dung, today=None):
    """Ghim 1 mục đã duyệt (hoặc chuyển sang duyệt) để hiển thị ngay hôm nay (phục vụ kiểm duyệt/test nhanh)."""
    target_day = (today or _today_str())[:10]
    item = get_content_item(conn, ma_noi_dung)
    if not item:
        return None
    loai = item["loai_noi_dung"]
    # Gỡ ghim hôm nay trên các mục cùng loại khác
    conn.execute(
        """
        UPDATE noi_dung_trang_chu
        SET ngay_bat_dau = '', ngay_ket_thuc = ''
        WHERE loai_noi_dung = ? AND ngay_bat_dau = ? AND ngay_ket_thuc = ? AND ma_noi_dung != ?
        """,
        (loai, target_day, target_day, ma_noi_dung),
    )
    now = _now_str()
    conn.execute(
        """
        UPDATE noi_dung_trang_chu
        SET trang_thai = 'da_duyet',
            ngay_bat_dau = ?,
            ngay_ket_thuc = ?,
            ngay_duyet = CASE WHEN ngay_duyet = '' THEN ? ELSE ngay_duyet END,
            ngay_cap_nhat = ?
        WHERE ma_noi_dung = ?
        """,
        (target_day, target_day, now, now, ma_noi_dung),
    )
    conn.commit()
    return item
