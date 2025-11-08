# GreenScale Monitoring Stack Launcher
# This script starts Grafana and Prometheus for real-time monitoring

Write-Host "🌱 Starting GreenScale Monitoring Stack..." -ForegroundColor Green
Write-Host ""

# Check if Docker is running
$dockerStatus = docker info 2>&1
if ($LASTEXITCODE -ne 0) {
    Write-Host "❌ Docker is not running. Please start Docker Desktop first." -ForegroundColor Red
    exit 1
}

# Navigate to monitoring directory
$scriptPath = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $scriptPath

Write-Host "📦 Starting services with Docker Compose..." -ForegroundColor Cyan
docker-compose up -d

if ($LASTEXITCODE -eq 0) {
    Write-Host ""
    Write-Host "✅ Monitoring stack started successfully!" -ForegroundColor Green
    Write-Host ""
    Write-Host "📊 Access your dashboards:" -ForegroundColor Yellow
    Write-Host "   Grafana:    http://localhost:3000" -ForegroundColor White
    Write-Host "               Username: admin" -ForegroundColor Gray
    Write-Host "               Password: greenscale" -ForegroundColor Gray
    Write-Host ""
    Write-Host "   Prometheus: http://localhost:9090" -ForegroundColor White
    Write-Host "   Metrics:    http://localhost:9100/metrics" -ForegroundColor White
    Write-Host ""
    Write-Host "📝 To import the dashboard:" -ForegroundColor Cyan
    Write-Host "   1. Login to Grafana" -ForegroundColor White
    Write-Host "   2. Go to Dashboards → Import" -ForegroundColor White
    Write-Host "   3. Upload grafana-dashboard.json" -ForegroundColor White
    Write-Host "   4. Select 'Prometheus' as data source" -ForegroundColor White
    Write-Host ""
    Write-Host "🛑 To stop monitoring:" -ForegroundColor Yellow
    Write-Host "   docker-compose down" -ForegroundColor White
    Write-Host ""
    
    # Ask if user wants to open browser
    $response = Read-Host "Would you like to open Grafana in your browser now? (y/n)"
    if ($response -eq 'y' -or $response -eq 'Y') {
        Start-Sleep -Seconds 5  # Give Grafana time to start
        Start-Process "http://localhost:3000"
    }
} else {
    Write-Host "❌ Failed to start monitoring stack" -ForegroundColor Red
    Write-Host "Check the error messages above for details" -ForegroundColor Yellow
}
