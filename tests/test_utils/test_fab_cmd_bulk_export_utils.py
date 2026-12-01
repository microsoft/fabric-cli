# Copyright (c) Microsoft Corporation.
# Licensed under the MIT License.

import base64
import json
import platform
from argparse import Namespace
from unittest.mock import Mock, patch

import pytest

from fabric_cli.core.fab_exceptions import FabricCLIError
from fabric_cli.core.hiearchy.fab_hiearchy import Item, Tenant, Workspace
from fabric_cli.utils import fab_cmd_export_utils as utils_export
from fabric_cli.utils import fab_storage
from fabric_cli.utils.fab_cmd_bulk_export_utils import (
    create_bulk_export_payload,
    export_definition_parts_to_storage,
    is_command_supported,
    print_bulk_export_summary,
)


class TestCreateBulkExportPayload:
    def test_empty_list_returns_all_mode(self):
        result = json.loads(create_bulk_export_payload([]))
        assert result == {"items": [], "mode": "All"}

    def test_single_item_id(self):
        result = json.loads(create_bulk_export_payload(["id-1"]))
        assert result == {
            "items": [{"id": "id-1"}],
            "mode": "Selective",
        }

    def test_multiple_item_ids(self):
        ids = ["id-1", "id-2", "id-3"]
        result = json.loads(create_bulk_export_payload(ids))
        assert result["mode"] == "Selective"
        assert len(result["items"]) == 3
        assert result["items"] == [{"id": "id-1"}, {"id": "id-2"}, {"id": "id-3"}]

    def test_preserves_item_id_values(self):
        guid = "00000000-0000-0000-0000-000000000000"
        result = json.loads(create_bulk_export_payload([guid]))
        assert result["items"][0]["id"] == guid


def _make_mock_item(item_type_str: str) -> Mock:
    item = Mock()
    item.item_type = item_type_str
    return item


class TestPrintBulkExportSummary:
    @pytest.fixture
    def base_args(self):
        return Namespace(output="/tmp/export")

    @pytest.fixture
    def mock_print(self):
        with patch("fabric_cli.utils.fab_ui.print_output_format") as mock:
            yield mock

    def test_all_supported_no_unsupported(self, mock_print, base_args):
        items_support = {
            "supported_items": [
                _make_mock_item("Notebook"),
                _make_mock_item("Notebook"),
            ],
            "unsupported_items": [],
        }

        print_bulk_export_summary(base_args, items_support)

        mock_print.assert_called_once()
        call_kwargs = mock_print.call_args
        assert call_kwargs.kwargs["args"] is base_args
        data = call_kwargs.kwargs["data"][0]
        assert data["exported"] == 2
        assert data["skipped"] == 0
        assert data["output"] == "/tmp/export"
        assert "Skipped" not in call_kwargs.kwargs["message"]

    def test_with_unsupported_items_includes_skip_message(self, mock_print, base_args):
        items_support = {
            "supported_items": [_make_mock_item("Notebook")],
            "unsupported_items": [
                _make_mock_item("Dashboard"),
                _make_mock_item("Dashboard"),
                _make_mock_item("KQLDatabase"),
            ],
        }

        print_bulk_export_summary(base_args, items_support)

        mock_print.assert_called_once()
        call_kwargs = mock_print.call_args
        message = call_kwargs.kwargs["message"]
        assert "Skipped 3 items" in message
        assert "Dashboard (2)" in message
        assert "KQLDatabase (1)" in message
        data = call_kwargs.kwargs["data"][0]
        assert data["exported"] == 1
        assert data["skipped"] == 3

    def test_empty_supported_and_unsupported(self, mock_print, base_args):
        items_support = {
            "supported_items": [],
            "unsupported_items": [],
        }

        print_bulk_export_summary(base_args, items_support)

        mock_print.assert_called_once()
        data = mock_print.call_args.kwargs["data"][0]
        assert data["exported"] == 0
        assert data["skipped"] == 0

    def test_exported_types_grouped_correctly(self, mock_print, base_args):
        items_support = {
            "supported_items": [
                _make_mock_item("Notebook"),
                _make_mock_item("Report"),
                _make_mock_item("Notebook"),
            ],
            "unsupported_items": [],
        }

        print_bulk_export_summary(base_args, items_support)

        data = mock_print.call_args.kwargs["data"][0]
        assert data["exported_types"] == {"Notebook": 2, "Report": 1}
        assert data["skipped_types"] == {}

    def test_message_includes_output_path(self, mock_print, base_args):
        items_support = {
            "supported_items": [_make_mock_item("Notebook")],
            "unsupported_items": [],
        }

        print_bulk_export_summary(base_args, items_support)

        message = mock_print.call_args.kwargs["message"]
        assert "Exported 1 items to '/tmp/export'" in message


class TestExportDefinitionPartsToStorage:
    @pytest.fixture(autouse=True)
    def setup_mocks(self):
        with (
            patch(
                "fabric_cli.utils.fab_cmd_bulk_export_utils.utils_export.export_json_parts"
            ) as mock_export,
            patch(
                "fabric_cli.utils.fab_cmd_bulk_export_utils.fab_storage.get_export_path"
            ) as mock_get_path,
            patch(
                "fabric_cli.utils.fab_cmd_bulk_export_utils.utils_export.decode_payload"
            ) as mock_decode,
            patch(
                "fabric_cli.utils.fab_cmd_bulk_export_utils.fab_ui.print_grey"
            ) as mock_print,
        ):
            self.mock_export = mock_export
            self.mock_get_path = mock_get_path
            self.mock_decode = mock_decode
            self.mock_print = mock_print
            yield

    @pytest.fixture
    def base_args(self, tmp_path):
        output_dir = str(tmp_path / "export_output")
        return Namespace(output=output_dir, from_path="myws.Workspace")

    def test_workspace_export_no_parent_folders(self, base_args, tmp_path):
        export_path = str(tmp_path / "export_output")
        self.mock_get_path.return_value = {"type": "local", "path": export_path}
        self.mock_decode.return_value = {
            "definitionParts": [
                {"path": "/n1.Notebook/notebook-content.py", "payload": "content"}
            ]
        }
        response = {
            "definitionParts": [
                {"path": "/n1.Notebook/notebook-content.py", "payload": "encoded"}
            ]
        }

        export_definition_parts_to_storage(base_args, "ws1.Workspace", response)

        self.mock_decode.assert_called_once_with(response)
        self.mock_get_path.assert_called_once_with(base_args.output)
        self.mock_export.assert_called_once_with(
            base_args,
            self.mock_decode.return_value,
            {"type": "local", "path": export_path},
            definition_parts="definitionParts",
        )

    def test_nested_folder_strips_parent_prefix(self, tmp_path):
        args = Namespace(
            output=str(tmp_path / "out"),
            from_path="myws.Workspace/f1.Folder/f2.Folder",
        )
        export_path = str(tmp_path / "out")
        self.mock_get_path.return_value = {"type": "local", "path": export_path}
        self.mock_decode.return_value = {
            "definitionParts": [
                {
                    "path": "/f1/f2/n1.Notebook/notebook-content.py",
                    "payload": "data",
                },
                {"path": "/f1/f2/n1.Notebook/.platform", "payload": "{}"},
            ]
        }
        response = {
            "definitionParts": [
                {
                    "path": "/f1/f2/n1.Notebook/notebook-content.py",
                    "payload": "enc1",
                },
                {
                    "path": "/f1/f2/n1.Notebook/.platform",
                    "payload": "enc2",
                },
            ]
        }

        export_definition_parts_to_storage(args, "f2.Folder", response)

        # After stripping, paths should have the /f1 prefix removed
        exported_def = self.mock_export.call_args.args[1]
        for part in exported_def["definitionParts"]:
            assert not part["path"].startswith("/f1/")
            assert part["path"].startswith("/f2/")

    def test_deeply_nested_folders_strips_all_parent_segments(self, tmp_path):
        args = Namespace(
            output=str(tmp_path / "out"),
            from_path="myws.Workspace/f1.Folder/f2.Folder/f3.Folder",
        )
        export_path = str(tmp_path / "out")
        self.mock_get_path.return_value = {"type": "local", "path": export_path}
        self.mock_decode.return_value = {
            "definitionParts": [
                {
                    "path": "/f1/f2/f3/n1.Notebook/content.json",
                    "payload": "{}",
                },
            ]
        }
        response = {
            "definitionParts": [
                {
                    "path": "/f1/f2/f3/n1.Notebook/content.json",
                    "payload": "enc",
                },
            ]
        }

        export_definition_parts_to_storage(args, "f3.Folder", response)

        exported_def = self.mock_export.call_args.args[1]
        assert (
            exported_def["definitionParts"][0]["path"] == "/f3/n1.Notebook/content.json"
        )


def _b64_json(data: dict) -> str:
    return base64.b64encode(json.dumps(data).encode("utf-8")).decode("utf-8")


class TestBulkExportAgentItems:
    def _make_workspace(self) -> Workspace:
        tenant = Tenant(name="tenant", id="0000")
        return Workspace(name="ws1", id="ws-id", parent=tenant, type="Workspace")

    def test_is_command_supported_for_agent_items_success(self):
        workspace = self._make_workspace()
        data_agent = Item(
            name="da1", id="da-id", parent=workspace, item_type="DataAgent"
        )
        ops_agent = Item(
            name="oa1", id="oa-id", parent=workspace, item_type="OperationsAgent"
        )
        legacy_skill = Item(
            name="skill1", id="skill-id", parent=workspace, item_type="AISkill"
        )

        assert is_command_supported(data_agent) is True
        assert is_command_supported(ops_agent) is True
        with pytest.raises(FabricCLIError):
            is_command_supported(legacy_skill)

    def test_summary_groups_agent_items_and_skips_legacy_ai_skill_success(self):
        args = Namespace(output="/tmp/export")
        items_support = {
            "supported_items": [
                _make_mock_item("DataAgent"),
                _make_mock_item("OperationsAgent"),
            ],
            "unsupported_items": [
                _make_mock_item("AISkill"),
            ],
        }

        with patch("fabric_cli.utils.fab_ui.print_output_format") as mock_print:
            print_bulk_export_summary(args, items_support)

        data = mock_print.call_args.kwargs["data"][0]
        assert data["exported"] == 2
        assert data["exported_types"] == {"DataAgent": 1, "OperationsAgent": 1}
        assert data["skipped"] == 1
        assert data["skipped_types"] == {"AISkill": 1}

    def test_bulk_export_writes_nested_data_agent_and_operations_agent_files_success(
        self, tmp_path
    ):
        output_dir = tmp_path / "bulk_out"
        output_dir.mkdir()
        args = Namespace(
            output=str(output_dir),
            from_path="ws1.Workspace/parent.Folder/target.Folder",
        )
        response = {
            "definitionParts": [
                {
                    "path": "/parent/target/da1.DataAgent/.platform",
                    "payload": _b64_json({"metadata": {"type": "DataAgent"}}),
                },
                {
                    "path": "/parent/target/da1.DataAgent/Files/Config/data_agent.json",
                    "payload": _b64_json({"$schema": "dataAgent/2.1.0"}),
                },
                {
                    "path": "/parent/target/da1.DataAgent/Files/Config/draft/stage_config.json",
                    "payload": _b64_json({"aiInstructions": None}),
                },
                {
                    "path": "/parent/target/oa1.OperationsAgent/.platform",
                    "payload": _b64_json({"metadata": {"type": "OperationsAgent"}}),
                },
                {
                    "path": "/parent/target/oa1.OperationsAgent/Configurations.json",
                    "payload": _b64_json({"goals": ""}),
                },
            ]
        }

        with (
            patch("fabric_cli.utils.fab_cmd_bulk_export_utils.fab_ui.print_grey"),
            patch("fabric_cli.utils.fab_storage.fab_ui.print_grey"),
        ):
            export_definition_parts_to_storage(args, "target.Folder", response)

        da_root = output_dir / "target" / "da1.DataAgent"
        assert (da_root / ".platform").is_file()
        assert json.loads(
            (da_root / "Files" / "Config" / "data_agent.json").read_text()
        ) == {"$schema": "dataAgent/2.1.0"}
        assert json.loads(
            (da_root / "Files" / "Config" / "draft" / "stage_config.json").read_text()
        ) == {"aiInstructions": None}

        oa_root = output_dir / "target" / "oa1.OperationsAgent"
        assert (oa_root / ".platform").is_file()
        assert json.loads((oa_root / "Configurations.json").read_text()) == {
            "goals": ""
        }

    def test_data_agent_export_to_home_directory_path_success(
        self, tmp_path, monkeypatch
    ):
        home_dir = tmp_path / "home"
        output_dir = home_dir / "agent_exports" / "da1.DataAgent"
        home_dir.mkdir()
        (home_dir / "agent_exports").mkdir()
        home_env = "USERPROFILE" if platform.system() == "Windows" else "HOME"
        monkeypatch.setenv(home_env, str(home_dir))

        export_path = fab_storage.get_export_path("~/agent_exports")
        export_path["path"] = f"{export_path['path']}/da1.DataAgent"
        decoded = utils_export.decode_payload(
            {
                "definition": {
                    "parts": [
                        {
                            "path": ".platform",
                            "payload": _b64_json({"metadata": {"type": "DataAgent"}}),
                        },
                        {
                            "path": "Files/Config/data_agent.json",
                            "payload": _b64_json({"$schema": "dataAgent/2.1.0"}),
                        },
                        {
                            "path": "Files/Config/draft/stage_config.json",
                            "payload": _b64_json({"aiInstructions": None}),
                        },
                    ]
                }
            }
        )

        with patch("fabric_cli.utils.fab_storage.fab_ui.print_grey"):
            utils_export.export_json_parts(
                Namespace(), decoded["definition"], export_path
            )

        assert (output_dir / ".platform").is_file()
        assert (output_dir / "Files" / "Config" / "data_agent.json").is_file()
        assert (
            output_dir / "Files" / "Config" / "draft" / "stage_config.json"
        ).is_file()
