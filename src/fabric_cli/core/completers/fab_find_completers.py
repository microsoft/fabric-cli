# Copyright (c) Microsoft Corporation.
# Licensed under the MIT License.

"""Offline suggestions for find. Only Catalog Search validates type names."""

import re
from difflib import get_close_matches
from typing import Any

from fabric_cli.commands.find import FILTER_PROPERTIES
from fabric_cli.core.fab_types import ItemType

# Differences between the CLI's item enum and the Catalog Search ItemType docs:
# https://learn.microsoft.com/en-us/rest/api/fabric/core/catalog/search#itemtype
_CATALOG_ITEMS = {item.value for item in ItemType} - {
    "AISkill",
    "Exploration",
    "Healthcaredatasolution",
    "MetricSet",
    "RetailDataManager",
    "SustainabilityDataSolution",
} | {
    "AzureDatabricksStorage",
    "CustomStreamConnector",
    "ManagedIdentity",
    "MirroredAzureDatabricksCatalog",
    "MirroredCatalog",
    "MirroredOneLake",
    "Monitoring",
    "Playbook",
    "PolicySet",
    "PostgreSQLDatabase",
    "Share",
    "ShareSubscription",
    "SnowflakeDatabase",
}


_ENTRY_TYPES = _CATALOG_ITEMS | {"Table", "Workspace", "WorkspaceApp"}


def _type_names(key: str) -> set[str]:
    return _ENTRY_TYPES if key == "type" else _CATALOG_ITEMS


def complete_find_params(prefix: str, **kwargs: Any) -> list[str]:
    """Complete the current filter key or type without replacing prior filters."""
    match = re.search(
        r"(?:^|,)\s*(parent_item_type|type)!?=(\[(?:\s*\w+\s*,)*\s*)?(\w*)$",
        prefix,
        re.IGNORECASE,
    )
    if match:
        key, bracket, partial = match.groups()
        choices = _type_names(key.lower())
        suffix = "]" if bracket else ""
    else:
        partial = prefix.rsplit(",", 1)[-1].lstrip()
        if prefix.rfind("[") > prefix.rfind("]") or "=" in partial:
            return []
        choices = set(FILTER_PROPERTIES)
        suffix = "="

    # argcomplete requires suggestions to start with the exact prefix typed.
    return sorted(
        prefix + name[len(partial) :] + suffix
        for name in choices
        if name.lower().startswith(partial.lower())
    )


def suggest_type(value: str, key: str) -> str | None:
    """Return a close spelling match only after a TypeNotFound response."""
    names = {name.lower(): name for name in _type_names(key)}
    value = value.lower()
    if value in names or not value:
        return None
    prefixes = [name for key, name in names.items() if key.startswith(value)]
    if len(prefixes) == 1:
        return prefixes[0]
    matches = get_close_matches(value, names, n=1, cutoff=0.7)
    return names[matches[0]] if matches else None
