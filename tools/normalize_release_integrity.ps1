param(
    [Parameter(Mandatory=$true)]
    [string]$Path,

    [ValidateSet('Low','Medium')]
    [string]$Level='Medium'
)

$ErrorActionPreference='Stop'
$releaseRoot=(Resolve-Path -LiteralPath $Path -ErrorAction Stop).Path
if(-not (Test-Path -LiteralPath $releaseRoot -PathType Container)){
    throw "Release directory not found: $releaseRoot"
}

$levelCode=if($Level -eq 'Low'){'L'}else{'M'}
$levelName="$Level Mandatory Level"

& icacls $releaseRoot /setintegritylevel "(OI)(CI)$levelCode" /T /C | Out-Null
if($LASTEXITCODE -ne 0){
    throw "Failed to set release integrity to ${Level}: $releaseRoot"
}

$labels=(& icacls $releaseRoot /T) -join "`n"
if($LASTEXITCODE -ne 0 -or $labels -notmatch [regex]::Escape($levelName)){
    throw "Release integrity is not ${Level}: $releaseRoot"
}
