# Pushover Telegram Bot

Telegram-бот для отправки Pushover-уведомлений выбранным получателям.

## Быстрый старт

### 1. Установка зависимостей

```bash
pip install -r requirements.txt
```

### 2. Настройка config.json

Откройте `config.json` и заполните все поля, помеченные `REPLACE_ME_*`:

| Поле | Что вставить |
|---|---|
| `pushover_token` | App Token из [pushover.net/apps](https://pushover.net/apps) — создайте приложение, скопируйте API Token |
| `recipients[].user_key` | User Key каждого получателя — находится на [pushover.net](https://pushover.net) в личном кабинете (вверху страницы) |
| `whitelist` | Список Telegram user_id, которым разрешён доступ к боту. Узнать свой id: [@userinfobot](https://t.me/userinfobot) |

> **Telegram token** уже вставлен (`8526989089:AAE3_...`).

#### Пример заполненного config.json

```json
{
  "telegram_token": "8526989089:AAE3_manKVunBLbi5POq1HTHJhY_a5PEJ3k",
  "pushover_token": "azGDURe...",
  "recipients": [
    { "name": "Жена",  "user_key": "uXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX" },
    { "name": "Сын",   "user_key": "uYYYYYYYYYYYYYYYYYYYYYYYYYYYYYY" }
  ],
  "whitelist": [123456789]
}
```

### 3. Запуск

```bash
python bot.py
```

---

## Использование

1. Отправьте `/push` или `/notify`
2. Нажимайте имена получателей — выбранные отмечаются `✓`
3. Кнопка **«Все»** — выбрать/снять всех сразу
4. Нажмите **«Отправить ✉️»**
5. Введите текст сообщения
6. Бот разошлёт уведомления и покажет результат для каждого получателя

---

## Предупреждения при запуске

Если в `config.json` остались незаполненные поля (`REPLACE_ME_*`), бот выведет предупреждения при старте и пропустит таких получателей при отправке. Бот продолжит работать — валидные получатели будут уведомлены.

---

## Структура проекта

```
pushover-tg-bot/
├── bot.py           # основной код бота
├── config.json      # конфигурация
├── requirements.txt # зависимости
└── README.md        # документация
```

---

## Зависимости

- [python-telegram-bot](https://github.com/python-telegram-bot/python-telegram-bot) ≥ 20.0 (async API)
- [httpx](https://github.com/encode/httpx) — HTTP-клиент для Pushover API
