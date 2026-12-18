from flask import flash, jsonify, redirect, render_template, request, session, url_for

from core.database import get_db
from core.home_content_service import (
    ALLOWED_STATUSES,
    ALLOWED_TYPES,
    count_by_status,
    create_content_item,
    delete_content_item,
    ensure_home_content_schema,
    fetch_bilingual_example,
    fetch_dictionary_info,
    generate_icebreaker_drafts,
    generate_tip_drafts,
    generate_word_draft,
    generate_word_drafts,
    get_content_item,
    list_content_items,
    pin_content_for_today,
    translate_en_to_vi,
    update_content_item,
    update_content_status,
)
from core.weekly_challenge_service import CHALLENGE_TARGET_TYPES, generate_challenge_drafts
from modules.admin.routes import (
    _require_manage,
    admin_bp,
    admin_required,
    can_manage,
    get_admin_shell_context,
    write_audit_log,
)

TYPE_LABELS = {
    "word": "Từ vựng",
    "icebreaker": "Câu hỏi mở",
    "challenge": "Thử thách tuần",
    "tip": "Mẹo giao tiếp",
}

STATUS_LABELS = {
    "cho_duyet": "Chờ duyệt",
    "da_duyet": "Đang hiển thị",
    "luu_tru": "Kho lưu trữ",
}


def _build_meta_from_form(loai, form, existing_meta=None):
    meta = dict(existing_meta or {})
    meta["topic"] = (form.get("topic") or meta.get("topic") or "").strip()

    if loai == "word":
        meta["ipa"] = (form.get("ipa") or "").strip()
        meta["part_of_speech"] = (form.get("part_of_speech") or "").strip()
        meta["audio_url"] = (form.get("audio_url") or "").strip()
        meta["definition_en"] = (form.get("definition_en") or "").strip()
    elif loai == "icebreaker":
        raw_hints = form.get("hints_text") or ""
        meta["hints"] = [line.strip() for line in raw_hints.splitlines() if line.strip()][:4]
    elif loai == "challenge":
        meta["badge"] = (form.get("badge") or "Thử thách tuần này").strip()
        t_type = (form.get("target_type") or "practice_minutes").strip()
        if t_type not in CHALLENGE_TARGET_TYPES:
            t_type = "practice_minutes"
        meta["target_type"] = t_type
        try:
            t_val = max(1, int(form.get("target_value") or CHALLENGE_TARGET_TYPES[t_type]["default_target"]))
        except (TypeError, ValueError):
            t_val = CHALLENGE_TARGET_TYPES[t_type]["default_target"]
        meta["target_value"] = t_val
    elif loai == "tip":
        raw_mins = (form.get("read_minutes") or "2").strip()
        meta["read_minutes"] = raw_mins if raw_mins.isdigit() else "2"
        meta["icon"] = (form.get("icon") or "💡").strip()
        raw_det_en = form.get("details_en_text") or ""
        raw_det_vi = form.get("details_vi_text") or ""
        meta["details_en"] = [line.strip() for line in raw_det_en.splitlines() if line.strip()][:6]
        meta["details_vi"] = [line.strip() for line in raw_det_vi.splitlines() if line.strip()][:6]

    return meta


@admin_bp.route("/home-content")
@admin_required
def home_content():
    tab = request.args.get("tab", "cho_duyet")
    if tab not in ALLOWED_STATUSES:
        tab = "cho_duyet"

    loai = request.args.get("loai", "all")
    if loai != "all" and loai not in ALLOWED_TYPES:
        loai = "all"

    edit_id_raw = (request.args.get("edit") or "").strip()
    edit_item = None

    conn = get_db()
    try:
        ensure_home_content_schema(conn)
        items = list_content_items(conn, trang_thai=tab, loai_noi_dung=loai)
        counts = count_by_status(conn)
        if edit_id_raw.isdigit() and can_manage("home_content"):
            edit_item = get_content_item(conn, int(edit_id_raw))
        shell = get_admin_shell_context(conn, active_nav="home_content", breadcrumb_key="home_content")
    finally:
        conn.close()

    return render_template(
        "admin/home_content.html",
        items=items,
        counts=counts,
        active_tab=tab,
        active_loai=loai,
        edit_item=edit_item,
        type_labels=TYPE_LABELS,
        status_labels=STATUS_LABELS,
        challenge_target_types=CHALLENGE_TARGET_TYPES,
        **shell,
    )


@admin_bp.route("/home-content/fetch-api", methods=["POST"])
@admin_required
def home_content_fetch_api():
    if not _require_manage("home_content"):
        return redirect(url_for("admin.home_content"))
    mode = (request.form.get("api_mode") or "word").strip()
    topic = (request.form.get("topic") or "communication").strip()
    custom_word = (request.form.get("custom_word") or "").strip() or None
    try:
        batch_count = max(1, min(20, int(request.form.get("batch_count") or 10)))
    except ValueError:
        batch_count = 10

    conn = get_db()
    try:
        ensure_home_content_schema(conn)

        if mode in ("icebreaker", "challenge", "tip"):
            existing_rows = conn.execute(
                "SELECT tieu_de_en FROM noi_dung_trang_chu WHERE loai_noi_dung = ?",
                (mode,),
            ).fetchall()
            exclude_titles = {r[0] for r in existing_rows if r[0]}
            if mode == "icebreaker":
                drafts = generate_icebreaker_drafts(
                    topic=topic,
                    count=batch_count,
                    exclude_titles=exclude_titles,
                    keyword=custom_word,
                )
            elif mode == "challenge":
                drafts = generate_challenge_drafts(
                    topic=topic,
                    count=batch_count,
                    exclude_titles=exclude_titles,
                    keyword=custom_word,
                )
            else:
                drafts = generate_tip_drafts(
                    topic=topic,
                    count=batch_count,
                    exclude_titles=exclude_titles,
                    keyword=custom_word,
                )
        elif custom_word:
            draft = generate_word_draft(topic=topic, custom_word=custom_word)
            drafts = [draft] if draft else []
        else:
            existing_rows = conn.execute(
                "SELECT LOWER(tieu_de_en) FROM noi_dung_trang_chu WHERE loai_noi_dung = 'word'"
            ).fetchall()
            exclude_words = {r[0] for r in existing_rows if r[0]}
            drafts = generate_word_drafts(topic=topic, count=batch_count, exclude_words=exclude_words)

        if not drafts:
            flash("Không lấy được dữ liệu phù hợp từ API ngoài. Hãy thử chủ đề hoặc từ khóa khác.", "warning")
            return redirect(url_for("admin.home_content", tab="cho_duyet"))

        flagged_words = []
        for draft in drafts:
            create_content_item(conn, draft, ma_nguoi_tao=session.get("admin_id"))
            flags = draft.get("du_lieu_phu", {}).get("canh_bao", [])
            if flags:
                flagged_words.append(f"{draft['tieu_de_en']} ({', '.join(flags)})")

        names = ", ".join(d["tieu_de_en"] for d in drafts[:5])
        if len(drafts) > 5:
            names += f"... (+{len(drafts) - 5} từ)"
        write_audit_log(
            conn,
            session.get("admin_id"),
            session.get("admin_email", ""),
            "Kéo bản nháp API Trang chủ",
            f"Loại: {mode} | Số lượng: {len(drafts)} | {names}",
        )
        conn.commit()
    finally:
        conn.close()

    if flagged_words:
        flash(
            f"Đã thêm {len(drafts)} bản nháp vào Chờ duyệt (có cảnh báo ở: {', '.join(flagged_words)}).",
            "warning",
        )
    else:
        flash(f"Đã kéo {len(drafts)} bản nháp vào hàng Chờ duyệt để bạn chọn duyệt.", "success")
    return redirect(url_for("admin.home_content", tab="cho_duyet", loai=drafts[0]["loai_noi_dung"]))

@admin_bp.route("/home-content/lookup")
@admin_required
def home_content_lookup():
    if not can_manage("home_content"):
        return jsonify({"ok": False, "error": "Tài khoản của bạn chỉ có quyền xem."}), 403
    word = (request.args.get("word") or "").strip()
    if not word:
        return jsonify({"ok": False, "error": "Chưa nhập từ tiếng Anh."}), 400

    info = fetch_dictionary_info(word)
    if not info:
        return jsonify({"ok": False, "error": f"Không tìm thấy '{word}' trên Free Dictionary API."}), 404

    ex_en, ex_vi = fetch_bilingual_example(info["word"])
    if not ex_en:
        ex_en = info["example_en"]
        ex_vi = translate_en_to_vi(ex_en) if ex_en else ""

    meaning_vi = translate_en_to_vi(info["definition_en"]) if info["definition_en"] else ""
    return jsonify({
        "ok": True,
        "word": info["word"],
        "ipa": info["ipa"],
        "part_of_speech": info["part_of_speech"],
        "audio_url": info["audio_url"],
        "definition_en": info["definition_en"],
        "meaning_vi": meaning_vi,
        "example_en": ex_en,
        "example_vi": ex_vi,
    })


@admin_bp.route("/home-content/save", methods=["POST"])
@admin_required
def home_content_save():
    if not _require_manage("home_content"):
        return redirect(url_for("admin.home_content"))
    ma_noi_dung_raw = (request.form.get("ma_noi_dung") or "").strip()
    loai = (request.form.get("loai_noi_dung") or "word").strip()
    if loai not in ALLOWED_TYPES:
        flash("Loại nội dung không hợp lệ.", "danger")
        return redirect(url_for("admin.home_content"))

    tieu_de_en = (request.form.get("tieu_de_en") or "").strip()
    tieu_de_vi = (request.form.get("tieu_de_vi") or "").strip()
    noi_dung_en = (request.form.get("noi_dung_en") or "").strip()
    noi_dung_vi = (request.form.get("noi_dung_vi") or "").strip()
    ngay_bat_dau = (request.form.get("ngay_bat_dau") or "").strip()
    ngay_ket_thuc = (request.form.get("ngay_ket_thuc") or "").strip()
    action_type = (request.form.get("submit_action") or "save").strip()

    if not tieu_de_en and not tieu_de_vi:
        flash("Cần nhập ít nhất tiêu đề tiếng Anh hoặc tiếng Việt.", "warning")
        return redirect(url_for("admin.home_content"))

    if action_type == "save_and_publish" and (not tieu_de_en or not tieu_de_vi):
        flash("Để duyệt đăng ngay, cần nhập đủ cả nội dung tiếng Anh (EN) và tiếng Việt (VI).", "warning")
        if ma_noi_dung_raw.isdigit():
            return redirect(url_for("admin.home_content", edit=ma_noi_dung_raw))
        return redirect(url_for("admin.home_content"))

    conn = get_db()
    try:
        ensure_home_content_schema(conn)
        target_tab = "cho_duyet"

        if ma_noi_dung_raw.isdigit():
            item_id = int(ma_noi_dung_raw)
            existing = get_content_item(conn, item_id)
            if not existing:
                flash("Không tìm thấy nội dung cần sửa.", "danger")
                return redirect(url_for("admin.home_content"))

            meta = _build_meta_from_form(loai, request.form, existing.get("meta"))
            update_content_item(conn, item_id, {
                "loai_noi_dung": loai,
                "tieu_de_en": tieu_de_en,
                "tieu_de_vi": tieu_de_vi,
                "noi_dung_en": noi_dung_en,
                "noi_dung_vi": noi_dung_vi,
                "du_lieu_phu": meta,
                "ngay_bat_dau": ngay_bat_dau,
                "ngay_ket_thuc": ngay_ket_thuc,
            })
            if action_type == "save_and_publish":
                update_content_status(conn, item_id, "da_duyet", session.get("admin_id"), "")
                target_tab = "da_duyet"
                log_action = "Sửa và duyệt đăng nội dung Trang chủ"
            else:
                target_tab = existing["trang_thai"]
                log_action = "Sửa nội dung Trang chủ"

            write_audit_log(conn, session.get("admin_id"), session.get("admin_email", ""), log_action, f"ID {item_id} | {tieu_de_en}")
            conn.commit()
            flash("Đã lưu cập nhật nội dung.", "success")
        else:
            status = "da_duyet" if action_type == "save_and_publish" else "cho_duyet"
            meta = _build_meta_from_form(loai, request.form, {})
            create_content_item(
                conn,
                {
                    "loai_noi_dung": loai,
                    "tieu_de_en": tieu_de_en,
                    "tieu_de_vi": tieu_de_vi,
                    "noi_dung_en": noi_dung_en,
                    "noi_dung_vi": noi_dung_vi,
                    "du_lieu_phu": meta,
                    "nguon": "thu_cong",
                    "trang_thai": status,
                    "ngay_bat_dau": ngay_bat_dau,
                    "ngay_ket_thuc": ngay_ket_thuc,
                },
                ma_nguoi_tao=session.get("admin_id"),
            )
            target_tab = status
            log_action = "Thêm và duyệt đăng nội dung Trang chủ" if status == "da_duyet" else "Thêm bản nháp nội dung Trang chủ"
            write_audit_log(conn, session.get("admin_id"), session.get("admin_email", ""), log_action, f"Loại: {loai} | {tieu_de_en}")
            conn.commit()
            flash("Đã tạo nội dung mới thành công.", "success")
    finally:
        conn.close()

    return redirect(url_for("admin.home_content", tab=target_tab))


@admin_bp.route("/home-content/<int:item_id>/status", methods=["POST"])
@admin_required
def home_content_status(item_id):
    if not _require_manage("home_content"):
        return redirect(url_for("admin.home_content"))
    new_status = (request.form.get("trang_thai") or "").strip()
    ly_do = (request.form.get("ly_do_luu_tru") or "").strip()

    if new_status not in ALLOWED_STATUSES:
        flash("Trạng thái không hợp lệ.", "danger")
        return redirect(url_for("admin.home_content"))

    conn = get_db()
    try:
        ensure_home_content_schema(conn)
        item = get_content_item(conn, item_id)
        if not item:
            flash("Không tìm thấy nội dung.", "danger")
            return redirect(url_for("admin.home_content"))

        if new_status == "da_duyet" and (not item["tieu_de_en"].strip() or not item["tieu_de_vi"].strip()):
            flash("Vui lòng bấm Sửa và bổ sung đủ cả tiêu đề EN và VI trước khi duyệt đăng.", "warning")
            return redirect(url_for("admin.home_content", tab=item["trang_thai"], edit=item_id))

        update_content_status(conn, item_id, new_status, session.get("admin_id"), ly_do)
        action_map = {
            "da_duyet": "Duyệt đăng nội dung Trang chủ",
            "luu_tru": "Đưa nội dung Trang chủ vào kho lưu trữ",
            "cho_duyet": "Chuyển nội dung Trang chủ về chờ duyệt",
        }
        detail = f"ID {item_id} | {item['tieu_de_en']}"
        if ly_do:
            detail += f" | Lý do: {ly_do}"
        write_audit_log(conn, session.get("admin_id"), session.get("admin_email", ""), action_map[new_status], detail)
        conn.commit()
    finally:
        conn.close()

    flash(f"Đã chuyển nội dung sang mục {STATUS_LABELS[new_status]}.", "success")
    return redirect(url_for("admin.home_content", tab=new_status))


@admin_bp.route("/home-content/<int:item_id>/delete", methods=["POST"])
@admin_required
def home_content_delete(item_id):
    if not _require_manage("home_content"):
        return redirect(url_for("admin.home_content"))
    return_tab = request.form.get("return_tab", "cho_duyet")
    if return_tab not in ALLOWED_STATUSES:
        return_tab = "cho_duyet"

    conn = get_db()
    try:
        ensure_home_content_schema(conn)
        item = get_content_item(conn, item_id)
        if not item:
            flash("Nội dung không tồn tại hoặc đã bị xóa.", "warning")
            return redirect(url_for("admin.home_content", tab=return_tab))

        delete_content_item(conn, item_id)
        write_audit_log(
            conn,
            session.get("admin_id"),
            session.get("admin_email", ""),
            "Xóa vĩnh viễn nội dung Trang chủ",
            f"ID {item_id} | Loại: {item['loai_noi_dung']} | {item['tieu_de_en']}",
        )
        conn.commit()
    finally:
        conn.close()

    flash("Đã xóa vĩnh viễn nội dung khỏi cơ sở dữ liệu.", "info")
    return redirect(url_for("admin.home_content", tab=return_tab))


@admin_bp.route("/home-content/<int:item_id>/pin-today", methods=["POST"])
@admin_required
def home_content_pin_today(item_id):
    if not _require_manage("home_content"):
        return redirect(url_for("admin.home_content"))
    return_loai = request.form.get("return_loai", "all")
    if return_loai != "all" and return_loai not in ALLOWED_TYPES:
        return_loai = "all"

    conn = get_db()
    try:
        ensure_home_content_schema(conn)
        item = pin_content_for_today(conn, item_id)
        if not item:
            flash("Không tìm thấy nội dung cần hiển thị.", "warning")
            return redirect(url_for("admin.home_content", tab="da_duyet", loai=return_loai))
        if item.get("loai_noi_dung") == "challenge":
            try:
                conn.execute("DELETE FROM tham_gia_thu_thach WHERE trang_thai = 'dang_chon'")
            except Exception:
                pass
        write_audit_log(
            conn,
            session.get("admin_id"),
            session.get("admin_email", ""),
            "Ghim nội dung Trang chủ hôm nay",
            f"ID {item_id} | {item['tieu_de_en']}",
        )
        conn.commit()
    finally:
        conn.close()

    flash("Đã đặt mục này hiển thị ngay trên Trang chủ hôm nay.", "success")
    return redirect(url_for("admin.home_content", tab="da_duyet", loai=return_loai))