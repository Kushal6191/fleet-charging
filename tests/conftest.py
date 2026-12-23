"""Share only immutable scenario inputs and read-only benchmark results."""

import pytest

from evaluation.report import Experiment, evaluate
from fleet.data import Night, Port, Van


@pytest.fixture(scope="session")
def experiment() -> Experiment:
    return evaluate()


@pytest.fixture
def van() -> Van:
    return Van("A", 100_000, 10_000, 85_000, 5_000, 0, 50)


@pytest.fixture
def small(van: Van) -> Night:
    return Night("Bench", (van,), (Port("AC", 11), Port("DC", 50)), 60)
