"""Human-like timing + mouse actions. All pauses are randomized.

Mouse movement follows a quadratic Bezier curve with easing and occasional
micro-pause, which reads much more human than a straight jump. Typing uses
per-character delays with occasional hesitation. Every sleep is randomized.
"""
import random
import time


def uniform(a, b):
    return random.uniform(a, b)


def sleep(a, b):
    """Sleep a random duration between a and b seconds."""
    time.sleep(random.uniform(a, b))


def reading_delay_seconds(text, cps_range=(14, 22)):
    """Simulate reading time: chars / chars-per-second + jitter. Capped."""
    n = len(text or "")
    cps = random.uniform(*cps_range)
    base = n / max(cps, 1)
    # humans skim long chats; compress with sqrt-ish curve
    base = min(base, 8 + (base ** 0.7))
    return max(3.0, min(base + random.uniform(1.0, 4.0), 45.0))


# ---- casual human writing style for typed justifications --------------------
_SHORT_FORMS = [
    (r"\bbecause\b", ["bc", "cuz", "bcz"]),
    (r"\bcustomer\b", ["cust", "customer"]),
    (r"\bcustomers\b", ["custs", "customers"]),
    (r"\bwithout\b", ["w/o"]),
    (r"\bwith\b", ["w/", "with"]),
    (r"\binformation\b", ["info"]),
    (r"\bmessage\b", ["msg"]),
    (r"\bmessages\b", ["msgs"]),
    (r"\bconversation\b", ["convo"]),
    (r"\bresponse\b", ["resp", "response"]),
    (r"\bdoes not\b", ["doesnt"]),
    (r"\bdoesn't\b", ["doesnt"]),
    (r"\bdid not\b", ["didnt"]),
    (r"\bdidn't\b", ["didnt"]),
    (r"\bdo not\b", ["dont"]),
    (r"\bdon't\b", ["dont"]),
    (r"\bcannot\b", ["cant"]),
    (r"\bcan't\b", ["cant"]),
    (r"\bit is\b", ["its"]),
    (r"\bit's\b", ["its"]),
    (r"\bshould have\b", ["shouldve", "should've"]),
    (r"\bwould have\b", ["wouldve"]),
    (r"\babout\b", ["abt", "about"]),
    (r"\bprobably\b", ["prob"]),
    (r"\bsomething\b", ["smth", "something"]),
    (r"\bthough\b", ["tho"]),
    (r"\bthrough\b", ["thru", "through"]),
    (r"\byou\b", ["u", "you"]),
    (r"\bplease\b", ["pls"]),
    (r"\bsupport\b", ["support", "supp"]),
]


def _typo(word, rng):
    if len(word) < 5 or not word.isalpha():
        return word
    i = rng.randrange(1, len(word) - 2)
    if rng.random() < 0.6:  # swap two adjacent letters
        return word[:i] + word[i + 1] + word[i] + word[i + 2:]
    return word[:i] + word[i + 1:]  # drop a letter


def humanize_text(text, rng=None):
    """Casual style: lowercase, no full stops (only commas / ellipses),
    no em/en dashes, random short forms, one or two small typos."""
    import re as _re
    rng = rng or random.Random()
    t = (text or "").strip()
    if not t:
        return t
    t = t.replace("\u2014", ", ").replace("\u2013", ", ").replace(" - ", ", ")
    t = _re.sub(r"(?i)\be\.g\.", "eg", t)
    t = _re.sub(r"(?i)\bi\.e\.", "ie", t)
    t = _re.sub(r"(?i)\betc\.", "etc", t)
    t = t.replace("\u2026", "\x00").replace("...", "\x00")      # protect ellipses
    t = _re.sub(r"(\d)\.(\d)", "\\1\x01\\2", t)                  # protect decimals

    def _end(m):
        if m.end() >= len(t) or not t[m.end():].strip():
            return "\x00" if rng.random() < 0.25 else ""
        return "\x00 " if rng.random() < 0.3 else ", "
    t = _re.sub(r"[.!?;:]+(?=\s|$)\s*", _end, t)
    t = t.replace(".", "").replace("!", ",").replace("?", ",")
    t = t.replace("\x00", "...").replace("\x01", ".")
    t = t.lower()
    for pat, choices in _SHORT_FORMS:
        t = _re.sub(pat, lambda m: rng.choice(choices) if rng.random() < 0.55 else m.group(0), t)
    words = t.split(" ")
    protect = {"iphone", "ipad", "macbook", "airpods", "apple", "icloud", "imac", "pencil",
               "watch", "airtag", "homepod", "appletv", "store", "account"}
    cands = [i for i, w in enumerate(words)
             if len(w) >= 5 and w.isalpha() and w not in protect]
    for i in rng.sample(cands, min(len(cands), rng.choice([1, 1, 2]))):
        words[i] = _typo(words[i], rng)
    t = " ".join(words)
    t = _re.sub(r"\s+,", ",", t)
    t = _re.sub(r",(\s*,)+", ",", t)
    t = _re.sub(r",\s*\.\.\.", "...", t)
    t = _re.sub(r"\s{2,}", " ", t).strip().strip(",").strip()
    return t


def random_viewport(cfg):
    vp = cfg.get("viewport", {})
    w = random.randint(vp.get("min_w", 1366), vp.get("max_w", 1920))
    h = random.randint(vp.get("min_h", 768), vp.get("max_h", 1080))
    return {"width": w, "height": h}


def _bezier_point(p0, p1, p2, t):
    x = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t ** 2 * p2[0]
    y = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t ** 2 * p2[1]
    return x, y


def _owner(page_or_frame):
    """Page owning this target. Frames have no mouse/keyboard; their Page does."""
    return getattr(page_or_frame, "page", page_or_frame)


def human_move(page, x, y, start=None):
    """Move the mouse along a slightly curved path with easing."""
    mouse = _owner(page).mouse
    try:
        p0 = start or (random.randint(200, 900), random.randint(150, 600))
        # control point offset perpendicular-ish gives a natural arc
        midx = (p0[0] + x) / 2 + random.uniform(-120, 120)
        midy = (p0[1] + y) / 2 + random.uniform(-80, 80)
        p1 = (midx, midy)
        p2 = (x, y)
        steps = random.randint(6, 10)
        t_start = time.time()
        # easing: slow start, fast middle, slow end (smoothstep)
        for i in range(1, steps + 1):
            if time.time() - t_start > 1.2:
                break  # page is sluggish -- stop drawing the path, go straight to target
            t_raw = i / steps
            t = t_raw * t_raw * (3 - 2 * t_raw)
            mx, my = _bezier_point(p0, p1, p2, t)
            # tiny tremor
            mx += random.uniform(-1.2, 1.2)
            my += random.uniform(-1.2, 1.2)
            mouse.move(mx, my)
            if random.random() < 0.08:
                time.sleep(random.uniform(0.02, 0.08))  # micro hesitation
        # settle
        mouse.move(x + random.uniform(-1.5, 1.5), y + random.uniform(-1.5, 1.5))
    except Exception:
        try:
            mouse.move(x, y)
        except Exception:
            pass


_OVERLAY_HIDE = """() => { for (const id of ['ssa-ball', 'ssa-panel']) {
  const e = document.getElementById(id);
  if (e) { e.dataset.ssaVis = e.style.visibility || ''; e.style.visibility = 'hidden'; } } }"""
_OVERLAY_SHOW = """() => { for (const id of ['ssa-ball', 'ssa-panel']) {
  const e = document.getElementById(id);
  if (e) e.style.visibility = e.dataset.ssaVis || ''; } }"""


# per-step timing of the most recent click (read by automate.py when a click
# is slow, so the log shows exactly which step stalled)
LAST_CLICK = {}


def human_click_locator(page, locator, click_pause=(0.8, 2.6)):
    """Hover, small drift, then click near the element's center with offset.

    Our own floating control panel is hidden for the instant of the click so
    a coordinate click can never land on it instead of the page element.
    """
    LAST_CLICK.clear()
    owner = _owner(page)
    t = time.time()
    try:
        owner.evaluate(_OVERLAY_HIDE)
    except Exception:
        pass
    LAST_CLICK["overlay_hide"] = time.time() - t
    try:
        _human_click_inner(page, locator, click_pause)
    finally:
        t = time.time()
        try:
            owner.evaluate(_OVERLAY_SHOW)
        except Exception:
            pass
        LAST_CLICK["overlay_show"] = time.time() - t


def _step(name, fn):
    t = time.time()
    try:
        return fn()
    except Exception:
        return None
    finally:
        LAST_CLICK[name] = LAST_CLICK.get(name, 0.0) + (time.time() - t)


def _human_click_inner(page, locator, click_pause):
    mouse = _owner(page).mouse
    # no locator.hover(): its actionability wait timed out on every click on
    # the live site (2s wasted each time); the mouse path below hovers anyway
    box = _step("bbox", lambda: locator.bounding_box(timeout=2000))
    vh = None
    try:
        vh = (_owner(page).viewport_size or {}).get("height")
    except Exception:
        pass
    if vh is None:
        try:
            vh = _owner(page).evaluate("() => window.innerHeight")
        except Exception:
            vh = None
    offscreen = (box is None) or (vh is not None and (box["y"] < 0 or box["y"] + box["height"] > vh))
    if offscreen:
        _step("scroll", lambda: locator.scroll_into_view_if_needed(timeout=2000))
        time.sleep(random.uniform(0.2, 0.5))
        box = _step("bbox", lambda: locator.bounding_box(timeout=2000))
    time.sleep(random.uniform(0.1, 0.3))
    if box:
        # aim for a random point inside the element, away from exact center
        fx = random.uniform(0.3, 0.7)
        fy = random.uniform(0.35, 0.65)
        x = box["x"] + box["width"] * fx
        y = box["y"] + box["height"] * fy
        _step("move", lambda: human_move(page, x, y))
        time.sleep(random.uniform(0.12, 0.4))

        def _press():
            mouse.down()
            time.sleep(random.uniform(0.05, 0.14))
            mouse.up()
        _step("press", _press)
    else:
        _step("click_fallback", lambda: locator.click(timeout=4000))
    time.sleep(random.uniform(*click_pause))


def human_type(page, locator, text, typing_cfg=None):
    """Type text with per-key jitter and occasional hesitation/backspace."""
    kb = _owner(page).keyboard
    typing_cfg = typing_cfg or {}
    lo = typing_cfg.get("min_ms", 40) / 1000
    hi = typing_cfg.get("max_ms", 140) / 1000
    try:
        locator.scroll_into_view_if_needed(timeout=2000)
    except Exception:
        pass
    try:
        human_click_locator(page, locator, (0.2, 0.6))
    except Exception:
        try:
            locator.click(timeout=4000)
        except Exception:
            return False
    if typing_cfg.get("chunk"):
        # long text: insert word-sized chunks (one input event each) with short
        # human-ish gaps -- ~10x faster than per-key over CDP, still natural
        import re as _re
        for tok in _re.findall(r"\S+\s*", text):
            try:
                kb.insert_text(tok)
            except Exception:
                return False
            time.sleep(random.uniform(0.02, 0.09))
            if random.random() < 0.04:
                time.sleep(random.uniform(0.2, 0.6))  # brief pause between thoughts
        return True
    for ch in text:
        try:
            kb.type(ch, delay=random.uniform(lo, hi) * 1000)
        except Exception:
            try:
                kb.insert_text(ch)
            except Exception:
                return False
        if random.random() < typing_cfg.get("hesitate_p", 0.06):
            time.sleep(random.uniform(0.25, 0.9))  # hesitation
        if random.random() < typing_cfg.get("fix_p", 0.02):  # rare self-correction
            try:
                kb.press("Backspace")
                time.sleep(random.uniform(0.15, 0.5))
                kb.type(ch, delay=random.uniform(lo, hi) * 1000)
            except Exception:
                pass
    return True


def human_scroll_region(page, selector=None, direction="down"):
    """Slow small scrolls like reading, with random amounts."""
    mouse = _owner(page).mouse
    try:
        for _ in range(random.randint(1, 3)):
            dy = random.randint(120, 420)
            if direction == "up":
                dy = -dy
            if selector:
                try:
                    page.locator(selector).first.hover(timeout=3000)
                except Exception:
                    pass
            mouse.wheel(0, dy)
            time.sleep(random.uniform(0.3, 0.9))
    except Exception:
        pass


def idle_re_read(page):
    """Occasional decoy: scroll up then back down, small mouse drift."""
    if random.random() < 0.45:
        human_scroll_region(page, direction="up")
        time.sleep(random.uniform(0.4, 1.2))
        human_scroll_region(page, direction="down")
