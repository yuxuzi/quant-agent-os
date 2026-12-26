"""Known answers for `performance.link_carino`, which links per-period effects (1.1 plan, B6)."""

import math

import numpy as np
import pytest

from quant_toolbox.performance import link_carino


def test_two_periods_link_to_the_carino_scaled_effects() -> None:
    # Period 1 returns 10% (sources 6% and 4%); period 2 returns -5% (sources -2% and -3%).
    effects = np.array([[0.06, 0.04], [-0.02, -0.03]])
    returns = np.array([0.10, -0.05])
    compounded = 1.10 * 0.95 - 1.0

    linked = link_carino(effects, returns)

    k1 = math.log(1.10) / 0.10
    k2 = math.log(0.95) / -0.05
    k = math.log(1.0 + compounded) / compounded
    expected = (k1 * np.array([0.06, 0.04]) + k2 * np.array([-0.02, -0.03])) / k
    np.testing.assert_allclose(linked, expected, rtol=1e-12)


def test_the_linked_effects_sum_to_the_compounded_return() -> None:
    rng = np.random.default_rng(11)
    sources = rng.normal(0.0, 0.01, size=(250, 5))
    returns = sources.sum(axis=1)

    linked = link_carino(sources, returns)

    assert linked.sum() == pytest.approx(np.prod(1.0 + returns) - 1.0, abs=1e-12)


def test_a_flat_period_links_with_scale_one_and_a_flat_total_links_to_its_effects() -> None:
    effects = np.array([[0.0, 0.0], [0.02, 0.01]])
    linked = link_carino(effects, np.array([0.0, 0.03]))
    assert linked.sum() == pytest.approx(0.03, abs=1e-12)

    # A period of zero scales by one: its effects enter unchanged, as the linked total's share.
    offsetting = np.array([[0.0], [0.01], [-0.01]])
    linked = link_carino(offsetting, np.array([0.0, 0.01, -0.01]))
    assert linked.sum() == pytest.approx(1.01 * 0.99 - 1.0, abs=1e-12)


def test_a_single_period_links_to_itself() -> None:
    np.testing.assert_allclose(
        link_carino(np.array([[0.03, -0.01]]), np.array([0.02])), [0.03, -0.01]
    )


def test_effects_that_do_not_sum_to_the_period_return_are_refused() -> None:
    with pytest.raises(ValueError, match="must sum to its return"):
        link_carino(np.array([[0.06, 0.03]]), np.array([0.10]))


def test_shapes_and_a_total_loss_are_refused() -> None:
    with pytest.raises(ValueError, match="one row per period"):
        link_carino(np.array([0.1, 0.2]), np.array([0.3]))
    with pytest.raises(ValueError, match="one return per period"):
        link_carino(np.array([[0.1], [0.2]]), np.array([0.3]))
    with pytest.raises(ValueError, match="cannot be linked"):
        link_carino(np.array([[-1.0]]), np.array([-1.0]))
    with pytest.raises(ValueError, match="finite"):
        link_carino(np.array([[np.nan]]), np.array([np.nan]))


def test_link_carino_share_adds_up_across_leaves_to_the_total_linked_effect() -> None:
    from quant_toolbox.performance import link_carino_share

    leaf_a = np.array([0.010, -0.004, 0.006])
    leaf_b = np.array([0.002, 0.012, -0.001])
    total = leaf_a + leaf_b
    both = np.column_stack([leaf_a, leaf_b])
    linked = link_carino(both, total)
    share_a, share_b = link_carino_share(leaf_a, total), link_carino_share(leaf_b, total)
    assert share_a + share_b == pytest.approx(linked.sum(), abs=1e-12)
    assert share_a == pytest.approx(linked[0], abs=1e-12)
    assert share_b == pytest.approx(linked[1], abs=1e-12)
    assert linked.sum() == pytest.approx(math.prod(1 + total) - 1, abs=1e-12)
    assert np.allclose(link_carino_share(both, total), linked, atol=1e-15)
    # leaves that do not sum to the total still link on the total's coefficients, so shares add
    other = np.array([0.001, 0.0, 0.002])
    assert link_carino_share(leaf_a, total) + link_carino_share(other, total) == pytest.approx(
        link_carino_share(leaf_a + other, total), abs=1e-15
    )


def test_link_carino_share_refuses_a_bad_shape_and_a_total_loss() -> None:
    from quant_toolbox.performance import link_carino_share

    with pytest.raises(ValueError, match="one return per period"):
        link_carino_share(np.array([0.01, 0.02]), np.array([0.01]))
    with pytest.raises(ValueError, match="-100%"):
        link_carino_share(np.array([0.01, 0.02]), np.array([0.01, -1.0]))
