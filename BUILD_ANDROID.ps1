param(
  [ValidatePattern('^[A-Za-z0-9.-]+$')][string]$ServerHost = '10.0.2.2',
  [ValidateRange(1,65535)][int]$ApiPort = 8000,
  [ValidateRange(1,65535)][int]$MapPort = 8090,
  [switch]$Install
)
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
foreach ($module in @('client','driver')) {
  Push-Location (Join-Path $root "android\$module")
  try {
    $task = if ($Install) { ':app:installDebug' } else { ':app:assembleDebug' }
    & .\gradlew.bat $task '-PvexaPreview=false' '-PvexaDirectLocal=true' "-PvexaServerHost=$ServerHost" "-PvexaApiPort=$ApiPort" "-PvexaMapPort=$MapPort"
    if ($LASTEXITCODE -ne 0) { throw "Gradle failed for $module ($LASTEXITCODE)." }
  } finally { Pop-Location }
}
