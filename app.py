"""Веб-интерфейс магазина кондитерских товаров (Flask)."""
import functools
import logging
import secrets
from datetime import date

from flask import (Flask, abort, current_app, flash, g, redirect, render_template, request, session, url_for)

import db
import payments
import services
from config import Config
from services import ShopError

log = logging.getLogger("shop")


def create_app(**overrides) -> Flask:
    app = Flask(__name__)
    app.config.from_object(Config)
    app.config.update(overrides)
    if not app.config["SECRET_KEY"]:
        raise RuntimeError("Не задан SECRET_KEY: скопируйте .env.example в .env и заполните его")
    connection = db.connect(app.config["DATABASE"])
    db.init_db(connection)
    connection.close()
    register_routes(app)
    return app


def get_db():
    if "db" not in g:
        g.db = db.connect(current_app.config["DATABASE"])
    return g.db


def get_cart():
    cart = session.setdefault("cart", {"items": {}, "promo": None})
    session.modified = True
    return cart


def login_required(role=None):
    def decorator(view):
        @functools.wraps(view)
        def wrapper(*args, **kwargs):
            if g.user is None:
                flash("Войдите в личный кабинет, чтобы продолжить", "info")
                return redirect(url_for("login", next=request.path))
            if role and g.user["role"] != role:
                abort(403)
            return view(*args, **kwargs)
        return wrapper
    return decorator


def register_routes(app):
    app.jinja_env.filters["qty"] = services.fmt_quantity
    app.jinja_env.filters["money"] = lambda v: f"{v:,}".replace(",", "\u00a0") + "\u00a0₽"
    app.jinja_env.filters["rudate"] = lambda v: date.fromisoformat(str(v)[:10]).strftime("%d.%m.%Y")

    @app.before_request
    def prepare():
        g.user = None
        if "user_id" in session:
            g.user = get_db().execute("SELECT * FROM users WHERE id = ?", (session["user_id"],)).fetchone()
        session.setdefault("csrf", secrets.token_hex(16))
        if request.method == "POST" and not secrets.compare_digest(
                request.form.get("csrf", ""), session["csrf"]):
            abort(400)

    @app.teardown_appcontext
    def close_db(_error):
        connection = g.pop("db", None)
        if connection is not None:
            connection.close()

    @app.context_processor
    def common():
        return {"cart_count": len(session.get("cart", {}).get("items", {})), "csrf": session.get("csrf")}

    @app.errorhandler(ShopError)
    def show_error(error):
        log.warning("%s %s: %s", request.method, request.path, error)
        flash(str(error), "error")
        return redirect(request.form.get("back") or request.path)

    @app.errorhandler(403)
    @app.errorhandler(404)
    def not_found(error):
        return render_template("error.html", code=error.code), error.code

    # ---------- каталог ----------
    @app.get("/")
    def catalog():
        category = request.args.get("category", type=int)
        query = request.args.get("q", "")
        return render_template("catalog.html", products=services.find_products(get_db(), category, query),
                               categories=get_db().execute("SELECT * FROM categories").fetchall(),
                               category=category, query=query)

    @app.get("/products/<int:product_id>")
    def product(product_id):
        return render_template("product.html", p=services.get_product(get_db(), product_id) or abort(404))

    # ---------- корзина ----------
    @app.get("/cart")
    def cart():
        return render_template("cart.html", s=services.cart_summary(get_db(), get_cart(), app.config))

    @app.post("/cart/add/<int:product_id>")
    def cart_add(product_id):
        services.set_item(get_db(), get_cart(), product_id, request.form.get("quantity", "1"), add=True)
        flash(f"Товар «{services.get_product(get_db(), product_id)['name']}» добавлен в корзину", "ok")
        return redirect(request.form.get("back") or url_for("catalog"))

    @app.post("/cart/update/<int:product_id>")
    def cart_update(product_id):
        if request.form.get("action") == "remove":
            get_cart()["items"].pop(str(product_id), None)
        else:
            services.set_item(get_db(), get_cart(), product_id, request.form.get("quantity", "1"))
        return redirect(url_for("cart"))

    @app.post("/cart/promo")
    def cart_promo():
        services.apply_promo(get_db(), get_cart(), request.form.get("code", ""))
        flash("Промокод применён", "ok")
        return redirect(url_for("cart"))

    # ---------- заказ ----------
    @app.route("/checkout", methods=["GET", "POST"])
    @login_required()
    def checkout():
        if request.method == "POST":
            form = request.form
            order_id = services.create_order(
                get_db(), g.user["id"], get_cart(), app.config, form.get("method", ""), form.get("address", ""),
                form.get("delivery_date", ""), form.get("payment", ""))
            session["cart"] = {"items": {}, "promo": None}
            log.info("Заказ %s оформлен, покупатель %s", order_id, g.user["id"])
            if form["payment"] == "online":
                return redirect(url_for("pay", order_id=order_id))
            flash(f"Заказ № {order_id} оформлен", "ok")
            return redirect(url_for("order", order_id=order_id))
        summary = services.cart_summary(get_db(), get_cart(), app.config)
        if not summary["lines"]:
            return redirect(url_for("cart"))
        pickup = services.cart_summary(get_db(), get_cart(), app.config, "pickup")
        return render_template("checkout.html", s=summary, pickup=pickup)

    @app.route("/orders/<int:order_id>/pay", methods=["GET", "POST"])
    @login_required()
    def pay(order_id):
        order = services.get_order(get_db(), order_id, g.user) or abort(404)
        if order["is_paid"] or order["status"] == "Отменён" or order["payment_method"] != "online":
            return redirect(url_for("order", order_id=order_id))
        if app.config["PAYMENT_MODE"] == "yookassa":
            payment_id, pay_url = payments.create_payment(app.config, order)
            get_db().execute("UPDATE orders SET payment_id = ? WHERE id = ?", (payment_id, order_id))
            return redirect(pay_url)
        if request.method == "POST":
            get_db().execute("UPDATE orders SET is_paid = 1 WHERE id = ?", (order_id,))
            flash(f"Заказ № {order_id} оплачен (учебный режим)", "ok")
            return redirect(url_for("order", order_id=order_id))
        return render_template("pay.html", o=order)

    @app.get("/orders")
    @login_required()
    def orders():
        rows = get_db().execute("SELECT * FROM orders WHERE user_id = ? ORDER BY id DESC", (g.user["id"],)).fetchall()
        return render_template("orders.html", orders=rows)

    @app.get("/orders/<int:order_id>")
    @login_required()
    def order(order_id):
        row = services.get_order(get_db(), order_id, g.user) or abort(404)
        if row["payment_id"] and not row["is_paid"] and payments.is_paid(app.config, row["payment_id"]):
            get_db().execute("UPDATE orders SET is_paid = 1 WHERE id = ?", (order_id,))
            row = services.get_order(get_db(), order_id, g.user)
        return render_template("order.html", o=row, items=services.order_items(get_db(), order_id),
                               steps=services.STATUSES[:4])

    @app.post("/orders/<int:order_id>/cancel")
    @login_required()
    def order_cancel(order_id):
        row = services.get_order(get_db(), order_id, g.user) or abort(404)
        if row["status"] != "Новый":
            raise ShopError("Заказ уже готовится. Для отмены позвоните в магазин")
        services.change_status(get_db(), row, "Отменён")
        flash(f"Заказ № {order_id} отменён", "ok")
        return redirect(url_for("order", order_id=order_id))

    # ---------- вход и регистрация ----------
    @app.route("/register", methods=["GET", "POST"])
    def register():
        if request.method == "POST":
            f = request.form
            try:
                session["user_id"] = services.register(get_db(), f["name"], f["email"], f["phone"], f["password"])
            except ShopError as error:
                flash(str(error), "error")
                return render_template("register.html", form=f)
            flash("Регистрация завершена. Добро пожаловать!", "ok")
            return redirect(url_for("catalog"))
        return render_template("register.html", form={})

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            user = services.authenticate(get_db(), request.form["email"], request.form["password"])
            session["user_id"] = user["id"]
            if user["role"] == "manager":
                return redirect(url_for("manage"))
            target = request.args.get("next", "")
            return redirect(target if target.startswith("/") and target[1:2] not in ("/", "\\")
                            else url_for("catalog"))
        return render_template("login.html")

    @app.post("/logout")
    def logout():
        session.clear()
        return redirect(url_for("catalog"))

    # ---------- рабочее место менеджера ----------
    @app.get("/manage")
    @login_required("manager")
    def manage():
        rows = get_db().execute("SELECT o.*, u.name AS customer, u.phone FROM orders o "
                                "JOIN users u ON u.id = o.user_id ORDER BY o.id DESC").fetchall()
        return render_template("manage.html", orders=rows, next_statuses=services.NEXT_STATUSES,
                               products=services.find_products(get_db()))

    @app.post("/manage/orders/<int:order_id>")
    @login_required("manager")
    def manage_order(order_id):
        row = services.get_order(get_db(), order_id, g.user) or abort(404)
        services.change_status(get_db(), row, request.form.get("status", ""))
        flash(f"Заказ № {order_id}: статус «{request.form['status']}»", "ok")
        return redirect(url_for("manage"))


if __name__ == "__main__":
    from waitress import serve

    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    print(f"Магазин запущен: http://{Config.HOST}:{Config.PORT}")
    serve(create_app(), host=Config.HOST, port=Config.PORT)
