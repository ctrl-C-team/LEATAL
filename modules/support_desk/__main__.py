import os
from dotenv import load_dotenv
from flask import Flask, redirect, url_for
from . import support_desk_bp

load_dotenv()


def create_dev_app() -> Flask:
    '''Khoi tao ung dung Flask doc lap de chay thu giao dien MOD-08 tren local.'''
    app = Flask(__name__)
    app.secret_key = os.getenv("SECRET_KEY", "leatal-mod08-dev-secret")
    app.register_blueprint(support_desk_bp)

    @app.route("/")
    def root_redirect():
        return redirect(url_for("support_desk.dashboard_page"))

    return app


if __name__ == "__main__":
    create_dev_app().run(debug=True, port=5008)
