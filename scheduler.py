# scheduler.py — Планировщик ежедневных задач

import asyncio
import schedule
import time
import threading
from datetime import datetime
from config import DAILY_IDEAS_TIME, DAILY_IDEAS_COUNT

# Будет установлен из bot.py
_bot_app = None
_admin_chat_id = None


def set_bot(app, admin_chat_id: int):
    """Устанавливает экземпляр бота для отправки уведомлений."""
    global _bot_app, _admin_chat_id
    _bot_app = app
    _admin_chat_id = admin_chat_id


async def _send_daily_ideas():
    """Генерирует и отправляет ежедневные идеи для постов."""
    if not _bot_app or not _admin_chat_id:
        print("⚠️ Бот не настроен для планировщика")
        return

    print(f"⏰ [{datetime.now().strftime('%H:%M')}] Запускаю ежедневную генерацию идей...")

    try:
        from llm_client import generate_post_ideas
        from database import add_post, log_ideas, STATUS_IDEA

        ideas = generate_post_ideas(count=DAILY_IDEAS_COUNT)
        log_ideas(ideas)

        # Сохраняем идеи в БД
        saved_ids = []
        for idea in ideas:
            post_id = add_post(
                title=idea.get("title", "Без названия"),
                topic=idea.get("topic", ""),
                text="",
                status=STATUS_IDEA,
                source="bot",
                notes=idea.get("description", "")
            )
            saved_ids.append((post_id, idea))

        # Отправляем в Telegram
        text = f"☀️ *Доброе утро! Вот {len(ideas)} идеи для постов на сегодня:*\n\n"
        for i, (post_id, idea) in enumerate(saved_ids, 1):
            text += f"*{i}. {idea.get('title', '—')}* (#{post_id})\n"
            text += f"   📁 {idea.get('topic', '—')}\n"
            text += f"   _{idea.get('description', '—')}_\n\n"

        text += "Используй /post\\_draft [id] чтобы написать текст для любой идеи,\nили /ideas чтобы увидеть все идеи."

        await _bot_app.bot.send_message(
            chat_id=_admin_chat_id,
            text=text,
            parse_mode="Markdown"
        )

    except Exception as e:
        print(f"❌ Ошибка генерации ежедневных идей: {e}")
        try:
            await _bot_app.bot.send_message(
                chat_id=_admin_chat_id,
                text=f"❌ Не удалось сгенерировать ежедневные идеи: {e}"
            )
        except Exception:
            pass


def _run_async_task(coro):
    """Запускает async-задачу из синхронного контекста планировщика."""
    try:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        loop.run_until_complete(coro)
        loop.close()
    except Exception as e:
        print(f"❌ Ошибка в планировщике: {e}")


def start_scheduler():
    """Запускает планировщик в отдельном потоке."""
    schedule.every().day.at(DAILY_IDEAS_TIME).do(
        lambda: _run_async_task(_send_daily_ideas())
    )

    print(f"⏰ Планировщик запущен. Идеи будут генерироваться в {DAILY_IDEAS_TIME} ежедневно.")

    def run_loop():
        while True:
            schedule.run_pending()
            time.sleep(30)

    thread = threading.Thread(target=run_loop, daemon=True)
    thread.start()
    return thread
