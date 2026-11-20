# Garmin Signal installer for Windows (Windows PowerShell 5.1+ or PowerShell 7).
#
#   irm https://gitlab.com/nuthi.bng43/garmin_dashboard/-/raw/main/install/install.ps1 | iex
#
# Re-run the same command to upgrade. Your data stays in the "garmin-data" Docker volume.
#
# Optional environment variables:
#   GARMIN_SIGNAL_HOME         install folder (default: %LOCALAPPDATA%\GarminSignal)
#   GARMIN_SIGNAL_REF          git branch or tag to download the compose file from (default: main)
#   GARMIN_SIGNAL_COMPOSE_URL  full URL or local path of the compose file (overrides GARMIN_SIGNAL_REF)
#   COMPOSE_PROJECT_NAME       Docker Compose project name (default: garmin-signal)
#   GARMIN_SIGNAL_NO_BROWSER   set to 1 to skip opening the browser

function Install-GarminSignal {
    $ErrorActionPreference = 'Continue'
    $ProgressPreference = 'SilentlyContinue'   # makes Invoke-WebRequest much faster on 5.1
    try { [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12 } catch {}

    $repoRaw = 'https://gitlab.com/nuthi.bng43/garmin_dashboard/-/raw'
    $ref = if ($env:GARMIN_SIGNAL_REF) { $env:GARMIN_SIGNAL_REF } else { 'main' }
    $composeUrl = if ($env:GARMIN_SIGNAL_COMPOSE_URL) { $env:GARMIN_SIGNAL_COMPOSE_URL } else { "$repoRaw/$ref/docker-compose.yml" }
    $installDir = if ($env:GARMIN_SIGNAL_HOME) { $env:GARMIN_SIGNAL_HOME } else { Join-Path $env:LOCALAPPDATA 'GarminSignal' }
    $project = if ($env:COMPOSE_PROJECT_NAME) { $env:COMPOSE_PROJECT_NAME } else { 'garmin-signal' }

    Write-Host ''
    Write-Host 'Garmin Signal installer' -ForegroundColor Cyan

    # 1. Docker
    $dockerHelp = "Install Docker Desktop from https://www.docker.com/products/docker-desktop/ (its installer also sets up WSL2), start it, wait until it says 'Engine running', then run this command again."
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
        throw "Docker is not installed.`n$dockerHelp"
    }
    & docker info *> $null
    if ($LASTEXITCODE -ne 0) {
        throw "Docker is installed but not running.`nStart Docker Desktop, wait until it says 'Engine running', then run this command again.`nNo Docker Desktop yet? $dockerHelp"
    }
    & docker compose version *> $null
    if ($LASTEXITCODE -ne 0) {
        throw "Your Docker has no 'docker compose' command. Update Docker Desktop: https://www.docker.com/products/docker-desktop/"
    }

    # 2. Install folder, compose file and .env
    New-Item -ItemType Directory -Force -Path $installDir | Out-Null
    $composeFile = Join-Path $installDir 'docker-compose.yml'
    $envFile = Join-Path $installDir '.env'
    Write-Host "Installing into $installDir"
    $tmp = "$composeFile.download"
    try {
        if (Test-Path -LiteralPath $composeUrl -PathType Leaf) {
            Copy-Item -LiteralPath $composeUrl -Destination $tmp -Force -ErrorAction Stop
        } else {
            Invoke-WebRequest -UseBasicParsing -Uri $composeUrl -OutFile $tmp -ErrorAction Stop
        }
    } catch {
        Remove-Item -LiteralPath $tmp -Force -ErrorAction SilentlyContinue
        throw "Could not download $composeUrl`n$($_.Exception.Message)"
    }
    Move-Item -LiteralPath $tmp -Destination $composeFile -Force
    if (-not (Test-Path -LiteralPath $envFile)) {
        [IO.File]::WriteAllText($envFile, '')   # no BOM: Docker Compose cannot read one
    }

    # 3. Port: respect SIGNAL_PORT in .env, otherwise pick a free one and remember it
    $port = $null
    foreach ($line in [IO.File]::ReadAllLines($envFile)) {
        if ($line -match '^\s*(export\s+)?SIGNAL_PORT\s*=\s*["'']?(\d+)') { $port = [int]$Matches[2] }
    }
    if (-not $port) {
        # On an upgrade our own container may hold the port: free it first so it is detected as available.
        Push-Location $installDir
        try { & docker compose -p $project stop *> $null } finally { Pop-Location }
        foreach ($candidate in 8000..8010) {
            if (Test-PortFree $candidate) { $port = $candidate; break }
            Write-Host "Port $candidate is in use."
        }
        if (-not $port) {
            throw "Ports 8000-8010 are all in use. Add a free port to $envFile (for example SIGNAL_PORT=8123) and run this command again."
        }
        $text = [IO.File]::ReadAllText($envFile)
        if ($text.Length -gt 0 -and -not $text.EndsWith("`n")) { $text = "`r`n" } else { $text = '' }
        [IO.File]::AppendAllText($envFile, "${text}SIGNAL_PORT=$port`r`n")
    }

    # 4. Pull and (re)start
    Push-Location $installDir
    try {
        Write-Host 'Downloading the latest Garmin Signal image...'
        & docker compose -p $project pull
        if ($LASTEXITCODE -ne 0) { throw 'Downloading the image failed. Check your internet connection and run this command again.' }
        Write-Host 'Starting Garmin Signal...'
        & docker compose -p $project up -d --remove-orphans
        if ($LASTEXITCODE -ne 0) { throw "Starting the container failed. If the port is taken, change SIGNAL_PORT in $envFile and run this command again." }
    } finally { Pop-Location }

    # 5. Wait for the health check
    $url = "http://localhost:$port"
    Write-Host -NoNewline 'Waiting for Garmin Signal to start '
    $deadline = (Get-Date).AddSeconds(90)
    $healthy = $false
    while ((Get-Date) -lt $deadline) {
        try {
            $r = Invoke-WebRequest -UseBasicParsing -Uri "http://127.0.0.1:$port/api/health" -TimeoutSec 3 -ErrorAction Stop
            if ($r.StatusCode -eq 200) { $healthy = $true; break }
        } catch {}
        Write-Host -NoNewline '.'
        Start-Sleep -Seconds 2
    }
    Write-Host ''
    if (-not $healthy) {
        throw "Garmin Signal did not answer at $url within 90 seconds.`nSee what happened with:  docker compose -p $project logs  (run it in $installDir)"
    }

    if ($env:GARMIN_SIGNAL_NO_BROWSER -ne '1') {
        try { Start-Process $url } catch {}
    }

    $raw = "$repoRaw/$ref/install"
    Write-Host ''
    Write-Host "Garmin Signal is running at $url" -ForegroundColor Green
    Write-Host ''
    Write-Host 'Next steps:'
    Write-Host "  Open        $url  and connect your Garmin account there."
    Write-Host "  Stop        cd `"$installDir`"; docker compose -p $project stop"
    Write-Host "  Start       cd `"$installDir`"; docker compose -p $project start"
    Write-Host '  Upgrade     run the install command again (your data is kept).'
    Write-Host "  Uninstall   & ([scriptblock]::Create((irm $raw/uninstall.ps1)))"
    Write-Host '              Keeps your data. Add -DeleteData to also delete it; that cannot be undone.'
}

function Test-PortFree([int]$Port) {
    # Busy if something accepts connections on it...
    $client = New-Object Net.Sockets.TcpClient
    try {
        $wait = $client.BeginConnect('127.0.0.1', $Port, $null, $null)
        if ($wait.AsyncWaitHandle.WaitOne(300) -and $client.Connected) { return $false }
    } catch {} finally { $client.Close() }
    # ...or if we cannot bind it (taken, or in a range Windows reserves for Hyper-V/WSL).
    try {
        $listener = New-Object Net.Sockets.TcpListener ([Net.IPAddress]::Loopback, $Port)
        $listener.Start(); $listener.Stop()
        return $true
    } catch { return $false }
}

try {
    Install-GarminSignal
    $global:LASTEXITCODE = 0
} catch {
    Write-Host ''
    Write-Host $_.Exception.Message -ForegroundColor Red
    if ($MyInvocation.MyCommand.Path) { exit 1 }   # run as a file
    $global:LASTEXITCODE = 1                        # run via iex: do not close the user's window
}
