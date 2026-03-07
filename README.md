# SirenaPUSH

Telegram-бот для отправки экстренных Pushover-уведомлений выбранным получателям.

## Быстрый старт

### 1. Установка зависимостей

```bash
pip install -r requirements.txt
```

### 2. Настройка .env

Скопируйте `.env.example` в `.env` и заполните секреты:

```bash
cp .env.example .env
```

| Переменная | Что вставить |
|---|---|
| `TELEGRAM_TOKEN` | Токен бота от [@BotFather](https://t.me/BotFather) |
| `PUSHOVER_TOKEN` | App Token из [pushover.net/apps](https://pushover.net/apps) |

### 3. Настройка config.json

Скопируйте `config.example.json` в `config.json` и заполните:

```bash
cp config.example.json config.json
```

| Поле | Что вставить |
|---|---|
| `recipients[].user_key` | User Key каждого получателя — находится на [pushover.net](https://pushover.net) в личном кабинете |
| `whitelist` | Список Telegram user_id, которым разрешён доступ к боту. Узнать свой id: [@userinfobot](https://t.me/userinfobot) |
| `retry` | Интервал повтора уведомления в секундах (по умолчанию 30) |
| `expire` | Время жизни уведомления в секундах (по умолчанию 10800 = 3 часа) |

#### Пример config.json

```json
{
  "recipients": [
    { "name": "Жена",  "user_key": "uXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX" },
    { "name": "Сын",   "user_key": "uYYYYYYYYYYYYYYYYYYYYYYYYYYYYYY" }
  ],
  "whitelist": [123456789],
  "retry": 30,
  "expire": 10800
}
```

### 4. Запуск

```bash
python bot.py
```

Или с автоперезапуском:

```bash
chmod +x start.sh
./start.sh
```

---

## Использование

1. Отправьте `/start` — информация о боте
2. Отправьте `/push` или `/notify` — выбор получателей
3. Нажимайте имена получателей — выбранные отмечаются `✓`
4. Кнопка **«Все»** — выбрать/снять всех сразу
5. Нажмите **«Отправить ✉️»** — бот разошлёт экстренное уведомление
6. `/help` — список доступных команд

---

## Предупреждения при запуске

Если в конфигурации остались незаполненные поля, бот выведет предупреждения при старте и пропустит таких получателей при отправке.

---

## Структура проекта

```
SirenaPUSH/
├── bot.py              # основной код бота
├── config.json         # конфигурация (получатели, whitelist)
├── config.example.json # пример конфигурации
├── .env                # секреты (токены)
├── .env.example        # пример .env
├── start.sh            # скрипт запуска с автоперезапуском
├── requirements.txt    # зависимости
└── README.md           # документация
```

---

## Зависимости

- [python-telegram-bot](https://github.com/python-telegram-bot/python-telegram-bot) >= 20.0 (async API)
- [httpx](https://github.com/encode/httpx) — HTTP-клиент для Pushover API
- [python-dotenv](https://github.com/theskumar/python-dotenv) — загрузка переменных из .env
