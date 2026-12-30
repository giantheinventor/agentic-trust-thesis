"""The statistics of analysis-plan.md, "Tests", with the standard library only.

- A task's value in a variant is the average over its trials, one per repetition: the geometric mean for amounts
  compared as ratios (geometric_mean()), the ordinary mean for sums and shares (average()).
- The estimate of a comparison is the geometric mean over tasks of the ratio of the two variants' values: the mean of
  the tasks' log ratios, taken back.
- Its 95 % interval comes from a paired bootstrap: tasks resampled with replacement 10,000 times, both variants' values
  of a task kept together, the interval the 2.5th and 97.5th percentiles (bootstrap()).
- Its p value comes from a sign-flip test on the log ratios: the two variants' names swapped task by task at random,
  10,000 times (sign_flip_p()). Wilcoxon's signed-rank test is the robustness check (wilcoxon_p()).
- A share or mean over a variant's trials draws tasks too, each with all its trials (pooled_interval()): drawing single
  trials would count a task's repetitions as if they were different tasks, and give intervals far too narrow.
- Holm's method corrects the nine tests (holm()); detectable() gives the smallest change a test can find.

Every random draw comes from a generator seeded by a fixed text and the label of what it is for, so the same tables give
the same results, whatever else is computed and in which order.
"""

import math
import random
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

REPS: int = 10_000  # resamples and name swaps (analysis-plan.md); the command's --reps sets it, for a quick look
SEED = "agentic-trust-analysis-2026-12-05"


def generator(label: str) -> random.Random:
    """The random numbers for one computation: the same label, the same numbers."""
    return random.Random(f"{SEED}:{label}")


def average(values: Sequence[Any]) -> Any:
    """The ordinary mean of a task's values (a share, for flags); for tuples, of each place."""
    if isinstance(values[0], tuple):
        return tuple(average(place) for place in zip(*values, strict=True))
    return sum(values) / len(values)


def geometric_mean(values: Sequence[float]) -> float:
    """The geometric mean of a task's values, all above 0. A single value is returned as it is, not through its
    logarithm and back, so one repetition gives exactly its own numbers."""
    return values[0] if len(values) == 1 else math.exp(sum(math.log(x) for x in values) / len(values))


def geometric_mean_ratio(logs: Sequence[float], weights: Sequence[float] | None = None) -> float:
    """exp of the mean log ratio: the geometric mean of the tasks' ratios; with weights, the weighted one."""
    if weights is None:
        return math.exp(sum(logs) / len(logs))
    return math.exp(sum(w * x for w, x in zip(weights, logs, strict=True)) / sum(weights))


def sign_flip_p(logs: Sequence[float], label: str) -> float:
    """Two-sided p value of the mean log ratio under the swap of the two variants' names on each task, which turns a
    task's log ratio into its negative. With 2^n ≤ REPS every swap is tried once, which is the exact p value the
    random swaps approach; otherwise REPS random swaps, and p = (1 + those as far from 0) / (1 + REPS), so a p value is
    never 0."""
    n = len(logs)
    reps = REPS
    if n == 0:
        return 1.0
    observed = abs(sum(logs)) - 1e-9 * (1 + sum(abs(x) for x in logs))  # as far: equal up to rounding counts
    if 2**n <= reps:
        hits = 0
        for pattern in range(2**n):
            total = sum(-x if pattern >> i & 1 else x for i, x in enumerate(logs))
            hits += abs(total) >= observed
        return hits / 2**n
    rng = generator(label)
    hits = 0
    for _ in range(reps):
        flips = rng.getrandbits(n)
        total = sum(-x if flips >> i & 1 else x for i, x in enumerate(logs))
        hits += abs(total) >= observed
    return (1 + hits) / (1 + reps)


def wilcoxon_p(logs: Sequence[float]) -> float | None:
    """Two-sided p value of Wilcoxon's signed-rank test, exact: tasks without a difference are dropped (Wilcoxon's own
    rule), tied sizes share their mean rank, and the rank sum of the positive differences is compared with its
    distribution under random signs, computed in full. None without a task left."""
    nonzero = [x for x in logs if x != 0]
    if not nonzero:
        return None
    order = sorted(range(len(nonzero)), key=lambda i: abs(nonzero[i]))
    doubled = [0] * len(nonzero)  # twice each rank, so mean ranks of ties stay whole numbers
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and abs(nonzero[order[j + 1]]) == abs(nonzero[order[i]]):
            j += 1
        for k in range(i, j + 1):
            doubled[order[k]] = i + j + 2  # (i + 1 + j + 1) / 2 ranks, doubled
        i = j + 1
    total = sum(doubled)
    chance = [1.0] + [0.0] * total  # chance[s]: probability that the positive ranks sum to s (doubled)
    for r in doubled:
        chance = [(chance[s] + (chance[s - r] if s >= r else 0.0)) / 2 for s in range(total + 1)]
    observed = sum(r for r, x in zip(doubled, nonzero, strict=True) if x > 0)
    far = abs(2 * observed - total)
    return min(1.0, sum(p for s, p in enumerate(chance) if abs(2 * s - total) >= far))


def holm[K](p: dict[K, float]) -> dict[K, float]:
    """Holm's step-down adjustment: the k-th smallest of m p values times (m - k + 1), never below an earlier one's
    adjusted value, at most 1. A test is significant at 0.05 if its adjusted p is below 0.05."""
    adjusted: dict[K, float] = {}
    running = 0.0
    ordered = sorted(p, key=lambda k: p[k])
    for rank, key in enumerate(ordered):
        running = max(running, min(1.0, p[key] * (len(ordered) - rank)))
        adjusted[key] = running
    return adjusted


def percentile(ordered: Sequence[float], q: float) -> float:
    """The q-th quantile (0 to 1) of sorted values, interpolated between the two nearest (numpy's default)."""
    at = q * (len(ordered) - 1)
    below = math.floor(at)
    above = min(below + 1, len(ordered) - 1)
    return ordered[below] + (ordered[above] - ordered[below]) * (at - below)


def interval(values: Sequence[float], level: float = 0.95) -> tuple[float, float]:
    """The percentile interval: the middle level of the values."""
    ordered = sorted(values)
    return percentile(ordered, (1 - level) / 2), percentile(ordered, (1 + level) / 2)


@dataclass
class Bootstrap:
    low: float | None  # None: no resample had a value
    high: float | None
    undefined: int  # resamples in which the statistic had no value (a share over no trial, say): left out


def bootstrap(n: int, stat: Callable[[list[int]], float | None], label: str, reps: int | None = None,
              groups: list[list[int]] | None = None) -> Bootstrap:  # fmt: skip
    """The 95 % percentile interval of stat over reps resamples of n tasks, drawn with replacement. stat gets a
    resample as the tasks' places (0 to n - 1, repeats included), so values that belong to one task (both variants')
    stay together: the paired bootstrap. With groups (the tasks' places per repository), whole repositories are
    resampled instead, each with all its tasks: the repository-level bootstrap. With fewer than 2 tasks (or
    repositories) there is no interval: every resample would be the same."""
    if (n if groups is None else len(groups)) < 2:
        return Bootstrap(None, None, 0)  # one task (or repository) resampled is always itself: no spread, no interval
    rng = generator(label)
    reps = reps or REPS
    values = []
    places = range(n)
    for _ in range(reps):
        if groups is None:
            idx = rng.choices(places, k=n)
        else:
            idx = [i for g in rng.choices(groups, k=len(groups)) for i in g]
        v = stat(idx)
        if v is not None:
            values.append(v)
    if not values:
        return Bootstrap(None, None, reps)
    low, high = interval(values)
    return Bootstrap(low, high, reps - len(values))


def mean_interval(values: Sequence[float], label: str) -> Bootstrap:
    """The bootstrap interval of a mean (a share, for flags), the values resampled."""
    return bootstrap(len(values), lambda idx: sum(values[i] for i in idx) / len(idx), label)


def ratio_interval(logs: Sequence[float], label: str, groups: list[list[int]] | None = None,
                   weights: Sequence[float] | None = None) -> Bootstrap:  # fmt: skip
    """The bootstrap interval of the geometric mean of ratios, from their logs. With weights, a drawn task brings its
    own."""

    def stat(idx: list[int]) -> float:
        return geometric_mean_ratio([logs[i] for i in idx], None if weights is None else [weights[i] for i in idx])

    return bootstrap(len(logs), stat, label, groups=groups)


def pooled(parts: Sequence[tuple[float, float]]) -> float | None:
    """Σ of the first numbers / Σ of the second: a share or mean over all trials, from each task's sum and count."""
    count = sum(n for _, n in parts)
    return sum(x for x, _ in parts) / count if count else None


def pooled_interval(parts: Sequence[tuple[float, float]], label: str) -> Bootstrap:
    """The bootstrap interval of pooled(): tasks drawn, each with all its trials."""
    return bootstrap(len(parts), lambda idx: pooled([parts[i] for i in idx]), label)


def _incomplete_beta(x: float, a: float, b: float) -> float:
    """The regularized incomplete beta function I_x(a, b), by its continued fraction (Numerical Recipes, betacf)."""
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    if x > (a + 1) / (a + b + 2):
        return 1 - _incomplete_beta(1 - x, b, a)
    front = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log(1 - x)) / a
    tiny = 1e-300
    c, d = 1.0, 1 - (a + b) * x / (a + 1)
    d = 1 / (d if abs(d) > tiny else tiny)
    f = d
    for m in range(1, 300):
        for num in (m * (b - m) * x / ((a + 2 * m - 1) * (a + 2 * m)),
                    -(a + m) * (a + b + m) * x / ((a + 2 * m) * (a + 2 * m + 1))):  # fmt: skip
            d = 1 + num * d
            d = 1 / (d if abs(d) > tiny else tiny)
            c = 1 + num / c
            c = c if abs(c) > tiny else tiny
            f *= c * d
        if abs(c * d - 1) < 1e-14:
            break
    return front * f


def t_cdf(t: float, df: float) -> float:
    """Student's t distribution function."""
    tail = 0.5 * _incomplete_beta(df / (df + t * t), df / 2, 0.5)
    return 1 - tail if t >= 0 else tail


def t_quantile(p: float, df: float) -> float:
    """The t value with t_cdf(t, df) = p, by bisection."""
    if p == 0.5:
        return 0.0
    if p < 0.5:
        return -t_quantile(1 - p, df)
    low, high = 0.0, 1.0
    while t_cdf(high, df) < p:
        high *= 2
    for _ in range(200):
        mid = (low + high) / 2
        low, high = (mid, high) if t_cdf(mid, df) < p else (low, mid)
    return (low + high) / 2


def detectable(spread: float, n: int, alpha: float, power: float = 0.8) -> tuple[float, float]:
    """The smallest change in a geometric-mean ratio that a two-sided test at alpha finds with that power, over n
    tasks whose log ratios have that standard deviation: on the log scale (t_(1 - alpha/2) + t_power) · spread / √n,
    with n - 1 degrees of freedom. As a share: (the smallest decrease, the smallest increase)."""
    shift = (t_quantile(1 - alpha / 2, n - 1) + t_quantile(power, n - 1)) * spread / math.sqrt(n)
    return 1 - math.exp(-shift), math.exp(shift) - 1
