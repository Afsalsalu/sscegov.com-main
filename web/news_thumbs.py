"""Small cached thumbnails for Latest News images (dashboard cards)."""
import hashlib
import os

from django.conf import settings
from PIL import Image

THUMB_WIDTH = 480


def thumb_path(news):
    """Return the filesystem path of the cached thumbnail, creating it if needed.
    Raises OSError if the source image is missing or unreadable."""
    source = news.image.path
    key = hashlib.sha1(f"{news.image.name}:{os.path.getmtime(source)}".encode()).hexdigest()[:20]
    folder = os.path.join(settings.MEDIA_ROOT, "media", "cache", "newsthumb")
    target = os.path.join(folder, f"{news.pk}_{key}.jpg")
    if not os.path.exists(target):
        os.makedirs(folder, exist_ok=True)
        with Image.open(source) as img:
            img = img.convert("RGBA") if img.mode in ("P", "LA", "RGBA") else img.convert("RGB")
            if img.mode == "RGBA":  # flatten transparency onto white
                flat = Image.new("RGB", img.size, "white")
                flat.paste(img, mask=img.split()[-1])
                img = flat
            img.thumbnail((THUMB_WIDTH, THUMB_WIDTH * 3))
            tmp = target + ".tmp"
            img.save(tmp, "JPEG", quality=80, optimize=True)
        os.replace(tmp, target)
    return target
