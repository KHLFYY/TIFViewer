Unicode true
!include "MUI2.nsh"
!include "FileFunc.nsh"
!include "LogicLib.nsh"
!include "nsDialogs.nsh"
!include "WinMessages.nsh"
!include "x64.nsh"
!include "${BUILD_DIR}\version.nsh"

Name "TIFViewer"
OutFile "${OUT_FILE}"
InstallDir "$LOCALAPPDATA\Programs\TIFViewer"
RequestExecutionLevel user
SetCompressor /SOLID lzma
SetCompressorDictSize 32
VIProductVersion "1.2.0.0"
VIAddVersionKey "ProductName" "TIFViewer"
VIAddVersionKey "FileDescription" "TIFViewer Setup"
VIAddVersionKey "FileVersion" "${APP_VERSION}"
VIAddVersionKey "ProductVersion" "${APP_VERSION}"
VIAddVersionKey "CompanyName" "Zhao Guihang/KHLFYY"
VIAddVersionKey "LegalCopyright" "Copyright 2026 Zhao Guihang/KHLFYY"
Icon "${ICON_FILE}"
UninstallIcon "${ICON_FILE}"

!define MUI_ABORTWARNING
!define MUI_ICON "${ICON_FILE}"
!define MUI_UNICON "${ICON_FILE}"
!define MUI_FINISHPAGE_RUN "$INSTDIR\TIFViewer.exe"
!define MUI_FINISHPAGE_RUN_FUNCTION LaunchApp
!define MUI_PAGE_CUSTOMFUNCTION_PRE SkipMachineWelcome
!insertmacro MUI_PAGE_WELCOME
Page custom ScopePage ScopeLeave
!insertmacro MUI_PAGE_LICENSE "${LICENSE_FILE}"
!insertmacro MUI_PAGE_DIRECTORY
Page custom OptionsPage OptionsLeave
!insertmacro MUI_PAGE_INSTFILES
!define MUI_PAGE_CUSTOMFUNCTION_LEAVE FinishLeave
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "SimpChinese"

Var TestMode
Var Machine
Var UserRadio
Var MachineRadio
Var SettingsCheck
Var ShortcutCheck
Var OpenSettings
Var MakeShortcut

Function .onInit
  ${If} ${RunningX64}
    SetRegView 64
  ${EndIf}
  StrCpy $TestMode 0
  StrCpy $Machine 0
  StrCpy $OpenSettings 1
  StrCpy $MakeShortcut 1
  ${GetParameters} $R0
  ClearErrors
  ${GetOptions} $R0 "/TESTMODE" $R1
  ${IfNot} ${Errors}
    StrCpy $TestMode 1
  ${EndIf}
  ClearErrors
  ${GetOptions} $R0 "/ALLUSERS" $R1
  ${IfNot} ${Errors}
    UserInfo::GetAccountType
    Pop $0
    ${If} $0 != "Admin"
      MessageBox MB_ICONSTOP "为所有用户安装需要管理员权限。" /SD IDOK
      Abort
    ${EndIf}
    StrCpy $Machine 1
    SetShellVarContext all
    StrCpy $INSTDIR "$PROGRAMFILES32\TIFViewer"
    ReadRegStr $0 HKLM "Software\TIFViewer" "InstallDir"
    ${If} $0 != ""
      StrCpy $INSTDIR $0
    ${EndIf}
    Return
  ${EndIf}
  SetShellVarContext current
  ReadRegStr $0 HKCU "Software\TIFViewer" "InstallDir"
  ${If} $0 != ""
    StrCpy $INSTDIR $0
  ${EndIf}
FunctionEnd

Function SkipMachineWelcome
  ${If} $Machine == 1
    Abort
  ${EndIf}
FunctionEnd

Function ScopePage
  ${If} $Machine == 1
  ${OrIf} $TestMode == 1
    Abort
  ${EndIf}
  !insertmacro MUI_HEADER_TEXT "选择安装范围" "请选择 TIFViewer 的安装范围。"
  nsDialogs::Create 1018
  Pop $0
  ${If} $0 == error
    Abort
  ${EndIf}
  ${NSD_CreateRadioButton} 0 12u 100% 16u "仅为我安装（无需管理员权限）"
  Pop $UserRadio
  ${NSD_Check} $UserRadio
  ${NSD_CreateRadioButton} 0 38u 100% 16u "为所有用户安装（需要管理员权限）"
  Pop $MachineRadio
  nsDialogs::Show
FunctionEnd

Function ScopeLeave
  ${NSD_GetState} $MachineRadio $0
  ${If} $0 == ${BST_CHECKED}
    ClearErrors
    ExecShell "runas" "$EXEPATH" "/ALLUSERS" SW_SHOWNORMAL
    ${If} ${Errors}
      MessageBox MB_ICONEXCLAMATION "未获得管理员权限。您可以选择仅为我安装。"
      Abort
    ${EndIf}
    Quit
  ${EndIf}
FunctionEnd

Function OptionsPage
  ${If} $TestMode == 1
    Abort
  ${EndIf}
  !insertmacro MUI_HEADER_TEXT "安装选项" "选择安装完成后的操作。"
  nsDialogs::Create 1018
  Pop $0
  ${If} $0 == error
    Abort
  ${EndIf}
  ${NSD_CreateCheckbox} 0 12u 100% 16u "设置 TIF 默认打开方式"
  Pop $SettingsCheck
  ${If} $OpenSettings == 1
    ${NSD_Check} $SettingsCheck
  ${EndIf}
  ${NSD_CreateLabel} 14u 30u 95% 22u "安装后打开 Windows 设置，由您确认 .tif 和 .tiff 的默认应用。"
  Pop $0
  ${NSD_CreateCheckbox} 0 58u 100% 16u "创建桌面快捷方式"
  Pop $ShortcutCheck
  ${If} $MakeShortcut == 1
    ${NSD_Check} $ShortcutCheck
  ${EndIf}
  nsDialogs::Show
FunctionEnd

Function OptionsLeave
  ${NSD_GetState} $SettingsCheck $OpenSettings
  ${NSD_GetState} $ShortcutCheck $MakeShortcut
FunctionEnd

Function FinishLeave
  ${If} $OpenSettings == 1
  ${AndIf} $TestMode != 1
    ; Explorer opens Settings in the interactive user's shell.
    ExecShell "open" "$WINDIR\explorer.exe" "ms-settings:defaultapps" SW_SHOWNORMAL
  ${EndIf}
FunctionEnd

Function LaunchApp
  ${If} $Machine == 1
    ; Delegate to the interactive shell so the viewer runs unelevated.
    ExecShell "open" "$WINDIR\explorer.exe" '$\"$INSTDIR\TIFViewer.exe$\"' SW_SHOWNORMAL
  ${Else}
    Exec '"$INSTDIR\TIFViewer.exe"'
  ${EndIf}
FunctionEnd

Section "TIFViewer" SEC_MAIN
  SectionIn RO
  IfFileExists "$INSTDIR\.tifviewer-install" directory_ok
  IfFileExists "$INSTDIR\*.*" 0 directory_ok
  FindFirst $0 $1 "$INSTDIR\*"
  directory_check:
    StrCmp $1 "" directory_empty
    StrCmp $1 "." directory_next
    StrCmp $1 ".." directory_next
    FindClose $0
    MessageBox MB_ICONSTOP "请选择空文件夹或已有的 TIFViewer 安装目录。" /SD IDOK
    Abort
  directory_next:
    FindNext $0 $1
    Goto directory_check
  directory_empty:
    FindClose $0
  directory_ok:
  SetOutPath "$INSTDIR"
  SetOverwrite on
  File /r "${APP_DIR}\*"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  FileOpen $0 "$INSTDIR\.tifviewer-install" w
  FileClose $0
  ${If} $TestMode == 1
    FileOpen $0 "$INSTDIR\.tifviewer-test" w
    FileClose $0
    CreateShortcut "$INSTDIR\TIFViewer.lnk" "$INSTDIR\TIFViewer.exe"
    Return
  ${EndIf}
  ${If} $Machine == 1
    FileOpen $0 "$INSTDIR\.tifviewer-machine" w
    FileClose $0
  ${EndIf}
  WriteRegStr SHCTX "Software\TIFViewer" "InstallDir" "$INSTDIR"
  WriteRegStr SHCTX "Software\Microsoft\Windows\CurrentVersion\Uninstall\TIFViewer" "DisplayName" "TIFViewer"
  WriteRegStr SHCTX "Software\Microsoft\Windows\CurrentVersion\Uninstall\TIFViewer" "DisplayVersion" "${APP_VERSION}"
  WriteRegStr SHCTX "Software\Microsoft\Windows\CurrentVersion\Uninstall\TIFViewer" "Publisher" "Zhao Guihang/KHLFYY"
  WriteRegStr SHCTX "Software\Microsoft\Windows\CurrentVersion\Uninstall\TIFViewer" "DisplayIcon" "$INSTDIR\TIFViewer.exe"
  WriteRegStr SHCTX "Software\Microsoft\Windows\CurrentVersion\Uninstall\TIFViewer" "UninstallString" '$\"$INSTDIR\Uninstall.exe$\"'
  WriteRegDWORD SHCTX "Software\Microsoft\Windows\CurrentVersion\Uninstall\TIFViewer" "NoModify" 1
  WriteRegDWORD SHCTX "Software\Microsoft\Windows\CurrentVersion\Uninstall\TIFViewer" "NoRepair" 1
  CreateDirectory "$SMPROGRAMS\TIFViewer"
  CreateShortcut "$SMPROGRAMS\TIFViewer\TIFViewer.lnk" "$INSTDIR\TIFViewer.exe"
  CreateShortcut "$SMPROGRAMS\TIFViewer\卸载.lnk" "$INSTDIR\Uninstall.exe"
  ${If} $MakeShortcut == 1
    ClearErrors
    CreateShortcut "$DESKTOP\TIFViewer.lnk" "$INSTDIR\TIFViewer.exe" "" "$INSTDIR\TIFViewer.exe" 0
    ${IfNot} ${Errors}
      WriteRegDWORD SHCTX "Software\TIFViewer" "DesktopShortcut" 1
    ${Else}
      MessageBox MB_ICONEXCLAMATION "无法创建桌面快捷方式。" /SD IDOK
    ${EndIf}
  ${EndIf}
  ; Register as a candidate. Windows retains control of the user's default.
  WriteRegStr SHCTX "Software\Classes\TIFViewer.Tiff" "" "TIF 图纸"
  WriteRegStr SHCTX "Software\Classes\TIFViewer.Tiff\DefaultIcon" "" "$INSTDIR\TIFViewer.exe,0"
  WriteRegStr SHCTX "Software\Classes\TIFViewer.Tiff\shell\open\command" "" '$\"$INSTDIR\TIFViewer.exe$\" $\"%1$\"'
  WriteRegStr SHCTX "Software\Classes\.tif\OpenWithProgids" "TIFViewer.Tiff" ""
  WriteRegStr SHCTX "Software\Classes\.tiff\OpenWithProgids" "TIFViewer.Tiff" ""
  WriteRegStr SHCTX "Software\TIFViewer\Capabilities" "ApplicationName" "TIFViewer"
  WriteRegStr SHCTX "Software\TIFViewer\Capabilities" "ApplicationDescription" "轻量的 TIF 图纸查看器"
  WriteRegStr SHCTX "Software\TIFViewer\Capabilities\FileAssociations" ".tif" "TIFViewer.Tiff"
  WriteRegStr SHCTX "Software\TIFViewer\Capabilities\FileAssociations" ".tiff" "TIFViewer.Tiff"
  WriteRegStr SHCTX "Software\RegisteredApplications" "TIFViewer" "Software\TIFViewer\Capabilities"
  System::Call 'shell32::SHChangeNotify(i 0x08000000, i 0, p 0, p 0)'
SectionEnd

Function un.onInit
  ${If} ${RunningX64}
    SetRegView 64
  ${EndIf}
  IfFileExists "$INSTDIR\.tifviewer-machine" 0 current
  UserInfo::GetAccountType
  Pop $0
  ${If} $0 != "Admin"
    ClearErrors
    ExecShell "runas" "$INSTDIR\Uninstall.exe" "" SW_SHOWNORMAL
    ${If} ${Errors}
      MessageBox MB_ICONEXCLAMATION "未获得管理员权限，无法卸载所有用户的安装。"
    ${EndIf}
    Abort
  ${EndIf}
  SetShellVarContext all
  Return
  current:
  SetShellVarContext current
FunctionEnd

Section "Uninstall"
  IfFileExists "$INSTDIR\.tifviewer-test" test_uninstall normal_uninstall
  normal_uninstall:
    ClearErrors
    ReadRegDWORD $0 SHCTX "Software\TIFViewer" "DesktopShortcut"
    ${IfNot} ${Errors}
    ${AndIf} $0 == 1
      Delete "$DESKTOP\TIFViewer.lnk"
    ${EndIf}
    Delete "$SMPROGRAMS\TIFViewer\TIFViewer.lnk"
    Delete "$SMPROGRAMS\TIFViewer\卸载.lnk"
    RMDir "$SMPROGRAMS\TIFViewer"
    DeleteRegValue SHCTX "Software\Classes\.tif\OpenWithProgids" "TIFViewer.Tiff"
    DeleteRegValue SHCTX "Software\Classes\.tiff\OpenWithProgids" "TIFViewer.Tiff"
    DeleteRegKey SHCTX "Software\Classes\TIFViewer.Tiff"
    DeleteRegValue SHCTX "Software\RegisteredApplications" "TIFViewer"
    DeleteRegKey SHCTX "Software\Microsoft\Windows\CurrentVersion\Uninstall\TIFViewer"
    DeleteRegKey SHCTX "Software\TIFViewer"
    System::Call 'shell32::SHChangeNotify(i 0x08000000, i 0, p 0, p 0)'
  test_uninstall:
    IfFileExists "$INSTDIR\.tifviewer-test" 0 +2
      Delete "$INSTDIR\TIFViewer.lnk"
    Delete "$INSTDIR\.tifviewer-test"
    Delete "$INSTDIR\.tifviewer-machine"
    Delete "$INSTDIR\.tifviewer-install"
    !include "${BUILD_DIR}\uninstall-files.nsh"
    Delete "$INSTDIR\Uninstall.exe"
    RMDir "$INSTDIR"
SectionEnd
