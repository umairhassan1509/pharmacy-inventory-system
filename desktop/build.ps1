$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$PSNativeCommandUseErrorActionPreference = $true
Set-Location (Join-Path $PSScriptRoot '..')

npm --prefix frontend ci
npm --prefix frontend run build
python -m pip install -r backend/requirements.txt -r desktop/requirements.txt
$frontendAssets = (Resolve-Path 'frontend/dist').Path
$migrations = (Resolve-Path 'backend/migrations').Path
$registryData = (Resolve-Path 'backend/app/data').Path
$appIcon = (Resolve-Path 'desktop/pharmacy.ico').Path
$freeze = @(
  '--noconfirm', '--onedir', '--windowed', '--name', 'PharmacyInventory',
  '--icon', $appIcon, '--paths', 'backend', '--collect-data', 'webview', '--hidden-import', 'pymysql',
  '--hidden-import', 'sqlalchemy.dialects.mysql.pymysql', '--hidden-import', 'logging.config',
  '--add-data', "$frontendAssets;frontend/dist", '--add-data', "$migrations;backend/migrations",
  '--add-data', "$registryData;app/data",
  '--distpath', 'desktop/build', '--workpath', 'desktop/build/work',
  '--specpath', 'desktop/build', 'desktop/launcher.py'
)
python -m PyInstaller @freeze

$payload = Join-Path $PSScriptRoot 'payload'
New-Item -ItemType Directory -Force $payload | Out-Null
$mysqlVersion = '8.4.13'
$mysqlZip = Join-Path $payload 'mysql.zip'
if (-not (Test-Path (Join-Path $payload 'mysql/bin/mysqld.exe'))) {
  $mysqlFile = "mysql-$mysqlVersion-winx64.zip"
  try {
    Invoke-WebRequest "https://cdn.mysql.com/Downloads/MySQL-8.4/$mysqlFile" -OutFile $mysqlZip
  } catch {
    Invoke-WebRequest "https://downloads.mysql.com/archives/get/p/23/file/$mysqlFile" -OutFile $mysqlZip
  }
  Expand-Archive -Path $mysqlZip -DestinationPath $payload -Force
  Move-Item (Join-Path $payload "mysql-$mysqlVersion-winx64") (Join-Path $payload 'mysql')
  Remove-Item $mysqlZip
}
Invoke-WebRequest 'https://go.microsoft.com/fwlink/?linkid=2124701' -OutFile (Join-Path $payload 'WebView2-x64.exe')
Invoke-WebRequest 'https://aka.ms/vc14/vc_redist.x64.exe' -OutFile (Join-Path $payload 'VC-redist-x64.exe')
foreach ($name in 'WebView2-x64.exe', 'VC-redist-x64.exe') {
  $signature = Get-AuthenticodeSignature (Join-Path $payload $name)
  if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notmatch 'Microsoft Corporation') {
    throw "Unexpected signature on $name"
  }
}
$compiler = Get-Command ISCC.exe -ErrorAction SilentlyContinue
if ($compiler) {
  & $compiler.Source desktop/installer.iss
} else {
  & (Join-Path ([Environment]::GetFolderPath('ProgramFilesX86')) 'Inno Setup 6/ISCC.exe') desktop/installer.iss
}
