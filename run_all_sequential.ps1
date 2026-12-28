$ErrorActionPreference = "Stop"

$jobs = @(
    # 确认各 Sketch 的运行命令后，在这里依次填写
)

foreach ($job in $jobs) {
    Write-Host "开始运行：$($job.Name)" -ForegroundColor Cyan

    & py $job.Script @($job.Args)

    if ($LASTEXITCODE -ne 0) {
        throw "$($job.Name) 运行失败，停止后续实验"
    }

    Write-Host "完成：$($job.Name)" -ForegroundColor Green
}

Write-Host "全部实验完成！" -ForegroundColor Green
