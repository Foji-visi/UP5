"""Настройки приложения: читаются из файла .env или переменных окружения."""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "")
    DATABASE = str(BASE_DIR / os.getenv("DATABASE", "shop.db"))
    HOST = os.getenv("HOST", "127.0.0.1")
    PORT = int(os.getenv("PORT", "8000"))

    DELIVERY_COST = int(os.getenv("DELIVERY_COST", "300"))
    FREE_DELIVERY_FROM = int(os.getenv("FREE_DELIVERY_FROM", "3000"))

    PAYMENT_MODE = os.getenv("PAYMENT_MODE", "test")  # test | yookassa
    YOOKASSA_API_URL = os.getenv("YOOKASSA_API_URL", "https://api.yookassa.ru/v3")
    YOOKASSA_SHOP_ID = os.getenv("YOOKASSA_SHOP_ID", "")
    YOOKASSA_SECRET_KEY = os.getenv("YOOKASSA_SECRET_KEY", "")
    SITE_URL = os.getenv("SITE_URL", "http://127.0.0.1:8000")

    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
