"""Protect the exact path and power choices, including ties and interrupted searches."""

import hashlib
import json
from dataclasses import asdict, replace

import pytest
from ortools.sat.python import cp_model

from evaluation.report import BASE, SETTINGS, Experiment, solve_audit
from fleet.data import DAYS, SLOTS, Night, scenario
from fleet.optimizer import Option, _solve, optimize
from fleet.policies import retain_ports
from fleet.simulator import POLICIES


def test_all_evaluation_solves_are_proven(experiment: Experiment) -> None:
    outcomes = [s for runs in experiment.values() for r in runs["Optimized"] for s in r.plan.solves]
    assert outcomes and set(outcomes) == {"OPTIMAL"}
    audit = solve_audit(experiment)
    assert f"proved {len(outcomes)} of {len(outcomes)}" in audit
    assert "Exact fallback count = 0" in audit


def test_entire_experiment_is_bit_stable(experiment: Experiment) -> None:
    """Compare every booking, alert, meter sample, cost, input and search outcome."""
    fingerprint = hashlib.sha256()
    for setting in SETTINGS:
        for index in range(len(DAYS)):
            for policy in POLICIES:
                run = experiment[setting][policy][index]
                fingerprint.update(json.dumps(asdict(run), sort_keys=True).encode("utf-8"))
    assert (
        fingerprint.hexdigest()
        == "5c1fbe44e96fc84d0bbe87cd880a40a16c234eb81a05957b4e49778fca20e670"
    )


@pytest.mark.parametrize("stop", [cp_model.FEASIBLE, cp_model.UNKNOWN])
def test_unproven_solution_is_discarded(
    monkeypatch: pytest.MonkeyPatch, experiment: Experiment, stop: int
) -> None:
    """A mocked stop has no readable incumbent. Enumeration must recover the same result."""
    monkeypatch.setattr(cp_model.CpSolver, "solve", lambda self, model: stop)
    night = scenario("Late returns")
    actual = retain_ports(night, optimize(night))
    expected = experiment[BASE]["Optimized"][-1].plan
    assert actual.solves and set(actual.solves) == {"EXACT_FALLBACK"}
    assert actual == replace(expected, solves=actual.solves)


def test_path_rank_breaks_equal_cost_tie(small: Night) -> None:
    # Either order charges both vans at the same price. Only one fits per slot.
    a = Option(((0, 11, 250),), 0, 8500)
    b = Option(((1, 11, 250),), 0, 8500)
    chosen, status = _solve(small, [[a, b], [a, b]], [0] * SLOTS, {(0, 11): 1, (1, 11): 1})
    assert status == "OPTIMAL"
    assert chosen == (a, b)
