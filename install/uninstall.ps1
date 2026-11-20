# Garmin Signal uninstaller for Windows.
#
#   Keep your data (re-installing brings it back):
#     & ([scriptblock]::Create((irm https://gitlab.com/nuthi.bng43/garmin_dashboard/-/raw/main/install/uninstall.ps1)))
#   Delete everything, including your data (asks you to type DELETE):
#     & ([scriptblock]::Create((irm https://gitlab.com/nuthi.bng43/garmin_dashboard/-/raw/main/install/uninstall.ps1))) -DeleteData
#
# Honours GARMIN_SIGNAL_HOME and COMPOSE_PROJECT_NAME like install.ps1.
param([switch]$DeleteData)

function Uninstall-GarminSignal([bool]$DeleteData) {
    $ErrorActionPreference = 'Continue'
    $installDir = if ($env:GARMIN_SIGNAL_HOME) { $env:GARMIN_SIGNAL_HOME } else { Join-Path $env:LOCALAPPDATA 'GarminSignal' }
    $project = if ($env:COMPOSE_PROJECT_NAME) { $env:COMPOSE_PROJECT_NAME } else { 'garmin-signal' }

    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { throw 'Docker is not installed, so there is nothing to remove.' }
    & docker info *> $null
    if ($LASTEXITCODE -ne 0) { throw 'Docker is not running. Start Docker Desktop and run this command again.' }

    if ($DeleteData) {
        Write-Host ''
        Write-Host 'WARNING: this permanently deletes all Garmin Signal data on this computer' -ForegroundColor Red
        Write-Host '(synced history, journal entries, settings). It cannot be undone.' -ForegroundColor Red
        $answer = Read-Host 'Type DELETE to confirm'
        if ($answer -cne 'DELETE') { throw 'Cancelled. Nothing was removed.' }
    }

    Write-Host "Stopping and removing the Garmin Signal containers (project '$project')..."
    $containers = @(& docker ps -aq --filter "label=com.docker.compose.project=$project")
    if ($containers.Count -gt 0) {
        & docker rm -f $containers | Out-Null
        if ($LASTEXITCODE -ne 0) { throw 'Could not remove the containers.' }
    }
    $networks = @(& docker network ls -q --filter "label=com.docker.compose.project=$project")
    if ($networks.Count -gt 0) { & docker network rm $networks | Out-Null }

    if (-not $DeleteData) {
        Write-Host ''
        Write-Host 'Garmin Signal is removed. Your data was kept; installing again brings it back.' -ForegroundColor Green
        Write-Host 'To delete the data too, run the uninstall command again with -DeleteData.'
        return
    }

    $volumes = @(& docker volume ls -q --filter "label=com.docker.compose.project=$project")
    foreach ($volume in $volumes) {
        & docker volume rm $volume | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "Could not delete the volume $volume." }
        Write-Host "Deleted volume $volume"
    }
    foreach ($name in 'docker-compose.yml', '.env') {
        Remove-Item -LiteralPath (Join-Path $installDir $name) -Force -ErrorAction SilentlyContinue
    }
    if ((Test-Path -LiteralPath $installDir) -and -not (Get-ChildItem -LiteralPath $installDir -Force)) {
        Remove-Item -LiteralPath $installDir -Force
    }
    Write-Host ''
    Write-Host 'Garmin Signal and all its data are deleted.' -ForegroundColor Green
}

try {
    Uninstall-GarminSignal $DeleteData.IsPresent
    $global:LASTEXITCODE = 0
} catch {
    Write-Host ''
    Write-Host $_.Exception.Message -ForegroundColor Red
    if ($MyInvocation.MyCommand.Path) { exit 1 }
    $global:LASTEXITCODE = 1
}
