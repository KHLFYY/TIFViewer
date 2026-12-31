Unicode true
!include "MUI2.nsh"
!include "FileFunc.nsh"
!include "${BUILD_DIR}\version.nsh"

Name "TIFViewer"
OutFile "${OUT_FILE}"
InstallDir "$LOCALAPPDATA\Programs\TIFViewer"
InstallDirRegKey HKCU "Software\TIFViewer" "InstallDir"
RequestExecutionLevel user
SetCompressor /SOLID lzma
SetCompressorDictSize 32
VIProductVersion "1.1.0.0"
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
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_LICENSE "${LICENSE_FILE}"
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "SimpChinese"

Var TestMode
Var ShortcutFolder

Function CreateDesktopLink
  ClearErrors
  CreateShortcut "$ShortcutFolder\TIFViewer.lnk" "$INSTDIR\TIFViewer.exe" "" "$INSTDIR\TIFViewer.exe" 0
FunctionEnd

Function .onInit
  StrCpy $TestMode 0
  ${GetParameters} $R0
  ClearErrors
  ${GetOptions} $R0 "/TESTMODE" $R1
  ${IfNot} ${Errors}
    StrCpy $TestMode 1
  ${EndIf}
FunctionEnd

Section "TIFViewer" SEC_MAIN
  SectionIn RO
  ; Refuse to overwrite an unrelated nonempty directory.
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
    ; Test installs use an isolated folder instead of the real desktop.
    StrCpy $ShortcutFolder "$INSTDIR"
    Call CreateDesktopLink
  ${Else}
    WriteRegStr HKCU "Software\TIFViewer" "InstallDir" "$INSTDIR"
    WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\TIFViewer" "DisplayName" "TIFViewer"
    WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\TIFViewer" "DisplayVersion" "${APP_VERSION}"
    WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\TIFViewer" "Publisher" "Zhao Guihang/KHLFYY"
    WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\TIFViewer" "DisplayIcon" "$INSTDIR\TIFViewer.exe"
    WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\TIFViewer" "UninstallString" '"$INSTDIR\Uninstall.exe"'
    WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\TIFViewer" "NoModify" 1
    WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\TIFViewer" "NoRepair" 1
    CreateDirectory "$SMPROGRAMS\TIFViewer"
    CreateShortcut "$SMPROGRAMS\TIFViewer\TIFViewer.lnk" "$INSTDIR\TIFViewer.exe"
    CreateShortcut "$SMPROGRAMS\TIFViewer\卸载.lnk" "$INSTDIR\Uninstall.exe"
    StrCpy $ShortcutFolder "$DESKTOP"
    Call CreateDesktopLink
    ${IfNot} ${Errors}
      WriteRegDWORD HKCU "Software\TIFViewer" "DesktopShortcut" 1
    ${Else}
      MessageBox MB_ICONEXCLAMATION "无法创建桌面快捷方式，可从开始菜单启动 TIFViewer。" /SD IDOK
    ${EndIf}
  ${EndIf}
SectionEnd

Section "Uninstall"
  IfFileExists "$INSTDIR\.tifviewer-test" test_uninstall normal_uninstall
  normal_uninstall:
    ReadRegDWORD $0 HKCU "Software\TIFViewer" "DesktopShortcut"
    ${If} $0 == 1
      Delete "$DESKTOP\TIFViewer.lnk"
    ${EndIf}
    Delete "$SMPROGRAMS\TIFViewer\TIFViewer.lnk"
    Delete "$SMPROGRAMS\TIFViewer\卸载.lnk"
    RMDir "$SMPROGRAMS\TIFViewer"
    DeleteRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\TIFViewer"
    DeleteRegKey HKCU "Software\TIFViewer"
  test_uninstall:
    IfFileExists "$INSTDIR\.tifviewer-test" 0 +2
      Delete "$INSTDIR\TIFViewer.lnk"
    Delete "$INSTDIR\.tifviewer-test"
    Delete "$INSTDIR\.tifviewer-install"
    !include "${BUILD_DIR}\uninstall-files.nsh"
    Delete "$INSTDIR\Uninstall.exe"
    RMDir "$INSTDIR"
SectionEnd
