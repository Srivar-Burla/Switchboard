# Switchboard installer for Windows.
# Copies the app, makes a private Python environment, adds a "Switchboard" shortcut that opens
# it in its own window, connects it to the Claude desktop app and Claude Code, and opens it.
# SWITCHBOARD_UNATTENDED=1 (set when Switchboard updates itself) skips opening it at the end.
param(
  [string]$Target = "D:\Applications\Tools\Switchboard"
)
$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$src  = Join-Path (Split-Path -Parent $here) "app"
if (-not (Test-Path $src)) { $src = Join-Path $here "app" }

Write-Host "Installing Switchboard to $Target"

# 1. Find Python 3.10 or newer
$pyExe = $null; $pyArgs = @()
foreach ($cand in @("py -3", "python", "python3")) {
  try {
    $parts = $cand.Split(" ")
    $exe = $parts[0]; $extra = @($parts | Select-Object -Skip 1)
    if (-not (Get-Command $exe -ErrorAction SilentlyContinue)) { continue }
    $v = & $exe @extra -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
    if ($LASTEXITCODE -eq 0 -and $v -and ([version]$v -ge [version]"3.10")) { $pyExe = $exe; $pyArgs = $extra; break }
  } catch {}
}
if (-not $pyExe) {
  Write-Host "Python 3.10 or newer is needed. Install it with:  winget install Python.Python.3.12" -ForegroundColor Yellow
  Write-Host "or from https://www.python.org/downloads/ (tick 'Add python.exe to PATH'), then run this again."
  exit 1
}

# 2. Copy the app (keeps any existing venv)
New-Item -ItemType Directory -Force -Path $Target | Out-Null
$appDir = Join-Path $Target "app"
if (Test-Path $appDir) { Remove-Item -Recurse -Force $appDir }
Copy-Item -Recurse -Force $src $appDir
Copy-Item -Force (Join-Path $here "README.md") $Target -ErrorAction SilentlyContinue

# 3. Private Python environment
$venv = Join-Path $Target ".venv"
if (-not (Test-Path (Join-Path $venv "Scripts\python.exe"))) {
  & $pyExe @pyArgs -m venv $venv
  if ($LASTEXITCODE -ne 0) { throw "Making the Python environment failed." }
}
$vpy  = Join-Path $venv "Scripts\python.exe"
$vpyw = Join-Path $venv "Scripts\pythonw.exe"
& $vpy -m pip install --quiet --upgrade pip
& $vpy -m pip install --quiet -r (Join-Path $appDir "requirements.txt")
if ($LASTEXITCODE -ne 0) { throw "Installing Python packages failed." }

# 4. Shortcuts: Start menu and Desktop
$sb = Join-Path $appDir "sb.py"
$icon = Join-Path $appDir "switchboard\static\icon.ico"
$shell = New-Object -ComObject WScript.Shell
# Remove the old browser-page shortcuts from earlier versions.
foreach ($old in @((Join-Path ([Environment]::GetFolderPath("Programs")) "Switchboard accounts.lnk"),
                   (Join-Path ([Environment]::GetFolderPath("Desktop")) "Switchboard accounts.lnk"),
                   (Join-Path $Target "Switchboard accounts.lnk"))) {
  Remove-Item -Force $old -ErrorAction SilentlyContinue
}
$places = @(
  (Join-Path ([Environment]::GetFolderPath("Programs")) "Switchboard.lnk"),
  (Join-Path ([Environment]::GetFolderPath("Desktop")) "Switchboard.lnk"),
  (Join-Path $Target "Switchboard.lnk")
)
foreach ($lnkPath in $places) {
  $lnk = $shell.CreateShortcut($lnkPath)
  $lnk.TargetPath = $vpyw
  $lnk.Arguments = "`"$sb`" app"
  $lnk.WorkingDirectory = $appDir
  $lnk.IconLocation = $icon
  $lnk.Description = "Add or remove the accounts Claude can use through Switchboard"
  $lnk.Save()
}

# 5. Connect to Claude (desktop app config + Claude Code user scope)
& $vpy $sb connect

if ($env:SWITCHBOARD_UNATTENDED) {
  Write-Host "Switchboard updated in $Target."
  exit 0
}

# 6. Open Switchboard (its own window; needs Edge WebView2, which comes with Windows 10 and 11)
Start-Process -FilePath $vpyw -ArgumentList "`"$sb`" app" -WorkingDirectory $appDir
Write-Host ""
Write-Host "Done. Switchboard is opening. Find it later in the Start menu or on the Desktop." -ForegroundColor Green
Write-Host "Quit the Claude desktop app fully (tray icon > Quit) and reopen it to load Switchboard."
