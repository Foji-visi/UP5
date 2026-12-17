"""Подключение к SQLite, создание таблиц и начальные данные."""
import getpass
import sqlite3
import sys
from datetime import date, timedelta
from pathlib import Path

from werkzeug.security import generate_password_hash

SCHEMA = Path(__file__).with_name("schema.sql")

CATEGORIES = ["Торты", "Пирожные", "Конфеты", "Печенье и пряники"]

# категория, название, описание, состав, цена, единица, остаток, срок изготовления (дней), картинка
PRODUCTS = [
    (1, "Торт «Медовик»", "Медовые коржи со сметанным кремом, 1 кг.",
     "мука, мёд, сметана, сахар, яйцо, масло сливочное", 1450, "шт", 6, 0, "medovik"),
    (1, "Торт «Красный бархат»", "Бисквит с какао и кремом из сливочного сыра, 1 кг.",
     "мука, сыр сливочный, какао, сахар, яйцо, масло", 1750, "шт", 4, 0, "velvet"),
    (1, "Торт на заказ «Праздничный»", "Бисквит с ягодами и надписью, 2 кг. Изготовление 2 дня.",
     "мука, сливки, ягоды, сахар, яйцо, желатин", 3200, "шт", 10, 2, "holiday"),
    (2, "Эклер ванильный", "Заварное тесто, ванильный крем, шоколадная глазурь.",
     "мука, яйцо, молоко, масло, шоколад, ваниль", 120, "шт", 40, 0, "eclair"),
    (2, "Макарон, набор 6 шт.", "Фисташка, малина, лимон, шоколад, кофе, ваниль.",
     "миндальная мука, белок яичный, сахар, сливки", 690, "шт", 15, 0, "macaron"),
    (2, "Корзиночка с ягодами", "Песочная корзиночка с кремом и свежими ягодами.",
     "мука, масло, сливки, ягоды, сахар", 180, "шт", 24, 0, "tart"),
    (2, "Чизкейк «Классический»", "Порция чизкейка с малиновым соусом, 130 г.",
     "сыр сливочный, печенье, сливки, яйцо, сахар", 260, "шт", 18, 0, "cheesecake"),
    (3, "Трюфели шоколадные", "Конфеты ручной работы в какао. Продаются на вес.",
     "шоколад, сливки, масло, какао", 1290, "кг", 8, 0, "truffle"),
    (3, "Конфеты «Птичье молоко»", "Нежное суфле в тёмном шоколаде. Продаются на вес.",
     "белок яичный, молоко сгущённое, шоколад, агар", 980, "кг", 10, 0, "milk"),
    (3, "Мармелад фруктовый", "Мармелад на пектине в сахаре. Продаётся на вес.",
     "пюре фруктовое, сахар, пектин", 540, "кг", 12, 0, "marmalade"),
    (4, "Печенье овсяное", "Домашнее печенье с изюмом. Продаётся на вес.",
     "хлопья овсяные, мука, масло, изюм, сахар, яйцо", 420, "кг", 14, 0, "oat"),
    (4, "Пряник имбирный", "Расписной пряник с сахарной глазурью.",
     "мука, мёд, имбирь, корица, сахар, белок яичный", 150, "шт", 50, 0, "ginger"),
]


def connect(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(path, timeout=10, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    """Создать таблицы и заполнить справочники, если база пустая."""
    conn.executescript(SCHEMA.read_text(encoding="utf-8"))
    if conn.execute("SELECT COUNT(*) FROM categories").fetchone()[0]:
        return
    conn.executemany("INSERT INTO categories (name) VALUES (?)", [(c,) for c in CATEGORIES])
    conn.executemany(
        "INSERT INTO products (category_id, name, description, composition, price, unit, stock, "
        "lead_days, image) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", PRODUCTS)
    today = date.today()
    conn.executemany("INSERT INTO promo_codes (code, percent, valid_until) VALUES (?, ?, ?)", [
        ("СЛАДКО10", 10, (today + timedelta(days=90)).isoformat()),
        ("ЛЕТО15", 15, (today - timedelta(days=100)).isoformat()),
    ])


def create_manager(conn: sqlite3.Connection, email: str, password: str) -> None:
    conn.execute("INSERT INTO users (name, email, phone, password_hash, role) VALUES (?, ?, ?, ?, 'manager')",
                 ("Менеджер магазина", email.lower(), "+7 900 000-00-00", generate_password_hash(password)))


if __name__ == "__main__":
    from config import Config

    connection = connect(Config.DATABASE)
    init_db(connection)
    print("База данных готова:", Config.DATABASE)
    if len(sys.argv) == 3 and sys.argv[1] == "create-manager":
        create_manager(connection, sys.argv[2], getpass.getpass("Пароль менеджера: "))
        print("Создан менеджер:", sys.argv[2])
