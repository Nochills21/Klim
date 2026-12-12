; Compile-and-inspect probe for installer/klim-firewall.nsh.
; Writes the two scripts the installer generates and the exact command line it
; would run, without elevating, adding a rule or touching the real install.
; Build: .verify/nsis/nsis-3.10/makensis.exe installer\fw-probe.nsi

Unicode true
Name "Klim firewall probe"
OutFile "..\.verify\fw-probe.exe"
InstallDir "$TEMP\klim-fw-probe"
RequestExecutionLevel user
SilentInstall silent
SetCompressor /SOLID lzma

!include "klim-firewall.nsh"

Section
  SetOutPath "$INSTDIR"
  InitPluginsDir
  !insertmacro KlimFirewallWriteAdd
  !insertmacro KlimFirewallWriteRemove
  CopyFiles /SILENT "${KLIM_FW_ADD_PS}" "$EXEDIR\klim-firewall-add.ps1"
  CopyFiles /SILENT "${KLIM_FW_DEL_PS}" "$EXEDIR\klim-firewall-remove.ps1"
  !insertmacro KlimFirewallCommand "${KLIM_FW_ADD_PS}"
  FileOpen $9 "$EXEDIR\fw-cmd.txt" w
  FileWrite $9 "${KLIM_FW_CMD}$\r$\n"
  FileClose $9
SectionEnd
