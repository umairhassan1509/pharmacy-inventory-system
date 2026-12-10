[Setup]
AppId={{C53755E7-A608-4206-B49F-6F3BF2069A61}
AppName=Pharmacy Inventory
AppVersion=0.1.0
DefaultDirName={autopf}\Pharmacy Inventory
DefaultGroupName=Pharmacy Inventory
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
PrivilegesRequired=admin
DisableProgramGroupPage=yes
OutputDir=release
OutputBaseFilename=PharmacyInventorySetup
SetupIconFile=pharmacy.ico
Compression=lzma2
SolidCompression=yes
CloseApplications=yes
RestartApplications=no

[Files]
Source: "payload\WebView2-x64.exe"; Flags: dontcopy nocompression solidbreak
Source: "payload\VC-redist-x64.exe"; Flags: dontcopy nocompression solidbreak
Source: "build\PharmacyInventory\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "payload\mysql\bin\mysqld.exe"; DestDir: "{app}\mysql\bin"; Flags: ignoreversion
Source: "payload\mysql\bin\mysqldump.exe"; DestDir: "{app}\mysql\bin"; Flags: ignoreversion
Source: "payload\mysql\bin\mysql.exe"; DestDir: "{app}\mysql\bin"; Flags: ignoreversion
Source: "payload\mysql\bin\*.dll"; DestDir: "{app}\mysql\bin"; Flags: ignoreversion skipifsourcedoesntexist
Source: "payload\mysql\lib\plugin\*"; DestDir: "{app}\mysql\lib\plugin"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "payload\mysql\lib\private\*"; DestDir: "{app}\mysql\lib\private"; Flags: ignoreversion recursesubdirs createallsubdirs skipifsourcedoesntexist
Source: "payload\mysql\share\*"; DestDir: "{app}\mysql\share"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "payload\mysql\LICENSE"; DestDir: "{app}\mysql"; Flags: ignoreversion
Source: "payload\mysql\README"; DestDir: "{app}\mysql"; Flags: ignoreversion

[Icons]
Name: "{group}\Pharmacy Inventory"; Filename: "{app}\PharmacyInventory.exe"
Name: "{group}\Pharmacy Inventory Demo"; Filename: "{app}\PharmacyInventory.exe"; Parameters: "--demo"
Name: "{group}\Pharmacy Inventory Recovery"; Filename: "{app}\PharmacyInventory.exe"; Parameters: "--open-recovery"
Name: "{commondesktop}\Pharmacy Inventory"; Filename: "{app}\PharmacyInventory.exe"
Name: "{commondesktop}\Pharmacy Inventory Demo"; Filename: "{app}\PharmacyInventory.exe"; Parameters: "--demo"

[InstallDelete]
Type: files; Name: "{group}\Pharmacy Inventory Practice.lnk"

[Run]
Filename: "{app}\PharmacyInventory.exe"; Parameters: "--demo"; Description: "Open Pharmacy Inventory Demo"; Flags: nowait postinstall skipifsilent runasoriginaluser

[Code]
const
  RuntimeGUID = '{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';
var
  RuntimeReboot: Boolean;

function WebViewInstalled: Boolean;
var
  Key, Version: String;
begin
  Key := 'SOFTWARE\Microsoft\EdgeUpdate\Clients\' + RuntimeGUID;
  Result := (RegQueryStringValue(HKLM32, Key, 'pv', Version) and
    (Version <> '') and (Version <> '0.0.0.0')) or
    (RegQueryStringValue(HKCU, Key, 'pv', Version) and
    (Version <> '') and (Version <> '0.0.0.0'));
end;

function InstallDependency(Name, Args: String; var Code: Integer): Boolean;
begin
  ExtractTemporaryFile(Name);
  Result := Exec(ExpandConstant('{tmp}\') + Name, Args, '', SW_HIDE,
    ewWaitUntilTerminated, Code);
  if Result and ((Code = 3010) or (Code = 1641)) then
    RuntimeReboot := True;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
begin
  Result := '';
  if not InstallDependency('VC-redist-x64.exe', '/install /quiet /norestart', Code) or
    ((Code <> 0) and (Code <> 1638) and (Code <> 3010) and (Code <> 1641)) then
    Result := 'The bundled Microsoft Visual C++ runtime could not be installed.'
  else if not WebViewInstalled then
    if not InstallDependency('WebView2-x64.exe', '/silent /install', Code) or
      ((Code <> 0) and (Code <> 3010) and (Code <> 1641) and not WebViewInstalled) then
      Result := 'The bundled Microsoft WebView2 runtime could not be installed.';
end;

function NeedRestart: Boolean;
begin
  Result := RuntimeReboot;
end;
