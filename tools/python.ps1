# Project-scoped Python entry point. Keep TEMP changes local to this invocation.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$temp = New-Item -ItemType Directory -Path (Join-Path $root 'build/python-temp') -Force
$previous = @{}
foreach ($key in 'TEMP','TMP','TMPDIR','PYTHONPATH') {
    $previous[$key] = [Environment]::GetEnvironmentVariable($key, 'Process')
}
try {
    $env:TEMP = $env:TMP = $env:TMPDIR = $temp.FullName
    $env:PYTHONPATH = (Join-Path $root 'src')
    if ($previous.PYTHONPATH) { $env:PYTHONPATH += ";$($previous.PYTHONPATH)" }
    $python = Join-Path $root '.venv/Scripts/python.exe'
    if ($MyInvocation.ExpectingInput) {
        $input | & $python @args
    } else {
        & $python @args
    }
    $result = $LASTEXITCODE
} finally {
    foreach ($key in $previous.Keys) {
        [Environment]::SetEnvironmentVariable($key, $previous[$key], 'Process')
    }
}
exit $result
