from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from pathlib import Path
from backend.news_fetcher import fetch_news
from backend.script_generator import summarize_articles
from backend.image_generator import generate_cover_image, fetch_topic_images
from backend.voiceover import synthesize_voiceover
from backend.video_generator import compose_video, compose_slideshow
from backend.broll_fetcher import fetch_pexels_broll_videos
import logging
import traceback
from fastapi.responses import JSONResponse, FileResponse, HTMLResponse
import uuid
import threading
import time
from typing import Dict, Any, List
from fastapi.staticfiles import StaticFiles
import subprocess
import imageio_ffmpeg
import os
import shutil
from dotenv import load_dotenv

# Load .env so API keys are available
load_dotenv()

# ----- App setup -----
app = FastAPI(title="News Animator Backend")

# Allow React dev server
app.add_middleware(
    CORSMiddleware,
    # Allow any origin so we can open frontend over file:// or simple http server
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("news-animator")

# Try to locate a bundled ffmpeg via imageio-ffmpeg to avoid system install
_ffmpeg_path = None
_ffmpeg_init_error: str | None = None

def _ensure_ffmpeg_path() -> None:
    global _ffmpeg_path, _ffmpeg_init_error
    if _ffmpeg_path and os.path.isfile(_ffmpeg_path):
        return
    # 1) Respect explicit env override
    env_path = os.environ.get("IMAGEIO_FFMPEG_EXE")
    if env_path and os.path.isfile(env_path):
        _ffmpeg_path = env_path
        return
    try:
        # 2) Try to get bundled/system-resolved binary
        path = imageio_ffmpeg.get_ffmpeg_exe()
        if path and os.path.isfile(path):
            _ffmpeg_path = path
            return
    except Exception as e:
        _ffmpeg_init_error = f"get_ffmpeg_exe failed: {e}"
    # 3) Fall back to system ffmpeg if available in PATH
    which = shutil.which("ffmpeg")
    if which:
        _ffmpeg_path = which
        return
    # leave as None; caller will handle


def _ffmpeg_cmd() -> List[str]:
    """Return a list representing the ffmpeg command to run.
    Prefers bundled binary when available; falls back to system.
    """
    _ensure_ffmpeg_path()
    return [_ffmpeg_path] if _ffmpeg_path else ["ffmpeg"]

# ----- In-memory job store -----
JOBS: Dict[str, Dict[str, Any]] = {}
JOB_TTL_SECONDS = 6 * 3600  # keep finished jobs for 6 hours

# ----- Static media (serve generated videos) -----
media_dir = Path("generated_videos")
media_dir.mkdir(parents=True, exist_ok=True)
app.mount("/media", StaticFiles(directory=str(media_dir)), name="media")

# Thumbnails dir
thumbs_dir = Path("generated_thumbs")
thumbs_dir.mkdir(parents=True, exist_ok=True)
app.mount("/thumbs", StaticFiles(directory=str(thumbs_dir)), name="thumbs")

# ----- Schemas -----
class GenerateRequest(BaseModel):
    category: str

class StartJobRequest(BaseModel):
    category: str

# ----- Health check -----
@app.get("/health")
def health():
    info: Dict[str, Any] = {"status": "ok"}
    # ffmpeg
    try:
        cmd = _ffmpeg_cmd() + ["-version"]
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=5)
        if out.returncode == 0 and out.stdout:
            first = out.stdout.splitlines()[0]
            info["ffmpeg"] = first
            info["ffmpeg_path"] = _ffmpeg_path or "system PATH"
        else:
            info["ffmpeg"] = f"not available (code {out.returncode})"
            info["ffmpeg_path"] = _ffmpeg_path or "system PATH"
            if _ffmpeg_init_error:
                info["ffmpeg_error"] = _ffmpeg_init_error
    except Exception as e:
        info["ffmpeg"] = f"error: {e}"
        info["ffmpeg_path"] = _ffmpeg_path or "system PATH"
        if _ffmpeg_init_error:
            info["ffmpeg_error"] = _ffmpeg_init_error
    # pillow
    try:
        import PIL
        info["pillow"] = getattr(PIL, "__version__", "unknown")
    except Exception as e:
        info["pillow"] = f"error: {e}"

    # pyttsx3 voices
    try:
        import pyttsx3
        eng = pyttsx3.init()
        voices = eng.getProperty('voices') or []
        info["pyttsx3_voices_count"] = len(voices)
        info["pyttsx3_voices"] = [getattr(v, 'name', 'unknown') for v in voices[:5]]
    except Exception as e:
        info["pyttsx3"] = f"error: {e}"

    return info

# ----- Background janitor for job TTL -----
_janitor_started = False

def _janitor_loop():
    while True:
        try:
            now = time.time()
            to_del = []
            for jid, job in list(JOBS.items()):
                status = job.get("status")
                created = job.get("created_at", 0)
                finished = job.get("finished_at", job.get("updated_at", created))
                age = now - (finished or created)
                if status in ("completed", "failed", "canceled") and age > JOB_TTL_SECONDS:
                    to_del.append(jid)
                # hard cap: prune very old items regardless of status (>24h)
                if now - created > 24 * 3600:
                    to_del.append(jid)
            for jid in set(to_del):
                JOBS.pop(jid, None)
        except Exception as e:
            logger.warning("janitor error: %s", e)
        time.sleep(60)

# start janitor thread once at import
if not _janitor_started:
    t = threading.Thread(target=_janitor_loop, daemon=True)
    t.start()
    _janitor_started = True

# ----- Routes -----
@app.get("/", response_class=HTMLResponse)
def home():
    """Serve a minimal static UI from backend/index.html."""
    index_path = Path(__file__).with_name("index.html")
    try:
        return index_path.read_text(encoding="utf-8")
    except Exception:
        return "<h1>News Animator</h1><p>index.html not found.</p>"

@app.get("/ping")
def ping():
    return {"status": "ok", "service": "news-animator"}

@app.post("/generate-news-video")
def generate_news_video(req: GenerateRequest):
    try:
        logger.info("Starting generation for category=%s", req.category)
        # Pipeline: fetch -> summarize -> image -> tts -> compose
        articles = fetch_news(req.category)
        logger.info("Fetched %d articles", len(articles))
        script = summarize_articles(articles)
        logger.info("Script length=%d chars", len(script))
        # Derive segments (one per line)
        segments = [ln.strip() for ln in (script or "").splitlines() if ln.strip()]
        # Voiceover first (so we know total duration)
        audio_path = synthesize_voiceover(script)
        logger.info("Audio at %s", audio_path)

        out_dir = Path("generated_videos")
        out_dir.mkdir(parents=True, exist_ok=True)
        safe_name = (req.category or "news").replace(" ", "_")
        # unique filename by timestamp
        stamp = time.strftime("%Y%m%d-%H%M%S")
        filename = f"{safe_name}-{stamp}.mp4"
        output_path = str(out_dir / filename)
        output_url = f"/media/{filename}"

        # Optionally fetch B‑roll if PEXELS_API_KEY is present
        try:
            if os.environ.get("PEXELS_API_KEY"):
                fetched = fetch_pexels_broll_videos(req.category, count=4)
                logger.info("Fetched %d B-roll clips", len(fetched))
        except Exception:
            logger.info("B-roll fetch skipped/failed")

        try:
            image_paths = fetch_topic_images(req.category, count=15)
        except Exception:
            image_paths = []

        # Guarantee a slideshow like async: backfill to at least 6 using cover if needed
        if len(image_paths) < 6:
            cover_path = generate_cover_image(req.category)
            image_paths = image_paths + [cover_path] * (6 - len(image_paths))

        # Optional background music path via env
        bgm_path = os.environ.get("BGM_PATH")
        logger.info("Building slideshow with %d images", len(image_paths))
        compose_slideshow(image_paths, audio_path, output_path, segments=segments, bgm_path=bgm_path)

        logger.info("Video written to %s", output_path)

        return {
            "message": "video generated",
            "category": req.category,
            "output": output_path,
            "output_url": output_url,
            "articles_used": len(articles),
        }
    except Exception as e:
        tb = traceback.format_exc()
        logger.error("Generation failed: %s\n%s", e, tb)
        return JSONResponse(status_code=500, content={
            "error": str(e),
            "trace": tb,
        })


def _run_generate_job(job_id: str, category: str):
    try:
        def canceled() -> bool:
            return JOBS.get(job_id, {}).get("status") == "canceled"

        if canceled():
            return
        JOBS[job_id].update(status="running", progress=5, message="Fetching news", updated_at=time.time())
        articles = fetch_news(category)
        if canceled():
            JOBS[job_id].update(status="canceled", message="Canceled", updated_at=time.time())
            return
        JOBS[job_id].update(progress=15, message=f"Fetched {len(articles)} articles", updated_at=time.time())

        script = summarize_articles(articles)
        if canceled():
            JOBS[job_id].update(status="canceled", message="Canceled", updated_at=time.time())
            return
        JOBS[job_id].update(progress=35, message="Summarized script", updated_at=time.time())
        segments = [ln.strip() for ln in (script or "").splitlines() if ln.strip()]

        audio_path = synthesize_voiceover(script)
        if canceled():
            JOBS[job_id].update(status="canceled", message="Canceled", updated_at=time.time())
            return
        JOBS[job_id].update(progress=55, message="Voiceover synthesized", audio=audio_path, updated_at=time.time())

        # Optionally fetch B‑roll if PEXELS_API_KEY is present
        try:
            if os.environ.get("PEXELS_API_KEY"):
                fetched = fetch_pexels_broll_videos(category, count=4)
                logger.info("Fetched %d B-roll clips", len(fetched))
        except Exception:
            logger.info("B-roll fetch skipped/failed")

        try:
            images = fetch_topic_images(category, count=15)
        except Exception:
            images = []
        if canceled():
            JOBS[job_id].update(status="canceled", message="Canceled", updated_at=time.time())
            return
        JOBS[job_id].update(progress=70, message=f"Images fetched: {len(images)}", updated_at=time.time())

        # Guarantee a slideshow: if too few, try again with placeholders via fetch_topic_images
        if len(images) < 3:
            try:
                more = fetch_topic_images(category, count=8)
            except Exception:
                more = []
            # merge unique paths
            existing = set(images)
            images.extend([p for p in more if p not in existing])
            JOBS[job_id].update(progress=72, message=f"Images prepared: {len(images)}", updated_at=time.time())

        # Prepare output file paths
        out_dir = Path("generated_videos")
        out_dir.mkdir(parents=True, exist_ok=True)
        safe_name = (category or "news").replace(" ", "_")
        # unique by job_id prefix
        filename = f"{safe_name}-{job_id[:8]}.mp4"
        output_path = str(out_dir / filename)
        output_url = f"/media/{filename}"

        # Always compose a slideshow using whatever images we have; backfill to at least 6 using cover
        if len(images) < 6:
            cover_path = generate_cover_image(category)
            # repeat cover to reach 6
            images = images + [cover_path] * (6 - len(images))
        try:
            print(f"[job {job_id}] images passed to compose_slideshow: {len(images)}")
            print("[job images] names:", ", ".join(os.path.basename(p) for p in images))
        except Exception:
            pass
        JOBS[job_id].update(progress=80, message=f"Composing slideshow with {len(images)} images", updated_at=time.time())
        if canceled():
            JOBS[job_id].update(status="canceled", message="Canceled", updated_at=time.time())
            return
        # Optional background music path via env
        bgm_path = os.environ.get("BGM_PATH")
        def _cb(pct: float):
            # Map 0-100 from encoder to 80-99 overall
            pct = max(0.0, min(100.0, float(pct)))
            overall = 80 + int(19 * (pct / 100.0))
            JOBS[job_id].update(progress=overall, message=f"Encoding… {overall}%", updated_at=time.time())
        compose_slideshow(images, audio_path, output_path, segments=segments, bgm_path=bgm_path, progress_cb=_cb)

        JOBS[job_id].update(status="completed", progress=100, message="Done", output=output_path, output_url=output_url, updated_at=time.time(), finished_at=time.time())
    except Exception as e:
        tb = traceback.format_exc()
        JOBS[job_id].update(status="failed", progress=100, message=str(e), error=str(e), trace=tb, updated_at=time.time(), finished_at=time.time())


@app.post("/generate-news-video-async")
def start_generate_async(req: StartJobRequest):
    # Dedupe: return existing running/queued job for same category (last 10 minutes)
    now = time.time()
    for j in JOBS.values():
        if j.get("category") == req.category and j.get("status") in ("queued", "running") and (now - j.get("created_at", now)) < 600:
            return {"job_id": j["id"], "status": j.get("status"), "progress": j.get("progress", 0), "reused": True}

    job_id = str(uuid.uuid4())
    JOBS[job_id] = {
        "id": job_id,
        "status": "queued",
        "progress": 0,
        "message": "Queued",
        "category": req.category,
        "created_at": now,
        "updated_at": now,
    }
    t = threading.Thread(target=_run_generate_job, args=(job_id, req.category), daemon=True)
    t.start()
    return {"job_id": job_id, "status": JOBS[job_id]["status"], "progress": 0}


@app.get("/status/{job_id}")
def get_status(job_id: str):
    job = JOBS.get(job_id)
    if not job:
        return JSONResponse(status_code=404, content={"error": "job not found"})
    return job


@app.get("/jobs")
def list_jobs():
    # Return latest 50
    items = list(JOBS.values())
    items.sort(key=lambda j: j.get("created_at", 0), reverse=True)
    return items[:50]


@app.post("/cancel/{job_id}")
def cancel_job(job_id: str):
    job = JOBS.get(job_id)
    if not job:
        return JSONResponse(status_code=404, content={"error": "job not found"})
    if job.get("status") in ("completed", "failed", "canceled"):
        return {"status": job.get("status"), "message": "Job already finished"}
    job.update(status="canceled", message="Canceled by user", updated_at=time.time(), finished_at=time.time())
    return {"status": "canceled"}


@app.post("/jobs/clear")
def jobs_clear():
    """Remove finished jobs immediately and return count removed."""
    removed = 0
    for jid in list(JOBS.keys()):
        st = JOBS[jid].get("status")
        if st in ("completed", "failed", "canceled"):
            JOBS.pop(jid, None)
            removed += 1
    return {"removed": removed}


@app.get("/media-list")
def media_list() -> List[Dict[str, Any]]:
    files = []
    for p in sorted(media_dir.glob("*.mp4"), key=lambda x: x.stat().st_mtime, reverse=True):
        files.append({
            "name": p.name,
            "size": p.stat().st_size,
            "modified": p.stat().st_mtime,
            "url": f"/media/{p.name}",
            "thumbnail": f"/thumbnail/{p.name}",
        })
    return files


@app.get("/thumbnail/{video_name}")
def thumbnail(video_name: str):
    """Generate (if needed) and return a JPEG thumbnail for the given video name.
    Extracts a frame at ~1s using ffmpeg.
    """
    src = media_dir / video_name
    if not src.exists():
        return JSONResponse(status_code=404, content={"error": "video not found"})
    thumb_name = f"{Path(video_name).stem}.jpg"
    dst = thumbs_dir / thumb_name
    if not dst.exists() or dst.stat().st_mtime < src.stat().st_mtime:
        try:
            # -y overwrite, -ss 1 seek, -frames:v 1 one frame, -q:v 2 good quality
            cmd = _ffmpeg_cmd() + [
                "-y", "-ss", "1", "-i", str(src), "-frames:v", "1", "-q:v", "2", str(dst)
            ]
            subprocess.run(cmd, check=True, capture_output=True)
        except Exception as e:
            logger.warning("thumbnail generation failed for %s: %s (path=%s)", video_name, e, _ffmpeg_path)
            return JSONResponse(status_code=500, content={"error": "thumbnail generation failed"})
    return FileResponse(str(dst), media_type="image/jpeg")