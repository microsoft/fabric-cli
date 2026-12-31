# Copyright (c) Microsoft Corporation.
# Licensed under the MIT License.

import argparse
import os
import tempfile
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from fabric_cli.commands.fs.cp import fab_fs_cp_onelake
from fabric_cli.core import fab_constant
from fabric_cli.core.fab_exceptions import FabricCLIError
from fabric_cli.core.fab_types import OneLakeItemType
from fabric_cli.core.hiearchy.fab_hiearchy import LocalPath
from fabric_cli.utils.fab_storage import (
    do_output,
    get_export_path,
    get_import_path,
    resolve_contained_path,
    write_to_storage,
)


def test_write_to_storage_local_success(mock_fab_set_state_config):
    # Setup
    mock_fab_set_state_config(fab_constant.FAB_OUTPUT_FORMAT, "text")

    """Test basic local file storage operations"""
    export_path = {"type": "local", "path": "item_folder/test"}
    data = {"test": "test"}
    args = argparse.Namespace(command="test-storage")
    write_to_storage(args, export_path, data, export=False)
    assert os.path.exists("item_folder/test.json")
    os.remove("item_folder/test.json")

    export_path = {"type": "local", "path": "item_folder/test.json"}
    data = {"test": "test"}
    write_to_storage(args, export_path, data, export=True)
    assert os.path.exists("item_folder/test.json")
    os.remove("item_folder/test.json")

    export_path = {"type": "local", "path": "item_folder/test.txt"}
    data = "test"
    write_to_storage(args, export_path, data, export=False)
    assert os.path.exists("item_folder/test.txt")
    os.remove("item_folder/test.txt")

    data = 22
    write_to_storage(args, export_path, data, export=False)
    assert os.path.exists("item_folder/test.txt")
    os.remove("item_folder/test.txt")


def test_write_to_storage_local_with_nested_path(mock_fab_set_state_config):
    """Test writing to storage with nested directory paths"""
    # Setup
    mock_fab_set_state_config(fab_constant.FAB_OUTPUT_FORMAT, "text")

    export_path = {"type": "local", "path": "item_folder/nested/dir/test.json"}
    data = {"test": "nested"}
    args = argparse.Namespace(command="test-storage")
    write_to_storage(args, export_path, data, export=True)

    # Verify nested directories were created
    assert os.path.exists("item_folder/nested/dir/test.json")
    os.remove("item_folder/nested/dir/test.json")
    os.removedirs("item_folder/nested/dir")


def test_get_export_path_success():
    """Test get_export_path with valid local path"""
    # Create a test file
    test_file = "test_export.txt"
    Path(test_file).touch()

    # Test with local path
    result = get_export_path(test_file)
    assert result == {"type": "local", "path": test_file}

    # Clean up
    os.remove(test_file)


@patch('os.path.exists')
@patch('os.path.expanduser')
@patch('fabric_cli.utils.fab_storage.handle_context.get_command_context')
def test_get_export_path_with_home_dir_success(mock_get_command_context, mock_expanduser, mock_exists):
    """Test get_export_path with ~/path"""
    # Setup mocks
    mock_expanduser.return_value = "/home/user/test.txt"
    mock_exists.return_value = True
    # Mock the get_command_context to raise an exception
    mock_get_command_context.side_effect = Exception("Not a valid Fabric context")
    
    # Test with path containing ~/
    result = get_export_path("~/test.txt")
    
    # Verify
    mock_expanduser.assert_called_once_with("~/test.txt")
    assert result == {"type": "local", "path": "/home/user/test.txt"}

def test_get_export_path_failure():
    """Test get_export_path with non-existent path"""
    with pytest.raises(FabricCLIError) as exc:
        get_export_path("nonexistent.txt")
    assert "No such file or directory" in str(exc.value)


@patch('os.path.exists')
@patch('os.path.expanduser')
@patch('fabric_cli.utils.fab_storage.handle_context.get_command_context')
def test_get_import_path_with_home_dir_success(mock_get_command_context, mock_expanduser, mock_exists):
    """Test get_import_path with ~/path"""
    # Setup mocks
    mock_expanduser.return_value = "/home/user/test.txt"
    mock_exists.return_value = True
    # Mock the get_command_context to raise an exception
    mock_get_command_context.side_effect = Exception("Not a valid Fabric context")
    
    # Test with path containing ~/
    result = get_import_path("~/test.txt")
    
    # Verify
    mock_expanduser.assert_called_once_with("~/test.txt")
    assert result == {"type": "local", "path": "/home/user/test.txt"}

def test_get_import_path_success():
    """Test get_import_path with valid local path"""
    # Create a test file
    test_file = "test_import.txt"
    Path(test_file).touch()

    # Test with local path
    result = get_import_path(test_file)
    assert result == {"type": "local", "path": test_file}

    # Clean up
    os.remove(test_file)


def test_get_import_path_failure():
    """Test get_import_path with non-existent path"""
    with pytest.raises(FabricCLIError) as exc:
        get_import_path("nonexistent.txt")
    assert "No such file or directory" in str(exc.value)


LAKEHOUSE_ROOT = "ws.Workspace/lh.Lakehouse/Files/out"


@pytest.mark.parametrize(
    "relative_path, expected",
    [
        ("item.Notebook", f"{LAKEHOUSE_ROOT}/item.Notebook"),
        ("/nested/a.json", f"{LAKEHOUSE_ROOT}/nested/a.json"),
        ("nested/../a.json", f"{LAKEHOUSE_ROOT}/a.json"),
    ],
)
def test_resolve_contained_path_lakehouse_success(relative_path, expected):
    export_path = {"type": "lakehouse", "path": LAKEHOUSE_ROOT}

    assert resolve_contained_path(export_path, relative_path) == expected


@pytest.mark.parametrize(
    "relative_path",
    ["../../../Other.Lakehouse/Files/x", "../out2/x", "", "nested/../.."],
)
def test_resolve_contained_path_lakehouse_outside_root_failure(relative_path):
    export_path = {"type": "lakehouse", "path": LAKEHOUSE_ROOT}

    with pytest.raises(FabricCLIError) as error:
        resolve_contained_path(export_path, relative_path)

    assert error.value.status_code == fab_constant.ERROR_INVALID_PATH


def test_do_output_rejects_file_name_outside_output(tmp_path):
    output = tmp_path / "out"
    output.mkdir()
    args = argparse.Namespace(output=str(output))

    with patch(
        "fabric_cli.utils.fab_storage.get_export_path",
        return_value={"type": "local", "path": str(output)},
    ):
        with pytest.raises(FabricCLIError):
            do_output({"a": 1}, "../outside", args)

    assert not (tmp_path / "outside").exists()


def test_do_output_writes_under_named_folder(tmp_path, mock_fab_set_state_config):
    mock_fab_set_state_config(fab_constant.FAB_OUTPUT_FORMAT, "text")
    output = tmp_path / "out"
    output.mkdir()
    args = argparse.Namespace(output=str(output), command="get")

    with patch(
        "fabric_cli.utils.fab_storage.get_export_path",
        return_value={"type": "local", "path": str(output)},
    ):
        do_output({"a": 1}, "ws.Workspace", args)

    assert len(list((output / "ws.Workspace").glob("get_*.json"))) == 1


@pytest.mark.skipif(not hasattr(os, "symlink"), reason="symlinks unavailable")
def test_do_output_rejects_symlinked_output_file(tmp_path):
    output = tmp_path / "out"
    (output / "ws.Workspace").mkdir(parents=True)
    outside = tmp_path / "outside.json"
    fixed = "get_20260101_000000"
    os.symlink(outside, output / "ws.Workspace" / f"{fixed}.json")
    args = argparse.Namespace(output=str(output), command="get")

    with patch(
        "fabric_cli.utils.fab_storage.get_export_path",
        return_value={"type": "local", "path": str(output)},
    ), patch(
        "fabric_cli.utils.fab_storage._create_get_export_file_name",
        side_effect=lambda path: f"{path}/{fixed}",
    ):
        with pytest.raises(FabricCLIError):
            do_output({"a": 1}, "ws.Workspace", args)

    assert not outside.exists()


def test_do_output_lakehouse_path_uses_forward_slashes():
    args = argparse.Namespace(output="/ws.Workspace/lh.Lakehouse/Files/out")

    with patch(
        "fabric_cli.utils.fab_storage.get_export_path",
        return_value={"type": "lakehouse", "path": "ws.Workspace/lh.Lakehouse/Files"},
    ), patch("fabric_cli.utils.fab_storage.write_to_storage") as write:
        do_output({"a": 1}, "item", args)

    path = write.call_args.args[1]["path"]
    assert path.startswith("ws.Workspace/lh.Lakehouse/Files/item/get_")
    assert "\\" not in path


def test_copy_onelake_2_local_rejects_file_name_outside_destination(tmp_path):
    destination = tmp_path / "out"
    destination.mkdir()
    from_context = Mock(nested_type=OneLakeItemType.FILE)
    from_context.name = "../outside.txt"
    get_content = Mock()

    with patch.object(
        fab_fs_cp_onelake.cp_utils, "get_file_content_onelake", get_content
    ):
        with pytest.raises(FabricCLIError):
            fab_fs_cp_onelake.copy_onelake_2_local(
                from_context, LocalPath(str(destination)), argparse.Namespace()
            )

    get_content.assert_not_called()
    assert not (tmp_path / "outside.txt").exists()
