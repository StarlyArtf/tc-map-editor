param(
    [ValidateSet('formal','mcp','offline')][string]$Edition='formal',
    [string]$Game,
    [string]$PythonExecutable
)
$ErrorActionPreference='Stop'
$root=Split-Path -Parent $PSScriptRoot
$python=if($PythonExecutable){(Resolve-Path -LiteralPath $PythonExecutable).Path}else{Join-Path $root '.venv/Scripts/python.exe'}
$version=(& $python -c "import tomllib,sys; print(tomllib.load(open(sys.argv[1],'rb'))['project']['version'])" (Join-Path $root 'pyproject.toml'))
if($LASTEXITCODE -ne 0 -or $version -notmatch '^\d+\.\d+\.\d+$'){throw 'Invalid release version.'}
$runtimeGame=$Game
if(!$runtimeGame -and $Edition -ne 'offline'){
    $previousPythonPath=$env:PYTHONPATH
    try {
        $env:PYTHONPATH=Join-Path $root 'src'
        $runtimeGame=(& $python -c "from tclevel.game_assets import installed_game_directories; from pathlib import Path; print(next((str(g) for g in installed_game_directories() if all((g/p).is_file() for p in ('compile_real.dll','libgcc_s_seh-1.dll','libwinpthread-1.dll','asset/component_sprites/com_and_bit.png'))),''))") | Select-Object -Last 1
    } finally {$env:PYTHONPATH=$previousPythonPath}
}
if($Edition -ne 'offline'){
    if(!$runtimeGame){throw 'Turing Complete runtime not found. Pass -Game with the game installation directory.'}
    $runtimeGame=(Resolve-Path -LiteralPath $runtimeGame).Path
    foreach($required in 'compile_real.dll','libgcc_s_seh-1.dll','libwinpthread-1.dll','asset/component_sprites/com_and_bit.png'){
        if(!(Test-Path -LiteralPath (Join-Path $runtimeGame $required) -PathType Leaf)){throw "Missing bundled runtime resource: $required"}
    }
}

# Keep builds independent of TEMP and of the integrity label of older releases.
$previous=@{}
foreach($key in 'TEMP','TMP','TMPDIR','PYINSTALLER_CONFIG_DIR'){
    $previous[$key]=[Environment]::GetEnvironmentVariable($key,'Process')
}
Push-Location -LiteralPath $root
try {
    foreach($folder in 'build','dist'){
        $path=Join-Path $root $folder
        if(!(Test-Path -LiteralPath $path)){New-Item -ItemType Directory -Path $path | Out-Null}
        if((Get-Item -LiteralPath $path).Attributes -band [IO.FileAttributes]::ReparsePoint){throw "Linked output folder: $path"}
    }
    $stage=Join-Path $root ('build/release-'+[guid]::NewGuid().ToString('N'))
    $temp=New-Item -ItemType Directory -Path "$stage/temp" -Force
    $env:TEMP=$env:TMP=$env:TMPDIR=$temp.FullName
    $env:PYINSTALLER_CONFIG_DIR=Join-Path $root 'build/pyinstaller-cache'
    $releaseRoot=Join-Path $stage 'TCLevelEditor'
    $target=Join-Path $root "dist/$Edition-$version"
    $name=@{formal='Standard';mcp='Agent';offline='Offline-Local'}[$Edition]
    if($Edition -eq 'offline'){
        $standard=Join-Path $root "dist/formal-$version/TCLevelEditor"
        if(!(Test-Path -LiteralPath "$standard/TCCompilerWorker.exe")){throw 'Build the standard package first.'}
        & (Join-Path $PSScriptRoot 'copy_offline_runtime.ps1') -Game $Game -Standard $standard -Offline $releaseRoot
    } else {
        & $python -m PyInstaller --noconfirm --distpath $stage --workpath "build/pyinstaller-$Edition" tools/TCLevelEditor.spec
        if($LASTEXITCODE -ne 0){throw 'Packaging failed.'}
        $compilerTarget=New-Item -ItemType Directory -Path "$releaseRoot/compiler" -Force
        Copy-Item -LiteralPath (Join-Path $runtimeGame 'compile_real.dll'),(Join-Path $runtimeGame 'libgcc_s_seh-1.dll'),(Join-Path $runtimeGame 'libwinpthread-1.dll') -Destination $compilerTarget
        $spriteTarget=New-Item -ItemType Directory -Path "$releaseRoot/assets/component_sprites" -Force
        Copy-Item -Path (Join-Path $runtimeGame 'asset/component_sprites/*.png') -Destination $spriteTarget
        Copy-Item -LiteralPath 'THIRD_PARTY_NOTICES.md' -Destination $releaseRoot
        if($Edition -eq 'mcp'){
            Copy-Item -LiteralPath 'docs/agent-guide.md' -Destination "$releaseRoot/README.md"
        } else {
            Copy-Item -LiteralPath 'README.md','docs/agent-guide.md' -Destination $releaseRoot
            New-Item -ItemType Directory -Path "$releaseRoot/docs" | Out-Null
            Copy-Item -LiteralPath 'CHANGELOG.md' -Destination $releaseRoot
            foreach($item in 'guide','fixes/2026-11-01-interface-coverage.md'){
                if(Test-Path -LiteralPath "docs/$item"){
                    $parent=Split-Path -Parent "$releaseRoot/docs/$item"
                    New-Item -ItemType Directory -Path $parent -Force | Out-Null
                    Copy-Item -LiteralPath "docs/$item" -Destination $parent -Recurse
                }
            }
        }
    }
    foreach($exe in 'TCLevelEditor.exe','TCCompilerWorker.exe','TCLevelAgent.exe'){
        if(!(Test-Path -LiteralPath "$releaseRoot/$exe" -PathType Leaf)){throw "Missing $exe"}
    }
    foreach($resource in 'compiler/compile_real.dll','compiler/libgcc_s_seh-1.dll','compiler/libwinpthread-1.dll','assets/component_sprites/com_and_bit.png'){
        if(!(Test-Path -LiteralPath "$releaseRoot/$resource" -PathType Leaf)){throw "Missing bundled runtime resource: $resource"}
    }
    # ZIPs inherit the destination permissions on extraction. Never lower existing ACLs.
    $zipName="TCLevelEditor-$version-Windows-$name.zip"
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [IO.Compression.ZipFile]::CreateFromDirectory($releaseRoot,"$stage/$zipName",[IO.Compression.CompressionLevel]::Optimal,$true)
    $hash=(Get-FileHash -LiteralPath "$stage/$zipName" -Algorithm SHA256).Hash.ToLowerInvariant()
    "$hash  $zipName" | Set-Content -LiteralPath "$stage/$zipName.sha256" -Encoding ascii

    # Rename only the three known outputs. Roll back if a running editor locks one.
    $targetDir=New-Item -ItemType Directory -Path $target -Force
    if($targetDir.Attributes -band [IO.FileAttributes]::ReparsePoint){throw "Linked release folder: $target"}
    $backup=Join-Path $stage 'previous'
    $published=@()
    $saved=@()
    try {
        foreach($item in 'TCLevelEditor',$zipName,"$zipName.sha256"){
            $destination=if($item -eq 'TCLevelEditor'){Join-Path $target $item}else{Join-Path $root "dist/$item"}
            if(Test-Path -LiteralPath $destination){
                if((Get-Item -LiteralPath $destination).Attributes -band [IO.FileAttributes]::ReparsePoint){throw "Linked release output: $destination"}
                New-Item -ItemType Directory -Path $backup -Force | Out-Null
                Move-Item -LiteralPath $destination -Destination "$backup/$item"
                $saved+=@{Path=$destination;Name=$item}
            }
            Move-Item -LiteralPath "$stage/$item" -Destination $destination
            $published+=@{Path=$destination;Name=$item}
        }
    } catch {
        foreach($record in $published){Move-Item -LiteralPath $record.Path -Destination (Join-Path $stage $record.Name)}
        foreach($record in $saved){Move-Item -LiteralPath (Join-Path $backup $record.Name) -Destination $record.Path}
        throw
    }
    if($saved.Count){Write-Output "Previous package retained in $backup"}
    Write-Output "Package ready: $root/dist/$zipName"
} finally {
    foreach($key in $previous.Keys){[Environment]::SetEnvironmentVariable($key,$previous[$key],'Process')}
    Pop-Location
}
