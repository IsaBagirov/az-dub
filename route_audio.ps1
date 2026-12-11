param(
    [ValidateSet("cable", "speakers", "restore")]
    [string]$Mode = "cable",
    [string]$Name = ""
)
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false
Import-Module AudioDeviceCmdlets -ErrorAction Stop

$playback = Get-AudioDevice -List | Where-Object { $_.Type -eq "Playback" }
$current = Get-AudioDevice -Playback
Write-Output ("PREV=" + $current.Name)

switch ($Mode) {
    "cable"    { $target = $playback | Where-Object { $_.Name -like "CABLE Input*" } | Select-Object -First 1 }
    "speakers" { $target = $playback | Where-Object { $_.Name -like "Speakers*" } | Select-Object -First 1 }
    "restore"  { $target = $playback | Where-Object { $_.Name -eq $Name } | Select-Object -First 1 }
}

if (-not $target -and $Mode -eq "speakers") {
    $target = $playback | Where-Object { $_.Name -notlike "CABLE*" } | Select-Object -First 1
}
if (-not $target) { throw "Uygun playback cihazi tapilmadi" }

Set-AudioDevice -Index $target.Index | Out-Null
Write-Output ("DEFAULT=" + (Get-AudioDevice -Playback).Name)
