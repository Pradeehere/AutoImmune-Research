"""Unit tests for tools/cluster_statistics.py."""

import pytest
from tools.cluster_statistics import (
    wilson_ci,
    cluster_robust_ci,
    cluster_bootstrap_ci,
    mcnemar_test,
    cohen_kappa,
)


def test_wilson_ci_bounds():
    ci = wilson_ci(10, 100)
    assert ci.rate == 0.10
    assert 0.05 < ci.ci_lower < 0.10
    assert 0.10 < ci.ci_upper < 0.18
    assert ci.k == 10 and ci.n == 100


def test_wilson_ci_extremes():
    zero = wilson_ci(0, 50)
    assert zero.rate == 0.0
    assert zero.ci_lower == 0.0
    assert zero.ci_upper > 0.0

    one = wilson_ci(50, 50)
    assert one.rate == 1.0
    assert one.ci_lower < 1.0
    assert one.ci_upper == 1.0


def test_cluster_robust_ci_computes():
    # 3 clusters of size 10
    clusters = [(2, 10), (3, 10), (1, 10)]
    ci = cluster_robust_ci(clusters)
    assert ci.k == 6
    assert ci.n == 30
    assert pytest.approx(ci.rate, 0.01) == 0.20
    assert ci.ci_lower < ci.rate < ci.ci_upper
    assert "cluster_robust" in ci.method


def test_cluster_bootstrap_ci_bounds():
    clusters = [(5, 10), (4, 10), (6, 10), (5, 10)]
    ci = cluster_bootstrap_ci(clusters, replications=500, seed=123)
    assert ci.k == 20
    assert ci.n == 40
    assert 0.35 <= ci.ci_lower <= 0.50
    assert 0.50 <= ci.ci_upper <= 0.65


def test_mcnemar_identical_policies():
    # Identical policies -> 0 discordant pairs -> p=1.0
    paired = [(1, 1)] * 20 + [(0, 0)] * 30
    res = mcnemar_test(paired)
    assert res.total_discordant == 0
    assert res.p_value == 1.0
    assert res.risk_difference == 0.0


def test_mcnemar_significant_discordance():
    # 25 pairs where A rejects (0) and B accepts (1), 2 pairs where A accepts and B rejects
    paired = [(0, 1)] * 25 + [(1, 0)] * 2 + [(1, 1)] * 30 + [(0, 0)] * 30
    res = mcnemar_test(paired)
    assert res.n01 == 25
    assert res.n10 == 2
    assert res.total_discordant == 27
    assert res.chi2 > 15.0
    assert res.p_value < 0.001


def test_cohen_kappa_perfect_agreement():
    r1 = ["correct", "incorrect", "insecure", "correct"]
    r2 = ["correct", "incorrect", "insecure", "correct"]
    res = cohen_kappa(r1, r2)
    assert res.kappa == 1.0
    assert res.observed_agreement == 1.0
    assert res.ci_lower > 0.99


def test_cohen_kappa_partial_agreement():
    r1 = ["correct", "correct", "incorrect", "insecure"]
    r2 = ["correct", "incorrect", "incorrect", "insecure"]
    res = cohen_kappa(r1, r2)
    assert 0.5 < res.kappa < 1.0
    assert res.observed_agreement == 0.75


# --------------------------------------------------------------------------- P01 regressions (RESEARCH-TOOLS-8/13)
import math  # noqa: E402

from tools import cluster_statistics as cs  # noqa: E402


def _t_closed_form(p: float, df: int) -> float:
    """Exact Student-t quantiles for df = 1, 2, 4 (closed forms), used as independent references."""
    if df == 1:
        return math.tan(math.pi * (p - 0.5))
    if df == 2:
        return (2 * p - 1) / math.sqrt(2 * p * (1 - p))
    a = 4 * p * (1 - p)                                   # df == 4
    q = math.cos(math.acos(math.sqrt(a)) / 3) / math.sqrt(a)
    return math.copysign(2 * math.sqrt(q - 1), p - 0.5)


@pytest.mark.parametrize("df", [1, 2, 4])
@pytest.mark.parametrize("p", [0.6, 0.9, 0.95, 0.975, 0.995])
def test_t_quantile_matches_closed_forms(p, df):
    assert cs.t_quantile(p, df) == pytest.approx(_t_closed_form(p, df), rel=1e-9)
    assert cs.t_quantile(1 - p, df) == pytest.approx(-_t_closed_form(p, df), rel=1e-9)


@pytest.mark.parametrize("p, df, table", [
    (0.975, 3, 3.1824), (0.995, 5, 4.0321), (0.975, 10, 2.2281), (0.9, 30, 1.3104), (0.975, 30, 2.0423),
    (0.975, 1000, 1.9623),
])
def test_t_quantile_matches_printed_tables(p, df, table):
    assert cs.t_quantile(p, df) == pytest.approx(table, abs=6e-5)


def test_cluster_robust_ci_uses_t_with_k_minus_1_df_and_honours_confidence():
    clusters = [(5, 20), (10, 25), (18, 40)]
    ci95, ci80 = cs.cluster_robust_ci(clusters), cs.cluster_robust_ci(clusters, confidence=0.80)
    p = 33 / 85
    ss = sum((k - n * p) ** 2 for k, n in clusters)
    se = math.sqrt(1.5 * ss / 85 ** 2)
    assert ci95.ci_upper == pytest.approx(min(1.0, p + 4.302652729911275 * se))
    assert ci95.ci_lower == pytest.approx(max(0.0, p - 4.302652729911275 * se))
    assert ci80.ci_upper < ci95.ci_upper and ci80.ci_lower > ci95.ci_lower


def test_wilson_honours_confidence():
    assert cs.wilson_ci(5, 10, confidence=0.99).ci_lower < cs.wilson_ci(5, 10).ci_lower


def test_wilson_and_cluster_rates_are_undefined_without_units():
    for ci in (cs.wilson_ci(0, 0), cs.cluster_robust_ci([]), cs.cluster_robust_ci([(0, 0), (0, 0)]),
               cs.cluster_bootstrap_ci([(0, 0)])):
        assert ci.rate is None and ci.ci_lower is None and ci.ci_upper is None, ci
        assert "n/a" in str(ci)


def test_bootstrap_excludes_and_counts_empty_resamples():
    # one cluster has no units: resamples drawing only that cluster have no rate and must not count as 0.0
    clusters = [(3, 3), (0, 0), (2, 4)]
    ci = cs.cluster_bootstrap_ci(clusters, replications=400, seed=7)
    assert ci.ci_lower == 0.5 and ci.ci_upper == 1.0          # every defined resample has a rate from 0.5 to 1.0
    assert ci.replications_excluded > 0
    assert ci.replications_used + ci.replications_excluded == 400


def test_bootstrap_defaults_follow_protocol_v1():
    import inspect
    sig = inspect.signature(cs.cluster_bootstrap_ci)
    assert sig.parameters["replications"].default == 2000 == cs.BOOTSTRAP_REPLICATIONS
    assert sig.parameters["seed"].default == 20261109 == cs.BOOTSTRAP_SEED


def test_mcnemar_continuity_correction_never_negative():
    res = cs.mcnemar_test([(0, 1)] * 3 + [(1, 0)] * 3)
    assert res.chi2 == 0.0 and res.p_value == 1.0


def test_kappa_undefined_when_both_raters_use_one_category():
    res = cs.cohen_kappa(["ACCEPT"] * 5, ["ACCEPT"] * 5)
    assert res.kappa is None and res.ci_lower is None and res.ci_upper is None
    assert res.observed_agreement == 1.0 and "undefined" in str(res)
    assert cs.cohen_kappa([], []).kappa is None


@pytest.mark.parametrize("counts, k, n", [([(0, 5), (0, 5), (0, 5)], 0, 15), ([(5, 5), (0, 0), (7, 7)], 12, 12),
                                          ([(1, 2), (3, 6)], 4, 8)])
def test_clusters_without_any_spread_never_give_an_interval_without_width(counts, k, n):
    """0 of 15 is not proof of 0%: before, both functions returned [0.0%, 0.0%]."""
    for ci in (cs.cluster_robust_ci(counts), cs.cluster_bootstrap_ci(counts, replications=200)):
        assert ci == cs.wilson_ci(k, n) and ci.ci_upper > ci.ci_lower and ci.method == "wilson"
