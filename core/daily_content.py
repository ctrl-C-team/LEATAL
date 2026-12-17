import html
import json
import time
import re
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path

import requests

BASE_DIR = Path(__file__).resolve().parent.parent
CACHE_FILE = BASE_DIR / "data" / "daily_content_cache.json"
CACHE_VERSION = 2
HEADERS = {"User-Agent": "Mozilla/5.0 LEATAL-Daily/1.0"}

WORDS = [
    "resilient", "articulate", "curious", "empathy", "perspective", "fluent",
    "momentum", "clarify", "adaptable", "insight", "collaborate", "authentic",
    "concise", "confident", "spontaneous", "nuance",
]

TIPS = [
    {
        "tag_vi": "Phát âm",
        "tag_en": "Pronunciation",
        "title_vi": "Shadowing 5 phút mỗi sáng",
        "title_en": "5-minute morning shadowing",
        "summary_vi": "Nghe 1 câu ngắn rồi nhại lại ngay theo nhịp, trọng âm và ngữ điệu thay vì đọc rời từng từ.",
        "summary_en": "Listen to a short sentence and echo its rhythm, stress, and intonation instead of reading word by word.",
    },
    {
        "tag_vi": "Phản xạ",
        "tag_en": "Fluency",
        "title_vi": "Quy tắc 3 câu khi bí ý",
        "title_en": "The 3-sentence rule when stuck",
        "summary_vi": "Trả lời theo khung: Ý kiến ngắn, 1 lý do cá nhân, và 1 ví dụ quen thuộc quanh bạn.",
        "summary_en": "Answer using a simple frame: one short opinion, one personal reason, and one everyday example.",
    },
    {
        "tag_vi": "Từ vựng",
        "tag_en": "Vocabulary",
        "title_vi": "Học theo cụm từ thực tế",
        "title_en": "Learn practical collocations",
        "summary_vi": "Ghi nhớ cả cụm như make a decision hoặc grab a coffee để giao tiếp 1-1 tự nhiên hơn.",
        "summary_en": "Memorize natural chunks like make a decision or grab a coffee to sound smoother in 1-on-1 calls.",
    },
    {
        "tag_vi": "Tự tin",
        "tag_en": "Confidence",
        "title_vi": "Dừng 1 giây bằng cụm đệm",
        "title_en": "Buy a second with natural fillers",
        "summary_vi": "Thay vì ngập ngừng, dùng các cụm tự nhiên như Well hoặc Let me think about that.",
        "summary_en": "Instead of freezing mid-sentence, bridge your thoughts with natural phrases like Well or Let me think about that.",
    },
]

TOPICS = [
    {
        "topic_vi": "Công nghệ và đời sống",
        "topic_en": "Technology & Daily Life",
        "prompt_en": "How has AI changed the way you study or work every day?",
        "prompt_vi": "AI đã thay đổi cách bạn học tập hoặc làm việc hằng ngày như thế nào?",
        "level": "B1",
    },
    {
        "topic_vi": "Du lịch và văn hóa",
        "topic_en": "Travel & Culture",
        "prompt_en": "If you could show a foreign friend one place in Vietnam, where would you go?",
        "prompt_vi": "Nếu dẫn một người bạn nước ngoài tới một nơi ở Việt Nam, bạn sẽ chọn đâu?",
        "level": "A2-B1",
    },
    {
        "topic_vi": "Thói quen mỗi ngày",
        "topic_en": "Daily Habits",
        "prompt_en": "What small habit helped you stay more focused this year?",
        "prompt_vi": "Thói quen nhỏ nào giúp bạn tập trung tốt hơn trong năm nay?",
        "level": "B1-B2",
    },
    {
        "topic_vi": "Công việc tương lai",
        "topic_en": "Future of Work",
        "prompt_en": "Do you prefer working remotely, in an office, or a hybrid setup?",
        "prompt_vi": "Bạn thích làm việc từ xa, tại văn phòng, hay kết hợp cả hai hơn?",
        "level": "B1",
    },
]


def _clean(text):
    text = html.unescape(text or "")
    return " ".join(re.sub(r"<[^>]+>", " ", text).split())


def _safe_url(url):
    url = (url or "").strip()
    return url if url.startswith(("http://", "https://")) else "#"


def _tr_vi(text):
    text = _clean(text)
    if not text:
        return ""
    try:
        r = requests.get(
            "https://translate.googleapis.com/translate_a/single",
            params={"client": "gtx", "sl": "en", "tl": "vi", "dt": "t", "q": text},
            headers=HEADERS,
            timeout=6,
        )
        if r.ok:
            data = r.json()
            if isinstance(data, list) and data and isinstance(data[0], list):
                return "".join(item[0] for item in data[0] if item and item[0]).strip()
    except Exception:
        pass
    return text


def _fetch_news(limit=4):
    urls = [
        "https://news.google.com/rss/headlines/section/topic/TECHNOLOGY?hl=en-US&gl=US&ceid=US:en",
        "https://news.google.com/rss?hl=en-US&gl=US&ceid=US:en",
    ]
    out = []
    for url in urls:
        try:
            r = requests.get(url, headers=HEADERS, timeout=8)
            if not r.ok:
                continue
            root = ET.fromstring(r.content)
            for item in root.findall(".//item")[:limit]:
                raw = _clean(item.findtext("title"))
                en = raw.rsplit(" - ", 1)[0] if " - " in raw else raw
                if not en:
                    continue
                src_el = item.find("source")
                src = _clean(src_el.text) if src_el is not None and src_el.text else "Google News"
                lnk = _safe_url(item.findtext("link"))
                out.append({
                    "title_en": en,
                    "title_vi": _tr_vi(en),
                    "source": src,
                    "link": lnk,
                })
            if out:
                break
        except Exception:
            continue
    return out


def _fetch_word(idx):
    word = WORDS[idx % len(WORDS)]
    result = {
        "word": word,
        "phonetic": "",
        "part_of_speech": "",
        "definition_en": "Try using this word in a short sentence today.",
        "definition_vi": "Hãy thử dùng từ này trong một câu ngắn hôm nay.",
        "example_en": "",
        "example_vi": "",
        "audio": "",
    }
    try:
        r = requests.get(
            f"https://api.dictionaryapi.dev/api/v2/entries/en/{word}",
            headers=HEADERS,
            timeout=6,
        )
        if not r.ok:
            return result
        entry = r.json()[0]
        result["phonetic"] = entry.get("phonetic") or ""
        for ph in entry.get("phonetics", []):
            if not result["phonetic"] and ph.get("text"):
                result["phonetic"] = ph["text"]
            audio = _safe_url(ph.get("audio"))
            if not result["audio"] and audio != "#":
                result["audio"] = audio
        meanings = entry.get("meanings") or []
        if meanings:
            result["part_of_speech"] = meanings[0].get("partOfSpeech") or ""
            definitions = meanings[0].get("definitions") or []
            if definitions:
                def_en = _clean(definitions[0].get("definition"))
                ex_en = _clean(definitions[0].get("example"))
                if def_en:
                    result["definition_en"] = def_en
                    result["definition_vi"] = _tr_vi(def_en)
                if ex_en:
                    result["example_en"] = ex_en
                    result["example_vi"] = _tr_vi(ex_en)
    except Exception:
        pass
    return result


def get_daily_content(force_refresh=False):
    today = date.today().isoformat()
    cached = None
    if CACHE_FILE.exists():
        try:
            cached = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
        except Exception:
            cached = None

    if (
        not force_refresh
        and cached
        and cached.get("date") == today
        and cached.get("version") == CACHE_VERSION
        and time.time()-cached.get("news_updated_at",0)<21600
    ):
        return cached

    idx = date.today().toordinal()
    fallback_news = [
        {
            "title_en": "Daily English speaking builds real confidence",
            "title_vi": "Luyện nói tiếng Anh mỗi ngày giúp bạn tự tin hơn",
            "source": "LEATAL",
            "link": "#",
        }
    ]
    news = _fetch_news(4) or (cached.get("news") if cached else None) or fallback_news

    data = {
        "version": CACHE_VERSION,
        "date": today,
        "news_updated_at": time.time(),
        "word_of_day": _fetch_word(idx),
        "news": news,
        "topic_of_day": TOPICS[idx % len(TOPICS)],
        "sharing_tips": [TIPS[(idx + i) % len(TIPS)] for i in range(3)],
    }

    try:
        CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        CACHE_FILE.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except Exception:
        pass

    return data