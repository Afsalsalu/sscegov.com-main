"""Video helpers for Online Classes: YouTube parsing, upload validation, storage
hook and a Range-capable streaming response.  Deliberately free of model imports
so the model (and its migrations) can reference it."""
import mimetypes
import os
import re
import uuid
from importlib import import_module
from urllib.parse import parse_qs, urlparse

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.storage import default_storage
from django.http import HttpResponse, StreamingHttpResponse

VIDEO_MAX_BYTES = 50 * 1024 * 1024
VIDEO_EXTENSIONS = ("mp4", "webm", "ogv")
YOUTUBE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
_YT_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com",
             "youtube-nocookie.com", "www.youtube-nocookie.com"}


def parse_youtube_id(value):
    """Return the 11-char video ID from a YouTube URL, or None. Never trusts
    anything except an ID that matches the strict pattern."""
    value = (value or "").strip()
    if not value:
        return None
    if "://" not in value:
        value = "https://" + value
    try:
        url = urlparse(value)
    except ValueError:
        return None
    if url.scheme not in ("http", "https"):
        return None
    host = (url.hostname or "").lower()
    candidate = None
    if host == "youtu.be":
        candidate = url.path.lstrip("/").split("/")[0]
    elif host in _YT_HOSTS:
        parts = [p for p in url.path.split("/") if p]
        if parts[:1] == ["watch"]:
            candidate = (parse_qs(url.query).get("v") or [""])[0]
        elif parts[:1] and parts[0] in ("embed", "shorts", "live", "v") and len(parts) > 1:
            candidate = parts[1]
    return candidate if candidate and YOUTUBE_ID_RE.match(candidate) else None


def youtube_embed_url(video_id):
    # privacy-enhanced domain; playsinline keeps iOS playback inside the modal
    return f"https://www.youtube-nocookie.com/embed/{video_id}?rel=0&playsinline=1&autoplay=1"


def video_upload_path(instance, filename):
    """Safe unique name; the client's filename is never used on disk."""
    ext = os.path.splitext(filename)[1].lower().lstrip(".")
    return f"media/onlineclass/videos/{uuid.uuid4().hex}.{ext}"


def online_class_video_storage():
    """Storage for class videos. Defaults to the project's media storage; set
    ONLINE_CLASS_VIDEO_STORAGE = 'package.module.factory_or_class' to move to
    MinIO / S3 later without touching the Online Class code."""
    path = getattr(settings, "ONLINE_CLASS_VIDEO_STORAGE", None)
    if not path:
        return default_storage
    module, _, attr = path.rpartition(".")
    obj = getattr(import_module(module), attr)
    return obj() if callable(obj) else obj


def _sniff(head):
    if head[4:8] == b"ftyp":
        return "mp4"
    if head[:4] == b"\x1a\x45\xdf\xa3":
        return "webm"
    if head[:4] == b"OggS":
        return "ogv"
    return None


def validate_video_upload(upload):
    """Raise ValidationError unless `upload` is an approved video within the size limit."""
    ext = upload.name.rsplit(".", 1)[-1].lower() if "." in upload.name else ""
    if ext not in VIDEO_EXTENSIONS:
        raise ValidationError("Unsupported video format. Upload an MP4 or WebM file.")
    if upload.size > VIDEO_MAX_BYTES:
        raise ValidationError("Video must be 50 MB or smaller.")
    if upload.size == 0:
        raise ValidationError("The uploaded video is empty.")
    head = upload.read(16)
    upload.seek(0)
    kind = _sniff(head)
    if kind is None or (kind != ext and not (kind == "mp4" and ext == "mp4")):
        raise ValidationError("This file is not a valid video of the selected format.")
    return upload


# ---- Range-capable streaming (needed for seeking / Safari playback) ----
_RANGE_RE = re.compile(r"bytes=(\d*)-(\d*)$")


def _chunks(handle, start, length, size=64 * 1024):
    try:
        handle.seek(start)
        remaining = length
        while remaining > 0:
            data = handle.read(min(size, remaining))
            if not data:
                break
            remaining -= len(data)
            yield data
    finally:
        handle.close()


def stream_video(request, field_file):
    """Serve a FieldFile with HTTP Range support. Never exposes the storage path."""
    total = field_file.size
    content_type = mimetypes.guess_type(field_file.name)[0] or "video/mp4"
    header = request.headers.get("Range", "")
    start, end, status = 0, total - 1, 200
    if header:
        m = _RANGE_RE.match(header.strip())
        if not m or (m.group(1) == "" and m.group(2) == ""):
            return HttpResponse(status=416, headers={"Content-Range": f"bytes */{total}"})
        if m.group(1) == "":  # suffix range: last N bytes
            start = max(total - int(m.group(2)), 0)
        else:
            start = int(m.group(1))
            if m.group(2):
                end = min(int(m.group(2)), total - 1)
        if start > end or start >= total:
            return HttpResponse(status=416, headers={"Content-Range": f"bytes */{total}"})
        status = 206
    length = end - start + 1
    response = StreamingHttpResponse(_chunks(field_file.open("rb"), start, length),
                                     status=status, content_type=content_type)
    response["Accept-Ranges"] = "bytes"
    response["Content-Length"] = str(length)
    if status == 206:
        response["Content-Range"] = f"bytes {start}-{end}/{total}"
    response["Cache-Control"] = "private, max-age=3600"
    response["X-Content-Type-Options"] = "nosniff"
    return response
