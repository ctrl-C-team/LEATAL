"""Standalone development server for testing modules/analytics locally.

Run from LEATAL root:
    python -m modules.analytics
"""

from __future__ import annotations

import os

from dotenv import load_dotenv
from flask import Flask, redirect, url_for

from . import init_analytics

load_dotenv()


def create_dev_app() -> Flask:
    app = Flask(__name__)
    app.secret_key = os.getenv("SECRET_KEY", "leatal-dev-secret-key")
    app.config["ANALYTICS_DEV_MODE"] = True
    init_analytics(app)

    @app.route("/")
    def index():
        return redirect(url_for("analytics.dashboard_page"))

    return app


if __name__ == "__main__":
    dev_app = create_dev_app()
    port = int(os.getenv("PORT", "5002"))
    print(f"LEATAL Analytics dev server running at http://127.0.0.1:{port}/analytics/")
    dev_app.run(host="127.0.0.1", port=port, debug=True)
