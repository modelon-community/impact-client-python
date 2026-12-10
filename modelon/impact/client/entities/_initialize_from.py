from __future__ import annotations

from typing import TYPE_CHECKING, Any, Dict, Optional, Union

from modelon.impact.client.entities.external_result import ExternalResult
from modelon.impact.client.experiment_definition.initialize_from import (
    LATEST_EXPERIMENT_ID,
    LatestExperiment,
    LatestExperimentCase,
)

if TYPE_CHECKING:
    from modelon.impact.client.entities.case import Case
    from modelon.impact.client.entities.experiment import Experiment
    from modelon.impact.client.sal.service import Service


def resolve_extension_initialize_from(
    workspace_id: str,
    sal: Service,
    modifiers: Dict[str, Any],
) -> Optional[Union[Case, Experiment, LatestExperiment, LatestExperimentCase]]:
    if "initializeFrom" in modifiers:
        from modelon.impact.client.entities.experiment import Experiment

        if modifiers["initializeFrom"] == LATEST_EXPERIMENT_ID:
            # Left for Impact to resolve when the experiment runs.
            return LatestExperiment()
        resp = sal.workspace.experiment_get(workspace_id, modifiers["initializeFrom"])
        return Experiment(workspace_id, resp["id"], sal, resp)
    elif "initializeFromCase" in modifiers:
        from modelon.impact.client.entities.case import Case

        exp_id = modifiers["initializeFromCase"]["experimentId"]
        case_id = modifiers["initializeFromCase"]["caseId"]
        if exp_id == LATEST_EXPERIMENT_ID:
            # Left for Impact to resolve when the experiment runs.
            return LatestExperimentCase(case_id)
        case_data = sal.experiment.case_get(workspace_id, exp_id, case_id)
        return Case(case_data["id"], workspace_id, exp_id, sal, case_data)
    return None


def resolve_initialize_from(
    workspace_id: str,
    sal: Service,
    modifiers: Dict[str, Any],
) -> Optional[
    Union[Case, Experiment, ExternalResult, LatestExperiment, LatestExperimentCase]
]:
    if "initializeFromExternalResult" in modifiers:
        return ExternalResult(
            result_id=modifiers["initializeFromExternalResult"], service=sal
        )
    return resolve_extension_initialize_from(workspace_id, sal, modifiers)
