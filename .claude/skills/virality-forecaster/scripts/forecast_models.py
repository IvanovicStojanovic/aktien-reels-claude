"""TikTok seven-day forecasting using account history or a frozen research fit.

Columns are built from information available at the time of the forecast. Each history has
at most 60 chronological rows, left-padded with NaN. No scikit-learn dependency at runtime.
"""

import json
import math
from functools import lru_cache
from pathlib import Path
from statistics import NormalDist

import numpy as np

ND = NormalDist()
Z90 = ND.inv_cdf(0.9)
WINDOW = 60


def padded(rows):
    a = np.full((WINDOW, 7), np.nan)
    if rows:
        a[-len(rows) :, : len(rows[0])] = rows[-WINDOW:]
    return a


def quantiles(x, weights):
    """Interpolate linearly between centered weight ranks of the finite observations."""
    idx = np.argsort(x, axis=1, kind="stable")
    w = np.take_along_axis(np.where(np.isfinite(x), weights, 0), idx, axis=1)
    y = np.take_along_axis(x, idx, axis=1)
    ranks = (w.cumsum(axis=1) - 0.5 * w) / w.sum(axis=1)[:, None]
    index = np.arange(len(y))
    ans = []
    for p in (0.1, 0.5, 0.9):
        upper = np.minimum((ranks < p).sum(axis=1), (w > 0).sum(axis=1) - 1)
        lower = np.maximum(upper - 1, 0)
        left = ranks[index, lower]
        f = np.clip((p - left) / np.maximum(ranks[index, upper] - left, 1e-12), 0, 1)
        ans.append(y[index, lower] + f * (y[index, upper] - y[index, lower]))
    return np.column_stack(ans)


def median(y):
    return np.nanmedian(y, axis=1)


def components(y):
    center = median(y)
    return [
        center,
        median(y[:, -10:]) - center,
        median(y[:, -3:]) - center,
        median(abs(y - center[:, None])),
        np.nanstd(y, axis=1),
        y[:, -1] - center,
    ]


def proximity(h, distance):
    # Draft columns are log final plays, duration, word-set overlap, sound match and age.
    return np.exp2(np.arange(1 - h.shape[1], 1) / 12) * (
        1 + 2 * np.exp(-7 * distance) + 6 * h[:, :, 2] + 3 * h[:, :, 3]
    )


def local_draft(h, x):
    recent = h[:, -30:]
    y = recent[:, :, 0]
    n = np.isfinite(y).sum(axis=1)
    distance = abs(np.log10((recent[:, :, 1] + 1) / (x[:, 0:1] + 1)))
    weights = np.where(n[:, None] < 10, 1.0, proximity(recent, distance))
    lo, mid, hi = quantiles(y, weights).T
    w = n / (n + 10)
    down = w * (mid - lo) + (1 - w) * 0.35
    up = w * (hi - mid) + (1 - w) * 0.45
    expand = np.where(n < 10, 1.25, 1.0)
    return np.column_stack((mid - expand * down, mid, mid + expand * up))


def channel_median(values):
    return median(np.where(np.any(np.isfinite(values), axis=1)[:, None], values, 0))


def inputs(h, x, mode):
    """Summarize only the visible past and measured current fields."""
    n = np.isfinite(h[:, :, 0]).sum(axis=1)
    if mode.startswith("U"):
        # Update columns are log day-one plays, subsequent growth (history only),
        # early log growth and log like, share, comment and save ratios.
        z, growth = h[:, :, 0], np.log(h[:, :, 1] + 0.02)
        columns = [x[:, 0], n, x[:, 0] - median(z), *components(z), *components(growth)]
        if mode in ("U4", "U9"):
            typical = channel_median(h[:, :, 2])
            columns.extend([x[:, 2], x[:, 2] - typical, typical])
        if mode == "U9":
            for i in range(3, 7):
                columns.extend([x[:, i], x[:, i] - channel_median(h[:, :, i])])
            loc = x[:, 0:1] - z
            fast = np.log(x[:, 2:3] + 0.03) - np.log(h[:, :, 2] + 0.03)
            comps = np.exp(-2 * abs(loc) - np.nan_to_num(abs(fast), nan=0.7))
            local = quantiles(growth, comps)
            columns.extend(
                [
                    *local.T,
                    np.nansum(comps, axis=1),
                    np.nanmin(abs(loc), axis=1),
                    (z < x[:, 0:1]).sum(axis=1) / n,
                    np.nanstd(growth[:, -10:], axis=1),
                ]
            )
        return np.column_stack(columns), x[:, 0]
    y = h[:, :, 0]
    base = median(y[:, -10:])
    columns = [base, n, *components(y), h[:, -1, 4], np.nanmax(h[:, :, 4], axis=1)]
    length = np.log10(x[:, 0] + 1)
    dist = abs(length[:, None] - np.log10(h[:, :, 1] + 1))
    columns.extend([length, length - median(np.log10(h[:, :, 1] + 1))])
    for weights in [np.exp(-7 * dist), h[:, :, 2], h[:, :, 3]]:
        total = np.nansum(weights, axis=1)
        columns.extend(
            [
                np.nanmax(weights, axis=1),
                total,
                np.nansum(weights * (y - base[:, None]).clip(-1, 1), axis=1) / (total + 1),
            ]
        )
    q = quantiles(y, proximity(h, dist))
    columns.extend(
        [
            *(q - base[:, None]).T,
            np.nanmin(dist, axis=1),
            np.nanmedian(h[:, -10:, 2], axis=1),
            np.nanmax(h[:, -10:, 2], axis=1),
            np.nanmean(y[:, -10:] - base[:, None], axis=1),
            np.nanstd(y[:, -10:], axis=1),
            y[:, -1] - base,
            median(y[:, -5:]) - base,
            median(y[:, -25:]) - base,
        ]
    )
    return np.column_stack(columns), base


def evaluate(features, model):
    """Evaluate small numeric trees. JSON contains no serialized executable code."""
    bias, trees = model
    out = np.full(len(features), float(bias))
    if len(features) == 1:
        row = features[0]
        for tree in trees:
            node = tree[0]
            while isinstance(node, list):
                col, threshold, left, right, missing_left = node
                value = row[col]
                take_left = missing_left if math.isnan(value) else value <= threshold
                node = tree[left if take_left else right]
            out[0] += node
        return out
    for tree in trees:
        stack = [(0, np.arange(len(features)))]
        while stack:
            i, rows = stack.pop()
            node = tree[i]
            if isinstance(node, list):
                col, threshold, left, right, missing_left = node
                value = features[rows, col]
                go = np.where(np.isnan(value), bool(missing_left), value <= threshold)
                stack.extend([(left, rows[go]), (right, rows[~go])])
            else:
                out[rows] += node
    return out


@lru_cache(maxsize=1)
def parameters():
    return json.loads(Path(__file__).with_name("research_trees.json").read_text(encoding="utf-8"))


def predict(h, x, mode):
    if mode == "local":
        return local_draft(h, x)
    values, anchor = inputs(h, x, mode)
    q = np.column_stack([evaluate(values, m) for m in parameters()[mode]])
    if mode.startswith("U"):
        q = q[:, 1:2] + 1.05 * (q - q[:, 1:2])
    q.sort(axis=1)
    q[:, 0] = np.minimum(q[:, 0], q[:, 1] - 0.02)
    q[:, 2] = np.maximum(q[:, 2], q[:, 1] + 0.02)
    return q if mode.startswith("U") else q + anchor[:, None]


def update_modes(h, x):
    """Use only the channels supported on this account. Never substitute missing counts with zero."""
    sufficient_rates = np.isfinite(x[:, 3:7]).all(axis=1) & (
        np.isfinite(h[:, :, 3:7]).all(axis=2).sum(axis=1) >= 5
    )
    paired = np.isfinite(x[:, 2]) & (np.isfinite(h[:, :, 2]).sum(axis=1) >= 5)
    return np.where(sufficient_rates, "U9", np.where(paired, "U4", "U3w"))


class Curve:
    """One invertible distribution for median, central intervals and every goal."""

    def __init__(self, knots, initial=None, shift=0.0):
        self.low, self.mid, self.high = map(float, knots)
        self.initial = initial
        self.shift = shift

    def log_quantile(self, p):
        z = ND.inv_cdf(float(p)) + self.shift
        width = self.high - self.mid if z >= 0 else self.mid - self.low
        raw = self.mid + z * width / Z90
        if self.initial is not None:
            return self.initial + max(0.0, math.exp(raw) - 0.02)
        return max(0.0, raw)

    def above(self, target):
        """Probability of reaching a target specified on the log10(count+1) scale."""
        if self.initial is not None:
            if target <= self.initial:
                return 1.0
            target = math.log(target - self.initial + 0.02)
        elif target <= 0:
            return 1.0
        width = self.high - self.mid if target >= self.mid else self.mid - self.low
        return ND.cdf(self.shift - Z90 * (target - self.mid) / width)

    def probability(self, threshold):
        return self.above(math.log10(threshold + 1))

    def quantiles(self):
        return {key: 10 ** self.log_quantile(q) - 1 for key, q in (("p10", 0.1), ("p50", 0.5), ("p90", 0.9))}
