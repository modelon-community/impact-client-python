"""Initializing from the model's latest experiment, or a case of it, which Impact
resolves when the experiment runs."""
from unittest.mock import MagicMock

import pytest

from modelon.impact.client import (
    LatestExperiment,
    LatestExperimentCase,
    SimpleExperimentExtension,
    SimpleFMUExperimentDefinition,
    SimpleModelicaExperimentDefinition,
)
from tests.impact.client.helpers import (
    IDs,
    create_custom_function_entity,
    create_model_entity,
)

LATEST = "latest"


def stored_definition_initialized_from(initialize_from):
    return {
        "id": "expdef-1",
        "metadata": {
            "name": "Continue from last run",
            "modelName": IDs.PID_MODELICA_CLASS_PATH,
            "projectId": IDs.PROJECT_ID_PRIMARY,
            "created": "2026-08-20T09:12:00Z",
            "lastModified": "2026-08-20T09:12:00Z",
            "isDefault": False,
            "isReadOnly": False,
        },
        "experiment": {
            "base": {
                "model": {"modelica": {"className": IDs.PID_MODELICA_CLASS_PATH}},
                "analysis": {"type": IDs.DYNAMIC_CF, "parameters": []},
                "modifiers": {"initializeFrom": initialize_from},
            }
        },
    }


def stored_definition_initialized_from_case(experiment_id, case_id):
    stored = stored_definition_initialized_from(None)
    stored["experiment"]["base"]["modifiers"] = {
        "initializeFromCase": {"experimentId": experiment_id, "caseId": case_id}
    }
    return stored


@pytest.fixture
def service():
    service = MagicMock()
    service.custom_function.custom_function_get.return_value = {
        "name": IDs.DYNAMIC_CF,
        "parameters": [],
    }
    return service


@pytest.fixture
def model(service):
    return create_model_entity(
        IDs.PID_MODELICA_CLASS_PATH,
        IDs.WORKSPACE_ID_PRIMARY,
        IDs.PROJECT_ID_PRIMARY,
        service,
    )


@pytest.fixture
def dynamic():
    return create_custom_function_entity(IDs.WORKSPACE_ID_PRIMARY, IDs.DYNAMIC_CF)


@pytest.mark.experimental
def test_a_stored_definition_initialized_from_the_latest_experiment_reads_as_such(
    service, model
):
    # Given
    service.workspace.experiment_definitions_get.return_value = {
        "data": {"items": [stored_definition_initialized_from(LATEST)]}
    }

    # When
    [entry] = model.get_saved_experiment_definitions()

    # Then
    assert entry.definition.initialize_from == LatestExperiment()


@pytest.mark.experimental
def test_reading_the_latest_experiment_does_not_look_up_an_experiment(service, model):
    """Which experiment is latest is for Impact to decide when the experiment runs, so
    reading the definition must not pick one."""
    # Given
    service.workspace.experiment_definitions_get.return_value = {
        "data": {"items": [stored_definition_initialized_from(LATEST)]}
    }

    # When
    model.get_saved_experiment_definitions()

    # Then
    service.workspace.experiment_get.assert_not_called()
    service.workspace.experiments_get.assert_not_called()


@pytest.mark.experimental
def test_a_stored_latest_experiment_is_sent_back_as_latest(service, model):
    # Given
    service.workspace.experiment_definitions_get.return_value = {
        "data": {"items": [stored_definition_initialized_from(LATEST)]}
    }
    [entry] = model.get_saved_experiment_definitions()

    # When
    config = entry.definition.to_dict()

    # Then
    assert config["experiment"]["base"]["modifiers"]["initializeFrom"] == LATEST


def test_a_model_based_definition_initialized_from_the_latest_experiment(
    model, dynamic
):
    # Given
    definition = SimpleModelicaExperimentDefinition(model, dynamic)

    # When
    config = definition.with_initialize_from(LatestExperiment()).to_dict()

    # Then
    assert config["experiment"]["base"]["modifiers"]["initializeFrom"] == LATEST


def test_an_fmu_based_definition_initialized_from_the_latest_experiment(fmu, dynamic):
    # Given
    definition = SimpleFMUExperimentDefinition(fmu, dynamic)

    # When
    config = definition.with_initialize_from(LatestExperiment()).to_dict()

    # Then
    assert config["experiment"]["base"]["modifiers"]["initializeFrom"] == LATEST


def test_an_extension_initialized_from_the_latest_experiment():
    # Given
    extension = SimpleExperimentExtension()

    # When
    config = extension.with_initialize_from(LatestExperiment()).to_dict()

    # Then
    assert config["modifiers"]["initializeFrom"] == LATEST


@pytest.mark.experimental
def test_a_stored_extension_initialized_from_the_latest_experiment_is_sent_back(
    service, model
):
    # Given
    stored = stored_definition_initialized_from(LATEST)
    del stored["experiment"]["base"]["modifiers"]
    stored["experiment"]["extensions"] = [{"modifiers": {"initializeFrom": LATEST}}]
    service.workspace.experiment_definitions_get.return_value = {
        "data": {"items": [stored]}
    }
    [entry] = model.get_saved_experiment_definitions()

    # When
    config = entry.definition.to_dict()

    # Then
    [extension] = config["experiment"]["extensions"]
    assert extension["modifiers"]["initializeFrom"] == LATEST


@pytest.mark.experimental
def test_a_stored_case_of_the_latest_experiment_reads_as_such(service, model):
    # Given
    service.workspace.experiment_definitions_get.return_value = {
        "data": {
            "items": [
                stored_definition_initialized_from_case(LATEST, IDs.CASE_ID_PRIMARY)
            ]
        }
    }

    # When
    [entry] = model.get_saved_experiment_definitions()

    # Then
    assert entry.definition.initialize_from == LatestExperimentCase(IDs.CASE_ID_PRIMARY)


@pytest.mark.experimental
def test_reading_a_case_of_the_latest_experiment_does_not_look_up_a_case(
    service, model
):
    # Given
    service.workspace.experiment_definitions_get.return_value = {
        "data": {
            "items": [
                stored_definition_initialized_from_case(LATEST, IDs.CASE_ID_PRIMARY)
            ]
        }
    }

    # When
    model.get_saved_experiment_definitions()

    # Then
    service.experiment.case_get.assert_not_called()


@pytest.mark.experimental
def test_a_stored_case_of_the_latest_experiment_is_sent_back_as_latest(service, model):
    # Given
    service.workspace.experiment_definitions_get.return_value = {
        "data": {
            "items": [
                stored_definition_initialized_from_case(LATEST, IDs.CASE_ID_PRIMARY)
            ]
        }
    }
    [entry] = model.get_saved_experiment_definitions()

    # When
    config = entry.definition.to_dict()

    # Then
    assert config["experiment"]["base"]["modifiers"]["initializeFromCase"] == {
        "experimentId": LATEST,
        "caseId": IDs.CASE_ID_PRIMARY,
    }


def test_a_model_based_definition_initialized_from_a_case_of_the_latest_experiment(
    model, dynamic
):
    # Given
    definition = SimpleModelicaExperimentDefinition(model, dynamic)

    # When
    config = definition.with_initialize_from(
        LatestExperimentCase(IDs.CASE_ID_PRIMARY)
    ).to_dict()

    # Then
    assert config["experiment"]["base"]["modifiers"]["initializeFromCase"] == {
        "experimentId": LATEST,
        "caseId": IDs.CASE_ID_PRIMARY,
    }


def test_an_fmu_based_definition_initialized_from_a_case_of_the_latest_experiment(
    fmu, dynamic
):
    # Given
    definition = SimpleFMUExperimentDefinition(fmu, dynamic)

    # When
    config = definition.with_initialize_from(
        LatestExperimentCase(IDs.CASE_ID_PRIMARY)
    ).to_dict()

    # Then
    assert config["experiment"]["base"]["modifiers"]["initializeFromCase"] == {
        "experimentId": LATEST,
        "caseId": IDs.CASE_ID_PRIMARY,
    }


def test_an_extension_initialized_from_a_case_of_the_latest_experiment():
    # Given
    extension = SimpleExperimentExtension()

    # When
    config = extension.with_initialize_from(
        LatestExperimentCase(IDs.CASE_ID_PRIMARY)
    ).to_dict()

    # Then
    assert config["modifiers"]["initializeFromCase"] == {
        "experimentId": LATEST,
        "caseId": IDs.CASE_ID_PRIMARY,
    }


def test_cases_of_the_latest_experiment_are_equal_only_with_the_same_case_id():
    assert LatestExperimentCase("case_1") == LatestExperimentCase("case_1")
    assert LatestExperimentCase("case_1") != LatestExperimentCase("case_2")
