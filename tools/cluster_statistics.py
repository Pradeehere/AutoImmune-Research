"""tools/cluster_statistics.py: Scientific cluster-aware statistical analysis.

Implements:
1. Liang-Zeger cluster-robust variance estimation and fault-clustered confidence intervals, with a Student-t
   critical value on K-1 degrees of freedom (K = clusters with at least one unit).
2. Wilson score confidence intervals for independent proportions.
3. Paired McNemar tests with continuity correction for policy comparisons (B0-B3).
4. Cohen's kappa for inter-rater adjudication agreement with standard error.
5. Cluster bootstrap resampling (resampling by fault cluster); defaults follow docs/protocol_v1.md section 6
   (2000 resamples, seed 20261109).
6. Comprehensive metrics with explicit numerator/denominator reporting.

Undefined is never shown as a number: a rate with n = 0, an interval without any valid resample, and kappa when
the expected agreement is 1 (both raters used one category) or there are no items are None and print as "n/a" /
"undefined". The Student-t quantile is computed here (regularised incomplete beta + Newton/bisection) because SciPy
is not a dependency (requirements.lock).

STATISTICS_VERSION "cluster-statistics-v2" (P01): v1 used z = 1.96 for the cluster-robust interval whatever the
cluster count or `confidence`, counted empty bootstrap resamples as rate 0, defaulted to 1000 resamples / seed 42,
reported 0/0 as 0% [0%, 0%], reported kappa = 1 with CI [1, 1] for a single shared category, and its corrected
McNemar statistic was 1/(b+c) instead of 0 when b = c.
"""

from __future__ import annotations

import math
import random
from collections import Counter
from dataclasses import dataclass
from statistics import NormalDist
from typing import Sequence

STATISTICS_VERSION = "cluster-statistics-v2"
BOOTSTRAP_REPLICATIONS = 2000      # docs/protocol_v1.md section 6
BOOTSTRAP_SEED = 20261109          # docs/protocol_v1.md section 6


# --------------------------------------------------------------------------- distributions (no SciPy)

def normal_quantile(p: float) -> float:
    return NormalDist().inv_cdf(p)


def _betacf(a: float, b: float, x: float) -> float:
    """Continued fraction for the regularised incomplete beta function (modified Lentz)."""
    tiny, eps = 1e-300, 1e-16
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c, d = 1.0, 1.0 - qab * x / qap
    d = 1.0 / (d if abs(d) > tiny else tiny)
    h = d
    for m in range(1, 1000):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        d = 1.0 / (d if abs(d) > tiny else tiny)
        c = 1.0 + aa / c
        c = c if abs(c) > tiny else tiny
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        d = 1.0 / (d if abs(d) > tiny else tiny)
        c = 1.0 + aa / c
        c = c if abs(c) > tiny else tiny
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < eps:
            return h
    raise ArithmeticError("incomplete beta continued fraction did not converge")


def _betai(a: float, b: float, x: float) -> float:
    """Regularised incomplete beta I_x(a, b)."""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    front = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log1p(-x))
    if x < (a + 1.0) / (a + b + 2.0):
        return front * _betacf(a, b, x) / a
    return 1.0 - front * _betacf(b, a, 1.0 - x) / b


def _t_upper_tail(t: float, df: float) -> float:
    """P(T > t) for t >= 0."""
    return 0.5 * _betai(df / 2.0, 0.5, df / (df + t * t))


def _t_pdf(t: float, df: float) -> float:
    return math.exp(math.lgamma((df + 1) / 2) - math.lgamma(df / 2) - 0.5 * math.log(df * math.pi)
                    - (df + 1) / 2 * math.log1p(t * t / df))


def t_quantile(p: float, df: float) -> float:
    """Quantile of Student's t distribution with df degrees of freedom (Newton steps safeguarded by bisection)."""
    if not 0.0 < p < 1.0:
        raise ValueError(f"p must be in (0, 1), got {p}")
    if not df > 0:
        raise ValueError(f"df must be > 0, got {df}")
    if p == 0.5:
        return 0.0
    if p < 0.5:
        return -t_quantile(1.0 - p, df)
    q = 1.0 - p                                    # solve P(T > x) = q on x > 0 (no cancellation near p = 1)
    lo, hi = 0.0, 1.0
    while _t_upper_tail(hi, df) > q:
        lo, hi = hi, hi * 2.0
    x = min(max(normal_quantile(p), lo), hi)
    for _ in range(200):
        f = _t_upper_tail(x, df) - q               # decreasing in x
        if f > 0:
            lo = x
        else:
            hi = x
        nx = x + f / _t_pdf(x, df)
        if not lo < nx < hi:
            nx = (lo + hi) / 2.0
        if abs(nx - x) <= 1e-15 * max(1.0, abs(x)) or hi - lo <= 1e-15 * max(1.0, abs(x)):
            return nx
        x = nx
    return x


# --------------------------------------------------------------------------- rates

@dataclass(frozen=True)
class RateCI:
    k: int
    n: int
    rate: float | None
    ci_lower: float | None
    ci_upper: float | None
    method: str
    confidence: float = 0.95
    df: int | None = None                      # cluster-robust: K - 1
    replications_used: int | None = None       # bootstrap: resamples with at least one unit
    replications_excluded: int | None = None   # bootstrap: empty resamples (no rate), excluded and counted

    def __str__(self) -> str:
        level = f"{self.confidence * 100:g}%"
        if self.rate is None:
            return f"n/a ({self.k}/{self.n}, rate undefined)"
        ci = (f"{level} CI [{self.ci_lower * 100.0:.1f}%, {self.ci_upper * 100.0:.1f}%]"
              if self.ci_lower is not None and self.ci_upper is not None else f"{level} CI n/a")
        return f"{self.rate * 100.0:.1f}% ({self.k}/{self.n}, {ci})"


def _two_sided(confidence: float) -> float:
    if not 0.0 < confidence < 1.0:
        raise ValueError(f"confidence must be in (0, 1), got {confidence}")
    return 1.0 - (1.0 - confidence) / 2.0


def wilson_ci(k: int, n: int, confidence: float = 0.95) -> RateCI:
    """Wilson score confidence interval for an independent binomial proportion. n = 0: undefined (None)."""
    z = normal_quantile(_two_sided(confidence))
    if n <= 0:
        return RateCI(k, n, None, None, None, "wilson", confidence)
    p = k / n
    denom = 1.0 + (z * z) / n
    center = (p + (z * z) / (2.0 * n)) / denom
    margin = (z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * n)) / n)) / denom
    return RateCI(
        k=k,
        n=n,
        rate=p,
        ci_lower=0.0 if k == 0 else max(0.0, center - margin),
        ci_upper=1.0 if k == n else min(1.0, center + margin),
        method="wilson",
        confidence=confidence,
    )


def _all_alike(clusters: list[tuple[int, int]]) -> bool:
    """Every cluster with units has the same rate (compared without rounding)."""
    known = [(k, n) for k, n in clusters if n > 0]
    return all(k * known[0][1] == known[0][0] * n for k, n in known)


def cluster_robust_ci(
    cluster_counts: list[tuple[int, int]],
    confidence: float = 0.95,
) -> RateCI:
    """Liang-Zeger cluster-robust variance estimator and a Student-t interval on K-1 degrees of freedom.

    cluster_counts: list of (k_cluster, n_cluster) for each fault cluster. Clusters without units carry no
    information and are not counted in K. With K <= 1, or when every cluster has the same rate (0 of 15, say), the
    clusters show no variance to estimate from: a width of zero would claim certainty, so the Wilson interval is returned
    (method "wilson"). With no units at all the rate is undefined (None).
    """
    _two_sided(confidence)
    clusters = [(k, n) for k, n in cluster_counts if n > 0]
    total_k = sum(k for k, _ in clusters)
    total_n = sum(n for _, n in clusters)
    k_clusters = len(clusters)

    if total_n <= 0:
        return RateCI(total_k, 0, None, None, None, "cluster_robust_t", confidence)
    if k_clusters <= 1 or _all_alike(clusters):
        return wilson_ci(total_k, total_n, confidence)
    p_hat = total_k / total_n

    # Cluster-robust sandwich variance:
    # V = (K / (K - 1)) * (1 / N^2) * sum_c (k_c - n_c * p_hat)^2
    ss = sum((k_c - n_c * p_hat) ** 2 for k_c, n_c in clusters)
    df_correction = k_clusters / (k_clusters - 1)
    variance = df_correction * (ss / (total_n * total_n))
    se = math.sqrt(variance)

    t_crit = t_quantile(_two_sided(confidence), k_clusters - 1)
    margin = t_crit * se
    return RateCI(
        k=total_k,
        n=total_n,
        rate=p_hat,
        ci_lower=max(0.0, p_hat - margin),
        ci_upper=min(1.0, p_hat + margin),
        method="cluster_robust_t",
        confidence=confidence,
        df=k_clusters - 1,
    )


def cluster_bootstrap_ci(
    cluster_counts: list[tuple[int, int]],
    replications: int = BOOTSTRAP_REPLICATIONS,
    seed: int = BOOTSTRAP_SEED,
    alpha: float = 0.05,
) -> RateCI:
    """Non-parametric percentile cluster bootstrap (resampling entire fault clusters with replacement).

    A resample whose clusters hold no units has no rate: it is excluded (never counted as 0.0) and the number of
    such resamples is reported in replications_excluded. No valid resample: interval undefined (None). When every cluster
    has the same rate, every resample gives it too; the Wilson interval is returned then (method "wilson")."""
    total_k = sum(k for k, _ in cluster_counts)
    total_n = sum(n for _, n in cluster_counts)
    k_clusters = len(cluster_counts)
    confidence = 1.0 - alpha
    if total_n <= 0 or k_clusters == 0:
        return RateCI(total_k, max(total_n, 0), None, None, None, "cluster_bootstrap", confidence,
                      replications_used=0, replications_excluded=0)

    if _all_alike(cluster_counts):
        return wilson_ci(total_k, total_n, confidence)
    rng = random.Random(seed)
    estimates: list[float] = []
    excluded = 0
    for _ in range(replications):
        sample = [rng.choice(cluster_counts) for _ in range(k_clusters)]
        sample_k = sum(k for k, _ in sample)
        sample_n = sum(n for _, n in sample)
        if sample_n > 0:
            estimates.append(sample_k / sample_n)
        else:
            excluded += 1

    p_hat = total_k / total_n
    if not estimates:
        return RateCI(total_k, total_n, p_hat, None, None, "cluster_bootstrap", confidence,
                      replications_used=0, replications_excluded=excluded)
    estimates.sort()
    m = len(estimates)
    lo_idx = min(m - 1, int(math.floor(alpha / 2.0 * m)))
    hi_idx = max(0, min(m - 1, int(math.ceil((1.0 - alpha / 2.0) * m)) - 1))
    return RateCI(
        k=total_k,
        n=total_n,
        rate=p_hat,
        ci_lower=max(0.0, estimates[lo_idx]),
        ci_upper=min(1.0, estimates[hi_idx]),
        method="cluster_bootstrap",
        confidence=confidence,
        replications_used=m,
        replications_excluded=excluded,
    )


# --------------------------------------------------------------------------- paired tests

@dataclass(frozen=True)
class McNemarResult:
    n01: int  # A=0 (rejected/failed), B=1 (accepted/passed)
    n10: int  # A=1 (accepted/passed), B=0 (rejected/failed)
    total_discordant: int
    chi2: float
    p_value: float
    risk_difference: float
    odds_ratio: float | None

    def __str__(self) -> str:
        p_str = f"{self.p_value:.4f}" if self.p_value >= 0.0001 else "<0.0001"
        or_str = f"{self.odds_ratio:.2f}" if self.odds_ratio is not None else "inf"
        return (
            f"McNemar chi2={self.chi2:.3f}, p={p_str}, "
            f"discordant=(n01={self.n01}, n10={self.n10}), "
            f"risk_diff={self.risk_difference * 100.0:+.1f}%, OR={or_str}"
        )


def mcnemar_test(
    paired_outcomes: list[tuple[int, int]],
    continuity_correction: bool = True,
) -> McNemarResult:
    """McNemar's test on paired binary observations (Policy A vs Policy B).

    paired_outcomes: list of (outcome_A, outcome_B) where 1=approved/pass, 0=rejected/fail.
    Note: for NESTED policies (B's positives are a subset of A's by construction) n01 is always 0 and the test only
    restates the difference in positive counts; it says nothing about safety.
    """
    n01 = sum(1 for a, b in paired_outcomes if a == 0 and b == 1)
    n10 = sum(1 for a, b in paired_outcomes if a == 1 and b == 0)
    total_disc = n01 + n10
    total_pairs = len(paired_outcomes)

    if total_disc == 0:
        return McNemarResult(0, 0, 0, 0.0, 1.0, 0.0, None)

    if continuity_correction:
        chi2 = (max(0.0, abs(n01 - n10) - 1.0) ** 2) / total_disc
    else:
        chi2 = ((n01 - n10) ** 2) / total_disc

    # 1-degree-of-freedom survival function: P(chi2_1 > x) = erfc(sqrt(x / 2))
    p_val = math.erfc(math.sqrt(max(0.0, chi2) / 2.0))
    risk_diff = (n01 - n10) / total_pairs if total_pairs > 0 else 0.0
    odds_ratio = (n01 / n10) if n10 > 0 else None

    return McNemarResult(
        n01=n01,
        n10=n10,
        total_discordant=total_disc,
        chi2=chi2,
        p_value=p_val,
        risk_difference=risk_diff,
        odds_ratio=odds_ratio,
    )


# --------------------------------------------------------------------------- agreement

@dataclass(frozen=True)
class KappaResult:
    kappa: float | None
    observed_agreement: float | None
    expected_agreement: float | None
    se: float | None
    ci_lower: float | None
    ci_upper: float | None
    n: int
    note: str = ""

    @property
    def defined(self) -> bool:
        return self.kappa is not None

    def __str__(self) -> str:
        po = f"{self.observed_agreement * 100.0:.1f}%" if self.observed_agreement is not None else "n/a"
        pe = f"{self.expected_agreement * 100.0:.1f}%" if self.expected_agreement is not None else "n/a"
        if self.kappa is None:
            return f"Cohen's kappa undefined ({self.note}; P_o={po}, P_e={pe}, N={self.n})"
        return (
            f"Cohen's kappa={self.kappa:.3f} (95% CI [{self.ci_lower:.3f}, {self.ci_upper:.3f}], "
            f"P_o={po}, P_e={pe}, N={self.n})"
        )


def cohen_kappa(rater1_labels: Sequence[str], rater2_labels: Sequence[str]) -> KappaResult:
    """Cohen's kappa for inter-rater agreement. Undefined (kappa None) with no items, or when the expected
    agreement is 1 (both raters used one and the same category): agreement is then not distinguishable from chance."""
    if len(rater1_labels) != len(rater2_labels):
        raise ValueError("Rater label sequences must have equal length")
    n = len(rater1_labels)
    if n == 0:
        return KappaResult(None, None, None, None, None, None, 0, note="no rated items")

    categories = sorted(set(rater1_labels) | set(rater2_labels))
    c1 = Counter(rater1_labels)
    c2 = Counter(rater2_labels)

    observed_matches = sum(1 for a, b in zip(rater1_labels, rater2_labels) if a == b)
    p_o = observed_matches / n

    p_e = sum((c1[cat] / n) * (c2[cat] / n) for cat in categories)
    if math.isclose(p_e, 1.0):
        return KappaResult(None, p_o, p_e, None, None, None, n,
                           note="expected agreement is 1 (both raters used a single category)")
    kappa = (p_o - p_e) / (1.0 - p_e)
    # Large sample variance of Cohen's kappa
    var = (p_o * (1.0 - p_o)) / (n * ((1.0 - p_e) ** 2))
    se = math.sqrt(max(0.0, var))

    z = normal_quantile(0.975)
    return KappaResult(
        kappa=kappa,
        observed_agreement=p_o,
        expected_agreement=p_e,
        se=se,
        ci_lower=max(-1.0, kappa - z * se),
        ci_upper=min(1.0, kappa + z * se),
        n=n,
    )
