# Copyright (c) Microsoft Corporation.
# Licensed under the MIT License.

from argparse import Namespace
from typing import Optional

from fabric_cli.client import fab_api_utils as api_utils


def enable_data_collection(
    args: Namespace,
    bypass_confirmation: Optional[bool] = False,
    verbose: bool = True,
) -> bool:
    """Enable collection using the Monitoring item's existing definition."""
    _prepare_args(args, "enableDataCollection")
    return api_utils.start_resource(args, bypass_confirmation, verbose)


def disable_data_collection(
    args: Namespace,
    bypass_confirmation: Optional[bool] = False,
    verbose: bool = True,
) -> bool:
    """Disable collection without changing the Monitoring item's definition."""
    _prepare_args(args, "disableDataCollection")
    return api_utils.stop_resource(args, bypass_confirmation, verbose)


def _prepare_args(args: Namespace, endpoint: str) -> None:
    args.uri = f"workspaces/{args.ws_id}/monitoringItems/{args.id}/{endpoint}"
    args.method = "post"
