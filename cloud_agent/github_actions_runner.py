import os
import sys
from datetime import datetime, timezone
import requests

BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
EVENT_NAME = os.environ.get("GITHUB_EVENT_NAME", "manual")

LOG_PATH = os.path.join(os.path.dirname(__file__), "cloud_run.log")

TARGETS = [
    ("Payhip Flagship", "https://payhip.com/b/3wGEq"),
    ("Payhip Store", "https://payhip.com/nordivel"),
    ("YouTube Channel", "https://www.youtube.com/channel/UCEfunvEPurdBOdhw7htHHnQ"),
    ("Pinterest Board", "https://www.pinterest.com/torupa2010/nordivel/"),
]


def check_targets() -> tuple[list[str], bool]:
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        )
    }
    lines = []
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
            lines.append(f"{icon} <b>{name}:</b> HTTP {resp.status_code}{note}")
        except Exception as exc:
            has_error = True
            lines.append(f"❌ <b>{name}:</b> ERROR ({exc.__class__.__name__})")
    return lines, has_error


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
    status_lines, has_error = check_targets()

    header = "🚨 <b>NORDIVEL ALERT</b>" if has_error else "☁️ <b>NORDIVEL 24/7 CLOUD HEARTBEAT</b>"
    msg = (
        f"{header}\n"
        f"<i>Trigger: {EVENT_NAME} • {now_utc}</i>\n\n"
        + "\n".join(status_lines)
        + "\n\n• <b>Cost:</b> 0.00 грн (GitHub Actions)"
    )

    tg_result = send_telegram(msg)
    log_text = "\n".join([f"[{now_utc}] Trigger={EVENT_NAME}", *status_lines, f"Telegram: {tg_result}"])
    with open(LOG_PATH, "w", encoding="utf-8") as lf:
        lf.write(log_text + "\n")
    print(log_text)
    return 1 if has_error else 0


if __name__ == "__main__":
    sys.exit(run())
