# rentmap installer for Windows.  Usage (PowerShell):
#   powershell -ExecutionPolicy Bypass -c "irm https://github.com/boychukmk/rentmap/releases/latest/download/install.ps1 | iex"
# "Bypass" applies to this one command only; your PowerShell security settings are not changed.
# Installs "uv" (a small tool that brings its own Python) if missing, installs rentmap from GitHub with it,
# puts a shortcut on your Desktop and starts the app. Nothing else on your system is touched.
$ErrorActionPreference = 'Stop'
$src = 'https://github.com/boychukmk/rentmap/archive/refs/heads/main.zip'
$env:Path = "$env:USERPROFILE\.local\bin;$env:Path"
Write-Host '== rentmap =='
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
  Write-Host 'Step 1/2: installing uv (a small Python manager, from astral.sh)...'
  powershell -NoProfile -ExecutionPolicy Bypass -c "irm https://astral.sh/uv/install.ps1 | iex"
  $env:Path = "$env:USERPROFILE\.local\bin;$env:Path"
}
Write-Host 'Step 2/2: installing rentmap (about a minute the first time)...'
uv tool install --quiet --force --python 3.12 $src
$bin = (uv tool dir --bin)
$exe = Join-Path $bin 'rentmap.exe'
try {
  $lnk = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path ([Environment]::GetFolderPath('Desktop')) 'rentmap.lnk'))
  $lnk.TargetPath = $exe; $lnk.Save()
  Write-Host "Added a 'rentmap' shortcut to your Desktop - double-click it next time."
} catch { }
Write-Host 'Starting rentmap - your browser will open. Keep this window open while you use it (close it to stop).'
& $exe
