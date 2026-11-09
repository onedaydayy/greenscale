# GreenScale Environment Setup & Verification

> **Complete guide: Deployment, Verification, and Troubleshooting**

This comprehensive guide covers automated deployment, manual setup, post-deployment verification, service testing, and troubleshooting for the GreenScale energy-aware Kubernetes platform.

## Prerequisites

- Docker Engine 24+ with the Compose plugin (`docker compose`), or Docker Desktop on Windows or macOS
- Sufficient local resources (~20 GB disk, ~4 GB RAM free) to build images and run Multipass VMs
- Multipass 1.13+ (Windows/macOS/Linux) with virtualization enabled (Hyper-V/VirtualBox/WHPX)
- kubectl 1.30+ installed on your host
- Helm 3.12+
- GitHub account with permission to create a Personal Access Token (PAT) for GHCR pushes

> Windows users: run the Multipass commands from an elevated PowerShell session. Linux/macOS users can drop the `.exe` suffix and use the same arguments.

## Step-by-Step Setup

### 1. Build the GreenScale container images

Build each service image so they are available locally:

```bash
docker compose build
```

If `docker compose` is unavailable, run individual builds:

```bash
docker build -t greenscale/decision-engine:dev pkg/decision_engine
docker build -t greenscale/consolidation-engine:dev pkg/consolidation_engine
docker build -t greenscale/sustainability-signals:dev pkg/sustainability_signals
docker build -t greenscale/power-management-service:dev pkg/power_management_service
docker build -t greenscale/power-monitor:dev pkg/power_monitor
docker build -t greenscale/vmengine:dev pkg/vmengine
docker build -t greenscale/workload-simulator:dev pkg/workload_simulator
docker build -t greenscale/control-panel:dev pkg/control_panel
docker build -t greenscale/controller:dev cmd/greenscale-controller
```

### 2. (Optional) Publish images to GitHub Container Registry (GHCR)

Publishing lets the k3s cluster pull images without relying on your local Docker daemon.

1. Create a PAT with `write:packages` and `read:packages` scopes. Keep it out of version control.
2. Authenticate and push (replace `GH_USER` with your GitHub handle):

   ```bash
   export GH_USER=<your-github-username>
   read -s GHCR_PAT && echo "$GHCR_PAT" | docker login ghcr.io -u "$GH_USER" --password-stdin

   for image in decision-engine consolidation-engine sustainability-signals power-management-service power-monitor vmengine workload-simulator control-panel greenscale-controller; do
     docker tag greenscale/${image}:dev ghcr.io/$GH_USER/${image}:dev
     docker push ghcr.io/$GH_USER/${image}:dev
   done
   ```

3. In `deploy/k8s/k8s-greenscale.yaml`, update the `image:` fields to point to `ghcr.io/$GH_USER/...:dev` before deploying (next steps).
4. Allow pulls from GHCR inside the cluster:

   ```bash
   kubectl --kubeconfig k3s-kubeconfig.yaml -n greenscale \
     create secret docker-registry ghcr-creds \
     --docker-server=ghcr.io \
     --docker-username=$GH_USER \
     --docker-password=$GHCR_PAT \
     --docker-email=you@example.com

   kubectl --kubeconfig k3s-kubeconfig.yaml -n greenscale \
     patch serviceaccount default -p '{"imagePullSecrets":[{"name":"ghcr-creds"}]}'
   ```

### 3. Provision the k3s cluster with Multipass

Launch a five-node k3s cluster (one server, two core agents, two client nodes). Run these in PowerShell (Windows) or a shell with Multipass available:

```powershell
# Launch VMs
multipass.exe launch 22.04 -n k3s-master -c 2 -m 2G -d 20G
multipass.exe launch 22.04 -n k3s-agent1 -c 1 -m 1G -d 20G
multipass.exe launch 22.04 -n k3s-agent2 -c 4 -m 4G -d 20G
multipass.exe launch 22.04 -n k3s-client-1 -c 2 -m 2G -d 20G
multipass.exe launch 22.04 -n k3s-client-2 -c 2 -m 2G -d 20G

# Install k3s server on master
multipass.exe exec k3s-master -- sudo sh -c "curl -sfL https://get.k3s.io | INSTALL_K3S_EXEC='server --write-kubeconfig-mode=644' sh -"

# Get token and master IP
$TOKEN = multipass.exe exec k3s-master -- sudo cat /var/lib/rancher/k3s/server/node-token
$MASTER_IP = (multipass.exe info k3s-master | Select-String -Pattern 'IPv4:' | ForEach-Object { ($_ -split '\s+')[1] })

# Join core agents to cluster
multipass.exe exec k3s-agent1 -- sh -lc "curl -sfL https://get.k3s.io | K3S_URL=https://$MASTER_IP:6443 K3S_TOKEN=$TOKEN sh -"
multipass.exe exec k3s-agent2 -- sh -lc "curl -sfL https://get.k3s.io | K3S_URL=https://$MASTER_IP:6443 K3S_TOKEN=$TOKEN sh -"

# Join client nodes to cluster
multipass.exe exec k3s-client-1 -- sh -lc "curl -sfL https://get.k3s.io | K3S_URL=https://$MASTER_IP:6443 K3S_TOKEN=$TOKEN sh -"
multipass.exe exec k3s-client-2 -- sh -lc "curl -sfL https://get.k3s.io | K3S_URL=https://$MASTER_IP:6443 K3S_TOKEN=$TOKEN sh -"
```

> On macOS/Linux the commands are identical but use `multipass` instead of `multipass.exe`.

### 4. Retrieve the kubeconfig

Still in the host shell (PowerShell example shown), copy the cluster kubeconfig and update the server IP:

```powershell
multipass.exe exec k3s-master -- sudo cat /etc/rancher/k3s/k3s.yaml > k3s-kubeconfig.yaml
(Get-Content k3s-kubeconfig.yaml).replace('127.0.0.1', $MASTER_IP) | Set-Content k3s-kubeconfig.yaml
```

Export `KUBECONFIG` or pass `--kubeconfig k3s-kubeconfig.yaml` to every `kubectl` command.

### 5. Deploy supporting infrastructure

Install Prometheus/Grafana via the kube-prometheus-stack chart and deploy the single-node etcd manifest:

```bash
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm repo update
helm upgrade --install monitoring prometheus-community/kube-prometheus-stack \
  --namespace monitoring --create-namespace

kubectl --kubeconfig k3s-kubeconfig.yaml apply -f deploy/k8s/etcd-official.yaml
```

Verify the pods and services:

```bash
kubectl --kubeconfig k3s-kubeconfig.yaml get pods -n monitoring
kubectl --kubeconfig k3s-kubeconfig.yaml get svc -n monitoring
kubectl --kubeconfig k3s-kubeconfig.yaml get pods -n datastore
```

### 6. Deploy GreenScale services and controller

Apply the bundled Kubernetes manifest:

```bash
kubectl --kubeconfig k3s-kubeconfig.yaml apply -f deploy/k8s/k8s-greenscale.yaml
kubectl --kubeconfig k3s-kubeconfig.yaml -n greenscale get pods -o wide
```

If you push to GHCR, confirm that each `Deployment` references the `ghcr.io/...:dev` image path before applying.

**Optional: live carbon data.** The sustainability-signals service uses fallback carbon values unless WattTime credentials are provided. They are never stored in the repository; create them on the cluster instead:

```bash
kubectl --kubeconfig k3s-kubeconfig.yaml -n greenscale create secret generic sustainability-signals-secrets --from-literal=watttime-username=<user> --from-literal=watttime-password=<password>
kubectl --kubeconfig k3s-kubeconfig.yaml -n greenscale rollout restart deployment/sustainability-signals
```

### 7. Validate the deployment

- Follow controller logs:

  ```bash
  kubectl --kubeconfig k3s-kubeconfig.yaml logs -n greenscale deploy/greenscale-controller -f
  ```

- Port-forward the Power Management Service and exercise the REST endpoints:

  ```bash
  kubectl --kubeconfig k3s-kubeconfig.yaml -n greenscale port-forward svc/power-management-service 8080:8000 &
  curl -X POST http://localhost:8080/nodes/node-1/power-on
  curl -X POST http://localhost:8080/nodes/node-1/power-off
  ```

- (Optional) Simulate scheduling events:

  ```bash
  kubectl drain <worker-node-name> --ignore-daemonsets --delete-emptydir-data
  kubectl uncordon <worker-node-name>
  ```

## Metrics Integration (Optional)

The kube-prometheus-stack installs Prometheus, Grafana, Node Exporter, and kube-state-metrics. Use these steps if you want dashboards and custom metrics.

### Access Prometheus and Grafana

```bash
kubectl --kubeconfig k3s-kubeconfig.yaml -n monitoring port-forward svc/monitoring-kube-prometheus-prometheus 9090:9090
kubectl --kubeconfig k3s-kubeconfig.yaml -n monitoring port-forward svc/monitoring-grafana 3000:80
```

Prometheus UI: http://localhost:9090

Grafana UI: http://localhost:3000 (default credentials `admin` / `prom-operator`). Retrieve the password if it differs:

```bash
kubectl --kubeconfig k3s-kubeconfig.yaml -n monitoring get secret monitoring-grafana -o jsonpath="{.data.admin-password}" | base64 -d ; echo
```

### Scraping service metrics

The GreenScale services expose metrics on port `9000`. Apply the included ServiceMonitor definitions once Prometheus is running:

```bash
kubectl --kubeconfig k3s-kubeconfig.yaml apply -f deploy/monitoring/servicemonitors.yaml
kubectl --kubeconfig k3s-kubeconfig.yaml -n monitoring get servicemonitors
```

Example PromQL queries:

- Node CPU usage: `1 - avg by (instance) (rate(node_cpu_seconds_total{mode="idle"}[2m]))`
- Node memory usage: `1 - (node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes)`
- GreenScale metrics: `decision_engine_rpc_requests_total`, `consolidation_engine_cluster_cpu_utilization_ratio`, `pms_actions_total`

### Prometheus Integration

Services query Prometheus at: `http://monitoring-kube-prometheus-prometheus.monitoring.svc:9090`

This is configured via the `PROMETHEUS_BASE_URL` environment variable in deployments.

**Example Python snippet:**
```python
import os
import requests

base = os.getenv("PROMETHEUS_BASE_URL", 
                 "http://monitoring-kube-prometheus-prometheus.monitoring.svc:9090")
query = '1 - avg by (instance) (rate(node_cpu_seconds_total{mode="idle"}[2m]))'
response = requests.get(f"{base}/api/v1/query", params={"query": query}, timeout=3)
response.raise_for_status()
print(response.json()["data"]["result"])
```

---

## ✅ Post-Deployment Verification

### 1. Verify Cluster Health

#### Check All Nodes are Ready

```bash
kubectl --kubeconfig k3s-kubeconfig.yaml get nodes -o wide
```

**Expected:** All nodes show `Ready` status (1 master + 2 agents + 2 clients = 5 nodes)

#### Check All Pods are Running

```bash
# GreenScale services (11 microservices)
kubectl --kubeconfig k3s-kubeconfig.yaml get pods -n greenscale

# Monitoring stack (Prometheus, Grafana, Alertmanager)
kubectl --kubeconfig k3s-kubeconfig.yaml get pods -n monitoring

# Data store (etcd)
kubectl --kubeconfig k3s-kubeconfig.yaml get pods -n datastore
```

**Expected:** All pods in `Running` state with `READY 1/1`

#### Quick Health Check

```bash
# Count running pods in greenscale namespace (should be 11)
kubectl --kubeconfig k3s-kubeconfig.yaml get pods -n greenscale \
  --field-selector=status.phase=Running --no-headers | wc -l
```

### 2. Test Individual Services

#### Test Decision Engine (gRPC)

```bash
# Port-forward Decision Engine
kubectl --kubeconfig k3s-kubeconfig.yaml -n greenscale \
  port-forward svc/decision-engine 50051:50051 &

sleep 2

# Health check with grpcurl
grpcurl -plaintext localhost:50051 grpc.health.v1.Health/Check

# Stop port-forward
kill %1
```

**Expected:** `{"status": "SERVING"}`

#### Test Consolidation Engine (gRPC)

```bash
# Port-forward Consolidation Engine
kubectl --kubeconfig k3s-kubeconfig.yaml -n greenscale \
  port-forward svc/consolidation-engine 50052:50052 &

sleep 2

# Health check
grpcurl -plaintext localhost:50052 grpc.health.v1.Health/Check

kill %1
```

#### Test Sustainability Signals (gRPC)

```bash
# Port-forward Sustainability Signals
kubectl --kubeconfig k3s-kubeconfig.yaml -n greenscale \
  port-forward svc/sustainability-signals 50053:50053 &

sleep 2

# Query carbon intensity
grpcurl -plaintext -d '{}' \
  localhost:50053 sustainability_signals.SustainabilitySignals/GetCarbonIntensity

# Query thermal data for zone
grpcurl -plaintext -d '{"zone":"z0"}' \
  localhost:50053 sustainability_signals.SustainabilitySignals/GetThermalData

kill %1
```

**Expected:** JSON responses with carbon intensity and thermal data

### 3. Verify Metrics Collection

#### Run PromQL Queries in Prometheus

**Access Prometheus:**
```bash
kubectl --kubeconfig k3s-kubeconfig.yaml -n monitoring \
  port-forward svc/monitoring-kube-prometheus-prometheus 9090:9090 &
```

**Visit:** http://localhost:9090

**Check service health:**
```promql
up{namespace="greenscale"}
```
**Expected:** All GreenScale services show `1` (up)

**Check power monitoring:**
```promql
greenscale_node_power_consumption_watts
```
**Expected:** Power metrics for all nodes

**Check decision engine activity:**
```promql
rate(decision_engine_rpc_requests_total[5m])
```
**Expected:** Non-zero if pods were scheduled

**Check consolidation engine:**
```promql
consolidation_engine_rpc_requests_total
```

**Check energy savings:**
```promql
greenscale_energy_saved_kwh
```

#### Verify Grafana Dashboard

```bash
# Use helper script (recommended)
./setup/access-grafana.sh

# Or manual port-forward
kubectl --kubeconfig k3s-kubeconfig.yaml -n monitoring \
  port-forward svc/monitoring-grafana 3000:80 &
```

**Visit:** http://localhost:3000

**Retrieve password:**
```bash
kubectl --kubeconfig k3s-kubeconfig.yaml -n monitoring \
  get secret monitoring-grafana -o jsonpath="{.data.admin-password}" | base64 -d
echo
```

**Verify panels show data:**
1. Navigate to **Dashboards** → **GreenScale Energy Management Dashboard**
2. Check panels:
   - Node Power Consumption
   - Carbon Intensity
   - HVAC Zone Temperatures
   - Cluster Utilization
   - Energy Savings

---

## 🔬 Advanced Testing

### Test Consolidation Workflow

```bash
# Create workload with many replicas
kubectl --kubeconfig k3s-kubeconfig.yaml create deployment test-consolidation \
  --image=nginx --replicas=10

# Wait for deployment
kubectl --kubeconfig k3s-kubeconfig.yaml wait --for=condition=available \
  deployment/test-consolidation --timeout=60s

# Scale down to trigger consolidation
kubectl --kubeconfig k3s-kubeconfig.yaml scale deployment test-consolidation --replicas=2

# Watch consolidation logs
kubectl --kubeconfig k3s-kubeconfig.yaml -n greenscale \
  logs -f deployment/consolidation-engine | grep -E "consolidation|power-down"

# Check energy savings in Prometheus
curl -s 'http://localhost:9090/api/v1/query?query=greenscale_energy_saved_kwh' | jq

# Clean up
kubectl --kubeconfig k3s-kubeconfig.yaml delete deployment test-consolidation
```

### Test Workload Simulator

```bash
# Port-forward simulator
kubectl --kubeconfig k3s-kubeconfig.yaml -n greenscale \
  port-forward svc/workload-simulator 8100:8100 &

sleep 2

# Trigger stress test
curl -X POST http://localhost:8100/stress/start \
  -H "Content-Type: application/json" \
  -d '{
    "intensity": "medium",
    "duration_seconds": 300,
    "target_node": "k3s-client-1"
  }'

# Monitor cluster response
watch kubectl --kubeconfig k3s-kubeconfig.yaml top nodes

# Stop port-forward
kill %1
```

### Test Predictive Scaling

```bash
# Port-forward Predictive Scaling Engine
kubectl --kubeconfig k3s-kubeconfig.yaml -n greenscale \
  port-forward svc/predictive-scaling-engine 50054:50054 &

sleep 2

# Health check
grpcurl -plaintext localhost:50054 grpc.health.v1.Health/Check

# Check metrics (port-forward metrics port first)
kubectl --kubeconfig k3s-kubeconfig.yaml -n greenscale \
  port-forward svc/predictive-scaling-engine 9000:9000 &
sleep 1
curl http://localhost:9000/metrics | grep predictive

kill %1
kill %2
```

### Cleanup Port-Forwards

```bash
# Kill all kubectl port-forwards
pkill -f "kubectl.*port-forward"

# Or kill specific PID
ps aux | grep "port-forward"
kill <PID>
```

---

## ✅ Verification Checklist

- [ ] All 5 nodes are `Ready` (1 master + 2 agents + 2 clients)
- [ ] All 11 GreenScale pods are `Running`
- [ ] Prometheus and Grafana are accessible
- [ ] Power Management Service responds to API calls
- [ ] Decision Engine places pods with energy-aware logic
- [ ] Consolidation Engine responds to scale-down events
- [ ] Metrics are visible in Prometheus
- [ ] Grafana dashboard shows real-time data
- [ ] Test workload deploys successfully
- [ ] gRPC health checks pass for all engines
- [ ] Sustainability Signals returns carbon/thermal data

---

## 🚨 Troubleshooting

### Pods Not Starting

```bash
# Check pod status
kubectl --kubeconfig k3s-kubeconfig.yaml -n greenscale describe pod <pod-name>

# Check logs
kubectl --kubeconfig k3s-kubeconfig.yaml -n greenscale logs <pod-name>

# Check events
kubectl --kubeconfig k3s-kubeconfig.yaml -n greenscale get events --sort-by='.lastTimestamp'
```

### Image Pull Errors

```bash
# Verify images are loaded on nodes
multipass exec k3s-agent-core-1 -- sudo k3s crictl images | grep greenscale

# Reload images if needed
multipass transfer /tmp/decision-engine.tar k3s-agent-core-1:/tmp/
multipass exec k3s-agent-core-1 -- sudo k3s ctr images import /tmp/decision-engine.tar
```

### etcd Connection Issues

```bash
# Check etcd is running
kubectl --kubeconfig k3s-kubeconfig.yaml -n datastore get pods

# Test connectivity
kubectl --kubeconfig k3s-kubeconfig.yaml -n datastore exec etcd-0 -- \
  etcdctl get / --prefix --keys-only
```

### Metrics Not Showing

```bash
# Check ServiceMonitors
kubectl --kubeconfig k3s-kubeconfig.yaml -n greenscale get servicemonitor

# Check Prometheus targets (visit http://localhost:9090/targets)
kubectl --kubeconfig k3s-kubeconfig.yaml -n monitoring \
  port-forward svc/monitoring-kube-prometheus-prometheus 9090:9090
```

### vmEngine Not Connecting

1. Ensure vmEngine is running: `cd pkg/vmengine && dotnet run`
2. Check vmEngine logs for errors
3. Verify Multipass VMs are accessible: `multipass list`
4. Test vmEngine gRPC: `grpcurl -plaintext localhost:5209 list`

---

## 📚 Next Steps

1. **Explore Dashboards:** Access Grafana and explore the GreenScale Energy Management Dashboard
2. **Run Load Tests:** Use Workload Simulator to stress test the system
3. **Tune Configuration:** Adjust Decision Engine weights and Consolidation thresholds
4. **Review Logs:** Check Decision Engine and Consolidation Engine logs for insights
5. **Read Documentation:** Explore individual service READMEs in `pkg/*/docs/`
6. **Service Documentation:** See detailed technical docs in `pkg/*/docs/SERVICE_DOCUMENTATION.md`

---

## 📝 Appendix: Docker Compose (Local Testing)

For local testing without Kubernetes:

```bash
docker compose up --build
```

**Services available:**
- Decision Engine (gRPC): http://localhost:50051
- Consolidation Engine (gRPC): http://localhost:50052
- Sustainability Signals (gRPC): http://localhost:50053
- Power Management Service (REST): http://localhost:8000
- Power Monitor (Metrics): http://localhost:9003
- vmEngine (gRPC): http://localhost:5209
- Workload Simulator (REST): http://localhost:8100
- Control Panel (Web UI): http://localhost:8200

**Note:** This does not include:
- Kubernetes operator/controller (greenscale-controller)
- BMS Data Feeder (requires etcd integration)
- Predictive Scaling Engine (requires Prometheus integration)
- Prometheus/Grafana monitoring stack
- etcd (requires separate deployment)
- Full VM lifecycle management

**Use for:** Quick API prototyping and service development

---

**🎉 Setup Complete!** Your GreenScale environment is ready for energy-aware workload management.
