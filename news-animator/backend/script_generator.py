


from typing import List, Dict
import os
import requests

# --- Local pre-summary (deterministic) ---
def _baseline_summary(articles: List[Dict[str, str]]) -> str:
    if not articles:
        return "No articles available to summarize."
    lines = []
    for i, a in enumerate(articles[:8], start=1):
        title = (a.get("title") or "").strip()
        summary = (a.get("summary") or "").replace("\n", " ").strip()
        summary = summary[:500] + ("..." if len(summary) > 500 else "")
        lines.append(f"Segment {i}: {title}. {summary}")
    return "\n".join(lines)


# --- DeepSeek refinement ---
DEEPSEEK_ENDPOINT = "https://api.deepseek.com/v1/chat/completions"
DEEPSEEK_MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")

_DEEPSEEK_SENTINELS = {402, 403, 429}

def _refine_with_deepseek(pre_summary: str, api_key: str) -> str:
    """Use DeepSeek to rewrite and check originality. Instruct it to return JSON."""
    system = (
        "You are a precise news script editor. Rewrite the provided multi-segment news "
        "summary into a concise, engaging English voiceover script with 4-8 short segments. "
        "Keep facts, avoid hallucinations, keep each segment <= 2 sentences, remove redundancy. "
        "Also assess originality and paraphrase to avoid common phrasing."
    )
    # Ask for structured JSON to parse
    user = (
        "Return STRICT JSON with keys: script (string, segments separated by\\n), "
        "originality_score (0..1 float), and safe (boolean indicating original enough).\n\n"
        f"=== INPUT ===\n{pre_summary}"
    )
    payload = {
        "model": DEEPSEEK_MODEL,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "temperature": 0.4,
        "response_format": {"type": "json_object"},
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    r = requests.post(DEEPSEEK_ENDPOINT, json=payload, headers=headers, timeout=45)
    # Robustly detect billing/permission/rate-limit and signal caller
    if r.status_code in _DEEPSEEK_SENTINELS:
        raise RuntimeError(f"DEEPSEEK_STATUS_{r.status_code}")
    r.raise_for_status()
    data = r.json()
    try:
        content = data["choices"][0]["message"]["content"].strip()
    except Exception as e:
        raise RuntimeError(f"DeepSeek response missing content: {e}")
    try:
        obj = requests.utils.json.loads(content)
    except Exception:
        # try Python json
        import json as _json
        obj = _json.loads(content)
    script = (obj.get("script") or "").strip()
    if not script:
        raise RuntimeError("DeepSeek returned empty script")
    # Originality gate (enforce)
    safe = bool(obj.get("safe", True))
    score = float(obj.get("originality_score", 0.7))
    if not safe or score < 0.6:
        raise RuntimeError("DEEPSEEK_ORIGINALITY_FAIL")
    return script


# --- Gemini refinement ---
GEMINI_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-flash:generateContent"

def _refine_with_gemini(pre_summary: str, api_key: str) -> str:
    system = (
        "You are a news script editor. Rewrite the provided multi-segment news "
        "summary into a concise, engaging voiceover script with 4-8 short segments. "
        "Keep facts, avoid hallucinations, keep each segment <= 2 sentences. "
        "Return plain text with each segment on a new line."
    )
    payload = {
        "contents": [
            {"role": "user", "parts": [{"text": f"{system}\n\n=== INPUT ===\n{pre_summary}"}]}
        ]
    }
    params = {"key": api_key}
    headers = {"Content-Type": "application/json"}
    r = requests.post(GEMINI_ENDPOINT, params=params, json=payload, headers=headers, timeout=30)
    r.raise_for_status()
    data = r.json()
    try:
        candidates = data.get("candidates", [])
        parts = candidates[0]["content"]["parts"]
        text = "".join(p.get("text", "") for p in parts)
        text = text.strip()
        if not text:
            raise ValueError("empty response")
        return text
    except Exception as e:
        raise RuntimeError(f"Gemini parse error: {e}")


def summarize_articles(articles: List[Dict[str, str]]) -> str:
    """Generate a refined script using API keys. Prefer DeepSeek; fall back to Gemini
    when DeepSeek fails (billing, rate limit, originality, or other errors).
    If no provider succeeds, raise to block TTS."""
    pre = _baseline_summary(articles)

    deepseek_key = os.getenv("DEEPSEEK_API_KEY", "").strip()
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()

    # Try DeepSeek first
    if deepseek_key:
        try:
            script = _refine_with_deepseek(pre, deepseek_key)
            print("[script] provider=deepseek")
            return script
        except Exception as e:
            # Any DeepSeek failure -> try Gemini if available
            if gemini_key:
                try:
                    script = _refine_with_gemini(pre, gemini_key)
                    print("[script] provider=gemini (fallback from deepseek)")
                    return script
                except Exception as e2:
                    raise RuntimeError(f"Refinement failed: DeepSeek-> {str(e)}; Gemini-> {str(e2)}")
            # No Gemini available
            raise RuntimeError(f"Refinement failed: DeepSeek-> {str(e)}")

    # If DeepSeek not configured, try Gemini
    if gemini_key:
        print("[script] provider=gemini")
        return _refine_with_gemini(pre, gemini_key)

    raise RuntimeError(
        "Script refinement requires an API key (set DEEPSEEK_API_KEY or GEMINI_API_KEY)."
    )