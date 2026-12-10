from __future__ import annotations

import logging
import os
import warnings
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Callable, Dict, List, Optional, Union

from modelon.impact.client.configuration import Experimental
from modelon.impact.client.entities.custom_function import (
    CustomFunction,
    _build_stored_custom_function,
)
from modelon.impact.client.entities.interfaces.model import ModelInterface
from modelon.impact.client.entities.model_executable import ModelExecutable
from modelon.impact.client.entities.project import Project
from modelon.impact.client.exceptions import ExperimentDefinitionReadOnlyError
from modelon.impact.client.experiment_definition._from_dict import (
    build_experiment_definition,
)
from modelon.impact.client.experiment_definition.model_based import (
    SimpleModelicaExperimentDefinition,
)
from modelon.impact.client.experiment_definition.modifiers import Enumeration
from modelon.impact.client.operations.fmu_import import FMUImportOperation
from modelon.impact.client.operations.model_executable import (
    CachedModelExecutableOperation,
    ModelExecutableOperation,
)
from modelon.impact.client.options import (
    CompilerOptions,
    ProjectExecutionOptions,
    RuntimeOptions,
    SimulationOptions,
    SolverOptions,
)
from modelon.impact.client.sal.exceptions import HTTPError

if TYPE_CHECKING:
    from modelon.impact.client.entities.case import Case
    from modelon.impact.client.entities.experiment import Experiment
    from modelon.impact.client.entities.external_result import ExternalResult
    from modelon.impact.client.experiment_definition.initialize_from import (
        LatestExperiment,
        LatestExperimentCase,
    )
    from modelon.impact.client.operations.base import BaseOperation
    from modelon.impact.client.sal.modeling import ModelingService
    from modelon.impact.client.sal.service import Service

    CaseOrExperimentOrExternalResult = Union[
        Case, Experiment, ExternalResult, LatestExperiment, LatestExperimentCase
    ]

logger = logging.getLogger(__name__)


@dataclass
class ModelParameter:
    name: str


@dataclass
class ExtendsClause:
    class_name: str


# In the server and among Impact developers, a saved experiment definition is the
# "editable" one and the definition this client builds and runs is the "runnable" one.
@dataclass
class SavedExperimentDefinition:
    """An experiment definition saved on the server for a model.

    Saved definitions have an ID and a name, belong to a project, and one of a model's
    saved definitions can be its default. The experiment definition itself is in
    'definition': pass it to Workspace.execute to run it, or change it and save it back
    with Model.update_saved_experiment_definition.

    """

    id: str
    name: str
    model_name: str
    project_id: str
    created: str
    last_modified: str
    is_default: bool
    is_read_only: bool
    definition: SimpleModelicaExperimentDefinition


ExperimentDefinitionEntry = SavedExperimentDefinition  # For compatibility

CompilationOperations = Union[ModelExecutableOperation, CachedModelExecutableOperation]

RuntimeOptionsOrDict = Union[RuntimeOptions, Dict[str, Any]]
CompilerOptionsOrDict = Union[CompilerOptions, Dict[str, Any]]
SimulationOptionsOrDict = Union[SimulationOptions, Dict[str, Any]]
SolverOptionsOrDict = Union[SolverOptions, Dict[str, Any]]


def to_domain_parameter_value(
    param_data: Dict[str, Any]
) -> Union[str, int, float, bool, Enumeration]:
    return (
        Enumeration(param_data["value"])
        if param_data.get("dataType", "") == "ENUMERATION"
        else param_data["value"]
    )


def _to_editable_experiment_content(
    definition: SimpleModelicaExperimentDefinition,
) -> Dict[str, Any]:
    """Converts an experiment definition into the editable experiment content accepted
    by the experiment-definition create/update endpoints.

    The editable schema only allows a subset of the executable v3 model settings; the
    class name comes from the endpoint URL.

    """
    base = definition.to_dict()["experiment"]["base"]
    modelica = base["model"]["modelica"]
    base["model"]["modelica"] = {
        key: modelica[key]
        for key in ("compilerOptions", "runtimeOptions", "compilerLogLevel")
        if key in modelica
    }
    return {"base": base}


def _name_or_current(
    name: Optional[str],
    metadata: Optional[Dict[str, Any]],
    experiment_definition_id: str,
) -> str:
    """Returns the given name, or the definition's current name if none is given."""
    if name is not None:
        return name
    if metadata is None:
        raise ValueError(
            "Could not resolve the current name of experiment definition "
            f"'{experiment_definition_id}'; pass 'name' explicitly."
        )
    return metadata["name"]


def _assert_valid_compilation_options(
    compiler_options: Optional[CompilerOptionsOrDict] = None,
    runtime_options: Optional[RuntimeOptionsOrDict] = None,
) -> None:
    if compiler_options is not None and not isinstance(
        compiler_options, (CompilerOptions, dict)
    ):
        raise TypeError(
            "Compiler options object must either be a dictionary or an "
            "instance of CompilerOptions class!"
        )
    if runtime_options is not None and not isinstance(
        runtime_options, (RuntimeOptions, dict)
    ):
        raise TypeError(
            "Runtime options object must either be a dictionary or an "
            "instance of RuntimeOptions class!"
        )


class Model(ModelInterface):
    """Class containing Model functionalities."""

    def __init__(
        self,
        class_name: str,
        workspace_id: str,
        project_id: str,
        service: Service,
        modeling_sal_getter: Optional[Callable[[], "ModelingService"]] = None,
    ):
        self._class_name = class_name
        self._workspace_id = workspace_id
        self._project_id = project_id
        self._sal = service
        self._modeling_sal_getter = modeling_sal_getter

    def __repr__(self) -> str:
        return f"Model name '{self._class_name}'"

    def __eq__(self, obj: object) -> bool:
        return isinstance(obj, Model) and obj._class_name == self._class_name

    @property
    def name(self) -> str:
        """Model name."""
        return self._class_name

    def compile(
        self,
        compiler_options: CompilerOptionsOrDict,
        runtime_options: Optional[RuntimeOptionsOrDict] = None,
        compiler_log_level: str = "warning",
        fmi_target: str = "me",
        fmi_version: str = "2.0",
        platform: str = "auto",
        force_compilation: bool = False,
    ) -> CompilationOperations:
        """Compiles the model to an FMU. Returns an ModelExecutableOperation class
        object.

        Args:
            compiler_options: An compilation options class instance of
                CompilerOptions or a dictionary object containing the
                compiler options.
            runtime_options: An runtime options class instance of
                RuntimeOptions or a dictionary object containing the
                runtime options. Default: None.
            compiler_log_level: The logging for the compiler. Possible values are
                "error", "warning", "info", "verbose" and "debug". Default: 'warning'.
            fmi_target: Compiler target. Possible values are 'me' and 'cs'.
                Default: 'me'.
            fmi_version: The FMI version. Valid options are '1.0' and '2.0'.
                Default: '2.0'.
            platform: Platform for FMU binary.The OS running the Impact server must
                match the environment that runs the compiled FMU. This is necessary as
                the binaries packaged with the FMU are based on the platform generating
                the FMU. For example, if the Impact server is running Linux the binary
                in the downloaded FMU is compiled for Linux. The downloaded FMU can
                then not be simulated on Windows. Default: 'auto'. Supported
                options are:-

                - 'auto': platform is selected automatically
                - "linux64": generate a 32 bit FMU
                - "win64": generate a 64 bit FMU

            force_compilation: Force a model compilation.

        Returns:
            An ModelExecutableOperation class object.

        Example::

            compile_ops=model.compile(compiler_options)
            compile_ops.cancel()
            compile_ops.status
            compiler_options=custom_function.get_compiler_options().with_values(include_protected_variables=False)
            runtime_options={'cs_solver':0}
            model.compile(compiler_options, runtime_options).wait()
            model.compile({'include_protected_variables':False}).wait()

        """
        _assert_valid_compilation_options(
            compiler_options=compiler_options, runtime_options=runtime_options
        )
        compiler_options = (
            dict(compiler_options)
            if isinstance(compiler_options, CompilerOptions)
            else compiler_options
            if isinstance(compiler_options, dict)
            else {}
        )
        runtime_options = (
            dict(runtime_options)
            if isinstance(runtime_options, RuntimeOptions)
            else runtime_options
            if isinstance(runtime_options, dict)
            else {}
        )

        body = {
            "input": {
                "class_name": self._class_name,
                "compiler_options": compiler_options,
                "runtime_options": runtime_options,
                "compiler_log_level": compiler_log_level,
                "fmi_target": fmi_target,
                "fmi_version": fmi_version,
                "platform": platform,
            }
        }
        if not force_compilation:
            fmu_id, modifiers = self._sal.model_executable.fmu_setup(
                self._workspace_id, body, True
            )
            modifiers_dict = {
                modifier["name"]: to_domain_parameter_value(modifier)
                for modifier in modifiers
            }
            if fmu_id:
                return CachedModelExecutableOperation[ModelExecutable](
                    self._workspace_id,
                    fmu_id,
                    self._sal,
                    ModelExecutable.from_operation,
                    None,
                    modifiers_dict,
                )

        # No cached FMU, setup up a new one
        fmu_id, _ = self._sal.model_executable.fmu_setup(
            self._workspace_id, body, False
        )

        return ModelExecutableOperation[ModelExecutable](
            self._workspace_id,
            self._sal.model_executable.compile_model(self._workspace_id, fmu_id),
            self._sal,
            ModelExecutable.from_operation,
        )

    def _saved_experiment_definition_from_item(
        self, item: Dict[str, Any]
    ) -> SavedExperimentDefinition:
        base = item["experiment"]["base"]
        analysis = base["analysis"]
        cf_meta = self._sal.custom_function.custom_function_get(
            self._workspace_id, analysis["type"]
        )
        params = {p["name"]: p["value"] for p in analysis.get("parameters", [])}
        custom_function = _build_stored_custom_function(
            self._workspace_id, cf_meta, self._sal, params
        )
        definition = build_experiment_definition(
            item["experiment"],
            custom_function,
            self._workspace_id,
            self._sal,
            model=self,
        )
        # Experiment definitions are always defined for a model, the API
        # never returns an FMU based definition here.
        assert isinstance(definition, SimpleModelicaExperimentDefinition)
        meta = item["metadata"]
        return SavedExperimentDefinition(
            id=item["id"],
            name=meta["name"],
            model_name=meta["modelName"],
            project_id=meta["projectId"],
            created=meta["created"],
            last_modified=meta["lastModified"],
            is_default=meta["isDefault"],
            is_read_only=meta["isReadOnly"],
            definition=definition,
        )

    @Experimental
    def get_saved_experiment_definitions(
        self,
        extends: Optional[List[str]] = None,
    ) -> List[SavedExperimentDefinition]:
        """Returns the experiment definitions saved on the server for this model.

        A saved definition that can't be read, e.g. because its custom function is
        gone, is left out with a warning.

        Args:
            extends: The class names this model extends. Definitions saved for those
                classes are included too, as read-only. Default: None, which includes
                only the definitions saved for this model.

        Example::

            saved = model.get_saved_experiment_definitions()[0]
            experiment = workspace.execute(saved.definition).wait()

        """
        resp = self._sal.workspace.experiment_definitions_get(
            self._workspace_id, self._class_name, extends=extends
        )
        entries = []
        for item in resp["data"]["items"]:
            try:
                entries.append(self._saved_experiment_definition_from_item(item))
            except HTTPError as err:
                logger.warning(
                    "Skipping saved experiment definition '%s' (id: %s) as it could "
                    "not be resolved: %s",
                    item.get("metadata", {}).get("name"),
                    item.get("id"),
                    err,
                )
        return entries

    @Experimental
    def get_experiment_definitions(
        self,
        extends: Optional[List[str]] = None,
    ) -> List[SavedExperimentDefinition]:
        """Deprecated, use 'get_saved_experiment_definitions' method."""
        warnings.warn(
            "The 'get_experiment_definitions' method is deprecated, use "
            "'get_saved_experiment_definitions' method instead!",
            category=DeprecationWarning,
            stacklevel=2,
        )
        return self.get_saved_experiment_definitions(extends=extends)

    @Experimental
    def save_default_experiment_definition(
        self,
        custom_function: CustomFunction,
        name: Optional[str] = None,
        is_default: bool = False,
    ) -> SavedExperimentDefinition:
        """Saves a new experiment definition for this model, filled with defaults.

        The definition is populated with default parameter and option values
        resolved from the custom function's signature, with the model's Modelica
        experiment annotations (e.g. StartTime, StopTime, Tolerance) overriding
        those defaults where applicable.

        The server stores it in the project of the workspace that holds the
        model's library. A model whose library is in a read-only project, such
        as the Modelica Standard Library, has it stored in the default project
        of the workspace instead.

        Args:
            custom_function: The custom function to build the definition for.
            name: Name for the saved experiment definition. Default: None, which
                means a placeholder name is used.
            is_default: Whether to make this saved experiment definition the
                default for the model. Default: False.

        Example::

            with workspace.new_modeling_session() as session:
                model = session.get_model("LibA.Model")
                dynamic = workspace.get_custom_function("dynamic")
                saved = model.save_default_experiment_definition(
                    dynamic, name="My experiment"
                )
                experiment = workspace.execute(saved.definition).wait()

        """
        modeling_sal = self._require_modeling_session(
            "save_default_experiment_definition"
        )
        annotations = modeling_sal().get_experiment_annotations(self._class_name)
        template = self._sal.workspace.experiment_definition_template_get(
            self._workspace_id,
            self._class_name,
            custom_function_type=custom_function.name,
            experiment_annotations=annotations,
        )
        resp = self._sal.workspace.experiment_definition_create(
            self._workspace_id,
            self._class_name,
            name=name or template["data"]["metadata"]["name"],
            experiment=template["data"]["experiment"],
            is_default=is_default,
        )
        return self._saved_experiment_definition_from_item(resp["data"])

    @Experimental
    def update_saved_experiment_definition(
        self,
        experiment_definition_id: str,
        definition: SimpleModelicaExperimentDefinition,
        name: Optional[str] = None,
        is_default: bool = False,
    ) -> SavedExperimentDefinition:
        """Replaces the experiment definition saved under an ID for this model.

        The saved definition is replaced with the given one, and so are its name
        and default flag.

        Requires an active modeling session, since a definition inherited from
        a parent class via 'extends' can only be recognized as read-only by
        resolving the model's extends clauses.

        Args:
            experiment_definition_id: The ID of the saved experiment definition
                to update, e.g. from get_saved_experiment_definitions().
            definition: The experiment definition to save under that ID.
            name: New name for the saved experiment definition. Default: None,
                which keeps the existing name unchanged.
            is_default: Whether to make this saved experiment definition the
                default for the model. Default: False.

        Example::

            with workspace.new_modeling_session() as session:
                model = session.get_model("LibA.Model")
                saved = model.get_saved_experiment_definitions()[0]
                definition = saved.definition.with_modifiers({'inertia1.J': 2})
                updated = model.update_saved_experiment_definition(
                    saved.id, definition, is_default=saved.is_default
                )

        Raises:
            ExperimentDefinitionReadOnlyError: If the saved experiment definition
                is read-only, e.g. because it belongs to a read-only project or is
                inherited from a parent class via 'extends'.

        """
        extends = self._extends_class_names()
        metadata = self._writable_saved_experiment_definition_metadata(
            experiment_definition_id, extends, "updated"
        )
        resp = self._sal.workspace.experiment_definition_update(
            self._workspace_id,
            self._class_name,
            experiment_definition_id,
            name=_name_or_current(name, metadata, experiment_definition_id),
            experiment=_to_editable_experiment_content(definition),
            is_default=is_default,
            extends=extends,
        )
        return self._saved_experiment_definition_from_item(resp["data"])

    @Experimental
    def update_saved_experiment_definition_metadata(
        self,
        experiment_definition_id: str,
        name: Optional[str] = None,
        is_default: bool = False,
    ) -> SavedExperimentDefinition:
        """Renames a saved experiment definition of this model or makes it the model's
        default, keeping the definition itself unchanged.

        Requires an active modeling session, since a definition inherited from
        a parent class via 'extends' can only be recognized as read-only by
        resolving the model's extends clauses.

        Args:
            experiment_definition_id: The ID of the saved experiment definition
                to update, e.g. from get_saved_experiment_definitions().
            name: New name for the saved experiment definition. Default: None,
                which keeps the existing name unchanged.
            is_default: True makes this saved experiment definition the default
                for the model. False leaves the model's current default unchanged.
                Default: False.

        Example::

            with workspace.new_modeling_session() as session:
                model = session.get_model("LibA.Model")
                saved = model.get_saved_experiment_definitions()[0]
                model.update_saved_experiment_definition_metadata(
                    saved.id, name="Baseline", is_default=True
                )

        Raises:
            ExperimentDefinitionReadOnlyError: If the saved experiment definition
                is read-only, e.g. because it belongs to a read-only project or is
                inherited from a parent class via 'extends'.

        """
        extends = self._extends_class_names()
        metadata = self._writable_saved_experiment_definition_metadata(
            experiment_definition_id, extends, "updated"
        )
        resp = self._sal.workspace.experiment_definition_metadata_update(
            self._workspace_id,
            self._class_name,
            experiment_definition_id,
            name=_name_or_current(name, metadata, experiment_definition_id),
            is_default=is_default,
            extends=extends,
        )
        return self._saved_experiment_definition_from_item(resp["data"])

    @Experimental
    def delete_saved_experiment_definition(self, experiment_definition_id: str) -> None:
        """Deletes a saved experiment definition of this model.

        If the deleted definition was the model's default, the server picks
        another of the model's saved definitions as the default.

        Requires an active modeling session, since a definition inherited from
        a parent class via 'extends' can only be recognized as read-only by
        resolving the model's extends clauses.

        Args:
            experiment_definition_id: The ID of the saved experiment definition
                to delete, e.g. from get_saved_experiment_definitions().

        Example::

            with workspace.new_modeling_session() as session:
                model = session.get_model("LibA.Model")
                saved = model.get_saved_experiment_definitions()[0]
                model.delete_saved_experiment_definition(saved.id)

        Raises:
            ExperimentDefinitionReadOnlyError: If the saved experiment definition
                is read-only, e.g. because it belongs to a read-only project or is
                inherited from a parent class via 'extends'.

        """
        extends = self._extends_class_names()
        self._writable_saved_experiment_definition_metadata(
            experiment_definition_id, extends, "deleted"
        )
        self._sal.workspace.experiment_definition_delete(
            self._workspace_id,
            self._class_name,
            experiment_definition_id,
            extends=extends,
        )

    def _extends_class_names(self) -> List[str]:
        return [clause.class_name for clause in self.get_extends_clauses()]

    def _writable_saved_experiment_definition_metadata(
        self, experiment_definition_id: str, extends: List[str], change: str
    ) -> Optional[Dict[str, Any]]:
        """Returns the raw metadata dict of an experiment definition about to be
        changed, or None if it can't be found, and refuses a read-only one.

        A definition that can't be found is left for the server to report.

        """
        metadata = self._get_saved_experiment_definition_metadata(
            experiment_definition_id, extends
        )
        if metadata is not None and metadata["isReadOnly"]:
            raise ExperimentDefinitionReadOnlyError(
                f"The saved experiment definition '{experiment_definition_id}' is "
                f"read-only and cannot be {change}. It belongs to a read-only "
                "project or is inherited from a parent class via 'extends'."
            )
        return metadata

    def _get_saved_experiment_definition_metadata(
        self, experiment_definition_id: str, extends: List[str]
    ) -> Optional[Dict[str, Any]]:
        """Returns the raw metadata dict for an experiment definition of this model, or
        None if it can't be found.

        Reads the metadata directly to avoid the cost of resolving the full definition.
        The model's extends clauses are passed so that a definition inherited from a
        parent class is included in the lookup.

        """
        resp = self._sal.workspace.experiment_definitions_get(
            self._workspace_id, self._class_name, extends=extends
        )
        for item in resp["data"]["items"]:
            if item["id"] == experiment_definition_id:
                return item["metadata"]
        return None

    def new_experiment_definition(
        self,
        custom_function: CustomFunction,
        *,
        fmi_target: str = "me",
        fmi_version: str = "2.0",
        platform: str = "auto",
        compiler_log_level: str = "warning",
        compiler_options: Optional[CompilerOptionsOrDict] = None,
        runtime_options: Optional[RuntimeOptionsOrDict] = None,
        solver_options: Optional[SolverOptionsOrDict] = None,
        simulation_options: Optional[SimulationOptionsOrDict] = None,
        simulation_log_level: str = "WARNING",
        initialize_from: Optional[CaseOrExperimentOrExternalResult] = None,
    ) -> SimpleModelicaExperimentDefinition:
        """Returns a new experiment definition using this Model.

        The definition is not saved on the server. To save one for this model, see
        save_default_experiment_definition and update_saved_experiment_definition.

        Args:
            custom_function: The custom function to use for this experiment.
            fmi_target: Compiler target. Possible values are 'me' and 'cs'.
            Default: 'me'.
            fmi_version: The FMI version. Valid options are '1.0' and '2.0'.
            Default: '2.0'.
            platform: Platform for FMU binary.The OS running the Impact server must
                match the environment that runs the compiled FMU. This is necessary as
                the binaries packaged with the FMU are based on the platform generating
                the FMU. For example, if the Impact server is running Linux the binary
                in the downloaded FMU is compiled for Linux. The downloaded FMU can
                then not be simulated on Windows. Default: 'auto'. Supported
                options are:-

                - 'auto': platform is selected automatically
                - "linux64": generate a 32 bit FMU
                - "win64": generate a 64 bit FMU
            compiler_log_level: The logging for the compiler. Possible values are
                "error", "warning", "info", "verbose" and "debug". Default: 'warning'.
            compiler_options: An compilation options class instance of
                CompilerOptions or a dictionary object containing the compiler options.
            runtime_options: An runtime options class instance of RuntimeOptions or
                a dictionary object containing the runtime options. Default: None.
            solver_options: The solver options to use for this experiment.
                By default the options is set to None, which means the default options
                for the custom_function input is used.
            simulation_options:
                The simulation_options to use for this experiment. By default the
                options is set to None, which means the default options for the
                custom_function input is used.
            simulation_log_level:
                Simulation log level for this experiment. Default is 'WARNING'.
            initialize_from: Optional entity to initialize from. An instance of
                Case, Experiment, ExternalResult, LatestExperiment or
                LatestExperimentCase. Default: None

        Example::

            model = workspace.get_model("Modelica.Blocks.Examples.PID_Controller")
            dynamic = workspace.get_custom_function('dynamic')
            solver_options = {'atol':1e-8}
            simulation_options = dynamic.get_simulation_options().
            with_values(ncp=500)
            experiment_definition = model.new_experiment_definition(
                dynamic,
                solver_options=solver_options,
                simulation_options=simulation_options
            )
            experiment = workspace.execute(experiment_definition).wait()

        """
        options = self._sal.project.project_options_get(
            self._project_id, self._workspace_id, custom_function=custom_function.name
        )
        project_options = ProjectExecutionOptions(options, custom_function.name)
        return SimpleModelicaExperimentDefinition(
            model=self,
            custom_function=custom_function,
            compiler_options=compiler_options or project_options.compiler_options,
            fmi_target=fmi_target,
            fmi_version=fmi_version,
            platform=platform,
            compiler_log_level=compiler_log_level,
            runtime_options=runtime_options or project_options.runtime_options,
            solver_options=solver_options or project_options.solver_options,
            simulation_options=simulation_options or project_options.simulation_options,
            simulation_log_level=simulation_log_level,
            initialize_from=initialize_from,
        )

    def import_fmu(
        self,
        fmu_path: str,
        class_name: Optional[str] = None,
        overwrite: bool = False,
        include_patterns: Optional[Union[str, List[str]]] = None,
        exclude_patterns: Optional[Union[str, List[str]]] = None,
        top_level_inputs: Optional[Union[str, List[str]]] = None,
        step_size: float = 0.0,
    ) -> FMUImportOperation:
        """Uploads a FMU.

        Args:
            fmu_path:
                The path for the FMU to be imported.
            class_name:
                Qualified name of generated class. By default, 'class_name' is
                set to the name of the library followed by a name based
                on the filename of the imported FMU.
            overwrite:
                Determines if any already existing files should be overwritten.
                Default: False.
            include_patterns, exclude_patterns:
                Specifies what variables from the FMU to include and/or exclude in the
                wrapper model. These two arguments are patterns or lists of patterns as
                the same kind as the argument 'filter' for the function
                'get_model_variables' in PyFMI. If both 'include_patterns' and
                'exclude_patterns' are given, then all variables that matches
                'include_patterns' but does not match 'exclude_patterns' are included.
                Derivatives and variables with a leading underscore in the name are
                always excluded.
                Default value: None (which means to include all the variables).
            top_level_inputs:
                Specify what inputs that should be kept as inputs, i.e. with or without
                the input keyword. The argument is a pattern similar to the arguments
                include_patterns and exclude_patterns. Example: If
                top_level_inputs = 'my_inputs*', then all input variables matching the
                pattern 'my_inputs*' will be generated as inputs, and all other inputs
                not matching the pattern as model variables. If top_level_inputs = '',
                then no input is imported as an input.
                Default value: None (which means all inputs are kept as inputs)
                Type: str or a list of strings
            step_size:
                Specify what value to set for the parameter for step size in the
                generated model. By default the parameter is set to zero, which
                means that the step size will be set during simulation based
                on simulation properties such as the time interval.
                This can also be manually set to any real non-negative number.
                The value of the step size parameter can also be set via the function
                set_step_size, which must be invoked before importing the model.
                Default value: 0.0 (which during simulation is set according to the
                description above).

        Example::

            workspace = client.get_workspace("test")
            package = workspace.get_model('MyPackage')
            fmu_content = package.import_fmu('C:/A.fmu').wait()
            fmu_content = package.import_fmu('C:/B.fmu',
                class_name="MyPackage.Model").wait()

        """
        resp = self._sal.project.project_get(
            self._project_id, vcs_info=False, size_info=False
        )
        project = Project(
            resp["id"],
            resp["projectType"],
            resp["storageLocation"],
            None,
            self._sal,
        )
        modelica_content = project.get_modelica_library_by_name(self._class_name)
        if not modelica_content:
            raise ValueError(
                f"No modelica package with name {self._class_name} exists "
                f"in the Project - '{project.name}'"
            )
        class_name = class_name or ".".join(
            [
                self._class_name,
                os.path.split(fmu_path)[-1].strip(".fmu"),
            ]
        )
        resp = self._sal.project.fmu_import(
            self._project_id,
            modelica_content.id,
            fmu_path,
            class_name,
            overwrite,
            include_patterns,
            exclude_patterns,
            top_level_inputs,
            step_size=step_size,
        )

        return FMUImportOperation[Model](
            resp["data"]["location"],
            self._workspace_id,
            self._project_id,
            self._sal,
            Model.from_operation,
        )

    def _require_modeling_session(
        self, method_name: str
    ) -> Callable[[], "ModelingService"]:
        if self._modeling_sal_getter is None:
            raise RuntimeError(
                "This Model instance has no modeling session. "
                f"Obtain the model via modeling_session.get_model() to enable "
                f"{method_name}()."
            )
        return self._modeling_sal_getter

    @Experimental
    def get_parameters(self) -> List[ModelParameter]:
        """Returns the parameters for this model's class.

        Example::

            with workspace.new_modeling_session() as session:
                model = session.get_model("LibA.Model")
                parameters = model.get_parameters()

        """
        modeling_sal = self._require_modeling_session("get_parameters")
        return [
            ModelParameter(name=name)
            for name in modeling_sal().get_model_parameters(self._class_name)
        ]

    @Experimental
    def get_source(self) -> str:
        """Returns the Modelica source code for this model's class.

        Example::

            with workspace.new_modeling_session() as session:
                model = session.get_model("LibA.Model")
                source = model.get_source()

        """
        modeling_sal = self._require_modeling_session("get_source")
        return modeling_sal().get_model_source(self._class_name)

    @Experimental
    def get_extends_clauses(self) -> List[ExtendsClause]:
        """Returns the extends clauses for this model's class.

        Example::

            with workspace.new_modeling_session() as session:
                model = session.get_model("LibA.Model")
                extends = model.get_extends_clauses()

        """
        modeling_sal = self._require_modeling_session("get_extends_clauses")
        return [
            ExtendsClause(class_name=name)
            for name in modeling_sal().get_extends_clauses(self._class_name)
        ]

    @Experimental
    def get_experiment_annotations(self) -> Dict[str, str]:
        """Returns the experiment annotation key-value pairs for this model's class.

        Only keys explicitly set in the model's experiment annotation block are
        returned. Keys use the raw Modelica annotation names as they appear in the
        source (e.g. ``StartTime``, ``StopTime``, ``Tolerance``). Returns an empty
        dict if no experiment keywords
        are set.

        Example::

            with workspace.new_modeling_session() as session:
                model = session.get_model("LibA.Model")
                annotations = model.get_experiment_annotations()
                # e.g. {"StartTime": "0", "StopTime": "10", "Tolerance": "1e-6"}

        """
        modeling_sal = self._require_modeling_session("get_experiment_annotations")
        return modeling_sal().get_experiment_annotations(self._class_name)

    @classmethod
    def from_operation(cls, operation: BaseOperation[Model], **kwargs: Any) -> Model:
        assert isinstance(operation, FMUImportOperation)
        return cls(**kwargs, service=operation._sal)
