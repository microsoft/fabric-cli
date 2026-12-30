# Copyright (c) Microsoft Corporation.
# Licensed under the MIT License.

"""Tests for the find command — e2e (VCR) tests."""

import json
import time
from argparse import Namespace

import pytest
from requests.structures import CaseInsensitiveDict

from fabric_cli.client.fab_api_types import ApiResponse
from fabric_cli.commands.find.fab_find import (
    _build_search_payload,
    _display_items,
    _display_page,
    _fetch_results,
    _find_interactive,
    _next_page_payload,
    _parse_response,
    _prepare_display_items,
    _print_search_summary,
    find_command,
)
from fabric_cli.core import fab_constant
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


@pytest.fixture
def stop_after_first_page(monkeypatch):
    """Raise EOFError on input() to stop pagination after the first page."""
    monkeypatch.setattr("builtins.input", lambda *args: (_ for _ in ()).throw(EOFError))


@pytest.mark.usefixtures("stop_after_first_page")
class TestFindE2E:
    """End-to-end tests for the find command with VCR cassettes."""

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
        assert "No results found" in grey_output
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
        assert "Notebook" not in all_output or "No results found" in " ".join(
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
        assert "Notebook" not in all_output or "No results found" in " ".join(
            str(c) for c in mock_print_grey.call_args_list
        )

    def test_find_empty_workspace_failure(
        self,
        cli_executor: CLIExecutor,
        assert_fabric_cli_error,
    ) -> None:
        """An unset workspace must not turn a scoped search into a global one."""
        cli_executor.exec_command("find 'data' -P 'type=Table,workspace='")

        assert_fabric_cli_error(
            fab_constant.ERROR_INVALID_INPUT,
            ErrorMessages.Find.empty_filter_value("workspace").rstrip("."),
        )

    def test_find_invalid_param_format_failure(
        self,
        cli_executor: CLIExecutor,
        assert_fabric_cli_error,
    ):
        """Search with malformed -P value shows error."""
        cli_executor.exec_command("find 'data' -P notakeyvalue")

        assert_fabric_cli_error(
            fab_constant.ERROR_INVALID_INPUT,
            ErrorMessages.Common.invalid_parameter_format("notakeyvalue").rstrip("."),
        )

    def test_find_unsupported_param_failure(
        self,
        cli_executor: CLIExecutor,
        assert_fabric_cli_error,
    ):
        """Search with unknown param key shows error."""
        cli_executor.exec_command("find 'data' -P foo=bar")

        assert_fabric_cli_error(
            fab_constant.ERROR_INVALID_INPUT,
            ErrorMessages.Common.unsupported_parameter("foo"),
        )

    def test_find_unsupported_param_ne_failure(
        self,
        cli_executor: CLIExecutor,
        assert_fabric_cli_error,
    ):
        """Search with unknown param key using != shows error."""
        cli_executor.exec_command("find 'data' -P foo!=bar")

        assert_fabric_cli_error(
            fab_constant.ERROR_INVALID_INPUT,
            ErrorMessages.Common.unsupported_parameter("foo"),
        )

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
        assert "parent_item_id" not in row


@pytest.mark.usefixtures("stop_after_first_page")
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
        assert "1 result found" not in str(mock_print_grey.call_args_list)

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
        """Single page of results — results displayed, no pagination prompt."""
        prompt_called = False

        def _fail_on_prompt(*args):
            nonlocal prompt_called
            prompt_called = True

        monkeypatch.setattr("builtins.input", _fail_on_prompt)

        cli_executor.exec_command("find 'singlepage'")

        assert not prompt_called, "Prompt should not appear for single page"
        output = " ".join(str(c) for c in mock_questionary_print.call_args_list)
        assert "NB-0" in output
        assert "3 results found" in output

    def test_find_multi_page_interactive_success(
        self,
        cli_executor: CLIExecutor,
        mock_questionary_print,
        monkeypatch,
    ):
        """Two pages — user presses Enter to continue, sees all results."""
        monkeypatch.setattr("builtins.input", lambda *a: "")

        cli_executor.exec_command("find 'multipage'")

        output = " ".join(str(c) for c in mock_questionary_print.call_args_list)
        assert "NB-P1-0" in output
        assert "NB-P2-0" in output
        assert "Showing 3 results (more available)" in output
        assert "5 results found" in output

    def test_find_no_items_display_after_jmespath_filters_all_success(
        self,
        cli_executor: CLIExecutor,
        mock_questionary_print,
        mock_print_grey,
        monkeypatch,
    ):
        """JMESPath filter empties all results → 'No results found.'"""
        monkeypatch.setattr(
            "builtins.input", lambda *a: (_ for _ in ()).throw(EOFError)
        )

        cli_executor.exec_command(
            """find 'jmespathempty' --output_format json -q "[?type=='Lakehouse']" """
        )

        grey_output = " ".join(str(c) for c in mock_print_grey.call_args_list)
        assert "No results found" in grey_output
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
                "workspace=11111111-1111-1111-1111-111111111111",
                "--params",
                "type=[Table,Report],endorsement!=None",
                "-P",
                "type!=Notebook",
            ]
        )
        assert _build_search_payload(args, False)["filter"] == (
            "Hierarchy/Workspace/Id eq '11111111-1111-1111-1111-111111111111' and "
            "(Type eq 'Table' or Type eq 'Report') and Endorsement ne 'None' "
            "and Type ne 'Notebook'"
        )

    @pytest.mark.parametrize(
        "flags",
        [
            ["-P", "workspace=", "-P", "type=Table"],
            ["-P", "workspace=11111111-1111-1111-1111-111111111111", "--params"],
            [
                "--params",
                "workspace=11111111-1111-1111-1111-111111111111",
                "-P",
                "",
                "-P",
                "type=Report",
            ],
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
            ("type=[Report,Notebook]", "(Type eq 'Report' or Type eq 'Notebook')"),
            ("type=Dashboard", "Type eq 'Dashboard'"),
            ("parent_item_type=dashboard", "Hierarchy/Item/Type eq 'dashboard'"),
            (
                "type=[KQLDashboard,dAsHbOaRd]",
                "(Type eq 'KQLDashboard' or Type eq 'dAsHbOaRd')",
            ),
            ("type!=DASHBOARD", "Type ne 'DASHBOARD'"),
            (
                "type=table,parent_item_type!=[lakehouse,SemanticModel]",
                "Type eq 'table' and (Hierarchy/Item/Type ne 'lakehouse' and "
                "Hierarchy/Item/Type ne 'SemanticModel')",
            ),
            (
                "workspace=[11111111-1111-1111-1111-111111111111,"
                "22222222-2222-2222-2222-222222222222],type=workspaceapp",
                "(Hierarchy/Workspace/Id eq '11111111-1111-1111-1111-111111111111' or "
                "Hierarchy/Workspace/Id eq '22222222-2222-2222-2222-222222222222') and "
                "Type eq 'workspaceapp'",
            ),
            (
                "workspace!=11111111-1111-1111-1111-111111111111",
                "Hierarchy/Workspace/Id ne '11111111-1111-1111-1111-111111111111'",
            ),
            (
                "type=[dataagent,FutureType],endorsement!=[none,masterdata],"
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
            ("type=Table,parent_item_type=", "parent_item_type"),
            ("type=,type=Report", "type"),
            ("type=Table,workspace=[]", "workspace"),
        ],
    )
    def test_reject_empty_filter_value(self, params: str, key: str) -> None:
        args = Namespace(search_text="sales", params=params)
        with pytest.raises(FabricCLIError) as exc:
            _build_search_payload(args, False)
        assert ErrorMessages.Find.empty_filter_value(key) in str(exc.value)

    @pytest.mark.parametrize(
        "params",
        [
            "bad,type=Table",
            "type=Table,broken",
            "",
            ",workspace=11111111-1111-1111-1111-111111111111",
            "workspace=11111111-1111-1111-1111-111111111111,",
            "workspace=11111111-1111-1111-1111-111111111111, ,type=Report",
            "workspace=11111111-1111-1111-1111-111111111111,,type=Report",
            "workspace=[11111111-1111-1111-1111-111111111111,22222222-2222-2222-2222-222222222222",
            "workspace=[11111111-1111-1111-1111-111111111111],extra",
            "type=[Report,Notebook",
            "type=[Report,Notebook],extra",
        ],
    )
    def test_reject_incomplete_filter_syntax(self, params: str) -> None:
        args = Namespace(search_text="sales", params=params)
        with pytest.raises(FabricCLIError, match="Invalid parameter format"):
            _build_search_payload(args, False)

    def test_object_with_non_schema_parent_keeps_parent_item(self) -> None:
        args = Namespace(
            search_text="sales",
            params="type=FutureObject,parent_item_type=Lakehouse",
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
                "item": {"type": "Lakehouse", "id": "parent-item-id"},
                "object": {"type": "Table", "displayName": "Sales", "id": "parent-id"},
            },
        }
        rows, _ = _prepare_display_items(args, [entry])
        assert rows[0]["type"] == "FutureObject"
        assert rows[0]["id"] == "object-id"
        assert rows[0]["parent_item_type"] == "Lakehouse"
        assert rows[0]["parent_item_id"] == "parent-item-id"
        assert rows[0]["parent_object_type"] == "Table"
        assert rows[0]["parent_object_name"] == "Sales"
        assert rows[0]["parent_object_id"] == "parent-id"
        assert "schema" not in rows[0]

    def test_parent_fields_only_appear_for_objects_with_intermediate_parents(
        self,
    ) -> None:
        parent_item = {"type": "Lakehouse", "id": "parent-item-id"}
        schema = {"type": "Schema", "displayName": "dbo", "id": "schema-id"}
        items = [
            {"type": "Table", "hierarchy": {"item": parent_item}},
            {"type": "Table", "hierarchy": {"item": parent_item, "object": schema}},
        ]
        rows, _ = _prepare_display_items(
            Namespace(long=True, output_format="json"), items
        )
        assert not {
            "parent_object_type",
            "parent_object_name",
            "parent_object_id",
        }.intersection(rows[0])
        assert rows[0]["parent_item_id"] == "parent-item-id"
        assert rows[1]["parent_object_type"] == "Schema"
        assert rows[1]["parent_object_name"] == "dbo"
        assert rows[1]["parent_object_id"] == "schema-id"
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
        assert rows[0]["parent_item_type"] is None
        assert rows[1]["parent_item_id"] == "model-id"
        assert rows[1]["endorsement"] is None
        assert "parent_object_id" not in rows[1]
        assert "sensitivity_label" not in rows[0]

        rows, _ = _prepare_display_items(
            Namespace(output_format="text", query="[?parent_item_id=='model-id']"),
            [app, table],
        )
        assert len(rows) == 1 and rows[0]["type"] == "Table"
        assert "endorsement" not in rows[0] and "parent_item_id" not in rows[0]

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
        args = Namespace(
            query="[].{table:id, parent_item:parent_item_id, ws:workspace_id}"
        )
        table = {
            "id": "table-id",
            "type": "Table",
            "hierarchy": {
                "workspace": {"id": "workspace-id"},
                "item": {"id": "item-id", "type": "Lakehouse"},
            },
        }
        rows, _ = _prepare_display_items(args, [table])
        assert rows == [
            {"table": "table-id", "parent_item": "item-id", "ws": "workspace-id"}
        ]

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
        parent_item_id = "22222222-2222-2222-2222-222222222222"
        table_id = parent_item_id + "_aGFzaA"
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
                    "item": {"id": parent_item_id, "type": "Lakehouse"},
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
                "Parent Item Type: Lakehouse",
                f"Parent Item ID: {parent_item_id}",
            ]
            assert "None" not in "\n".join(lines)
        else:
            assert lines[0].split() == [
                "name",
                "type",
                "workspace",
                "description",
                "parent_item_type",
            ]
            assert "Finance team workspace" in lines[2]
            assert lines[3].split() == ["Sales", "Table", "Finance", "Lakehouse"]
            assert not any(lines[4:])

    @pytest.mark.parametrize("long", [False, True])
    def test_find_projected_ids(self, long: bool, mock_questionary_print) -> None:
        args = Namespace(command="find", output_format="text", long=long, query="[].id")
        _display_items(args, *_prepare_display_items(args, [{"id": "report-id"}]))
        assert mock_questionary_print.call_args_list[0].args[0] == "report-id"

    def test_uniform_workspace_results_omit_nulls_and_ignore_governance(
        self, mock_questionary_print
    ) -> None:
        ws_rows = [
            {
                "id": "11111111-1111-1111-1111-111111111111",
                "type": "Workspace",
                "catalogEntryType": "Workspace",
                "displayName": "Finance",
                "endorsement": {"status": "Certified"},
                "sensitivityLabel": {
                    "id": "44444444-4444-4444-4444-444444444444",
                    "displayName": "Confidential",
                },
            }
        ]
        json_rows, _ = _prepare_display_items(
            Namespace(long=True, output_format="json"), ws_rows
        )
        assert json_rows == [
            {
                "name": "Finance",
                "id": "11111111-1111-1111-1111-111111111111",
                "type": "Workspace",
            }
        ]
        text_rows, _ = _prepare_display_items(
            Namespace(long=False, output_format="text"), ws_rows
        )
        assert text_rows == [{"name": "Finance", "type": "Workspace"}]

    def test_object_parent_item_name_sublabel_parent_ids_score_and_highlights(
        self, mock_questionary_print
    ) -> None:
        items = [
            {
                "id": "item1_tbl",
                "type": "Table",
                "catalogEntryType": "Object",
                "displayName": "DimCustomer",
                "@search.score": 0.87,
                "@search.highlights": {"displayName": ["Dim<em>Customer</em>"]},
                "hierarchy": {
                    "workspace": {"id": "ws-1", "displayName": "Finance"},
                    "item": {
                        "id": "item-1",
                        "displayName": "GoldLH",
                        "type": "Lakehouse",
                    },
                    "object": {
                        "id": "item1_dbo",
                        "displayName": "dbo",
                        "type": "Schema",
                    },
                },
            },
            {
                "id": "rep-1",
                "type": "Report",
                "catalogEntryType": "FabricItem",
                "displayName": "Monthly Revenue",
                "@search.score": 0.92,
                "hierarchy": {
                    "workspace": {"id": "ws-1", "displayName": "Finance"},
                    "workspaceApp": {"id": "app-1", "displayName": "Finance App"},
                },
                "endorsement": {"status": "Certified"},
                "sensitivityLabel": {
                    "id": "lbl-1",
                    "displayName": "Finance",
                    "parent": {"id": "lbl-0", "displayName": "Confidential"},
                },
            },
        ]
        compact_text, _ = _prepare_display_items(
            Namespace(long=False, output_format="text"), items
        )
        assert compact_text[0]["parent_item_type"] == "Lakehouse"
        assert compact_text[0]["parent_item_name"] == "GoldLH"
        assert "Dim<em>Customer</em>" in compact_text[0]["highlights"]

        long_json, _ = _prepare_display_items(
            Namespace(long=True, output_format="json"), items
        )
        assert long_json[0]["parent_item_name"] == "GoldLH"
        assert long_json[0]["parent_object_type"] == "Schema"
        assert long_json[0]["parent_object_name"] == "dbo"
        assert long_json[0]["parent_object_id"] == "item1_dbo"
        assert long_json[0]["score"] == 0.87
        assert long_json[0]["highlights"] == {"displayName": ["Dim<em>Customer</em>"]}
        assert long_json[1]["sensitivity_label"] == "Confidential > Finance"
        assert long_json[1]["sensitivity_label_id"] == "lbl-1"
        assert long_json[1]["workspace_app"] == "Finance App"
        assert long_json[1]["workspace_app_id"] == "app-1"
        assert long_json[1]["score"] == 0.92
        assert "highlights" not in long_json[1]

    def test_filter_only_and_highlight_payload_and_continuation(self) -> None:
        parser, _ = create_parser_and_subparsers()
        args = parser.parse_args(["find", "-P", "type=Workspace", "--highlight"])
        payload = _build_search_payload(args, False)
        assert "search" not in payload
        assert payload["filter"] == "Type eq 'Workspace'"
        assert payload["highlight"] is True
        next_payload = _next_page_payload("tok", payload)
        assert next_payload == {"continuationToken": "tok", "pageSize": 1000}

        empty_args = parser.parse_args(["find"])
        with pytest.raises(FabricCLIError):
            _build_search_payload(empty_args, False)

    def test_interactive_summary_shows_approx_count_out_of_results(
        self, mock_questionary_print
    ) -> None:
        args = Namespace(command="find", output_format="text", long=False)
        rows = [{"name": f"R{i}", "type": "Report"} for i in range(3)]
        _display_page(
            args,
            rows,
            use_key_values=False,
            has_more_pages=True,
            total_count=0,
            approx_count=420,
        )
        output = " ".join(str(c) for c in mock_questionary_print.call_args_list)
        assert "Showing 3 out of ~420 results" in output

    @pytest.mark.parametrize("long", [False, True])
    def test_mixed_row_and_scalar_jmespath_does_not_crash_text_output(
        self, long: bool, mock_questionary_print
    ) -> None:
        args = Namespace(
            command="find",
            long=long,
            output_format="text",
            query="[[0], 'summary']",
        )
        report = {"id": "report-id", "displayName": "Sales", "type": "Report"}
        rows, use_kv = _prepare_display_items(args, [report])
        assert not use_kv
        _display_items(args, rows, use_kv)
        mock_questionary_print.assert_called()

    def test_row_preserving_query_identity_check_handles_large_sets_and_rejects_copies(
        self,
    ) -> None:
        items = [
            {"id": f"id-{i}", "displayName": f"Report {i}", "type": "Report"}
            for i in range(12_000)
        ]
        # Identity lookup over a large result set stays linear instead of O(n^2).
        start = time.perf_counter()
        compact_rows, compact_kv = _prepare_display_items(
            Namespace(long=False, output_format="text", query="."),
            items,
        )
        elapsed = time.perf_counter() - start
        assert not compact_kv
        assert len(compact_rows) == 12_000
        assert list(compact_rows[0]) == ["name", "type"]
        assert list(compact_rows[-1]) == ["name", "type"]
        assert (
            elapsed < 2.0
        ), f"Row-preserving query took {elapsed:.2f}s (expected < 2.0s)"

        filtered_compact, filtered_compact_kv = _prepare_display_items(
            Namespace(long=False, output_format="text", query="[?type=='Report']"),
            items[:200],
        )
        assert not filtered_compact_kv
        assert len(filtered_compact) == 200
        assert list(filtered_compact[0]) == ["name", "type"]

        long_rows, long_kv = _prepare_display_items(
            Namespace(long=True, output_format="text", query="[?type=='Report']"),
            items[:50],
        )
        assert long_kv
        assert len(long_rows) == 50
        assert long_rows[0]["id"] == "id-0"

        # Projected dict copies have equal contents but new identities, so they
        # must not be treated as whole source rows.
        single = items[:1]
        for long_mode in (False, True):
            projected_rows, projected_kv = _prepare_display_items(
                Namespace(
                    long=long_mode,
                    output_format="text",
                    query="[].{name: name, type: type, id: id}",
                ),
                single,
            )
            assert not projected_kv
            assert projected_rows == [
                {"name": "Report 0", "type": "Report", "id": "id-0"}
            ]

            mixed_rows, mixed_kv = _prepare_display_items(
                Namespace(
                    long=long_mode,
                    output_format="text",
                    query="[[0], 'summary']",
                ),
                single,
            )
            assert not mixed_kv
            assert len(mixed_rows) == 2
            assert mixed_rows[0]["id"] == "id-0"
            assert mixed_rows[1] == "summary"

    @pytest.mark.parametrize(
        ("count", "has_more_pages", "approx_count", "expected"),
        [
            (3, True, 420, "Showing 3 out of ~420 results"),
            (1250, True, 142500, "Showing 1,250 out of ~142,500 results"),
            (1000, True, None, "Showing 1,000 results (more available)"),
            (1250, False, None, "1,250 results found"),
            (3, True, 3, "Showing 3 results (more available)"),
            (5, True, 3, "Showing 5 results (more available)"),
            (1, True, 1, "Showing 1 result (more available)"),
            (3, True, None, "Showing 3 results (more available)"),
        ],
    )
    def test_print_search_summary_requires_approx_greater_than_count(
        self,
        count: int,
        has_more_pages: bool,
        approx_count: int | None,
        expected: str,
        mock_print_grey,
    ) -> None:
        _print_search_summary(
            count, has_more_pages=has_more_pages, approx_count=approx_count
        )
        grey_lines = [call.args[0] for call in mock_print_grey.call_args_list]
        assert expected in grey_lines

    def test_interactive_empty_final_page_emits_final_summary(
        self, monkeypatch: pytest.MonkeyPatch, mock_questionary_print, mock_print_grey
    ) -> None:
        pages = iter(
            [
                (
                    [
                        {"id": "1", "displayName": "R1", "type": "Report"},
                        {"id": "2", "displayName": "R2", "type": "Report"},
                    ],
                    "tok-2",
                    None,
                ),
                ([], None, None),
            ]
        )
        monkeypatch.setattr(
            "fabric_cli.commands.find.fab_find._fetch_results",
            lambda args, payload: next(pages),
        )
        monkeypatch.setattr("builtins.input", lambda *a: "")
        args = Namespace(command="find", output_format="text", long=False)

        _find_interactive(args, {"search": "sales", "pageSize": 30})

        grey_lines = [call.args[0] for call in mock_print_grey.call_args_list]
        assert "Showing 2 results (more available)" in grey_lines
        assert "2 results found" in grey_lines

    def test_interactive_filtered_empty_final_page_emits_final_summary(
        self, monkeypatch: pytest.MonkeyPatch, mock_questionary_print, mock_print_grey
    ) -> None:
        pages = iter(
            [
                (
                    [{"id": "1", "displayName": "R1", "type": "Report"}],
                    "tok-2",
                    None,
                ),
                (
                    [{"id": "2", "displayName": "N1", "type": "Notebook"}],
                    None,
                    None,
                ),
            ]
        )
        monkeypatch.setattr(
            "fabric_cli.commands.find.fab_find._fetch_results",
            lambda args, payload: next(pages),
        )
        monkeypatch.setattr("builtins.input", lambda *a: "")
        args = Namespace(
            command="find",
            output_format="text",
            long=False,
            query="[?type=='Report']",
        )

        _find_interactive(args, {"search": "sales", "pageSize": 30})

        grey_lines = [call.args[0] for call in mock_print_grey.call_args_list]
        assert "Showing 1 result (more available)" in grey_lines
        assert "1 result found" in grey_lines

    def test_interactive_interrupted_pagination_does_not_emit_final_summary(
        self, monkeypatch: pytest.MonkeyPatch, mock_questionary_print, mock_print_grey
    ) -> None:
        monkeypatch.setattr(
            "fabric_cli.commands.find.fab_find._fetch_results",
            lambda args, payload: (
                [{"id": "1", "displayName": "R1", "type": "Report"}],
                "tok-2",
                None,
            ),
        )
        monkeypatch.setattr(
            "builtins.input", lambda *a: (_ for _ in ()).throw(EOFError)
        )
        args = Namespace(command="find", output_format="text", long=False)

        _find_interactive(args, {"search": "sales", "pageSize": 30})

        grey_lines = [call.args[0] for call in mock_print_grey.call_args_list]
        assert "Showing 1 result (more available)" in grey_lines
        assert "1 result found" not in grey_lines

    def test_interactive_scalar_query_empty_final_page_omits_row_summary(
        self, monkeypatch: pytest.MonkeyPatch, mock_questionary_print, mock_print_grey
    ) -> None:
        pages = iter(
            [
                (
                    [{"id": "1", "displayName": "R1", "type": "Report"}],
                    "tok-2",
                    None,
                ),
                ([], None, None),
            ]
        )
        monkeypatch.setattr(
            "fabric_cli.commands.find.fab_find._fetch_results",
            lambda args, payload: next(pages),
        )
        monkeypatch.setattr("builtins.input", lambda *a: "")
        args = Namespace(
            command="find", output_format="text", long=False, query="[].id"
        )

        _find_interactive(args, {"search": "sales", "pageSize": 30})

        grey_lines = [call.args[0] for call in mock_print_grey.call_args_list]
        assert not any("found" in line for line in grey_lines)

    def test_compact_text_truncates_long_highlights_and_parent_item_name(
        self, monkeypatch: pytest.MonkeyPatch, mock_questionary_print
    ) -> None:
        monkeypatch.setenv("COLUMNS", "80")
        long_parent_item_name = "L" * 80
        long_highlight = "H" * 80
        args = Namespace(command="find", output_format="text", long=False)
        item = {
            "id": "tbl-1",
            "type": "Table",
            "displayName": "Sales",
            "@search.highlights": {"description": [long_highlight]},
            "hierarchy": {
                "workspace": {"id": "ws-1", "displayName": "Finance"},
                "item": {
                    "id": "lh-1",
                    "type": "Lakehouse",
                    "displayName": long_parent_item_name,
                },
            },
        }

        _display_items(args, *_prepare_display_items(args, [item]))

        rendered = "\n".join(
            call.args[0] for call in mock_questionary_print.call_args_list
        )
        assert long_parent_item_name not in rendered
        assert long_highlight not in rendered
        assert "…" in rendered

    @pytest.mark.parametrize("body", ["[]", '"ok"', "null", "123"])
    def test_parse_response_200_rejects_non_dict_json(self, body: str) -> None:
        response = ApiResponse(200, body, body.encode(), CaseInsensitiveDict())
        with pytest.raises(FabricCLIError) as exc:
            _parse_response(response, Namespace())
        assert exc.value.status_code == fab_constant.ERROR_INVALID_JSON
        assert ErrorMessages.Common.invalid_json_format() in str(exc.value)

    @pytest.mark.parametrize("body", ['["err"]', '"bad gateway"', "null", "500"])
    def test_parse_response_non_200_handles_non_dict_json(self, body: str) -> None:
        response = ApiResponse(500, body, body.encode(), CaseInsensitiveDict())
        with pytest.raises(FabricCLIError) as exc:
            _parse_response(response, Namespace())
        assert exc.value.status_code == fab_constant.ERROR_UNEXPECTED_ERROR
        assert ErrorMessages.Find.search_failed(body) in str(exc.value)

    def test_fetch_results_treats_null_value_as_empty_list(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        body = '{"value": null}'
        monkeypatch.setattr(
            "fabric_cli.commands.find.fab_find.catalog_api.search",
            lambda args, payload: ApiResponse(
                200, body, body.encode(), CaseInsensitiveDict()
            ),
        )
        items, token, approx = _fetch_results(Namespace(), {"search": "sales"})
        assert items == []
        assert token is None
        assert approx is None

    @pytest.mark.parametrize("raw_value", ["bad", {}, 42, True])
    def test_fetch_results_rejects_non_list_value(
        self, raw_value, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        body = json.dumps({"value": raw_value})
        monkeypatch.setattr(
            "fabric_cli.commands.find.fab_find.catalog_api.search",
            lambda args, payload: ApiResponse(
                200, body, body.encode(), CaseInsensitiveDict()
            ),
        )
        with pytest.raises(FabricCLIError) as exc:
            _fetch_results(Namespace(), {"search": "sales"})
        assert exc.value.status_code == fab_constant.ERROR_INVALID_ENTRIES_FORMAT
        assert ErrorMessages.Common.invalid_entries_format() in str(exc.value)

    @pytest.mark.parametrize(
        "malformed_items",
        [
            ["not-a-dict"],
            [{"hierarchy": "bad"}],
            [{"hierarchy": {"workspace": "Finance"}}],
            [{"hierarchy": {"item": 123}}],
            [{"hierarchy": {"object": []}}],
            [{"hierarchy": {"workspaceApp": "App"}}],
            [{"endorsement": "Certified"}],
            [{"sensitivityLabel": "Confidential"}],
            [{"sensitivityLabel": {"parent": "Confidential"}}],
        ],
    )
    def test_prepare_display_items_rejects_malformed_entry_shapes(
        self, malformed_items: list
    ) -> None:
        with pytest.raises(FabricCLIError) as exc:
            _prepare_display_items(
                Namespace(long=True, output_format="json"), malformed_items
            )
        assert exc.value.status_code == fab_constant.ERROR_INVALID_ENTRIES_FORMAT
        assert ErrorMessages.Common.invalid_entries_format() in str(exc.value)

    def test_empty_strings_and_empty_hierarchy_nodes_are_normalized_and_omitted(
        self,
    ) -> None:
        item = {
            "id": "rep-1",
            "type": "Report",
            "displayName": "Sales",
            "workspaceName": "",
            "workspaceId": "",
            "endorsement": {"status": ""},
            "sensitivityLabel": {
                "id": "",
                "displayName": "",
                "parent": {"id": "", "displayName": ""},
            },
            "hierarchy": {
                "workspace": {"id": "", "displayName": ""},
                "workspaceApp": {"id": "", "displayName": ""},
                "item": {"type": "", "displayName": None, "id": ""},
                "object": {"type": None, "displayName": "", "id": None},
            },
        }
        long_json, _ = _prepare_display_items(
            Namespace(long=True, output_format="json"), [item]
        )
        assert long_json == [{"name": "Sales", "id": "rep-1", "type": "Report"}]

        compact_text, _ = _prepare_display_items(
            Namespace(long=False, output_format="text"), [item]
        )
        assert compact_text == [{"name": "Sales", "type": "Report"}]

    def test_workspace_entry_never_exposes_containing_workspace_fields(self) -> None:
        ws_entry = {
            "id": "ws-1",
            "type": "Workspace",
            "catalogEntryType": "Workspace",
            "displayName": "Finance",
            "workspaceId": "ws-1",
            "workspaceName": "Finance",
            "hierarchy": {
                "workspace": {"id": "ws-1", "displayName": "Finance"},
            },
        }
        long_json, _ = _prepare_display_items(
            Namespace(long=True, output_format="json"), [ws_entry]
        )
        assert long_json == [{"name": "Finance", "id": "ws-1", "type": "Workspace"}]

        compact_text, _ = _prepare_display_items(
            Namespace(long=False, output_format="text"), [ws_entry]
        )
        assert compact_text == [{"name": "Finance", "type": "Workspace"}]

    @staticmethod
    def _mixed_query_items() -> list[dict]:
        return [
            {
                "id": "rep-1",
                "type": "Report",
                "catalogEntryType": "FabricItem",
                "displayName": "Monthly Revenue",
                "description": "Revenue summary",
                "@search.score": 0.0,
                "@search.highlights": {"displayName": ["Monthly <em>Revenue</em>"]},
                "endorsement": {"status": "Certified"},
                "sensitivityLabel": {
                    "id": "lbl-1",
                    "displayName": "Confidential",
                },
                "hierarchy": {
                    "workspace": {"id": "ws-1", "displayName": "Finance"},
                    "workspaceApp": {"id": "app-1", "displayName": "Finance App"},
                },
            },
            {
                "id": "tbl-1",
                "type": "Table",
                "catalogEntryType": "Object",
                "displayName": "DimCustomer",
                "hierarchy": {
                    "workspace": {"id": "ws-1", "displayName": "Finance"},
                    "item": {
                        "id": "lh-1",
                        "displayName": "GoldLH",
                        "type": "Lakehouse",
                    },
                    "object": {
                        "id": "sch-1",
                        "displayName": "dbo",
                        "type": "Schema",
                    },
                },
            },
            {
                "id": "ws-1",
                "type": "Workspace",
                "catalogEntryType": "Workspace",
                "displayName": "Finance",
            },
        ]

    @pytest.mark.parametrize("query", ["[?type=='Workspace']", "[2]"])
    def test_row_preserving_query_prunes_absent_columns_for_workspace_subset(
        self, query: str
    ) -> None:
        items = self._mixed_query_items()

        compact_json, compact_json_kv = _prepare_display_items(
            Namespace(long=False, output_format="json", query=query), items
        )
        assert not compact_json_kv
        assert compact_json == [{"name": "Finance", "type": "Workspace", "id": "ws-1"}]

        long_json, long_json_kv = _prepare_display_items(
            Namespace(long=True, output_format="json", query=query), items
        )
        assert not long_json_kv
        assert long_json == [{"name": "Finance", "id": "ws-1", "type": "Workspace"}]

        compact_text, compact_text_kv = _prepare_display_items(
            Namespace(long=False, output_format="text", query=query), items
        )
        assert not compact_text_kv
        assert compact_text == [{"name": "Finance", "type": "Workspace"}]

    def test_row_preserving_query_prunes_parent_columns_and_preserves_falsy_score(
        self,
    ) -> None:
        items = self._mixed_query_items()
        query = "[?type=='Report']"

        long_json, long_json_kv = _prepare_display_items(
            Namespace(long=True, output_format="json", query=query), items
        )
        assert not long_json_kv
        assert long_json == [
            {
                "name": "Monthly Revenue",
                "id": "rep-1",
                "type": "Report",
                "workspace": "Finance",
                "workspace_id": "ws-1",
                "description": "Revenue summary",
                "endorsement": "Certified",
                "sensitivity_label": "Confidential",
                "sensitivity_label_id": "lbl-1",
                "workspace_app": "Finance App",
                "workspace_app_id": "app-1",
                "score": 0.0,
                "highlights": {"displayName": ["Monthly <em>Revenue</em>"]},
            }
        ]

        compact_json, compact_json_kv = _prepare_display_items(
            Namespace(long=False, output_format="json", query=query), items
        )
        assert not compact_json_kv
        assert compact_json == [
            {
                "name": "Monthly Revenue",
                "type": "Report",
                "workspace": "Finance",
                "description": "Revenue summary",
                "id": "rep-1",
                "workspace_id": "ws-1",
                "highlights": {"displayName": ["Monthly <em>Revenue</em>"]},
            }
        ]

        compact_text, compact_text_kv = _prepare_display_items(
            Namespace(long=False, output_format="text", query=query), items
        )
        assert not compact_text_kv
        assert compact_text == [
            {
                "name": "Monthly Revenue",
                "type": "Report",
                "workspace": "Finance",
                "description": "Revenue summary",
                "highlights": "displayName: Monthly <em>Revenue</em>",
            }
        ]

        # Retaining a table without a parent_item_name prunes parent_item_name
        # while keeping parent_item_type and parent_item_id.
        tables = [
            items[1],
            {
                "id": "tbl-2",
                "type": "Table",
                "catalogEntryType": "Object",
                "displayName": "FactSales",
                "hierarchy": {
                    "item": {"id": "sm-1", "type": "SemanticModel"},
                },
            },
        ]
        table_json, _ = _prepare_display_items(
            Namespace(long=False, output_format="json", query="[?id=='tbl-2']"),
            tables,
        )
        assert table_json == [
            {
                "name": "FactSales",
                "type": "Table",
                "id": "tbl-2",
                "parent_item_type": "SemanticModel",
                "parent_item_id": "sm-1",
            }
        ]
        table_text, _ = _prepare_display_items(
            Namespace(long=False, output_format="text", query="[?id=='tbl-2']"),
            tables,
        )
        assert table_text == [
            {
                "name": "FactSales",
                "type": "Table",
                "parent_item_type": "SemanticModel",
            }
        ]

    @pytest.mark.parametrize("long", [False, True])
    @pytest.mark.parametrize("output_format", ["json", "text"])
    def test_explicit_projection_preserves_null_keys(
        self, long: bool, output_format: str
    ) -> None:
        items = self._mixed_query_items()
        rows, use_kv = _prepare_display_items(
            Namespace(
                long=long,
                output_format=output_format,
                query="[?type=='Workspace'].{name: name, workspace: workspace}",
            ),
            items,
        )
        assert not use_kv
        assert rows == [{"name": "Finance", "workspace": None}]

    @pytest.mark.parametrize(
        "params",
        [
            "type=[Report,,Notebook]",
            "type=[Report,Notebook,]",
            "endorsement=Certifed",
            "label=not-a-guid",
            "workspace=Finance",
            "endorsement=[Promoted,Certified,MasterData,None],endorsement!=[Promoted,Certified]",
        ],
    )
    def test_offline_param_validation_rejects_bad_values_and_caps(
        self, params: str
    ) -> None:
        args = Namespace(search_text="sales", params=params)
        with pytest.raises(FabricCLIError):
            _build_search_payload(args, False)

    def test_workspace_filter_rejects_non_guid_and_over_limit(self) -> None:
        with pytest.raises(FabricCLIError) as exc:
            _build_search_payload(
                Namespace(search_text="sales", params="workspace=Finance"), False
            )
        assert exc.value.status_code == fab_constant.ERROR_INVALID_INPUT
        assert ErrorMessages.Find.invalid_workspace_guid("Finance").rstrip(".") in (
            exc.value.message
        )

        thirteen_guids = ",".join(
            f"{i:08x}-1111-1111-1111-111111111111" for i in range(13)
        )
        with pytest.raises(FabricCLIError) as exc_cap:
            _build_search_payload(
                Namespace(search_text="sales", params=f"workspace=[{thirteen_guids}]"),
                False,
            )
        assert exc_cap.value.status_code == fab_constant.ERROR_INVALID_INPUT
        assert ErrorMessages.Find.too_many_filter_values("workspace", 12).rstrip(
            "."
        ) in (exc_cap.value.message)

    def test_find_help_renders_optional_query_synopsis_and_quoted_brackets(
        self,
    ) -> None:
        parser, _ = create_parser_and_subparsers()
        find_parser = next(
            action.choices["find"]
            for action in parser._subparsers._group_actions
            if hasattr(action, "choices") and "find" in action.choices
        )
        rendered = find_parser.format_help()
        assert "Usage: find [query] [-P <filters>]..." in rendered
        assert "-P 'type=[Report,SemanticModel]'" in rendered
        assert "-P 'endorsement=[Certified,Promoted]'" in rendered
        assert "-P type=[" not in rendered
        assert "-P type!=[" not in rendered
        assert "-P endorsement=[" not in rendered


@pytest.mark.usefixtures("stop_after_first_page")
class TestFindCatalogEntries:
    """Tests for table and workspace entries and for type and workspace filters.

    Uses handcrafted VCR cassettes (not recordable). VCR matches the JSON
    request body, so each test also verifies the exact filter sent to the API.
    """

    @pytest.fixture(autouse=True)
    def _skip_on_record(self, vcr_mode):
        if vcr_mode == "all":
            pytest.skip("Synthetic cassettes — not recordable")

    def test_find_table_shows_parent_item_type_success(
        self,
        cli_executor: CLIExecutor,
        mock_questionary_print,
    ):
        """A table result shows the parent item's type."""
        cli_executor.exec_command("find 'customer_id' -P type=table")

        _assert_strings_in_mock_calls(
            ["DimCustomer", "Table", "Lakehouse", "parent_item_type"],
            should_exist=True,
            mock_calls=mock_questionary_print.call_args_list,
        )

    def test_find_table_long_shows_parent_item_id_and_schema_success(
        self,
        cli_executor: CLIExecutor,
        mock_questionary_print,
    ):
        """With -l, show the parent schema separately from the parent item."""
        cli_executor.exec_command(
            "find 'customer_id' -P type=Table,parent_item_type=lakehouse -l"
        )

        _assert_strings_in_mock_calls(
            [
                "Parent Item ID: 22222222-2222-2222-2222-222222222222",
                "Parent Object Type: Schema",
                "Parent Object Name: dbo",
                "Parent Object ID: 22222222-2222-2222-2222-222222222222_c2NoZW1h",
            ],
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
        assert_fabric_cli_error,
    ) -> None:
        """Send the typo unchanged and suggest a correction after the API rejects it."""
        cli_executor.exec_command("find 'data' -P type=Lakehoues")

        assert_fabric_cli_error(
            fab_constant.ERROR_TYPE_NOT_FOUND,
            "The specified type 'Lakehoues' was not found.",
        )
        assert_fabric_cli_error(
            fab_constant.ERROR_TYPE_NOT_FOUND,
            "Did you mean 'Lakehouse'?",
        )
