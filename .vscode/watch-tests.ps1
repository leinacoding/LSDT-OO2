$ErrorActionPreference = 'Stop'

$projectRoot = Split-Path -Parent $PSScriptRoot
$python = Join-Path $projectRoot 'venv\Scripts\python.exe'
if (-not (Test-Path $python)) {
    throw "Project Python executable not found: $python"
}

Set-Location $projectRoot
$watchers = New-Object 'System.Collections.Generic.List[System.IO.FileSystemWatcher]'
$sourceIdentifiers = New-Object 'System.Collections.Generic.List[string]'
$watchDirectories = @('portal', 'config', 'templates', 'static')
$eventNames = @('Changed', 'Created', 'Deleted', 'Renamed')
$index = 0

foreach ($directory in $watchDirectories) {
    $path = Join-Path $projectRoot $directory
    if (-not (Test-Path $path -PathType Container)) {
        continue
    }

    $watcher = New-Object System.IO.FileSystemWatcher
    $watcher.Path = $path
    $watcher.Filter = '*'
    $watcher.IncludeSubdirectories = $true
    $watcher.NotifyFilter = [System.IO.NotifyFilters]'FileName, LastWrite, DirectoryName'
    $watcher.EnableRaisingEvents = $true

    foreach ($eventName in $eventNames) {
        $sourceIdentifier = "DjangoTestWatcher${index}${eventName}"
        Register-ObjectEvent -InputObject $watcher -EventName $eventName -SourceIdentifier $sourceIdentifier | Out-Null
        $sourceIdentifiers.Add($sourceIdentifier)
    }

    $watchers.Add($watcher)
    $index++
}

if ($watchers.Count -eq 0) {
    throw 'No project directories are available to watch.'
}

Write-Output 'Starting Django test watcher'
Write-Output 'Django test watcher ready'
Write-Output 'Watching portal, config, templates, and static for Python, HTML, CSS, and JavaScript changes.'

try {
    while ($true) {
        $event = Wait-Event -Timeout 1
        if (-not $event) {
            continue
        }

        $runTests = $false
        $lastChange = Get-Date
        do {
            if ($event) {
                $changedPath = $event.SourceEventArgs.FullPath
                Remove-Event -EventIdentifier $event.EventIdentifier
                $extension = [System.IO.Path]::GetExtension($changedPath).ToLowerInvariant()
                if ($extension -in @('.py', '.html', '.css', '.js')) {
                    $runTests = $true
                }
                $lastChange = Get-Date
            }

            if ((Get-Date) - $lastChange -lt [TimeSpan]::FromMilliseconds(750)) {
                $event = Wait-Event -Timeout 0.2
            }
            else {
                $event = $null
            }
        } while ($event)

        if ($runTests) {
            Write-Output ("Change detected at {0}; running Django tests." -f (Get-Date))
            & $python manage.py test
            $exitCode = $LASTEXITCODE
            if ($exitCode -eq 0) {
                Write-Output 'Django tests passed.'
            }
            else {
                Write-Output ("Django tests failed (exit code {0})." -f $exitCode)
            }
        }
    }
}
finally {
    foreach ($sourceIdentifier in $sourceIdentifiers) {
        Unregister-Event -SourceIdentifier $sourceIdentifier
    }
    foreach ($watcher in $watchers) {
        $watcher.EnableRaisingEvents = $false
        $watcher.Dispose()
    }
}
