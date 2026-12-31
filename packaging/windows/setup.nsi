Unicode true
RequestExecutionLevel user
ManifestSupportedOS all
SetCompressor /SOLID lzma
Name "rt-PDF"
OutFile "rt-PDF-Setup.exe"
InstallDir "$LOCALAPPDATA\Programs\rt-PDF"
BrandingText "rt-PDF ${VERSION}"

!include "MUI2.nsh"
!include "x64.nsh"
!include "WinVer.nsh"
!define UNINSTALL_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\rt-PDF"
!define READER "$INSTDIR\app\rt-PDF.exe"
!define MUI_ICON "logo.ico"
!define MUI_UNICON "logo.ico"
!define MUI_ABORTWARNING
!define MUI_FINISHPAGE_RUN "${READER}"
!define MUI_FINISHPAGE_RUN_TEXT "Open rt-PDF"
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

VIProductVersion "${VERSION}.0"
VIAddVersionKey "ProductName" "rt-PDF"
VIAddVersionKey "FileDescription" "rt-PDF Setup"
VIAddVersionKey "LegalCopyright" "rt-PDF contributors"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "ProductVersion" "${VERSION}"

!macro CheckClosed
    IfFileExists "${READER}" 0 ready
    ClearErrors
    FileOpen $0 "${READER}" a
    IfErrors locked
    FileClose $0
    Goto ready
    locked:
    MessageBox MB_ICONSTOP "Close rt-PDF and try again." /SD IDOK
    Abort
    ready:
!macroend

Function .onInit
    ${IfNot} ${AtLeastWin10}
    ${OrIfNot} ${RunningX64}
        MessageBox MB_ICONSTOP "rt-PDF requires Windows 10 or later (64-bit)." /SD IDOK
        Abort
    ${EndIf}
    SetRegView 64
    !insertmacro CheckClosed
FunctionEnd

Section "rt-PDF and Start menu shortcut" Main
    SectionIn RO
    SetOutPath "$INSTDIR\app"
    File /r "app\*"
    WriteUninstaller "$INSTDIR\Uninstall.exe"
    CreateShortcut "$SMPROGRAMS\rt-PDF.lnk" "${READER}"
    WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayName" "rt-PDF"
    WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayVersion" "${VERSION}"
    WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayIcon" "${READER}"
    WriteRegStr HKCU "${UNINSTALL_KEY}" "InstallLocation" "$INSTDIR"
    WriteRegStr HKCU "${UNINSTALL_KEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
    WriteRegStr HKCU "${UNINSTALL_KEY}" "QuietUninstallString" '"$INSTDIR\Uninstall.exe" /S'
    WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoModify" 1
    WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoRepair" 1
    ; Offer Open with without replacing the user's PDF default.
    WriteRegStr HKCU "Software\Classes\rt-PDF.Document" "" "PDF document"
    WriteRegStr HKCU "Software\Classes\rt-PDF.Document\DefaultIcon" "" '"${READER}",0'
    WriteRegStr HKCU "Software\Classes\rt-PDF.Document\shell\open\command" "" '"${READER}" "%1"'
    WriteRegStr HKCU "Software\Classes\.pdf\OpenWithProgids" "rt-PDF.Document" ""
    System::Call 'shell32::SHChangeNotify(i 0x08000000, i 0, p 0, p 0)'
SectionEnd

Section /o "Desktop shortcut" Desktop
    CreateShortcut "$DESKTOP\rt-PDF.lnk" "${READER}"
SectionEnd

Function un.onInit
    SetRegView 64
    !insertmacro CheckClosed
FunctionEnd

Section "Uninstall"
    Delete "$SMPROGRAMS\rt-PDF.lnk"
    Delete "$DESKTOP\rt-PDF.lnk"
    DeleteRegValue HKCU "Software\Classes\.pdf\OpenWithProgids" "rt-PDF.Document"
    DeleteRegKey HKCU "Software\Classes\rt-PDF.Document"
    DeleteRegKey HKCU "${UNINSTALL_KEY}"
    System::Call 'shell32::SHChangeNotify(i 0x08000000, i 0, p 0, p 0)'
    !include "remove.nsh"
    RMDir "$INSTDIR\app"
    Delete "$INSTDIR\Uninstall.exe"
    RMDir "$INSTDIR"
SectionEnd
