[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$FFmpegDir,
    [string]$MakeNSIS = "${env:ProgramFiles(x86)}\NSIS\makensis.exe"
)
$ErrorActionPreference = "Stop"
$project = Resolve-Path "$PSScriptRoot\..\.."
$ffmpeg = (Resolve-Path $FFmpegDir).Path
$compiler = (Resolve-Path $MakeNSIS).Path
$work = Join-Path ([IO.Path]::GetTempPath()) ("fvo-" + [guid]::NewGuid().ToString("N"))
$previous = $env:UV_PROJECT_ENVIRONMENT
Push-Location $project
try {
    $env:UV_PROJECT_ENVIRONMENT = Join-Path $work "venv"
    uv sync --locked --extra gui --no-dev --python 3.14
    if ($LASTEXITCODE) { throw "uv sync failed" }
    $python = Join-Path $work "venv\Scripts\python.exe"
    & $python "$PSScriptRoot\stage.py" "$work\app" $ffmpeg
    if ($LASTEXITCODE) { throw "Staging failed" }
    & "$work\app\python.exe" -B -c "from fit_overlay.editor import Editor; import cartopy, osmium, fit2mp4"
    if ($LASTEXITCODE) { throw "Bundled Python import check failed" }
    & $python "$PSScriptRoot\manifest.py" $work
    if ($LASTEXITCODE) { throw "Manifest generation failed" }
    $version = & $python -c "import tomllib; print(tomllib.load(open('pyproject.toml','rb'))['project']['version'])"
    $dist = New-Item -ItemType Directory -Force -Path "$project\dist"
    $output = Join-Path $dist.FullName "FitVideoOverlay-$version-win-x64-Setup.exe"
    & $compiler /V3 /INPUTCHARSET UTF8 "/DSTAGE=$work" "/DOUTPUT=$output" "$PSScriptRoot\installer.nsi"
    if ($LASTEXITCODE) { throw "NSIS compilation failed" }
    Get-FileHash -Algorithm SHA256 $output
} finally {
    Pop-Location
    $env:UV_PROJECT_ENVIRONMENT = $previous
    if (Test-Path -LiteralPath $work) { Remove-Item -LiteralPath $work -Recurse -Force }
}
