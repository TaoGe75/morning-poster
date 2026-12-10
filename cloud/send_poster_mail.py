# -*- coding: utf-8 -*-
"""生成海报后，把当天海报作为邮件发出（在 GitHub Actions 里跑）。

只用标准库。凭证由 GitHub Actions Secrets 注入，绝不写进仓库：
  SMTP_USER  发件邮箱完整地址（必填）
  SMTP_PASS  邮箱授权码 / 客户端专用密码（必填，不是网页登录密码）
  SMTP_HOST  可选，缺省按发件邮箱域名推断
  SMTP_PORT  可选，缺省 465（SSL）；587 走 STARTTLS
  MAIL_TO    可选，缺省发给自己；多个收件人用英文逗号分隔

发信失败会非零退出：job 失败 -> 当天海报不提交 -> 后两档定时
发现「今天没有 poster commit」会自动重试，不会静默丢掉。
"""
import html
import json
import os
import smtplib
import ssl
from email.header import Header
from email.mime.image import MIMEImage
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import formataddr, formatdate
from pathlib import Path

BASE = Path(__file__).parent
ROOT = BASE.parent

HOSTS = {
    "qq.com": "smtp.qq.com",
    "foxmail.com": "smtp.qq.com",
    "126.com": "smtp.126.com",
    "163.com": "smtp.163.com",
    "yeah.net": "smtp.yeah.net",
    "gmail.com": "smtp.gmail.com",
    "outlook.com": "smtp.office365.com",
    "hotmail.com": "smtp.office365.com",
}


def env(name, default=""):
    return os.environ.get(name, default).strip()


def build_message(info, img_bytes, sender, recipients):
    d = info["date"]
    month, day = int(d[5:7]), int(d[8:10])
    jieqi = (info.get("jieqi_line") or "").replace(" · ", " ")
    subject = f"早安 · {month}月{day}日 {jieqi}".strip()

    q = info.get("quote") or {}
    quote = q.get("text", "")
    author = q.get("author", "")
    work = q.get("work", "")
    byline = f"{author}《{work}》" if work else author
    date_line = info.get("date_line", "")
    lunar_line = info.get("lunar_line", "")
    jieqi_line = info.get("jieqi_line", "")
    src = info.get("photo_source", "")

    plain_parts = [date_line, lunar_line, jieqi_line, "", quote,
                   f"—— {byline}" if byline else ""]
    if src.startswith("commons:"):
        plain_parts += ["", "图：Wikimedia Commons"]
    plain = "\n".join(x for x in plain_parts if x)

    e = html.escape
    rows = []
    if date_line or lunar_line:
        rows.append(f'<div style="font-size:15px;color:#777">{e(date_line)}　{e(lunar_line)}</div>')
    if jieqi_line:
        rows.append(f'<div style="font-size:15px;color:#777;margin-top:4px">{e(jieqi_line)}</div>')
    if quote:
        rows.append(f'<p style="font-size:19px;font-weight:600;line-height:1.7;margin:20px 0 8px">{e(quote)}</p>')
    if byline:
        rows.append(f'<div style="font-size:14px;color:#999">—— {e(byline)}</div>')
    if src.startswith("commons:"):
        rows.append('<div style="font-size:12px;color:#aaa;margin-top:18px">图：Wikimedia Commons</div>')

    html_body = (
        '<div style="max-width:620px;margin:0 auto;padding:12px;color:#333">'
        '<img src="cid:poster" alt="早安海报" '
        'style="width:100%;height:auto;display:block;border-radius:12px">'
        '<div style="padding:18px 6px;line-height:1.8">'
        + "".join(rows) + "</div></div>"
    )

    msg = MIMEMultipart("mixed")
    msg["Subject"] = Header(subject, "utf-8")
    msg["From"] = formataddr((str(Header("早安海报", "utf-8")), sender))
    msg["To"] = ", ".join(recipients)
    msg["Date"] = formatdate(localtime=True)

    related = MIMEMultipart("related")
    alt = MIMEMultipart("alternative")
    alt.attach(MIMEText(plain, "plain", "utf-8"))
    alt.attach(MIMEText(html_body, "html", "utf-8"))
    related.attach(alt)

    inline = MIMEImage(img_bytes, _subtype="jpeg")
    inline.add_header("Content-ID", "<poster>")
    inline.add_header("Content-Disposition", "inline", filename=f"poster_{d}.jpg")
    related.attach(inline)
    msg.attach(related)

    att = MIMEImage(img_bytes, _subtype="jpeg")
    att.add_header("Content-Disposition", "attachment", filename=f"poster_{d}.jpg")
    msg.attach(att)
    return msg


def main():
    sender = env("SMTP_USER")
    password = env("SMTP_PASS")
    if not sender or not password:
        raise SystemExit(
            "MAIL: 缺少 SMTP_USER / SMTP_PASS（GitHub Actions Secrets）。"
            "本次不提交海报，后续档会重试。"
        )
    domain = sender.rsplit("@", 1)[-1].lower()
    host = env("SMTP_HOST") or HOSTS.get(domain, "smtp." + domain)
    port = int(env("SMTP_PORT", "465"))
    recipients = [x.strip() for x in (env("MAIL_TO") or sender).split(",") if x.strip()]

    info = json.loads((BASE / "_info.json").read_text(encoding="utf-8"))
    d = info["date"]
    img = ROOT / "posters" / f"poster_{d}.jpg"
    if not img.is_file():
        raise SystemExit(f"MAIL: 找不到海报 {img}")
    img_bytes = img.read_bytes()

    msg = build_message(info, img_bytes, sender, recipients)
    ctx = ssl.create_default_context()
    if port == 465:
        server = smtplib.SMTP_SSL(host, port, timeout=30, context=ctx)
    else:
        server = smtplib.SMTP(host, port, timeout=30)
        server.ehlo()
        server.starttls(context=ctx)
        server.ehlo()
    with server:
        server.login(sender, password)
        server.sendmail(sender, recipients, msg.as_string())

    print(f"MAIL: OK -> {', '.join(recipients)} | {host}:{port} | "
          f"poster_{d}.jpg {len(img_bytes)//1024} KB")


if __name__ == "__main__":
    main()
