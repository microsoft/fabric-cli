# Copyright (c) Microsoft Corporation.
# Licensed under the MIT License.

from argparse import Namespace
from unittest.mock import patch

import pytest

from fabric_cli.commands.fs.cp import fab_fs_cp_folder as cp_folder
from fabric_cli.commands.fs.cp import fab_fs_cp_item as cp_item
from fabric_cli.commands.fs.cp import fab_fs_cp_workspace as cp_workspace
from fabric_cli.commands.fs.mv import fab_fs_mv_workspace as mv_workspace
from fabric_cli.core import fab_constant
from fabric_cli.core.fab_exceptions import FabricCLIError
from fabric_cli.core.hiearchy.fab_hiearchy import Folder, Item, Tenant, Workspace
from fabric_cli.utils import fab_cmd_fs_utils as fs_utils
from fabric_cli.utils import fab_ui


@pytest.fixture
def copy_workspaces() -> tuple[Workspace, Workspace]:
    tenant = Tenant("tenant", "tenant-id")
    return (
        Workspace("source", "source-id", tenant, "Workspace"),
        Workspace("target", "target-id", tenant, "Workspace"),
    )


@pytest.mark.parametrize("move", [False, True])
def test_workspace_copy_move_skip_monitoring(
    copy_workspaces: tuple[Workspace, Workspace], move: bool
) -> None:
    source, target = copy_workspaces
    monitoring = Item("monitor", "monitor-id", source, "Monitoring")
    notebook = Item("notebook", "notebook-id", source, "Notebook")
    args = Namespace(force=True, recursive=False)

    with (
        patch.object(fs_utils, "get_ws_elements", return_value=[monitoring, notebook]),
        patch.object(
            fab_ui, "prompt_select_items", side_effect=lambda title, choices: choices
        ) as select,
        patch.object(cp_item, "copy_items", return_value=1) as copy,
        patch.object(fab_ui, "print_output_format"),
    ):
        if move:
            mv_workspace.move_workspace_elements(source, target, args)
        else:
            cp_workspace.copy_workspace_elements(source, target, args)

    select.assert_called_once_with("Select items:", [notebook.name])
    copy.assert_called_once_with([notebook], target, args, move)


def test_workspace_with_only_monitoring_reports_unsupported_copy(
    copy_workspaces: tuple[Workspace, Workspace],
) -> None:
    source, _ = copy_workspaces
    monitoring = Item("monitor", "monitor-id", source, "Monitoring")

    with (
        patch.object(fs_utils, "get_ws_elements", return_value=[monitoring]),
        patch.object(fab_ui, "prompt_select_items") as select,
        pytest.raises(FabricCLIError) as error,
    ):
        fs_utils.select_workspace_items(source)

    assert error.value.status_code == fab_constant.ERROR_NOT_SUPPORTED
    assert "copying" in error.value.message
    select.assert_not_called()


@pytest.mark.parametrize("move", [False, True])
def test_nested_folder_copy_move_skip_monitoring(
    copy_workspaces: tuple[Workspace, Workspace], move: bool
) -> None:
    source, target = copy_workspaces
    root = Folder("root", "root-id", source)
    nested = Folder("nested", "nested-id", root)
    destination = Folder("root", "target-root-id", target)
    nested_destination = Folder("nested", "target-nested-id", destination)
    monitoring = Item("monitor", "monitor-id", nested, "Monitoring")
    notebook = Item("notebook", "notebook-id", nested, "Notebook")
    args = Namespace(force=True, recursive=True)

    def elements(parent: Workspace | Folder) -> list[Item | Folder]:
        return [nested] if parent is root else [monitoring, notebook]

    with (
        patch.object(fs_utils, "get_ws_elements", side_effect=elements),
        patch.object(
            cp_folder.handle_context,
            "get_command_context",
            return_value=nested_destination,
        ),
        patch.object(cp_item, "copy_items", return_value=1) as copy,
        patch.object(cp_folder.folders_api, "delete_folder") as delete,
    ):
        result = cp_folder._copy_nested_folders(
            root, destination, args, delete_after_copy=move
        )

    assert result == (1, 1)
    copy.assert_called_once_with([notebook], nested_destination, args, move)
    delete.assert_not_called()
