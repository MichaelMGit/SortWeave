param([switch]$Quiet)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$pythonPath = Join-Path $projectRoot '.venv\Scripts\pythonw.exe'
$launcherPath = Join-Path $projectRoot 'SortWeave.pyw'
$iconPath = Join-Path $projectRoot 'src\sortweave\assets\icon.ico'
foreach ($requiredPath in @($pythonPath, $launcherPath, $iconPath)) {
    if (-not (Test-Path -LiteralPath $requiredPath -PathType Leaf)) {
        throw "Required file not found: $requiredPath. Complete the setup in README.md first."
    }
}
$shell = New-Object -ComObject WScript.Shell
$shortcutPath = Join-Path $projectRoot 'SortWeave.lnk'
if ((Test-Path -LiteralPath $shortcutPath) -and
    ((Get-Item -LiteralPath $shortcutPath).Attributes -band [IO.FileAttributes]::ReparsePoint)) {
    throw "The shortcut path is a link or reparse point. Remove it manually before trying again."
}
$shortcut = $shell.CreateShortcut($shortcutPath)
$shortcut.TargetPath = $pythonPath
$shortcut.Arguments = '"' + $launcherPath + '"'
$shortcut.WorkingDirectory = $projectRoot
$shortcut.IconLocation = $iconPath + ',0'
$shortcut.Description = 'SortWeave - organize documents and images with local Ollama'
$shortcut.Save()
$saved = $shell.CreateShortcut($shortcutPath)
if ($saved.TargetPath -ne $pythonPath -or $saved.Arguments -ne ('"' + $launcherPath + '"') -or
    $saved.WorkingDirectory -ne $projectRoot -or $saved.IconLocation -ne ($iconPath + ',0')) {
    throw 'The shortcut could not be verified. No application files were changed.'
}
if (-not $Quiet) {
    Write-Output "Shortcut ready: $shortcutPath"
    Write-Output 'Double-click SortWeave.lnk in the project folder to start the application.'
}
