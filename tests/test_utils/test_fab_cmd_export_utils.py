# Copyright (c) Microsoft Corporation.
# Licensed under the MIT License.

import os
from argparse import Namespace
from pathlib import Path
from unittest.mock import Mock

import pytest

from fabric_cli.commands.fs.export import fab_fs_export_item
from fabric_cli.core import fab_constant
from fabric_cli.core.fab_exceptions import FabricCLIError
from fabric_cli.core.hiearchy.fab_hiearchy import Item, Tenant, Workspace
from fabric_cli.utils import fab_cmd_export_utils, fab_storage


def _export_item(
    item_name: str, output: Path, parts: list, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = Workspace("workspace", "ws-id", Tenant("tenant", "id"), "Workspace")
    item = Item(item_name, "item-id", workspace, "Environment")
    monkeypatch.setattr(
        fab_fs_export_item.item_api,
        "get_item_withdefinition",
        Mock(return_value={"definition": {"parts": parts}}),
    )
    monkeypatch.setattr(
        fab_storage,
        "get_export_path",
        Mock(return_value={"type": "local", "path": str(output)}),
    )
    fab_fs_export_item.export_single_item(
        item, Namespace(output=str(output), force=True), decode=False
    )


def test_export_single_item_rejects_item_name_outside_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    output = tmp_path / "out"
    output.mkdir()

    with pytest.raises(FabricCLIError) as error:
        _export_item(
            "../outside/item",
            output,
            [{"path": "a.yml", "payload": "test"}],
            monkeypatch,
        )

    assert error.value.status_code == fab_constant.ERROR_INVALID_DEFINITION_PAYLOAD
    assert not (tmp_path / "outside").exists()


def test_export_single_item_creates_no_folders_outside_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    output = tmp_path / "out"
    output.mkdir()

    _export_item(
        "../outside/../out/item",
        output,
        [{"path": "a.yml", "payload": "test"}],
        monkeypatch,
    )

    assert (output / "item.Environment" / "a.yml").is_file()
    assert not (tmp_path / "outside").exists()


@pytest.mark.parametrize("parts_key", ["parts", "definitionParts"])
@pytest.mark.parametrize("outside_path", ["../../other.txt", "/../other.txt"])
def test_export_json_parts_rejects_outside_paths_before_writing(
    tmp_path: Path, parts_key: str, outside_path: str
) -> None:
    root = tmp_path / "out" / "item"

    with pytest.raises(FabricCLIError) as error:
        fab_cmd_export_utils.export_json_parts(
            Namespace(),
            {
                parts_key: [
                    {"path": "valid.txt", "payload": "ok"},
                    {"path": outside_path, "payload": "bad"},
                ]
            },
            {"type": "local", "path": str(root)},
            definition_parts=parts_key,
        )

    assert error.value.status_code == fab_constant.ERROR_INVALID_DEFINITION_PAYLOAD
    assert not root.exists()
    assert not (tmp_path / "other.txt").exists()


def test_export_json_parts_rejects_symlink_outside_output(tmp_path: Path) -> None:
    root = tmp_path / "out"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    try:
        (root / "linked").symlink_to(outside, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"Cannot create symlinks: {exc}")

    with pytest.raises(FabricCLIError):
        fab_cmd_export_utils.export_json_parts(
            Namespace(),
            {"parts": [{"path": "linked/config", "payload": "bad"}]},
            {"type": "local", "path": str(root)},
        )

    assert not (outside / "config").exists()


def test_export_json_parts_rejects_parent_segments_after_symlink(
    tmp_path: Path,
) -> None:
    root = tmp_path / "out"
    (root / "deep" / "nested").mkdir(parents=True)
    try:
        (root / "link").symlink_to(root / "deep" / "nested", target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"Cannot create symlinks: {exc}")

    # Resolving the symlink first stays inside out/, but the writer collapses
    # `..` lexically and would target tmp_path/other.txt.
    with pytest.raises(FabricCLIError):
        fab_cmd_export_utils.export_json_parts(
            Namespace(),
            {"parts": [{"path": "link/../../other.txt", "payload": "bad"}]},
            {"type": "local", "path": str(root)},
        )

    assert not (tmp_path / "other.txt").exists()


def test_export_single_item_keeps_existing_names_and_nested_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    output = tmp_path / "out"
    output.mkdir()
    # Windows does not allow ':' in folder names.
    item_name = "Q1 Sales." if os.name == "nt" else "Q1: Sales."

    _export_item(
        item_name,
        output,
        [
            {"path": "/nested/file.txt", "payload": "text"},
            {"path": "nested/../other.txt", "payload": "inside"},
        ],
        monkeypatch,
    )

    item_dir = output / f"{item_name}.Environment"
    assert (item_dir / "nested/file.txt").read_text(encoding="utf-8") == "text"
    assert (item_dir / "other.txt").read_text(encoding="utf-8") == "inside"


windows_only = pytest.mark.skipif(os.name != "nt", reason="Windows path semantics")


def _other_drive(path: Path) -> str:
    return "Y:" if path.drive.upper() == "Z:" else "Z:"


@windows_only
@pytest.mark.parametrize(
    "outside_path",
    [
        "..\\..\\other.txt",
        "nested\\..\\..\\..\\other.txt",
        "{drive}\\other.txt",
        "{other_drive}other.txt",
        "\\\\server\\share\\other.txt",
    ],
)
def test_export_json_parts_rejects_windows_outside_paths(
    tmp_path: Path, outside_path: str
) -> None:
    root = tmp_path / "out" / "item"
    outside_path = outside_path.format(
        drive=tmp_path.drive, other_drive=_other_drive(tmp_path)
    )

    with pytest.raises(FabricCLIError) as error:
        fab_cmd_export_utils.export_json_parts(
            Namespace(),
            {"parts": [{"path": outside_path, "payload": "bad"}]},
            {"type": "local", "path": str(root)},
        )

    assert error.value.status_code == fab_constant.ERROR_INVALID_DEFINITION_PAYLOAD
    assert not root.exists()


@windows_only
def test_export_single_item_rejects_windows_item_name_outside_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    output = tmp_path / "out"
    output.mkdir()

    with pytest.raises(FabricCLIError):
        _export_item(
            "..\\outside\\item",
            output,
            [{"path": "a.yml", "payload": "test"}],
            monkeypatch,
        )

    assert not (tmp_path / "outside").exists()


@windows_only
def test_export_json_parts_keeps_windows_nested_paths(tmp_path: Path) -> None:
    root = tmp_path / "out"

    fab_cmd_export_utils.export_json_parts(
        Namespace(),
        {"parts": [{"path": "nested\\file.txt", "payload": "text"}]},
        {"type": "local", "path": str(root)},
    )

    assert (root / "nested" / "file.txt").read_text(encoding="utf-8") == "text"


LAKEHOUSE_EXPORT = {"type": "lakehouse", "path": "ws.Workspace/lh.Lakehouse/Files/out"}


def test_export_json_parts_lakehouse_rejects_paths_outside_root(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    write = Mock()
    monkeypatch.setattr(fab_storage, "write_to_storage", write)

    with pytest.raises(FabricCLIError) as error:
        fab_cmd_export_utils.export_json_parts(
            Namespace(),
            {
                "parts": [
                    {"path": "valid.json", "payload": "ok"},
                    {"path": "../../../Other.Lakehouse/Files/x", "payload": "bad"},
                ]
            },
            dict(LAKEHOUSE_EXPORT),
        )

    assert error.value.status_code == fab_constant.ERROR_INVALID_DEFINITION_PAYLOAD
    write.assert_not_called()


def test_export_json_parts_lakehouse_writes_nested_paths(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    write = Mock()
    monkeypatch.setattr(fab_storage, "write_to_storage", write)

    fab_cmd_export_utils.export_json_parts(
        Namespace(),
        {"parts": [{"path": "/nested/a.json", "payload": "ok"}]},
        dict(LAKEHOUSE_EXPORT),
    )

    assert write.call_args.args[1] == {
        "type": "lakehouse",
        "path": "ws.Workspace/lh.Lakehouse/Files/out/nested/a.json",
    }


def test_export_single_item_lakehouse_rejects_item_name_outside_root(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = Workspace("workspace", "ws-id", Tenant("tenant", "id"), "Workspace")
    item = Item("../../../Other", "item-id", workspace, "Environment")
    monkeypatch.setattr(
        fab_fs_export_item.item_api,
        "get_item_withdefinition",
        Mock(return_value={"definition": {"parts": []}}),
    )
    monkeypatch.setattr(
        fab_storage, "get_export_path", Mock(return_value=dict(LAKEHOUSE_EXPORT))
    )
    export_parts = Mock()
    monkeypatch.setattr(fab_cmd_export_utils, "export_json_parts", export_parts)

    with pytest.raises(FabricCLIError):
        fab_fs_export_item.export_single_item(
            item, Namespace(output="lh", force=True), decode=False
        )

    export_parts.assert_not_called()
