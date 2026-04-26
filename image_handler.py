# image_handler.py — Генерация и поиск картинок

import requests
import os
import io
import time
from PIL import Image
from config import HF_API_KEY, HF_IMAGE_MODEL, HF_IMAGE_MODEL_FALLBACK, UNSPLASH_ACCESS_KEY, PIXABAY_API_KEY

HF_API_URL = "https://api-inference.huggingface.co/models/"
IMAGES_DIR = "images"

# Создаём папку для изображений
os.makedirs(IMAGES_DIR, exist_ok=True)


def generate_image(prompt: str, post_id: int, retries: int = 3) -> str | None:
    """
    Генерирует изображение через Hugging Face Diffusion API.
    Возвращает путь к сохранённому файлу или None.
    """
    headers = {"Authorization": f"Bearer {HF_API_KEY}"}
    payload = {"inputs": prompt}

    for model in [HF_IMAGE_MODEL, HF_IMAGE_MODEL_FALLBACK]:
        url = HF_API_URL + model
        for attempt in range(retries):
            try:
                print(f"🎨 Генерирую изображение (модель: {model}, попытка {attempt+1})...")
                response = requests.post(url, headers=headers, json=payload, timeout=120)

                if response.status_code == 503:
                    # Модель загружается
                    wait_time = min(30 * (attempt + 1), 90)
                    print(f"⏳ Модель загружается, жду {wait_time}с...")
                    time.sleep(wait_time)
                    continue

                response.raise_for_status()

                # Проверяем что ответ — изображение
                content_type = response.headers.get("content-type", "")
                if "image" not in content_type:
                    print(f"⚠️ Неожиданный тип ответа: {content_type}")
                    break

                # Сохраняем изображение
                img = Image.open(io.BytesIO(response.content))
                filepath = os.path.join(IMAGES_DIR, f"post_{post_id}_generated.jpg")
                img.save(filepath, "JPEG", quality=90)
                print(f"✅ Изображение сохранено: {filepath}")
                return filepath

            except requests.exceptions.Timeout:
                print(f"⏱️ Таймаут при генерации (попытка {attempt+1})")
                time.sleep(10)
            except Exception as e:
                print(f"❌ Ошибка генерации: {e}")
                break

    print("❌ Не удалось сгенерировать изображение")
    return None


def search_image_unsplash(query: str, post_id: int) -> tuple[str | None, str | None]:
    """
    Ищет изображение на Unsplash (бесплатные фото без авторских прав).
    Возвращает (путь к файлу, URL источника).
    """
    if not UNSPLASH_ACCESS_KEY:
        print("⚠️ Unsplash API ключ не настроен. Добавьте UNSPLASH_ACCESS_KEY в config.py")
        return None, None

    try:
        url = "https://api.unsplash.com/search/photos"
        params = {
            "query": query,
            "per_page": 5,
            "orientation": "landscape",
            "content_filter": "high",
        }
        headers = {"Authorization": f"Client-ID {UNSPLASH_ACCESS_KEY}"}

        response = requests.get(url, params=params, headers=headers, timeout=15)
        response.raise_for_status()
        data = response.json()

        results = data.get("results", [])
        if not results:
            print(f"🔍 Unsplash: ничего не найдено по запросу '{query}'")
            return None, None

        # Берём первое изображение
        photo = results[0]
        image_url = photo["urls"]["regular"]
        source_url = photo["links"]["html"]

        # Скачиваем
        img_response = requests.get(image_url, timeout=30)
        img_response.raise_for_status()

        filepath = os.path.join(IMAGES_DIR, f"post_{post_id}_unsplash.jpg")
        with open(filepath, "wb") as f:
            f.write(img_response.content)

        # Уведомляем Unsplash об использовании (требование API)
        try:
            download_url = photo["links"]["download_location"]
            requests.get(download_url, headers=headers, timeout=5)
        except Exception:
            pass

        print(f"✅ Найдено на Unsplash: {filepath}")
        return filepath, source_url

    except Exception as e:
        print(f"❌ Ошибка поиска на Unsplash: {e}")
        return None, None


def search_image_pixabay(query: str, post_id: int) -> tuple[str | None, str | None]:
    """
    Ищет изображение на Pixabay (бесплатные фото).
    Возвращает (путь к файлу, URL источника).
    """
    if not PIXABAY_API_KEY:
        print("⚠️ Pixabay API ключ не настроен. Добавьте PIXABAY_API_KEY в config.py")
        return None, None

    try:
        url = "https://pixabay.com/api/"
        params = {
            "key": PIXABAY_API_KEY,
            "q": query,
            "image_type": "photo",
            "orientation": "horizontal",
            "category": "health",
            "safesearch": "true",
            "per_page": 5,
            "lang": "ru",
        }

        response = requests.get(url, params=params, timeout=15)
        response.raise_for_status()
        data = response.json()

        hits = data.get("hits", [])
        if not hits:
            # Пробуем по-английски
            params["lang"] = "en"
            response = requests.get(url, params=params, timeout=15)
            data = response.json()
            hits = data.get("hits", [])

        if not hits:
            print(f"🔍 Pixabay: ничего не найдено по запросу '{query}'")
            return None, None

        photo = hits[0]
        image_url = photo["webformatURL"]
        source_url = photo["pageURL"]

        img_response = requests.get(image_url, timeout=30)
        img_response.raise_for_status()

        filepath = os.path.join(IMAGES_DIR, f"post_{post_id}_pixabay.jpg")
        with open(filepath, "wb") as f:
            f.write(img_response.content)

        print(f"✅ Найдено на Pixabay: {filepath}")
        return filepath, source_url

    except Exception as e:
        print(f"❌ Ошибка поиска на Pixabay: {e}")
        return None, None


def get_image_for_post(query: str, post_id: int, method: str = "search") -> tuple[str | None, str | None, str | None]:
    """
    Универсальная функция получения изображения.
    
    method: 'search' — поиск, 'generate' — генерация, 'auto' — попробовать оба
    
    Возвращает (путь к файлу, URL источника, тип: 'generated'/'found'/None)
    """
    if method in ("search", "auto"):
        # Сначала Unsplash
        path, url = search_image_unsplash(query, post_id)
        if path:
            return path, url, "found"

        # Затем Pixabay
        path, url = search_image_pixabay(query, post_id)
        if path:
            return path, url, "found"

        if method == "search":
            return None, None, None

    if method in ("generate", "auto"):
        path = generate_image(query, post_id)
        if path:
            return path, None, "generated"

    return None, None, None
