# Recompila el motor y lo deja en bin/. Solo hace falta si cambia engine/ o audio-framework.
$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    cargo build --release
    if ($LASTEXITCODE -ne 0) { throw 'La compilación ha fallado.' }
    New-Item -ItemType Directory -Force ..\bin | Out-Null
    Copy-Item target\release\blizzard-engine.exe ..\bin\ -Force
} finally { Pop-Location }
