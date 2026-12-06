<# Native WMR Studio startup diagnostic.
   - GUI apps return to PowerShell immediately even if healthy.
   - Does not install a runtime, modify Data Center, alter saves or kill processes.
   - Prints running process/window info, local startup milestones and related
     Windows Application crash records when an unexpected exit is observed.
#>
[CmdletBinding()]
param(
    [string]$ExePath = (Join-Path $PSScriptRoot 'out\x64\Wmr.Studio\Release\WMR-Studio.exe'),
    [ValidateRange(1,15)]
    [int]$ObserveSeconds = 4,
    [switch]$NoLaunch
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Show-StudioProcess([System.Diagnostics.Process]$process) {
    $process.Refresh()
    Write-Host "[WMR DIAG] PID: $($process.Id)"
    if ($process.HasExited) {
        $exit = [BitConverter]::ToUInt32(
            [BitConverter]::GetBytes([int]$process.ExitCode), 0).ToString('X8')
        Write-Host "[WMR DIAG] EXITED; exit code: 0x$exit"
        return $false
    }
    Write-Host "[WMR DIAG] RUNNING"
    Write-Host "[WMR DIAG] Responding: $($process.Responding)"
    Write-Host "[WMR DIAG] MainWindowHandle: $($process.MainWindowHandle)"
    Write-Host "[WMR DIAG] MainWindowTitle: $($process.MainWindowTitle)"
    if ($process.MainWindowHandle -eq 0) {
        Write-Warning "Processus actif mais aucune fenetre principale detectee : inspecter les etapes dans startup.log."
    } else {
        Write-Host "[WMR DIAG] La fenetre existe. Verifiez Alt+Tab et la barre des taches."
    }
    return $true
}

try {
    $existing = @(Get-Process -Name 'WMR-Studio' -ErrorAction SilentlyContinue)
    $start = Get-Date
    $exited = $false
    if ($existing.Count -gt 0) {
        Write-Host "[WMR DIAG] $($existing.Count) instance(s) deja en cours. Aucun nouveau lancement."
        foreach ($process in $existing) {
            $null = Show-StudioProcess $process
        }
    } elseif ($NoLaunch) {
        Write-Host "[WMR DIAG] Aucune instance WMR Studio active; -NoLaunch precise."
    } else {
        if (-not (Test-Path -LiteralPath $ExePath -PathType Leaf)) {
            throw "WMR_STUDIO_EXE_NOT_FOUND: compilez d'abord Build-Native.ps1 -Mode Studio"
        }
        $exe = (Resolve-Path -LiteralPath $ExePath).ProviderPath
        Write-Host "[WMR DIAG] Lancement du seul WMR Studio (pas de Data Center)."
        Write-Host "[WMR DIAG] EXE: $exe"
        $process = Start-Process -FilePath $exe -WorkingDirectory (Split-Path -Parent $exe) -PassThru
        Start-Sleep -Seconds $ObserveSeconds
        $running = Show-StudioProcess $process
        $exited = -not $running
    }

    $log = Join-Path $env:LOCALAPPDATA 'WMR\Studio\startup.log'
    Write-Host "[WMR DIAG] Startup trace: $log"
    if (Test-Path -LiteralPath $log -PathType Leaf) {
        Get-Content -LiteralPath $log -Tail 40
    } else {
        Write-Warning "startup.log absent. Le processus peut avoir echoue avant wWinMain, ou cette version ne dispose pas encore du traceur."
    }

    if ($exited) {
        Write-Host "[WMR DIAG] Recherche limitee d'erreurs Application Windows depuis le lancement..."
        try {
            $records = @(Get-WinEvent -FilterHashtable @{
                LogName = 'Application'
                StartTime = $start.AddSeconds(-3)
                Id = 1000, 1001, 1026
            } -ErrorAction SilentlyContinue |
                Where-Object { $_.Message -match 'WMR-Studio|Microsoft\.UI\.Xaml' } |
                Select-Object -First 4)
            if ($records.Count -eq 0) {
                Write-Host "[WMR DIAG] Aucun rapport de crash correspondant trouve."
            } else {
                foreach ($item in $records) {
                    Write-Host "[WMR DIAG] EventID=$($item.Id) $($item.TimeCreated) $($item.ProviderName)"
                    Write-Host ($item.Message -split '\r?\n' | Select-Object -First 12)
                }
            }
        } catch {
            Write-Host "[WMR DIAG] Lecture des journaux Windows indisponible : ce n'est pas bloquant."
        }
    }
    Write-Host "[SAFE] Aucun mod, DLL, sauvegarde ou fichier de Data Center modifie."
} catch {
    Write-Error "[WMR DIAG] $($_.Exception.Message)"
    exit 2
}
