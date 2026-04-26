# database.py — База данных постов (SQLite)

import sqlite3
import json
from datetime import datetime
from config import DATABASE_PATH

# Статусы постов
STATUS_IDEA = "idea"           # Идея, ещё без текста
STATUS_DRAFT = "draft"         # Черновик с текстом
STATUS_PENDING = "pending"     # Ожидает одобрения
STATUS_APPROVED = "approved"   # Одобрен, готов к публикации
STATUS_PUBLISHED = "published" # Опубликован
STATUS_REJECTED = "rejected"   # Отклонён


def get_connection():
    conn = sqlite3.connect(DATABASE_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    """Инициализация базы данных."""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS posts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            topic TEXT,
            text TEXT,
            image_path TEXT,
            image_url TEXT,
            image_type TEXT,         -- 'generated' или 'found'
            status TEXT DEFAULT 'idea',
            source TEXT DEFAULT 'bot', -- 'bot' или 'user'
            vk_post_id INTEGER,
            created_at TEXT DEFAULT (datetime('now', 'localtime')),
            updated_at TEXT DEFAULT (datetime('now', 'localtime')),
            published_at TEXT,
            notes TEXT               -- Заметки/комментарии
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS ideas_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ideas_json TEXT,
            generated_at TEXT DEFAULT (datetime('now', 'localtime'))
        )
    """)

    conn.commit()
    conn.close()
    print("✅ База данных инициализирована")


# ===== ПОСТЫ =====

def add_post(title, topic="", text="", status=STATUS_IDEA, source="bot", notes=""):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO posts (title, topic, text, status, source, notes)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (title, topic, text, status, source, notes))
    post_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return post_id


def update_post(post_id, **kwargs):
    if not kwargs:
        return
    kwargs["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    fields = ", ".join(f"{k} = ?" for k in kwargs)
    values = list(kwargs.values()) + [post_id]
    conn = get_connection()
    conn.execute(f"UPDATE posts SET {fields} WHERE id = ?", values)
    conn.commit()
    conn.close()


def get_post(post_id):
    conn = get_connection()
    row = conn.execute("SELECT * FROM posts WHERE id = ?", (post_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def get_posts_by_status(status, limit=20):
    conn = get_connection()
    rows = conn.execute(
        "SELECT * FROM posts WHERE status = ? ORDER BY created_at DESC LIMIT ?",
        (status, limit)
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_all_posts(limit=50):
    conn = get_connection()
    rows = conn.execute(
        "SELECT * FROM posts ORDER BY created_at DESC LIMIT ?", (limit,)
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def delete_post(post_id):
    conn = get_connection()
    conn.execute("DELETE FROM posts WHERE id = ?", (post_id,))
    conn.commit()
    conn.close()


def mark_published(post_id, vk_post_id=None):
    update_post(
        post_id,
        status=STATUS_PUBLISHED,
        vk_post_id=vk_post_id,
        published_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    )


# ===== ЛОГИ ИДЕЙ =====

def log_ideas(ideas: list):
    conn = get_connection()
    conn.execute(
        "INSERT INTO ideas_log (ideas_json) VALUES (?)",
        (json.dumps(ideas, ensure_ascii=False),)
    )
    conn.commit()
    conn.close()


def format_post_card(post: dict) -> str:
    """Форматирует пост для отображения в Telegram."""
    status_emoji = {
        STATUS_IDEA: "💡",
        STATUS_DRAFT: "📝",
        STATUS_PENDING: "⏳",
        STATUS_APPROVED: "✅",
        STATUS_PUBLISHED: "📢",
        STATUS_REJECTED: "❌",
    }
    emoji = status_emoji.get(post.get("status", ""), "❓")
    lines = [
        f"{emoji} *Пост #{post['id']}*",
        f"📌 *Тема:* {post.get('title', '—')}",
        f"🏷️ *Раздел:* {post.get('topic', '—')}",
        f"📊 *Статус:* {post.get('status', '—')}",
        f"👤 *Источник:* {'Вы' if post.get('source') == 'user' else 'Бот'}",
        f"🕐 *Создан:* {post.get('created_at', '—')}",
    ]
    if post.get("text"):
        preview = post["text"][:200] + ("..." if len(post["text"]) > 200 else "")
        lines.append(f"\n📄 *Текст:*\n{preview}")
    if post.get("image_path") or post.get("image_url"):
        lines.append("🖼️ *Картинка:* есть")
    return "\n".join(lines)
