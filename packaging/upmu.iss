; 업무파악 설치 파일 설정 (Inno Setup 6). packaging/build.py가 아래 값을 넘겨 부른다.
;   ISCC /DAppVersion=0.1.0 /DBundleDir=<dist\upmu> /DGuideHtml=<dist\upmu-guide.html> /O<dist> upmu.iss
; 이 파일은 UTF-8 BOM으로 저장한다(한글 문구).

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef BundleDir
  #define BundleDir "..\dist\upmu"
#endif
#ifndef GuideHtml
  #define GuideHtml "..\dist\upmu-guide.html"
#endif

[Setup]
AppId={{8F3C2A71-5B4E-4D2A-9C61-3E7A0B5D4F19}
AppName=업무파악
AppVersion={#AppVersion}
AppVerName=업무파악 {#AppVersion}
AppPublisher=shway81-droid
AppPublisherURL=https://github.com/shway81-droid/upmu
DefaultDirName={userpf}\upmu
DefaultGroupName=업무파악
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputBaseFilename=upmu-setup-{#AppVersion}
SetupIconFile=..\upmu\upmu.ico
UninstallDisplayIcon={app}\업무파악.exe
UninstallDisplayName=업무파악
WizardStyle=modern
Compression=lzma2
SolidCompression=yes
CloseApplications=yes
; 묶음은 64비트 파이썬이라 32비트 Windows에서는 설치 단계에서 안내하고 멈춘다
ArchitecturesAllowed=x64compatible

#if FileExists(AddBackslash(CompilerPath) + "Languages\Korean.isl")
[Languages]
Name: "ko"; MessagesFile: "compiler:Languages\Korean.isl"
#else
[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"

[Messages]
SelectDirLabel3=업무파악을 설치할 폴더입니다. 바꾸지 않아도 됩니다.
FinishedLabel=업무파악 설치가 끝났습니다.
ClickFinish=[마침]을 누르면 창이 닫힙니다.
#endif

[CustomMessages]
RunApp=업무파악 실행
OpenGuide=사용 안내 열기
DesktopIcon=바탕 화면에 업무파악 아이콘 만들기
GuideName=업무파악 사용 안내
UninstallName=업무파악 제거

[Tasks]
Name: "desktopicon"; Description: "{cm:DesktopIcon}"

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#BundleDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#GuideHtml}"; DestDir: "{app}"; DestName: "사용안내.html"; Flags: ignoreversion skipifsourcedoesntexist

[Icons]
Name: "{group}\업무파악"; Filename: "{app}\업무파악.exe"
Name: "{group}\{cm:GuideName}"; Filename: "{app}\사용안내.html"
Name: "{group}\{cm:UninstallName}"; Filename: "{uninstallexe}"
Name: "{userdesktop}\업무파악"; Filename: "{app}\업무파악.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\업무파악.exe"; Description: "{cm:RunApp}"; Flags: postinstall nowait skipifsilent
Filename: "{app}\사용안내.html"; Description: "{cm:OpenGuide}"; Flags: postinstall nowait skipifsilent shellexec

[UninstallDelete]
; 업무파악 전용 크롬 프로필(에듀파인 로그인 흔적). 선생님이 고른 작업 폴더는 지우지 않는다.
Type: filesandordirs; Name: "{localappdata}\upmu-pahak\chrome-profile"
Type: dirifempty; Name: "{localappdata}\upmu-pahak"

[Code]
function InitializeUninstall(): Boolean;
begin
  Result := MsgBox('업무파악용 크롬 창이 열려 있으면 먼저 닫아 주십시오.' + #13#10 +
                   '받은 공문과 길잡이가 있는 작업 폴더는 지우지 않습니다.' + #13#10#13#10 +
                   '제거를 계속할까요?', mbInformation, MB_OKCANCEL) = IDOK;
end;
