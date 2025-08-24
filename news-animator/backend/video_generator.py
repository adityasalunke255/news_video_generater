import os
import shutil
from typing import List, Optional, Callable

# Resolve ffmpeg path BEFORE importing moviepy so it picks it up
_ffmpeg_path = None

try:
    import imageio_ffmpeg  # type: ignore
    _ffmpeg_path = imageio_ffmpeg.get_ffmpeg_exe()
except Exception:
    _ffmpeg_path = None

if not _ffmpeg_path:
    _ffmpeg_path = os.environ.get("IMAGEIO_FFMPEG_EXE")
    # Validate provided env path
    if _ffmpeg_path and not os.path.isfile(_ffmpeg_path):
        print(f"[video_generator] Ignoring invalid IMAGEIO_FFMPEG_EXE: {_ffmpeg_path}")
        _ffmpeg_path = None

if not _ffmpeg_path:
    which = shutil.which("ffmpeg")
    if which:
        _ffmpeg_path = which

# Export for imageio-ffmpeg/MoviePy and change MoviePy settings explicitly
if _ffmpeg_path and os.path.isfile(_ffmpeg_path):
    os.environ["IMAGEIO_FFMPEG_EXE"] = _ffmpeg_path

from moviepy.config import change_settings  # type: ignore
if _ffmpeg_path and os.path.isfile(_ffmpeg_path):
    change_settings({"FFMPEG_BINARY": _ffmpeg_path})
else:
    # Fallback: force MoviePy to use imageio-ffmpeg auto-downloader
    try:
        import imageio_ffmpeg  # type: ignore
        auto_bin = imageio_ffmpeg.get_ffmpeg_exe()
        if os.path.isfile(auto_bin):
            os.environ["IMAGEIO_FFMPEG_EXE"] = auto_bin
            change_settings({"FFMPEG_BINARY": auto_bin})
        else:
            change_settings({"FFMPEG_BINARY": "ffmpeg-imageio"})
    except Exception:
        change_settings({"FFMPEG_BINARY": "ffmpeg-imageio"})

# Optional: tiny one-time debug so we know what path was chosen (safe: moviepy ignores prints)
try:
    chosen = os.environ.get("IMAGEIO_FFMPEG_EXE") or "ffmpeg-imageio"
    print(f"[video_generator] Using ffmpeg: {chosen}")
except Exception:
    pass

from moviepy.editor import (
    ImageClip,
    AudioFileClip,
    VideoFileClip,
    concatenate_videoclips,
    CompositeAudioClip,
    CompositeVideoClip,
)
from moviepy.video.fx import all as vfx  # transitions
import random
from typing import Tuple
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from proglog import ProgressBarLogger  # type: ignore

def _resolve_image_path(p: str) -> Optional[str]:
    """Resolve possibly relative/basename paths to existing files.
    Tries as-is, absolute, and inside generated_videos/topic_images.
    Returns a valid path or None if not found.
    """
    try:
        if not p:
            return None
        # Direct hit
        if os.path.isabs(p) and os.path.isfile(p):
            return p
        # Try as relative to cwd
        rel = os.path.abspath(p)
        if os.path.isfile(rel):
            return rel
        # Try topic_images by basename
        base = os.path.basename(p)
        candidate = os.path.abspath(os.path.join("generated_videos", "topic_images", base))
        if os.path.isfile(candidate):
            return candidate
        return None
    except Exception:
        return None

def compose_video(image_path: str, audio_path: str, output_path: str) -> str:
    audio = AudioFileClip(audio_path)
    duration = max(5, int(audio.duration))
    clip = ImageClip(image_path).set_duration(duration)
    clip = clip.set_audio(audio)
    clip.write_videofile(output_path, fps=24, codec="libx264", audio_codec="aac", verbose=False, logger=None)
    return output_path


def _ken_burns(img_path: str, seg: float, pan_dir: int, zoom_out: bool):
    base = ImageClip(img_path).set_duration(seg)
    # Randomized gentle zoom 1.03-1.18
    if zoom_out:
        start, end = 1.15, 1.03
    else:
        start, end = 1.03, 1.15
    zoomed = base.resize(lambda t: start + (end - start) * (t / seg))
    # Slight pan: translate x over time
    W, H = zoomed.size
    pan_px = int(0.06 * W)  # up to 6% width
    def pos_func(t):
        dx = int(pan_px * (t / seg)) * (1 if pan_dir > 0 else -1)
        return (dx, 0)
    return zoomed.set_position(pos_func)


def _wrap_text(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont, max_width: int) -> Tuple[int, int, str]:
    words = text.split()
    lines = []
    cur = ""
    for w in words:
        test = (cur + " " + w).strip()
        wsize = draw.textbbox((0, 0), test, font=font)
        if (wsize[2] - wsize[0]) <= max_width:
            cur = test
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    joined = "\n".join(lines)
    bbox = draw.multiline_textbbox((0, 0), joined, font=font, spacing=6)
    return bbox[2] - bbox[0], bbox[3] - bbox[1], joined


def _subtitle_clip(text: str, start: float, end: float, size: Tuple[int, int]):
    W, H = size
    pad = 24
    box_w = int(W * 0.86)
    box_h = int(H * 0.20)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    overlay = Image.new("RGBA", (box_w, box_h), (0, 0, 0, 150))
    ox = (W - box_w) // 2
    oy = H - box_h - 40
    img.paste(overlay, (ox, oy), overlay)
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("arial.ttf", 42)
    except Exception:
        font = ImageFont.load_default()
    max_text_width = box_w - pad * 2
    tw, th, wrapped = _wrap_text(draw, text, font, max_text_width)
    tx = ox + (box_w - tw) // 2
    ty = oy + (box_h - th) // 2
    draw.multiline_text((tx, ty), wrapped, font=font, fill=(255, 255, 255, 245), spacing=6)
    frame = np.array(img)
    clip = ImageClip(frame).set_start(start).set_duration(max(0.1, end - start))
    return clip


def compose_slideshow(
    image_paths: List[str],
    audio_path: str,
    output_path: str,
    segments: Optional[List[str]] = None,
    bgm_path: Optional[str] = None,
    progress_cb: Optional[Callable[[float], None]] = None,
) -> str:
    """Create a slideshow that strictly sequences through all images with smooth crossfades.
    Uses Ken Burns effect per image. B‑roll is disabled by default unless USE_BROLL=1.
    Total length is synchronized to the narration audio.
    """
    # Normalize list (keep order), skip nulls; do NOT deduplicate so identical names still create slots
    image_paths = [p for p in image_paths if p]

    print(f"[compose_slideshow] images_in={len(image_paths)} -> first='{image_paths[0]}'")
    try:
        print("[compose_slideshow] names=", ", ".join(os.path.basename(p) for p in image_paths))
    except Exception:
        pass

    if not image_paths:
        raise ValueError("compose_slideshow: no images provided")

    narration = AudioFileClip(audio_path)
    total = max(6.0, float(narration.duration))

    # If there are too many images for the audio length, downsample to fit
    try:
        min_seg = float(os.environ.get("MIN_IMAGE_SEG", "1.5"))
    except Exception:
        min_seg = 1.5
    if min_seg < 0.8:
        min_seg = 0.8
    max_slots_allowed = max(1, int(total // min_seg))
    if len(image_paths) > max_slots_allowed:
        # Uniformly sample indices to fit within capacity
        import numpy as _np
        sel_idx = _np.linspace(0, len(image_paths) - 1, num=max_slots_allowed)
        sel_idx = [int(round(x)) for x in sel_idx]
        image_paths = [image_paths[i] for i in sel_idx]
        print(f"[compose_slideshow] downsample images to {len(image_paths)} to fit audio (min_seg={min_seg}s)")

    # B‑roll discovery (opt-in via env)
    use_broll = os.environ.get("USE_BROLL", "0") == "1"
    broll = []
    if use_broll:
        broll_dir = os.path.join("generated_videos", "broll")
        try:
            if os.path.isdir(broll_dir):
                for name in os.listdir(broll_dir):
                    if name.lower().endswith(".mp4"):
                        path = os.path.join(broll_dir, name)
                        try:
                            broll.append(VideoFileClip(path))
                        except Exception as e:
                            print(f"[compose_slideshow] skip broll '{path}': {e}")
                            continue
        except Exception as e:
            print(f"[compose_slideshow] broll discovery failed: {e}")
            broll = []

    # Build structure: images only (and optionally interleave b‑roll every 2 images)
    structure = []
    for p in image_paths:
        rp = _resolve_image_path(p)
        if not rp:
            print(f"[compose_slideshow] skip missing image: {p}")
            continue
        structure.append(("img", rp))

    n_slots = len(structure)
    xfade = 0.8  # seconds of crossfade
    seg = max(2.2, (total + max(0, n_slots - 1) * xfade) / max(1, n_slots))
    print(f"[compose_slideshow] slots={n_slots}, seg={seg:.2f}s, total={total:.2f}s")

    # Build per-slot clips with fadein/fadeout, then concatenate with overlap
    clips = []
    for idx, item in enumerate(structure):
        try:
            if item[0] == "img":
                pan_dir = 1 if (idx % 2 == 0) else -1
                zoom_out = bool(idx % 3 == 0)
                c = _ken_burns(item[1], seg, pan_dir, zoom_out)
                print(f"[compose_slideshow] +img {idx}: {item[1]}")
            else:
                v: VideoFileClip = item[1]
                if v.duration > seg:
                    c = v.subclip(0, seg)
                else:
                    c = v.set_duration(seg)
                print(f"[compose_slideshow] +broll {idx}: duration={c.duration:.2f}")
            c = c.fx(vfx.fadein, xfade).fx(vfx.fadeout, xfade)
            clips.append(c)
        except Exception as e:
            print(f"[compose_slideshow] skip slot {idx} ({item[0]}): {e}")
            continue

    if not clips:
        print("[compose_slideshow] no clips built; fallback to single image")
        clips = [ImageClip(image_paths[0]).set_duration(total)]

    # Build explicit manual composite timeline with overlaps for guaranteed ordering
    t0 = 0.0
    laid = []
    for c in clips:
        laid.append(c.set_start(t0))
        t0 += max(0.0, seg - xfade)
    stitched = CompositeVideoClip(laid)

    # Limit to narration total
    try:
        if stitched.duration > total + 0.5:
            stitched = stitched.subclip(0, total)
    except Exception:
        pass

    base_video = stitched.set_duration(total)

    # Subtitles from segments (if provided)
    if segments:
        W, H = base_video.size
        per = total / max(1, len(segments))
        subs = []
        t = 0.0
        for s in segments:
            start = t
            end = min(total, t + per)
            subs.append(_subtitle_clip(s, start, end, (W, H)))
            t = end
        base_video = CompositeVideoClip([base_video, *subs]).set_duration(total)

    # Audio: narration + optional BGM ducked
    final_audio = narration
    if bgm_path and os.path.isfile(bgm_path):
        try:
            bgm = AudioFileClip(bgm_path).volumex(0.15)
            # Loop/trim bgm to total
            try:
                from moviepy.audio.fx import audio_loop  # type: ignore
                bgm = audio_loop.audio_loop(bgm, duration=total)
            except Exception:
                if bgm.duration < total:
                    # extend by concatenation coarse fallback
                    reps = int(total // max(1e-6, bgm.duration)) + 1
                    from moviepy.editor import concatenate_audioclips  # type: ignore
                    bgm = concatenate_audioclips([bgm] * reps).set_duration(total)
                else:
                    bgm = bgm.subclip(0, total)
            final_audio = CompositeAudioClip([bgm.set_end(total), narration.set_end(total)])
        except Exception as e:
            print(f"[compose_slideshow] bgm disabled due to error: {e}")
            final_audio = narration

    final = base_video.set_audio(final_audio).set_fps(24)

    # Hook encoder progress to optional callback via proglog
    logger = None
    if progress_cb is not None:
        class _EncoderLogger(ProgressBarLogger):  # moviepy uses proglog
            def __init__(self, cb):
                super().__init__()
                self._cb = cb
            def bars_callback(self, bar, attr, value, old_value=None):
                try:
                    # Prefer percentage if provided
                    if attr == 'percentage':
                        self._cb(float(value))
                        return
                    # Fallback: compute from index/total
                    if bar in self.bars:
                        b = self.bars[bar]
                        total = float(b.get('total') or 0) or None
                        if attr == 'index' and total:
                            pct = 100.0 * (float(value) / total)
                            self._cb(pct)
                except Exception:
                    pass
        logger = _EncoderLogger(progress_cb)
    final.write_videofile(
        output_path,
        fps=24,
        codec="libx264",
        audio_codec="aac",
        verbose=bool(progress_cb),
        logger=logger,
    )

    # Close b‑roll clips
    for v in broll:
        try:
            v.close()
        except Exception:
            pass
    return output_path