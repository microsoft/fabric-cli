# Copyright (c) Microsoft Corporation.
# Licensed under the MIT License.

"""Find command for searching the OneLake catalog."""

import json
import re
from argparse import Namespace
from collections.abc import Iterator
from typing import Any

from fabric_cli.client import fab_api_catalog as catalog_api
from fabric_cli.client.fab_api_types import ApiResponse
from fabric_cli.commands.find import FILTER_PROPERTIES
from fabric_cli.core import fab_constant, fab_logger, fab_state_config
from fabric_cli.core.completers.fab_find_completers import suggest_type
from fabric_cli.core.fab_decorators import handle_exceptions, set_command_context
from fabric_cli.core.fab_exceptions import FabricCLIError
from fabric_cli.errors import ErrorMessages
from fabric_cli.utils import fab_jmespath as utils_jmespath
from fabric_cli.utils import fab_ui as utils_ui

_GUID_PATTERN = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)


@handle_exceptions()
@set_command_context()
def find_command(args: Namespace) -> None:
    """Search the OneLake catalog for entries, including objects inside items."""
    if isinstance(args.query, list):
        # The shell already removed the outer quotes. Literal quotes belong to JMESPath.
        args.query = " ".join(args.query)

    is_interactive = (
        getattr(args, "fab_mode", None) == fab_constant.FAB_MODE_INTERACTIVE
    )
    payload = _build_search_payload(args, is_interactive)

    utils_ui.print_grey("Searching...")

    if is_interactive:
        _find_interactive(args, payload)
    else:
        _find_commandline(args, payload)


def _fetch_results(
    args: Namespace, payload: dict[str, Any]
) -> tuple[list[dict], str | None]:
    """Execute a catalog search request and return parsed results.

    Returns:
        Tuple of (items list, continuation_token or None).

    Raises:
        FabricCLIError: On API error or invalid response body.
    """
    response = catalog_api.search(args, payload)
    results = _parse_response(response, args)

    items = results.get("value", [])
    continuation_token = results.get("continuationToken", "") or None
    return items, continuation_token


def _next_page_payload(token: str, current: dict[str, Any]) -> dict[str, Any]:
    """Build a continuation payload for the next page."""
    return {"continuationToken": token, "pageSize": current.get("pageSize", 50)}


def _print_search_summary(count: int, has_more_pages: bool = False) -> None:
    """Print the search result summary line."""
    label = "item" if count == 1 else "items"
    count_msg = f"{count} {label} found" + (
        " (more available)" if has_more_pages else ""
    )
    utils_ui.print_grey("")
    utils_ui.print_grey(count_msg)
    utils_ui.print_grey("")


def _display_empty_results(args: Namespace) -> None:
    """Emit an empty result array for JSON and keep the text status on stderr."""
    utils_ui.print_grey("No items found.")
    utils_ui.print_output_format(args, data=[])


def _display_page(
    args: Namespace,
    display_items: list[Any],
    use_key_values: bool,
    has_more_pages: bool,
    total_count: int,
) -> int:
    """Display a page of results, returning the updated total count."""
    if display_items:
        total_count += len(display_items)
        if isinstance(display_items[0], dict):
            _print_search_summary(total_count, has_more_pages)
        _display_items(args, display_items, use_key_values)
    return total_count


def _find_interactive(args: Namespace, payload: dict[str, Any]) -> None:
    """Fetch and display results page by page, prompting between pages."""
    total_count = 0
    items, continuation_token = _fetch_results(args, payload)
    display_items, use_key_values = _prepare_display_items(args, items)
    total_count = _display_page(
        args, display_items, use_key_values, continuation_token is not None, total_count
    )

    while continuation_token is not None:
        if display_items:
            try:
                utils_ui.print_grey("")
                input("Press Enter to continue... (Ctrl+C to stop)")
            except (KeyboardInterrupt, EOFError):
                utils_ui.print_grey("")
                break

        payload = _next_page_payload(continuation_token, payload)
        items, continuation_token = _fetch_results(args, payload)
        display_items, use_key_values = _prepare_display_items(args, items)
        total_count = _display_page(
            args,
            display_items,
            use_key_values,
            continuation_token is not None,
            total_count,
        )

    if total_count == 0:
        _display_empty_results(args)


def _find_commandline(args: Namespace, payload: dict[str, Any]) -> None:
    """Fetch all results across pages and display."""
    all_items: list[dict] = []
    items, continuation_token = _fetch_results(args, payload)
    all_items.extend(items)

    while continuation_token is not None:
        payload = _next_page_payload(continuation_token, payload)
        items, continuation_token = _fetch_results(args, payload)
        all_items.extend(items)

    display_items, use_key_values = _prepare_display_items(args, all_items)
    if not display_items:
        _display_empty_results(args)
        return
    _display_page(args, display_items, use_key_values, False, 0)


def _build_search_payload(args: Namespace, is_interactive: bool) -> dict[str, Any]:
    """Build the search request payload from command arguments."""
    request: dict[str, Any] = {"search": args.search_text}
    request["pageSize"] = 30 if is_interactive else 1000

    clauses = _build_filter_clauses(args)
    if clauses:
        request["filter"] = " and ".join(clauses)

    return request


def _quote_filter_value(value: str) -> str:
    """Quote a filter value as an OData string literal."""
    return "'" + value.replace("'", "''") + "'"


def _iter_filters(args: Namespace) -> Iterator[tuple[str, str, list[str]]]:
    """Yield filter keys, operators and values with the original value casing."""
    params = getattr(args, "params", None)
    groups = [params] if isinstance(params, str) else params or []

    # Split before the next assignment so empty values survive validation and
    # commas inside lists or workspace display names stay in the value.
    assignments = (
        part for group in groups for part in re.split(r",(?=\s*[\w.]+!?=)", group)
    )
    for assignment in assignments:
        assignment = assignment.strip()
        match = re.fullmatch(r"([\w.]+)(!?=)(.*)", assignment)
        if not match:
            raise FabricCLIError(
                ErrorMessages.Common.invalid_parameter_format(assignment),
                fab_constant.ERROR_INVALID_INPUT,
            )
        key, op, value = match.groups()
        clean_key = key.lower()
        if clean_key not in FILTER_PROPERTIES:
            raise FabricCLIError(
                ErrorMessages.Common.unsupported_parameter(key),
                fab_constant.ERROR_INVALID_INPUT,
            )
        operator = "ne" if op == "!=" else "eq"
        yield clean_key, operator, _split_param_values(clean_key, value)


def _build_filter_clauses(args: Namespace) -> list[str]:
    """Group each parameter's comparisons before joining filters with AND."""
    filters = []
    for clean_key, operator, values in _iter_filters(args):
        comparisons = []
        for v in values:
            prop = FILTER_PROPERTIES[clean_key]
            if clean_key == "workspace" and _GUID_PATTERN.fullmatch(v):
                prop = "Hierarchy/Workspace/Id"
            comparisons.append(f"{prop} {operator} {_quote_filter_value(v)}")
        joiner = " or " if operator == "eq" else " and "
        clause = joiner.join(comparisons)
        filters.append(f"({clause})" if len(comparisons) > 1 else clause)

    return filters


def _split_param_values(key: str, value: str) -> list[str]:
    """Split a bracketed list ([a,b]) or a single value into a list of values."""
    value = (value or "").strip()
    if value.startswith("[") and value.endswith("]"):
        values = [v.strip() for v in value[1:-1].split(",") if v.strip()]
    elif key != "workspace" and any(char in value for char in "[],"):
        raise FabricCLIError(
            ErrorMessages.Common.invalid_parameter_format(f"{key}={value}"),
            fab_constant.ERROR_INVALID_INPUT,
        )
    else:
        values = [value] if value else []
    if not values:
        raise FabricCLIError(
            ErrorMessages.Find.empty_filter_value(key),
            fab_constant.ERROR_INVALID_INPUT,
        )
    return values


def _type_error_message(args: Namespace, message: str) -> str:
    """Suggest a correction only for the type the service rejected."""
    for key, _, values in _iter_filters(args):
        if key not in ("type", "item_type"):
            continue
        for value in values:
            if _quote_filter_value(value) not in message:
                continue
            suggestion = suggest_type(value, key)
            if suggestion:
                return ErrorMessages.Find.type_suggestion(message, suggestion)
    return message


def _parse_response(response: ApiResponse, args: Namespace) -> dict:
    """Parse a successful API response or raise FabricCLIError on failure."""
    try:
        data = json.loads(response.text)
    except json.JSONDecodeError:
        if response.status_code == 200:
            raise FabricCLIError(
                ErrorMessages.Common.invalid_json_format(),
                fab_constant.ERROR_INVALID_JSON,
            )
        raise FabricCLIError(
            ErrorMessages.Find.search_failed(response.text),
            fab_constant.ERROR_INVALID_JSON,
        )

    if response.status_code == 200:
        return data

    fab_logger.log_debug(f"Catalog search error: {data}")
    message = data.get("message") or response.text
    if data.get("errorCode") == "TypeNotFound":
        message = _type_error_message(args, message)
    raise FabricCLIError(
        ErrorMessages.Find.search_failed(message),
        data.get("errorCode", fab_constant.ERROR_UNEXPECTED_ERROR),
    )


def _get_workspace_field(item: dict, field: str) -> str | None:
    """Extract workspace field, supporting both flat and hierarchy formats."""
    ws = (item.get("hierarchy") or {}).get("workspace") or {}
    if field == "name":
        return ws.get("displayName") or item.get("workspaceName")
    if field == "id":
        return ws.get("id") or item.get("workspaceId")
    return None


def _get_owning_item(item: dict) -> dict:
    """Return the owning item of an object entry such as a table, or {}."""
    return (item.get("hierarchy") or {}).get("item") or {}


def _get_endorsement(item: dict) -> str | None:
    """Return the endorsement status, such as Promoted or Certified."""
    return (item.get("endorsement") or {}).get("status")


def _get_sensitivity_label(item: dict) -> str | None:
    """Return the sensitivity label name, falling back to its ID."""
    label = item.get("sensitivityLabel") or {}
    return label.get("displayName") or label.get("id")


def _get_workspace_app(item: dict) -> str | None:
    """Return the workspace app that publishes the item, if any."""
    app = (item.get("hierarchy") or {}).get("workspaceApp") or {}
    return app.get("displayName") or app.get("id")


def _prepare_display_items(
    args: Namespace, items: list[dict]
) -> tuple[list[Any], bool]:
    """Return search results and whether to render them as key-value blocks."""
    show_details = getattr(args, "long", False)
    has_descriptions = any(item.get("description") for item in items)
    optional_columns = {
        "endorsement": _get_endorsement,
        "sensitivity_label": _get_sensitivity_label,
        "workspace_app": _get_workspace_app,
    }
    present_columns = {
        name: getter
        for name, getter in optional_columns.items()
        if show_details and any(getter(item) for item in items)
    }
    has_owning_items = any(_get_owning_item(item) for item in items)

    display_items = []
    for item in items:
        # Preserve each mode's original field order before appending new fields.
        entry = {"name": item.get("displayName") or item.get("name")}
        if show_details:
            entry["id"] = item.get("id")
        entry["type"] = item.get("type")
        entry["workspace"] = _get_workspace_field(item, "name")
        if show_details:
            entry["workspace_id"] = _get_workspace_field(item, "id")
        if has_descriptions:
            entry["description"] = item.get("description") or ""
        if not show_details:
            entry["id"] = item.get("id")
            entry["workspace_id"] = _get_workspace_field(item, "id")
        if has_owning_items:
            owner = _get_owning_item(item)
            entry["item_type"] = owner.get("type")
            entry["item_id"] = owner.get("id")
        if show_details and (parent := (item.get("hierarchy") or {}).get("object")):
            entry["parent_type"] = parent.get("type")
            entry["parent_name"] = parent.get("displayName")
            entry["parent_id"] = parent.get("id")
        for name, getter in present_columns.items():
            entry[name] = getter(item)
        display_items.append(entry)

    if getattr(args, "query", None):
        query_result = utils_jmespath.evaluate(display_items, args.query)
        if query_result is None:
            return [], False
        if not isinstance(query_result, list):
            query_result = [query_result]
        # Filters retain the source rows. Projections own their field names and
        # may return scalar values, so leave their layout to the normal renderer.
        if not query_result or not any(query_result[0] is row for row in display_items):
            return query_result, False
        display_items = query_result

    output_format = getattr(args, "output_format", None) or fab_state_config.get_config(
        fab_constant.FAB_OUTPUT_FORMAT
    )
    if output_format == "json":
        return display_items, False
    if show_details:
        return [
            {k: v for k, v in row.items() if v is not None and v != ""}
            for row in display_items
        ], True

    columns = ["name", "type", "workspace"]
    if has_descriptions:
        columns.append("description")
    if has_owning_items:
        columns.append("item_type")
    return [
        {key: row.get(key) or "" for key in columns} for row in display_items
    ], False


def _display_items(
    args: Namespace,
    display_items: list[Any],
    use_key_values: bool,
) -> None:
    """Show a compact table or one detailed block per result."""
    utils_ui.print_output_format(
        args,
        data=display_items,
        show_headers=not use_key_values,
        show_key_value_list=use_key_values,
        truncate_columns=(
            None
            if getattr(args, "long", False)
            else ["description", "workspace", "name"]
        ),
    )
    utils_ui.print_grey("")
