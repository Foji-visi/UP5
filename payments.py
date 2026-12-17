"""Онлайн-оплата через API ЮKassa."""
import base64
import json
import urllib.request
import uuid


def _request(config, method, path, body=None):
    auth = f"{config['YOOKASSA_SHOP_ID']}:{config['YOOKASSA_SECRET_KEY']}"
    headers = {"Authorization": "Basic " + base64.b64encode(auth.encode()).decode(),
               "Content-Type": "application/json"}
    if method == "POST":
        headers["Idempotence-Key"] = str(uuid.uuid4())
    request = urllib.request.Request(
        config["YOOKASSA_API_URL"] + path, method=method, headers=headers,
        data=json.dumps(body).encode() if body else None)
    with urllib.request.urlopen(request, timeout=15) as response:
        return json.load(response)


def create_payment(config, order) -> tuple:
    """Создать платёж. Возвращает (id платежа, адрес страницы оплаты)."""
    payment = _request(config, "POST", "/payments", {
        "amount": {"value": f"{order['total']}.00", "currency": "RUB"},
        "capture": True,
        "confirmation": {"type": "redirect",
                         "return_url": f"{config['SITE_URL']}/orders/{order['id']}"},
        "description": f"Заказ № {order['id']}",
    })
    return payment["id"], payment["confirmation"]["confirmation_url"]


def is_paid(config, payment_id: str) -> bool:
    return _request(config, "GET", f"/payments/{payment_id}")["status"] == "succeeded"
