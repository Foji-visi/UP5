"""Бизнес-логика магазина: корзина, скидки, заказы, остатки."""
import re
from datetime import date, datetime, timedelta

from werkzeug.security import check_password_hash, generate_password_hash

STATUSES = ["Новый", "Готовится", "Передан в доставку", "Доставлен", "Отменён"]
NEXT_STATUSES = {
    "Новый": ["Готовится", "Отменён"],
    "Готовится": ["Передан в доставку", "Отменён"],
    "Передан в доставку": ["Доставлен"],
    "Доставлен": [],
    "Отменён": [],
}


class ShopError(Exception):
    """Ошибка, текст которой показывается пользователю."""


# ---------- пользователи ----------
def register(conn, name, email, phone, password):
    name, email, phone = name.strip(), email.strip().lower(), phone.strip()
    if len(name) < 2:
        raise ShopError("Укажите имя")
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise ShopError("Проверьте адрес электронной почты")
    if len(re.sub(r"\D", "", phone)) != 11:
        raise ShopError("Телефон должен содержать 11 цифр")
    if len(password) < 8:
        raise ShopError("Пароль должен быть не короче 8 символов")
    if conn.execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone():
        raise ShopError("Пользователь с такой почтой уже зарегистрирован")
    return conn.execute("INSERT INTO users (name, email, phone, password_hash) VALUES (?, ?, ?, ?)",
                        (name, email, phone, generate_password_hash(password))).lastrowid


def authenticate(conn, email, password):
    user = conn.execute("SELECT * FROM users WHERE email = ?", (email.strip().lower(),)).fetchone()
    if user is None or not check_password_hash(user["password_hash"], password):
        raise ShopError("Неверная почта или пароль")
    return user


# ---------- каталог ----------
def find_products(conn, category_id=None, query=""):
    rows = conn.execute("SELECT p.*, c.name AS category FROM products p "
                        "JOIN categories c ON c.id = p.category_id ORDER BY p.id").fetchall()
    query = query.strip().lower()
    return [p for p in rows
            if (not category_id or p["category_id"] == category_id)
            and (not query or query in p["name"].lower() or query in p["composition"].lower())]


def get_product(conn, product_id):
    return conn.execute("SELECT p.*, c.name AS category FROM products p "
                        "JOIN categories c ON c.id = p.category_id WHERE p.id = ?", (product_id,)).fetchone()


# ---------- корзина: {"items": {"id": количество}, "promo": ...} ----------
def normalize_quantity(product, raw):
    """Количество из формы: штучный товар - целое число, весовой - шаг 0,1 кг."""
    try:
        value = float(str(raw).replace(",", "."))
    except ValueError:
        raise ShopError("Укажите количество числом") from None
    if product["unit"] == "шт":
        if value != int(value) or value < 1:
            raise ShopError("Штучный товар заказывается целым числом, от 1 шт")
        return int(value)
    value = round(value, 1)
    if value < 0.1:
        raise ShopError("Минимальный вес - 0,1 кг")
    return value


def set_item(conn, cart, product_id, raw, add=False):
    """Положить товар в корзину (add=True) или изменить его количество."""
    product = get_product(conn, product_id)
    if product is None:
        raise ShopError("Товар не найден")
    quantity = normalize_quantity(product, raw)
    if add:
        quantity = round(quantity + cart["items"].get(str(product_id), 0), 1)
    if quantity > product["stock"]:
        raise ShopError(f"«{product['name']}»: в наличии {fmt_quantity(product['stock'])} {product['unit']}")
    cart["items"][str(product_id)] = quantity


def find_promo(conn, code):
    promo = conn.execute("SELECT * FROM promo_codes WHERE code = ?", (code.strip().upper(),)).fetchone()
    if promo is None:
        raise ShopError("Промокод не найден")
    if promo["valid_until"] < date.today().isoformat():
        raise ShopError("Срок действия промокода истёк")
    return promo


def apply_promo(conn, cart, code):
    """Запомнить код. Процент всегда берётся из базы, поэтому скидка не накапливается."""
    cart["promo"] = find_promo(conn, code)["code"]


def cart_summary(conn, cart, config, method="courier"):
    """Строки корзины и все суммы заказа в рублях."""
    lines = []
    for product_id, quantity in cart["items"].items():
        product = get_product(conn, int(product_id))
        if product:
            lines.append({"product": product, "quantity": quantity,
                          "sum": round(product["price"] * quantity)})
    subtotal = sum(line["sum"] for line in lines)
    promo = find_promo(conn, cart["promo"]) if cart.get("promo") else None
    percent = promo["percent"] if promo else 0
    discount = round(subtotal * percent / 100)
    goods = subtotal - discount
    delivery = 0 if method == "pickup" or goods >= config["FREE_DELIVERY_FROM"] or not lines \
        else config["DELIVERY_COST"]
    return {"lines": lines, "subtotal": subtotal, "promo": promo, "percent": percent,
            "discount": discount, "delivery": delivery, "total": goods + delivery,
            "min_date": min_delivery_date(lines)}


def min_delivery_date(lines):
    """Ближайшая дата получения: сегодня + наибольший срок изготовления товаров."""
    return date.today() + timedelta(days=max((l["product"]["lead_days"] for l in lines), default=0))


# ---------- заказы ----------
def check_stock(conn, lines):
    for line in lines:
        product = get_product(conn, line["product"]["id"])
        if product["stock"] < line["quantity"]:
            raise ShopError(f"«{product['name']}» закончился. Измените количество в корзине")


def create_order(conn, user_id, cart, config, method, address, delivery_date, payment):
    """Оформить заказ: записать его в базу и списать товар со склада."""
    if method not in ("courier", "pickup") or payment not in ("cash", "online"):
        raise ShopError("Выберите способ получения и оплаты")
    summary = cart_summary(conn, cart, config, method)
    if not summary["lines"]:
        raise ShopError("Корзина пуста")
    if method == "courier" and len(address.strip()) < 5:
        raise ShopError("Укажите адрес доставки")
    try:
        chosen = date.fromisoformat(delivery_date)
    except ValueError:
        raise ShopError("Укажите дату получения") from None
    if chosen < summary["min_date"]:
        raise ShopError(f"Ближайшая дата получения - {summary['min_date']:%d.%m.%Y}")
    check_stock(conn, summary["lines"])

    conn.execute("BEGIN IMMEDIATE")
    try:
        promo = summary["promo"]
        order_id = conn.execute(
            "INSERT INTO orders (user_id, promo_id, created_at, delivery_date, delivery_method, address, "
            "payment_method, subtotal, discount, delivery_cost, total) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (user_id, promo["id"] if promo else None, datetime.now().isoformat(" ", "minutes"),
             chosen.isoformat(), method, address.strip() if method == "courier" else "", payment,
             summary["subtotal"], summary["discount"], summary["delivery"], summary["total"])).lastrowid
        for line in summary["lines"]:
            updated = conn.execute(
                "UPDATE products SET stock = ROUND(stock - ?, 1) WHERE id = ? AND stock >= ?",
                (line["quantity"], line["product"]["id"], line["quantity"]))
            if updated.rowcount == 0:
                raise ShopError(f"«{line['product']['name']}» закончился. Измените количество в корзине")
            conn.execute("INSERT INTO order_items (order_id, product_id, quantity, price) VALUES (?, ?, ?, ?)",
                         (order_id, line["product"]["id"], line["quantity"], line["product"]["price"]))
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return order_id


def get_order(conn, order_id, user):
    """Заказ по номеру. Покупатель видит только свои заказы, менеджер - все."""
    order = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
    if order and user["role"] != "manager" and order["user_id"] != user["id"]:
        return None
    return order


def order_items(conn, order_id):
    return conn.execute("SELECT i.*, p.name, p.unit, p.image FROM order_items i "
                        "JOIN products p ON p.id = i.product_id WHERE i.order_id = ?", (order_id,)).fetchall()


def change_status(conn, order, status):
    """Сменить статус. При отмене товар возвращается на склад."""
    if status not in NEXT_STATUSES[order["status"]]:
        raise ShopError(f"Нельзя перевести заказ из статуса «{order['status']}» в «{status}»")
    conn.execute("BEGIN IMMEDIATE")
    try:
        changed = conn.execute("UPDATE orders SET status = ? WHERE id = ? AND status = ?",
                               (status, order["id"], order["status"]))
        if changed.rowcount == 0:
            raise ShopError("Статус заказа уже изменён, обновите страницу")
        if status == "Отменён":
            for item in order_items(conn, order["id"]):
                conn.execute("UPDATE products SET stock = ROUND(stock + ?, 1) WHERE id = ?",
                             (item["quantity"], item["product_id"]))
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise


def fmt_quantity(value):
    return f"{value:g}".replace(".", ",")
