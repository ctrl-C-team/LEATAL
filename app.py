from flask import Flask, redirect, url_for
from core.database import init_db
from modules.account.routes import account_bp, profile_bp
from modules.connect.routes import connect_bp
from modules.practice.routes import practice_bp

app = Flask(__name__)
app.secret_key = "leatal-secret-key"

init_db()
app.register_blueprint(account_bp)
app.register_blueprint(profile_bp)
app.register_blueprint(connect_bp)
app.register_blueprint(practice_bp)

@app.route("/")
def index():
    return redirect(url_for("account.login"))

if __name__ == "__main__":
    app.run(debug=True)