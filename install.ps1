param([string]$MayaUserDir)
$ErrorActionPreference = 'Stop'
if (-not $MayaUserDir) {
    $base = $env:MAYA_APP_DIR
    if (-not $base) { $base = Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'maya' }
    $MayaUserDir = Join-Path $base '2024'
}
$files = [ordered]@{}
foreach ($name in 'maya2d_ui.py','maya2d_shelf.py','maya2d_wall.py','maya2d_quads.py','maya2d_ribbon.py') {
    $files["scripts/$name"] = "scripts/$name"
}

$files['scripts/shelf_Bitmpa_to_2D_Polygon.mel'] = 'prefs/shelves/shelf_Bitmpa_to_2D_Polygon.mel'
$files['icons/Polygon2D.svg'] = 'prefs/icons/Polygon2D.svg'
$backup = Join-Path $MayaUserDir ('Polygon2D-backups/' + [guid]::NewGuid().ToString('N'))
foreach ($key in $files.Keys) {
    if (-not (Test-Path -LiteralPath (Join-Path $PSScriptRoot $key) -PathType Leaf)) {
        throw "Missing package file: $key. Extract the entire ZIP before installing."
    }
}
foreach ($key in $files.Keys) {
    $source = Join-Path $PSScriptRoot $key
    $target = Join-Path $MayaUserDir $files[$key]
    if (Test-Path -LiteralPath $target) {
        if ((Get-FileHash -LiteralPath $source).Hash -eq (Get-FileHash -LiteralPath $target).Hash) { continue }
        $copy = Join-Path $backup $files[$key]
        [IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($copy)) | Out-Null
        [IO.File]::Copy($target,$copy)
    }
    [IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($target)) | Out-Null
    [IO.File]::Copy($source,$target,$true)
    if ((Get-FileHash -LiteralPath $source).Hash -ne (Get-FileHash -LiteralPath $target).Hash) {
        throw "Verification failed: $target"
    }
}
foreach ($name in 'Polygon2DTrace.svg','Polygon2DBear.svg','Polygon2DQuads.svg') {
    $old = Join-Path $MayaUserDir "prefs/icons/$name"
    if (Test-Path -LiteralPath $old -PathType Leaf) {
        $saved = Join-Path $backup "prefs/icons/$name"
        [IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($saved)) | Out-Null
        [IO.File]::Move($old,$saved)
    }
}
foreach ($relative in 'prefs/shelves/shelf_Polygon2D.mel','scripts/bear_topology_clean_2024.ma') {
    $old = Join-Path $MayaUserDir $relative
    if (Test-Path -LiteralPath $old -PathType Leaf) {
        $saved = Join-Path $backup $relative
        [IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($saved)) | Out-Null
        [IO.File]::Move($old,$saved)
    }
}
Write-Host "Bitmpa to 2D Polygon installed: $MayaUserDir"
if (Test-Path -LiteralPath $backup) { Write-Host "Previous files: $backup" }
Write-Host 'Open Maya 2024 and click the Bitmpa to 2D Polygon shelf icon.'
