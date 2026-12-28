# Two algorithms x four Zipf workloads, sequential, six hours total.
# Stopfiles trigger graceful checkpoint after the current completed configuration.
$ErrorActionPreference = 'Stop'
$base = Split-Path $PSScriptRoot -Parent
$exe = Join-Path $base 'refine_v8.exe'
$dataDir = 'C:\Users\Administrator\Desktop\HH_Comparison\datasets\converted'
$outDir = Join-Path $base 'v8_six_hours_results'
New-Item -ItemType Directory -Force -Path $outDir | Out-Null
if (!(Test-Path -LiteralPath $exe)) { throw "Missing $exe; compile first." }

Write-Host 'Preparing new-only parameter manifests; excludes V5, V7 and locally recorded V6 configurations...' -ForegroundColor Cyan
& py (Join-Path $PSScriptRoot 'make_v8_candidates.py')
if ($LASTEXITCODE -ne 0) { throw 'Candidate generation failed. No experiment started.' }

$started = Get-Date
$globalEnd = $started.AddHours(6)
$jobs = @(
    @{Kind='cm'; Tag='07'; Alpha='0.7'},
    @{Kind='cm'; Tag='1.5'; Alpha='1.5'},
    @{Kind='cm'; Tag='3.0'; Alpha='3.0'},
    @{Kind='cm'; Tag='5.0'; Alpha='5.0'},
    @{Kind='count'; Tag='07'; Alpha='0.7'},
    @{Kind='count'; Tag='1.5'; Alpha='1.5'},
    @{Kind='count'; Tag='3.0'; Alpha='3.0'},
    @{Kind='count'; Tag='5.0'; Alpha='5.0'}
)
Write-Host "V8 start=$started; six-hour deadline=$globalEnd; eight sequential jobs." -ForegroundColor Cyan

for ($i=0; $i -lt $jobs.Count; $i++) {
    $job = $jobs[$i]
    $kind = $job.Kind; $tag = $job.Tag; $alpha = $job.Alpha
    $remainingJobs = $jobs.Count - $i
    $secondsLeft = ($globalEnd - (Get-Date)).TotalSeconds
    if ($secondsLeft -le 45) { Write-Warning 'Six-hour deadline reached; no more jobs started.'; break }
    # Dynamically redistribute unused time from earlier jobs; leave a safety margin.
    $slotSeconds = [math]::Max(1,[math]::Floor(($secondsLeft - 30)/$remainingJobs))
    $slotEnd = (Get-Date).AddSeconds($slotSeconds)
    $inputPath = Join-Path $dataDir "zipf_${alpha}_2m.dat"
    $manifest = Join-Path $PSScriptRoot "candidates\${kind}_zipf${tag}.txt"
    $csv = Join-Path $outDir "${kind}_zipf${tag}_v8.csv"
    $checkpoint = "${csv}.checkpoint"
    $stopfile = Join-Path $outDir "${kind}_zipf${tag}.stop"
    $log = Join-Path $outDir "${kind}_zipf${tag}.log"
    $errlog = Join-Path $outDir "${kind}_zipf${tag}.error.log"
    if (!(Test-Path -LiteralPath $inputPath) -or !(Test-Path -LiteralPath $manifest)) {
        Write-Warning "Missing data or manifest: $kind Zipf $alpha; skipping.";continue
    }
    $resume = if (Test-Path -LiteralPath $checkpoint) { '1' } else { '0' }
    $alreadyDone = $false
    if ((Test-Path -LiteralPath $csv) -and (Test-Path -LiteralPath $log) -and $resume -eq '0') {
        $doneLine = Select-String -LiteralPath $log -Pattern '^DONE ' -Quiet
        if ($doneLine) {$alreadyDone = $true}
    }
    if ($alreadyDone) {Write-Host "Already finished $kind Zipf $alpha";continue}
    if ((Test-Path -LiteralPath $csv) -and $resume -eq '0') {
        throw "Existing output without checkpoint: $csv. To avoid accidental reruns, inspect it before restarting."
    }
    Remove-Item -LiteralPath $stopfile -Force -ErrorAction SilentlyContinue
    $expected = (Get-Content -LiteralPath $manifest | Measure-Object -Line).Lines
    Write-Host "START $($i+1)/8 $kind Zipf $alpha; new candidates=$expected; resume=$resume; deadline=$slotEnd" -ForegroundColor Cyan
    # Quote paths because Start-Process joins ArgumentList with spaces on Windows.
    $argsList = @($kind,('"'+$inputPath+'"'),('"'+$csv+'"'),$resume,'0','20',('"'+$manifest+'"'),('"'+$stopfile+'"'))
    $p = Start-Process -FilePath $exe -ArgumentList $argsList -PassThru -WorkingDirectory $base -RedirectStandardOutput $log -RedirectStandardError $errlog
    $paused = $false
    while ($true) {
        $p.Refresh()
        if ($p.HasExited) { break }
        if ((Get-Date) -ge $slotEnd -or (Get-Date) -ge $globalEnd.AddSeconds(-20)) {
            New-Item -ItemType File -Path $stopfile -Force | Out-Null
            Write-Host "TIME LIMIT: asking $kind Zipf $alpha to save checkpoint and stop..." -ForegroundColor Yellow
            $paused=$true
            break
        }
        Start-Sleep -Seconds 2
    }
    if ($paused) {
        $graceEnd = (Get-Date).AddSeconds(15)
        while ((Get-Date) -lt $graceEnd) {
            $p.Refresh();if ($p.HasExited) {break};Start-Sleep -Milliseconds 500
        }
        $p.Refresh()
        if (-not $p.HasExited) {
            Write-Warning "Graceful stop took too long; forcing stop. Last checkpoint should still be valid."
            Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue
        }
    }
    $p.WaitForExit()
    $p.Refresh()
    Write-Host "END $kind Zipf $alpha; exit=$($p.ExitCode); checkpoint=$((Test-Path -LiteralPath $checkpoint)); result=$csv" -ForegroundColor Green
}
Write-Host "ALL V8 jobs processed. Elapsed hours=$([math]::Round(((Get-Date)-$started).TotalHours,3)) Results: $outDir" -ForegroundColor Cyan
