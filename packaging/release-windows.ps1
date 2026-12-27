# Run from the checkout after packaging/build.py.
$ErrorActionPreference = 'Stop'
$root = 'dist/windows'
if (!(Test-Path "$root/agentdeck/agentdeck.exe")) { throw 'Windows executable missing' }
New-Item -ItemType Directory -Force "$root/packaging" | Out-Null
Copy-Item README.md, README.pl.md, LICENSE, ROADMAP.md, docs, browser-extension $root -Recurse -Force
Copy-Item packaging/autostart "$root/packaging" -Recurse -Force
tar.exe -a -cf dist/AgentDeck-Windows-x64.zip -C $root .
if ($LASTEXITCODE -ne 0) { throw 'Windows packaging failed' }
