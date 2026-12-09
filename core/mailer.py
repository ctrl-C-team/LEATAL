import os
import smtplib
import ssl
from email.mime.text import MIMEText
from email.header import Header


def send_email(to_email, subject, body):
    """
    Gửi email thật qua Gmail SMTP_SSL (cổng 465) hoặc STARTTLS (cổng 587).
    Trả về True nếu gửi thật thành công, False nếu chưa cấu hình .env (chế độ mô phỏng).
    """
    mail_user = (os.getenv('MAIL_USERNAME') or '').strip()
    mail_pass = (os.getenv('MAIL_PASSWORD') or '').replace(' ', '').strip()
    mail_server = (os.getenv('MAIL_SERVER') or 'smtp.gmail.com').strip()
    mail_port = int(os.getenv('MAIL_PORT') or 465)

    if not mail_user or not mail_pass:
        print(f"=== [MOCK EMAIL -> {to_email}] {subject} ===\n{body}\n")
        return False

    msg = MIMEText(body, 'plain', 'utf-8')
    msg['Subject'] = Header(subject, 'utf-8')
    msg['From'] = f"LEATAL <{mail_user}>"
    msg['To'] = to_email

    context = ssl.create_default_context()

    if mail_port == 465:
        with smtplib.SMTP_SSL(mail_server, mail_port, context=context, timeout=15) as server:
            server.login(mail_user, mail_pass)
            server.sendmail(mail_user, [to_email], msg.as_string())
    else:
        with smtplib.SMTP(mail_server, mail_port, timeout=15) as server:
            server.ehlo()
            server.starttls(context=context)
            server.ehlo()
            server.login(mail_user, mail_pass)
            server.sendmail(mail_user, [to_email], msg.as_string())

    return True