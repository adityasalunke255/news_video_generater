from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from typing import List
import urllib.request
import urllib.parse
import time
import random
import io
import os
import requests

OUTPUT_DIR = Path("generated_videos")


def _draw_centered_text(img: Image.Image, text: str, font: ImageFont.ImageFont, fill=(234, 234, 234)):
    draw = ImageDraw.Draw(img)
    bbox = draw.textbbox((0, 0), text, font=font)
    w, h = bbox[2] - bbox[0], bbox[3] - bbox[1]
    draw.text(((img.width - w) // 2, (img.height - h) // 2), text, font=font, fill=fill)


def generate_cover_image(topic: str) -> str:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    img_path = OUTPUT_DIR / "cover.png"

    # Subtle gradient background for legibility
    img = Image.new("RGB", (1280, 720), color=(15, 23, 42))
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)
    # top-to-bottom transparent black gradient
    for y in range(img.height):
        alpha = int(120 * (y / img.height))
        odraw.line([(0, y), (img.width, y)], fill=(0, 0, 0, alpha))
    img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")

    text = f"News: {topic[:40]}" if topic else "News Update"
    try:
        font = ImageFont.truetype("arial.ttf", 64)
    except Exception:
        font = ImageFont.load_default()

    _draw_centered_text(img, text, font)
    img.save(str(img_path))
    return str(img_path)


def _download_image(url: str) -> Image.Image | None:
    try:
        req = urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
        })
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = resp.read()
            return Image.open(io.BytesIO(data)).convert("RGB")
    except Exception:
        return None


def _pexels_fetch_urls(topic: str, count: int, api_key: str) -> List[str]:
    try:
        per = max(1, min(30, count))
        params = {
            "query": topic or "news",
            "per_page": per,
            "orientation": "landscape",
            "size": "large",
        }
        headers = {"Authorization": api_key}
        r = requests.get("https://api.pexels.com/v1/search", params=params, headers=headers, timeout=15)
        r.raise_for_status()
        data = r.json()
        urls: List[str] = []
        for p in data.get("photos", [])[:count]:
            src = p.get("src", {})
            url = src.get("landscape") or src.get("large") or src.get("large2x") or src.get("original")
            if url:
                urls.append(url)
        return urls
    except Exception:
        return []


def _placeholder_image(topic: str, idx: int) -> Image.Image:
    img = Image.new("RGB", (1280, 720), color=(30 + (idx * 20) % 80, 40 + (idx * 25) % 80, 70 + (idx * 15) % 80))
    try:
        font = ImageFont.truetype("arial.ttf", 48)
    except Exception:
        font = ImageFont.load_default()
    label = (topic or "news").title()
    _draw_centered_text(img, f"{label} #{idx}", font)
    return img


def fetch_topic_images(topic: str, count: int = 12) -> List[str]:
    """
    Fetch count images related to topic using (in priority):
    - Existing saved images generated_videos/topic_images/<topic>_N.jpg
    - Pexels API if PEXELS_API_KEY present
    - Picsum (no key) seeded download
    Always returns sequentially named files and at least 6 images (fillable with placeholders).
    """
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    images_dir = OUTPUT_DIR / "topic_images"
    images_dir.mkdir(parents=True, exist_ok=True)

    topic_q = urllib.parse.quote_plus(topic or "news")

    paths: List[str] = []
    target = max(6, count)

    # 1) Prefer existing images named like <topic>_N.jpg
    prefix = (topic or 'news').replace(' ', '_') + '_'
    existing = sorted([
        p for p in images_dir.glob(f"{prefix}*.jpg")
        if p.is_file()
    ], key=lambda p: p.stat().st_mtime)
    # Sort by numeric suffix if possible to maintain 1..N order
    def _num_suffix(p):
        name = p.stem
        try:
            return int(name.split('_')[-1])
        except Exception:
            return 10**9
    existing.sort(key=_num_suffix)
    for p in existing[:target]:
        paths.append(str(p))

    # 2) If not enough, try Pexels API
    next_idx = 1
    if existing:
        try:
            next_idx = max(_num_suffix(p) for p in existing) + 1
        except Exception:
            next_idx = len(existing) + 1

    remaining = target - len(paths)
    pexels_key = os.getenv("PEXELS_API_KEY", "").strip()
    if remaining > 0 and pexels_key:
        urls = _pexels_fetch_urls(topic, remaining, pexels_key)
        for url in urls:
            out_path = images_dir / f"{(topic or 'news').replace(' ', '_')}_{next_idx}.jpg"
            img = _download_image(url)
            if img is None:
                continue
            try:
                img.save(str(out_path), format="JPEG", quality=90)
                paths.append(str(out_path))
                next_idx += 1
            except Exception:
                continue

    # 3) If still not enough, download/generate more with Picsum and placeholders
    for i in range(len(paths), target):
        seed = random.randint(0, 999999)
        # Picsum seeded endpoint
        url = f"https://picsum.photos/seed/{topic_q}-{seed}/1280/720"
        out_path = images_dir / f"{(topic or 'news').replace(' ', '_')}_{next_idx}.jpg"
        img = _download_image(url)
        if img is None:
            # retry once with generic seed
            url2 = f"https://picsum.photos/seed/{seed}/1280/720"
            img = _download_image(url2)
        if img is None:
            img = _placeholder_image(topic, next_idx)
        try:
            img.save(str(out_path), format="JPEG", quality=88)
            paths.append(str(out_path))
        except Exception:
            # if save fails, still try to create a placeholder
            try:
                ph = _placeholder_image(topic, next_idx)
                ph.save(str(out_path), format="JPEG", quality=88)
                paths.append(str(out_path))
            except Exception:
                continue
        time.sleep(0.05)
        next_idx += 1

    # Backfill placeholders if somehow we created fewer than target
    i = next_idx - 1
    while len(paths) < target:
        i += 1
        out_path = images_dir / f"{(topic or 'news').replace(' ', '_')}_{i}.jpg"
        try:
            ph = _placeholder_image(topic, i)
            ph.save(str(out_path), format="JPEG", quality=88)
            paths.append(str(out_path))
        except Exception:
            break

    return paths[:target]