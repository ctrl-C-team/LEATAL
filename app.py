import os
from flask import Flask, jsonify
from dotenv import load_dotenv
from core.database import get_db_connection
from modules.account import account_bp

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("204206", "204206")
app.register_blueprint(account_bp)
from modules.admin_rbac.routes import admin_bp
app.register_blueprint(admin_bp)
@app.route("/")
def index():
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("SELECT ma_trinh_do, ten_trinh_do FROM trinh_do ORDER BY thu_tu;")
        levels = cur.fetchall()
        cur.close()
        conn.close()
        return jsonify({
            "status": "Ket noi PostgreSQL thanh cong!",
            "trinh_do": levels
        })
    except Exception as e:
        return jsonify({"status": "Loi ket noi", "error": str(e)}), 500

if __name__ == "__main__":
    app.run(debug=True)