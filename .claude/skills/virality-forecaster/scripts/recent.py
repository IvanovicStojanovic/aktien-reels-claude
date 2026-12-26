"""Use earlier uploads' dated checkpoints, separately from any outcome for today's draft."""

import json
import math
from functools import lru_cache
from pathlib import Path
from statistics import median

import numpy as np
import forecast_models as fm


def recent_features(entries, today, settled_median):
    """entries: sorted (publication ordinal, id, posting-date plays, next-date plays).

    The most recent previous publication eligible for day one is two days old.
    Never check for the existence, level or maturity of that video's final views.
    """

    def pace(channel):
        recent, prior = [], []
        for posted, _, zero, one in entries:
            count = one if channel else zero
            age = today - posted
            if count is not None and math.isfinite(count) and count >= 0 and age > channel:
                (recent if age <= 7 else prior).append(math.log10(count + 1))
        if not recent or len(prior) < 3:
            return [0] + [math.nan] * 5, recent, math.nan
        base = median(prior[-10:])
        return (
            [
                len(recent),
                median(recent) - base,
                recent[-1] - base,
                max(recent) - base,
                median(prior[-3:]) - base,
                base,
            ],
            recent,
            base,
        )

    primary, latest, base = pace(1)
    first, _, _ = pace(0)
    detail = [
        len(latest),
        median(latest[-3:]) - base if latest else math.nan,
        median(latest[-5:]) - base if latest else math.nan,
        sum(v > base for v in latest) / len(latest) if latest else math.nan,
        float(np.std(latest)) if len(latest) >= 2 else math.nan,
    ]
    return np.array([*primary, base - settled_median, *first, *detail], dtype=float)


def account_text(h, x):
    """A regularized within-creator slope. It can be negative, zero or positive."""
    recent = h[:, -30:]
    y = recent[:, :, 0]
    count = recent[:, :, 5]
    ok = (np.isfinite(y).sum(1) >= 10) & ((count > 0).sum(1) >= 5) & (x[:, 3] > 0)
    density = np.log10(count + 1) - np.log10(recent[:, :, 1] + 1)
    current = np.log10(x[:, 3] + 1) - np.log10(x[:, 0] + 1)
    center = np.nanmean(density, axis=1)
    relative = density - center[:, None]
    residual = (y - np.nanmedian(y, axis=1)[:, None]).clip(-0.5, 0.5)
    slope = np.nansum(relative * residual, axis=1) / (np.nansum(relative**2, axis=1) + 5)
    return np.where(ok, (slope * (current - center)).clip(-0.1, 0.1), 0.0)


@lru_cache(maxsize=1)
def research_fit():
    path = Path(__file__).with_name("research_trees.json")
    return json.loads(path.read_text(encoding="utf-8"))["recent"]


def draft(h, x, method, base, extra):
    """Apply the tested policy to pre-existing log-view quantiles, before any judge shift."""
    count = extra[:, 0]
    change = 0.5 * count / (count + 5) * np.nan_to_num(extra[:, 1]).clip(-0.5, 0.5)
    out = base + change[:, None]
    if method == "local":
        return out + account_text(h, x)[:, None]
    if method != "research":
        return base
    use = count > 0
    if use.any():
        features, anchor = fm.inputs(h[use], x[use], "D9")
        values = np.column_stack([features, extra[use]])
        q = np.column_stack([fm.evaluate(values, model) for model in research_fit()])
        q.sort(axis=1)
        q[:, 0] = np.minimum(q[:, 0], q[:, 1] - 0.02)
        q[:, 2] = np.maximum(q[:, 2], q[:, 1] + 0.02)
        out[use] = 0.5 * (out[use] + q + anchor[:, None])
    return out


def eligible_updates(h, x):
    return (
        (np.isfinite(h[:, :, 1]).sum(1) >= 10)
        & np.isfinite(x[:, 3:7]).all(1)
        & (np.isfinite(h[:, :, 3:7]).all(2).sum(1) >= 5)
    )


def update(h, x, baseline):
    """Learn a small shift to the account growth distribution on this account only.

    The caller checks eligibility. baseline contains absolute log10(views + 1)
    quantiles. The returned knots are in the Curve class's log-growth units.
    """
    y = np.log(h[:, :, 1] + 0.02)
    response = (y - np.nanmedian(y, axis=1)[:, None]).clip(-1.5, 1.5)
    z = h[:, :, 2:7].copy()
    query = x[:, 2:7].copy()
    z[:, :, 0] = np.log(z[:, :, 0] + 0.03)
    query[:, 0] = np.log(query[:, 0] + 0.03)
    center = np.nansum(z, axis=1) / np.isfinite(z).sum(1).clip(min=1)
    delta = np.nan_to_num(z - center[:, None, :])
    count = np.isfinite(y).sum(1)
    scale = np.sqrt((delta**2).sum(1) / count[:, None]).clip(0.1)
    delta = (delta / scale[:, None, :]).clip(-2, 2)
    query = np.nan_to_num((query - center) / scale).clip(-2, 2)
    transpose = delta.transpose(0, 2, 1)
    beta = np.linalg.solve(
        transpose @ delta + 20 * np.eye(5), transpose @ np.nan_to_num(response[:, :, None])
    )
    shift = (beta[:, :, 0] * query).sum(1).clip(-0.7, 0.7)
    q = np.log(np.maximum(0, baseline - x[:, 0:1]) + 0.02)
    knots = q[:, 1:2] + 0.975 * (q - q[:, 1:2]) + 0.5 * shift[:, None]
    knots[:, 0] = np.minimum(knots[:, 0], knots[:, 1] - 0.02)
    knots[:, 2] = np.maximum(knots[:, 2], knots[:, 1] + 0.02)
    return knots
