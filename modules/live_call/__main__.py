"""Standalone development server for testing modules/live_call (and analytics) locally.

Run from LEATAL root:
    python -m modules.live_call
"""

from __future__ import annotations

import os

from dotenv import load_dotenv
from flask import Flask, redirect, url_for
from flask_socketio import SocketIO

from . import init_live_call

load_dotenv()


def create_dev_app() -> tuple[Flask, SocketIO]:
    app = Flask(__name__)
    app.secret_key = os.getenv("SECRET_KEY", "leatal-dev-secret-key")
    app.config["LIVE_CALL_DEV_MODE"] = True
    app.config["ANALYTICS_DEV_MODE"] = True

    socketio = SocketIO(app, cors_allowed_origins="*")
    init_live_call(app, socketio=socketio)

    # Also mount analytics & matching_social when present for seamless local E2E testing
    try:
        from modules.analytics import init_analytics

        init_analytics(app)
    except ImportError:
        pass

    try:
        from modules.matching_social import init_matching_social

        app.config["MATCHING_DEV_MODE"] = True
        init_matching_social(app, socketio=socketio)
    except ImportError:
        pass

    @app.route("/")
    def index():
        return redirect(url_for("live_call.lobby_page"))

    return app, socketio


if __name__ == "__main__":
    dev_app, dev_socketio = create_dev_app()
    port = int(os.getenv("PORT", "5001"))
    print(f"LEATAL Live Call dev server running at http://127.0.0.1:{port}/call/")
    dev_socketio.run(dev_app, host="127.0.0.1", port=port, debug=True, allow_unsafe_werkzeug=True)
