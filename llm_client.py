# llm_client.py — Клиент для работы с LLM через Hugging Face Inference API

import requests
import json
import random
from config import HF_API_KEY, HF_TEXT_MODEL, HF_TEXT_MODEL_FALLBACK, COMMUNITY_CONTEXT, POST_TOPICS

HF_API_URL = "https://api-inference.huggingface.co/models/"

HEADERS = {
    "Authorization": f"Bearer {HF_API_KEY}",
    "Content-Type": "application/json",
}


def _call_hf(prompt: str, model: str = None, max_tokens: int = 1000) -> str:
    """Базовый вызов Hugging Face Inference API."""
    model = model or HF_TEXT_MODEL
    url = HF_API_URL + model

    payload = {
        "inputs": prompt,
        "parameters": {
            "max_new_tokens": max_tokens,
            "temperature": 0.8,
            "do_sample": True,
            "return_full_text": False,
        }
    }

    try:
        response = requests.post(url, headers=HEADERS, json=payload, timeout=60)
        response.raise_for_status()
        data = response.json()

        if isinstance(data, list) and data:
            return data[0].get("generated_text", "").strip()
        elif isinstance(data, dict):
            # Модель ещё загружается
            if "error" in data and "loading" in data.get("error", "").lower():
                raise RuntimeError(f"Модель загружается: {data['error']}")
            return data.get("generated_text", str(data)).strip()

    except requests.exceptions.Timeout:
        raise RuntimeError("Превышено время ожидания ответа от LLM")
    except Exception as e:
        # Пробуем запасную модель
        if model != HF_TEXT_MODEL_FALLBACK:
            print(f"⚠️ Основная модель недоступна ({e}), пробую запасную...")
            return _call_hf(prompt, model=HF_TEXT_MODEL_FALLBACK, max_tokens=max_tokens)
        raise RuntimeError(f"Ошибка LLM: {e}")


def generate_post_ideas(count: int = 3, custom_hint: str = "") -> list[dict]:
    """Генерирует список идей для постов."""
    topics_sample = random.sample(POST_TOPICS, min(5, len(POST_TOPICS)))
    topics_str = "\n".join(f"- {t}" for t in topics_sample)

    hint_block = f"\nДополнительное пожелание пользователя: {custom_hint}" if custom_hint else ""

    prompt = f"""<s>[INST] Ты — SMM-менеджер станции скорой медицинской помощи.

Контекст сообщества:
{COMMUNITY_CONTEXT}

Примеры тем для постов:
{topics_str}
{hint_block}

Придумай {count} оригинальные идеи для постов ВКонтакте. 
Каждая идея должна быть интересной, полезной и подходящей для медицинской тематики.

Ответь СТРОГО в формате JSON-массива, без пояснений:
[
  {{"title": "Заголовок идеи", "topic": "Раздел темы", "description": "Краткое описание (1-2 предложения)"}},
  ...
]
[/INST]"""

    raw = _call_hf(prompt, max_tokens=800)

    # Извлекаем JSON из ответа
    try:
        start = raw.find("[")
        end = raw.rfind("]") + 1
        if start != -1 and end > start:
            ideas = json.loads(raw[start:end])
            return ideas[:count]
    except json.JSONDecodeError:
        pass

    # Если JSON не распарсился — возвращаем базовые идеи
    print(f"⚠️ Не удалось распарсить JSON, генерирую запасные идеи. Ответ LLM: {raw[:200]}")
    return _fallback_ideas(count)


def _fallback_ideas(count: int) -> list[dict]:
    """Запасные идеи если LLM не ответила корректно."""
    all_fallback = [
        {"title": "Когда звонить в скорую: полный гид", "topic": "Информация о вызовах",
         "description": "Разбираем ситуации, когда необходим вызов 103, а когда достаточно обратиться в поликлинику."},
        {"title": "5 мифов о скорой помощи", "topic": "Просвещение",
         "description": "Развеиваем самые распространённые заблуждения о работе скорой."},
        {"title": "Первая помощь при потере сознания", "topic": "Первая помощь",
         "description": "Пошаговая инструкция: что делать, если человек потерял сознание, до приезда бригады."},
        {"title": "Как описать симптомы диспетчеру", "topic": "Советы",
         "description": "Что именно нужно сообщить диспетчеру, чтобы бригада приехала быстрее и подготовленной."},
        {"title": "День из жизни фельдшера скорой помощи", "topic": "За кулисами",
         "description": "Рассказываем о буднях медицинских работников: что их мотивирует и с чем они сталкиваются каждый день."},
    ]
    return all_fallback[:count]


def generate_post_text(title: str, topic: str, description: str = "") -> str:
    """Генерирует полный текст поста для ВКонтакте."""
    prompt = f"""<s>[INST] Ты — SMM-менеджер станции скорой медицинской помощи. 
Пиши посты для ВКонтакте: живо, профессионально, на русском языке.

Контекст:
{COMMUNITY_CONTEXT}

Напиши пост для ВКонтакте на тему:
Заголовок: {title}
Раздел: {topic}
{f'Описание: {description}' if description else ''}

Требования к посту:
- Длина: 150-400 слов
- Начни с цепляющего первого предложения
- Используй эмодзи уместно (3-7 штук)
- В конце добавь призыв к действию (задать вопрос в комментариях, сохранить пост и т.п.)
- НЕ используй markdown-разметку, только обычный текст
- Хештеги в конце (3-5 штук)

Напиши только текст поста, без пояснений.[/INST]"""

    return _call_hf(prompt, max_tokens=700)


def improve_post_text(original_text: str, instructions: str = "") -> str:
    """Улучшает предложенный пользователем текст поста."""
    instruction_block = f"\nУказания по улучшению: {instructions}" if instructions else \
        "\nУлучши: стиль, читабельность, добавь эмодзи, сделай текст более вовлекающим."

    prompt = f"""<s>[INST] Ты — опытный SMM-редактор. 
Улучши следующий пост для сообщества ВКонтакте станции скорой помощи.
{instruction_block}

Исходный текст:
{original_text}

Требования:
- Сохрани смысл и факты оригинала
- Улучши стиль и читабельность
- Добавь/исправь эмодзи
- Проверь, есть ли хештеги, если нет — добавь
- Не используй markdown-разметку

Напиши только улучшенный текст.[/INST]"""

    return _call_hf(prompt, max_tokens=700)


def generate_image_prompt(title: str, topic: str) -> str:
    """Генерирует промпт для генерации изображения."""
    prompt = f"""<s>[INST] Создай короткий промпт на английском языке для генерации изображения к посту.

Тема поста: {title}
Раздел: {topic}

Промпт должен:
- Быть на английском языке
- Описывать профессиональную, позитивную медицинскую сцену
- Быть длиной 10-20 слов
- НЕ содержать графического насилия или крови
- Подходить для официальных медицинских страниц

Напиши только промпт, без пояснений.[/INST]"""

    result = _call_hf(prompt, max_tokens=100)
    # Очистка лишних символов
    result = result.strip().strip('"').strip("'")
    return result or f"professional medical paramedic team helping patient, clean modern ambulance, hopeful atmosphere"
