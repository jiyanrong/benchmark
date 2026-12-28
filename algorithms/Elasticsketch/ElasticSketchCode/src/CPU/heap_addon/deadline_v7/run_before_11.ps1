# Sequential refinement on four Zipf datasets, both algorithms; no duplicate V5 work.
# Hard stop before 11:00 the following morning (local Windows time).
$ErrorActionPreference = 'Stop'
$base = Split-Path $PSScriptRoot -Parent
$exe = Join-Path $base 'deadline_v7.exe'
$dataDir = 'C:\Users\Administrator\Desktop\HH_Comparison\datasets\converted'
$resultsDir = Join-Path $base 'deadline_v7_results'
New-Item -ItemType Directory -Force -Path $resultsDir | Out-Null
if (!(Test-Path $exe)) { throw "Executable missing: $exe. Run compilation first." }
$cutoff = (Get-Date).Date.AddDays(1).AddHours(10).AddMinutes(50)
$maxJobMinutes = 45
$jobs = @(
    @{Kind='cm';Tag='07';Name='0.7'},
    @{Kind='cm';Tag='1.5';Name='1.5'},
    @{Kind='cm';Tag='3.0';Name='3.0'},
    @{Kind='cm';Tag='5.0';Name='5.0'},
    @{Kind='count';Tag='07';Name='0.7'},
    @{Kind='count';Tag='1.5';Name='1.5'},
    @{Kind='count';Tag='3.0';Name='3.0'},
    @{Kind='count';Tag='5.0';Name='5.0'}
)
Write-Host "Eight bounded integer refinement jobs; hard cutoff: $cutoff" -ForegroundColor Cyan
foreach ($job in $jobs) {
    if ((Get-Date) -ge $cutoff) { Write-Warning 'Deadline reached. No new jobs started.'; break }
    $kind = $job.Kind
    $tag = $job.Tag
    $dat = Join-Path $dataDir "zipf_$($job.Name)_2m.dat"
    $manifest = Join-Path $PSScriptRoot "candidates\${kind}_zipf${tag}.txt"
    $output = Join-Path $resultsDir "${kind}_zipf${tag}_refined.csv"
    $checkpoint = "$output.checkpoint"
    $log = Join-Path $resultsDir "${kind}_zipf${tag}.log"
    $errlog = Join-Path $resultsDir "${kind}_zipf${tag}.error.log"
    if (!(Test-Path $dat) -or !(Test-Path $manifest)) { Write-Warning "Missing input for $kind/$tag"; continue }
    $expected = @(Get-Content $manifest).Count * 3
    if ((Test-Path $output) -and !(Test-Path $checkpoint)) {
        $actual = @((Get-Content $output) | Select-Object -Skip 1).Count
        if ($actual -eq $expected) {
            Write-Host "Already complete: $kind Zipf $tag ($actual rows)" -ForegroundColor Green
            continue
        }
    }
    $resume = if (Test-Path $checkpoint) { '1' } else { '0' }
    Write-Host "START $kind / Zipf $tag; expected $expected rows, resume=$resume" -ForegroundColor Cyan
    $argsList = @($kind,$dat,$output,$resume,'0','20',$manifest)
    $proc = Start-Process -FilePath $exe -ArgumentList $argsList -PassThru -WorkingDirectory $base -RedirectStandardOutput $log -RedirectStandardError $errlog
    $started = Get-Date
    while (-not $proc.HasExited) {
        if ((Get-Date) -ge $cutoff -or ((Get-Date)-$started).TotalMinutes -ge $maxJobMinutes) {
            Write-Warning "Stopping $kind / Zipf $tag at time limit (existing checkpoint is preserved)."
            Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
            break
        }
        Start-Sleep -Seconds 5
        $proc.Refresh()
    }
    $proc.WaitForExit()
    Write-Host "END $kind Zipf $tag; exit=$($proc.ExitCode); output=$output" -ForegroundColor Green
}
Write-Host 'All scheduled refinement jobs processed or stopped at cutoff.' -ForegroundColor Cyan
