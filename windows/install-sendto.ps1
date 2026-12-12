<#
.SYNOPSIS
  Adds "drawio2vsdx (Visio)" to Explorer's Send To menu (right click a .drawio file -> Send to).

.DESCRIPTION
  Creates a shortcut in the user's SendTo folder (shell:sendto) that runs
  drawio2vsdx-sendto.cmd from this folder. Nothing else on the machine is changed and no
  administrator rights are needed. Run again with -Uninstall to remove the shortcut.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File install-sendto.ps1
  powershell -ExecutionPolicy Bypass -File install-sendto.ps1 -Uninstall
#>
param(
    [string]$ExeDir = $PSScriptRoot,
    [string]$SendTo = [Environment]::GetFolderPath('SendTo'),
    [string]$Name = 'drawio2vsdx (Visio)',
    [switch]$Uninstall
)
$ErrorActionPreference = 'Stop'
$lnk = Join-Path $SendTo "$Name.lnk"
if ($Uninstall) {
    if (Test-Path -LiteralPath $lnk) { Remove-Item -LiteralPath $lnk; Write-Host "Removed: $lnk" } else { Write-Host "Not installed: $lnk" }
    exit 0
}
$cmd = Join-Path $ExeDir 'drawio2vsdx-sendto.cmd'
$exe = Join-Path $ExeDir 'drawio2vsdx.exe'
foreach ($f in $cmd, $exe) {
    if (-not (Test-Path -LiteralPath $f)) { throw "Missing $f - keep install-sendto.ps1 next to drawio2vsdx.exe and drawio2vsdx-sendto.cmd" }
}
New-Item -ItemType Directory -Force -Path $SendTo | Out-Null
$shell = New-Object -ComObject WScript.Shell
$s = $shell.CreateShortcut([string]$lnk)
$s.TargetPath = [string]$cmd
$s.WorkingDirectory = [string]$ExeDir
$s.IconLocation = "$exe,0"
$s.Description = 'Convert draw.io diagrams to Visio .vsdx (drawio2vsdx)'
$s.Save()
Write-Host "Installed: $lnk"
Write-Host "Right click .drawio files (or a folder) -> Send to -> $Name"
