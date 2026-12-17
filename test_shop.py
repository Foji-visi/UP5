"""Модульные тесты магазина. Запуск: python -m unittest -v test_shop"""
import json
import os
import tempfile
import threading
import unittest
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer

import db
import payments
import services
from services import ShopError

CONFIG = {"DELIVERY_COST": 300, "FREE_DELIVERY_FROM": 3000}
MEDOVIK, HOLIDAY, ECLAIR, TRUFFLE = 1, 3, 4, 8
TODAY = date.today().isoformat()


def new_cart():
    return {"items": {}, "promo": None}


class ShopTest(unittest.TestCase):
    def setUp(self):
        handle, self.path = tempfile.mkstemp(suffix=".db")
        os.close(handle)
        self.conn = db.connect(self.path)
        db.init_db(self.conn)
        self.anna = services.register(self.conn, "Анна", "anna@example.com", "+7 900 111-22-33", "password1")
        self.ivan = services.register(self.conn, "Иван", "ivan@example.com", "+7 900 444-55-66", "password2")

    def tearDown(self):
        self.conn.close()
        os.remove(self.path)

    def user(self, user_id):
        return self.conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()

    def order(self, user_id, product_id, quantity):
        cart = new_cart()
        services.set_item(self.conn, cart, product_id, quantity)
        return services.create_order(self.conn, user_id, cart, CONFIG, "pickup", "", TODAY, "cash")

    def stock(self, product_id):
        return services.get_product(self.conn, product_id)["stock"]

    # ---------- проверка исправленных ошибок ----------
    def test_bug001_last_item_sold_once(self):
        """Два покупателя одновременно заказывают последний торт."""
        self.conn.execute("UPDATE products SET stock = 1 WHERE id = ?", (MEDOVIK,))
        barrier, original, results = threading.Barrier(2), services.check_stock, []

        def slow_check(conn, lines):
            original(conn, lines)
            barrier.wait(5)

        def buy(user_id):
            conn = db.connect(self.path)
            try:
                services.create_order(conn, user_id, {"items": {str(MEDOVIK): 1}, "promo": None},
                                      CONFIG, "pickup", "", TODAY, "cash")
                results.append("ok")
            except ShopError:
                results.append("отказ")
            finally:
                conn.close()

        services.check_stock = slow_check
        try:
            threads = [threading.Thread(target=buy, args=(u,)) for u in (self.anna, self.ivan)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
        finally:
            services.check_stock = original
        self.assertEqual(self.stock(MEDOVIK), 0)
        self.assertEqual(sorted(results), ["ok", "отказ"])

    def test_bug002_promo_not_accumulated(self):
        """Промокод введён дважды, скидка остаётся 10 %."""
        cart = new_cart()
        services.set_item(self.conn, cart, MEDOVIK, 2)
        services.apply_promo(self.conn, cart, "СЛАДКО10")
        services.apply_promo(self.conn, cart, "СЛАДКО10")
        self.assertEqual(services.cart_summary(self.conn, cart, CONFIG)["discount"], 290)

    def test_bug003_weight_is_fractional(self):
        """0,5 кг трюфелей по 1290 руб. стоят 645 руб."""
        cart = new_cart()
        services.set_item(self.conn, cart, TRUFFLE, "0.5")
        self.assertEqual(services.cart_summary(self.conn, cart, CONFIG)["subtotal"], 645)

    def test_bug004_lead_time_respected(self):
        """Торт на заказ нельзя получить сегодня: он готовится 2 дня."""
        cart = new_cart()
        services.set_item(self.conn, cart, HOLIDAY, 1)
        with self.assertRaises(ShopError):
            services.create_order(self.conn, self.anna, cart, CONFIG, "pickup", "", TODAY, "cash")
        ready = (date.today() + timedelta(days=2)).isoformat()
        self.assertTrue(services.create_order(self.conn, self.anna, cart, CONFIG, "pickup", "", ready, "cash"))

    def test_bug005_foreign_order_hidden(self):
        """Покупатель не может открыть чужой заказ."""
        order_id = self.order(self.anna, ECLAIR, 1)
        self.assertIsNotNone(services.get_order(self.conn, order_id, self.user(self.anna)))
        self.assertIsNone(services.get_order(self.conn, order_id, self.user(self.ivan)))

    # ---------- остальная логика ----------
    def test_register_checks_data(self):
        for data in [("А", "a@b.ru", "89001112233", "password1"), ("Анна", "почта", "89001112233", "password1"),
                     ("Анна", "a@b.ru", "123", "password1"), ("Анна", "a@b.ru", "89001112233", "123"),
                     ("Анна", "anna@example.com", "89001112233", "password1")]:
            with self.subTest(data=data), self.assertRaises(ShopError):
                services.register(self.conn, *data)

    def test_wrong_password_rejected(self):
        with self.assertRaises(ShopError):
            services.authenticate(self.conn, "anna@example.com", "wrong")

    def test_search_by_ingredient(self):
        names = [p["name"] for p in services.find_products(self.conn, query="имбирь")]
        self.assertEqual(names, ["Пряник имбирный"])

    def test_expired_promo_rejected(self):
        with self.assertRaises(ShopError):
            services.apply_promo(self.conn, new_cart(), "ЛЕТО15")

    def test_free_delivery_threshold(self):
        cart = new_cart()
        services.set_item(self.conn, cart, MEDOVIK, 2)
        self.assertEqual(services.cart_summary(self.conn, cart, CONFIG)["total"], 3200)
        services.set_item(self.conn, cart, MEDOVIK, 3)
        self.assertEqual(services.cart_summary(self.conn, cart, CONFIG)["total"], 4350)

    def test_cancel_returns_stock(self):
        order_id = self.order(self.anna, ECLAIR, 5)
        self.assertEqual(self.stock(ECLAIR), 35)
        services.change_status(self.conn, services.get_order(self.conn, order_id, self.user(self.anna)), "Отменён")
        self.assertEqual(self.stock(ECLAIR), 40)

    def test_status_order(self):
        order = services.get_order(self.conn, self.order(self.anna, ECLAIR, 1), self.user(self.anna))
        with self.assertRaises(ShopError):
            services.change_status(self.conn, order, "Доставлен")

    def test_payment_request(self):
        """Запрос к платёжному шлюзу проверяется на локальной заглушке."""
        received = {}

        class Gateway(BaseHTTPRequestHandler):
            def do_POST(self):
                received.update(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                received["key"] = self.headers["Idempotence-Key"]
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'{"id": "p1", "confirmation": {"confirmation_url": "http://pay/p1"}}')

            def log_message(self, *args):
                pass

        server = HTTPServer(("127.0.0.1", 0), Gateway)
        threading.Thread(target=server.handle_request).start()
        config = {"YOOKASSA_SHOP_ID": "1", "YOOKASSA_SECRET_KEY": "k", "SITE_URL": "http://shop",
                  "YOOKASSA_API_URL": f"http://127.0.0.1:{server.server_port}"}
        self.assertEqual(payments.create_payment(config, {"id": 7, "total": 645}), ("p1", "http://pay/p1"))
        server.server_close()
        self.assertEqual(received["amount"], {"value": "645.00", "currency": "RUB"})
        self.assertTrue(received["key"])


if __name__ == "__main__":
    unittest.main()
