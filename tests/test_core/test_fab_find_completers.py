# Copyright (c) Microsoft Corporation.
# Licensed under the MIT License.

import argcomplete
import pytest
from prompt_toolkit.buffer import Buffer
from prompt_toolkit.completion import CompleteEvent
from prompt_toolkit.document import Document

from fabric_cli.core.completers.fab_find_completers import complete_find_params
from fabric_cli.core.fab_interactive import FindCompleter
from fabric_cli.core.fab_parser_setup import create_parser_and_subparsers


def test_shell_completes_documented_type_after_another_filter() -> None:
    parser, _ = create_parser_and_subparsers()
    finder = argcomplete.CompletionFinder(parser)
    line = "find sales -P workspace=Finance,type=Postgre"
    completion = finder.rl_complete(line, 0)
    assert completion is not None
    assert completion.rstrip() == line + "SQLDatabase"


def test_type_suggestions_distinguish_entries_parent_items_and_exclusions() -> None:
    assert "type=WorkspaceApp" in complete_find_params("type=Work")
    assert not complete_find_params("parent_item_type=Work")
    assert complete_find_params("type=Dash") == ["type=Dashboard"]
    assert complete_find_params("type!=Dash") == ["type!=Dashboard"]
    assert complete_find_params("type=KQLDas") == ["type=KQLDashboard"]


@pytest.mark.parametrize(
    ("line", "suffix"),
    [
        ("find sales -P parent_item_t", "ype="),
        ("find sales -P type=Table,parent_item_type=la", "kehouse"),
        ("find 'total sales' --params type=[Report,MirroredOne", "Lake]"),
        ("find sales --params=type=Snow", "flakeDatabase"),
    ],
)
def test_interactive_tab_preserves_existing_input(line: str, suffix: str) -> None:
    buffer = Buffer(document=Document(line))
    matches = FindCompleter().get_completions(
        buffer.document, CompleteEvent(completion_requested=True)
    )
    buffer.apply_completion(next(matches))
    assert buffer.text == line + suffix


@pytest.mark.parametrize(
    "line",
    [
        "ls -P type=La",
        "find sales -q type=La",
        "find type=La",
        "find -P 'type=Lake'",
        'find -P "type=Lake"',
        "find --params='type=Lake'",
        'find --params="type=Lake"',
    ],
)
def test_interactive_completion_is_scoped_to_find_params(line: str) -> None:
    matches = FindCompleter().get_completions(
        Document(line), CompleteEvent(completion_requested=True)
    )
    assert not list(matches)


@pytest.mark.parametrize(
    ("line", "suffix"),
    [
        ("find -P 'type=Lake", "house"),
        ('find -P "type=Lake', "house"),
    ],
)
def test_interactive_completion_works_inside_open_quotes(
    line: str, suffix: str
) -> None:
    buffer = Buffer(document=Document(line))
    matches = FindCompleter().get_completions(
        buffer.document, CompleteEvent(completion_requested=True)
    )
    buffer.apply_completion(next(matches))
    assert buffer.text == line + suffix
