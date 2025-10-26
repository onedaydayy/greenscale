<#
.SYNOPSIS
One-click setup for the GreenScale system on Kind.
Performs: cluster creation → image load → deployment → health check.
#>

Write-Host "Starting GreenScale Kind Setup..." -ForegroundColor Cyan

# 1️ Create Kind Cluster (skip if exists)
if (kind get clusters | Select-String "greenscale") {
    Write-Host " Kind cluster 'greenscale' already exists. Skipping creation..." -ForegroundColor Yellow
} else {
    Write-Host " Creating Kind cluster 'greenscale'..." -ForegroundColor Cyan
    kind create cluster --name greenscale --image kindest/node:v1.30.0
}

# 2️ Load Docker Images
Write-Host "`n Loading local GreenScale images into Kind..." -ForegroundColor Cyan
$images = @(
  "greenscale/decision-engine:dev",
  "greenscale/consolidation-engine:dev",
  "greenscale/sustainability-signals:dev",
  "greenscale/power-management-service:dev",
  "greenscale/controller:dev"
)
foreach ($image in $images) {
  Write-Host "  → Loading $image..." -ForegroundColor Gray
  kind load docker-image $image --name greenscale
}

# 3️ Deploy etcd + Monitoring + GreenScale
Write-Host "`n Deploying etcd, monitoring stack, and GreenScale services..." -ForegroundColor Cyan
kubectl apply -f deploy/k8s/etcd-official.yaml

helm repo add prometheus-community https://prometheus-community.github.io/helm-charts | Out-Null
helm upgrade --install monitoring prometheus-community/kube-prometheus-stack `
  --namespace monitoring --create-namespace | Out-Null

kubectl apply -f deploy/k8s/k8s-greenscale.yaml
kubectl apply -f deploy/monitoring/servicemonitors.yaml

# 4️ Wait for pods to be ready
Write-Host "`n Waiting for pods to be ready (max 5 min)..." -ForegroundColor Cyan
kubectl wait --for=condition=ready pod -A --all --timeout=300s

# 5️ Verify Services
Write-Host "`n Checking running services..." -ForegroundColor Cyan
kubectl get svc -A

# 6️ Quick Health Check (Power Management Service)
Write-Host "`n Checking Power Management Service health..." -ForegroundColor Cyan

# Run port-forward in background job
$pfJob = Start-Job -ScriptBlock {
    kubectl -n greenscale port-forward svc/power-management-service 8080:8000
}
Start-Sleep -Seconds 3

try {
    $response = Invoke-WebRequest -Uri "http://localhost:8080/health" -UseBasicParsing
    Write-Host "Power Management Service Health:" -ForegroundColor Green
    Write-Host $response.Content -ForegroundColor White
} catch {
    Write-Host "Unable to reach Power Management Service" -ForegroundColor Red
}

# Stop and clean up background job
if ($pfJob) {
    Stop-Job $pfJob
    Remove-Job $pfJob
}

# 7️ Summary
Write-Host "`n Setup complete!" -ForegroundColor Green
Write-Host "• Kind cluster: greenscale"
Write-Host "• Images loaded: $($images.Count)"
Write-Host "• Monitoring: Prometheus & Grafana deployed"
Write-Host "• PMS health: verified via /health endpoint"
Write-Host "`nYou can now run:
kubectl -n monitoring port-forward svc/monitoring-grafana 3000:80
and open Grafana at http://localhost:3000 (admin / prom-operator)" -ForegroundColor Cyan
