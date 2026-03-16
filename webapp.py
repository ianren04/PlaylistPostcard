from __future__ import annotations

import base64
import os
import uuid
from typing import Optional

import requests
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app import (
    PALETTES,
    fetch_playlist_info,
    mock_playlist_info,
    parse_playlist_id,
)


class PreviewRequest(BaseModel):
    playlist_url: str = Field(..., min_length=5)


class GenerateRequest(BaseModel):
    playlist_url: str = Field(..., min_length=5)
    style: str = Field("minimal")
    size: str = Field("standard")
    provider: str = Field("openai_images")
    model: Optional[str] = None
    api_base: Optional[str] = None
    api_key: Optional[str] = None


app = FastAPI(title="Playlist Postcard Generator")

static_dir = os.path.join(os.path.dirname(__file__), "static")
app.mount("/static", StaticFiles(directory=static_dir), name="static")


@app.get("/", response_class=HTMLResponse)
def index() -> HTMLResponse:
    index_path = os.path.join(static_dir, "index.html")
    with open(index_path, "r", encoding="utf-8") as handle:
        return HTMLResponse(handle.read())


def build_prompt(info, style: str) -> str:
    top_songs = ", ".join(info.top_songs[:5]) if info.top_songs else ""
    tags = ", ".join(info.tags[:3]) if info.tags else ""
    return (
        "Design a printable postcard image based on the following playlist details. "
        "Keep it clean, readable, and include music-themed visual elements.\n"
        f"Title: {info.title}\n"
        f"Creator: {info.creator}\n"
        f"Songs: {info.song_count}\n"
        f"Top songs: {top_songs}\n"
        f"Tags: {tags}\n"
        f"Style: {style}\n"
        "Postcard size: 148mm x 100mm at 300dpi."
    )


def call_image_api(api_base: str, api_key: str, model: str, prompt: str, image_size: str) -> bytes:
    base = api_base.rstrip("/")
    if not base.endswith("/images/generations"):
        base = f"{base}/v1/images/generations"

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model,
        "prompt": prompt,
        "size": image_size,
        "response_format": "b64_json",
    }

    resp = requests.post(base, headers=headers, json=payload, timeout=60)
    if resp.status_code >= 400:
        raise HTTPException(status_code=resp.status_code, detail=resp.text)

    data = resp.json()
    if not data.get("data"):
        raise HTTPException(status_code=502, detail="No image data returned")

    entry = data["data"][0]
    if "b64_json" in entry:
        return base64.b64decode(entry["b64_json"])

    if "url" in entry:
        img_resp = requests.get(entry["url"], timeout=60)
        if img_resp.status_code >= 400:
            raise HTTPException(status_code=img_resp.status_code, detail="Failed to fetch image URL")
        return img_resp.content

    raise HTTPException(status_code=502, detail="Unsupported image response format")


def call_ark_chat(api_base: str, api_key: str, model: str, prompt: str, image_url: Optional[str]) -> str:
    base = api_base.rstrip("/")
    if not base.endswith("/api/v3/chat/completions"):
        base = f"{base}/api/v3/chat/completions"

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    content = []
    if image_url:
        content.append({"type": "image_url", "image_url": {"url": image_url}})
    content.append({"type": "text", "text": prompt})

    payload = {
        "model": model,
        "messages": [
            {
                "role": "user",
                "content": content,
            }
        ],
    }

    resp = requests.post(base, headers=headers, json=payload, timeout=60)
    if resp.status_code >= 400:
        raise HTTPException(status_code=resp.status_code, detail=resp.text)

    data = resp.json()
    choices = data.get("choices") or []
    if not choices:
        raise HTTPException(status_code=502, detail="No choices returned")
    message = choices[0].get("message") or {}
    return message.get("content") or ""


def call_ark_images(
    api_base: str,
    api_key: str,
    model: str,
    prompt: str,
    image_size: Optional[str],
    sequential_image_generation: Optional[str],
    watermark: Optional[bool],
) -> bytes:
    base = api_base.rstrip("/")
    if not base.endswith("/api/v3/images/generations"):
        base = f"{base}/api/v3/images/generations"

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    payload = {
        "model": model,
        "prompt": prompt,
        "response_format": "url",
        "stream": False,
    }

    payload["size"] = image_size or "2K"
    payload["sequential_image_generation"] = sequential_image_generation or "disabled"
    payload["watermark"] = True if watermark is None else watermark

    resp = requests.post(base, headers=headers, json=payload, timeout=60)
    if resp.status_code >= 400:
        raise HTTPException(status_code=resp.status_code, detail=resp.text)

    data = resp.json()
    if not data.get("data"):
        raise HTTPException(status_code=502, detail="No image data returned")

    entry = data["data"][0]
    if "url" in entry:
        img_resp = requests.get(entry["url"], timeout=60)
        if img_resp.status_code >= 400:
            raise HTTPException(status_code=img_resp.status_code, detail="Failed to fetch image URL")
        return img_resp.content

    if "b64_json" in entry:
        return base64.b64decode(entry["b64_json"])

    raise HTTPException(status_code=502, detail="Unsupported image response format")


def select_image_size(size: str) -> str:
    return "1024x1024" if size == "standard" else "1024x1792"


def load_playlist(playlist_url: str):
    playlist_id = parse_playlist_id(playlist_url)
    info = None
    used_mock = False
    if playlist_id:
        info = fetch_playlist_info(playlist_id)
    if info is None:
        info = mock_playlist_info()
        used_mock = True
    return info, used_mock


@app.post("/api/preview")
def preview(req: PreviewRequest):
    info, used_mock = load_playlist(req.playlist_url)
    return {
        "title": info.title,
        "creator": info.creator,
        "song_count": info.song_count,
        "top_songs": info.top_songs,
        "tags": info.tags,
        "used_mock": used_mock,
    }


@app.post("/api/generate")
def generate(req: GenerateRequest):
    if req.style not in PALETTES:
        raise HTTPException(status_code=400, detail="Invalid style")
    if req.size not in ("standard", "wallpaper"):
        raise HTTPException(status_code=400, detail="Invalid size")
    if req.provider not in ("openai_images", "ark_chat", "ark_images"):
        raise HTTPException(status_code=400, detail="Invalid provider")

    info, used_mock = load_playlist(req.playlist_url)

    output_dir = os.path.join(os.path.dirname(__file__), "output")
    os.makedirs(output_dir, exist_ok=True)
    filename = f"postcard_{uuid.uuid4().hex}.png"
    output_path = os.path.join(output_dir, filename)

    used_model = False
    result_text = None

    if not (req.api_base and req.api_key and req.model):
        raise HTTPException(status_code=400, detail="API credentials are required")

    prompt = build_prompt(info, req.style)
    if req.provider == "ark_chat":
        # 移除了image_url参数，使用默认值None
        result_text = call_ark_chat(req.api_base, req.api_key, req.model, prompt, None)
        used_model = True
    elif req.provider == "ark_images":
        # 固定图像大小为2K
        image_size = "2K"
        # 使用默认值：sequential_image_generation为disabled，watermark为True
        img_bytes = call_ark_images(
            req.api_base,
            req.api_key,
            req.model,
            prompt,
            image_size,
            "disabled",
            True,
        )
        with open(output_path, "wb") as handle:
            handle.write(img_bytes)
        used_model = True
    else:
        # 固定图像大小为1024x1024或1024x1792
        image_size = select_image_size(req.size)
        img_bytes = call_image_api(req.api_base, req.api_key, req.model, prompt, image_size)
        with open(output_path, "wb") as handle:
            handle.write(img_bytes)
        used_model = True

    data_url = None
    if os.path.exists(output_path):
        with open(output_path, "rb") as handle:
            data_url = "data:image/png;base64," + base64.b64encode(handle.read()).decode("ascii")

    return {
        "output": filename,
        "data_url": data_url,
        "text": result_text,
        "used_mock": used_mock,
        "used_model": used_model,
    }
