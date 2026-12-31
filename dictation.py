"""Turn speech into clean text with local Whisper, Groq or Gemini."""
import base64, io, json, re, urllib.error, urllib.request, uuid, wave
import numpy as np

# "stop dictation" at the end of what you said, however it was punctuated
STOP = re.compile(r"[\s,.;:!?-]*\b(?:(?:(?:hey |ok )?simba[\s,.!]*)?(?:stop|end|finish)[\s,]+(?:(?:the|my)\s+)?"
                  r"(?:dictation|dictating|typing|taking notes|note taking|notes)|(?:hey )?simba[\s,.!]+stop)"
                  r"[\s.!?]*$", re.I)

def apply_words(text, words):
    for said, written in word_list(words):
        text = re.sub(rf"(?<!\w){re.escape(said)}(?!\w)", lambda _m, w=written: w, text, flags=re.I)
    return text

ENGINES = {"windows": "Windows voice typing (Win+H)", "local": "Local Whisper (private, offline)",
           "groq": "Groq Whisper (fast, cloud)", "gemini": "Gemini (cloud)"}

def wav_bytes(audio):
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
        w.writeframes((np.clip(audio, -1, 1) * 32767).astype(np.int16).tobytes())
    return out.getvalue()

def find_brain(cfg, host):
    for b in cfg.get("brains", []):
        if host in b.get("url", "") and b.get("key"):
            return b
    name = "Groq" if "groq" in host else "Gemini"
    raise RuntimeError(f"Add your {name} key first: Settings, Brains.")

def _send(request):
    try:
        with urllib.request.urlopen(request, timeout=90) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"error {e.code}: {e.read().decode(errors='replace')[:200]}") from None

def groq(audio, cfg):
    key = find_brain(cfg, "api.groq.com")["key"]
    boundary = uuid.uuid4().hex
    parts = [f'--{boundary}\r\nContent-Disposition: form-data; name="{n}"\r\n\r\n{v}\r\n'.encode()
             for n, v in (("model", "whisper-large-v3-turbo"), ("language", "en"))]
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="a.wav"\r\n'
                 'Content-Type: audio/wav\r\n\r\n'.encode() + wav_bytes(audio) + b"\r\n")
    body = b"".join(parts) + f"--{boundary}--\r\n".encode()
    return _send(urllib.request.Request(
        "https://api.groq.com/openai/v1/audio/transcriptions", data=body,
        headers={"Authorization": "Bearer " + key, "User-Agent": "SimbaMascot/1.0",
                 "Content-Type": f"multipart/form-data; boundary={boundary}"}))["text"].strip()

def gemini(audio, cfg):
    brain = find_brain(cfg, "generativelanguage.googleapis.com")
    body = {"contents": [{"parts": [
        {"text": "Transcribe this speech exactly. Reply with the transcript only. If there is no speech, reply with nothing."},
        {"inline_data": {"mime_type": "audio/wav", "data": base64.b64encode(wav_bytes(audio)).decode()}}]}]}
    reply = _send(urllib.request.Request(
        f"https://generativelanguage.googleapis.com/v1beta/models/{brain['model']}:generateContent",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "x-goog-api-key": brain["key"]}))
    parts = reply["candidates"][0].get("content", {}).get("parts", [])
    return "".join(p.get("text", "") for p in parts).strip()

PUNCTUATION = [("new paragraph", "\n\n"), ("new line", "\n"), ("full stop", "."), ("question mark", "?"),
               ("exclamation mark", "!"), ("comma", ","), ("colon", ":")]

def word_list(text):
    """Lines like  true nas = TrueNAS"""
    pairs = (line.split("=", 1) for line in text.splitlines() if "=" in line)
    return [(a.strip(), b.strip().replace("\\n", "\n")) for a, b in pairs if a.strip()]

def tidy(text, words=""):
    """Remove um and uh, apply spoken punctuation and your own word list."""
    text = re.sub(r"\b(?:um+|uh+|erm+|hmm+)\b[,.]?\s*", "", text, flags=re.I)
    for said, mark in PUNCTUATION:
        text = re.sub(rf"[ ,.]*\b{said}\b[ ,.?!]*", mark.replace("\\", "\\\\") + ("" if "\n" in mark else " "),
                      text, flags=re.I)
    text = apply_words(text, words)
    text = re.sub(r"[ \t]*\n[ \t]*", "\n", text)
    return re.sub(r"[ \t]+", " ", text).strip(" \t")
