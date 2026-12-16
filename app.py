import os
from flask import Flask, redirect, url_for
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
@app.route("/")
def index():
    return redirect(url_for("account.login"))

if __name__ == "__main__":
    app.run(debug=True)