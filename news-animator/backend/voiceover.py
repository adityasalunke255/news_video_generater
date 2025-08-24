from pathlib import Path
import pyttsx3
import wave
import struct
import time
import re
import tempfile
from typing import List
from pydub import AudioSegment

OUTPUT_DIR = Path("generated_videos")


def _pick_female_voice(engine: pyttsx3.Engine):
    try:
        voices = engine.getProperty("voices")
        # Prefer common female voices on Windows (e.g., Zira)
        for v in voices:
            name = (getattr(v, "name", "") or "").lower()
            gender = (getattr(v, "gender", "") or "").lower()
            if "female" in gender or "zira" in name or "aria" in name:
                return v.id
        # Fallback: first voice
        return voices[0].id if voices else None
    except Exception:
        return None


def _write_silent_wav(path: Path, duration_sec: float = 6.0, rate: int = 22050):
    """Create a mono 16-bit PCM WAV file containing silence."""
    n_frames = int(duration_sec * rate)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), 'wb') as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)  # 16-bit
        wf.setframerate(rate)
        silence_frame = struct.pack('<h', 0)
        wf.writeframes(silence_frame * n_frames)


def _split_for_tts(text: str) -> List[str]:
    """Split text into short sentences/lines for better prosody."""
    if not text:
        return ["No content available."]
    # Preserve existing lines as segments, and further split by punctuation.
    parts: List[str] = []
    for line in (text or "").splitlines():
        line = line.strip()
        if not line:
            continue
        # Split by sentence boundaries, keep concise chunks
        chunks = re.split(r"(?<=[.!?])\s+", line)
        for c in chunks:
            c = c.strip()
            if not c:
                continue
            parts.append(c)
    # Limit overly long chunks
    cleaned = []
    for p in parts:
        if len(p) > 400:
            # soft wrap long sentences
            cleaned.extend([p[i:i+300] for i in range(0, len(p), 300)])
        else:
            cleaned.append(p)
    return cleaned or ["No content available."]


def synthesize_voiceover(text: str) -> str:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    wav_path = OUTPUT_DIR / "narration.wav"

    # Enhanced local TTS: synthesize per-sentence and stitch with short silences
    try:
        engine = pyttsx3.init()
        vid = _pick_female_voice(engine)
        if vid:
            try:
                engine.setProperty("voice", vid)
            except Exception:
                pass
        try:
            engine.setProperty("rate", 150)  # slightly slower for clarity
        except Exception:
            pass
        try:
            engine.setProperty("volume", 1.0)
        except Exception:
            pass

        segments = _split_for_tts(text)
        tmp_files: List[Path] = []
        with tempfile.TemporaryDirectory() as td:
            # Queue saves for each segment
            for i, seg in enumerate(segments):
                fp = Path(td) / f"seg_{i}.wav"
                tmp_files.append(fp)
                engine.save_to_file(seg, str(fp))
            engine.runAndWait()

            # Load and concatenate with ~200ms pauses
            silence = AudioSegment.silent(duration=200)
            out = AudioSegment.silent(duration=50)
            for fp in tmp_files:
                try:
                    audio = AudioSegment.from_file(fp)
                    out += audio + silence
                except Exception:
                    continue
            # Ensure non-empty
            if len(out) < 300:
                raise RuntimeError("empty TTS output")
            out.export(str(wav_path), format="wav")
            if wav_path.exists() and wav_path.stat().st_size > 1024:
                return str(wav_path)
    except Exception:
        # fall through to online fallback
        pass

    # Online fallback with gTTS (if installed). Produces MP3 which MoviePy can read.
    try:
        from gtts import gTTS  # type: ignore
        mp3_path = OUTPUT_DIR / "narration.mp3"
        tts = gTTS(text=text or "No content available.", lang="en")
        tts.save(str(mp3_path))
        if mp3_path.exists() and mp3_path.stat().st_size > 0:
            return str(mp3_path)
    except Exception:
        # Ignore if gTTS or network unavailable
        pass

    # Last resort: non-empty silent WAV so durations work
    try:
        _write_silent_wav(wav_path, duration_sec=6.0)
    except Exception:
        pass
    return str(wav_path)