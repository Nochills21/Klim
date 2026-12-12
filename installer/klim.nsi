; Klim — Windows installer (per-user, no administrator needed).
; Build: .verify/nsis/nsis-3.10/makensis.exe installer\klim.nsi
Unicode true
!include "MUI2.nsh"
!include "FileFunc.nsh"
!include "klim-firewall.nsh"

!define APP "Klim"
!define VERSION "0.2.0"
!define PUBLISHER "Clutch Marks, LLC"
!define EXE "Klim.exe"

Name "${APP} ${VERSION}"
OutFile "..\dist\Klim-Setup-${VERSION}.exe"
InstallDir "$LOCALAPPDATA\Programs\${APP}"
InstallDirRegKey HKCU "Software\${APP}" "InstallDir"
RequestExecutionLevel user
; zlib compresses about ten times faster than lzma here for a slightly larger file.
; The installer is ~1 GB either way; build time matters more than the last 5%.
SetCompressor /SOLID zlib
BrandingText "${APP} ${VERSION}"

VIProductVersion "${VERSION}.0"
VIAddVersionKey "ProductName" "${APP}"
VIAddVersionKey "ProductVersion" "${VERSION}"
VIAddVersionKey "FileDescription" "${APP} installer"
VIAddVersionKey "FileVersion" "${VERSION}.0"
VIAddVersionKey "CompanyName" "${PUBLISHER}"
VIAddVersionKey "LegalCopyright" "${PUBLISHER}"

!define MUI_ICON "..\klim\ui\web\assets\img\klim.ico"
!define MUI_UNICON "..\klim\ui\web\assets\img\klim.ico"
!define MUI_ABORTWARNING
!define MUI_FINISHPAGE_RUN "$INSTDIR\${EXE}"
!define MUI_FINISHPAGE_RUN_TEXT "Start Klim now"

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_LICENSE "..\LICENSES\NOTICE.md"
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

Section "Klim" SecMain
  SectionIn RO
  SetOutPath "$INSTDIR"
  File /r "..\dist\Klim\*.*"

  CreateDirectory "$SMPROGRAMS\Klim"
  CreateShortcut "$SMPROGRAMS\Klim\Klim.lnk" "$INSTDIR\${EXE}" "" "$INSTDIR\${EXE}" 0
  CreateShortcut "$SMPROGRAMS\Klim\Uninstall Klim.lnk" "$INSTDIR\Uninstall.exe"
  CreateShortcut "$DESKTOP\Klim.lnk" "$INSTDIR\${EXE}" "" "$INSTDIR\${EXE}" 0

  WriteUninstaller "$INSTDIR\Uninstall.exe"
  WriteRegStr HKCU "Software\${APP}" "InstallDir" "$INSTDIR"
  WriteRegStr HKCU "Software\${APP}" "Version" "${VERSION}"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APP}" "DisplayName" "${APP}"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APP}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APP}" "Publisher" "${PUBLISHER}"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APP}" "DisplayIcon" "$INSTDIR\${EXE}"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APP}" "UninstallString" "$\"$INSTDIR\Uninstall.exe$\""
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APP}" "InstallLocation" "$INSTDIR"
  WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APP}" "NoModify" 1
  WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APP}" "NoRepair" 1
  ${GetSize} "$INSTDIR" "/S=0K" $0 $1 $2
  IntFmt $0 "0x%08X" $0
  WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APP}" "EstimatedSize" "$0"

  ; The phone page needs an inbound rule, and that one step needs administrator
  ; rights. Declining it shows a warning; the install itself carries on.
  !insertmacro KlimFirewallAdd
SectionEnd

Section "Uninstall"
  ; Remove the rule before the program it points at goes away.
  !insertmacro KlimFirewallRemove
  Delete "$DESKTOP\Klim.lnk"
  Delete "$SMPROGRAMS\Klim\Klim.lnk"
  Delete "$SMPROGRAMS\Klim\Uninstall Klim.lnk"
  RMDir "$SMPROGRAMS\Klim"
  DeleteRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APP}"
  DeleteRegKey HKCU "Software\${APP}"
  RMDir /r "$INSTDIR"
  ; The book, face memory and keys live in %LOCALAPPDATA%\Klim and are kept on purpose.
SectionEnd
