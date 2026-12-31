"""What Simba has learned about you. A plain file you can read, edit or delete."""
import difflib, json, re, threading
from pathlib import Path

FILE = Path.home() / ".simba_memory.json"
LOCK = threading.Lock()

def facts():
    try:
        return [str(f) for f in json.loads(FILE.read_text(encoding="utf-8"))["facts"]]
    except (OSError, ValueError, KeyError, TypeError):
        return []

def save(items):
    with LOCK:
        FILE.write_text(json.dumps({"facts": items}, indent=2, ensure_ascii=False), encoding="utf-8")

def parse(said):
    """'remember that ...' and friends. Returns a reply, or None."""
    m = re.fullmatch(r"remember (?:that )?(.+)", said, flags=re.I)
    if m:
        fact = m[1].strip()[:300]
        if fact not in facts():
            save((facts() + [fact])[-100:])
        return f"I'll remember that {fact}."
    low = said.lower()
    if low in ("what do you remember", "what have you learned", "what do you know about me"):
        return "\n".join(facts()) or "Nothing yet."
    if low in ("forget that", "forget the last thing"):
        items = facts()
        if not items:
            return "There is nothing to forget."
        save(items[:-1])
        return f"Forgotten: {items[-1]}"
    if low in ("forget everything", "forget all"):
        save([])
        return "I forgot everything you taught me."
    return None

COMMON = set("""the a an is are was were be to of in on at for and or not no yes it this that what when where who how why i you he
she we they my your me do does did have has with from by as if so up down out please open close""".split())


def sound(word):
    """A rough spelling of how a word sounds, so "date" and "test" look alike."""
    word = re.sub(r"[^a-z]", "", word.lower())
    for a, b in (("ph", "f"), ("th", "t"), ("sh", "s"), ("ch", "s"), ("ck", "k"), ("c", "k"), ("q", "k"), ("d", "t"), ("b", "p"),
                 ("g", "k"), ("z", "s"), ("v", "f"), ("x", "ks")):
        word = word.replace(a, b)
    return re.sub(r"(.)\1+", r"\1", word[:1] + re.sub(r"[aeiouyhw]", "", word[1:]))


def beats(word):
    """About how many syllables."""
    return max(1, len(re.findall(r"[aeiouy]+", re.sub(r"e$", "", word.lower()))))


def meant(heard, right):
    """Put the right word into a sentence that was misheard. None if no word is close enough."""
    words, right = heard.split(), right.strip(" .,!?")
    size, best = len(right.split()), (0.0, None, 0)
    for i, wide in ((i, w) for w in (size, size + 1) for i in range(len(words) - w + 1)):      # "note bad" is one word too many
        old = ("" if wide > size else " ").join(words[i:i + wide]).strip(" .,!?")
        if (wide == size and old.lower() == right.lower()) or (wide == size == 1 and old.lower() in COMMON):
            continue
        ratio = lambda a, b: difflib.SequenceMatcher(None, a, b).ratio()
        if wide > size and ratio(old.lower(), right.lower().replace(" ", "")) < .6:
            continue
        score = .45 * ratio(sound(old), sound(right)) + .25 * ratio(old.lower(), right.lower()) + \
            .3 * (1 if beats(old) == beats(right) else 0)
        if score > best[0]:
            best = (score, i, wide)
    if best[1] is None or best[0] < .5:
        return None
    i, wide = best[1:]
    last = words[i + wide - 1]
    end = last[len(last.rstrip(".,!?")):]
    return " ".join(words[:i] + [right + end] + words[i + wide:])


def lessons(heard, fixed):
    """What to remember from a correction, as (wrong, right).

    Names such as TrueNAS are remembered as words. Ordinary words are remembered only inside their
    sentence, because "test = date" would spoil every other sentence with "test" in it.
    """
    pairs = corrections(heard, fixed)
    names = [(w, r) for w, r in pairs if re.search(r"[A-Z0-9]", r[1:]) or (r[:1].isupper() and not fixed.startswith(r))]
    if names or not pairs:
        return names
    whole = lambda text: text.strip(" .,!?").lower()
    return [(whole(heard), whole(fixed))] if 2 <= len(heard.split()) <= 8 and "=" not in heard + fixed else []


def corrections(heard, fixed):
    """Small word fixes you made, as (wrong, right) pairs."""
    a, b = heard.split(), fixed.split()
    clean = lambda words: " ".join(words).strip(" .,!?").strip()
    match = difflib.SequenceMatcher(None, [w.lower() for w in a], [w.lower() for w in b])
    if match.ratio() < 0.5:
        return []                     # you rewrote the sentence: nothing to learn
    pairs = []
    for op, i1, i2, j1, j2 in match.get_opcodes():
        if op == "replace" and 1 <= i2 - i1 <= 3 and 1 <= j2 - j1 <= 3:
            wrong, right = clean(a[i1:i2]), clean(b[j1:j2])
            if len(wrong) >= 3 and right and "=" not in wrong + right:
                pairs.append((wrong.lower(), right))
    return pairs
