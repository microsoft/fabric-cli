# Copyright (c) Microsoft Corporation.
# Licensed under the MIT License.

import json
import platform
from unittest.mock import ANY, patch

import pytest

from fabric_cli.core import fab_constant as constant
from fabric_cli.core.fab_types import ItemType
from tests.test_commands.conftest import (
    clean_plan_item_companion_items,
    export_item_default_format_parameters,
    export_item_format_parameters,
    export_item_invalid_format_parameters,
    export_item_types_parameters,
    export_item_with_extension_parameters,
    mkdir,
    rm,
)
from tests.test_commands.processors import generate_random_string
from tests.test_commands.utils import cli_path_join


class TestExport:
    # region EXPORT
    @export_item_with_extension_parameters
    def test_export_item_success(
        self,
        item_factory,
        cli_executor,
        mock_print_done,
        tmp_path,
        mock_print_warning,
        item_type,
        expected_file_extension,
    ):
        # Setup
        item = item_factory(item_type)

        # Reset mock
        mock_print_done.reset_mock()
        mock_print_warning.reset_mock()

        # Execute command
        cli_executor.exec_command(
            f"export {item.full_path} --output {str(tmp_path)} --force"
        )

        # Assert
        export_path = tmp_path / f"{item.display_name}.{item_type.value}"
        assert export_path.is_dir()
        files = list(export_path.iterdir())
        # Lakehouse and Graph Model export contain more files than other item types
        expected_file_count = 2
        if item_type == ItemType.LAKEHOUSE:
            expected_file_count = 4
        elif item_type == ItemType.GRAPH_MODEL:
            expected_file_count = 6

        assert len(files) == expected_file_count
        assert any(file.suffix == expected_file_extension for file in files)
        assert any(file.name == ".platform" for file in files)
        mock_print_done.assert_called_once()
        mock_print_warning.assert_called_once()

    def test_export_plan_item_success(
        self,
        workspace,
        cli_executor,
        mock_print_done,
        tmp_path,
        mock_print_warning,
        vcr_instance,
        cassette_name,
    ):
        # Setup
        item_display_name = generate_random_string(vcr_instance, cassette_name)
        item_full_path = cli_path_join(
            workspace.full_path, f"{item_display_name}.{ItemType.PLAN}"
        )
        mkdir(item_full_path)

        # Reset mock
        mock_print_done.reset_mock()
        mock_print_warning.reset_mock()

        # Execute command
        cli_executor.exec_command(
            f"export {item_full_path} --output {str(tmp_path)} --force"
        )

        # Assert
        export_path = tmp_path / f"{item_display_name}.{ItemType.PLAN.value}"
        assert export_path.is_dir()
        files = list(export_path.iterdir())
        expected_file_count = 2

        assert len(files) == expected_file_count
        assert any(file.suffix == ".json" for file in files)
        assert any(file.name == ".platform" for file in files)
        mock_print_done.assert_called_once()
        mock_print_warning.assert_called_once()

        # Cleanup
        rm(item_full_path)
        clean_plan_item_companion_items(workspace)

    @export_item_with_extension_parameters
    def test_export_item_home_directory_path_success(
        self,
        item_factory,
        cli_executor,
        mock_print_done,
        tmp_path,
        monkeypatch,
        mock_print_warning,
        item_type,
        expected_file_extension,
    ):
        # Setup
        home_dir = tmp_path / "home"
        home_dir.mkdir()
        home_dir_env = "USERPROFILE" if platform.system() == "Windows" else "HOME"
        monkeypatch.setenv(home_dir_env, str(home_dir))
        item = item_factory(item_type)
        output_dir = home_dir / "test_export"
        output_dir.mkdir()

        # Reset mock
        mock_print_done.reset_mock()
        mock_print_warning.reset_mock()

        # Execute command using ~/path notation
        cli_executor.exec_command(
            f"export {item.full_path} --output ~/test_export --force"
        )

        # Assert
        export_path = output_dir / f"{item.display_name}.{item_type.value}"
        assert export_path.is_dir()
        files = list(export_path.iterdir())
        # Lakehouse and Graph Model export contain more files than other item types
        expected_file_count = 2
        if item_type == ItemType.LAKEHOUSE:
            expected_file_count = 4
        elif item_type == ItemType.GRAPH_MODEL:
            expected_file_count = 6
        assert len(files) == expected_file_count
        assert any(file.suffix == expected_file_extension for file in files)
        assert any(file.name == ".platform" for file in files)
        mock_print_done.assert_called_once()
        mock_print_warning.assert_called_once()

    def test_export_environment_item_success(
        self,
        item_factory,
        cli_executor,
        mock_print_done,
        tmp_path,
    ):
        """Test Environment export with nested Setting/Sparkcompute.yml structure."""
        # Setup
        item = item_factory(ItemType.ENVIRONMENT)

        # Reset mock
        mock_print_done.reset_mock()

        # Execute command
        cli_executor.exec_command(
            f"export {item.full_path} --output {str(tmp_path)} --force"
        )

        # Assert
        export_path = tmp_path / f"{item.display_name}.Environment"
        assert export_path.is_dir()

        # Environment exports to: .platform + Setting/Sparkcompute.yml
        platform_file = export_path / ".platform"
        assert platform_file.is_file(), "Expected .platform file at root"

        setting_dir = export_path / "Setting"
        assert setting_dir.is_dir(), "Expected Setting/ directory"

        sparkcompute_file = setting_dir / "Sparkcompute.yml"
        assert sparkcompute_file.is_file(), "Expected Setting/Sparkcompute.yml"

        mock_print_done.assert_called_once()

    def test_export_data_agent_item_success(
        self,
        item_factory,
        cli_executor,
        mock_print_done,
        mock_print_warning,
        tmp_path,
    ):
        """Test DataAgent export with nested Files/Config/ structure."""
        item = item_factory(ItemType.DATA_AGENT)
        mock_print_done.reset_mock()
        mock_print_warning.reset_mock()

        cli_executor.exec_command(
            f"export {item.full_path} --output {str(tmp_path)} --force"
        )

        export_path = tmp_path / f"{item.display_name}.DataAgent"
        assert export_path.is_dir()
        assert {entry.name for entry in export_path.iterdir()} == {
            ".platform",
            "Files",
        }

        platform_file = export_path / ".platform"
        assert platform_file.is_file(), "Expected .platform file at root"
        platform_json = json.loads(platform_file.read_text(encoding="utf-8"))
        assert platform_json["metadata"] == {
            "type": "DataAgent",
            "displayName": item.display_name,
        }

        data_agent_config = export_path / "Files" / "Config" / "data_agent.json"
        assert data_agent_config.is_file(), "Expected Files/Config/data_agent.json"
        assert json.loads(data_agent_config.read_text(encoding="utf-8")) == {
            "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/dataAgent/definition/dataAgent/2.1.0/schema.json"
        }

        stage_config = export_path / "Files" / "Config" / "draft" / "stage_config.json"
        assert stage_config.is_file(), "Expected Files/Config/draft/stage_config.json"
        assert json.loads(stage_config.read_text(encoding="utf-8")) == {
            "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/dataAgent/definition/stageConfiguration/1.0.0/schema.json",
            "aiInstructions": None,
        }

        mock_print_done.assert_called_once()
        mock_print_warning.assert_called_once()

    @export_item_types_parameters
    def test_export_item_invalid_output_path_failure(
        self,
        item_factory,
        cli_executor,
        mock_print_done,
        assert_fabric_cli_error,
        item_type,
    ):
        # Setup
        item = item_factory(item_type)

        # Reset mock
        mock_print_done.reset_mock()

        # Execute command
        cli_executor.exec_command(
            f"export {item.full_path} --output /invalid/path --force"
        )

        # Assert
        assert_fabric_cli_error(constant.ERROR_INVALID_PATH)

    def test_export_workspace_success(
        self,
        item_factory,
        cli_executor,
        workspace,
        mock_print_done,
        tmp_path,
        mock_print_warning,
    ):
        # Setup
        notebook = item_factory(ItemType.NOTEBOOK)  # item has a definition
        spark_job_definition = item_factory(
            ItemType.SPARK_JOB_DEFINITION
        )  # item has a definition
        # item does not have a definition
        ml_model = item_factory(ItemType.ML_MODEL)

        # Reset mock
        mock_print_done.reset_mock()
        mock_print_warning.reset_mock()

        with patch("questionary.checkbox") as mock_checkbox:
            mock_checkbox.return_value.ask.return_value = [
                notebook.display_name + ".Notebook",
                spark_job_definition.display_name + ".SparkJobDefinition",
            ]

            # Execute command
            cli_executor.exec_command(
                f"export {workspace.full_path} --output {str(tmp_path)} --force"
            )

            # Assert ml_model was not an option as does not have definition
            _, call_kwargs = mock_checkbox.call_args
            assert call_kwargs["choices"] == [
                notebook.display_name + ".Notebook",
                spark_job_definition.display_name + ".SparkJobDefinition",
            ]

            mock_print_done.assert_called()
            mock_print_warning.assert_called_once()
            assert any(
                call.args[0] == "2 items exported successfully\n"
                for call in mock_print_done.mock_calls
            )

            # Assert notebook
            notebook_export_path = tmp_path / f"{notebook.display_name}.Notebook"
            assert notebook_export_path.is_dir()
            files = list(notebook_export_path.iterdir())
            assert len(files) == 2
            assert any(file.suffix == ".ipynb" for file in files)
            assert any(file.name == ".platform" for file in files)

            # Assert spark job definition
            sjd_export_path = (
                tmp_path / f"{spark_job_definition.display_name}.SparkJobDefinition"
            )
            assert sjd_export_path.is_dir()
            files = list(sjd_export_path.iterdir())
            assert len(files) == 2
            assert any(file.suffix == ".json" for file in files)
            assert any(file.name == ".platform" for file in files)

    def test_export_workspace_empty_failure(
        self, workspace, cli_executor, assert_fabric_cli_error, tmp_path
    ):
        # Execute command
        cli_executor.exec_command(
            f"export {workspace.full_path} --output {str(tmp_path)} --force"
        )

        # Assert
        assert_fabric_cli_error(constant.ERROR_INVALID_OPERATION)

    def test_export_workspace_with_no_items_supporting_export_failure(
        self, item_factory, cli_executor, assert_fabric_cli_error, workspace, tmp_path
    ):
        # Setup
        _ = item_factory(ItemType.ML_MODEL)  # item does not have a definition

        # Execute command
        cli_executor.exec_command(
            f"export {workspace.full_path} --output {str(tmp_path)} --force"
        )

        # Assert
        assert_fabric_cli_error(constant.ERROR_NOT_SUPPORTED)

    @export_item_format_parameters
    def test_export_item_format_success(
        self,
        item_factory,
        cli_executor,
        mock_print_done,
        tmp_path,
        item_type,
        export_format,
        expected_file_extensions,
        expected_folders,
    ):
        # Setup
        item = item_factory(item_type)

        # Reset mock
        mock_print_done.reset_mock()

        # Execute command
        cli_executor.exec_command(
            f"export {item.full_path} --output {str(tmp_path)} --format {export_format} --force"
        )

        # Assert
        export_path = tmp_path / f"{item.display_name}.{item_type.value}"
        assert export_path.is_dir()
        files = list(export_path.iterdir())
        # +1 for .platform file
        assert len(files) == len(expected_file_extensions) + len(expected_folders) + 1
        for ext in expected_file_extensions:
            assert any(file.suffix == ext for file in files)
        assert any(file.name == ".platform" for file in files)
        mock_print_done.assert_called_once()

    @export_item_default_format_parameters
    def test_export_item_default_format_success(
        self,
        item_factory,
        cli_executor,
        mock_print_done,
        tmp_path,
        item_type,
        expected_file_count,
    ):
        # Setup
        item = item_factory(item_type)

        # Reset mock
        mock_print_done.reset_mock()

        # Execute command without format (should use default format from definition_format_mapping)
        cli_executor.exec_command(
            f"export {item.full_path} --output {str(tmp_path)} --force"
        )

        # Assert - should use default format for each item type
        export_path = tmp_path / f"{item.display_name}.{item_type.value}"
        assert export_path.is_dir()
        files = list(export_path.iterdir())

        assert len(files) == expected_file_count
        # assert any(file.suffix == ".ipynb" for file in files)
        assert any(file.name == ".platform" for file in files)
        mock_print_done.assert_called_once()

    @export_item_invalid_format_parameters
    def test_export_item_invalid_format_failure(
        self,
        item_factory,
        cli_executor,
        assert_fabric_cli_error,
        mock_print_done,
        tmp_path,
        item_type,
        invalid_format,
    ):
        # Setup
        item = item_factory(item_type)

        # Reset mock
        mock_print_done.reset_mock()

        # Execute command
        cli_executor.exec_command(
            f"export {item.full_path} --output {str(tmp_path)} --format {invalid_format} --force"
        )

        error_messages = {
            ItemType.DEPLOYMENT_PLAN: "Invalid format. Only the following formats are supported: DeploymentPlanFormat",
            ItemType.NOTEBOOK: "Invalid format. Only the following formats are supported: .py, .ipynb",
            ItemType.SPARK_JOB_DEFINITION: "Invalid format. Only the following formats are supported: SparkJobDefinitionV1, SparkJobDefinitionV2",
            ItemType.SEMANTIC_MODEL: "Invalid format. Only the following formats are supported: TMDL, TMSL",
            ItemType.DATA_PIPELINE: "Invalid format. No formats are supported",
            ItemType.MIRRORED_DATABASE: "Invalid format. No formats are supported",
            ItemType.COSMOS_DB_DATABASE: "Invalid format. No formats are supported",
            ItemType.USER_DATA_FUNCTION: "Invalid format. No formats are supported",
            ItemType.GRAPH_QUERY_SET: "Invalid format. No formats are supported",
            ItemType.DIGITAL_TWIN_BUILDER: "Invalid format. No formats are supported",
            ItemType.LAKEHOUSE: "Invalid format. No formats are supported",
            ItemType.GRAPH_MODEL: "Invalid format. No formats are supported",
            ItemType.ONTOLOGY: "Invalid format. No formats are supported",
            ItemType.ANOMALY_DETECTOR: "Invalid format. No formats are supported",
            ItemType.EVENT_SCHEMA_SET: "Invalid format. No formats are supported",
            ItemType.ORG_APP: "Invalid format. No formats are supported",
            ItemType.PLAN: "Invalid format. No formats are supported",
            ItemType.DATA_BUILD_TOOL_JOB: "Invalid format. No formats are supported",
            ItemType.DATA_AGENT: "Invalid format. No formats are supported",
            ItemType.OPERATIONS_AGENT: "Invalid format. No formats are supported",
        }

        # Assert
        assert_fabric_cli_error(constant.ERROR_INVALID_INPUT, error_messages[item_type])

    def test_export_report_no_format_support_failure(
        self,
        item_factory,
        cli_executor,
        assert_fabric_cli_error,
        mock_print_done,
        tmp_path,
    ):
        # Setup
        report = item_factory(ItemType.REPORT)

        # Reset mock
        mock_print_done.reset_mock()

        # Execute command - Report doesn't have any format support in definition_format_mapping
        cli_executor.exec_command(
            f"export {report.full_path} --output {str(tmp_path)} --format .txt --force"
        )

        # Assert - should fail with error indicating no formats are supported
        assert_fabric_cli_error(
            constant.ERROR_INVALID_INPUT, "No formats are supported"
        )
