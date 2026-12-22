param([Parameter(Mandatory=$true)][string]$Game,[Parameter(Mandatory=$true)][string]$Standard,[Parameter(Mandatory=$true)][string]$Offline)
$ErrorActionPreference="Stop"
$native = Join-Path $Game 'compile_real.dll'
if (!(Test-Path -LiteralPath $native)) { $native = Join-Path $Game 'compile.dll' }
$runtime = @{'compile.dll'=$native}
foreach ($name in @('libgcc_s_seh-1.dll', 'libwinpthread-1.dll')) {
    $runtime[$name] = Join-Path $Game $name
}
foreach ($source in $runtime.Values) {
    if (!(Test-Path -LiteralPath $source -PathType Leaf)) { throw "Missing runtime file $source" }
}

Copy-Item -LiteralPath $standard -Destination $offline -Recurse
$compiler = New-Item -ItemType Directory -Path "$offline/compiler"
foreach ($name in $runtime.Keys) {
    $target = Join-Path $compiler.FullName $name
    Copy-Item -LiteralPath $runtime[$name] -Destination $target
    if ((Get-FileHash -LiteralPath $target).Hash -ne (Get-FileHash -LiteralPath $runtime[$name]).Hash) {
        throw "Runtime file verification failed for $name"
    }
}
'Local offline installation. Contains compiler files from your game. Do not redistribute.' |
    Set-Content -LiteralPath "$offline/LOCAL-ONLY.txt" -Encoding utf8

