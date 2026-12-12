; Klim - the inbound firewall rule that lets a phone reach the console.
;
; The phone page listens on 0.0.0.0:8710, but Windows drops inbound connections
; until a rule exists. The rule is the one G17 added by hand: inbound, allow,
; TCP 8710, only for Klim.exe, all profiles. Adding or removing it needs
; administrator rights, so a per-user install elevates just these two steps.

!define KLIM_FW_RULE "Klim phone tracking"
!define KLIM_FW_ADD_PS "$PLUGINSDIR\klim-firewall-add.ps1"
!define KLIM_FW_DEL_PS "$PLUGINSDIR\klim-firewall-remove.ps1"

; Writes the script that replaces the rule, so a reinstall never stacks a second
; copy of it. Quoted for PowerShell: program paths may contain spaces.
!macro KlimFirewallWriteAdd
  FileOpen $9 "${KLIM_FW_ADD_PS}" w
  FileWrite $9 "Set-StrictMode -Version Latest$\r$\n"
  FileWrite $9 "Remove-NetFirewallRule -DisplayName '${KLIM_FW_RULE}' -ErrorAction SilentlyContinue$\r$\n"
  FileWrite $9 "New-NetFirewallRule -DisplayName '${KLIM_FW_RULE}' -Description 'Klim phone page, inbound TCP 8710' -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8710 -Program '$INSTDIR\Klim.exe' -Profile Any -Enabled True | Out-Null$\r$\n"
  FileClose $9
!macroend

!macro KlimFirewallWriteRemove
  FileOpen $9 "${KLIM_FW_DEL_PS}" w
  FileWrite $9 "Set-StrictMode -Version Latest$\r$\n"
  FileWrite $9 "Remove-NetFirewallRule -DisplayName '${KLIM_FW_RULE}' -ErrorAction SilentlyContinue$\r$\n"
  FileClose $9
!macroend

; One command line that raises the UAC prompt and waits for the elevated script.
; Start-Process does not quote its arguments, so the script path is quoted here.
!macro KlimFirewallCommand SCRIPT
  !define KLIM_FW_CMD "powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -Command $\"Start-Process -FilePath powershell.exe -Verb RunAs -WindowStyle Hidden -Wait -ArgumentList '-NoProfile -ExecutionPolicy Bypass -File \$\"${SCRIPT}\$\"'$\""
!macroend

!macro KlimFirewallElevate SCRIPT
  !insertmacro KlimFirewallCommand "${SCRIPT}"
  ExecWait "${KLIM_FW_CMD}"
  !undef KLIM_FW_CMD
!macroend

; Adds the rule and checks it landed, so a declined prompt is reported instead of
; leaving a port that no phone can reach.
!macro KlimFirewallAdd
  !insertmacro KlimFirewallWriteAdd
  !insertmacro KlimFirewallElevate "${KLIM_FW_ADD_PS}"
  nsExec::ExecToStack 'netsh advfirewall firewall show rule name=$\"${KLIM_FW_RULE}$\"'
  Pop $0
  Pop $1
  StrCmp $0 "0" +2
    MessageBox MB_ICONEXCLAMATION|MB_OK "Klim could not add its firewall rule, so no phone can open the tracking page.$\r$\n$\r$\nAllow the administrator prompt during the install, or add the rule by hand:$\r$\n$\r$\nnetsh advfirewall firewall add rule name=$\"${KLIM_FW_RULE}$\" dir=in action=allow program=$\"$INSTDIR\Klim.exe$\" protocol=TCP localport=8710 profile=any"
!macroend

!macro KlimFirewallRemove
  !insertmacro KlimFirewallWriteRemove
  !insertmacro KlimFirewallElevate "${KLIM_FW_DEL_PS}"
!macroend
