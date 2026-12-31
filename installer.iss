; Inno Setup script:  ISCC.exe installer.iss
; Ships the one-file GUI plus the verified official ssdiag.exe (GPL-2.0, see LICENSE).
#define MyAppName "nv-uefi-unlocker-console"
#define MyAppExeName "nv-uefi-unlocker-console.exe"
#define MyAppVersion "1.0.0"
#define MyAppPublisher "4prilrain"
#define MyAppURL "https://gitee.com/shanyuduo/nv-uefi-unlocker-console"

[Setup]
AppId={{2F5B7C41-9D3E-4A86-B0C7-6E1D8A3F5B29}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
DefaultDirName={autopf}\nv-uefi-unlocker-console
DefaultGroupName=nv-uefi-unlocker-console
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=dist
OutputBaseFilename=nv-uefi-unlocker-console-setup-{#MyAppVersion}
SetupIconFile=assets\icon.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}
LicenseFile=LICENSE
Compression=lzma2/fast
SolidCompression=yes
WizardStyle=modern
DisableProgramGroupPage=yes

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"

[Messages]
; Chinese wizard text on top of the bundled English message set
en.WelcomeLabel1=欢迎安装 [name/ver]
en.WelcomeLabel2=即将在你的电脑上安装 [name/ver]。%n%n建议在继续之前关闭其他程序。
en.LicenseLabel=请在继续之前阅读以下许可协议。
en.SelectDirBrowseLabel=若要继续，请点击“下一步”；想换一个文件夹，请点击“浏览”。
en.ReadyLabel1=安装程序即将在你的电脑上安装 [name/ver]。
en.ReadyLabel2a=点击“安装”继续，或点击“上一步”检查或修改设置。
en.FinishedHeadingLabel=[name] 安装完成
en.FinishedLabel=安装程序已在你的电脑上安装了 [name]。%n%n点击“完成”退出安装程序。
en.FinishedLabelNoIcons=安装程序已在你的电脑上安装了 [name]。
en.ClickFinish=点击“完成”退出安装程序。
en.ExitSetupMessage=安装程序尚未完成安装。%n%n如果现在退出，程序将不会被安装。%n%n退出安装程序？
en.PreparingDesc=正在准备安装…
en.WizardLicense=许可协议
en.WizardSelectDir=选择安装位置
en.WizardReady=准备安装
en.WizardInstalling=正在安装
en.ButtonBack=上一步
en.ButtonNext=下一步
en.ButtonInstall=安装
en.ButtonFinish=完成
en.ButtonCancel=取消
en.ButtonYes=是
en.ButtonNo=否
en.ButtonOK=确定
en.ButtonBrowse=浏览…

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加图标"

[Files]
Source: "dist\{#MyAppExeName}"; DestDir: "{app}"; Flags: ignoreversion
Source: "LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "THIRD_PARTY_NOTICES.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "tools\ssdiag\ssdiag.exe"; DestDir: "{app}\tools\ssdiag"; Flags: ignoreversion

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "启动 {#MyAppName}"; Flags: nowait postinstall skipifsilent
