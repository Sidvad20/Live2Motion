# Report the seconds from starting a Live2Motion executable to its window showing.
# Usage: packaging/measure_startup.ps1 -Exe <path> [-Runs 3] [-MaxSeconds 0]
# Fails if the window never appears, or if the fastest run exceeds -MaxSeconds (0 = no limit).
param(
  [Parameter(Mandatory)][string]$Exe,
  [int]$Runs = 3,
  [double]$MaxSeconds = 0
)
$ErrorActionPreference = "Stop"
$Exe = (Resolve-Path $Exe).Path
$name = [IO.Path]::GetFileNameWithoutExtension($Exe)
if (Get-Process -Name $name -ErrorAction SilentlyContinue) { throw "$name is already running; close it first." }
$times = @()
foreach ($run in 1..$Runs) {
  $clock = [Diagnostics.Stopwatch]::StartNew()
  Start-Process -FilePath $Exe
  # The single-file build shows its window from a child process of the same name.
  do {
    Start-Sleep -Milliseconds 50
    $window = Get-Process -Name $name -ErrorAction SilentlyContinue | Where-Object MainWindowTitle -eq "Live2Motion"
  } until ($window -or $clock.Elapsed.TotalSeconds -gt 120)
  $seconds = [math]::Round($clock.Elapsed.TotalSeconds, 2)
  $window | ForEach-Object { $_.CloseMainWindow() | Out-Null }
  $deadline = (Get-Date).AddSeconds(30)
  while ((Get-Process -Name $name -ErrorAction SilentlyContinue) -and (Get-Date) -lt $deadline) { Start-Sleep -Milliseconds 200 }
  Get-Process -Name $name -ErrorAction SilentlyContinue | Stop-Process -Force
  if (-not $window) { throw "No Live2Motion window after 120 seconds." }
  Write-Host "run ${run}: window after $seconds s"
  $times += $seconds
}
$best = ($times | Measure-Object -Minimum).Minimum
if ($MaxSeconds -gt 0 -and $best -gt $MaxSeconds) { throw "Fastest start took $best s; the limit is $MaxSeconds s." }
