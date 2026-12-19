"""Proje genelindeki ayarlar. Değerler ortam değişkenlerinden veya .env dosyasından okunur."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
MODEL_DIR = ROOT / "models"
REPORT_DIR = ROOT / "reports"
CONFIG_DIR = ROOT / "config"


def _load_dotenv(override: bool = False) -> None:
    """python-dotenv bağımlılığı olmadan basit .env okuyucu."""
    env_file = ROOT / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        k, v = key.strip(), value.strip().strip('"').strip("'")
        if override or not os.environ.get(k):
            os.environ[k] = v


_load_dotenv()

DB_PATH = Path(os.environ.get("IHALEBOT_DB", DATA_DIR / "ihaleler.db"))

# ilan.gov.tr
ILAN_BASE_URL = "https://www.ilan.gov.tr"
ILAN_SEARCH_ENDPOINT = "/api/api/services/app/Ad/AdsByFilter"
ILAN_DETAIL_ENDPOINT = "/api/api/services/app/AdDetail/GetAdDetail"
ILAN_AD_TYPE_IHALE = 3  # ats parametresi: 3 = İhale
ILAN_PAGE_SIZE = 20  # API sayfa başına en fazla 20 kayıt döndürüyor
REQUEST_DELAY_SEC = float(os.environ.get("IHALEBOT_DELAY", "0.4"))

# İhaleGlobal Açık Veri API (PostgREST, CC BY 4.0 — EKAP agrega piyasa istatistikleri)
IHALEGLOBAL_BASE_URL = os.environ.get("IHALEGLOBAL_BASE_URL", "https://ihaleglobal.com/rest/v1")
IHALEGLOBAL_ANON_KEY = os.environ.get(
    "IHALEGLOBAL_ANON_KEY",
    "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJyb2xlIjoiYW5vbiIsImlzcyI6InN1cGFiYXNlIiwiaWF0IjoxNzg0MzA3MTU4LCJleHAiOjE5NDE5ODcxNTh9.CjNKulvirotDD_y2oO2QKgo0kbqYvL0jUSV1RiDMoso",
)
IHALEGLOBAL_API_KEY = os.environ.get("IHALEGLOBAL_API_KEY", "")  # opsiyonel .edu.tr akademik / kurumsal anahtar

# Bildirimler
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")
SMTP_HOST = os.environ.get("SMTP_HOST", "")
SMTP_PORT = int(os.environ.get("SMTP_PORT", "587"))
SMTP_USER = os.environ.get("SMTP_USER", "")
SMTP_PASS = os.environ.get("SMTP_PASS", "")
MAIL_TO = os.environ.get("MAIL_TO", "")
NOTIFY_RULES_FILE = CONFIG_DIR / "bildirim_kurallari.json"

# Güvenlik, API ve Canlıya Alma
SECRET_KEY = os.environ.get("IHALEBOT_SECRET_KEY", "dev-insecure-change-me-in-production")
TOKEN_EXPIRE_HOURS = int(os.environ.get("IHALEBOT_TOKEN_EXPIRE_HOURS", "72"))
CORS_ORIGINS = [o.strip() for o in os.environ.get("IHALEBOT_CORS_ORIGINS", "*").split(",") if o.strip()]
ALLOW_INSECURE_SSL = os.environ.get("IHALEBOT_ALLOW_INSECURE_SSL", "false").lower() in ("1", "true", "yes")
API_BASE_URL = os.environ.get("IHALEBOT_API_URL", "http://127.0.0.1:8000")
ADMIN_API_KEY = os.environ.get("IHALEBOT_ADMIN_API_KEY", "")


def reload_env() -> None:
    """Çalışma sırasında güncellenen .env bildirim ayarlarını yeniden yükler."""
    global TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASS, MAIL_TO
    _load_dotenv(override=True)
    TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")
    SMTP_HOST = os.environ.get("SMTP_HOST", "")
    SMTP_PORT = int(os.environ.get("SMTP_PORT", "587"))
    SMTP_USER = os.environ.get("SMTP_USER", "")
    SMTP_PASS = os.environ.get("SMTP_PASS", "")
    MAIL_TO = os.environ.get("MAIL_TO", "")

for _d in (DATA_DIR, MODEL_DIR, REPORT_DIR):
    _d.mkdir(parents=True, exist_ok=True)
