param([Parameter(Mandatory=$true)][string]$Game)
& (Join-Path $PSScriptRoot 'build.ps1') -Edition offline -Game $Game
