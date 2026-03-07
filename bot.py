"""
SirenaPUSH — Telegram-бот для отправки экстренных Pushover-уведомлений.

Отправляет Emergency (priority=2) уведомления с сиреной выбранным получателям.
Настройки: .env (секреты) + config.json (получатели, whitelist, параметры retry/expire).
"""

import json
import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

import httpx
from dotenv import load_dotenv
import os

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    ContextTypes,
)

# ── Константы ────────────────────────────────────────────────────────────────

PUSHOVER_URL = "https://api.pushover.net/1/messages.json"
EMERGENCY_MESSAGE = "СРОЧНО К ПК!"
EMERGENCY_TITLE = "🚨 СРОЧНО"
EMERGENCY_PRIORITY = 2
EMERGENCY_SOUND = "siren"

LOG_FILE = "bot.log"
LOG_MAX_BYTES = 5 * 1024 * 1024  # 5 МБ
LOG_BACKUP_COUNT = 3
LOG_FORMAT = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"

HTTP_TIMEOUT = 10  # секунд

# Таймауты для polling (секунды)
POLL_CONNECT_TIMEOUT = 30
POLL_READ_TIMEOUT = 30
POLL_POOL_TIMEOUT = 30

# ── Логгинг ──────────────────────────────────────────────────────────────────

logger = logging.getLogger(__name__)


def setup_logging() -> None:
    """Настраивает логгирование: консоль + ротируемый файл."""
    root = logging.getLogger()
    root.setLevel(logging.INFO)

    formatter = logging.Formatter(LOG_FORMAT)

    # Консольный вывод
    console = logging.StreamHandler(sys.stderr)
    console.setFormatter(formatter)
    root.addHandler(console)

    # Ротируемый файл
    file_handler = RotatingFileHandler(
        LOG_FILE,
        maxBytes=LOG_MAX_BYTES,
        backupCount=LOG_BACKUP_COUNT,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)
    root.addHandler(file_handler)


# ── Загрузка конфига ─────────────────────────────────────────────────────────

load_dotenv()

CONFIG_PATH = Path(__file__).parent / "config.json"

with CONFIG_PATH.open(encoding="utf-8") as f:
    CONFIG = json.load(f)

TELEGRAM_TOKEN: str = os.environ.get("TELEGRAM_TOKEN", "")
PUSHOVER_TOKEN: str = os.environ.get("PUSHOVER_TOKEN", "")
RECIPIENTS: list[dict] = CONFIG["recipients"]
WHITELIST: set[int] = set(CONFIG.get("whitelist", []))

# Параметры retry/expire для Emergency-уведомлений (из конфига с дефолтами)
PUSHOVER_RETRY: int = CONFIG.get("retry", 30)
PUSHOVER_EXPIRE: int = CONFIG.get("expire", 10800)

# ── Проверка конфига ─────────────────────────────────────────────────────────

_warnings: list[str] = []

if not TELEGRAM_TOKEN:
    _warnings.append("⚠️  TELEGRAM_TOKEN не задан в .env")

if not PUSHOVER_TOKEN:
    _warnings.append("⚠️  PUSHOVER_TOKEN не задан в .env")

for r in RECIPIENTS:
    if r.get("user_key", "").startswith("REPLACE_ME"):
        _warnings.append(f"⚠️  user_key не заполнен для получателя «{r['name']}»")

if 0 in WHITELIST:
    _warnings.append("⚠️  whitelist содержит 0 — замените на реальные Telegram user_id")

if _warnings:
    for w in _warnings:
        logger.warning(w)


# ── Вспомогательные функции ──────────────────────────────────────────────────


def is_allowed(user_id: int) -> bool:
    """Проверяет, разрешён ли доступ пользователю по его Telegram user_id."""
    return user_id in WHITELIST


def build_keyboard(selected: set[str]) -> InlineKeyboardMarkup:
    """Строит inline-клавиатуру со списком получателей и управляющими кнопками.

    Args:
        selected: множество имён выбранных получателей.

    Returns:
        InlineKeyboardMarkup с кнопками toggle/all/send.
    """
    buttons = []
    for r in RECIPIENTS:
        name = r["name"]
        label = f"✓ {name}" if name in selected else name
        # Пометка для невалидных user_key
        marker = " ⚠️" if r.get("user_key", "").startswith("REPLACE_ME") else ""
        buttons.append(
            [InlineKeyboardButton(f"{label}{marker}", callback_data=f"toggle:{name}")]
        )

    all_selected = len(selected) == len(RECIPIENTS) and len(RECIPIENTS) > 0
    all_label = "✓ Все" if all_selected else "Все"
    buttons.append([InlineKeyboardButton(all_label, callback_data="all")])
    buttons.append([InlineKeyboardButton("Отправить ✉️", callback_data="send")])

    return InlineKeyboardMarkup(buttons)


async def send_pushover(
    client: httpx.AsyncClient,
    user_key: str,
    message: str,
    title: str = EMERGENCY_TITLE,
) -> tuple[bool, str]:
    """Отправляет одно Pushover Emergency-уведомление.

    Args:
        client: переиспользуемый httpx-клиент.
        user_key: Pushover user key получателя.
        message: текст уведомления.
        title: заголовок уведомления.

    Returns:
        Кортеж (успех, описание результата).
    """
    payload = {
        "token": PUSHOVER_TOKEN,
        "user": user_key,
        "message": message,
        "title": title,
        "sound": EMERGENCY_SOUND,
        "priority": EMERGENCY_PRIORITY,
        "retry": PUSHOVER_RETRY,
        "expire": PUSHOVER_EXPIRE,
    }
    try:
        resp = await client.post(PUSHOVER_URL, data=payload)
        if resp.status_code == 200:
            data = resp.json()
            if data.get("status") == 1:
                return True, "OK"
            return False, f"API error: {data}"
        return False, f"HTTP {resp.status_code}: {resp.text}"
    except Exception as exc:
        return False, str(exc)


async def send_to_selected_recipients(
    selected: set[str],
    client: httpx.AsyncClient,
) -> str:
    """Отправляет экстренное уведомление всем выбранным получателям.

    Args:
        selected: множество имён выбранных получателей.
        client: переиспользуемый httpx-клиент.

    Returns:
        Текст с результатами отправки для каждого получателя.
    """
    recipients_map = {r["name"]: r for r in RECIPIENTS}
    lines = ["📬 Результат отправки:"]

    for name in sorted(selected):
        r = recipients_map.get(name)
        if r is None:
            lines.append(f"• {name} — ❌ получатель не найден в конфиге")
            continue

        user_key = r.get("user_key", "")
        if user_key.startswith("REPLACE_ME"):
            lines.append(f"• {name} — ⚠️ user_key не заполнен, пропущено")
            continue

        if not PUSHOVER_TOKEN:
            lines.append(f"• {name} — ⚠️ PUSHOVER_TOKEN не задан, пропущено")
            continue

        ok, detail = await send_pushover(
            client=client,
            user_key=user_key,
            message=EMERGENCY_MESSAGE,
            title=EMERGENCY_TITLE,
        )
        if ok:
            lines.append(f"• {name} — ✅ доставлено")
        else:
            lines.append(f"• {name} — ❌ ошибка: {detail}")
        logger.info("Pushover → %s: ok=%s detail=%s", name, ok, detail)

    return "\n".join(lines)


# ── Handlers ─────────────────────────────────────────────────────────────────


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Обработчик команды /start — приветственное сообщение.

    Объясняет пользователю назначение бота и как им пользоваться.
    """
    text = (
        "🚨 <b>SirenaPUSH</b> — бот экстренного оповещения.\n\n"
        "Отправляет <b>Emergency</b>-уведомления через Pushover "
        "с максимальным приоритетом и звуком сирены.\n\n"
        "<b>Как использовать:</b>\n"
        "1. Отправьте /push или /notify\n"
        "2. Выберите получателей из списка\n"
        "3. Нажмите «Отправить ✉️»\n\n"
        "Уведомление будет повторяться каждые 30 сек до подтверждения получателем.\n\n"
        "Доступные команды: /help"
    )
    await update.message.reply_text(text, parse_mode="HTML")


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Обработчик команды /help — список доступных команд."""
    text = (
        "📋 <b>Доступные команды:</b>\n\n"
        "/push — выбрать получателей и отправить уведомление\n"
        "/notify — то же, что /push\n"
        "/start — информация о боте\n"
        "/help — список команд"
    )
    await update.message.reply_text(text, parse_mode="HTML")


async def cmd_push(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Обработчик /push и /notify — показывает клавиатуру выбора получателей."""
    user_id = update.effective_user.id

    if not is_allowed(user_id):
        await update.message.reply_text("⛔ У вас нет доступа к этому боту.")
        return

    if not RECIPIENTS:
        await update.message.reply_text("❌ В config.json не задан ни один получатель.")
        return

    context.user_data["selected"] = set()

    kb = build_keyboard(context.user_data["selected"])
    await update.message.reply_text(
        "Выберите получателей и нажмите «Отправить ✉️»:",
        reply_markup=kb,
    )


async def callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Обрабатывает нажатия inline-кнопок: toggle, all, send."""
    query = update.callback_query
    user_id = query.from_user.id

    if not is_allowed(user_id):
        await query.answer("⛔ Нет доступа.")
        return

    await query.answer()

    data = query.data
    selected: set[str] = context.user_data.get("selected", set())

    if data.startswith("toggle:"):
        name = data[len("toggle:"):]
        if name in selected:
            selected.discard(name)
        else:
            selected.add(name)
        context.user_data["selected"] = selected
        kb = build_keyboard(selected)
        await query.edit_message_reply_markup(reply_markup=kb)

    elif data == "all":
        all_names = {r["name"] for r in RECIPIENTS}
        if selected == all_names:
            context.user_data["selected"] = set()
        else:
            context.user_data["selected"] = all_names
        kb = build_keyboard(context.user_data["selected"])
        await query.edit_message_reply_markup(reply_markup=kb)

    elif data == "send":
        selected = context.user_data.get("selected", set())
        if not selected:
            await query.answer("Выберите хотя бы одного получателя.", show_alert=True)
            return

        await query.answer("🚨 Отправляю...", show_alert=False)

        # Используем общий httpx-клиент из bot_data
        client: httpx.AsyncClient = context.bot_data["http_client"]
        result_text = await send_to_selected_recipients(selected, client)
        await query.message.reply_text(result_text)


# ── Жизненный цикл приложения ───────────────────────────────────────────────


async def post_init(application: Application) -> None:
    """Инициализация при старте: создание httpx-клиента."""
    application.bot_data["http_client"] = httpx.AsyncClient(timeout=HTTP_TIMEOUT)
    logger.info("HTTP-клиент создан")


async def post_shutdown(application: Application) -> None:
    """Очистка при завершении: закрытие httpx-клиента."""
    client: httpx.AsyncClient = application.bot_data.get("http_client")
    if client:
        await client.aclose()
        logger.info("HTTP-клиент закрыт")


# ── Точка входа ──────────────────────────────────────────────────────────────


def main() -> None:
    """Запускает Telegram-бота с polling и graceful shutdown."""
    setup_logging()

    if _warnings:
        print("\n".join(_warnings))
        print("Исправьте конфигурацию перед запуском.\n")

    if not TELEGRAM_TOKEN:
        logger.error("TELEGRAM_TOKEN не задан в .env — бот не может запуститься.")
        sys.exit(1)

    app = (
        Application.builder()
        .token(TELEGRAM_TOKEN)
        .post_init(post_init)
        .post_shutdown(post_shutdown)
        .build()
    )

    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("help", cmd_help))
    app.add_handler(CommandHandler(["push", "notify"], cmd_push))
    app.add_handler(CallbackQueryHandler(callback_handler))

    logger.info("Бот запущен. Ожидаю сообщений...")
    app.run_polling(
        drop_pending_updates=True,
        connect_timeout=POLL_CONNECT_TIMEOUT,
        read_timeout=POLL_READ_TIMEOUT,
        pool_timeout=POLL_POOL_TIMEOUT,
    )


if __name__ == "__main__":
    main()
