from unittest.mock import MagicMock

import pytest

from modelon.impact.client.entities.model import Model
from modelon.impact.client.entities.model_executable import ModelExecutable
from modelon.impact.client.operations.model_executable import (
    CachedModelExecutableOperation,
    ModelExecutableOperation,
)
from tests.files.paths import get_archived_modelica_lib_path
from tests.impact.client.helpers import ClientHelper, IDs, create_model_entity


class TestModel:
    def _compile_fmu(
        self,
        client_helper: ClientHelper,
        force_compilation=False,
        compiler_options_override=None,
        runtime_options_override=None,
        fmi_target="me",
    ):
        workspace = client_helper.workspace
        dynamic = workspace.get_custom_function("dynamic")
        compiler_options = dynamic.get_compiler_options().with_values(c_compiler="gcc")
        runtime_options = None
        model = workspace.get_model(IDs.PID_MODELICA_CLASS_PATH)
        if compiler_options_override is not None:
            compiler_options = compiler_options_override
        if runtime_options_override is not None:
            runtime_options = runtime_options_override
        fmu_ops = model.compile(
            compiler_options,
            runtime_options=runtime_options,
            force_compilation=force_compilation,
            fmi_target=fmi_target,
        )
        return fmu_ops

    @pytest.mark.vcr()
    def test_find_cached(self, client_helper: ClientHelper):
        fmu_ops_1 = self._compile_fmu(client_helper)
        assert isinstance(fmu_ops_1, ModelExecutableOperation)

        # Wait for completetion
        fmu_1 = fmu_ops_1.wait()
        assert isinstance(fmu_1, ModelExecutable)

        fmu_ops_2 = self._compile_fmu(client_helper)
        assert isinstance(fmu_ops_2, CachedModelExecutableOperation)

        # Wait for completetion
        fmu_2 = fmu_ops_2.wait()
        assert isinstance(fmu_2, ModelExecutable)
        assert fmu_1.id == fmu_2.id

    @pytest.mark.vcr()
    def test_force_compile(self, client_helper: ClientHelper):
        fmu_ops_1 = self._compile_fmu(client_helper)
        assert isinstance(fmu_ops_1, ModelExecutableOperation)

        # Wait for completetion
        fmu_1 = fmu_ops_1.wait()
        assert isinstance(fmu_1, ModelExecutable)

        fmu_ops_2 = self._compile_fmu(client_helper, force_compilation=True)

        # Wait for completetion
        fmu_2 = fmu_ops_2.wait()
        assert fmu_2.id != fmu_1.id

    @pytest.mark.vcr()
    def test_force_compile_dict_options(self, client_helper: ClientHelper):
        fmu = self._compile_fmu(
            client_helper, compiler_options_override={"c_compiler": "gcc"}
        ).wait()
        assert isinstance(fmu, ModelExecutable)

    @pytest.mark.vcr()
    def test_compile_invalid_compiler_options_type(self, client_helper: ClientHelper):
        with pytest.raises(TypeError):
            self._compile_fmu(client_helper, compiler_options_override=[]).wait()

    @pytest.mark.vcr()
    def test_compile_invalid_runtime_options_type(self, client_helper: ClientHelper):
        with pytest.raises(TypeError):
            self._compile_fmu(client_helper, runtime_options_override=[]).wait()

    @pytest.mark.vcr()
    def test_experiment_definition_default_execution_options(
        self, client_helper: ClientHelper
    ):
        workspace = client_helper.workspace
        model = workspace.get_model(IDs.PID_MODELICA_CLASS_PATH)
        dynamic = workspace.get_custom_function("dynamic")
        experiment_definition = model.new_experiment_definition(
            custom_function=dynamic,
        )
        config = experiment_definition.to_dict()
        sim_opts = config["experiment"]["base"]["analysis"]["simulationOptions"]
        assert all(
            item in sim_opts.items()
            for item in {
                "dynamic_diagnostics": False,
                "ncp": 500,
            }.items()
        )
        solver_opts = config["experiment"]["base"]["analysis"]["solverOptions"]
        assert not solver_opts
        compiler_opts = config["experiment"]["base"]["model"]["modelica"][
            "compilerOptions"
        ]
        assert all(
            item in compiler_opts.items()
            for item in {
                "generate_html_diagnostics": False,
                "include_protected_variables": False,
            }.items()
        )
        runtime_opts = config["experiment"]["base"]["model"]["modelica"][
            "runtimeOptions"
        ]
        assert not runtime_opts

    @pytest.mark.vcr()
    def test_import_fmu(self, tmpdir, client_helper: ClientHelper):
        fmu = self._compile_fmu(
            client_helper,
            compiler_options_override={"c_compiler": "gcc"},
            fmi_target="cs",
        ).wait()
        fmu_path = fmu.download(tmpdir)

        prj = client_helper.workspace.get_default_project()
        library_path = get_archived_modelica_lib_path(tmpdir)
        prj.import_modelica_library(library_path).wait()

        package = client_helper.workspace.get_model("Dynamic")
        expected_fmu_class_path = "Dynamic." + IDs.PID_MODELICA_CLASS_PATH.replace(
            ".", "_"
        )
        model = package.import_fmu(fmu_path, expected_fmu_class_path).wait()
        assert isinstance(model, Model)
        assert model.name == expected_fmu_class_path


@pytest.mark.experimental
def test_a_stored_definition_with_a_parameter_the_signature_dropped_is_listed():
    # Stored while 'dynamic' still had a 'tolerance' parameter, which it no longer
    # declares.
    service = MagicMock()
    service.workspace.experiment_definitions_get.return_value = {
        "data": {
            "items": [
                {
                    "id": "expdef-1",
                    "metadata": {
                        "name": "Old run",
                        "modelName": IDs.PID_MODELICA_CLASS_PATH,
                        "projectId": IDs.PROJECT_ID_PRIMARY,
                        "created": "2023-07-20T15:43:22Z",
                        "lastModified": "2023-09-11T07:28:42Z",
                        "isDefault": True,
                        "isReadOnly": False,
                    },
                    "experiment": {
                        "base": {
                            "model": {
                                "modelica": {"className": IDs.PID_MODELICA_CLASS_PATH}
                            },
                            "analysis": {
                                "type": IDs.DYNAMIC_CF,
                                "parameters": [
                                    {"name": "final_time", "value": 50},
                                    {"name": "tolerance", "value": 1e-5},
                                ],
                            },
                        }
                    },
                }
            ]
        }
    }
    service.custom_function.custom_function_get.return_value = {
        "name": IDs.DYNAMIC_CF,
        "parameters": [{"name": "final_time", "type": "Number", "defaultValue": 1}],
    }
    model = create_model_entity(
        IDs.PID_MODELICA_CLASS_PATH,
        IDs.WORKSPACE_ID_PRIMARY,
        IDs.PROJECT_ID_PRIMARY,
        service,
    )

    [entry] = model.get_saved_experiment_definitions()

    assert entry.id == "expdef-1"
    assert entry.definition.custom_function.parameter_values.as_raw_dict() == {
        "final_time": 50
    }
