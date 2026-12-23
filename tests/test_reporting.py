"""Verify aggregates, decisions and publication stability."""

from dataclasses import replace
from pathlib import Path

import pytest

from evaluation.report import (
    BASE,
    END,
    ROOT,
    SETTINGS,
    START,
    Experiment,
    Summary,
    headline,
    render,
    summarize,
    targets,
    update_readme,
    write,
)
from fleet.policies import dispatch
from fleet.simulator import POLICIES, replay


def test_experiment_complete(experiment: Experiment) -> None:
    assert tuple(experiment) == SETTINGS
    for policies in experiment.values():
        assert tuple(policies) == POLICIES
        assert all(len(runs) == 9 for runs in policies.values())


def test_pooled_baseline(experiment: Experiment) -> None:
    r = summarize(experiment[BASE]["Immediate"])
    assert (r.ready, r.count) == (355, 360)
    assert r.peak == 180
    assert r.demand == 9 * 81 * 100000


def test_cost_comparison(experiment: Experiment) -> None:
    rows = [summarize(experiment[BASE][policy]) for policy in POLICIES]
    assert rows[2].energy < rows[1].energy < rows[0].energy
    assert round(rows[2].savings(rows[0]), 4) == 0.4600


def test_warning_distribution(experiment: Experiment) -> None:
    runs = experiment[BASE]["Optimized"]
    assert summarize(runs[:7]).lead == "—"
    assert sorted(summarize(runs).leads) == [30, 45, 45, 45, 60]
    assert summarize(runs).lead == "45"


def test_thresholds_before_rounding() -> None:
    base = Summary(100, 100, 100000, 0, 20, (), 0)
    assert targets(replace(base, ready=98, energy=90000), base) == "met / met"
    assert targets(replace(base, ready=97, energy=90001), base) == "MISSED / MISSED"


def test_sensitivity_exposes_missed_target(experiment: Experiment) -> None:
    low = experiment[12, 144]
    control = tuple(
        replay(r.night, "Unshaved", dispatch(r.night, peak_pct=100)) for r in low["Heuristic"]
    )
    assert targets(summarize(control), summarize(low["Immediate"])) == "met / MISSED"
    assert targets(summarize(low["Heuristic"]), summarize(low["Immediate"])) == "met / met"


@pytest.mark.parametrize("source", ["", START, END + START, START + START + END])
def test_markers_are_guarded(source: str) -> None:
    with pytest.raises(ValueError):
        update_readme(source, "table")


def test_publication_is_idempotent(tmp_path: Path, experiment: Experiment) -> None:
    (tmp_path / "evaluation").mkdir()
    readme = tmp_path / "README.md"
    report = tmp_path / "evaluation/report.md"
    readme.write_text("intro" + START + END + "footer", encoding="utf-8")
    write(experiment, tmp_path)
    first = readme.read_bytes(), report.read_bytes()
    write(experiment, tmp_path)
    assert first == (readme.read_bytes(), report.read_bytes())
    assert first[0].startswith(b"intro") and first[0].endswith(b"footer")


def test_report_matches_clean_run(experiment: Experiment) -> None:
    assert render(experiment) == (ROOT / "evaluation/report.md").read_text(encoding="utf-8")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert readme == update_readme(readme, headline(experiment))
