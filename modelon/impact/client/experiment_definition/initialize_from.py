"""Initializing from an experiment that Impact picks when the experiment runs."""
from typing import Any, Dict

LATEST_EXPERIMENT_ID = "latest"
"""The 'initializeFrom' value that stands for the model's latest experiment."""


class LatestExperiment:
    """The model's latest experiment, picked by Impact when the experiment runs.

    Pass it as initialize_from to initialize from whichever experiment of the model
    most recently ran successfully with a single case, as it stands when the experiment
    is executed rather than when the definition is made. Impact refuses to run the
    experiment if the model has no such experiment.

    A stored experiment definition that initializes from the latest experiment reads
    back with this as its initialize_from.

    Example::

        from modelon.impact.client import LatestExperiment

        definition = model.new_experiment_definition(
            dynamic, initialize_from=LatestExperiment()
        )

    """

    def __eq__(self, other: Any) -> bool:
        return isinstance(other, LatestExperiment)

    def __hash__(self) -> int:
        return hash(LatestExperiment)

    def __repr__(self) -> str:
        return "LatestExperiment()"


class LatestExperimentCase:
    """A case of the model's latest experiment, picked by Impact when the experiment
    runs.

    Impact picks the experiment as it does for LatestExperiment, then initializes from
    the case with the given ID in it. Impact refuses to run the experiment if the model
    has no such experiment.

    A stored experiment definition that initializes from a case of the latest
    experiment reads back with this as its initialize_from.

    Args:
        case_id: The ID of the case in the latest experiment, e.g. 'case_1'.

    Example::

        from modelon.impact.client import LatestExperimentCase

        definition = model.new_experiment_definition(
            dynamic, initialize_from=LatestExperimentCase("case_1")
        )

    """

    def __init__(self, case_id: str):
        self._case_id = case_id

    @property
    def case_id(self) -> str:
        """The ID of the case in the latest experiment."""
        return self._case_id

    def to_identifier_dict(self) -> Dict[str, str]:
        """The 'initializeFromCase' value standing for this case."""
        return {"caseId": self._case_id, "experimentId": LATEST_EXPERIMENT_ID}

    def __eq__(self, other: Any) -> bool:
        return (
            isinstance(other, LatestExperimentCase) and other.case_id == self._case_id
        )

    def __hash__(self) -> int:
        return hash((LatestExperimentCase, self._case_id))

    def __repr__(self) -> str:
        return f"LatestExperimentCase({self._case_id!r})"
