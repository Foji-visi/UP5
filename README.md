# Магазин кондитерских товаров «Сладкая лавка»

Учебный проект (УП.05, вариант 2): Python, Flask, SQLite.

## Запуск в Windows

```
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
python -c "import secrets; print(secrets.token_hex(32))"
```

Вставьте полученную строку в `SECRET_KEY` в файле `.env`, затем выполните:

```
python db.py create-manager manager@example.com
python app.py
```

Сайт откроется по адресу http://127.0.0.1:8000. Действующий промокод: `СЛАДКО10`.

Тесты: `python -m unittest -v test_shop`

Шрифт `static/fonts/shop.ttf` - Montserrat, лицензия SIL Open Font License 1.1.
