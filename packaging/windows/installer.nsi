Unicode true
RequestExecutionLevel user
!include "MUI2.nsh"
!include "x64.nsh"
!include "${STAGE}/version.nsh"
!define PRODUCT "FIT Video Overlay"
!define KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\FitVideoOverlay"
Name "${PRODUCT} ${VERSION}"
OutFile "${OUTPUT}"
InstallDir "$LOCALAPPDATA\Programs\FitVideoOverlay"
SetCompressor /SOLID zlib
ShowInstDetails show
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_RUN
!define MUI_FINISHPAGE_RUN_FUNCTION Launch
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Japanese"

Function .onInit
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP "64 ビット版 Windows が必要です。"
    Abort
  ${EndIf}
FunctionEnd

Function Launch
  SetOutPath "$INSTDIR\app"
  Exec '"$INSTDIR\app\pythonw.exe" -B "$INSTDIR\app\fit2mp4_gui.py"'
FunctionEnd

Section
  SetShellVarContext current
  SetOutPath "$INSTDIR\app"
  File /r "${STAGE}/app/*"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  CreateShortcut "$SMPROGRAMS\${PRODUCT}.lnk" "$INSTDIR\app\pythonw.exe" '-B "$INSTDIR\app\fit2mp4_gui.py"'
  WriteRegStr HKCU "${KEY}" "DisplayName" "${PRODUCT}"
  WriteRegStr HKCU "${KEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${KEY}" "DisplayIcon" "$INSTDIR\app\pythonw.exe"
  WriteRegStr HKCU "${KEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${KEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegDWORD HKCU "${KEY}" "NoModify" 1
  WriteRegDWORD HKCU "${KEY}" "NoRepair" 1
SectionEnd

Section "Uninstall"
  SetShellVarContext current
  IfFileExists "$INSTDIR\app\fit2mp4_gui.py" 0 unexpected
  Delete "$INSTDIR\app\python314.dll"
  IfFileExists "$INSTDIR\app\python314.dll" busy
  !include "${STAGE}/remove.nsh"
  Delete "$SMPROGRAMS\${PRODUCT}.lnk"
  DeleteRegKey HKCU "${KEY}"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
  Goto done
  busy:
    MessageBox MB_ICONSTOP "アプリを終了してから再実行してください。" /SD IDOK
    Abort
  unexpected:
    MessageBox MB_ICONSTOP "インストール先を確認できません。" /SD IDOK
    Abort
  done:
SectionEnd
