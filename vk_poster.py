# vk_poster.py — Публикация постов во ВКонтакте

import requests
import os
from config import VK_SERVICE_KEY, VK_GROUP_ID, VK_API_VERSION

VK_API_BASE = "https://api.vk.com/method/"


def _vk_call(method: str, params: dict) -> dict:
    """Базовый вызов VK API."""
    params["access_token"] = VK_SERVICE_KEY
    params["v"] = VK_API_VERSION

    response = requests.post(VK_API_BASE + method, data=params, timeout=30)
    response.raise_for_status()
    data = response.json()

    if "error" in data:
        error = data["error"]
        raise RuntimeError(f"VK API ошибка {error['error_code']}: {error['error_msg']}")

    return data.get("response", {})


def upload_photo(image_path: str) -> tuple[int, int] | None:
    """
    Загружает фото в альбом сообщества.
    Возвращает (owner_id, media_id) или None.
    """
    try:
        # 1. Получаем сервер для загрузки
        upload_server = _vk_call("photos.getWallUploadServer", {
            "group_id": VK_GROUP_ID
        })
        upload_url = upload_server["upload_url"]

        # 2. Загружаем фото на сервер
        with open(image_path, "rb") as f:
            upload_response = requests.post(
                upload_url,
                files={"photo": f},
                timeout=60
            )
        upload_response.raise_for_status()
        upload_data = upload_response.json()

        # 3. Сохраняем фото
        saved = _vk_call("photos.saveWallPhoto", {
            "group_id": VK_GROUP_ID,
            "photo": upload_data["photo"],
            "server": upload_data["server"],
            "hash": upload_data["hash"],
        })

        if saved:
            photo = saved[0]
            owner_id = photo["owner_id"]
            photo_id = photo["id"]
            print(f"✅ Фото загружено: owner={owner_id}, id={photo_id}")
            return owner_id, photo_id

    except Exception as e:
        print(f"❌ Ошибка загрузки фото: {e}")
    return None


def publish_post(text: str, image_path: str = None, image_url: str = None) -> int | None:
    """
    Публикует пост в сообщество ВКонтакте.
    Возвращает ID поста или None.
    """
    try:
        params = {
            "owner_id": f"-{VK_GROUP_ID}",
            "message": text,
            "from_group": 1,
        }

        # Прикрепляем изображение если есть
        attachments = []

        if image_path and os.path.exists(image_path):
            photo_info = upload_photo(image_path)
            if photo_info:
                owner_id, photo_id = photo_info
                attachments.append(f"photo{owner_id}_{photo_id}")

        if attachments:
            params["attachments"] = ",".join(attachments)

        result = _vk_call("wall.post", params)
        post_id = result.get("post_id")
        print(f"✅ Пост опубликован в VK! ID: {post_id}")
        return post_id

    except Exception as e:
        print(f"❌ Ошибка публикации в VK: {e}")
        return None


def get_community_info() -> dict | None:
    """Получает информацию о сообществе."""
    try:
        result = _vk_call("groups.getById", {
            "group_id": VK_GROUP_ID,
            "fields": "members_count,description"
        })
        if isinstance(result, list) and result:
            return result[0]
        elif isinstance(result, dict) and "groups" in result:
            groups = result.get("groups", [])
            return groups[0] if groups else None
    except Exception as e:
        print(f"❌ Ошибка получения информации о сообществе: {e}")
    return None


def delete_post(post_id: int) -> bool:
    """Удаляет пост из сообщества."""
    try:
        _vk_call("wall.delete", {
            "owner_id": f"-{VK_GROUP_ID}",
            "post_id": post_id,
        })
        return True
    except Exception as e:
        print(f"❌ Ошибка удаления поста: {e}")
        return False
