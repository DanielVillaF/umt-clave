; Instalador de Partituras para Windows (NSIS 3). Se genera con packaging/build-windows.sh
; - Instala para el usuario actual (no pide permisos de administrador)
; - Accesos directos en el menú Inicio y, opcionalmente, en el escritorio
; - «Abrir con» para MusicXML, MXL, MIDI, ABC, MEI, Humdrum, PDF e imágenes
; - Asociación por defecto para .musicxml y .mxl (opcional)
; - Desinstalador en «Aplicaciones instaladas»

Unicode true
!include "MUI2.nsh"
!include "FileFunc.nsh"

!ifndef VERSION
  !define VERSION "0.0.0"
!endif
!ifndef SRCDIR
  !define SRCDIR "..\build\win-dist\Partituras"
!endif
!ifndef OUTFILE
  !define OUTFILE "..\dist\UMT-Clave-${VERSION}-Windows-x64-Setup.exe"
!endif

!define APP "Partituras"          ; interno: carpeta, registro (igual que antes: se instala encima)
!define TITLE "UMT - Clave"       ; lo que se ve
!define EXE "Partituras.exe"
!define PROGID "Partituras.Partitura"
!define UNINST_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\Partituras"

Name "${TITLE} ${VERSION}"
OutFile "${OUTFILE}"
InstallDir "$LOCALAPPDATA\Programs\${APP}"
InstallDirRegKey HKCU "Software\${APP}" "InstallDir"
RequestExecutionLevel user
SetCompressor /SOLID lzma
SetCompressorDictSize 64
BrandingText "${TITLE} ${VERSION}"
VIProductVersion "${VERSION}.0"
VIAddVersionKey /LANG=1034 "ProductName" "${TITLE}"
VIAddVersionKey /LANG=1034 "FileDescription" "Instalador de ${TITLE}"
VIAddVersionKey /LANG=1034 "FileVersion" "${VERSION}"
VIAddVersionKey /LANG=1034 "LegalCopyright" "AGPL-3.0-or-later"

!define MUI_ICON "partituras.ico"
!define MUI_UNICON "partituras.ico"
!define MUI_ABORTWARNING
!define MUI_FINISHPAGE_RUN "$INSTDIR\${EXE}"
!define MUI_FINISHPAGE_RUN_TEXT "Abrir ${TITLE} ahora"

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Spanish"

; «Abrir con» (no cambia el programa por defecto)
!macro OpenWith EXT
  WriteRegStr HKCU "Software\Classes\${EXT}\OpenWithProgids" "${PROGID}" ""
  WriteRegStr HKCU "Software\Classes\Applications\${EXE}\SupportedTypes" "${EXT}" ""
!macroend
!macro UnOpenWith EXT
  DeleteRegValue HKCU "Software\Classes\${EXT}\OpenWithProgids" "${PROGID}"
!macroend

Section "${TITLE} (obligatorio)" SecMain
  SectionIn RO
  SetOutPath "$INSTDIR"
  RMDir /r "$INSTDIR\_internal"   ; actualización limpia: fuera restos de la versión anterior
  File /r "${SRCDIR}\*.*"
  WriteUninstaller "$INSTDIR\Desinstalar.exe"

  RMDir /r "$SMPROGRAMS\${APP}"                ; accesos del nombre antiguo («Partituras»)
  Delete "$DESKTOP\${APP}.lnk"
  CreateDirectory "$SMPROGRAMS\${TITLE}"
  CreateShortcut "$SMPROGRAMS\${TITLE}\${TITLE}.lnk" "$INSTDIR\${EXE}"
  CreateShortcut "$SMPROGRAMS\${TITLE}\Desinstalar ${TITLE}.lnk" "$INSTDIR\Desinstalar.exe"

  ; Tipo de archivo «Partitura» y registro de la aplicación
  WriteRegStr HKCU "Software\Classes\${PROGID}" "" "Partitura"
  WriteRegStr HKCU "Software\Classes\${PROGID}\DefaultIcon" "" "$INSTDIR\${EXE},0"
  WriteRegStr HKCU "Software\Classes\${PROGID}\shell\open\command" "" '"$INSTDIR\${EXE}" "%1"'
  WriteRegStr HKCU "Software\Classes\Applications\${EXE}" "FriendlyAppName" "${TITLE}"
  WriteRegStr HKCU "Software\Classes\Applications\${EXE}\shell\open\command" "" '"$INSTDIR\${EXE}" "%1"'
  !insertmacro OpenWith ".musicxml"
  !insertmacro OpenWith ".xml"
  !insertmacro OpenWith ".mxl"
  !insertmacro OpenWith ".mid"
  !insertmacro OpenWith ".midi"
  !insertmacro OpenWith ".abc"
  !insertmacro OpenWith ".mei"
  !insertmacro OpenWith ".krn"
  !insertmacro OpenWith ".pdf"
  !insertmacro OpenWith ".png"
  !insertmacro OpenWith ".jpg"
  !insertmacro OpenWith ".jpeg"
  !insertmacro OpenWith ".webp"

  WriteRegStr HKCU "Software\${APP}" "InstallDir" "$INSTDIR"
  WriteRegStr HKCU "${UNINST_KEY}" "DisplayName" "${TITLE}"
  WriteRegStr HKCU "${UNINST_KEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${UNINST_KEY}" "Publisher" "UMT"
  WriteRegStr HKCU "${UNINST_KEY}" "DisplayIcon" "$INSTDIR\${EXE}"
  WriteRegStr HKCU "${UNINST_KEY}" "UninstallString" '"$INSTDIR\Desinstalar.exe"'
  WriteRegStr HKCU "${UNINST_KEY}" "InstallLocation" "$INSTDIR"
  WriteRegDWORD HKCU "${UNINST_KEY}" "NoModify" 1
  WriteRegDWORD HKCU "${UNINST_KEY}" "NoRepair" 1
  ${GetSize} "$INSTDIR" "/S=0K" $0 $1 $2
  WriteRegDWORD HKCU "${UNINST_KEY}" "EstimatedSize" "$0"
SectionEnd

Section "Acceso directo en el escritorio" SecDesktop
  CreateShortcut "$DESKTOP\${TITLE}.lnk" "$INSTDIR\${EXE}"
SectionEnd

Section "Abrir .musicxml y .mxl con ${TITLE} por defecto" SecAssoc
  WriteRegStr HKCU "Software\Classes\.musicxml" "" "${PROGID}"
  WriteRegStr HKCU "Software\Classes\.mxl" "" "${PROGID}"
  System::Call 'shell32::SHChangeNotify(i 0x08000000, i 0, p 0, p 0)'   ; refrescar iconos
SectionEnd

LangString DESC_Main ${LANG_SPANISH} "El programa: ver, escuchar, anotar, convertir y reconocer partituras."
LangString DESC_Desktop ${LANG_SPANISH} "Un icono de ${TITLE} en el escritorio."
LangString DESC_Assoc ${LANG_SPANISH} "Doble clic en un archivo MusicXML lo abre en ${TITLE}. El resto de formatos aparecen en «Abrir con»."
!insertmacro MUI_FUNCTION_DESCRIPTION_BEGIN
  !insertmacro MUI_DESCRIPTION_TEXT ${SecMain} $(DESC_Main)
  !insertmacro MUI_DESCRIPTION_TEXT ${SecDesktop} $(DESC_Desktop)
  !insertmacro MUI_DESCRIPTION_TEXT ${SecAssoc} $(DESC_Assoc)
!insertmacro MUI_FUNCTION_DESCRIPTION_END

Section "Uninstall"
  Delete "$DESKTOP\${APP}.lnk"
  Delete "$DESKTOP\${TITLE}.lnk"
  RMDir /r "$SMPROGRAMS\${APP}"
  RMDir /r "$SMPROGRAMS\${TITLE}"
  ReadRegStr $0 HKCU "Software\Classes\.musicxml" ""
  StrCmp $0 "${PROGID}" 0 +2
    DeleteRegValue HKCU "Software\Classes\.musicxml" ""
  ReadRegStr $0 HKCU "Software\Classes\.mxl" ""
  StrCmp $0 "${PROGID}" 0 +2
    DeleteRegValue HKCU "Software\Classes\.mxl" ""
  !insertmacro UnOpenWith ".musicxml"
  !insertmacro UnOpenWith ".xml"
  !insertmacro UnOpenWith ".mxl"
  !insertmacro UnOpenWith ".mid"
  !insertmacro UnOpenWith ".midi"
  !insertmacro UnOpenWith ".abc"
  !insertmacro UnOpenWith ".mei"
  !insertmacro UnOpenWith ".krn"
  !insertmacro UnOpenWith ".pdf"
  !insertmacro UnOpenWith ".png"
  !insertmacro UnOpenWith ".jpg"
  !insertmacro UnOpenWith ".jpeg"
  !insertmacro UnOpenWith ".webp"
  DeleteRegKey HKCU "Software\Classes\${PROGID}"
  DeleteRegKey HKCU "Software\Classes\Applications\${EXE}"
  DeleteRegKey HKCU "${UNINST_KEY}"
  DeleteRegKey HKCU "Software\${APP}"
  RMDir /r "$INSTDIR"
  System::Call 'shell32::SHChangeNotify(i 0x08000000, i 0, p 0, p 0)'
  ; Los ajustes, recientes y modelos de reconocimiento (%APPDATA%\Partituras y
  ; %LOCALAPPDATA%\Partituras) se conservan por si se reinstala.
SectionEnd
