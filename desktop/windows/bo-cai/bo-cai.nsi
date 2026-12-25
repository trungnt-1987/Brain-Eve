; SPDX-License-Identifier: MIT
; Copyright 2026 Ngô Thành Trung and Eve One contributors
; The setup of EveBrain for Windows (ADR 0029), for NSIS 3.12. bo-cai.ps1 calls it with:
;   /DAPP=<unpacked program>  /DOUT=<setup file>  /DVERSION=0.1.33  /DLONGEST=<longest path in APP>
;   /DNEED_MB=<size of APP>  /DTEXTS=<folder with the terms in UTF-16>
;   /DFOLDERS=<thu-muc.exe: what Windows' folders need and NSIS cannot do>
;
; Everything belongs to the user who runs it: no administrator, nothing outside the two chosen
; folders, the Start menu and HKEY_CURRENT_USER, but for Microsoft's WebView2 where Windows does
; not have it. That one stays when EveBrain is removed, and 0 is the answer also when it could not
; be fetched: EveBrain offers it again. The new program is unpacked beside the old one
; and the two change places by a rename, so a setup that is cut short leaves a working EveBrain.
;
; Program folder:  app  the program,  moi  a new one while it is unpacked,  cu  the old one until it
; is deleted. The folder around them is closed to other accounts before anything is put in it and
; stays while they change places: nobody else can ever stand in for one of them.
;
; /S /UPDATE [/TRAY] [/NIGHT]   an update started by EveBrain itself, which opens again. Only new
;                      terms are asked about; with /NIGHT nobody is there and it ends with 4
; /S /ACCEPT [/DATA=<folder>] [/D=<folder>]   installs without a window; /ACCEPT agrees to the terms
; Exit codes: 0 done, 1 cancelled, 2 failed, 3 not this Windows, 4 terms not accepted, 5 in use,
; 6 no room. An update that had closed EveBrain leaves the code in the registry ("UpdateCode").

Unicode true
!define NAME "EveBrain"
!define AUTHOR "Ngô Thành Trung"
!define EMAIL "info@eveone.vn"
!define SITE "https://eveone.vn"
!define RIGHTS "© 2026 ${AUTHOR}"
!define EXE "EveBrain.exe"
!define KEY "Software\EveBrain"
!define UNKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\EveBrain"
!define RUNKEY "Software\Microsoft\Windows\CurrentVersion\Run"
!define SENDER "Software\Classes\AppUserModelId\EveOne.EveBrain"
!define SCHEME "Software\Classes\evebrain"
; Raise it when dieu-khoan.*.txt says something new: an update then shows the terms again.
!ifndef TERMS
  !define TERMS 1
!endif

; Left over when the program is in place, in MB: Eve wants 1024 to start (MIN_FREE_MB in start.py).
!define SPARE_MB 1600
!define /math ROOM_MB ${NEED_MB} + ${SPARE_MB}
; Says that a folder is one of ours.
!define MARK ".evebrain"

Name "${NAME}"
Caption "${NAME} ${VERSION}"
BrandingText "${NAME} ${RIGHTS}"
OutFile "${OUT}"
RequestExecutionLevel user
ManifestDPIAware true
!ifdef QUICK
  SetCompressor zlib
!else
  SetCompressor lzma
!endif
SetDatablockOptimize on
AllowSkipFiles off
AutoCloseWindow true
ShowInstDetails nevershow
ShowUninstDetails nevershow
SetFont "Segoe UI" 9

VIProductVersion "${VERSION}.0"
VIFileVersion "${VERSION}.0"
!macro Info Lang
  VIAddVersionKey /LANG=${Lang} "ProductName" "${NAME}"
  VIAddVersionKey /LANG=${Lang} "ProductVersion" "${VERSION}"
  VIAddVersionKey /LANG=${Lang} "FileVersion" "${VERSION}"
  VIAddVersionKey /LANG=${Lang} "FileDescription" "${NAME} Setup"
  VIAddVersionKey /LANG=${Lang} "CompanyName" "${AUTHOR}"
  VIAddVersionKey /LANG=${Lang} "LegalCopyright" "${RIGHTS}"
  VIAddVersionKey /LANG=${Lang} "Comments" "${EMAIL}, ${SITE}"
!macroend

!include MUI2.nsh
!include nsDialogs.nsh
!include LogicLib.nsh
!include WinVer.nsh
!include x64.nsh
!include FileFunc.nsh

!define MUI_ICON "..\vo\icons\icon.ico"
!define MUI_UNICON "..\vo\icons\icon.ico"

Var Lang ; vi or en
Var Updating
Var Tray
Var Night
Var Code ; why it does not go on
Var Loose ; a folder above one of the two is open to other accounts
Var Stopped ; the old EveBrain was asked to end
Var LooseDisk
Var Second ; the chosen folder holds another EveBrain than the one Windows knows
Var Agreed
Var AgreedNow ; in this very run, not with an earlier version
Var Data ; the data folder
Var DataFixed ; there is data already: it stays where it is
Var Old ; where the program is now, or empty
Var WantShortcut
Var WantClaude ; Eve fetches Claude Code when it runs first
Var WantRun
Var NeedText
Var Dialog
Var Big ; fonts
Var Bold
Var Title
Var Sub
Var Intro
Var Box
Var Tick
Var Vi
Var En
Var LabelA
Var LabelB
Var FieldA
Var FieldB
Var BrowseA
Var BrowseB
Var HintA
Var HintB
Var Redraw ; the function that writes the open page anew

!include chu.nsh
!insertmacro WordsFunction ""
!insertmacro WordsFunction "un."

; Pages that use the whole window, with the helpers of Modern UI for its first and last page.
!define MUI_PAGE_UNINSTALLER_PREFIX ""
!define MUI_PAGE_UNINSTALLER_FUNCPREFIX ""
!insertmacro MUI_PAGE_FUNCTION_FULLWINDOW
!undef MUI_PAGE_UNINSTALLER_PREFIX
!undef MUI_PAGE_UNINSTALLER_FUNCPREFIX
!define MUI_PAGE_UNINSTALLER_PREFIX "UN"
!define MUI_PAGE_UNINSTALLER_FUNCPREFIX "un."
!insertmacro MUI_PAGE_FUNCTION_FULLWINDOW
!undef MUI_PAGE_UNINSTALLER_PREFIX
!undef MUI_PAGE_UNINSTALLER_FUNCPREFIX

Page custom WelcomePage WelcomeLeave
Page custom FolderPage FolderLeave
!define MUI_PAGE_CUSTOMFUNCTION_SHOW WorkingShow
!define MUI_PAGE_HEADER_TEXT "$W_Working"
!define MUI_PAGE_HEADER_SUBTEXT "$W_WorkingSub"
!define MUI_INSTFILESPAGE_FINISHHEADER_TEXT "$W_Working"
!define MUI_INSTFILESPAGE_FINISHHEADER_SUBTEXT "$W_WorkingSub"
!define MUI_INSTFILESPAGE_ABORTHEADER_TEXT "$W_Working"
!define MUI_INSTFILESPAGE_ABORTHEADER_SUBTEXT "$W_Failed"
!insertmacro MUI_PAGE_INSTFILES
Page custom DonePage DoneLeave

UninstPage custom un.AskPage
!define MUI_PAGE_CUSTOMFUNCTION_SHOW un.WorkingShow
!define MUI_PAGE_HEADER_TEXT "$W_Removing"
!define MUI_PAGE_HEADER_SUBTEXT " "
!define MUI_UNINSTFILESPAGE_FINISHHEADER_TEXT "$W_Removing"
!define MUI_UNINSTFILESPAGE_FINISHHEADER_SUBTEXT " "
!insertmacro MUI_UNPAGE_INSTFILES
UninstPage custom un.DonePage

; Only for the few messages of NSIS itself, such as a file that cannot be written.
!insertmacro MUI_LANGUAGE "Vietnamese"
!insertmacro MUI_LANGUAGE "English"
!insertmacro Info ${LANG_VIETNAMESE}
!insertmacro Info ${LANG_ENGLISH}

; -- small tools ----------------------------------------------------------------------------------

!macro Shared Un
  Function ${Un}SetLanguage
    IntOp $R8 ${ROOM_MB} * 10
    IntOp $R8 $R8 / 1024
    IntOp $R9 $R8 % 10
    IntOp $R8 $R8 / 10
    StrCpy $NeedText "$R8,$R9"
    ${If} $Lang == "en"
      StrCpy $NeedText "$R8.$R9"
      StrCpy $LANGUAGE ${LANG_ENGLISH}
    ${Else}
      StrCpy $LANGUAGE ${LANG_VIETNAMESE}
    ${EndIf}
    Call ${Un}Words
  FunctionEnd

  ; The three buttons below every page: Back in $0, Next in $1, Cancel.
  Function ${Un}Buttons
    GetDlgItem $2 $HWNDPARENT 3
    SendMessage $2 ${WM_SETTEXT} 0 "STR:$0"
    GetDlgItem $2 $HWNDPARENT 1
    SendMessage $2 ${WM_SETTEXT} 0 "STR:$1"
    GetDlgItem $2 $HWNDPARENT 2
    SendMessage $2 ${WM_SETTEXT} 0 "STR:$W_Cancel"
  FunctionEnd

  Function ${Un}Fonts
    ${If} $Big == ""
      CreateFont $Big "Segoe UI" 15 600
      CreateFont $Bold "Segoe UI" 9 600
    ${EndIf}
  FunctionEnd

  ; thu-muc.exe: the word $R8 for the folder $0. $R9 is its exit code.
  Function ${Un}Folder
    nsExec::Exec '"$PLUGINSDIR\thu-muc.exe" $R8 "$0"'
    Pop $R9
  FunctionEnd

  ; Move the folder $0 to $1, waiting up to $2 half seconds for whoever still uses it.
  ; Leaves the error flag set when it did not work.
  Function ${Un}MoveFolder
    ${Do}
      ; Windows lets a folder be renamed under a running program, but not a running program be
      ; opened for writing: so the window and the server of the old EveBrain have ended first.
      ClearErrors
      ${If} ${FileExists} "$0\${EXE}"
        FileOpen $3 "$0\${EXE}" a
        FileClose $3
      ${EndIf}
      ${If} ${FileExists} "$0\python\python.exe"
        FileOpen $3 "$0\python\python.exe" a
        FileClose $3
      ${EndIf}
      ${IfNot} ${Errors}
        Rename "$0" "$1"
        ${IfNot} ${Errors}
          Return
        ${EndIf}
      ${EndIf}
      IntOp $2 $2 - 1
      Sleep 500
    ${LoopUntil} $2 <= 0
    SetErrors
  FunctionEnd

  ; Give up the folder $0. While a program is left in it, also part of one that a virus scanner
  ; holds, the mark stays: the next setup knows the folder by it.
  Function ${Un}LeaveFolder
    ${IfNot} ${FileExists} "$0\app\*.*"
    ${AndIfNot} ${FileExists} "$0\moi\*.*"
    ${AndIfNot} ${FileExists} "$0\cu\*.*"
      !insertmacro Folder "${Un}" remove "$0\claude-code"
      ${IfNot} ${FileExists} "$0\claude-code\*.*"
        Delete "$0\${MARK}"
        RMDir "$0"
      ${EndIf}
    ${EndIf}
  FunctionEnd
!macroend
!macro Folder Un Word Path
  Push $0
  StrCpy $0 "${Path}"
  StrCpy $R8 "${Word}"
  Call ${Un}Folder
  Pop $0
!macroend
!insertmacro Shared ""
!insertmacro Shared "un."

; White background, as on every page here ("transparent" leaves check boxes grey).
!macro Paint Control Color
  SetCtlColors ${Control} "${Color}" 0xFFFFFF
!macroend

Function CreatePage
  nsDialogs::Create 1044
  Pop $Dialog
  SetCtlColors $Dialog "" 0xFFFFFF
  Call Fonts
FunctionEnd

; "Tiếng Việt" and "English" at the top right of a page.
Function CreateLanguage
  ${NSD_CreateRadioButton} 222u 11u 48u 11u "Tiếng Việt"
  Pop $Vi
  ${NSD_AddStyle} $Vi ${WS_GROUP}
  ${NSD_CreateRadioButton} 274u 11u 44u 11u "English"
  Pop $En
  !insertmacro Paint $Vi 0x172033
  !insertmacro Paint $En 0x172033
  ${If} $Lang == "en"
    ${NSD_Check} $En
  ${Else}
    ${NSD_Check} $Vi
  ${EndIf}
  ${NSD_OnClick} $Vi LanguageChanged
  ${NSD_OnClick} $En LanguageChanged
FunctionEnd

Function LanguageChanged
  Pop $0
  ${NSD_GetState} $En $0
  StrCpy $1 "vi"
  ${If} $0 == ${BST_CHECKED}
    StrCpy $1 "en"
  ${EndIf}
  ${If} $1 != $Lang
    StrCpy $Lang $1
    Call SetLanguage
    Call $Redraw
  ${EndIf}
FunctionEnd

Function OpenMail
  Pop $0
  ExecShell "open" "mailto:${EMAIL}"
FunctionEnd
Function OpenSite
  Pop $0
  ExecShell "open" "${SITE}"
FunctionEnd

; The line that says whose program this is, at the foot of a page: $0 is how far down.
Function CreateRights
  ${NSD_CreateLabel} 14u $0 138u 10u "${NAME} ${RIGHTS}"
  Pop $1
  !insertmacro Paint $1 0x5A6780
  ${NSD_CreateLink} 186u $0 60u 10u "${EMAIL}"
  Pop $1
  SetCtlColors $1 0x1D5BD8 0xFFFFFF
  ${NSD_OnClick} $1 OpenMail
  ${NSD_CreateLink} 252u $0 66u 10u "${SITE}"
  Pop $1
  SetCtlColors $1 0x1D5BD8 0xFFFFFF
  ${NSD_OnClick} $1 OpenSite
FunctionEnd

; -- page 1: what it is, the terms ----------------------------------------------------------------

; Fill the box with the terms: longer than an NSIS text may be, so Windows reads the file (UTF-16).
Function ShowTerms
  System::Call 'kernel32::CreateFileW(w "$PLUGINSDIR\$Lang.txt", i 0x80000000, i 1, p 0, i 3, i 0, p 0) p .r1'
  System::Call 'kernel32::GetFileSize(p r1, p 0) i .r2'
  ${If} $2 > 2
    IntOp $3 $2 + 2
    System::Alloc $3
    Pop $4
    System::Call 'kernel32::ReadFile(p r1, p r4, i r2, *i .r5, p 0)'
    IntOp $5 $4 + 2 ; after the byte order mark
    System::Call 'user32::SetWindowTextW(p $Box, p r5)'
    System::Free $4
  ${EndIf}
  System::Call 'kernel32::CloseHandle(p r1)'
FunctionEnd

Function WelcomePage
  ${If} $Updating == 1
  ${AndIf} $Agreed == 1
    Abort ; an update asks only when the terms changed
  ${EndIf}
  Call CreatePage
  ${NSD_CreateIcon} 14u 9u 21u 20u ""
  Pop $0
  ${NSD_SetIcon} $0 "$PLUGINSDIR\icon.ico" $1
  ${NSD_CreateLabel} 42u 8u 170u 15u "${NAME}"
  Pop $Title
  SendMessage $Title ${WM_SETFONT} $Big 0
  !insertmacro Paint $Title 0x172033
  ${NSD_CreateLabel} 42u 24u 270u 10u ""
  Pop $Sub
  !insertmacro Paint $Sub 0x5A6780
  Call CreateLanguage
  ${NSD_CreateLabel} 14u 38u 304u 19u ""
  Pop $Intro
  !insertmacro Paint $Intro 0x172033
  nsDialogs::CreateControl EDIT ${DEFAULT_STYLES}|${WS_TABSTOP}|${WS_VSCROLL}|${ES_MULTILINE}|${ES_READONLY}|${ES_WANTRETURN} ${WS_EX_CLIENTEDGE} 14u 60u 304u 96u ""
  Pop $Box
  SetCtlColors $Box 0x172033 0xFFFFFF
  ${NSD_CreateCheckBox} 14u 161u 304u 11u ""
  Pop $Tick
  !insertmacro Paint $Tick 0x172033
  SendMessage $Tick ${WM_SETFONT} $Bold 0
  ${NSD_OnClick} $Tick Ticked
  ${If} $Agreed == 1
    ${NSD_Check} $Tick
  ${EndIf}
  StrCpy $0 "178u"
  Call CreateRights
  GetFunctionAddress $Redraw WelcomeText
  Call WelcomeText
  Call muiPageLoadFullWindow
  nsDialogs::Show
  Call muiPageUnloadFullWindow
FunctionEnd

Function WelcomeText
  ${NSD_SetText} $Sub "$W_Version. $W_By"
  ${If} $Updating == 1
    ${NSD_SetText} $Intro "$W_NewTerms"
  ${Else}
    ${NSD_SetText} $Intro "$W_Intro"
  ${EndIf}
  ${NSD_SetText} $Tick "$W_Agree"
  Call ShowTerms
  StrCpy $0 "$W_Back"
  StrCpy $1 "$W_Next"
  ${If} $Updating == 1
    StrCpy $1 "$W_Update"
  ${EndIf}
  Call Buttons
  Call Ticking
FunctionEnd

Function Ticked
  Pop $0
  Call Ticking
FunctionEnd

; Nothing goes on before the box is ticked.
Function Ticking
  ${NSD_GetState} $Tick $0
  GetDlgItem $1 $HWNDPARENT 1
  ${If} $0 == ${BST_CHECKED}
    StrCpy $Agreed 1
    EnableWindow $1 1
  ${Else}
    StrCpy $Agreed 0
    EnableWindow $1 0
  ${EndIf}
FunctionEnd

Function WelcomeLeave
  ${If} $Agreed != 1
    Abort
  ${EndIf}
  StrCpy $AgreedNow 1
FunctionEnd

; -- page 2: where --------------------------------------------------------------------------------

Function FolderPage
  ${If} $Updating == 1
    Abort
  ${EndIf}
  Call CreatePage
  ${NSD_CreateLabel} 14u 8u 200u 15u ""
  Pop $Title
  SendMessage $Title ${WM_SETFONT} $Big 0
  !insertmacro Paint $Title 0x172033
  Call CreateLanguage
  ${NSD_CreateLabel} 14u 26u 304u 10u ""
  Pop $Sub
  !insertmacro Paint $Sub 0x5A6780

  ${NSD_CreateLabel} 14u 46u 304u 10u ""
  Pop $LabelA
  SendMessage $LabelA ${WM_SETFONT} $Bold 0
  !insertmacro Paint $LabelA 0x172033
  ${NSD_CreateDirRequest} 14u 57u 238u 13u "$INSTDIR"
  Pop $FieldA
  ${NSD_OnChange} $FieldA RoomChanged
  ${NSD_CreateBrowseButton} 257u 56u 61u 15u ""
  Pop $BrowseA
  ${NSD_OnClick} $BrowseA PickProgram
  ${NSD_CreateLabel} 14u 73u 304u 10u ""
  Pop $HintA
  !insertmacro Paint $HintA 0x5A6780

  ${NSD_CreateLabel} 14u 95u 304u 10u ""
  Pop $LabelB
  SendMessage $LabelB ${WM_SETFONT} $Bold 0
  !insertmacro Paint $LabelB 0x172033
  ${NSD_CreateDirRequest} 14u 106u 238u 13u "$Data"
  Pop $FieldB
  ${NSD_CreateBrowseButton} 257u 105u 61u 15u ""
  Pop $BrowseB
  ${NSD_OnClick} $BrowseB PickData
  ${NSD_CreateLabel} 14u 122u 304u 20u ""
  Pop $HintB
  !insertmacro Paint $HintB 0x5A6780
  ${If} $DataFixed == 1
    EnableWindow $FieldB 0
    EnableWindow $BrowseB 0
  ${EndIf}

  ${NSD_CreateCheckBox} 14u 152u 304u 11u ""
  Pop $Tick
  !insertmacro Paint $Tick 0x172033
  ${If} $WantShortcut == 1
    ${NSD_Check} $Tick
  ${EndIf}
  StrCpy $0 "178u"
  Call CreateRights
  GetFunctionAddress $Redraw FolderText
  Call FolderText
  Call muiPageLoadFullWindow
  nsDialogs::Show
  Call muiPageUnloadFullWindow
FunctionEnd

Function FolderText
  ${NSD_SetText} $Title "$W_Where"
  ${NSD_SetText} $Sub "$W_WhereSub"
  ${NSD_SetText} $LabelA "$W_Program"
  ${NSD_SetText} $LabelB "$W_Data"
  ${NSD_SetText} $BrowseA "$W_Browse"
  ${NSD_SetText} $BrowseB "$W_Browse"
  ${NSD_SetText} $Tick "$W_Shortcut"
  ${If} $DataFixed == 1
    ${NSD_SetText} $HintB "$W_DataFixed"
  ${Else}
    ${NSD_SetText} $HintB "$W_DataHelp"
  ${EndIf}
  Call ShowRoom
  StrCpy $0 "$W_Back"
  StrCpy $1 "$W_Install"
  Call Buttons
FunctionEnd

; The nearest folder above $0 that exists, in $0; its disk in $3 ("D:"), free megabytes in $4.
; $5 is 0 when that disk is not there.
Function LookAtDisk
  ${Do}
    ${If} ${FileExists} "$0\*.*"
      ${ExitDo}
    ${EndIf}
    StrCpy $1 $0
    ${GetParent} "$0" $0
  ${LoopUntil} $0 == ""
  StrCpy $3 $1 2
  ${If} $0 != ""
    StrCpy $3 $0 2
  ${Else}
    StrCpy $0 "$3\"
  ${EndIf}
  StrCpy $4 0
  System::Call 'kernel32::GetDiskFreeSpaceExW(w "$0", *l .r4, p 0, p 0) i .r5'
  System::Int64Op $4 / 1048576
  Pop $4
FunctionEnd

Function RoomChanged
  Pop $0
  Call ShowRoom
FunctionEnd

Function ShowRoom
  ${NSD_GetText} $FieldA $0
  Call LookAtDisk
  IntOp $4 $4 / 1024
  Call Words ; the sentence holds the numbers
  ${NSD_SetText} $HintA "$W_Needs"
FunctionEnd

; A folder of its own inside the one that was picked: $0 in and out.
Function OwnFolder
  ${GetFileName} "$0" $1
  ${If} $1 != "${NAME}"
    StrCpy $1 $0 1 -1
    ${If} $1 == "\"
      StrCpy $0 $0 -1
    ${EndIf}
    StrCpy $0 "$0\${NAME}"
  ${EndIf}
FunctionEnd

Function PickProgram
  Pop $0
  nsDialogs::SelectFolderDialog "$W_PickProgram" ""
  Pop $0
  ${If} $0 != "error"
    Call OwnFolder
    ${NSD_SetText} $FieldA "$0"
  ${EndIf}
FunctionEnd

Function PickData
  Pop $0
  nsDialogs::SelectFolderDialog "$W_PickData" ""
  Pop $0
  ${If} $0 != "error"
    Call IsData
    ${If} $1 = 0 ; data of before stays where it is, under whatever name
      Call OwnFolder
    ${EndIf}
    ${NSD_SetText} $FieldB "$0"
  ${EndIf}
FunctionEnd

; Bring the path $0 into one form. $9 says what is wrong with it, or is empty.
Function CheckPath
  StrCpy $9 ""
  StrCpy $1 $0 2 1
  StrCpy $2 $0 1
  ${If} $1 != ":\"
  ${OrIf} $2 == "\"
    StrCpy $9 "$W_NotAbsolute"
    Return
  ${EndIf}
  ; "..", "/" and blanks at the end go away, so that the checks see the folder Windows will use.
  System::Call 'kernel32::GetFullPathNameW(w "$0", i ${NSIS_MAX_STRLEN}, w .r1, p 0) i .r2'
  ${If} $2 = 0
    StrCpy $9 "$W_NotAbsolute"
    Return
  ${EndIf}
  StrCpy $0 $1
  StrCpy $1 $0 1 -1
  ${If} $1 == "\"
    StrCpy $0 $0 -1
  ${EndIf}
  StrLen $1 $0
  ${If} $1 < 4 ; a whole disk
    StrCpy $9 "$W_NotOurs"
    Return
  ${EndIf}
  ; A disk inside the computer that can keep other accounts out: 3 is DRIVE_FIXED, 8 is
  ; FILE_PERSISTENT_ACLS.
  Push $0
  Call LookAtDisk
  System::Call 'kernel32::GetVolumePathNameW(w r0, w .r1, i ${NSIS_MAX_STRLEN}) i .r2'
  System::Call 'kernel32::GetDriveTypeW(w r1) i .r2'
  System::Call 'kernel32::GetVolumeInformationW(w r1, p 0, i 0, p 0, p 0, *i .r5, p 0, i 0) i .r6'
  IntOp $5 $5 & 8
  Pop $0
  ${If} $2 = 1 ; DRIVE_NO_ROOT_DIR
    StrCpy $3 $0 2
    Call Words ; the sentence names the disk
    StrCpy $9 "$W_NoDrive"
  ${ElseIf} $2 <> 3
  ${OrIf} $6 = 0
  ${OrIf} $5 = 0
    StrCpy $9 "$W_NotDisk"
  ${EndIf}
FunctionEnd

; Whether this account may make the folder $0: made and removed again, with what was above it.
Function CheckRight
  StrCpy $1 $0
  Push $0
  Call LookAtDisk
  StrCpy $2 $0 ; what is there already
  Pop $0
  ClearErrors
  CreateDirectory "$1"
  GetTempFileName $5 "$1"
  ${If} ${Errors}
  ${OrIfNot} ${FileExists} "$5"
    StrCpy $9 "$W_NoRight"
  ${EndIf}
  Delete "$5"
  ${DoUntil} $1 == $2
    StrLen $6 $1
    ${If} $6 < 4
      ${ExitDo}
    ${EndIf}
    RMDir "$1" ; only when it is empty
    ${GetParent} "$1" $1
  ${Loop}
  ClearErrors
FunctionEnd

; Whether the folder $0 holds anything: $1 is 1 or 0.
Function HasFiles
  StrCpy $1 0
  FindFirst $2 $3 "$0\*.*"
  ${DoUntil} $3 == ""
    ${If} $3 != "."
    ${AndIf} $3 != ".."
      StrCpy $1 1
      ${ExitDo}
    ${EndIf}
    FindNext $2 $3
  ${Loop}
  FindClose $2
FunctionEnd

; Whether the folder $0 was a data folder of Eve, also one that never got as far as a database:
; $1 is 1 or 0.
Function IsData
  StrCpy $1 0
  ${If} ${FileExists} "$0\data\core.db"
  ${OrIf} ${FileExists} "$0\.rieng"
  ${OrIf} ${FileExists} "$0\window.json"
    StrCpy $1 1
  ${EndIf}
FunctionEnd

; Whether $0 is $1 or lies inside it: $2 is 1 or 0.
Function IsInside
  StrCpy $2 0
  StrLen $3 "$1\"
  StrCpy $4 "$0\" $3
  ${If} $4 == "$1\" ; without regard to case, like Windows
    StrCpy $2 1
  ${EndIf}
FunctionEnd

; Whose the folder $0 is, when it is there, and who may change those above it.
Function CheckOwner
  !insertmacro Folder "" look "$0"
  ${If} $R9 == 3
    StrCpy $9 "$W_OtherUser"
  ${ElseIf} $R9 == 2
    StrCpy $Loose 1
    StrCpy $LooseDisk $0 2
  ${ElseIf} $R9 != 0
    StrCpy $9 "$W_NoRight"
  ${EndIf}
FunctionEnd

; Look at both folders, in $INSTDIR and $Data. $9 says what is wrong, or is empty. $Loose is 1
; when other accounts could put something else in their place.
Function CheckFolders
  StrCpy $Loose 0
  StrCpy $Code 2
  StrCpy $0 $INSTDIR
  Call CheckPath
  ${If} $9 != ""
    Return
  ${EndIf}
  StrCpy $INSTDIR $0
  StrLen $1 "$INSTDIR\moi\"
  IntOp $1 $1 + ${LONGEST}
  ${If} $1 > 258
    StrCpy $9 "$W_TooLong"
    Return
  ${EndIf}
  ${If} $INSTDIR != $Old
    ${If} $Old != ""
      StrCpy $1 $Old
      Call IsInside
      ${If} $2 = 1
        StrCpy $9 "$W_InOld"
        Return
      ${EndIf}
    ${EndIf}
    Call CheckOwner
    ${If} $9 != ""
      Return
    ${EndIf}
    Call HasFiles
    ${If} $1 = 1
    ${AndIfNot} ${FileExists} "$INSTDIR\${MARK}" ; an EveBrain that Windows forgot is replaced
      StrCpy $9 "$W_NotOurs"
      Return
    ${EndIf}
  ${EndIf}
  StrCpy $0 "$INSTDIR\moi"
  Call CheckRight
  ${If} $9 != ""
    Return
  ${EndIf}

  ${If} $DataFixed != 1
    StrCpy $0 $Data
    Call CheckPath
    ${If} $9 != ""
      Return
    ${EndIf}
    StrCpy $Data $0
    StrLen $1 $Data
    ${If} $1 > 120
      StrCpy $9 "$W_TooLong"
      Return
    ${EndIf}
    Call CheckOwner
    ${If} $9 != ""
      Return
    ${EndIf}
    Call HasFiles
    ${If} $1 = 1
      Call IsData
      ${If} $1 = 0
        StrCpy $9 "$W_NotOurs"
        Return
      ${EndIf}
    ${EndIf}
    Call CheckRight
    ${If} $9 != ""
      Return
    ${EndIf}
    ReadEnvStr $1 "OneDrive"
    ${If} $1 != ""
      Call IsInside
      ${If} $2 = 1
        StrCpy $9 "$W_OneDrive"
        Return
      ${EndIf}
    ${EndIf}
  ${EndIf}

  StrCpy $0 $Data
  StrCpy $1 $INSTDIR
  Call IsInside
  StrCpy $5 $2
  StrCpy $0 $INSTDIR
  StrCpy $1 $Data
  Call IsInside
  ${If} $2 = 1
  ${OrIf} $5 = 1
    StrCpy $9 "$W_Inside"
    Return
  ${EndIf}

  StrCpy $0 $INSTDIR
  Call LookAtDisk
  ${If} $4 < ${ROOM_MB}
    StrCpy $Code 6
    StrCpy $9 "$W_NoRoom"
    Return
  ${EndIf}
  StrCpy $0 $Data
  Call LookAtDisk
  ${If} $4 < ${SPARE_MB}
  ${AndIf} $5 <> 0 ; or else the disk is not there now
    Call Words ; the sentence names the disk
    StrCpy $Code 6
    StrCpy $9 "$W_NoRoomData"
  ${EndIf}
FunctionEnd

Function FolderLeave
  ${NSD_GetState} $Tick $WantShortcut
  ${NSD_GetText} $FieldA $INSTDIR
  ${If} $DataFixed != 1
    ${NSD_GetText} $FieldB $Data
  ${EndIf}
  Call CheckFolders
  ${If} $9 != ""
    MessageBox MB_OK|MB_ICONEXCLAMATION "$9"
    Abort
  ${EndIf}
  ${If} $Loose == 1
    StrCpy $3 $LooseDisk
    Call Words ; the sentence names the disk
    MessageBox MB_YESNO|MB_ICONEXCLAMATION|MB_DEFBUTTON2 "$W_OpenAbove" IDYES +2
    Abort
  ${EndIf}
FunctionEnd

; -- the work -------------------------------------------------------------------------------------

Function WorkingShow
  StrCpy $0 "$W_Back"
  StrCpy $1 "$W_Next"
  Call Buttons
FunctionEnd

; Bring back what was there and end with $Code, saying $9.
Function Failed
  ${If} $Updating == 1
    WriteRegStr HKCU "${KEY}" "UpdateCode" "$Code"
  ${EndIf}
  ${If} $Second == 1
    StrCpy $0 "$INSTDIR\cu"
    StrCpy $1 "$INSTDIR\app"
    StrCpy $2 40
    Call MoveFolder
  ${EndIf}
  ${If} $Old != ""
  ${AndIfNot} ${FileExists} "$Old\app\*.*"
    StrCpy $0 "$Old\cu"
    StrCpy $1 "$Old\app"
    StrCpy $2 40
    Call MoveFolder
  ${EndIf}
  ${If} $Updating == 1
  ${AndIf} $Stopped == 1
    Call OpenAgain ; nobody asked for an EveBrain that is gone
  ${EndIf}
  !insertmacro Folder "" remove "$INSTDIR\moi"
  StrCpy $0 $INSTDIR
  Call LeaveFolder
  ${If} $DataFixed != 1
    RMDir "$Data" ; made a moment ago, only when it is empty
  ${EndIf}
  SetErrorLevel $Code
  MessageBox MB_OK|MB_ICONSTOP "$9" /SD IDOK
  Quit
FunctionEnd
!macro Fail Why Text
  StrCpy $Code ${Why}
  StrCpy $9 "${Text}"
  Call Failed
!macroend

; After an update, as it was: with its window or in the tray.
Function OpenAgain
  StrCpy $0 $Old
  ${If} ${FileExists} "$INSTDIR\app\${EXE}"
    StrCpy $0 $INSTDIR
  ${EndIf}
  ${If} $Tray == 1
    Exec '"$0\app\${EXE}" --tray'
  ${Else}
    Exec '"$0\app\${EXE}"'
  ${EndIf}
FunctionEnd

; The EveBrain in the folder $0 ends and makes room: "app" becomes "cu".
Function StepAside
  StrCpy $R2 $0
  ${Do}
    StrCpy $Stopped 1
    Exec '"$R2\app\${EXE}" --quit'
    !insertmacro Folder "" remove "$R2\cu"
    StrCpy $0 "$R2\app"
    StrCpy $1 "$R2\cu"
    StrCpy $2 50
    Call MoveFolder
    ${IfNot} ${Errors}
      Return
    ${EndIf}
    MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "$W_StillOpen" /SD IDCANCEL IDRETRY again
    !insertmacro Fail 5 "$W_Failed"
    again:
  ${Loop}
FunctionEnd

Section
  SetDetailsPrint textonly
  DetailPrint "$W_Unpacking"
  SetDetailsPrint none
  DeleteRegValue HKCU "${KEY}" "UpdateCode"
  ; Only this account, Windows and administrators may change the program and open the data. In the
  ; user's own folder that is so already; on another disk everybody could. Whose the folder is, and
  ; who may take it away, is asked again now that nobody else can put anything in it.
  !insertmacro Folder "" close "$INSTDIR"
  ${If} $R9 == 0
    !insertmacro Folder "" look "$INSTDIR"
    ${If} $R9 == 2
      ${If} $Loose == 1 ; the user said yes
      ${OrIf} $INSTDIR == $Old
        StrCpy $R9 0
      ${EndIf}
    ${EndIf}
  ${EndIf}
  ${If} $R9 != 0
    !insertmacro Fail 2 "$W_NoRight"
  ${EndIf}
  FileOpen $0 "$INSTDIR\${MARK}" w
  FileClose $0
  ; What a setup that was cut short left behind.
  !insertmacro Folder "" remove "$INSTDIR\moi"
  StrCpy $0 $INSTDIR
  Call LookAtDisk
  ${If} $4 < ${ROOM_MB}
    !insertmacro Fail 6 "$W_NoRoom"
  ${EndIf}
  !insertmacro Folder "" make "$INSTDIR\moi"
  ${If} $R9 != 0
    !insertmacro Fail 2 "$W_Failed"
  ${EndIf}
  ${If} $DataFixed != 1
  ${OrIf} ${FileExists} "$Data\*.*"
    !insertmacro Folder "" close "$Data"
    ${If} $R9 != 0
    ${AndIf} $DataFixed != 1 ; or else Eve says so itself
      !insertmacro Fail 2 "$W_NoRight"
    ${EndIf}
  ${EndIf}
  ClearErrors
  SetOutPath "$INSTDIR\moi"
  File /r "${APP}\*.*"
  WriteUninstaller "$INSTDIR\moi\Uninstall.exe"
  SetOutPath $TEMP ; nothing may hold the folder now
  ${If} ${Errors}
  ${OrIfNot} ${FileExists} "$INSTDIR\moi\${EXE}"
    !insertmacro Fail 2 "$W_Failed"
  ${EndIf}

  ; The program changes places. Until here nothing of the old one was touched.
  SetDetailsPrint textonly
  DetailPrint "$W_Closing"
  SetDetailsPrint none
  ; The folder counts, not EveBrain.exe: a virus scanner may have taken that one away.
  ${If} $Old != ""
  ${AndIf} ${FileExists} "$Old\app\*.*"
    StrCpy $0 $Old
    Call StepAside
  ${EndIf}
  ${If} ${FileExists} "$INSTDIR\app\*.*"
    StrCpy $0 $INSTDIR
    Call StepAside
    StrCpy $Second 1
  ${EndIf}
  StrCpy $0 "$INSTDIR\moi"
  StrCpy $1 "$INSTDIR\app"
  StrCpy $2 40
  Call MoveFolder
  ${If} ${Errors}
    !insertmacro Fail 5 "$W_Failed"
  ${EndIf}

  SetDetailsPrint textonly
  DetailPrint "$W_Finishing"
  SetDetailsPrint none
  WriteRegStr HKCU "${KEY}" "Program" "$INSTDIR"
  WriteRegStr HKCU "${KEY}" "Data" "$Data"
  WriteRegStr HKCU "${KEY}" "Version" "${VERSION}"
  WriteRegStr HKCU "${KEY}" "Language" "$Lang"
  ${If} $AgreedNow == 1 ; which terms were agreed to, and when (UTC)
    WriteRegDWORD HKCU "${KEY}" "Terms" ${TERMS}
    ${GetTime} "" "LS" $0 $1 $2 $3 $4 $5 $6
    WriteRegStr HKCU "${KEY}" "TermsAgreed" "$2-$1-$0T$4:$5:$6Z"
  ${EndIf}

  WriteRegStr HKCU "${UNKEY}" "DisplayName" "${NAME}"
  WriteRegStr HKCU "${UNKEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${UNKEY}" "DisplayIcon" "$INSTDIR\app\${EXE}"
  WriteRegStr HKCU "${UNKEY}" "Publisher" "${AUTHOR}"
  WriteRegStr HKCU "${UNKEY}" "Contact" "${EMAIL}"
  WriteRegStr HKCU "${UNKEY}" "URLInfoAbout" "${SITE}"
  WriteRegStr HKCU "${UNKEY}" "HelpLink" "${SITE}"
  WriteRegStr HKCU "${UNKEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${UNKEY}" "UninstallString" '"$INSTDIR\app\Uninstall.exe"'
  WriteRegStr HKCU "${UNKEY}" "QuietUninstallString" '"$INSTDIR\app\Uninstall.exe" /S'
  WriteRegDWORD HKCU "${UNKEY}" "NoModify" 1
  WriteRegDWORD HKCU "${UNKEY}" "NoRepair" 1
  IntOp $0 ${NEED_MB} * 1024
  WriteRegDWORD HKCU "${UNKEY}" "EstimatedSize" $0

  ; Whose notices these are, and what a pressed one opens. Eve takes only its own pages from it.
  WriteRegStr HKCU "${SENDER}" "DisplayName" "${NAME}"
  WriteRegStr HKCU "${SENDER}" "IconUri" "$INSTDIR\app\icon.png"
  WriteRegStr HKCU "${SCHEME}" "" "URL:${NAME}"
  WriteRegStr HKCU "${SCHEME}" "URL Protocol" ""
  WriteRegStr HKCU "${SCHEME}\shell\open\command" "" '"$INSTDIR\app\${EXE}" "%1"'
  ReadRegStr $0 HKCU "${RUNKEY}" "${NAME}"
  ${If} $0 != ""
    WriteRegStr HKCU "${RUNKEY}" "${NAME}" '"$INSTDIR\app\${EXE}" --tray'
  ${EndIf}

  SetOutPath "$INSTDIR\app" ; where the shortcuts start the program
  CreateShortcut "$SMPROGRAMS\${NAME}.lnk" "$INSTDIR\app\${EXE}"
  !insertmacro Folder "" mark "$SMPROGRAMS\${NAME}.lnk" ; without it only the taskbar pin is missing
  ${If} $WantShortcut == 1
    CreateShortcut "$DESKTOP\${NAME}.lnk" "$INSTDIR\app\${EXE}"
    !insertmacro Folder "" mark "$DESKTOP\${NAME}.lnk"
  ${ElseIf} $Updating != 1
    Delete "$DESKTOP\${NAME}.lnk"
  ${EndIf}
  SetOutPath $TEMP

  ; Claude Code is not part of the setup: Eve fetches it when it finds this folder. What was
  ; fetched before comes along.
  ${If} $WantClaude == 1
    ${If} $Old != ""
    ${AndIf} $Old != $INSTDIR
      Rename "$Old\claude-code" "$INSTDIR\claude-code" ; not to another disk: fetched again there
    ${EndIf}
    CreateDirectory "$INSTDIR\claude-code"
  ${ElseIf} $Updating != 1
    !insertmacro Folder "" remove "$INSTDIR\claude-code"
  ${EndIf}
  ClearErrors

  ${If} $Updating == 1
    Call OpenAgain
  ${Else}
    ; What draws the window is part of Windows, but not of every Windows 10: fetched from Microsoft
    ; when it is missing. If that fails, EveBrain itself offers it again when it is opened.
    SetDetailsPrint textonly
    DetailPrint "$W_Webview"
    SetDetailsPrint none
    ExecWait '"$INSTDIR\app\${EXE}" --webview'
    ClearErrors
  ${EndIf}
  ${If} $Old != ""
    !insertmacro Folder "" remove "$Old\cu"
  ${EndIf}
  !insertmacro Folder "" remove "$INSTDIR\cu"
  ${If} $Old != ""
  ${AndIf} $Old != $INSTDIR
    !insertmacro Folder "" remove "$Old\moi"
    StrCpy $0 $Old
    Call LeaveFolder
  ${EndIf}
  ClearErrors
SectionEnd

; A file could not be written: the disk filled up, say.
Function .onInstFailed
  ${If} $Updating == 1
    StrCpy $0 $INSTDIR
    Call LookAtDisk
    ${If} $4 < 100 ; NSIS itself always ends with 2 here
      WriteRegStr HKCU "${KEY}" "UpdateCode" "6"
    ${EndIf}
  ${EndIf}
  !insertmacro Folder "" remove "$INSTDIR\moi"
  StrCpy $0 $INSTDIR
  Call LeaveFolder
FunctionEnd

; -- page 4: what now -----------------------------------------------------------------------------

Function DonePage
  ${If} $Updating == 1
    Quit
  ${EndIf}
  Call CreatePage
  ${NSD_CreateIcon} 14u 9u 21u 20u ""
  Pop $0
  ${NSD_SetIcon} $0 "$PLUGINSDIR\icon.ico" $1
  ${NSD_CreateLabel} 42u 11u 276u 15u "$W_Done"
  Pop $Title
  SendMessage $Title ${WM_SETFONT} $Big 0
  !insertmacro Paint $Title 0x172033
  ${NSD_CreateLabel} 14u 38u 304u 62u "$W_Steps"
  Pop $0
  !insertmacro Paint $0 0x172033
  ${NSD_CreateLabel} 14u 104u 304u 20u "$W_Later"
  Pop $0
  !insertmacro Paint $0 0x5A6780
  ${NSD_CreateLabel} 14u 128u 304u 20u "$W_DataIs $Data"
  Pop $0
  !insertmacro Paint $0 0x5A6780
  ${NSD_CreateCheckBox} 14u 155u 304u 11u "$W_Run"
  Pop $Tick
  !insertmacro Paint $Tick 0x172033
  SendMessage $Tick ${WM_SETFONT} $Bold 0
  ${NSD_Check} $Tick
  StrCpy $0 "178u"
  Call CreateRights
  StrCpy $0 "$W_Back"
  StrCpy $1 "$W_Close"
  Call Buttons
  GetDlgItem $0 $HWNDPARENT 3
  ShowWindow $0 ${SW_HIDE}
  GetDlgItem $0 $HWNDPARENT 2
  ShowWindow $0 ${SW_HIDE}
  Call muiPageLoadFullWindow
  nsDialogs::Show
  Call muiPageUnloadFullWindow
FunctionEnd

Function DoneLeave
  ${NSD_GetState} $Tick $WantRun
  ${If} $WantRun == ${BST_CHECKED}
    SetOutPath "$INSTDIR\app"
    Exec '"$INSTDIR\app\${EXE}"'
    SetOutPath $TEMP
  ${EndIf}
FunctionEnd

; -- start ----------------------------------------------------------------------------------------

!macro Refuse Code Text
  MessageBox MB_OK|MB_ICONSTOP "${Text}" /SD IDOK
  SetErrorLevel ${Code}
  Quit
!macroend

Function .onInit
  StrCpy $Lang "vi"
  ReadRegStr $0 HKCU "${KEY}" "Language"
  ${If} $0 == "en"
    StrCpy $Lang "en"
  ${EndIf}
  InitPluginsDir
  File "/oname=$PLUGINSDIR\icon.ico" "..\vo\icons\icon.ico"
  File "/oname=$PLUGINSDIR\vi.txt" "${TEXTS}\dieu-khoan.vi.txt"
  File "/oname=$PLUGINSDIR\en.txt" "${TEXTS}\dieu-khoan.en.txt"
  File "/oname=$PLUGINSDIR\thu-muc.exe" "${FOLDERS}"

  Call SetLanguage

  ${IfNot} ${RunningX64}
  ${OrIf} ${IsNativeARM64}
  ${OrIfNot} ${AtLeastBuild} 19045
    !insertmacro Refuse 3 "$W_NoWindows"
  ${EndIf}
  System::Call 'kernel32::CreateMutexW(p 0, i 0, w "Local\EveBrainSetup") p .r1 ?e'
  Pop $0
  ${If} $0 = 183 ; ERROR_ALREADY_EXISTS
    !insertmacro Refuse 2 "$W_Twice"
  ${EndIf}
  SetShellVarContext current
  SetRegView 64

  ReadRegStr $Old HKCU "${KEY}" "Program"
  ${If} $Old != ""
    !insertmacro Folder "" look "$Old"
    ${If} $R9 == 3 ; ours is gone, and another account put its own there
      StrCpy $Old ""
    ${EndIf}
  ${EndIf}
  ${If} $Old != ""
  ${AndIfNot} ${FileExists} "$Old\app\*.*"
    ; Cut short between the two renames: the old program is still there under its other name.
    ${If} ${FileExists} "$Old\cu\*.*"
      Rename "$Old\cu" "$Old\app"
    ${Else}
      StrCpy $Old ""
    ${EndIf}
  ${EndIf}
  ${If} $INSTDIR == "" ; not given with /D=, or on a disk that is not there: NSIS drops that
    System::Call 'kernel32::GetCommandLineW() w .r0'
    ClearErrors
    ${GetOptions} $0 "/D=" $1
    ${IfNot} ${Errors}
    ${AndIf} ${Silent}
      SetErrorLevel 2
      Quit
    ${EndIf}
    StrCpy $INSTDIR "$LOCALAPPDATA\Programs\${NAME}"
    ${If} $Old != ""
      StrCpy $INSTDIR $Old
    ${EndIf}
  ${EndIf}

  ${GetParameters} $R0
  ClearErrors
  ${GetOptions} $R0 "/UPDATE" $0
  ${IfNot} ${Errors}
  ${AndIf} $Old != ""
    StrCpy $Updating 1
    StrCpy $INSTDIR $Old
  ${EndIf}
  ClearErrors
  ${GetOptions} $R0 "/TRAY" $0
  ${IfNot} ${Errors}
    StrCpy $Tray 1
  ${EndIf}
  ClearErrors
  ${GetOptions} $R0 "/NIGHT" $0
  ${IfNot} ${Errors}
    StrCpy $Night 1
  ${EndIf}

  ReadRegStr $Data HKCU "${KEY}" "Data"
  ${If} $Data != ""
  ${AndIf} ${FileExists} "$Data\data\core.db"
    StrCpy $DataFixed 1
  ${ElseIf} $Updating == 1
    StrCpy $DataFixed 1 ; perhaps on a disk that is not there now: never point Eve elsewhere
  ${Else}
    ${If} $Data == "" ; or else the place of before is offered, also when its disk is not there
      StrCpy $Data "$PROFILE\${NAME}"
    ${EndIf}
    ClearErrors
    ${GetOptions} $R0 "/DATA=" $0
    ${IfNot} ${Errors}
      StrCpy $Data $0
    ${EndIf}
  ${EndIf}

  StrCpy $Agreed 0
  ReadRegDWORD $0 HKCU "${KEY}" "Terms"
  ${If} $0 = ${TERMS}
  ${AndIf} $Updating == 1
    StrCpy $Agreed 1
  ${EndIf}
  ClearErrors
  ${GetOptions} $R0 "/ACCEPT" $0
  ${IfNot} ${Errors}
    StrCpy $Agreed 1
    StrCpy $AgreedNow 1
  ${EndIf}
  ; Always, without a question; only who installs with /CLAUDE=0 goes without. An update changes
  ; nothing about it.
  StrCpy $WantClaude 1
  ${If} $Updating == 1
  ${AndIfNot} ${FileExists} "$Old\claude-code\*.*"
    StrCpy $WantClaude 0
  ${EndIf}
  ClearErrors
  ${GetOptions} $R0 "/CLAUDE=" $0
  ${IfNot} ${Errors}
    StrCpy $WantClaude $0
  ${EndIf}
  StrCpy $WantShortcut 1
  ${If} $Updating == 1
  ${OrIf} ${Silent}
    StrCpy $WantShortcut 0
  ${ElseIf} $Old != ""
  ${AndIfNot} ${FileExists} "$DESKTOP\${NAME}.lnk"
    StrCpy $WantShortcut 0
  ${EndIf}

  ${If} ${Silent}
    ${If} $Agreed != 1
      ${If} $Updating == 1
      ${AndIf} $Night != 1
        SetSilent normal ; new terms: the user reads them first
      ${Else}
        SetErrorLevel 4
        Quit
      ${EndIf}
    ${EndIf}
  ${EndIf}
  ${If} ${Silent}
  ${AndIf} $Updating != 1
    Call CheckFolders
    ${If} $9 != ""
    ${OrIf} $Loose == 1 ; nobody is there to be asked
      SetErrorLevel $Code
      Quit
    ${EndIf}
  ${EndIf}
FunctionEnd

; -- removing it ----------------------------------------------------------------------------------

Function un.onInit
  SetShellVarContext current
  SetRegView 64
  InitPluginsDir
  File "/oname=$PLUGINSDIR\thu-muc.exe" "${FOLDERS}"
  StrCpy $Lang "vi"
  ReadRegStr $0 HKCU "${KEY}" "Language"
  ${If} $0 == "en"
    StrCpy $Lang "en"
  ${EndIf}
  Call un.SetLanguage
  ReadRegStr $Data HKCU "${KEY}" "Data"
  ${un.GetParent} "$INSTDIR" $INSTDIR ; this program is in "app"
  ; Everything in this folder goes away: only ever the folder the setup made.
  ReadRegStr $0 HKCU "${KEY}" "Program"
  ${If} $0 != $INSTDIR
  ${OrIfNot} ${FileExists} "$INSTDIR\app\*.*"
    MessageBox MB_OK|MB_ICONSTOP "$W_UnNotHere" /SD IDOK
    SetErrorLevel 2
    Quit
  ${EndIf}
FunctionEnd

Function un.WorkingShow
  StrCpy $0 "$W_Back"
  StrCpy $1 "$W_Close"
  Call un.Buttons
FunctionEnd

; $0: heading, $1: text above the data folder, $R1: the button
Function un.Page
  nsDialogs::Create 1044
  Pop $Dialog
  SetCtlColors $Dialog "" 0xFFFFFF
  Call un.Fonts
  ${NSD_CreateLabel} 14u 10u 304u 15u "$0"
  Pop $Title
  SendMessage $Title ${WM_SETFONT} $Big 0
  !insertmacro Paint $Title 0x172033
  ${NSD_CreateLabel} 14u 38u 304u 32u "$1"
  Pop $2
  !insertmacro Paint $2 0x172033
  ${NSD_CreateText} 14u 74u 304u 13u "$Data"
  Pop $2
  SendMessage $2 ${EM_SETREADONLY} 1 0
  ${NSD_CreateLabel} 14u 178u 304u 10u "${NAME} ${RIGHTS}   ${EMAIL}   ${SITE}"
  Pop $2
  !insertmacro Paint $2 0x5A6780
  StrCpy $0 "$W_Back"
  StrCpy $1 "$R1"
  Call un.Buttons
  Call un.muiPageLoadFullWindow
  nsDialogs::Show
  Call un.muiPageUnloadFullWindow
FunctionEnd

Function un.AskPage
  StrCpy $0 "$W_UnTitle"
  StrCpy $1 "$W_UnText"
  StrCpy $R1 "$W_Remove"
  Call un.Page
FunctionEnd

Function un.DonePage
  StrCpy $0 "$W_Removed"
  StrCpy $1 "$W_RemovedText"
  StrCpy $R1 "$W_Close"
  GetDlgItem $2 $HWNDPARENT 2
  ShowWindow $2 ${SW_HIDE}
  Call un.Page
FunctionEnd

Section "Uninstall"
  SetAutoClose true
  SetDetailsPrint textonly
  DetailPrint "$W_Closing"
  SetDetailsPrint none
  SetOutPath $TEMP
  ${Do}
    ExecWait '"$INSTDIR\app\${EXE}" --quit'
    !insertmacro Folder "un." remove "$INSTDIR\cu"
    StrCpy $0 "$INSTDIR\app"
    StrCpy $1 "$INSTDIR\cu"
    StrCpy $2 50
    Call un.MoveFolder
    ${IfNot} ${Errors}
      ${ExitDo}
    ${EndIf}
    MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "$W_StillOpen" /SD IDCANCEL IDRETRY again
    SetErrorLevel 5
    Quit
    again:
  ${Loop}
  DetailPrint "$W_Removing"
  !insertmacro Folder "un." remove "$INSTDIR\cu"
  !insertmacro Folder "un." remove "$INSTDIR\moi"
  StrCpy $0 $INSTDIR
  Call un.LeaveFolder
  !insertmacro Folder "un." remove "$LOCALAPPDATA\vn.eveone.evebrain" ; what the window keeps for itself: caches
  !insertmacro Folder "un." unpin "$SMPROGRAMS\${NAME}.lnk"
  Delete "$SMPROGRAMS\${NAME}.lnk"
  Delete "$DESKTOP\${NAME}.lnk"
  DeleteRegKey HKCU "${UNKEY}"
  DeleteRegKey HKCU "${SENDER}"
  DeleteRegKey HKCU "${SCHEME}"
  DeleteRegValue HKCU "${RUNKEY}" "${NAME}"
  ; "Data" and "Language" stay: the next setup finds the data again.
  DeleteRegValue HKCU "${KEY}" "Program"
  DeleteRegValue HKCU "${KEY}" "Version"
  DeleteRegValue HKCU "${KEY}" "Terms"
  DeleteRegValue HKCU "${KEY}" "TermsAgreed"
  DeleteRegValue HKCU "${KEY}" "UpdateCode"
  ClearErrors
SectionEnd
