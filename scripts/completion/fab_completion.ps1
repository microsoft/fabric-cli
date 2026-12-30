# This script is provided as a sample to demonstrate how to enable fab tab completion. Users are solely responsible for reviewing, testing, and executing this script in their environment.
# To enable tab completion for `fab` command, add the following script to your PowerShell $PROFILE. Then restart Powershell or run `source $PROFILE` to apply changes.
Register-ArgumentCompleter -Native -CommandName fab -ScriptBlock {
    param($wordToComplete, $commandAst, $cursorPosition)
    $completion_file = New-TemporaryFile
    $env:ARGCOMPLETE_USE_TEMPFILES = 1
    $env:_ARGCOMPLETE_STDOUT_FILENAME = $completion_file.FullName

    $lineText = $commandAst.ToString()
    $offset = if ($commandAst -is [System.Management.Automation.Language.Ast]) {
        $cursorPosition - $commandAst.Extent.StartOffset
    } else {
        $cursorPosition
    }
    $offset = [Math]::Max(0, [Math]::Min($offset, $lineText.Length))

    $env:COMP_LINE = $lineText
    $env:COMP_POINT = $offset
    $env:_ARGCOMPLETE = 1
    $env:_ARGCOMPLETE_SUPPRESS_SPACE = 0
    $env:_ARGCOMPLETE_IFS = "`n"
    $env:_ARGCOMPLETE_SHELL = "powershell"
    fab 2>&1 | Out-Null

    # PowerShell replaces only the segment after an unquoted comma; trim full
    # argcomplete replies (e.g. argcomplete 3.8+) to the replaced span.
    $beforeCursor = $lineText.Substring(0, $offset)
    $lastSpace = $beforeCursor.LastIndexOfAny(@(' ', "`t"))
    $currentToken = if ($lastSpace -ge 0) { $beforeCursor.Substring($lastSpace + 1) } else { $beforeCursor }
    $unreplacedPrefix = ""
    if (
        -not $wordToComplete.StartsWith("'") -and
        -not $wordToComplete.StartsWith('"') -and
        $currentToken.EndsWith($wordToComplete, [System.StringComparison]::Ordinal)
    ) {
        $unreplacedPrefix = $currentToken.Substring(0, $currentToken.Length - $wordToComplete.Length)
    }

    Get-Content $completion_file | ForEach-Object {
        $completion = if ($unreplacedPrefix -and $_.StartsWith($unreplacedPrefix, [System.StringComparison]::Ordinal)) {
            $_.Substring($unreplacedPrefix.Length)
        } else {
            $_
        }
        [System.Management.Automation.CompletionResult]::new($completion, $completion, "ParameterValue", $completion)
    }
    Remove-Item $completion_file, Env:_ARGCOMPLETE_STDOUT_FILENAME, Env:ARGCOMPLETE_USE_TEMPFILES, Env:COMP_LINE, Env:COMP_POINT, Env:_ARGCOMPLETE, Env:_ARGCOMPLETE_SUPPRESS_SPACE, Env:_ARGCOMPLETE_IFS, Env:_ARGCOMPLETE_SHELL
}