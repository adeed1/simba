"""Turn technical errors into plain words, with a way to fix them."""

def friendly(message):
    """Returns (what Simba says, action) where action is None, "brains", "listening" or "local"."""
    low = str(message).lower()
    if low.startswith("voice engine"):
        name = str(message)[13:].split(":")[0]
        why = ("I need the key" if "key first" in low else "the key was refused" if "error 401" in low or "error 403" in low
               else "the credits are used up" if "quota" in low or "error 402" in low or "error 429" in low
               else "I can't reach it" if "unreachable" in low else "it did not work")
        return f"Sorry, {name}: {why}. I'm using Piper for now. Shall I open Settings?", "voice"
    if low.startswith("cloud listening"):
        name = "Gemini" if "gemini" in low or "generativelanguage" in low else "Groq" if "groq" in low else "the cloud"
        if "key first" not in low and "error 401" not in low and "error 403" not in low:
            why = "the free limit is used up" if "error 429" in low else "I can't reach it"
            return f"Using this PC for a few minutes: {why}.", None
    service = "Gemini" if ("gemini" in low or "generativelanguage" in low) else "Groq" if "groq" in low else "the service"
    if "key first" in low:
        return f"Sorry, I need your {service} key. Shall I open Settings?", "brains"
    if "error 401" in low or "error 403" in low or "api key not valid" in low:
        return f"Sorry, {service} refused the key. Shall I open Settings?", "brains"
    if "error 429" in low:
        return f"Sorry, the limit for {service} is used up. Try later, or switch in Settings.", None
    if "error 404" in low:
        return "Sorry, that model name wasn't found. Shall I open Settings?", "brains"
    if any(w in low for w in ("urlopen", "getaddrinfo", "timed out", "connection", "unreachable")):
        return f"Sorry, I can't reach {service}. Please check your internet.", None
    if "microphone" in low or "silent" in low:
        return "Sorry, I can't hear your microphone. Shall I open Settings?", "listening"
    return None, None
