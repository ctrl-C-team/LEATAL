"""Tiện ích chuẩn hóa thời gian UTC và hiển thị ngày/giờ trò chuyện, thông báo nhất quán."""

from datetime import datetime, timedelta, timezone

VN_TZ = timezone(timedelta(hours=7))


def utc_now() -> datetime:
    """Trả về datetime hiện tại theo chuẩn UTC có tzinfo."""
    return datetime.now(timezone.utc)


def utc_now_iso() -> str:
    """Trả về chuỗi ISO-8601 UTC (YYYY-MM-DDTHH:MM:SSZ)."""
    return utc_now().strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_utc_dt(raw) -> datetime | None:
    """Phân tích chuỗi thời gian hoặc datetime về datetime chuẩn UTC.

    Các chuỗi không ghi múi giờ (từ server UTC trước đây) được hiểu là UTC.
    """
    if raw is None:
        return None
    if isinstance(raw, datetime):
        if raw.tzinfo is None:
            return raw.replace(tzinfo=timezone.utc)
        return raw.astimezone(timezone.utc)

    text = str(raw).strip()
    if not text:
        return None

    iso_candidate = text[:-1] + "+00:00" if text.endswith("Z") else text
    try:
        parsed = datetime.fromisoformat(iso_candidate)
        if parsed.tzinfo is None:
            return parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except ValueError:
        pass

    norm = text[:19].replace("T", " ")
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(norm, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def _date_label_for(target_date, today_date, lang="vi") -> str:
    is_en = str(lang or "vi").lower().startswith("en")
    if target_date == today_date:
        return "Today" if is_en else "Hôm nay"
    if target_date == today_date - timedelta(days=1):
        return "Yesterday" if is_en else "Hôm qua"
    return target_date.strftime("%d/%m/%Y")


def format_chat_time_fields(raw, tz=VN_TZ, now_utc=None, lang="vi") -> dict:
    """Tạo đầy đủ các trường giờ/ngày phục vụ SSR và JSON cho tin nhắn & danh sách hội thoại."""
    dt_utc = parse_utc_dt(raw)
    if not dt_utc:
        return {
            "sent_at_iso": "",
            "time_hm": "Vừa xong",
            "date_key": "",
            "date_label": "",
            "full_label": "",
            "conv_time_label": "",
        }

    ref_utc = now_utc or utc_now()
    dt_local = dt_utc.astimezone(tz)
    today_local = ref_utc.astimezone(tz).date()
    msg_date = dt_local.date()

    if msg_date == today_local:
        conv_label = dt_local.strftime("%H:%M")
    elif msg_date == today_local - timedelta(days=1):
        conv_label = "Yesterday" if str(lang or "vi").lower().startswith("en") else "Hôm qua"
    else:
        conv_label = dt_local.strftime("%d/%m")

    return {
        "sent_at_iso": dt_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "time_hm": dt_local.strftime("%H:%M"),
        "date_key": msg_date.strftime("%Y-%m-%d"),
        "date_label": _date_label_for(msg_date, today_local, lang=lang),
        "full_label": dt_local.strftime("%d/%m/%Y %H:%M"),
        "conv_time_label": conv_label,
    }


def format_relative_time_compat(dt_str) -> str:
    """Định dạng thời gian tương đối, hỗ trợ cả ISO UTC (...Z) lẫn chuỗi naive cũ."""
    if not dt_str:
        return ""
    s = str(dt_str).strip()
    is_explicit_tz = s.endswith("Z") or ("+" in s[10:]) or (len(s) > 19 and "-" in s[19:])

    if is_explicit_tz:
        dt = parse_utc_dt(s)
        if dt is None:
            return s
        secs = int((utc_now() - dt).total_seconds())
    else:
        dt = None
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M"):
            try:
                dt = datetime.strptime(s[:19], fmt)
                break
            except ValueError:
                continue
        if dt is None:
            return s
        secs = int((datetime.now() - dt).total_seconds())

    if secs < 60:
        return "Vừa xong"
    if secs < 3600:
        return f"{secs // 60} phút trước"
    if secs < 86400:
        return f"{secs // 3600} giờ trước"
    days = secs // 86400
    if days == 1:
        return "Hôm qua"
    return f"{days} ngày trước"
