# Copyright (c) Microsoft Corporation.
# Licensed under the MIT License.

import os
import shutil
import subprocess
import sys
from pathlib import Path

import argcomplete
import pytest
from prompt_toolkit.buffer import Buffer
from prompt_toolkit.completion import CompleteEvent
from prompt_toolkit.document import Document

from fabric_cli.core.completers.fab_find_completers import complete_find_params
from fabric_cli.core.fab_interactive import FindCompleter
from fabric_cli.core.fab_parser_setup import create_parser_and_subparsers

_PS_COMPLETION_SCRIPT = (
    Path(__file__).resolve().parents[2]
    / "scripts"
    / "completion"
    / "fab_completion.ps1"
)


def test_shell_completes_documented_type_after_another_filter() -> None:
    parser, _ = create_parser_and_subparsers()
    finder = argcomplete.CompletionFinder(parser)
    line = "find sales -P workspace=11111111-1111-1111-1111-111111111111,type=Postgre"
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


@pytest.mark.parametrize(
    ("line", "argcomplete_output", "expected_result"),
    [
        (
            "fab find sales -P type=Table,parent_item_type=La",
            "type=Table,parent_item_type=Lakehouse",
            "fab find sales -P type=Table,parent_item_type=Lakehouse",
        ),
        (
            "fab find sales -P type=[Report,La",
            "type=[Report,Lakehouse]",
            "fab find sales -P type=[Report,Lakehouse]",
        ),
        (
            "fab find sales --params=type=[Report,La",
            "--params=type=[Report,Lakehouse]",
            "fab find sales --params=type=[Report,Lakehouse]",
        ),
        (
            "fab find sales -P type=Table,endorsem",
            "type=Table,endorsement=",
            "fab find sales -P type=Table,endorsement=",
        ),
        (
            "fab find sales -P 'type=[Report,La",
            "type=[Report,Lakehouse]",
            "fab find sales -P type=[Report,Lakehouse]",
        ),
    ],
)
def test_powershell_completion_trims_full_argcomplete_reply_to_replaced_span(
    line: str, argcomplete_output: str, expected_result: str
) -> None:
    """Reproduce argcomplete 3.8 returning the full filter despite COMP_WORDBREAKS."""
    shell = shutil.which("pwsh") or shutil.which("powershell")
    if shell is None:
        pytest.skip("PowerShell is not available on PATH")

    ps_command = (
        f". '{_PS_COMPLETION_SCRIPT}'; "
        f"function fab {{ Set-Content -Path $env:_ARGCOMPLETE_STDOUT_FILENAME -Value '{argcomplete_output}' }}; "
        f'$line = "{line}"; '
        "$res = TabExpansion2 -inputScript $line -cursorColumn $line.Length; "
        "if ($res.CompletionMatches.Count -eq 0) { exit 2 }; "
        "$m = $res.CompletionMatches[0].CompletionText; "
        "$after = $line.Substring(0, $res.ReplacementIndex) + $m + "
        "$line.Substring($res.ReplacementIndex + $res.ReplacementLength); "
        "Write-Output $after"
    )
    proc = subprocess.run(
        [shell, "-NoProfile", "-Command", ps_command],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == expected_result


@pytest.mark.parametrize(
    ("line", "expected_result"),
    [
        (
            "fab find sales -P type=Table,parent_item_type=La",
            "fab find sales -P type=Table,parent_item_type=Lakehouse",
        ),
        (
            "fab find sales -P type=[Report,La",
            "fab find sales -P type=[Report,Lakehouse]",
        ),
    ],
)
def test_powershell_completion_end_to_end_with_installed_fab(
    line: str, expected_result: str
) -> None:
    shell = shutil.which("pwsh") or shutil.which("powershell")
    if shell is None:
        pytest.skip("PowerShell is not available on PATH")

    env = os.environ.copy()
    scripts_dir = str(Path(sys.executable).parent)
    env["PATH"] = f"{scripts_dir}{os.pathsep}{env.get('PATH', '')}"

    ps_command = (
        f". '{_PS_COMPLETION_SCRIPT}'; "
        f"$line = '{line}'; "
        "$res = TabExpansion2 -inputScript $line -cursorColumn $line.Length; "
        "if ($res.CompletionMatches.Count -eq 0) { exit 2 }; "
        "$m = $res.CompletionMatches[0].CompletionText; "
        "$after = $line.Substring(0, $res.ReplacementIndex) + $m + "
        "$line.Substring($res.ReplacementIndex + $res.ReplacementLength); "
        "Write-Output $after"
    )
    proc = subprocess.run(
        [shell, "-NoProfile", "-Command", ps_command],
        capture_output=True,
        text=True,
        env=env,
        timeout=30,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == expected_result
