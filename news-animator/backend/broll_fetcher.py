import os
import io
import requests
from pathlib import Path
from typing import List

BROLL_DIR = Path("generated_videos") / "broll"


def fetch_pexels_broll_videos(topic: str, count: int = 4) -> List[str]:
    """Fetch short B‑roll videos from Pexels Video API.
    Requires env PEXELS_API_KEY. Saves MP4s into generated_videos/broll and returns paths.
    """
    api_key = os.environ.get("PEXELS_API_KEY")
    if not api_key:
        return []

    BROLL_DIR.mkdir(parents=True, exist_ok=True)
    q = topic or "news"
    try:
        resp = requests.get(
            "https://api.pexels.com/videos/search",
            headers={"Authorization": api_key},
            params={"query": q, "per_page": max(1, min(count, 10)), "orientation": "landscape"},
            timeout=20,
        )
        resp.raise_for_status()
        data = resp.json()
    except Exception:
        return []

    saved: List[str] = []
    for idx, v in enumerate(data.get("videos", [])):
        try:
            files = v.get("video_files", [])
            # Prefer 720p or nearest lower
            files = sorted(files, key=lambda f: (abs((f.get("height") or 0) - 720), f.get("file_size") or 1e12))
            if not files:
                continue
            url = files[0].get("link")
            if not url:
                continue
            name = f"{(q or 'news').replace(' ', '_')}_{idx+1}.mp4"
            out_path = BROLL_DIR / name
            # stream download
            with requests.get(url, stream=True, timeout=30) as r:
                r.raise_for_status()
                with open(out_path, "wb") as f:
                    for chunk in r.iter_content(chunk_size=1024 * 256):
                        if chunk:
                            f.write(chunk)
            if out_path.exists() and out_path.stat().st_size > 0:
                saved.append(str(out_path))
        except Exception:
            continue
        if len(saved) >= count:
            break
    return saved
