# Copyright (c) Microsoft Corporation.
# Licensed under the MIT License.

"""Tests for the find command — e2e (VCR) tests."""

import json
import time
from argparse import Namespace

import pytest

from fabric_cli.commands.find.fab_find import (
    _build_search_payload,
    _display_items,
    _prepare_display_items,
    find_command,
)
from fabric_cli.core.fab_exceptions import FabricCLIError
from fabric_cli.core.fab_parser_setup import create_parser_and_subparsers
from fabric_cli.core.fab_types import ItemType
from fabric_cli.errors import ErrorMessages
from tests.test_commands.commands_parser import CLIExecutor


def _assert_strings_in_mock_calls(
    strings: list[str],
    should_exist: bool,
    mock_calls,
    require_all_in_same_args: bool = False,
):
    """Assert that specified strings are present or absent in mock calls."""
    if require_all_in_same_args:
        match_found = any(
            all(string in str(call) for string in strings) for call in mock_calls
        )
    else:
        match_found = all(
            any(string in str(call) for call in mock_calls) for string in strings
        )

    if should_exist:
        assert (
            match_found
        ), f"Expected strings {strings} to {'all be present together' if require_all_in_same_args else 'be present'} in mock calls, but not found."
    else:
        assert (
            not match_found
        ), f"Expected strings {strings} to {'not all be present together' if require_all_in_same_args else 'not be present'} in mock calls, but found."


# ---------------------------------------------------------------------------
# E2E tests (VCR-recorded)
#
# These tests use the CLIExecutor to run actual find commands through the
# full CLI pipeline, with HTTP calls recorded/played back via VCR cassettes.
#
# To record cassettes:
#   1. Set env vars:
#      $env:FAB_TOKEN = "<bearer-token-with-Catalog.Read.All>"
#      $env:FAB_TOKEN_ONELAKE = $env:FAB_TOKEN
#      $env:FAB_API_ENDPOINT_FABRIC = "dailyapi.fabric.microsoft.com"
#   2. Run:
#      pytest tests/test_commands/test_find.py::TestFindE2E --record -v
# ---------------------------------------------------------------------------


class TestFindE2E:
    """End-to-end tests for the find command with VCR cassettes."""

    @pytest.fixture(autouse=True)
    def _mock_input(self, monkeypatch):
        """Raise EOFError on input() to stop pagination after the first page."""
        monkeypatch.setattr(
            "builtins.input", lambda *args: (_ for _ in ()).throw(EOFError)
        )

    def test_find_with_type_filter_success(
        self,
        item_factory,
        cli_executor: CLIExecutor,
        mock_questionary_print,
        mock_time_sleep,
    ):
        """Create a Lakehouse, search with -P type=Lakehouse, verify found."""
        lakehouse = item_factory(ItemType.LAKEHOUSE)
        mock_questionary_print.reset_mock()
        time.sleep(30)

        cli_executor.exec_command(f"find '{lakehouse.display_name}' -P type=Lakehouse")

        mock_questionary_print.assert_called()
        _assert_strings_in_mock_calls(
            [lakehouse.display_name, "Lakehouse"],
            should_exist=True,
            mock_calls=mock_questionary_print.call_args_list,
        )

    def test_find_basic_search_success(
        self,
        item_factory,
        cli_executor: CLIExecutor,
        mock_questionary_print,
        mock_time_sleep,
    ):
        """Create a Notebook, search by name with type filter, verify in results and summary."""
        notebook = item_factory(ItemType.NOTEBOOK)
        mock_questionary_print.reset_mock()
        time.sleep(30)

        cli_executor.exec_command(f"find '{notebook.display_name}' -P type=Notebook")

        mock_questionary_print.assert_called()
        _assert_strings_in_mock_calls(
            [notebook.display_name],
            should_exist=True,
            mock_calls=mock_questionary_print.call_args_list,
        )
        output = " ".join(str(c) for c in mock_questionary_print.call_args_list)
        assert "found" in output

    def test_find_type_case_insensitive_success(
        self,
        item_factory,
        cli_executor: CLIExecutor,
        mock_questionary_print,
        mock_time_sleep,
    ):
        """Create a Lakehouse, search with lowercase type=lakehouse."""
        lakehouse = item_factory(ItemType.LAKEHOUSE)
        mock_questionary_print.reset_mock()
        time.sleep(30)

        cli_executor.exec_command(f"find '{lakehouse.display_name}' -P type=lakehouse")

        mock_questionary_print.assert_called()
        _assert_strings_in_mock_calls(
            [lakehouse.display_name, "Lakehouse"],
            should_exist=True,
            mock_calls=mock_questionary_print.call_args_list,
        )

    def test_find_with_long_output_success(
        self,
        item_factory,
        cli_executor: CLIExecutor,
        mock_questionary_print,
        mock_time_sleep,
    ):
        """Create a Notebook, search with -l, verify IDs in output."""
        notebook = item_factory(ItemType.NOTEBOOK)
        mock_questionary_print.reset_mock()
        time.sleep(30)

        cli_executor.exec_command(f"find '{notebook.display_name}' -l")

        mock_questionary_print.assert_called()
        _assert_strings_in_mock_calls(
            [f"Name: {notebook.display_name}", "ID:"],
            should_exist=True,
            mock_calls=mock_questionary_print.call_args_list,
        )

    def test_find_no_results_success(
        self,
        cli_executor: CLIExecutor,
        mock_questionary_print,
        mock_print_grey,
    ):
        """Empty JSON searches still emit a parseable success result."""
        cli_executor.exec_command("find 'xyznonexistent98765zzz' --json")

        grey_output = " ".join(str(c) for c in mock_print_grey.call_args_list)
        assert "No items found" in grey_output
        assert [
            json.loads(c.args[0])["result"]["data"]
            for c in mock_questionary_print.call_args_list
        ] == [[]]

    def test_find_with_ne_filter_success(
        self,
        item_factory,
        cli_executor: CLIExecutor,
        mock_questionary_print,
        mock_print_grey,
        mock_time_sleep,
    ):
        """Create a Notebook, search excluding Notebook type."""
        notebook = item_factory(ItemType.NOTEBOOK)
        mock_questionary_print.reset_mock()
        mock_print_grey.reset_mock()
        time.sleep(30)

        cli_executor.exec_command(f"find '{notebook.display_name}' -P type!=Notebook")

        all_output = " ".join(str(c) for c in mock_questionary_print.call_args_list)
        assert "Notebook" not in all_output or "No items found" in " ".join(
            str(c) for c in mock_print_grey.call_args_list
        )

    def test_find_ne_multi_type_success(
        self,
        item_factory,
        cli_executor: CLIExecutor,
        mock_questionary_print,
        mock_print_grey,
        mock_time_sleep,
    ):
        """Create a Notebook, search excluding Notebook and Report."""
        notebook = item_factory(ItemType.NOTEBOOK)
        mock_questionary_print.reset_mock()
        mock_print_grey.reset_mock()
        time.sleep(30)

        cli_executor.exec_command(
            f"find '{notebook.display_name}' -P type!=[Notebook,Report]"
        )

        all_output = " ".join(str(c) for c in mock_questionary_print.call_args_list)
        assert "Notebook" not in all_output or "No items found" in " ".join(
            str(c) for c in mock_print_grey.call_args_list
        )

    def test_find_empty_workspace_failure(
        self,
        cli_executor: CLIExecutor,
        mock_fab_ui_print_error,
    ) -> None:
        """An unset workspace must not turn a scoped search into a global one."""
        cli_executor.exec_command("find 'data' -P 'type=Table,workspace='")

        error = mock_fab_ui_print_error.call_args.args[0]
        assert ErrorMessages.Find.empty_filter_value("workspace") in str(error)

    def test_find_invalid_param_format_failure(
        self,
        cli_executor: CLIExecutor,
        mock_questionary_print,
        mock_fab_ui_print_error,
    ):
        """Search with malformed -P value shows error."""
        cli_executor.exec_command("find 'data' -P notakeyvalue")

        error_output = str(mock_fab_ui_print_error.call_args_list)
        assert (
            ErrorMessages.Common.invalid_parameter_format("notakeyvalue")
            in error_output
        )

    def test_find_unsupported_param_failure(
        self,
        cli_executor: CLIExecutor,
        mock_questionary_print,
        mock_fab_ui_print_error,
    ):
        """Search with unknown param key shows error."""
        cli_executor.exec_command("find 'data' -P foo=bar")

        error_output = str(mock_fab_ui_print_error.call_args_list)
        assert ErrorMessages.Common.unsupported_parameter("foo") in error_output

    def test_find_unsupported_param_ne_failure(
        self,
        cli_executor: CLIExecutor,
        mock_questionary_print,
        mock_fab_ui_print_error,
    ):
        """Search with unknown param key using != shows error."""
        cli_executor.exec_command("find 'data' -P foo!=bar")

        error_output = str(mock_fab_ui_print_error.call_args_list)
        assert ErrorMessages.Common.unsupported_parameter("foo") in error_output

    def test_find_with_jmespath_query_success(
        self,
        item_factory,
        cli_executor: CLIExecutor,
        mock_questionary_print,
        mock_time_sleep,
    ):
        """Create a Notebook, search with JMESPath query."""
        notebook = item_factory(ItemType.NOTEBOOK)
        mock_questionary_print.reset_mock()
        time.sleep(30)

        cli_executor.exec_command(
            f"""find '{notebook.display_name}' -q "[?type=='Notebook']" """
        )

        mock_questionary_print.assert_called()
        _assert_strings_in_mock_calls(
            [notebook.display_name],
            should_exist=True,
            mock_calls=mock_questionary_print.call_args_list,
        )

    def test_find_multi_type_eq_success(
        self,
        item_factory,
        cli_executor: CLIExecutor,
        mock_questionary_print,
        mock_time_sleep,
    ):
        """Create a Notebook, search for Notebook and Report types."""
        notebook = item_factory(ItemType.NOTEBOOK)
        mock_questionary_print.reset_mock()
        time.sleep(30)

        cli_executor.exec_command(
            f"find '{notebook.display_name}' -P type=[Notebook,Report]"
        )

        mock_questionary_print.assert_called()
        _assert_strings_in_mock_calls(
            ["Notebook"],
            should_exist=True,
            mock_calls=mock_questionary_print.call_args_list,
        )

    def test_find_json_output_success(
        self,
        item_factory,
        cli_executor: CLIExecutor,
        mock_questionary_print,
        mock_time_sleep,
    ):
        """Create a Notebook, search with JSON output."""
        notebook = item_factory(ItemType.NOTEBOOK)
        mock_questionary_print.reset_mock()
        time.sleep(30)

        cli_executor.exec_command(
            f"find '{notebook.display_name}' --output_format json"
        )

        mock_questionary_print.assert_called()
        json_output = None
        for call in mock_questionary_print.call_args_list:
            try:
                json_output = json.loads(call.args[0])
                break
            except (json.JSONDecodeError, IndexError):
                continue
        assert json_output is not None, "No valid JSON found in output"
        assert "result" in json_output
        assert "data" in json_output["result"]
        row = json_output["result"]["data"][0]
        assert row["id"] and row["workspace_id"]
        assert "item_id" not in row


class TestFindTruncation:
    """Tests for column truncation with long display names.

    Uses handcrafted VCR cassettes (not recordable) because the test harness
    normalizes display names to short monikers during recording, which would
    defeat the purpose of testing truncation on long names.
    """

    LONG_NAME = "A" * 256

    @pytest.fixture(autouse=True)
    def _skip_on_record(self, vcr_mode):
        if vcr_mode == "all":
            pytest.skip("Synthetic cassettes — not recordable")

    @pytest.fixture(autouse=True)
    def _mock_input(self, monkeypatch):
        """Raise EOFError on input() to stop pagination after the first page."""
        monkeypatch.setattr(
            "builtins.input", lambda *args: (_ for _ in ()).throw(EOFError)
        )

    def test_find_long_name_truncated_success(
        self,
        cli_executor: CLIExecutor,
        mock_questionary_print,
    ):
        """Text output truncates a 256-char display name."""
        cli_executor.exec_command(f"find 'longname'")

        mock_questionary_print.assert_called()
        full_name_found = any(
            self.LONG_NAME in str(call)
            for call in mock_questionary_print.call_args_list
        )
        assert (
            not full_name_found
        ), "Full 256-char name should be truncated in text output"
        _assert_strings_in_mock_calls(
            ["…"],
            should_exist=True,
            mock_calls=mock_questionary_print.call_args_list,
        )

    def test_find_long_name_details_not_truncated_success(
        self,
        cli_executor: CLIExecutor,
        mock_questionary_print,
    ):
        """Detail mode (-l) shows the full 256-char name without truncation."""
        cli_executor.exec_command(f"find 'longname' -l")

        mock_questionary_print.assert_called()
        _assert_strings_in_mock_calls(
            [self.LONG_NAME],
            should_exist=True,
            mock_calls=mock_questionary_print.call_args_list,
        )

    def test_find_long_name_json_not_truncated_success(
        self,
        cli_executor: CLIExecutor,
        mock_questionary_print,
    ):
        """JSON output preserves the full 256-char name without truncation."""
        cli_executor.exec_command(f"find 'longname' --output_format json")

        mock_questionary_print.assert_called()
        json_output = None
        for call in mock_questionary_print.call_args_list:
            try:
                json_output = json.loads(call.args[0])
                break
            except (json.JSONDecodeError, IndexError):
                continue
        assert json_output is not None, "No valid JSON found in output"
        names = [item.get("name", "") for item in json_output["result"]["data"]]
        assert self.LONG_NAME in names, "Full 256-char name not found in JSON output"


class TestFindPagination:
    """E2E tests for pagination, JMESPath filtering, and edge cases.

    Uses handcrafted VCR cassettes (not recordable) to exercise
    the full CLI pipeline through cli_executor → find → _find_interactive.
    """

    @pytest.fixture(autouse=True)
    def _skip_on_record(self, vcr_mode):
        if vcr_mode == "all":
            pytest.skip("Synthetic cassettes — not recordable")

    def test_find_empty_commandline_count_success(
        self, mock_questionary_print, mock_print_grey
    ) -> None:
        """A count over empty input is a single numeric value, not one matched item."""
        parser, _ = create_parser_and_subparsers()
        args = parser.parse_args(["find", "missing", "--json", "-q", "length(@)"])
        args.command_path = "find"
        find_command(args)
        output = [
            json.loads(call.args[0]) for call in mock_questionary_print.call_args_list
        ]
        assert [result["result"]["data"] for result in output] == [[0]]
        assert "1 item found" not in str(mock_print_grey.call_args_list)

    def test_find_boolean_comparison_success(
        self, cli_executor: CLIExecutor, mock_questionary_print, mock_print_grey
    ) -> None:
        """Preserve the closing quote on a JMESPath literal at the end of -q."""
        cli_executor.exec_command("""find sales --json -q "[0].type == 'Notebook'" """)
        output = [
            json.loads(call.args[0]) for call in mock_questionary_print.call_args_list
        ]
        assert len(output) == 1
        assert output[0]["result"]["data"][0] is False

    def test_find_single_page_no_prompt_success(
        self,
        cli_executor: CLIExecutor,
        mock_questionary_print,
        monkeypatch,
    ):
        """Single page of results — items displayed, no pagination prompt."""
        prompt_called = False

        def _fail_on_prompt(*args):
            nonlocal prompt_called
            prompt_called = True

        monkeypatch.setattr("builtins.input", _fail_on_prompt)

        cli_executor.exec_command("find 'singlepage'")

        assert not prompt_called, "Prompt should not appear for single page"
        output = " ".join(str(c) for c in mock_questionary_print.call_args_list)
        assert "NB-0" in output
        assert "3 items found" in output

    def test_find_multi_page_interactive_success(
        self,
        cli_executor: CLIExecutor,
        mock_questionary_print,
        monkeypatch,
    ):
        """Two pages — user presses Enter to continue, sees all items."""
        monkeypatch.setattr("builtins.input", lambda *a: "")

        cli_executor.exec_command("find 'multipage'")

        output = " ".join(str(c) for c in mock_questionary_print.call_args_list)
        assert "NB-P1-0" in output
        assert "NB-P2-0" in output
        assert "5 items found" in output

    def test_find_no_items_display_after_jmespath_filters_all_success(
        self,
        cli_executor: CLIExecutor,
        mock_questionary_print,
        mock_print_grey,
        monkeypatch,
    ):
        """JMESPath filter empties all results → 'No items found.'"""
        monkeypatch.setattr(
            "builtins.input", lambda *a: (_ for _ in ()).throw(EOFError)
        )

        cli_executor.exec_command(
            """find 'jmespathempty' --output_format json -q "[?type=='Lakehouse']" """
        )

        grey_output = " ".join(str(c) for c in mock_print_grey.call_args_list)
        assert "No items found" in grey_output
        assert [
            json.loads(c.args[0])["result"]["data"]
            for c in mock_questionary_print.call_args_list
        ] == [[]]

    def test_find_jmespath_skips_empty_page_success(
        self,
        cli_executor: CLIExecutor,
        mock_questionary_print,
        monkeypatch,
    ):
        """Three pages — middle page emptied by JMESPath, prompt skipped for it."""
        prompt_count = 0

        def _count_prompt(*a):
            nonlocal prompt_count
            prompt_count += 1
            return ""

        monkeypatch.setattr("builtins.input", _count_prompt)

        cli_executor.exec_command("""find 'jmespathskip' -q "[?type=='Notebook']" """)

        # Prompt shown once (after page 1 with items), NOT after page 2 (empty)
        assert prompt_count == 1, f"Expected 1 prompt, got {prompt_count}"
        output = " ".join(str(c) for c in mock_questionary_print.call_args_list)
        assert "NB-" in output
        assert "LH-" not in output


class TestFindFilters:
    """Filter grouping and output projection without API calls."""

    def test_repeated_params_preserve_scope_and_grouping(self) -> None:
        parser, _ = create_parser_and_subparsers()
        args = parser.parse_args(
            [
                "find",
                "sales",
                "-P",
                "workspace=Finance",
                "--params",
                "type=[Table,Report],endorsement!=None",
                "-P",
                "type!=Notebook",
            ]
        )
        assert _build_search_payload(args, False)["filter"] == (
            "Hierarchy/Workspace/DisplayName eq 'Finance' and "
            "(Type eq 'Table' or Type eq 'Report') and Endorsement ne 'None' "
            "and Type ne 'Notebook'"
        )

    @pytest.mark.parametrize(
        "flags",
        [
            ["-P", "workspace=", "-P", "type=Table"],
            ["-P", "workspace=Finance", "--params"],
            ["--params", "workspace=Finance", "-P", "", "-P", "type=Report"],
        ],
    )
    def test_repeated_params_never_drop_empty_filters(self, flags: list[str]) -> None:
        parser, _ = create_parser_and_subparsers()
        args = parser.parse_args(["find", "sales", *flags])
        with pytest.raises(FabricCLIError):
            _build_search_payload(args, False)

    @pytest.mark.parametrize(
        ("params", "expected"),
        [
            ("type=[Report,Notebook,]", "(Type eq 'Report' or Type eq 'Notebook')"),
            ("type=Dashboard", "Type eq 'Dashboard'"),
            ("item_type=dashboard", "Hierarchy/Item/Type eq 'dashboard'"),
            (
                "type=[KQLDashboard,dAsHbOaRd]",
                "(Type eq 'KQLDashboard' or Type eq 'dAsHbOaRd')",
            ),
            ("type!=DASHBOARD", "Type ne 'DASHBOARD'"),
            (
                "workspace=Sales, East [Dev], type=Report",
                "Hierarchy/Workspace/DisplayName eq 'Sales, East [Dev]' and Type eq 'Report'",
            ),
            (
                "type=table,item_type!=[lakehouse,SemanticModel]",
                "Type eq 'table' and (Hierarchy/Item/Type ne 'lakehouse' and "
                "Hierarchy/Item/Type ne 'SemanticModel')",
            ),
            (
                "workspace=[O'Brien,11111111-1111-1111-1111-111111111111],type=workspaceapp",
                "(Hierarchy/Workspace/DisplayName eq 'O''Brien' or Hierarchy/Workspace/Id eq "
                "'11111111-1111-1111-1111-111111111111') and Type eq 'workspaceapp'",
            ),
            (
                "type=[dataagent,FutureType],endorsement!=[None,MasterData],"
                "label!=44444444-4444-4444-4444-444444444444",
                "(Type eq 'dataagent' or Type eq 'FutureType') and "
                "(Endorsement ne 'None' and Endorsement ne 'MasterData') and "
                "SensitivityLabel/Id ne '44444444-4444-4444-4444-444444444444'",
            ),
        ],
    )
    def test_filter_grouping(self, params: str, expected: str) -> None:
        args = Namespace(search_text="sales", params=params)
        assert _build_search_payload(args, False)["filter"] == expected

    @pytest.mark.parametrize(
        ("params", "key"),
        [
            ("workspace=,type=Table", "workspace"),
            ("type=Table,workspace=,endorsement=None", "workspace"),
            ("type=Table, workspace!=  ", "workspace"),
            ("type=Report,label=", "label"),
            ("type=Report,endorsement=", "endorsement"),
            ("type=Table,item_type=", "item_type"),
            ("type=,type=Report", "type"),
            ("type=Table,workspace=[]", "workspace"),
        ],
    )
    def test_reject_empty_filter_value(self, params: str, key: str) -> None:
        args = Namespace(search_text="sales", params=params)
        with pytest.raises(FabricCLIError) as exc:
            _build_search_payload(args, False)
        assert ErrorMessages.Find.empty_filter_value(key) in str(exc.value)

    @pytest.mark.parametrize("params", ["bad,type=Table", "type=Table,broken", ""])
    def test_reject_incomplete_filter_syntax(self, params: str) -> None:
        args = Namespace(search_text="sales", params=params)
        with pytest.raises(FabricCLIError, match="Invalid parameter format"):
            _build_search_payload(args, False)

    def test_object_with_non_schema_parent_keeps_owning_item(self) -> None:
        args = Namespace(
            search_text="sales",
            params="type=FutureObject,item_type=Lakehouse",
            long=True,
            output_format="json",
        )
        assert _build_search_payload(args, False)["filter"] == (
            "Type eq 'FutureObject' and Hierarchy/Item/Type eq 'Lakehouse'"
        )
        entry = {
            "catalogEntryType": "Object",
            "type": "FutureObject",
            "id": "object-id",
            "hierarchy": {
                "item": {"type": "Lakehouse", "id": "owner-id"},
                "object": {"type": "Table", "displayName": "Sales", "id": "parent-id"},
            },
        }
        rows, _ = _prepare_display_items(args, [entry])
        assert rows[0]["type"] == "FutureObject"
        assert rows[0]["id"] == "object-id"
        assert rows[0]["item_type"] == "Lakehouse"
        assert rows[0]["item_id"] == "owner-id"
        assert rows[0]["parent_type"] == "Table"
        assert rows[0]["parent_name"] == "Sales"
        assert rows[0]["parent_id"] == "parent-id"
        assert "schema" not in rows[0]

    def test_parent_fields_only_appear_for_objects_with_intermediate_parents(
        self,
    ) -> None:
        owner = {"type": "Lakehouse", "id": "owner-id"}
        schema = {"type": "Schema", "displayName": "dbo", "id": "schema-id"}
        items = [
            {"type": "Table", "hierarchy": {"item": owner}},
            {"type": "Table", "hierarchy": {"item": owner, "object": schema}},
        ]
        rows, _ = _prepare_display_items(
            Namespace(long=True, output_format="json"), items
        )
        assert not {"parent_type", "parent_name", "parent_id"}.intersection(rows[0])
        assert rows[0]["item_id"] == "owner-id"
        assert rows[1]["parent_type"] == "Schema"
        assert rows[1]["parent_name"] == "dbo"
        assert rows[1]["parent_id"] == "schema-id"
        assert "schema" not in rows[1]

    def test_mixed_results_keep_metadata_on_the_correct_entry(self) -> None:
        app = {"type": "WorkspaceApp", "endorsement": {"status": "Certified"}}
        table = {
            "type": "Table",
            "hierarchy": {"item": {"type": "SemanticModel", "id": "model-id"}},
        }
        rows, _ = _prepare_display_items(
            Namespace(long=True, output_format="json"), [app, table]
        )
        assert rows[0]["endorsement"] == "Certified"
        assert rows[0]["item_type"] is None
        assert rows[1]["item_id"] == "model-id"
        assert rows[1]["endorsement"] is None
        assert "parent_id" not in rows[1]
        assert "sensitivity_label" not in rows[0]

        rows, _ = _prepare_display_items(
            Namespace(output_format="text", query="[?item_id=='model-id']"),
            [app, table],
        )
        assert len(rows) == 1 and rows[0]["type"] == "Table"
        assert "endorsement" not in rows[0] and "item_id" not in rows[0]

    @pytest.mark.parametrize(
        ("long", "original_fields"),
        [
            (False, ["name", "type", "workspace", "description"]),
            (True, ["name", "id", "type", "workspace", "workspace_id", "description"]),
        ],
    )
    def test_json_appends_fields_after_legacy_columns(
        self, long: bool, original_fields: list[str]
    ) -> None:
        args = Namespace(long=long, output_format="json")
        item = {
            "displayName": "Report",
            "id": "report-id",
            "type": "Report",
            "workspaceId": "ws-id",
            "workspaceName": "Finance",
            "description": "Sales report",
            "endorsement": {"status": "Certified"},
        }
        rows, _ = _prepare_display_items(args, [item])
        assert list(rows[0])[: len(original_fields)] == original_fields
        assert rows[0]["id"] == "report-id"
        assert rows[0]["workspace_id"] == "ws-id"
        if long:
            assert rows[0]["endorsement"] == "Certified"

    def test_compact_query_can_project_ids(self) -> None:
        args = Namespace(query="[].{table:id, owner:item_id, ws:workspace_id}")
        table = {
            "id": "table-id",
            "type": "Table",
            "hierarchy": {
                "workspace": {"id": "workspace-id"},
                "item": {"id": "item-id", "type": "Lakehouse"},
            },
        }
        rows, _ = _prepare_display_items(args, [table])
        assert rows == [{"table": "table-id", "owner": "item-id", "ws": "workspace-id"}]

    @pytest.mark.parametrize(
        ("query", "expected"),
        [
            ("length(@)", [1]),
            ("length([?type=='Table'])", [0]),
            ("[0].id", ["report-id"]),
            ("[0].type == 'Table'", [False]),
            ("[0].{report:name}", [{"report": "Sales"}]),
            (
                "[0]",
                [
                    {
                        "name": "Sales",
                        "type": "Report",
                        "workspace": "Finance",
                        "id": "report-id",
                        "workspace_id": "ws-id",
                    }
                ],
            ),
            ("[1]", []),
        ],
    )
    def test_query_json_preserves_result_types(
        self, query: str, expected: list, mock_questionary_print, mock_print_grey
    ) -> None:
        args = Namespace(command="find", query=query, output_format="json")
        report = {
            "id": "report-id",
            "type": "Report",
            "displayName": "Sales",
            "hierarchy": {"workspace": {"displayName": "Finance", "id": "ws-id"}},
        }
        _display_items(args, *_prepare_display_items(args, [report]))
        data = json.loads(mock_questionary_print.call_args.args[0])["result"]["data"]
        assert json.dumps(data) == json.dumps(expected)

    def test_explicit_projection_overrides_long_layout(
        self, mock_questionary_print
    ) -> None:
        args = Namespace(
            command="find",
            long=True,
            output_format="text",
            query="[].{title:name, trust:endorsement}",
        )
        report = {
            "displayName": "Sales",
            "type": "Report",
            "endorsement": {"status": "Certified"},
        }
        _display_items(args, *_prepare_display_items(args, [report]))
        lines = [call.args[0] for call in mock_questionary_print.call_args_list]
        assert lines[0].split() == ["title", "trust"]
        assert lines[2].split() == ["Sales", "Certified"]

    def test_compact_query_can_repeat_a_result(self) -> None:
        args = Namespace(query="[[0], [0]]", output_format="text")
        item = {"id": "report-id", "displayName": "Sales", "type": "Report"}
        rows, _ = _prepare_display_items(args, [item])
        assert [row["name"] for row in rows] == ["Sales", "Sales"]
        assert all("id" not in row for row in rows)

    @pytest.mark.parametrize("long", [False, True])
    def test_find_text_layout(
        self, long: bool, monkeypatch: pytest.MonkeyPatch, mock_questionary_print
    ) -> None:
        monkeypatch.setenv("COLUMNS", "80")
        args = Namespace(command="find", output_format="text", long=long)
        workspace_id = "11111111-1111-1111-1111-111111111111"
        owner_id = "22222222-2222-2222-2222-222222222222"
        table_id = owner_id + "_aGFzaA"
        items: list[dict] = [
            {
                "id": workspace_id,
                "type": "Workspace",
                "displayName": "Finance",
                "description": "Finance team workspace",
            },
            {
                "id": table_id,
                "type": "Table",
                "displayName": "Sales",
                "hierarchy": {
                    "workspace": {"id": workspace_id, "displayName": "Finance"},
                    "item": {"id": owner_id, "type": "Lakehouse"},
                },
            },
        ]
        _display_items(args, *_prepare_display_items(args, items))
        lines = [call.args[0] for call in mock_questionary_print.call_args_list]
        if long:
            assert lines[:5] == [
                "Name: Finance",
                f"ID: {workspace_id}",
                "Type: Workspace",
                "Description: Finance team workspace",
                "",
            ]
            assert lines[5:12] == [
                "Name: Sales",
                f"ID: {table_id}",
                "Type: Table",
                "Workspace: Finance",
                f"Workspace ID: {workspace_id}",
                "Item Type: Lakehouse",
                f"Item ID: {owner_id}",
            ]
            assert "None" not in "\n".join(lines)
        else:
            assert lines[0].split() == [
                "name",
                "type",
                "workspace",
                "description",
                "item_type",
            ]
            assert "Finance team workspace" in lines[2]
            assert lines[3].split() == ["Sales", "Table", "Finance", "Lakehouse"]
            assert not any(lines[4:])

    @pytest.mark.parametrize("long", [False, True])
    def test_find_projected_ids(self, long: bool, mock_questionary_print) -> None:
        args = Namespace(command="find", output_format="text", long=long, query="[].id")
        _display_items(args, *_prepare_display_items(args, [{"id": "report-id"}]))
        assert mock_questionary_print.call_args_list[0].args[0] == "report-id"


class TestFindCatalogEntries:
    """Tests for table and workspace entries and for type and workspace filters.

    Uses handcrafted VCR cassettes (not recordable). VCR matches the JSON
    request body, so each test also verifies the exact filter sent to the API.
    """

    @pytest.fixture(autouse=True)
    def _skip_on_record(self, vcr_mode):
        if vcr_mode == "all":
            pytest.skip("Synthetic cassettes — not recordable")

    @pytest.fixture(autouse=True)
    def _mock_input(self, monkeypatch):
        """Raise EOFError on input() to stop pagination after the first page."""
        monkeypatch.setattr(
            "builtins.input", lambda *args: (_ for _ in ()).throw(EOFError)
        )

    def test_find_table_shows_owning_item_type_success(
        self,
        cli_executor: CLIExecutor,
        mock_questionary_print,
    ):
        """A table result shows the owning item's type."""
        cli_executor.exec_command("find 'customer_id' -P type=table")

        _assert_strings_in_mock_calls(
            ["DimCustomer", "Table", "Lakehouse", "item_type"],
            should_exist=True,
            mock_calls=mock_questionary_print.call_args_list,
        )

    def test_find_table_long_shows_item_id_and_schema_success(
        self,
        cli_executor: CLIExecutor,
        mock_questionary_print,
    ):
        """With -l, show the parent schema separately from the owning item."""
        cli_executor.exec_command(
            "find 'customer_id' -P type=Table,item_type=lakehouse -l"
        )

        _assert_strings_in_mock_calls(
            [
                "Item ID: 22222222-2222-2222-2222-222222222222",
                "Parent Type: Schema",
                "Parent Name: dbo",
                "Parent ID: 22222222-2222-2222-2222-222222222222_c2NoZW1h",
            ],
            should_exist=True,
            mock_calls=mock_questionary_print.call_args_list,
        )

    def test_find_workspace_filter_by_name_success(
        self,
        cli_executor: CLIExecutor,
        mock_questionary_print,
    ):
        """-P workspace=<name> filters by workspace display name."""
        cli_executor.exec_command("find 'sales' -P workspace=Finance")

        _assert_strings_in_mock_calls(
            ["SalesReport", "Finance"],
            should_exist=True,
            mock_calls=mock_questionary_print.call_args_list,
        )

    def test_find_workspace_filter_by_id_with_type_success(
        self,
        cli_executor: CLIExecutor,
        mock_questionary_print,
    ):
        """-P workspace=<GUID> filters by workspace ID and combines with type."""
        cli_executor.exec_command(
            "find 'sales' -P type=Report,workspace=11111111-1111-1111-1111-111111111111"
        )

        _assert_strings_in_mock_calls(
            ["SalesReport"],
            should_exist=True,
            mock_calls=mock_questionary_print.call_args_list,
        )

    def test_find_workspace_result_without_hierarchy_success(
        self,
        cli_executor: CLIExecutor,
        mock_questionary_print,
    ):
        """A workspace result, which has no hierarchy, is displayed."""
        cli_executor.exec_command("""find '"Finance"' -P type=Workspace""")

        _assert_strings_in_mock_calls(
            ["Finance", "Workspace"],
            should_exist=True,
            mock_calls=mock_questionary_print.call_args_list,
            require_all_in_same_args=True,
        )

    def test_find_endorsement_and_label_filters_long_success(
        self,
        cli_executor: CLIExecutor,
        mock_questionary_print,
    ):
        """Endorsement and label filters are sent, and -l shows the metadata."""
        cli_executor.exec_command(
            "find 'sales' -P endorsement=[Promoted,Certified],"
            "label=44444444-4444-4444-4444-444444444444 -l"
        )

        _assert_strings_in_mock_calls(
            [
                "Endorsement: Certified",
                "Sensitivity Label: Confidential",
                "Workspace App: SalesApp",
            ],
            should_exist=True,
            mock_calls=mock_questionary_print.call_args_list,
        )

    def test_find_unknown_type_passed_to_api_failure(
        self,
        cli_executor: CLIExecutor,
        mock_fab_ui_print_error,
    ) -> None:
        """Send the typo unchanged and suggest a correction after the API rejects it."""
        cli_executor.exec_command("find 'data' -P type=Lakehoues")

        error = mock_fab_ui_print_error.call_args.args[0]
        assert error.status_code == "TypeNotFound"
        assert "The specified type 'Lakehoues' was not found." in error.message
        assert "Did you mean 'Lakehouse'?" in error.message
