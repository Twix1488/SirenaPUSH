"""
Telegram-бот для отправки Pushover-уведомлений выбранным получателям.
Требует python-telegram-bot >= 20.0 (async).
"""

import json
import logging
import httpx
from pathlib import Path

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

# ── Логгинг ──────────────────────────────────────────────────────────────────

logging.basicConfig(
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

# ── Загрузка конфига ─────────────────────────────────────────────────────────

CONFIG_PATH = Path(__file__).parent / "config.json"

with CONFIG_PATH.open(encoding="utf-8") as f:
    CONFIG = json.load(f)

TELEGRAM_TOKEN: str = CONFIG["telegram_token"]
PUSHOVER_TOKEN: str = CONFIG["pushover_token"]
RECIPIENTS: list[dict] = CONFIG["recipients"]  # [{name, user_key}, ...]
WHITELIST: set[int] = set(CONFIG.get("whitelist", []))

PUSHOVER_URL = "https://api.pushover.net/1/messages.json"

# ── Проверка конфига ─────────────────────────────────────────────────────────

_warnings: list[str] = []

if PUSHOVER_TOKEN.startswith("REPLACE_ME"):
    _warnings.append("⚠️  pushover_token не заполнен в config.json")

for r in RECIPIENTS:
    if r.get("user_key", "").startswith("REPLACE_ME"):
        _warnings.append(f"⚠️  user_key не заполнен для получателя «{r['name']}»")

if 0 in WHITELIST:
    _warnings.append("⚠️  whitelist содержит 0 — замените на реальные Telegram user_id")

if _warnings:
    for w in _warnings:
        logger.warning(w)

# ── Состояние сессии пользователя ────────────────────────────────────────────
# context.user_data:
#   "selected"   : set[str]  — имена выбранных получателей
#   "waiting_msg": bool      — ожидаем текст сообщения от пользователя

# ── Вспомогательные функции ──────────────────────────────────────────────────


def is_allowed(user_id: int) -> bool:
    """Проверяет, есть ли пользователь в whitelist."""
    return user_id in WHITELIST


def build_keyboard(selected: set[str]) -> InlineKeyboardMarkup:
    """Строит inline-клавиатуру с получателями и управляющими кнопками."""
    buttons = []
    for r in RECIPIENTS:
        name = r["name"]
        label = f"✓ {name}" if name in selected else name
        # user_key может быть невалиден — пометим кнопку
        marker = " ⚠️" if r.get("user_key", "").startswith("REPLACE_ME") else ""
        buttons.append(
            [InlineKeyboardButton(f"{label}{marker}", callback_data=f"toggle:{name}")]
        )

    all_selected = len(selected) == len(RECIPIENTS) and len(RECIPIENTS) > 0
    all_label = "✓ Все" if all_selected else "Все"
    buttons.append([InlineKeyboardButton(all_label, callback_data="all")])
    buttons.append([InlineKeyboardButton("Отправить ✉️", callback_data="send")])

    return InlineKeyboardMarkup(buttons)


async def send_pushover(token: str, user_key: str, message: str, title: str = "Telegram Bot", sound: str = "siren") -> tuple[bool, str]:
    """Отправляет одно Pushover-уведомление. Возвращает (успех, детали)."""
    payload = {
        "token": token,
        "user": user_key,
        "message": message,
        "title": title,
        "sound": sound,
        "priority": 2,      # Emergency — повторяет до подтверждения
        "retry": 30,        # повтор каждые 30 сек
        "expire": 10800,    # продолжать 3 часа
    }
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.post(PUSHOVER_URL, data=payload)
        if resp.status_code == 200:
            data = resp.json()
            if data.get("status") == 1:
                return True, "OK"
            return False, f"API error: {data}"
        return False, f"HTTP {resp.status_code}: {resp.text}"
    except Exception as exc:
        return False, str(exc)


# ── Handlers ─────────────────────────────────────────────────────────────────


async def cmd_push(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/push или /notify — показываем клавиатуру выбора получателей."""
    user_id = update.effective_user.id

    if not is_allowed(user_id):
        await update.message.reply_text("⛔ У вас нет доступа к этому боту.")
        return

    if not RECIPIENTS:
        await update.message.reply_text("❌ В config.json не задан ни один получатель.")
        return

    context.user_data["selected"] = set()
    context.user_data["waiting_msg"] = False

    kb = build_keyboard(context.user_data["selected"])
    await update.message.reply_text(
        "Выберите получателей и нажмите «Отправить ✉️»:",
        reply_markup=kb,
    )


async def callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Обрабатывает нажатия кнопок inline-клавиатуры."""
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
            # снять все
            context.user_data["selected"] = set()
        else:
            # выбрать все
            context.user_data["selected"] = all_names
        kb = build_keyboard(context.user_data["selected"])
        await query.edit_message_reply_markup(reply_markup=kb)

    elif data == "send":
        selected = context.user_data.get("selected", set())
        if not selected:
            await query.answer("Выберите хотя бы одного получателя.", show_alert=True)
            return

        await query.answer("🚨 Отправляю...", show_alert=False)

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

            if PUSHOVER_TOKEN.startswith("REPLACE_ME"):
                lines.append(f"• {name} — ⚠️ pushover_token не заполнен, пропущено")
                continue

            ok, detail = await send_pushover(
                token=PUSHOVER_TOKEN,
                user_key=user_key,
                message="СРОЧНО К ПК!",
                title="🚨 СРОЧНО",
                sound="siren",
            )
            if ok:
                lines.append(f"• {name} — ✅ доставлено")
            else:
                lines.append(f"• {name} — ❌ ошибка: {detail}")
            logger.info("Pushover → %s: ok=%s detail=%s", name, ok, detail)

        await query.message.reply_text("\n".join(lines))


async def message_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Получает текст сообщения и рассылает Pushover-уведомления."""
    user_id = update.effective_user.id

    if not is_allowed(user_id):
        return

    if not context.user_data.get("waiting_msg"):
        return

    context.user_data["waiting_msg"] = False
    text = update.message.text.strip()

    if not text:
        await update.message.reply_text("❌ Пустое сообщение. Начните заново с /push.")
        return

    selected: set[str] = context.user_data.get("selected", set())
    if not selected:
        await update.message.reply_text("❌ Нет выбранных получателей. Начните заново с /push.")
        return

    recipients_map = {r["name"]: r for r in RECIPIENTS}
    lines = ["📬 Результат отправки:"]

    for name in sorted(selected):
        r = recipients_map.get(name)
        if r is None:
            lines.append(f"• {name} — ❌ получатель не найден в конфиге")
            continue

        user_key = r.get("user_key", "")
        if user_key.startswith("REPLACE_ME"):
            lines.append(f"• {name} — ⚠️ user_key не заполнен в config.json, пропущено")
            continue

        if PUSHOVER_TOKEN.startswith("REPLACE_ME"):
            lines.append(f"• {name} — ⚠️ pushover_token не заполнен в config.json, пропущено")
            continue

        ok, detail = await send_pushover(
            token=PUSHOVER_TOKEN,
            user_key=user_key,
            message=text,
            title="Telegram Bot",
        )
        if ok:
            lines.append(f"• {name} — ✅ доставлено")
        else:
            lines.append(f"• {name} — ❌ ошибка: {detail}")
        logger.info("Pushover → %s: ok=%s detail=%s", name, ok, detail)

    await update.message.reply_text("\n".join(lines))

    # Сброс состояния
    context.user_data.clear()


# ── Точка входа ──────────────────────────────────────────────────────────────


def main() -> None:
    if _warnings:
        print("\n".join(_warnings))
        print("Исправьте config.json перед запуском (или бот будет пропускать неполных получателей).\n")

    app = Application.builder().token(TELEGRAM_TOKEN).build()

    app.add_handler(CommandHandler(["push", "notify"], cmd_push))
    app.add_handler(CallbackQueryHandler(callback_handler))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, message_handler))

    logger.info("Бот запущен. Ожидаю сообщений...")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
