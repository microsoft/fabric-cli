# Copyright (c) Microsoft Corporation.
# Licensed under the MIT License.

"""Parser for the find command."""

from argparse import Namespace, _SubParsersAction

from fabric_cli.core.completers.fab_find_completers import complete_find_params
from fabric_cli.utils import fab_ui as utils_ui
from fabric_cli.utils.fab_lazy_load import lazy_command

COMMAND_FIND_DESCRIPTION = "Search the OneLake catalog for workspaces, workspace apps, items, and objects such as tables."

commands = {
    "Description": {
        "find": "Search by name or description, including table columns.",
    },
}


def register_parser(subparsers: _SubParsersAction) -> None:
    """Register the find command parser."""
    examples = [
        "# search for items by name or description",
        "$ find 'sales report'\n",
        "# search for lakehouses only",
        "$ find 'data' -P type=Lakehouse\n",
        "# find lakehouse tables by table or column name",
        "$ find 'customer_id' -P type=Table,parent_item_type=Lakehouse\n",
        "# search within a workspace by ID",
        "$ find 'sales' -P workspace=7f2c8a91-3b4d-4e5f-a6b7-c8d9e0f1a2b3\n",
        "# find a workspace and its ID",
        "$ find '\"Finance\"' -P type=Workspace -l\n",
        "# search for multiple item types (bracket syntax)",
        "$ find 'dashboard' -P 'type=[Report,SemanticModel]'\n",
        "# exclude a type",
        "$ find 'data' -P type!=Dashboard\n",
        "# exclude multiple types",
        "$ find 'data' -P 'type!=[Dashboard,Datamart]'\n",
        "# find certified or promoted items",
        "$ find 'sales' -P 'endorsement=[Certified,Promoted]'\n",
        "# find workspace apps with a specific sensitivity label",
        "$ find 'sales' -P type=WorkspaceApp,label=44444444-4444-4444-4444-444444444444 -l\n",
        "# combine filters with repeated -P flags",
        "$ find 'finance' -P 'type=[Warehouse,Lakehouse]' -P workspace=7f2c8a91-3b4d-4e5f-a6b7-c8d9e0f1a2b3 -l\n",
        "# filter-only search without search text",
        "$ find -P type=Workspace\n",
        "# include matched text snippets (@search.highlights)",
        "$ find 'revenue' --highlight\n",
        "# filter results client-side with JMESPath",
        "$ find 'sales' -q \"[?type=='Report']\"\n",
        "# count matches (per page in the interactive shell)",
        "$ find 'sales' -q \"length(@)\"\n",
        "# get the workspace and parent item IDs for each table",
        "$ find 'sales' -P type=Table -q \"[].{name: name, parent_item_id: parent_item_id, workspace_id: workspace_id}\"",
    ]

    parser = subparsers.add_parser(
        "find",
        help=COMMAND_FIND_DESCRIPTION,
        fab_examples=examples,
        fab_learnmore=["_"],
    )

    parser.add_argument(
        "search_text",
        metavar="query",
        nargs="?",
        default=None,
        help="Optional search text (required unless -P is supplied). Search names and descriptions. Items and workspace apps also match workspace names. Tables also match paths and column names and descriptions.",
    )
    params_arg = parser.add_argument(
        "-P",
        "--params",
        metavar="",
        action="append",
        nargs="?",
        const="",
        help="Server-side filters: type, parent_item_type (parent item type), workspace (workspace ID), endorsement, label (sensitivity label ID). Repeat -P or separate filters with commas. All filters must match. Use = to include or != to exclude, e.g. 'type!=[Report,Notebook]'.",
    )
    params_arg.completer = complete_find_params
    parser.add_argument(
        "--highlight",
        action="store_true",
        help="Include matched text snippets (@search.highlights) in results.",
    )
    parser.add_argument(
        "-l",
        "--long",
        action="store_true",
        help="Show one key-value block per result with full names, IDs, descriptions, and available metadata, including the parent item and immediate parent object.",
    )
    parser.add_argument(
        "-q",
        "--query",
        nargs="+",
        help="Apply a JMESPath query to the returned results. You can select IDs without -l. Explicit projections control the output layout even with -l.",
    )

    parser.usage = (
        "find [query] [-P <filters>]... [--highlight] [-l] [-q <jmespath>] "
        "[--output_format] [--json]"
    )
    parser.set_defaults(
        func=lazy_command("fabric_cli.commands.find.fab_find", "find_command")
    )


def show_help(args: Namespace) -> None:
    """Display help for the find command."""
    utils_ui.display_help(commands, custom_header=COMMAND_FIND_DESCRIPTION)
