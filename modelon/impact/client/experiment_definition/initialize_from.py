"""Initializing from an experiment that Impact picks when the experiment runs."""
from typing import Any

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
