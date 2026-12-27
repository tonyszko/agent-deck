param(
    [Parameter(Position = 0)]
    [string]$Executable,
    [switch]$Remove
)

$ErrorActionPreference = 'Stop'
$startup = [Environment]::GetFolderPath([Environment+SpecialFolder]::Startup)
if (-not $startup) {
    throw 'Windows did not report a Startup folder for the current user.'
}
$shortcutPath = Join-Path $startup 'Agent Deck.lnk'

if ($Remove) {
    if (Test-Path -LiteralPath $shortcutPath -PathType Leaf) {
        Remove-Item -LiteralPath $shortcutPath
        Write-Output "Removed $shortcutPath"
    }
    return
}

if (-not $Executable) {
    throw 'Supply the path to the packaged agentdeck.exe.'
}
$file = Get-Item -LiteralPath $Executable
if ($file -isnot [System.IO.FileInfo] -or $file.Extension -ne '.exe') {
    throw 'Supply the path to an existing .exe file.'
}

New-Item -ItemType Directory -Path $startup -Force | Out-Null
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($shortcutPath)
$shortcut.TargetPath = $file.FullName
$shortcut.Arguments = 'serve'
$shortcut.WorkingDirectory = $file.DirectoryName
$shortcut.Description = 'Start the Agent Deck local service'
$shortcut.WindowStyle = 7
$shortcut.Save()
Write-Output "Agent Deck will start at your next sign-in. $shortcutPath"
