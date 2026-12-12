import os
from dotenv import load_dotenv
from flask import Flask, redirect, url_for
from . import moderation_bp

load_dotenv()


def create_dev_app() -> Flask:
    '''Khoi tao ung dung Flask doc lap de chay thu giao dien MOD-06 tren local.'''
    app = Flask(__name__)
    app.secret_key = os.getenv("SECRET_KEY", "leatal-mod06-dev-secret")
    app.register_blueprint(moderation_bp)

    @app.route("/")
    def root_redirect():
        return redirect(url_for("moderation.dashboard_page"))

    return app


if __name__ == "__main__":
    create_dev_app().run(debug=True, port=5006)
