import os
from flask import Flask, Response, redirect, url_for
from core.database import init_db
from modules.account.routes import account_bp, profile_bp
from modules.connect.routes import connect_bp
from modules.practice.routes import practice_bp
from modules.notifications.routes import notifications_bp
from modules.safety.routes import safety_bp
from modules.admin.routes import admin_bp

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "leatal-secret-key")

init_db()
app.register_blueprint(account_bp)
app.register_blueprint(profile_bp)
app.register_blueprint(connect_bp)
app.register_blueprint(practice_bp)
app.register_blueprint(notifications_bp)
app.register_blueprint(safety_bp)
app.register_blueprint(admin_bp)


@app.route("/favicon.ico")
def favicon():
    svg = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
      <defs>
        <linearGradient id="g" x1="0%" y1="0%" x2="100%" y2="100%">
          <stop offset="0%" stop-color="#4f46e5"/>
          <stop offset="50%" stop-color="#9333ea"/>
          <stop offset="100%" stop-color="#06b6d4"/>
        </linearGradient>
      </defs>
      <rect width="64" height="64" rx="16" fill="url(#g)"/>
      <rect x="13" y="27" width="5" height="10" rx="2.5" fill="#ffffff"/>
      <rect x="21" y="20" width="5" height="24" rx="2.5" fill="#ffffff"/>
      <rect x="29" y="14" width="6" height="36" rx="3" fill="#ffffff"/>
      <rect x="38" y="20" width="5" height="24" rx="2.5" fill="#ffffff"/>
      <rect x="46" y="27" width="5" height="10" rx="2.5" fill="#ffffff"/>
    </svg>"""
    return Response(svg, mimetype="image/svg+xml")


@app.route("/")
def index():
    return redirect(url_for("account.login"))


if __name__ == "__main__":
    app.run(debug=True)