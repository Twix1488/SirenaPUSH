#!/usr/bin/env bash
# start.sh — запуск бота с автоперезапуском при падении.
# Ctrl+C останавливает цикл.

set -euo pipefail

# Активация venv, если существует
if [ -d "venv" ]; then
    echo "[start.sh] Активирую venv..."
    source venv/bin/activate
elif [ -d ".venv" ]; then
    echo "[start.sh] Активирую .venv..."
    source .venv/bin/activate
fi

RESTART_DELAY=3

# Перехват Ctrl+C для чистого выхода
trap 'echo "[start.sh] Остановлен по Ctrl+C"; exit 0' INT

while true; do
    echo "[start.sh] Запускаю bot.py..."
    python bot.py && break  # Если бот завершился штатно (код 0), выходим

    TIMESTAMP=$(date "+%Y-%m-%d %H:%M:%S")
    echo "[start.sh] [$TIMESTAMP] Бот упал с кодом $?. Перезапуск через ${RESTART_DELAY} сек..."
    sleep "$RESTART_DELAY"
done
