# Copyright (c) Microsoft Corporation.
# Licensed under the MIT License.

import base64
import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest
import requests

from fabric_cli.client import fab_api_client
from fabric_cli.core import fab_constant, fab_handle_context
from fabric_cli.core.fab_exceptions import FabricAPIError, FabricCLIError
from fabric_cli.core.hiearchy.fab_hiearchy import Item
from tests.test_commands.commands_parser import CLIExecutor


def _response(status: int = 200, payload: dict | None = None) -> requests.Response:
    response = requests.Response()
    response.status_code = status
    response._content = json.dumps(payload).encode() if payload is not None else b""
    response.headers["Content-Type"] = "application/json"
    return response


@pytest.fixture
def monitoring_http(
    monkeypatch: pytest.MonkeyPatch, monitoring_item: Item
) -> MagicMock:
    session = MagicMock(spec=requests.Session)
    session.request.return_value = _response()
    monkeypatch.setattr(fab_api_client, "_get_session", lambda: session)

    def resolve(path: str | list[str], *args: object, **kwargs: object) -> Item:
        if path in (monitoring_item.path, [monitoring_item.path]):
            return monitoring_item
        raise FabricCLIError("Not a Fabric path", fab_constant.ERROR_INVALID_PATH)

    monkeypatch.setattr(
        fab_handle_context,
        "get_command_context",
        resolve,
    )
    return session.request


class TestMonitoring:
    @pytest.mark.parametrize(
        "command,action",
        [("start", "enableDataCollection"), ("stop", "disableDataCollection")],
    )
    @pytest.mark.parametrize(
        "force,confirm", [(True, False), (False, True), (False, False)]
    )
    def test_collection_confirmation(
        self,
        command: str,
        action: str,
        force: bool,
        confirm: bool,
        monitoring_item: Item,
        monitoring_http: MagicMock,
        cli_executor: CLIExecutor,
        mock_questionary_confirm: MagicMock,
        mock_print_done: MagicMock,
    ) -> None:
        mock_questionary_confirm.return_value.ask.return_value = confirm

        cli_executor.exec_command(
            f"{command} {monitoring_item.path}" + (" -f" if force else "")
        )

        if force:
            mock_questionary_confirm.assert_not_called()
        else:
            mock_questionary_confirm.assert_called_once()
        if not (force or confirm):
            monitoring_http.assert_not_called()
            mock_print_done.assert_not_called()
            return

        monitoring_http.assert_called_once()
        request = monitoring_http.call_args.kwargs
        assert request["method"] == "post"
        assert request["url"] == (
            "https://api.fabric.microsoft.com/v1/workspaces/"
            f"{monitoring_item.workspace.id}/monitoringItems/{monitoring_item.id}/{action}"
        )
        assert not {"data", "json", "files"} & request.keys()
        mock_print_done.assert_called_once()

    def test_repeated_collection_actions(
        self,
        monitoring_item: Item,
        monitoring_http: MagicMock,
        cli_executor: CLIExecutor,
        mock_print_done: MagicMock,
    ) -> None:
        for command in ("start", "start", "stop", "stop"):
            cli_executor.exec_command(f"{command} {monitoring_item.path} -f")

        assert [
            call.kwargs["url"].rsplit("/", 1)[-1]
            for call in monitoring_http.call_args_list
        ] == [
            "enableDataCollection",
            "enableDataCollection",
            "disableDataCollection",
            "disableDataCollection",
        ]
        assert mock_print_done.call_count == 4

    def test_collection_conflict_preserves_existing_collector(
        self,
        monitoring_item: Item,
        monitoring_http: MagicMock,
        cli_executor: CLIExecutor,
        mock_fab_ui_print_error: MagicMock,
        mock_print_done: MagicMock,
    ) -> None:
        other_id = "33333333-3333-3333-3333-333333333333"
        error_code = "WSMDataCollectionAlreadyEnabledInWorkspace"
        monitoring_http.return_value = _response(
            409,
            {
                "errorCode": error_code,
                "message": "Another Monitoring item is collecting in this workspace.",
                "relatedResource": {
                    "resourceId": other_id,
                    "resourceType": "Monitoring",
                },
            },
        )

        cli_executor.exec_command(f"start {monitoring_item.path} -f")

        mock_fab_ui_print_error.assert_called_once()
        error = mock_fab_ui_print_error.call_args.args[0]
        assert isinstance(error, FabricAPIError)
        assert error.status_code == error_code
        assert "Another Monitoring item" in error.message
        mock_print_done.assert_not_called()
        monitoring_http.assert_called_once()
        request = monitoring_http.call_args.kwargs
        assert request["method"] == "post"
        assert request["url"].endswith(
            f"/monitoringItems/{monitoring_item.id}/enableDataCollection"
        )
        assert other_id not in request["url"]
        assert not {"data", "json", "files"} & request.keys()

    @pytest.mark.parametrize("command", ["start", "stop"])
    @pytest.mark.parametrize(
        "status,error_code",
        [(403, fab_constant.ERROR_FORBIDDEN), (404, fab_constant.ERROR_NOT_FOUND)],
    )
    def test_collection_errors(
        self,
        command: str,
        status: int,
        error_code: str,
        monitoring_item: Item,
        monitoring_http: MagicMock,
        cli_executor: CLIExecutor,
        mock_fab_ui_print_error: MagicMock,
        mock_print_done: MagicMock,
    ) -> None:
        monitoring_http.return_value = _response(status)

        cli_executor.exec_command(f"{command} {monitoring_item.path} -f")

        monitoring_http.assert_called_once()
        mock_fab_ui_print_error.assert_called_once()
        assert mock_fab_ui_print_error.call_args.args[0].status_code == error_code
        mock_print_done.assert_not_called()

    def test_mkdir_without_destination(
        self,
        monitoring_item: Item,
        monitoring_http: MagicMock,
        cli_executor: CLIExecutor,
        mock_print_done: MagicMock,
    ) -> None:
        monitoring_item._id = None
        monitoring_http.return_value = _response(
            201, {"id": "22222222-2222-2222-2222-222222222222"}
        )

        cli_executor.exec_command(f"mkdir {monitoring_item.path}")

        monitoring_http.assert_called_once()
        request = monitoring_http.call_args.kwargs
        assert request["method"] == "post"
        assert request["url"].endswith(
            f"/workspaces/{monitoring_item.workspace.id}/monitoringItems"
        )
        assert json.loads(request["data"]) == {
            "displayName": "monitor",
            "type": "Monitoring",
            "folderId": None,
        }
        mock_print_done.assert_called_once()

    @pytest.mark.parametrize("state", ["Enabled", "Disabled"])
    def test_get_collection_state(
        self,
        state: str,
        monitoring_item: Item,
        monitoring_http: MagicMock,
        cli_executor: CLIExecutor,
        mock_questionary_print: MagicMock,
    ) -> None:
        monitoring_http.side_effect = [
            _response(payload={"properties": {"dataCollectionState": state}}),
            _response(payload={"value": []}),
        ]

        cli_executor.exec_command(
            f"get {monitoring_item.path} -q properties.dataCollectionState"
        )

        mock_questionary_print.assert_called_once()
        assert mock_questionary_print.call_args.args[0] == state
        requests_sent = monitoring_http.call_args_list
        assert requests_sent[0].kwargs["method"] == "get"
        assert (
            requests_sent[0]
            .kwargs["url"]
            .endswith(f"/monitoringItems/{monitoring_item.id}")
        )
        assert all(call.kwargs["method"] == "get" for call in requests_sent)

    @pytest.mark.parametrize("existing", [False, True])
    @pytest.mark.parametrize("definition_format", [None, "MonitoringV1"])
    def test_definition_round_trip_does_not_change_collection(
        self,
        existing: bool,
        definition_format: str | None,
        tmp_path: Path,
        monitoring_item: Item,
        monitoring_http: MagicMock,
        cli_executor: CLIExecutor,
        mock_fab_ui_print_error: MagicMock,
    ) -> None:
        content = json.dumps(
            {
                "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/"
                "monitoring/definition/monitoringProperties/1.0.0/schema.json"
            }
        )
        metadata = {
            "id": monitoring_item.id,
            "displayName": "monitor",
            "type": "Monitoring",
            "properties": {"dataCollectionState": "Disabled"},
        }
        definition = {
            "format": "MonitoringV1",
            "parts": [
                {
                    "path": "MonitoringProperties.json",
                    "payload": base64.b64encode(content.encode()).decode(),
                    "payloadType": "InlineBase64",
                }
            ],
        }
        monitoring_http.side_effect = [
            _response(payload=metadata),
            _response(payload={"definition": definition}),
            _response(200 if existing else 201, metadata),
        ]
        format_arg = f" --format {definition_format}" if definition_format else ""
        cli_executor.exec_command(
            f'export {monitoring_item.path} -o "{tmp_path}" -f{format_arg}'
        )
        mock_fab_ui_print_error.assert_not_called()
        exported = tmp_path / monitoring_item.name
        assert json.loads(
            (exported / "MonitoringProperties.json").read_text()
        ) == json.loads(content)
        if not existing:
            monitoring_item._id = None
        cli_executor.exec_command(
            f'import {monitoring_item.path} -i "{exported}" -f{format_arg}'
        )

        mock_fab_ui_print_error.assert_not_called()
        requests_sent = monitoring_http.call_args_list
        assert len(requests_sent) == 3
        assert (
            requests_sent[1]
            .kwargs["url"]
            .endswith(f"/items/{metadata['id']}/getDefinition?format=MonitoringV1")
        )
        imported = requests_sent[2].kwargs
        assert imported["method"] == "post"
        assert imported["url"].endswith(
            f"/items/{metadata['id']}/updateDefinition" if existing else "/items"
        )
        imported_definition = json.loads(imported["data"])["definition"]
        assert imported_definition["format"] == "MonitoringV1"
        assert len(imported_definition["parts"]) == 1
        part = imported_definition["parts"][0]
        assert part["path"] == "MonitoringProperties.json"
        assert part["payloadType"] == "InlineBase64"
        assert json.loads(base64.b64decode(part["payload"])) == json.loads(content)

    def test_invalid_definition_format(
        self,
        monitoring_item: Item,
        monitoring_http: MagicMock,
        cli_executor: CLIExecutor,
        mock_fab_ui_print_error: MagicMock,
    ) -> None:
        cli_executor.exec_command(
            f"export {monitoring_item.path} -o . --format Invalid -f"
        )

        monitoring_http.assert_not_called()
        error = mock_fab_ui_print_error.call_args.args[0]
        assert error.status_code == fab_constant.ERROR_INVALID_INPUT
        assert "MonitoringV1" in error.message

    def test_unverified_portal_route_is_unsupported(
        self,
        monitoring_item: Item,
        monitoring_http: MagicMock,
        cli_executor: CLIExecutor,
        mock_fab_ui_print_error: MagicMock,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        open_browser = MagicMock()
        monkeypatch.setattr("webbrowser.open_new", open_browser)

        cli_executor.exec_command(f"open {monitoring_item.path}")

        error = mock_fab_ui_print_error.call_args.args[0]
        assert error.status_code == fab_constant.ERROR_UNSUPPORTED_COMMAND
        monitoring_http.assert_not_called()
        open_browser.assert_not_called()
