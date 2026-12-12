; Proves the elevation command line in installer/klim-firewall.nsh tokenises as
; intended: the same string, with -Verb RunAs dropped so nothing is elevated and
; no firewall rule changes, launching a child script that sits in a path with a
; space. The child writes a marker; the marker existing is the check.
; Build: .verify/nsis/nsis-3.10/makensis.exe installer\fw-probe2.nsi

Unicode true
Name "Klim firewall quoting probe"
OutFile "..\.verify\fw-probe2.exe"
InstallDir "$TEMP\klim-fw-probe2"
RequestExecutionLevel user
SilentInstall silent
SetCompressor /SOLID lzma

Section
  SetOutPath "$INSTDIR"
  Delete "$TEMP\klim_fw_marker.txt"

  ; A child script whose path contains a space, like %LOCALAPPDATA%\Users with a
  ; space in the account name would produce.
  CreateDirectory "$TEMP\klim fw probe"
  FileOpen $9 "$TEMP\klim fw probe\child.ps1" w
  FileWrite $9 "Set-Content -LiteralPath '$TEMP\klim_fw_marker.txt' -Value 'child ran'$\r$\n"
  FileClose $9

  ; Same shape as KlimFirewallCommand, with -Verb RunAs removed.
  ExecWait "powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -Command $\"Start-Process -FilePath powershell.exe -WindowStyle Hidden -Wait -ArgumentList '-NoProfile -ExecutionPolicy Bypass -File \$\"$TEMP\klim fw probe\child.ps1\$\"'$\""
SectionEnd
