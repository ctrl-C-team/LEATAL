import os
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
import requests
from dotenv import load_dotenv

load_dotenv()


def send_otp_email(to_email: str, otp_code: str, purpose: str = "xác thực tài khoản") -> tuple[bool, str]:
    """
    Gửi mã OTP 6 số.
    - Trên Render (có GAS_MAIL_URL & GAS_MAIL_SECRET): gửi qua Google Apps Script HTTP API để không bị chặn cổng SMTP.
    - Dưới máy local (không có GAS_MAIL_URL): dự phòng gửi qua Gmail SMTP.
    Trả về (True, "") nếu thành công, hoặc (False, lý_do) nếu lỗi.
    """
    from_name = os.getenv("SMTP_FROM_NAME", "LEATAL English Practice").strip()
    subject = f"[LEATAL] Mã OTP {purpose}: {otp_code}"
    text_body = f"Ma OTP {purpose} LEATAL cua ban la: {otp_code}. Ma co hieu luc trong 10 phut."
    html_body = f"""
    <div style="font-family: 'Segoe UI', Arial, sans-serif; max-width: 480px; margin: 0 auto; padding: 28px; border: 1px solid #e2e8f0; border-radius: 16px; background: #ffffff;">
        <div style="display: flex; align-items: center; gap: 10px; margin-bottom: 18px;">
            <div style="width: 36px; height: 36px; border-radius: 10px; background: #5b46ff; color: #fff; font-weight: 800; font-size: 18px; text-align: center; line-height: 36px;">L</div>
            <span style="font-size: 20px; font-weight: 800; color: #0f172a;">LEATAL</span>
        </div>
        <h2 style="font-size: 18px; color: #0f172a; margin: 0 0 10px;">Mã xác thực {purpose}</h2>
        <p style="font-size: 14px; color: #475569; line-height: 1.5; margin: 0 0 20px;">
            Xin chào, đây là mã OTP 6 chữ số của bạn trên nền tảng luyện nói tiếng Anh <strong>LEATAL</strong>. Mã có hiệu lực trong <strong>10 phút</strong>:
        </p>
        <div style="text-align: center; padding: 16px; background: #f1f5f9; border-radius: 12px; letter-spacing: 8px; font-size: 28px; font-weight: 800; color: #5b46ff; margin-bottom: 20px;">
            {otp_code}
        </div>
        <p style="font-size: 12px; color: #94a3b8; margin: 0;">
            Nếu bạn không thực hiện yêu cầu này, vui lòng bỏ qua email này. Tuyệt đối không chia sẻ mã OTP cho bất kỳ ai.
        </p>
    </div>
    """

    # 1. Ưu tiên gửi qua Google Apps Script HTTP API (chạy tốt trên Render)
    gas_url = os.getenv("GAS_MAIL_URL", "").strip()
    gas_secret = os.getenv("GAS_MAIL_SECRET", "").strip()

    if gas_url and gas_secret:
        try:
            resp = requests.post(
                gas_url,
                json={
                    "secret": gas_secret,
                    "to": to_email,
                    "subject": subject,
                    "otp": str(otp_code),
                    "body": text_body,
                    "html": html_body,
                },
                timeout=15,
                allow_redirects=True,
            )
            try:
                data = resp.json()
            except ValueError:
                preview = resp.text[:250].replace("\n", " ")
                return False, f"GAS tra ve khong phai JSON (HTTP {resp.status_code}): {preview}"

            if resp.status_code == 200 and data.get("ok") is True:
                return True, ""
            return False, f"GAS API lỗi ({resp.status_code}): {data.get('error', resp.text)}"
        except Exception as exc:
            return False, str(exc)

    # 2. Dự phòng gửi qua Gmail SMTP (khi chạy local)
    smtp_host = os.getenv("SMTP_HOST", "smtp.gmail.com").strip()
    smtp_port = int(os.getenv("SMTP_PORT", "587"))
    smtp_user = os.getenv("SMTP_USER", "").strip()
    smtp_pass = os.getenv("SMTP_PASS", "").replace(" ", "").strip()

    if not smtp_user or not smtp_pass or "your_gmail" in smtp_user:
        return False, "Chưa cấu hình GAS_MAIL_URL / GAS_MAIL_SECRET hoặc SMTP_USER / SMTP_PASS"

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = f"{from_name} <{smtp_user}>"
    msg["To"] = to_email
    msg.attach(MIMEText(text_body, "plain", "utf-8"))
    msg.attach(MIMEText(html_body, "html", "utf-8"))

    try:
        with smtplib.SMTP(smtp_host, smtp_port, timeout=12) as server:
            server.ehlo()
            server.starttls()
            server.login(smtp_user, smtp_pass)
            server.sendmail(smtp_user, [to_email], msg.as_string())
        return True, ""
    except Exception as exc:
        return False, str(exc)