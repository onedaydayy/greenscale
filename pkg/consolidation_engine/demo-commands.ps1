# GreenScale Consolidation Engine Demo Commands
# Run these commands during your presentation

Write-Host "=== CONSOLIDATION ENGINE DEMO ===" -ForegroundColor Green
Write-Host ""

# Set kubeconfig
$env:KUBECONFIG="$pwd\k3s-config.yaml"

# 1. Show running pods
Write-Host "1. Checking Consolidation Engine Status..." -ForegroundColor Yellow
kubectl get pods -n greenscale -l app=consolidation-engine
Write-Host ""
Read-Host "Press Enter to continue"

# 2. Show live logs
Write-Host "2. Showing Live Logs..." -ForegroundColor Yellow
kubectl logs -n greenscale deploy/consolidation-engine --tail=15
Write-Host ""
Read-Host "Press Enter to continue"

# 3. Show periodic analysis in logs
Write-Host "3. Checking Periodic Analysis..." -ForegroundColor Yellow
kubectl logs -n greenscale deploy/consolidation-engine --tail=50 | Select-String "periodic|carbon|temp|consolidation"
Write-Host ""
Read-Host "Press Enter to continue"

# 4. Show service details
Write-Host "4. Service Endpoints..." -ForegroundColor Yellow
kubectl get svc -n greenscale consolidation-engine
Write-Host ""
Read-Host "Press Enter to continue"

# 5. Test gRPC endpoint
Write-Host "5. Testing gRPC Endpoint (dry-run)..." -ForegroundColor Yellow
Write-Host "Command: kubectl exec -n greenscale deploy/decision-engine -- grpcurl -plaintext -d '{\"dry_run\": true}' consolidation-engine:50052 consolidationengine.ConsolidationEngine/TriggerConsolidation"
kubectl exec -n greenscale deploy/decision-engine -- sh -c "echo '{\"dry_run\": true}' | grpcurl -plaintext -d @ consolidation-engine:50052 consolidationengine.ConsolidationEngine/TriggerConsolidation 2>/dev/null || echo 'Note: grpcurl not available in container'"
Write-Host ""
Read-Host "Press Enter to continue"

# 6. Show all GreenScale services
Write-Host "6. All GreenScale Services Status..." -ForegroundColor Yellow
kubectl get pods -n greenscale
Write-Host ""
Read-Host "Press Enter to continue"

# 7. Show environmental configuration
Write-Host "7. Environmental Configuration..." -ForegroundColor Yellow
kubectl describe deploy consolidation-engine -n greenscale | Select-String "PORT|LOCATION|ZONE|SIGNALS" -Context 0,1
Write-Host ""

Write-Host "=== DEMO COMPLETE ===" -ForegroundColor Green
Write-Host ""
Write-Host "Key Highlights:" -ForegroundColor Cyan
Write-Host "- Consolidation Engine is RUNNING" -ForegroundColor White
Write-Host "- Periodic analysis every 5 minutes" -ForegroundColor White
Write-Host "- Environmental-aware (carbon + temperature)" -ForegroundColor White
Write-Host "- gRPC API on port 50052" -ForegroundColor White
Write-Host "- Prometheus metrics on port 9000" -ForegroundColor White
