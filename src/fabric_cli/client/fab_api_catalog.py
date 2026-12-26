# Copyright (c) Microsoft Corporation.
# Licensed under the MIT License.

"""Catalog API client for searching OneLake catalog entries across workspaces.

API Reference: POST https://api.fabric.microsoft.com/v1/catalog/search
Required Scope: Catalog.Read.All
"""

from argparse import Namespace

from fabric_cli.client import fab_api_client as fabric_api
from fabric_cli.client.fab_api_types import ApiResponse


def search(args: Namespace, payload: dict) -> ApiResponse:
    """Search the OneLake catalog for entries, including objects inside items.

    https://learn.microsoft.com/en-us/rest/api/fabric/core/catalog/search

    Args:
        args: Namespace with request configuration
        payload: Dict with search request body:
            - search: Text to match against catalog metadata
            - pageSize: Number of results per page
            - continuationToken: Token for pagination, without search or filter
            - filter: OData filter string, e.g., "Type eq 'Report' or Type eq 'Lakehouse'"

    Returns:
        ApiResponse with search results containing:
            - value: List of catalog entries
            - continuationToken: Token for next page (if more results exist)
    """
    args.uri = "catalog/search"
    args.method = "post"
    # raw_response=True so we handle pagination ourselves in fab_find
    args.raw_response = True
    return fabric_api.do_request(args, json=payload)
