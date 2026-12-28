import os
import random
import sys
from datetime import datetime, timezone
import requests

BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
EVENT_NAME = os.environ.get("GITHUB_EVENT_NAME", "manual")

LOG_PATH = os.path.join(os.path.dirname(__file__), "cloud_run.log")

TARGETS = [
    ("Payhip Flagship", "https://payhip.com/b/3wGEq"),
    ("Payhip Store", "https://payhip.com/nordivel"),
    ("YouTube Channel", "https://www.youtube.com/channel/UCEfunvEPurdBOdhw7htHHnQ"),
    ("Pinterest Board", "https://www.pinterest.com/torupa2010/nordivel/"),
]

FALLBACK_OK_LINES = [
    "Все витрины на месте, ни одна ссылка не отвалилась — трафик может идти спокойно.",
    "Пробежался по точкам: Payhip, YouTube и Pinterest дышат ровно, сбоев нет.",
    "Порядок на базе: магазин и каналы отвечают чётко, держим строй.",
]

FALLBACK_ALERT_LINES = [
    "Есть просадка по одной из витрин — глянь статусы ниже, надо проверить.",
    "Одна из точек дала сбой! Ниже точный расклад, что именно хромает.",
]


def check_targets() -> tuple[list[str], list[str], bool]:
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        )
    }
    html_lines = []
    plain_lines = []
    has_error = False
    for name, url in TARGETS:
        try:
            resp = requests.get(url, headers=headers, timeout=15, allow_redirects=True)
            is_cf_shield = resp.status_code == 403 and (
                "cf-ray" in resp.headers or "cloudflare" in resp.headers.get("server", "").lower()
            )
            ok = (200 <= resp.status_code < 400) or is_cf_shield
            icon = "✅" if ok else "⚠️"
            if not ok:
                has_error = True
            note = " (Cloudflare OK)" if is_cf_shield else ""
            html_lines.append(f"{icon} <b>{name}:</b> HTTP {resp.status_code}{note}")
            plain_lines.append(f"{name}: HTTP {resp.status_code}{note}")
        except Exception as exc:
            has_error = True
            err_name = exc.__class__.__name__
            html_lines.append(f"❌ <b>{name}:</b> ERROR ({err_name})")
            plain_lines.append(f"{name}: ERROR ({err_name})")
    return html_lines, plain_lines, has_error


def generate_live_comment(plain_lines: list[str], has_error: bool) -> str:
    if not GEMINI_API_KEY:
        pool = FALLBACK_ALERT_LINES if has_error else FALLBACK_OK_LINES
        return random.choice(pool)

    prompt = (
        "Ты — живой, прямой, остроумный напарник-инженер (без канцелярита, без смайликов в каждом слове, "
        "без шаблонов вроде 'Рад сообщить' или 'Системы в норме'). "
        "Напиши ровно 1–2 живых коротких предложения на русском языке по итогам проверки витрин:\n"
        + "\n".join(plain_lines)
        + ("\nЕсть ошибка, предупреди по-деловому." if has_error else "\nВсё работает, скажи коротко и по-человечески.")
    )
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_API_KEY}"
    try:
        resp = requests.post(
            url,
            json={
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 0.9, "maxOutputTokens": 120},
            },
            timeout=15,
        )
        if resp.status_code == 200:
            data = resp.json()
            parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
            text = "".join(p.get("text", "") for p in parts).strip()
            if text:
                return text
    except Exception:
        pass
    pool = FALLBACK_ALERT_LINES if has_error else FALLBACK_OK_LINES
    return random.choice(pool)


def send_telegram(text: str) -> str:
    if not BOT_TOKEN or not CHAT_ID:
        return "skipped (missing TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID)"
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    resp = requests.post(
        url,
        json={"chat_id": CHAT_ID, "text": text, "parse_mode": "HTML", "disable_web_page_preview": True},
        timeout=15,
    )
    data = resp.json()
    return f"ok={data.get('ok')} msg_id={data.get('result', {}).get('message_id')}"


def run() -> int:
    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    html_lines, plain_lines, has_error = check_targets()
    live_comment = generate_live_comment(plain_lines, has_error)

    header = "🚨 <b>NORDIVEL: ТРЕВОГА ПО ВИТРИНАМ</b>" if has_error else "⚡ <b>NORDIVEL ПУЛЬС</b>"
    msg = (
        f"{header}\n"
        f"{live_comment}\n\n"
        + "\n".join(html_lines)
        + f"\n\n<i>{EVENT_NAME} • {now_utc} • 0.00 грн</i>"
    )

    tg_result = send_telegram(msg)
    log_text = "\n".join(
        [f"[{now_utc}] Trigger={EVENT_NAME}", f"Comment: {live_comment}", *html_lines, f"Telegram: {tg_result}"]
    )
    with open(LOG_PATH, "w", encoding="utf-8") as lf:
        lf.write(log_text + "\n")
    print(log_text)
    return 1 if has_error else 0


if __name__ == "__main__":
    sys.exit(run())
