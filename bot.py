# bot.py — Основной файл Telegram-бота

import os
import logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, MessageHandler, CallbackQueryHandler,
    ContextTypes, filters, ConversationHandler
)
from config import TELEGRAM_TOKEN

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# ===== СОСТОЯНИЯ ДИАЛОГОВ =====
(
    WAITING_POST_TEXT,       # Ожидание текста поста от пользователя
    WAITING_IMPROVE_TEXT,    # Ожидание текста для улучшения
    WAITING_IMPROVE_HINT,    # Ожидание указаний по улучшению
    WAITING_CUSTOM_IDEA,     # Ожидание идеи от пользователя
    WAITING_IMAGE_CHOICE,    # Ожидание выбора способа получения картинки
    WAITING_MANUAL_POST,     # Ожидание полного поста для публикации
) = range(6)

# Хранилище временных данных диалогов
user_sessions = {}

# ID администратора (будет установлен при первом /start)
ADMIN_CHAT_ID = None


def is_admin(update: Update) -> bool:
    """Проверяет, является ли пользователь администратором."""
    global ADMIN_CHAT_ID
    user_id = update.effective_user.id
    if ADMIN_CHAT_ID is None:
        return True  # Первый пользователь становится администратором
    return user_id == ADMIN_CHAT_ID


# ===== ГЛАВНОЕ МЕНЮ =====

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    global ADMIN_CHAT_ID
    user = update.effective_user

    if ADMIN_CHAT_ID is None:
        ADMIN_CHAT_ID = update.effective_chat.id
        # Настраиваем планировщик
        from scheduler import set_bot, start_scheduler
        set_bot(context.application, ADMIN_CHAT_ID)
        start_scheduler()
        logger.info(f"Администратор установлен: {ADMIN_CHAT_ID}")

    keyboard = [
        [InlineKeyboardButton("💡 Идеи для постов", callback_data="menu_ideas"),
         InlineKeyboardButton("📝 Черновики", callback_data="menu_drafts")],
        [InlineKeyboardButton("✅ На одобрение", callback_data="menu_pending"),
         InlineKeyboardButton("📢 Опубликованные", callback_data="menu_published")],
        [InlineKeyboardButton("✍️ Новый пост", callback_data="menu_new_post"),
         InlineKeyboardButton("🔄 Улучшить текст", callback_data="menu_improve")],
        [InlineKeyboardButton("📊 Статистика", callback_data="menu_stats"),
         InlineKeyboardButton("ℹ️ Помощь", callback_data="menu_help")],
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)

    await update.message.reply_text(
        f"🚑 *Добро пожаловать, {user.first_name}!*\n\n"
        "Я помогу вам управлять постами для сообщества ВКонтакте станции скорой помощи.\n\n"
        "Выберите действие:",
        reply_markup=reply_markup,
        parse_mode="Markdown"
    )


async def show_main_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Показывает главное меню (для callback)."""
    keyboard = [
        [InlineKeyboardButton("💡 Идеи", callback_data="menu_ideas"),
         InlineKeyboardButton("📝 Черновики", callback_data="menu_drafts")],
        [InlineKeyboardButton("✅ На одобрение", callback_data="menu_pending"),
         InlineKeyboardButton("📢 Опубликованные", callback_data="menu_published")],
        [InlineKeyboardButton("✍️ Новый пост", callback_data="menu_new_post"),
         InlineKeyboardButton("🔄 Улучшить текст", callback_data="menu_improve")],
        [InlineKeyboardButton("📊 Статистика", callback_data="menu_stats")],
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    await update.callback_query.edit_message_text(
        "🏠 *Главное меню*\n\nВыберите действие:",
        reply_markup=reply_markup,
        parse_mode="Markdown"
    )


# ===== ИДЕИ =====

async def cmd_ideas(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Показывает список идей."""
    from database import get_posts_by_status, STATUS_IDEA

    posts = get_posts_by_status(STATUS_IDEA, limit=10)

    if not posts:
        text = "💡 *Идеи*\n\nПока нет сохранённых идей.\n\nИспользуй /generate для генерации новых идей."
        keyboard = [[InlineKeyboardButton("🔄 Сгенерировать идеи", callback_data="generate_ideas")]]
    else:
        text = f"💡 *Идеи для постов* ({len(posts)}):\n\n"
        keyboard = []
        for p in posts:
            text += f"*#{p['id']}* {p['title']}\n"
            if p.get('notes'):
                text += f"   _{p['notes'][:80]}{'...' if len(p.get('notes',''))>80 else ''}_\n"
            text += "\n"
            keyboard.append([
                InlineKeyboardButton(f"✍️ Написать #{p['id']}", callback_data=f"draft_post_{p['id']}"),
                InlineKeyboardButton(f"🗑️ #{p['id']}", callback_data=f"delete_post_{p['id']}"),
            ])
        keyboard.append([InlineKeyboardButton("🔄 Ещё идеи", callback_data="generate_ideas")])

    keyboard.append([InlineKeyboardButton("🏠 Меню", callback_data="main_menu")])
    reply_markup = InlineKeyboardMarkup(keyboard)

    if update.callback_query:
        await update.callback_query.edit_message_text(text, reply_markup=reply_markup, parse_mode="Markdown")
    else:
        await update.message.reply_text(text, reply_markup=reply_markup, parse_mode="Markdown")


async def generate_ideas_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Генерирует новые идеи."""
    query = update.callback_query
    await query.answer()
    await query.edit_message_text("⏳ Генерирую идеи... Это займёт 30-60 секунд.")

    try:
        from llm_client import generate_post_ideas
        from database import add_post, log_ideas, STATUS_IDEA

        hint = context.user_data.get("idea_hint", "")
        ideas = generate_post_ideas(count=3, custom_hint=hint)
        context.user_data.pop("idea_hint", None)
        log_ideas(ideas)

        saved = []
        for idea in ideas:
            pid = add_post(
                title=idea.get("title", "Без названия"),
                topic=idea.get("topic", ""),
                status=STATUS_IDEA,
                source="bot",
                notes=idea.get("description", "")
            )
            saved.append((pid, idea))

        text = "✅ *Новые идеи сгенерированы:*\n\n"
        keyboard = []
        for pid, idea in saved:
            text += f"*#{pid}* {idea.get('title')}\n"
            text += f"   📁 _{idea.get('topic', '—')}_\n"
            text += f"   {idea.get('description', '')[:100]}\n\n"
            keyboard.append([
                InlineKeyboardButton(f"✍️ Написать #{pid}", callback_data=f"draft_post_{pid}"),
            ])

        keyboard.append([InlineKeyboardButton("💡 Все идеи", callback_data="menu_ideas")])
        keyboard.append([InlineKeyboardButton("🏠 Меню", callback_data="main_menu")])

        await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="Markdown")

    except Exception as e:
        await query.edit_message_text(
            f"❌ Ошибка генерации идей: {e}\n\nПопробуйте позже.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🏠 Меню", callback_data="main_menu")]])
        )


# ===== НАПИСАНИЕ ПОСТА =====

async def draft_post(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Запускает написание поста по идее."""
    query = update.callback_query
    await query.answer()

    post_id = int(query.data.split("_")[-1])
    from database import get_post
    post = get_post(post_id)

    if not post:
        await query.edit_message_text("❌ Пост не найден.")
        return

    context.user_data["current_post_id"] = post_id
    await query.edit_message_text(
        f"⏳ Генерирую текст для поста *#{post_id}*:\n_{post['title']}_\n\nПодождите...",
        parse_mode="Markdown"
    )

    try:
        from llm_client import generate_post_text, generate_image_prompt
        from database import update_post, STATUS_DRAFT

        text = generate_post_text(
            title=post["title"],
            topic=post.get("topic", ""),
            description=post.get("notes", "")
        )

        update_post(post_id, text=text, status=STATUS_DRAFT)

        img_prompt = generate_image_prompt(post["title"], post.get("topic", ""))
        context.user_data["img_prompt"] = img_prompt

        keyboard = [
            [InlineKeyboardButton("✅ Одобрить текст", callback_data=f"approve_text_{post_id}"),
             InlineKeyboardButton("✏️ Редактировать", callback_data=f"edit_text_{post_id}")],
            [InlineKeyboardButton("🎨 Сгенерировать картинку", callback_data=f"gen_image_{post_id}"),
             InlineKeyboardButton("🔍 Найти картинку", callback_data=f"find_image_{post_id}")],
            [InlineKeyboardButton("📢 Опубликовать без картинки", callback_data=f"publish_{post_id}")],
            [InlineKeyboardButton("🏠 Меню", callback_data="main_menu")],
        ]

        preview = text[:800] + ("..." if len(text) > 800 else "")
        await query.edit_message_text(
            f"✍️ *Черновик #{post_id}:*\n\n{preview}\n\n---\n_Промпт для картинки: {img_prompt[:100]}_",
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode="Markdown"
        )

    except Exception as e:
        await query.edit_message_text(
            f"❌ Ошибка генерации текста: {e}",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🏠 Меню", callback_data="main_menu")]])
        )


# ===== РАБОТА С КАРТИНКАМИ =====

async def generate_image_for_post(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    post_id = int(query.data.split("_")[-1])

    await query.edit_message_text(f"🎨 Генерирую картинку для поста #{post_id}...\n⏳ Это займёт 1-2 минуты.")

    try:
        from database import get_post, update_post
        from image_handler import generate_image
        from llm_client import generate_image_prompt

        post = get_post(post_id)
        prompt = context.user_data.get("img_prompt") or generate_image_prompt(
            post.get("title", ""), post.get("topic", "")
        )

        path = generate_image(prompt, post_id)

        if path:
            update_post(post_id, image_path=path, image_type="generated")
            keyboard = [
                [InlineKeyboardButton("📢 Опубликовать", callback_data=f"publish_{post_id}"),
                 InlineKeyboardButton("🔍 Найти другую", callback_data=f"find_image_{post_id}")],
                [InlineKeyboardButton("🏠 Меню", callback_data="main_menu")],
            ]
            with open(path, "rb") as img:
                await query.message.reply_photo(
                    photo=img,
                    caption=f"✅ Картинка сгенерирована для поста #{post_id}",
                    reply_markup=InlineKeyboardMarkup(keyboard)
                )
            await query.edit_message_text(f"✅ Картинка готова! (пост #{post_id})")
        else:
            await query.edit_message_text(
                f"❌ Не удалось сгенерировать картинку.\n\nПопробуй найти картинку или опубликуй без неё.",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("🔍 Найти картинку", callback_data=f"find_image_{post_id}")],
                    [InlineKeyboardButton("📢 Без картинки", callback_data=f"publish_{post_id}")],
                    [InlineKeyboardButton("🏠 Меню", callback_data="main_menu")],
                ])
            )
    except Exception as e:
        await query.edit_message_text(f"❌ Ошибка: {e}")


async def find_image_for_post(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    post_id = int(query.data.split("_")[-1])

    await query.edit_message_text(f"🔍 Ищу картинку для поста #{post_id}...")

    try:
        from database import get_post, update_post
        from image_handler import search_image_unsplash, search_image_pixabay
        from llm_client import generate_image_prompt

        post = get_post(post_id)
        # Формируем поисковый запрос на английском
        en_query = generate_image_prompt(post.get("title", ""), post.get("topic", ""))

        # Пробуем Unsplash, потом Pixabay
        path, url = search_image_unsplash(en_query, post_id)
        source = "Unsplash"
        if not path:
            path, url = search_image_pixabay(en_query, post_id)
            source = "Pixabay"

        if path:
            update_post(post_id, image_path=path, image_url=url, image_type="found")
            keyboard = [
                [InlineKeyboardButton("📢 Опубликовать", callback_data=f"publish_{post_id}"),
                 InlineKeyboardButton("🎨 Сгенерировать", callback_data=f"gen_image_{post_id}")],
                [InlineKeyboardButton("🏠 Меню", callback_data="main_menu")],
            ]
            with open(path, "rb") as img:
                await query.message.reply_photo(
                    photo=img,
                    caption=f"✅ Найдено на {source} (пост #{post_id})",
                    reply_markup=InlineKeyboardMarkup(keyboard)
                )
            await query.edit_message_text(f"✅ Картинка найдена на {source}!")
        else:
            await query.edit_message_text(
                "❌ Не удалось найти картинку.\n\n"
                "Совет: добавьте ключи Unsplash и Pixabay в config.py для поиска картинок.",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("🎨 Сгенерировать", callback_data=f"gen_image_{post_id}")],
                    [InlineKeyboardButton("📢 Без картинки", callback_data=f"publish_{post_id}")],
                    [InlineKeyboardButton("🏠 Меню", callback_data="main_menu")],
                ])
            )
    except Exception as e:
        await query.edit_message_text(f"❌ Ошибка поиска: {e}")


# ===== ПУБЛИКАЦИЯ =====

async def publish_post_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Публикует одобренный пост в ВКонтакте."""
    query = update.callback_query
    await query.answer()
    post_id = int(query.data.split("_")[-1])

    from database import get_post
    post = get_post(post_id)
    if not post or not post.get("text"):
        await query.edit_message_text("❌ Пост не найден или нет текста.")
        return

    # Показываем предпросмотр перед публикацией
    preview = post["text"][:500] + ("..." if len(post["text"]) > 500 else "")
    keyboard = [
        [InlineKeyboardButton("✅ Да, публиковать!", callback_data=f"confirm_publish_{post_id}"),
         InlineKeyboardButton("❌ Отмена", callback_data="main_menu")],
    ]
    await query.edit_message_text(
        f"📢 *Публикация поста #{post_id}*\n\n{preview}\n\n"
        f"{'🖼️ С картинкой' if post.get('image_path') else '📝 Без картинки'}\n\n"
        "Опубликовать в ВКонтакте?",
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode="Markdown"
    )


async def confirm_publish(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Подтверждает и выполняет публикацию."""
    query = update.callback_query
    await query.answer()
    post_id = int(query.data.split("_")[-1])

    await query.edit_message_text(f"⏳ Публикую пост #{post_id} в ВКонтакте...")

    try:
        from database import get_post, mark_published, update_post, STATUS_APPROVED
        from vk_poster import publish_post

        post = get_post(post_id)
        update_post(post_id, status=STATUS_APPROVED)

        vk_post_id = publish_post(
            text=post["text"],
            image_path=post.get("image_path")
        )

        if vk_post_id:
            mark_published(post_id, vk_post_id)
            await query.edit_message_text(
                f"✅ *Пост #{post_id} опубликован в ВКонтакте!*\n\n"
                f"ID поста в VK: {vk_post_id}\n"
                f"🔗 https://vk.com/wall-214198990_{vk_post_id}",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🏠 Меню", callback_data="main_menu")]]),
                parse_mode="Markdown"
            )
        else:
            await query.edit_message_text(
                "❌ Ошибка при публикации в ВКонтакте. Проверьте настройки VK API.",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🏠 Меню", callback_data="main_menu")]])
            )
    except Exception as e:
        await query.edit_message_text(
            f"❌ Ошибка публикации: {e}",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🏠 Меню", callback_data="main_menu")]])
        )


# ===== УЛУЧШЕНИЕ ТЕКСТА =====

async def improve_text_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Запускает диалог улучшения текста."""
    if update.callback_query:
        await update.callback_query.answer()
        await update.callback_query.edit_message_text(
            "🔄 *Улучшение текста поста*\n\n"
            "Отправьте мне текст поста, который нужно улучшить.\n"
            "Или /cancel для отмены.",
            parse_mode="Markdown"
        )
    else:
        await update.message.reply_text(
            "🔄 *Улучшение текста поста*\n\n"
            "Отправьте мне текст поста, который нужно улучшить.\n"
            "Или /cancel для отмены.",
            parse_mode="Markdown"
        )
    return WAITING_IMPROVE_TEXT


async def receive_text_for_improvement(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["text_to_improve"] = update.message.text
    await update.message.reply_text(
        "✅ Текст получен!\n\n"
        "Теперь опишите, что именно нужно улучшить (или отправьте «ок» для автоматического улучшения):"
    )
    return WAITING_IMPROVE_HINT


async def receive_improvement_hint(update: Update, context: ContextTypes.DEFAULT_TYPE):
    hint = update.message.text
    if hint.lower() in ("ок", "ok", "ок.", "хорошо", "-"):
        hint = ""

    original = context.user_data.get("text_to_improve", "")

    await update.message.reply_text("⏳ Улучшаю текст...")

    try:
        from llm_client import improve_post_text
        improved = improve_post_text(original, hint)

        keyboard = [
            [InlineKeyboardButton("📋 Сохранить как новый пост", callback_data="save_improved_post")],
            [InlineKeyboardButton("🔄 Улучшить ещё раз", callback_data="menu_improve")],
            [InlineKeyboardButton("🏠 Меню", callback_data="main_menu")],
        ]

        context.user_data["improved_text"] = improved
        await update.message.reply_text(
            f"✨ *Улучшенный текст:*\n\n{improved}",
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode="Markdown"
        )
    except Exception as e:
        await update.message.reply_text(f"❌ Ошибка: {e}")

    return ConversationHandler.END


async def save_improved_post(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    improved_text = context.user_data.get("improved_text", "")
    if not improved_text:
        await query.edit_message_text("❌ Нет текста для сохранения.")
        return

    from database import add_post, STATUS_DRAFT
    post_id = add_post(
        title="Пост пользователя (улучшенный)",
        topic="Пользовательский контент",
        text=improved_text,
        status=STATUS_DRAFT,
        source="user"
    )

    keyboard = [
        [InlineKeyboardButton(f"📢 Опубликовать #{post_id}", callback_data=f"publish_{post_id}")],
        [InlineKeyboardButton("🏠 Меню", callback_data="main_menu")],
    ]
    await query.edit_message_text(
        f"✅ Пост #{post_id} сохранён как черновик!",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


# ===== ПОЛЬЗОВАТЕЛЬСКИЙ ПОСТ =====

async def new_post_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Пользователь хочет создать свой пост."""
    if update.callback_query:
        await update.callback_query.answer()
        await update.callback_query.edit_message_text(
            "✍️ *Новый пост*\n\n"
            "Отправьте текст вашего поста. Я сохраню его и помогу улучшить при необходимости.\n\n"
            "/cancel — отмена",
            parse_mode="Markdown"
        )
    else:
        await update.message.reply_text(
            "✍️ Отправьте текст вашего поста:\n\n/cancel — отмена"
        )
    return WAITING_MANUAL_POST


async def receive_manual_post(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text

    from database import add_post, STATUS_DRAFT
    post_id = add_post(
        title="Пост пользователя",
        topic="Пользовательский контент",
        text=text,
        status=STATUS_DRAFT,
        source="user"
    )

    keyboard = [
        [InlineKeyboardButton("🔄 Улучшить текст", callback_data=f"improve_saved_{post_id}"),
         InlineKeyboardButton("📢 Опубликовать", callback_data=f"publish_{post_id}")],
        [InlineKeyboardButton("🎨 Добавить картинку", callback_data=f"gen_image_{post_id}"),
         InlineKeyboardButton("🔍 Найти картинку", callback_data=f"find_image_{post_id}")],
        [InlineKeyboardButton("🏠 Меню", callback_data="main_menu")],
    ]

    await update.message.reply_text(
        f"✅ *Пост #{post_id} сохранён!*\n\nЧто делаем дальше?",
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode="Markdown"
    )
    return ConversationHandler.END


async def improve_saved_post(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Улучшает сохранённый пост."""
    query = update.callback_query
    await query.answer()
    post_id = int(query.data.split("_")[-1])

    from database import get_post
    post = get_post(post_id)
    if not post:
        await query.edit_message_text("❌ Пост не найден.")
        return

    await query.edit_message_text(f"⏳ Улучшаю пост #{post_id}...")

    try:
        from llm_client import improve_post_text
        from database import update_post

        improved = improve_post_text(post["text"])
        update_post(post_id, text=improved)

        keyboard = [
            [InlineKeyboardButton("📢 Опубликовать", callback_data=f"publish_{post_id}"),
             InlineKeyboardButton("🎨 Картинка", callback_data=f"gen_image_{post_id}")],
            [InlineKeyboardButton("🏠 Меню", callback_data="main_menu")],
        ]
        preview = improved[:600] + ("..." if len(improved) > 600 else "")
        await query.edit_message_text(
            f"✨ *Улучшенный пост #{post_id}:*\n\n{preview}",
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode="Markdown"
        )
    except Exception as e:
        await query.edit_message_text(f"❌ Ошибка: {e}")


# ===== ЧЕРНОВИКИ И СТАТУСЫ =====

async def show_drafts(update: Update, context: ContextTypes.DEFAULT_TYPE):
    from database import get_posts_by_status, STATUS_DRAFT

    posts = get_posts_by_status(STATUS_DRAFT, limit=10)
    query = update.callback_query
    await query.answer()

    if not posts:
        await query.edit_message_text(
            "📝 *Черновики*\n\nЧерновиков пока нет.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🏠 Меню", callback_data="main_menu")]]),
            parse_mode="Markdown"
        )
        return

    text = f"📝 *Черновики* ({len(posts)}):\n\n"
    keyboard = []
    for p in posts:
        text += f"*#{p['id']}* {p['title']}\n"
        keyboard.append([
            InlineKeyboardButton(f"📢 #{p['id']}", callback_data=f"publish_{p['id']}"),
            InlineKeyboardButton(f"🖼️ #{p['id']}", callback_data=f"gen_image_{p['id']}"),
            InlineKeyboardButton(f"🗑️ #{p['id']}", callback_data=f"delete_post_{p['id']}"),
        ])

    keyboard.append([InlineKeyboardButton("🏠 Меню", callback_data="main_menu")])
    await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="Markdown")


# ===== СТАТИСТИКА =====

async def show_stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    from database import get_posts_by_status, STATUS_IDEA, STATUS_DRAFT, STATUS_PUBLISHED
    from vk_poster import get_community_info

    query = update.callback_query
    await query.answer()
    await query.edit_message_text("⏳ Собираю статистику...")

    ideas = len(get_posts_by_status(STATUS_IDEA, 100))
    drafts = len(get_posts_by_status(STATUS_DRAFT, 100))
    published = len(get_posts_by_status(STATUS_PUBLISHED, 100))

    vk_info = get_community_info()
    members = vk_info.get("members_count", "—") if vk_info else "—"
    group_name = vk_info.get("name", "Сообщество") if vk_info else "Сообщество"

    text = (
        f"📊 *Статистика*\n\n"
        f"🏢 *{group_name}*\n"
        f"👥 Подписчиков: {members}\n\n"
        f"📋 *Посты:*\n"
        f"💡 Идей: {ideas}\n"
        f"📝 Черновиков: {drafts}\n"
        f"📢 Опубликовано: {published}\n"
    )

    await query.edit_message_text(
        text,
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🏠 Меню", callback_data="main_menu")]]),
        parse_mode="Markdown"
    )


# ===== ПОМОЩЬ =====

async def show_help(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    text = (
        "ℹ️ *Как пользоваться ботом:*\n\n"
        "💡 *Идеи* — список идей для постов\n"
        "📝 *Черновики* — написанные, но не опубликованные посты\n"
        "✅ *На одобрение* — посты, ждущие вашего одобрения\n"
        "📢 *Опубликованные* — история публикаций\n\n"
        "✍️ *Новый пост* — создать пост самостоятельно\n"
        "🔄 *Улучшить текст* — отправьте текст и я его улучшу\n\n"
        "*Команды:*\n"
        "/start — главное меню\n"
        "/ideas — список идей\n"
        "/generate — новые идеи\n"
        "/cancel — отмена действия\n\n"
        "*Процесс публикации:*\n"
        "Идея → Написать текст → Добавить картинку → Публикация ✅"
    )
    await query.edit_message_text(
        text,
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🏠 Меню", callback_data="main_menu")]]),
        parse_mode="Markdown"
    )


# ===== УДАЛЕНИЕ =====

async def delete_post_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    post_id = int(query.data.split("_")[-1])

    from database import delete_post
    delete_post(post_id)

    await query.edit_message_text(
        f"🗑️ Пост #{post_id} удалён.",
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("💡 Идеи", callback_data="menu_ideas")],
            [InlineKeyboardButton("🏠 Меню", callback_data="main_menu")],
        ])
    )


# ===== CANCEL =====

async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("❌ Действие отменено.")
    return ConversationHandler.END


# ===== ГЛАВНЫЙ CALLBACK РОУТЕР =====

async def callback_router(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    data = query.data

    if data == "main_menu":
        await show_main_menu(update, context)
    elif data == "menu_ideas":
        await cmd_ideas(update, context)
    elif data == "menu_drafts":
        await show_drafts(update, context)
    elif data == "menu_pending":
        from database import get_posts_by_status, STATUS_PENDING
        posts = get_posts_by_status(STATUS_PENDING)
        await query.answer()
        text = f"⏳ На одобрении: {len(posts)} постов" if posts else "⏳ Нет постов на одобрении"
        await query.edit_message_text(
            text,
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🏠 Меню", callback_data="main_menu")]])
        )
    elif data == "menu_published":
        from database import get_posts_by_status, STATUS_PUBLISHED
        posts = get_posts_by_status(STATUS_PUBLISHED, 10)
        await query.answer()
        text = "📢 *Опубликованные посты:*\n\n"
        for p in posts:
            text += f"#{p['id']} {p['title']} — {p.get('published_at', '—')}\n"
        if not posts:
            text = "📢 Пока нет опубликованных постов."
        await query.edit_message_text(
            text,
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🏠 Меню", callback_data="main_menu")]]),
            parse_mode="Markdown"
        )
    elif data == "menu_stats":
        await show_stats(update, context)
    elif data == "menu_help":
        await show_help(update, context)
    elif data == "generate_ideas":
        await generate_ideas_handler(update, context)
    elif data.startswith("draft_post_"):
        await draft_post(update, context)
    elif data.startswith("gen_image_"):
        await generate_image_for_post(update, context)
    elif data.startswith("find_image_"):
        await find_image_for_post(update, context)
    elif data.startswith("publish_"):
        await publish_post_handler(update, context)
    elif data.startswith("confirm_publish_"):
        await confirm_publish(update, context)
    elif data.startswith("delete_post_"):
        await delete_post_handler(update, context)
    elif data.startswith("improve_saved_"):
        await improve_saved_post(update, context)
    elif data == "save_improved_post":
        await save_improved_post(update, context)
    elif data == "menu_improve":
        await improve_text_start(update, context)
    elif data == "menu_new_post":
        await new_post_start(update, context)
    else:
        await query.answer(f"Неизвестная команда: {data}")


# ===== ЗАПУСК =====

def main():
    from database import init_db
    init_db()

    app = Application.builder().token(TELEGRAM_TOKEN).build()

    # ConversationHandler для улучшения текста
    improve_conv = ConversationHandler(
        entry_points=[
            CommandHandler("improve", improve_text_start),
            CallbackQueryHandler(improve_text_start, pattern="^menu_improve$"),
        ],
        states={
            WAITING_IMPROVE_TEXT: [MessageHandler(filters.TEXT & ~filters.COMMAND, receive_text_for_improvement)],
            WAITING_IMPROVE_HINT: [MessageHandler(filters.TEXT & ~filters.COMMAND, receive_improvement_hint)],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
    )

    # ConversationHandler для нового поста пользователя
    new_post_conv = ConversationHandler(
        entry_points=[
            CommandHandler("newpost", new_post_start),
            CallbackQueryHandler(new_post_start, pattern="^menu_new_post$"),
        ],
        states={
            WAITING_MANUAL_POST: [MessageHandler(filters.TEXT & ~filters.COMMAND, receive_manual_post)],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
    )

    # Регистрация обработчиков
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("ideas", cmd_ideas))
    app.add_handler(CommandHandler("generate", lambda u, c: generate_ideas_handler(u, c)))
    app.add_handler(improve_conv)
    app.add_handler(new_post_conv)
    app.add_handler(CallbackQueryHandler(callback_router))

    print("🚑 Бот запущен!")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
