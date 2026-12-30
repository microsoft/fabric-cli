# Copyright (c) Microsoft Corporation.
# Licensed under the MIT License.

"""Find command for searching the OneLake catalog."""

import json
import math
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
_KEY_OP_PATTERN = re.compile(r"([\w.]+)(!?=)")
_CANONICAL_ENDORSEMENTS = {
    "promoted": "Promoted",
    "certified": "Certified",
    "masterdata": "MasterData",
    "none": "None",
}
_FILTER_LIMITS = {
    "type": 500,
    "parent_item_type": 500,
    "workspace_id": 12,
    "workspace_name": 12,
    "endorsement": 5,
    "label": 12,
}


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
) -> tuple[list[dict], str | None, int | None]:
    """Execute a catalog search request and return parsed results.

    Returns:
        Tuple of (items list, continuation_token or None, approx_count or None).

    Raises:
        FabricCLIError: On API error or invalid response body.
    """
    response = catalog_api.search(args, payload)
    results = _parse_response(response, args)

    raw_items = results.get("value")
    if raw_items is None:
        items: list[dict] = []
    elif isinstance(raw_items, list):
        items = raw_items
    else:
        raise FabricCLIError(
            ErrorMessages.Common.invalid_entries_format(),
            fab_constant.ERROR_INVALID_ENTRIES_FORMAT,
        )
    raw_token = results.get("continuationToken")
    continuation_token = raw_token if isinstance(raw_token, str) and raw_token else None
    raw_approx = results.get("@search.approxCount")
    approx_count = (
        raw_approx
        if isinstance(raw_approx, int)
        and not isinstance(raw_approx, bool)
        and raw_approx >= 0
        else None
    )
    return items, continuation_token, approx_count


def _next_page_payload(token: str, current: dict[str, Any]) -> dict[str, Any]:
    """Build a continuation payload for the next page."""
    return {"continuationToken": token, "pageSize": current.get("pageSize", 50)}


def _print_search_summary(
    count: int,
    has_more_pages: bool = False,
    approx_count: int | None = None,
) -> None:
    """Print the search result summary line."""
    label = "result" if count == 1 else "results"
    if has_more_pages:
        if approx_count is not None and approx_count > count:
            count_msg = f"Showing {count} out of ~{approx_count} results"
        else:
            count_msg = f"Showing {count} {label} (more available)"
    else:
        count_msg = f"{count} {label} found"
    utils_ui.print_grey("")
    utils_ui.print_grey(count_msg)
    utils_ui.print_grey("")


def _display_empty_results(args: Namespace) -> None:
    """Emit an empty result array for JSON and keep the text status on stderr."""
    utils_ui.print_grey("No results found.")
    utils_ui.print_output_format(args, data=[])


def _display_page(
    args: Namespace,
    display_items: list[Any],
    use_key_values: bool,
    has_more_pages: bool,
    total_count: int,
    approx_count: int | None = None,
) -> int:
    """Display a page of results, returning the updated total count."""
    if display_items:
        total_count += len(display_items)
        if all(isinstance(item, dict) for item in display_items):
            _print_search_summary(total_count, has_more_pages, approx_count)
        _display_items(args, display_items, use_key_values)
    return total_count


def _find_interactive(args: Namespace, payload: dict[str, Any]) -> None:
    """Fetch and display results page by page, prompting between pages."""
    total_count = 0
    showed_row_summary = False
    items, continuation_token, approx_count = _fetch_results(args, payload)
    display_items, use_key_values = _prepare_display_items(args, items)
    if display_items and all(isinstance(item, dict) for item in display_items):
        showed_row_summary = True
    total_count = _display_page(
        args,
        display_items,
        use_key_values,
        continuation_token is not None,
        total_count,
        approx_count,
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
        items, continuation_token, page_approx = _fetch_results(args, payload)
        if approx_count is None and page_approx is not None:
            approx_count = page_approx
        display_items, use_key_values = _prepare_display_items(args, items)
        if display_items and all(isinstance(item, dict) for item in display_items):
            showed_row_summary = True
        total_count = _display_page(
            args,
            display_items,
            use_key_values,
            continuation_token is not None,
            total_count,
            approx_count,
        )

    if total_count == 0:
        _display_empty_results(args)
    elif continuation_token is None and not display_items and showed_row_summary:
        _print_search_summary(total_count, has_more_pages=False)


def _find_commandline(args: Namespace, payload: dict[str, Any]) -> None:
    """Fetch all results across pages and display."""
    all_items: list[dict] = []
    items, continuation_token, _ = _fetch_results(args, payload)
    all_items.extend(items)

    while continuation_token is not None:
        payload = _next_page_payload(continuation_token, payload)
        items, continuation_token, _ = _fetch_results(args, payload)
        all_items.extend(items)

    display_items, use_key_values = _prepare_display_items(args, all_items)
    if not display_items:
        _display_empty_results(args)
        return
    _display_page(args, display_items, use_key_values, False, 0)


def _build_search_payload(args: Namespace, is_interactive: bool) -> dict[str, Any]:
    """Build the search request payload from command arguments."""
    search_text = getattr(args, "search_text", None)
    clauses = _build_filter_clauses(args)

    has_query = isinstance(search_text, str) and bool(search_text.strip())
    if not has_query and not clauses:
        raise FabricCLIError(
            ErrorMessages.Find.missing_query_or_filter(),
            fab_constant.ERROR_INVALID_INPUT,
        )

    request: dict[str, Any] = {}
    if has_query:
        request["search"] = search_text
    request["pageSize"] = 30 if is_interactive else 1000

    if clauses:
        request["filter"] = " and ".join(clauses)
    if getattr(args, "highlight", False):
        request["highlight"] = True

    return request


def _quote_filter_value(value: str) -> str:
    """Quote a filter value as an OData string literal."""
    return "'" + value.replace("'", "''") + "'"


def _split_filter_group(group: str) -> Iterator[tuple[str, str, str]]:
    """Split a comma-separated filter group without splitting inside [...] lists."""
    trimmed = group.strip()
    if not trimmed or trimmed.startswith(",") or trimmed.endswith(","):
        raise FabricCLIError(
            ErrorMessages.Common.invalid_parameter_format(trimmed),
            fab_constant.ERROR_INVALID_INPUT,
        )

    cursor = 0
    length = len(trimmed)
    while cursor < length:
        while cursor < length and trimmed[cursor].isspace():
            cursor += 1
        match = _KEY_OP_PATTERN.match(trimmed, cursor)
        if not match:
            raise FabricCLIError(
                ErrorMessages.Common.invalid_parameter_format(trimmed),
                fab_constant.ERROR_INVALID_INPUT,
            )
        key, op = match.groups()
        value_start = match.end()
        bracket_depth = 0
        split_at: int | None = None
        for idx in range(value_start, length):
            ch = trimmed[idx]
            if ch == "[":
                bracket_depth += 1
            elif ch == "]":
                if bracket_depth > 0:
                    bracket_depth -= 1
            elif ch == "," and bracket_depth == 0:
                after_ws = idx + 1
                while after_ws < length and trimmed[after_ws].isspace():
                    after_ws += 1
                if _KEY_OP_PATTERN.match(trimmed, after_ws):
                    split_at = idx
                    break
        end = split_at if split_at is not None else length
        value = trimmed[value_start:end].strip()
        if value.endswith(","):
            raise FabricCLIError(
                ErrorMessages.Common.invalid_parameter_format(trimmed),
                fab_constant.ERROR_INVALID_INPUT,
            )
        yield key, op, value
        cursor = end + 1 if split_at is not None else end


def _iter_filters(args: Namespace) -> Iterator[tuple[str, str, list[str]]]:
    """Yield filter keys, operators and values with the original value casing."""
    params = getattr(args, "params", None)
    groups = [params] if isinstance(params, str) else params or []

    for group in groups:
        for key, op, value in _split_filter_group(group):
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
    counts: dict[str, int] = {key: 0 for key in _FILTER_LIMITS}
    for clean_key, operator, values in _iter_filters(args):
        comparisons = []
        for raw in values:
            value = raw
            prop = FILTER_PROPERTIES[clean_key]
            if clean_key == "workspace":
                if _GUID_PATTERN.fullmatch(value):
                    prop = "Hierarchy/Workspace/Id"
                    counts["workspace_id"] += 1
                else:
                    counts["workspace_name"] += 1
            elif clean_key == "endorsement":
                canonical = _CANONICAL_ENDORSEMENTS.get(value.lower())
                if canonical is None:
                    raise FabricCLIError(
                        ErrorMessages.Find.invalid_endorsement(value),
                        fab_constant.ERROR_INVALID_INPUT,
                    )
                value = canonical
                counts["endorsement"] += 1
            elif clean_key == "label":
                if not _GUID_PATTERN.fullmatch(value):
                    raise FabricCLIError(
                        ErrorMessages.Find.invalid_label_guid(value),
                        fab_constant.ERROR_INVALID_INPUT,
                    )
                counts["label"] += 1
            else:
                counts[clean_key] += 1
            comparisons.append(f"{prop} {operator} {_quote_filter_value(value)}")
        joiner = " or " if operator == "eq" else " and "
        clause = joiner.join(comparisons)
        filters.append(f"({clause})" if len(comparisons) > 1 else clause)

    for bucket, limit in _FILTER_LIMITS.items():
        if counts[bucket] > limit:
            label_key = "workspace" if bucket.startswith("workspace_") else bucket
            raise FabricCLIError(
                ErrorMessages.Find.too_many_filter_values(label_key, limit),
                fab_constant.ERROR_INVALID_INPUT,
            )

    return filters


def _matching_closing_bracket(value: str) -> int | None:
    """Return the index of the ']' that closes value[0] == '[', or None if unclosed."""
    depth = 0
    for idx, ch in enumerate(value):
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
            if depth == 0:
                return idx
    return None


def _has_balanced_brackets(text: str) -> bool:
    """Return True when '[' and ']' in text are balanced without underflow."""
    depth = 0
    for ch in text:
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
            if depth < 0:
                return False
    return depth == 0


def _split_list_elements(inner: str) -> list[str]:
    """Split a bracketed list body on top-level commas."""
    parts: list[str] = []
    start = 0
    depth = 0
    for idx, ch in enumerate(inner):
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth = max(0, depth - 1)
        elif ch == "," and depth == 0:
            parts.append(inner[start:idx].strip())
            start = idx + 1
    parts.append(inner[start:].strip())
    return parts


def _split_param_values(key: str, value: str) -> list[str]:
    """Split a bracketed list ([a,b]) or a single value into a list of values."""
    value = (value or "").strip()
    if not value:
        raise FabricCLIError(
            ErrorMessages.Find.empty_filter_value(key),
            fab_constant.ERROR_INVALID_INPUT,
        )
    if value.startswith("["):
        close_idx = _matching_closing_bracket(value)
        if close_idx is None:
            raise FabricCLIError(
                ErrorMessages.Common.invalid_parameter_format(f"{key}={value}"),
                fab_constant.ERROR_INVALID_INPUT,
            )
        inner = value[1:close_idx]
        if close_idx == len(value) - 1:
            if not inner.strip():
                raise FabricCLIError(
                    ErrorMessages.Find.empty_filter_value(key),
                    fab_constant.ERROR_INVALID_INPUT,
                )
            parts = _split_list_elements(inner)
            if any(not part for part in parts):
                raise FabricCLIError(
                    ErrorMessages.Find.empty_list_element(key),
                    fab_constant.ERROR_INVALID_INPUT,
                )
            if key != "workspace" and any(
                char in part for part in parts for char in "[]"
            ):
                raise FabricCLIError(
                    ErrorMessages.Common.invalid_parameter_format(f"{key}={value}"),
                    fab_constant.ERROR_INVALID_INPUT,
                )
            return parts

        trailing = value[close_idx + 1 :]
        if (
            key != "workspace"
            or not inner.strip()
            or "," in inner
            or trailing.lstrip().startswith(",")
            or not _has_balanced_brackets(trailing)
        ):
            raise FabricCLIError(
                ErrorMessages.Common.invalid_parameter_format(f"{key}={value}"),
                fab_constant.ERROR_INVALID_INPUT,
            )
        return [value]

    if key != "workspace" and any(char in value for char in "[],"):
        raise FabricCLIError(
            ErrorMessages.Common.invalid_parameter_format(f"{key}={value}"),
            fab_constant.ERROR_INVALID_INPUT,
        )
    return [value]


def _type_error_message(args: Namespace, message: str) -> str:
    """Suggest a correction only for the type the service rejected."""
    for key, _, values in _iter_filters(args):
        if key not in ("type", "parent_item_type"):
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
        if not isinstance(data, dict):
            raise FabricCLIError(
                ErrorMessages.Common.invalid_json_format(),
                fab_constant.ERROR_INVALID_JSON,
            )
        return data

    fab_logger.log_debug(f"Catalog search error: {data}")
    if not isinstance(data, dict):
        raise FabricCLIError(
            ErrorMessages.Find.search_failed(response.text),
            fab_constant.ERROR_UNEXPECTED_ERROR,
        )
    raw_message = data.get("message")
    message = (
        raw_message if isinstance(raw_message, str) and raw_message else response.text
    )
    raw_error_code = data.get("errorCode")
    error_code = (
        raw_error_code
        if isinstance(raw_error_code, str) and raw_error_code
        else fab_constant.ERROR_UNEXPECTED_ERROR
    )
    if error_code == "TypeNotFound":
        message = _type_error_message(args, message)
    raise FabricCLIError(
        ErrorMessages.Find.search_failed(message),
        error_code,
    )


def _is_workspace_entry(item: dict) -> bool:
    """Return True when the catalog entry itself is a Workspace."""
    return (
        item.get("catalogEntryType") == "Workspace" or item.get("type") == "Workspace"
    )


def _get_workspace_field(item: dict, field: str) -> str | None:
    """Extract workspace field, supporting both flat and hierarchy formats."""
    if _is_workspace_entry(item):
        return None
    ws = (item.get("hierarchy") or {}).get("workspace") or {}
    if field == "name":
        return ws.get("displayName") or item.get("workspaceName") or None
    if field == "id":
        return ws.get("id") or item.get("workspaceId") or None
    return None


def _get_parent_item(item: dict) -> dict:
    """Return the parent item of an entry such as a table, or {}."""
    return (item.get("hierarchy") or {}).get("item") or {}


def _get_endorsement(item: dict) -> str | None:
    """Return the endorsement status, such as Promoted or Certified."""
    if _is_workspace_entry(item):
        return None
    return (item.get("endorsement") or {}).get("status") or None


def _get_sensitivity_label(item: dict) -> str | None:
    """Return the sensitivity label name (Parent > Child for sublabels), falling back to ID."""
    if _is_workspace_entry(item):
        return None
    label = item.get("sensitivityLabel") or {}
    parent_name = (label.get("parent") or {}).get("displayName") or None
    display = label.get("displayName") or None
    if parent_name and display:
        return f"{parent_name} > {display}"
    return display or label.get("id") or None


def _get_sensitivity_label_id(item: dict) -> str | None:
    """Return the sensitivity label GUID for non-workspace entries."""
    if _is_workspace_entry(item):
        return None
    label = item.get("sensitivityLabel") or {}
    return label.get("id") or None


def _get_workspace_app(item: dict) -> str | None:
    """Return the workspace app that publishes the item, if any."""
    app = (item.get("hierarchy") or {}).get("workspaceApp") or {}
    return app.get("displayName") or app.get("id") or None


def _get_workspace_app_id(item: dict) -> str | None:
    """Return the workspace app GUID that publishes the item, if any."""
    app = (item.get("hierarchy") or {}).get("workspaceApp") or {}
    return app.get("id") or None


def _get_score(item: dict) -> float | None:
    """Return the finite Catalog @search.score when present."""
    raw = item.get("@search.score")
    if (
        isinstance(raw, (int, float))
        and not isinstance(raw, bool)
        and math.isfinite(raw)
    ):
        return float(raw)
    return None


def _get_highlights(item: dict) -> dict[str, list[str]] | None:
    """Return non-empty @search.highlights mapping field names to text snippets."""
    raw = item.get("@search.highlights")
    if not isinstance(raw, dict):
        return None
    cleaned: dict[str, list[str]] = {}
    for field, snippets in raw.items():
        if isinstance(field, str) and isinstance(snippets, list):
            texts = [s for s in snippets if isinstance(s, str) and s]
            if texts:
                cleaned[field] = texts
    return cleaned or None


def _format_highlights_text(highlights: dict[str, list[str]] | None) -> str:
    """Format highlights as a compact readable string for text output."""
    if not highlights:
        return ""
    return "; ".join(
        f"{field}: {', '.join(snippets)}" for field, snippets in highlights.items()
    )


def _is_optional_dict(value: Any) -> bool:
    """Return True when value is None or a dict."""
    return value is None or isinstance(value, dict)


def _validate_entry_shapes(items: list[Any]) -> None:
    """Validate that each catalog entry and its optional nested objects are dicts."""
    for item in items:
        if not isinstance(item, dict):
            raise FabricCLIError(
                ErrorMessages.Common.invalid_entries_format(),
                fab_constant.ERROR_INVALID_ENTRIES_FORMAT,
            )
        hierarchy = item.get("hierarchy")
        endorsement = item.get("endorsement")
        sensitivity_label = item.get("sensitivityLabel")
        if (
            not _is_optional_dict(hierarchy)
            or not _is_optional_dict(endorsement)
            or not _is_optional_dict(sensitivity_label)
        ):
            raise FabricCLIError(
                ErrorMessages.Common.invalid_entries_format(),
                fab_constant.ERROR_INVALID_ENTRIES_FORMAT,
            )
        if isinstance(hierarchy, dict) and any(
            not _is_optional_dict(hierarchy.get(field))
            for field in ("workspace", "item", "object", "workspaceApp")
        ):
            raise FabricCLIError(
                ErrorMessages.Common.invalid_entries_format(),
                fab_constant.ERROR_INVALID_ENTRIES_FORMAT,
            )
        if isinstance(sensitivity_label, dict) and not _is_optional_dict(
            sensitivity_label.get("parent")
        ):
            raise FabricCLIError(
                ErrorMessages.Common.invalid_entries_format(),
                fab_constant.ERROR_INVALID_ENTRIES_FORMAT,
            )


def _prepare_display_items(args: Namespace, items: list[Any]) -> tuple[list[Any], bool]:
    """Return search results and whether to render them as key-value blocks."""
    _validate_entry_shapes(items)
    show_details = getattr(args, "long", False)
    has_descriptions = any(item.get("description") for item in items)
    has_workspace = any(_get_workspace_field(item, "name") for item in items)
    has_workspace_id = any(_get_workspace_field(item, "id") for item in items)
    optional_columns = {
        "endorsement": _get_endorsement,
        "sensitivity_label": _get_sensitivity_label,
        "sensitivity_label_id": _get_sensitivity_label_id,
        "workspace_app": _get_workspace_app,
        "workspace_app_id": _get_workspace_app_id,
        "score": _get_score,
    }
    present_columns = {
        name: getter
        for name, getter in optional_columns.items()
        if show_details and any(getter(item) is not None for item in items)
    }
    has_parent_items = any(
        any(_get_parent_item(item).get(k) for k in ("type", "displayName", "id"))
        for item in items
    )
    has_parent_item_names = any(
        _get_parent_item(item).get("displayName") for item in items
    )
    has_highlights = any(_get_highlights(item) for item in items)

    display_items = []
    for item in items:
        # Preserve each mode's original field order before appending new fields.
        entry: dict[str, Any] = {"name": item.get("displayName") or item.get("name")}
        if show_details:
            entry["id"] = item.get("id")
        entry["type"] = item.get("type")
        if has_workspace:
            entry["workspace"] = _get_workspace_field(item, "name")
        if show_details and has_workspace_id:
            entry["workspace_id"] = _get_workspace_field(item, "id")
        if has_descriptions:
            entry["description"] = item.get("description") or ""
        if not show_details:
            entry["id"] = item.get("id")
            if has_workspace_id:
                entry["workspace_id"] = _get_workspace_field(item, "id")
        if has_parent_items:
            parent_item = _get_parent_item(item)
            entry["parent_item_type"] = parent_item.get("type") or None
            if has_parent_item_names:
                entry["parent_item_name"] = parent_item.get("displayName") or None
            entry["parent_item_id"] = parent_item.get("id") or None
        parent_object = (item.get("hierarchy") or {}).get("object") or {}
        if show_details and any(
            parent_object.get(k) for k in ("type", "displayName", "id")
        ):
            entry["parent_object_type"] = parent_object.get("type") or None
            entry["parent_object_name"] = parent_object.get("displayName") or None
            entry["parent_object_id"] = parent_object.get("id") or None
        for name, getter in present_columns.items():
            entry[name] = getter(item)
        if highlights := _get_highlights(item):
            entry["highlights"] = highlights
        display_items.append(entry)

    if getattr(args, "query", None):
        query_result = utils_jmespath.evaluate(display_items, args.query)
        if query_result is None:
            return [], False
        if not isinstance(query_result, list):
            query_result = [query_result]
        # Filters retain whole source rows. Projections own their field names
        # and may return scalars or mixed lists, so leave their layout to the
        # normal renderer.
        source_ids = {id(row) for row in display_items}
        if not query_result or not all(id(item) in source_ids for item in query_result):
            return query_result, False
        display_items = query_result

        # Recompute set-scoped optional columns on retained rows so row-preserving
        # filters do not leak empty compact columns or null/"" JSON fields.
        absent_keys: set[str] = set()
        if has_workspace and not any(
            row.get("workspace") is not None for row in display_items
        ):
            has_workspace = False
            absent_keys.add("workspace")
        if has_workspace_id and not any(
            row.get("workspace_id") is not None for row in display_items
        ):
            has_workspace_id = False
            absent_keys.add("workspace_id")
        if has_descriptions and not any(
            row.get("description") for row in display_items
        ):
            has_descriptions = False
            absent_keys.add("description")
        if has_parent_items and not any(
            row.get(k) is not None
            for row in display_items
            for k in ("parent_item_type", "parent_item_name", "parent_item_id")
        ):
            has_parent_items = False
            absent_keys.update(("parent_item_type", "parent_item_id"))
        if has_parent_item_names and not any(
            row.get("parent_item_name") is not None for row in display_items
        ):
            has_parent_item_names = False
            absent_keys.add("parent_item_name")
        if has_highlights and not any(row.get("highlights") for row in display_items):
            has_highlights = False
        for name in present_columns:
            if not any(row.get(name) is not None for row in display_items):
                absent_keys.add(name)
        if absent_keys:
            display_items = [
                {k: v for k, v in row.items() if k not in absent_keys}
                for row in display_items
            ]

    output_format = getattr(args, "output_format", None) or fab_state_config.get_config(
        fab_constant.FAB_OUTPUT_FORMAT
    )
    if output_format == "json":
        return display_items, False
    if show_details:
        rendered_details = []
        for row in display_items:
            clean_row: dict[str, Any] = {}
            for k, v in row.items():
                if v is None or v == "":
                    continue
                clean_row[k] = (
                    _format_highlights_text(v)
                    if k == "highlights" and isinstance(v, dict)
                    else v
                )
            rendered_details.append(clean_row)
        return rendered_details, True

    columns = ["name", "type"]
    if has_workspace:
        columns.append("workspace")
    if has_descriptions:
        columns.append("description")
    if has_parent_items:
        columns.append("parent_item_type")
    if has_parent_item_names:
        columns.append("parent_item_name")
    if has_highlights:
        columns.append("highlights")
    return [
        {
            key: (
                _format_highlights_text(row.get(key))
                if key == "highlights"
                else (row.get(key) or "")
            )
            for key in columns
        }
        for row in display_items
    ], False


def _display_items(
    args: Namespace,
    display_items: list[Any],
    use_key_values: bool,
) -> None:
    """Show a compact table or one detailed block per result."""
    all_dicts = all(isinstance(item, dict) for item in display_items)
    utils_ui.print_output_format(
        args,
        data=display_items,
        show_headers=(not use_key_values and all_dicts),
        show_key_value_list=use_key_values,
        truncate_columns=(
            None
            if (getattr(args, "long", False) or not all_dicts)
            else ["highlights", "description", "workspace", "parent_item_name", "name"]
        ),
    )
    utils_ui.print_grey("")
