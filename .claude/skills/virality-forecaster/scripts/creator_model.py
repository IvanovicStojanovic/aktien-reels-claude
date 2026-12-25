"""Small, account-local regressions. Only preceding observations are training examples."""
import math
import re
import statistics as stats
from dataclasses import dataclass

MIN_POSTS = 10
HISTORY = 30


@dataclass(frozen=True)
class Features:
    duration: float
    tokens: frozenset
    music: str
    visual: tuple = ()
    audio: tuple = ()
    display_words: int = 0


def describe(seconds, caption="", screen="", music="", transcript="", media=None):
    """Use only the supplied draft, never its file name, ID, measured reach or comments."""
    text = " ".join(str(x or "") for x in (caption, screen, transcript))
    words = frozenset(re.findall(r"\w+", text.casefold()))
    sound = str(music or "").strip()
    if sound.casefold() in {"0", "nan", "none", "null", "unknown"}:
        sound = ""

    def vector(key, size):
        v = (media or {}).get(key)
        if v is None:
            return ()
        if not isinstance(v, list) or len(v) != size or any(
                type(x) not in (int, float) or not 0 <= x <= 1 for x in v):
            raise ValueError(f"Invalid {key} features. Regenerate features.json with analyze_video.py.")
        return tuple(v)

    return Features(float(seconds or 0), words, sound, vector("visual", 56), vector("audio", 8),
                    len(set(re.findall(r"\w+", f"{caption or ''} {screen or ''}".casefold()))))


def affinity(draft, other, media):
    """Separate evidence for each match. RGB layout and sound statistics aren't semantic labels."""
    length = abs(math.log10((draft.duration + 1) / (other.duration + 1)))
    terms = {"duration": .25 * math.exp(-5 * length)}
    both = len(draft.tokens & other.tokens)
    if both:
        terms["text"] = both / (len(draft.tokens) + len(other.tokens) - both)
    if draft.music and draft.music == other.music:
        terms["music"] = .6
    if media:
        for name in ("visual", "audio"):
            a, b = getattr(draft, name), getattr(other, name)
            if a and b:
                distance = sum(abs(x - y) for x, y in zip(a, b)) / len(a)
                terms[name] = .45 * math.exp(-7 * distance)
    return terms


def estimate(history, draft, media=False):
    """Fit kernel regression to the last 30 (id, Features, log10(final+1)) triples."""
    past = history[-HISTORY:]
    if not 0 < draft.duration <= 60 or len(past) < MIN_POSTS:
        return None
    if any(not 0 < features.duration <= 60 for _, features, _ in past):
        return None
    if media and (not (draft.visual or draft.audio) or
                  sum(bool(f.visual or f.audio) for _, f, _ in past) < MIN_POSTS):
        return None
    levels = [y for _, _, y in past]
    base = stats.median(levels[-10:])
    center = stats.median(levels)
    scale = max(.16, 1.4826 * stats.median(abs(y - center) for y in levels))
    normalized = [max(-2, min(2, (y - base) / scale)) for y in levels]
    contributions = [affinity(draft, f, media) for _, f, _ in past]
    similarities = [sum(parts.values()) for parts in contributions]
    peak = max(similarities)
    weights = [math.exp(6 * (s - peak)) for s in similarities]
    # Center the kernel fit so uniform weights add exactly zero similarity evidence.
    prior = .65 * stats.median(normalized)
    mean = stats.mean(normalized)
    effect = sum(w * (z - mean) for w, z in zip(weights, normalized)) / (sum(weights) + 3)
    shift = max(-.85, min(.85, prior + .70 * effect))
    top = sorted(range(len(past)), key=lambda j: (similarities[j], j), reverse=True)[:3]
    matches = [{"video_id": past[j][0], "weight": round(weights[j] / sum(weights), 4),
                "signals": list(contributions[j])} for j in top]
    return {"shift": shift, "history_only": max(-.85, min(.85, prior)),
            "n": len(past), "media": media, "matches": matches, "weights": weights}


def trajectory(early, day_one, likes=None, shares=None, comments=None, saves=None):
    """Describe two cumulative readings. Missing engagement is different from zero."""
    if early is None or day_one is None or not 0 <= early <= day_one:
        return None
    x = math.log10(day_one + 1)
    rates = [None if v is None or v < 0 else math.log10(1 + v) - x
             for v in (likes, shares + saves if shares is not None and saves is not None else None, comments)]
    return (x, x - math.log10(early + 1), *rates)


def similar_growth(current, previous):
    """Nearest-neighbor regression on early trajectories within one account."""
    if current is None or len(previous) < MIN_POSTS:
        return [], []
    previous = previous[-120:]
    # Use a rate only when all candidates have it. Never reward missing information.
    weights = (2, 3, .6, .35, .15)
    active = [i for i, v in enumerate(current) if v is not None and
              all(row[i] is not None for row, _ in previous)]
    distances = [sum(weights[i] * abs(current[i] - row[i]) for i in active) for row, _ in previous]
    k = max(5, min(20, int(len(previous) ** .6)))
    cutoff = sorted(distances)[k - 1]
    growth = sorted(g for (_, g), d in zip(previous, distances) if d <= cutoff)
    return growth, [("views", "growth", "likes", "shares+saves", "comments")[i] for i in active]


def retention_curve(past, draft, weights, curves):
    """Estimate the common prefix of measured retention curves, on a fixed set of clips."""
    usable = [(w, curves[vid]) for (vid, features, _), w in zip(past, weights)
              if vid in curves and .8 * draft.duration <= features.duration <= 1.25 * draft.duration]
    if len(usable) < 5:
        return None
    # Prefer the nearest examples, then keep the cohort fixed throughout the curve.
    usable = sorted(usable, key=lambda pair: pair[0], reverse=True)[:10]
    width = min(int(draft.duration) + 1, min(len(c) for _, c in usable))
    total = sum(w for w, _ in usable)
    if width < 2 or total <= 0:
        return None
    pct = [round(sum(w * c[i] for w, c in usable) / total, 2) for i in range(width)]
    idx = max(range(1, width), key=lambda i: pct[i-1] - pct[i])
    return {"n": len(usable), "percent_by_second": pct,
            "steepest_drop_ending_s": idx if pct[idx] < pct[idx-1] else None}


def topic_activity(past, draft):
    """Count repeated text or music on the same account. Do not infer platform-wide momentum."""
    if len(past) < 20 or not (draft.tokens or draft.music):
        return None
    matches = [affinity(draft, other, False) for _, other, _ in past[-20:]]
    active = [p.get("text", 0) >= .25 or "music" in p for p in matches]
    if not any(active):
        return None
    return {"previous_10": sum(active[:10]), "latest_10": sum(active[10:])}
