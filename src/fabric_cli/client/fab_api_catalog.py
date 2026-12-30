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
            - search: Optional text to match against catalog metadata (omitted for filter-only queries)
            - pageSize: Number of results per page
            - continuationToken: Token for pagination, without search, filter, or highlight
            - filter: OData filter string, e.g., "Type eq 'Report' or Type eq 'Lakehouse'"
            - highlight: Optional boolean requesting @search.highlights snippets (initial request only)

    Returns:
        ApiResponse with search results containing:
            - value: List of catalog entries (including optional @search.score and @search.highlights)
            - @search.approxCount: Approximate total match count (before extra permission checks)
            - continuationToken: Token for next page (if more results exist)
    """
    args.uri = "catalog/search"
    args.method = "post"
    # raw_response=True so we handle pagination ourselves in fab_find
    args.raw_response = True
    return fabric_api.do_request(args, json=payload)
