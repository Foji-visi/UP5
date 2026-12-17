CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT NOT NULL,
    email         TEXT NOT NULL UNIQUE,
    phone         TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    role          TEXT NOT NULL DEFAULT 'customer' CHECK (role IN ('customer', 'manager'))
);

CREATE TABLE IF NOT EXISTS categories (
    id   INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS products (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    category_id INTEGER NOT NULL REFERENCES categories(id),
    name        TEXT NOT NULL UNIQUE,
    description TEXT NOT NULL,
    composition TEXT NOT NULL,
    price       INTEGER NOT NULL CHECK (price > 0),
    unit        TEXT NOT NULL CHECK (unit IN ('шт', 'кг')),
    stock       REAL NOT NULL DEFAULT 0,
    lead_days   INTEGER NOT NULL DEFAULT 0,
    image       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS promo_codes (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    code        TEXT NOT NULL UNIQUE,
    percent     INTEGER NOT NULL CHECK (percent BETWEEN 1 AND 50),
    valid_until TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS orders (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id         INTEGER NOT NULL REFERENCES users(id),
    promo_id        INTEGER REFERENCES promo_codes(id),
    created_at      TEXT NOT NULL,
    delivery_date   TEXT NOT NULL,
    delivery_method TEXT NOT NULL CHECK (delivery_method IN ('courier', 'pickup')),
    address         TEXT NOT NULL DEFAULT '',
    payment_method  TEXT NOT NULL CHECK (payment_method IN ('cash', 'online')),
    payment_id      TEXT,
    is_paid         INTEGER NOT NULL DEFAULT 0,
    status          TEXT NOT NULL DEFAULT 'Новый',
    subtotal        INTEGER NOT NULL,
    discount        INTEGER NOT NULL DEFAULT 0,
    delivery_cost   INTEGER NOT NULL DEFAULT 0,
    total           INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS order_items (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id   INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    product_id INTEGER NOT NULL REFERENCES products(id),
    quantity   REAL NOT NULL CHECK (quantity > 0),
    price      INTEGER NOT NULL
);
