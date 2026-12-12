"""Standalone development server for testing modules/matching_social locally.

Run from LEATAL root:
    python -m modules.matching_social
"""

from __future__ import annotations

import os

from dotenv import load_dotenv
from flask import Flask, redirect, url_for
from flask_socketio import SocketIO

from . import init_matching_social
from .db import db_cursor

load_dotenv()


def seed_demo_users() -> None:
    """Create 3 sample active learners if nguoi_dung is empty (for local dev testing)."""
    with db_cursor(commit=True) as cur:
        cur.execute("SELECT COUNT(*) AS total FROM nguoi_dung;")
        if cur.fetchone()["total"] > 0:
            return

        demo_users = [
            ("tantai@leatal.local", "Tấn Tài", "Nam", "2004-05-10", "B1", "GOAL-01", "VN", "Thích luyện nói tiếng Anh về công nghệ và du lịch."),
            ("minhanh@leatal.local", "Minh Anh", "Nữ", "2003-08-22", "B2", "GOAL-01", "VN", "Chuẩn bị phỏng vấn và giao tiếp hằng ngày."),
            ("hoangnam@leatal.local", "Hoàng Nam", "Nam", "2001-11-15", "B1", "GOAL-02", "VN", "Luyện Speaking cùng bạn mới."),
        ]
        created_ids: list[int] = []
        for email, name, gender, dob, level, goal, country, bio in demo_users:
            cur.execute(
                """
                INSERT INTO nguoi_dung (
                    email, email_chuan_hoa, ten_hien_thi, gioi_tinh, ngay_sinh,
                    ma_trinh_do, ma_muc_tieu, ma_quoc_gia, gioi_thieu, trang_thai_tai_khoan
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'Hoạt động')
                ON CONFLICT (email_chuan_hoa) DO NOTHING
                RETURNING ma_nguoi_dung;
                """,
                (email, email, name, gender, dob, level, goal, country, bio),
            )
            row = cur.fetchone()
            if row:
                uid = row["ma_nguoi_dung"]
                created_ids.append(uid)
                cur.execute(
                    """
                    INSERT INTO cai_dat_rieng_tu (
                        ma_nguoi_dung, hien_anh_dai_dien, hien_gioi_thieu,
                        hien_quoc_gia, hien_nhom_tuoi, hien_chu_de, hien_trang_thai_truc_tuyen
                    )
                    VALUES (%s, TRUE, TRUE, TRUE, TRUE, TRUE, TRUE)
                    ON CONFLICT (ma_nguoi_dung) DO NOTHING;
                    """,
                    (uid,),
                )
                cur.execute(
                    """
                    INSERT INTO quan_tam (ma_nguoi_dung, ma_chu_de, muc_do_uu_tien)
                    VALUES (%s, 'TOP-01', 1), (%s, 'TOP-03', 2)
                    ON CONFLICT DO NOTHING;
                    """,
                    (uid, uid),
                )


def create_dev_app() -> tuple[Flask, SocketIO]:
    app = Flask(__name__)
    app.secret_key = os.getenv("SECRET_KEY", "leatal-dev-secret-key")
    app.config["MATCHING_DEV_MODE"] = True

    socketio = SocketIO(app, cors_allowed_origins="*")
    init_matching_social(app, socketio=socketio)

    @app.route("/")
    def index():
        return redirect(url_for("matching_social.lobby_page"))

    @app.route("/matching/dev-seed", methods=["POST"])
    def dev_seed():
        seed_demo_users()
        return redirect(url_for("matching_social.dev_switch_page"))

    return app, socketio


if __name__ == "__main__":
    dev_app, dev_socketio = create_dev_app()
    port = int(os.getenv("PORT", "5000"))
    print(f"LEATAL Matching & Social dev server running at http://127.0.0.1:{port}/matching/")
    dev_socketio.run(dev_app, host="127.0.0.1", port=port, debug=True, allow_unsafe_werkzeug=True)
