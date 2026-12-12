<#
  Install the packaged Klim for the current Windows user.

  powershell -ExecutionPolicy Bypass -File tools\install_windows.ps1
  powershell -ExecutionPolicy Bypass -File tools\install_windows.ps1 -Uninstall

  Copies dist\Klim to %LOCALAPPDATA%\Programs\Klim and puts a shortcut on the
  Desktop and in the Start menu. Face memory, attendance and keys live in
  %LOCALAPPDATA%\Klim and are never touched by install or uninstall. It also
  adds the inbound firewall rule the installer adds ("Klim phone tracking":
  inbound TCP 8710, only for Klim.exe), so the phone page works without a
  manual rule; -Uninstall removes it again. Only that step needs administrator
  rights.
#>
param(
  [switch]$Uninstall,
  [int]$Camera = -1,
  [string]$Source = (Join-Path $PSScriptRoot "..\dist\Klim")
)

$ErrorActionPreference = "Stop"
$target = Join-Path $env:LOCALAPPDATA "Programs\Klim"
$exe = Join-Path $target "Klim.exe"
$desktop = [Environment]::GetFolderPath("Desktop")
$startMenu = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs"
$links = @((Join-Path $desktop "Klim.lnk"), (Join-Path $startMenu "Klim.lnk"))

$fwRule = "Klim phone tracking"
$fwDesc = "Klim phone page, inbound TCP 8710"

# The phone page listens on 0.0.0.0:8710, but Windows drops inbound connections
# until a rule exists. This is the installer's rule, unchanged (installer\
# klim-firewall.nsh): inbound, allow, TCP 8710, only for the installed Klim.exe,
# every profile. Changing a firewall rule needs administrator rights, so only
# this step asks for them.
function Invoke-KlimFirewall {
  param([ValidateSet("Add", "Remove")][string]$Action)

  # Remove first, so a reinstall replaces the rule instead of stacking another.
  $lines = @(
    "Set-StrictMode -Version Latest",
    "Remove-NetFirewallRule -DisplayName '$fwRule' -ErrorAction SilentlyContinue"
  )
  if ($Action -eq "Add") {
    $lines += "New-NetFirewallRule -DisplayName '$fwRule' -Description '$fwDesc' -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8710 -Program '$exe' -Profile Any -Enabled True | Out-Null"
  }

  $script = Join-Path ([IO.Path]::GetTempPath()) "klim-firewall-$($Action.ToLower()).ps1"
  Set-Content -Path $script -Value $lines -Encoding UTF8 -Force

  $principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
  $elevated = $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
  $quoted = '"' + $script + '"'
  $ok = $true
  if ($elevated) {
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $script
  } else {
    try {
      # Start-Process does not quote its arguments, so the path is quoted here.
      Start-Process -FilePath powershell.exe -Verb RunAs -WindowStyle Hidden -Wait `
        -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File $quoted" -ErrorAction Stop
    } catch {
      $ok = $false
    }
  }
  Remove-Item $script -Force -ErrorAction SilentlyContinue
  return $ok
}

function Test-KlimFirewallRule {
  try {
    return [bool](Get-NetFirewallRule -DisplayName $fwRule -ErrorAction SilentlyContinue)
  } catch {
    return $true
  }
}

function Write-KlimFirewallWarning {
  Write-Warning "Klim could not add its firewall rule, so no phone can open the tracking page."
  Write-Warning "Allow the administrator prompt, or add the rule by hand:"
  Write-Warning "netsh advfirewall firewall add rule name='$fwRule' dir=in action=allow program='$exe' protocol=TCP localport=8710 profile=any"
}

if ($Uninstall) {
  foreach ($link in $links) { if (Test-Path $link) { Remove-Item $link -Force } }
  # The rule points inside $target, so it goes first.
  if (-not (Invoke-KlimFirewall -Action Remove)) {
    Write-Warning "Could not remove the firewall rule '$fwRule'; remove it by hand if you no longer need it."
  }
  if (Test-Path $target) { Remove-Item $target -Recurse -Force }
  Write-Host "Klim removed. Your data is still in $env:LOCALAPPDATA\Klim"
  exit 0
}

if (-not (Test-Path (Join-Path $Source "Klim.exe"))) {
  throw "No build at $Source. Run scripts\build_windows.bat first."
}

if (Test-Path $target) { Remove-Item $target -Recurse -Force }
New-Item -ItemType Directory -Path $target -Force | Out-Null
Copy-Item (Join-Path $Source "*") $target -Recurse -Force

$shell = New-Object -ComObject WScript.Shell
foreach ($link in $links) {
  $shortcut = $shell.CreateShortcut($link)
  $shortcut.TargetPath = $exe
  $shortcut.Arguments = if ($Camera -ge 0) { "--camera $Camera" } else { "" }
  $shortcut.WorkingDirectory = $target
  $shortcut.IconLocation = "$exe,0"
  $shortcut.Description = "Klim attendance"
  $shortcut.Save()
}

if ($Camera -ge 0) { Write-Host "Shortcuts open camera $Camera on feed 1" }
if (-not (Invoke-KlimFirewall -Action Add)) {
  Write-KlimFirewallWarning
} elseif (-not (Test-KlimFirewallRule)) {
  Write-KlimFirewallWarning
} else {
  Write-Host "Firewall rule '$fwRule': inbound TCP 8710 for $exe, all profiles"
}
Write-Host "Installed to $target"
Write-Host "Shortcuts: Desktop and Start menu. Start it with the Klim shortcut."
