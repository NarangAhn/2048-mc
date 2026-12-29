"""SMTP 이메일 발송. 접속 정보는 환경변수(GitHub Secrets)에서만 읽는다."""
import os
import smtplib
import ssl
from email.message import EmailMessage
from pathlib import Path

REQUIRED = ("SMTP_USER", "SMTP_PASSWORD", "MAIL_TO")


class MailError(RuntimeError):
    """uncertain=True면 서버가 메일을 받았을 수도 있어 자동 재발송하면 안 된다."""

    def __init__(self, message, uncertain=False):
        super().__init__(message)
        self.uncertain = uncertain


def missing_settings() -> list[str]:
    return [k for k in REQUIRED if not os.getenv(k, "").strip()]


def send(subject: str, html: str, text: str, attachments: list[Path]):
    if missing_settings():
        raise MailError("GitHub Secrets 미설정: " + ", ".join(missing_settings()))
    user = os.environ["SMTP_USER"].strip()
    to = [a.strip() for a in os.environ["MAIL_TO"].replace(";", ",").split(",") if a.strip()]
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = subject, user, ", ".join(to)
    msg.set_content(text)
    msg.add_alternative(html, subtype="html")
    for p in attachments:
        msg.add_attachment(p.read_bytes(), maintype="text", subtype="csv", filename=p.name)
    host = os.getenv("SMTP_HOST") or "smtp.gmail.com"
    port = int(os.getenv("SMTP_PORT") or 465)
    # 예외 원문에는 메일 주소가 들어 있을 수 있어 종류만 남긴다(from None).
    ctx = ssl.create_default_context()
    submitted = False
    try:
        if port == 465:
            server = smtplib.SMTP_SSL(host, port, timeout=60, context=ctx)
        else:
            server = smtplib.SMTP(host, port, timeout=60)
        with server:
            if port != 465:
                server.starttls(context=ctx)
            server.login(user, os.environ["SMTP_PASSWORD"].replace(" ", ""))
            submitted = True
            refused = server.send_message(msg)
            delivered = True
    except smtplib.SMTPAuthenticationError:
        raise MailError("이메일 로그인 실패: SMTP_USER와 앱 비밀번호(SMTP_PASSWORD)를 확인하세요") from None
    except (smtplib.SMTPResponseException, smtplib.SMTPRecipientsRefused) as e:
        raise MailError(f"메일 서버가 발송을 거절함: {type(e).__name__}") from None
    except (smtplib.SMTPException, OSError) as e:
        if locals().get("delivered"):
            return  # 발송 완료 후 연결 종료 단계에서만 난 오류
        raise MailError(f"메일 서버 연결 오류: {type(e).__name__}", uncertain=submitted) from None
    if refused:
        # 일부 수신자에게는 갔으므로 '발송됨'으로 처리한다
        print(f"경고: 수신자 {len(refused)}명에게 발송이 거절되었습니다")
