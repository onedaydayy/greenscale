# GreenScale Complete Setup Guide (V2)

**Complete setup guide with vmEngine integration and auto power management**

This guide walks you through setting up GreenScale from scratch, including the new **vmEngine** service for VM orchestration and **automatic power management** features. The system now supports fully automated node power on/off based on workload demands.

---

## What's New in V2

✨ **vmEngine Integration** - C# gRPC service for Multipass VM control
✨ **Auto Power Management** - Nodes automatically power on when pods scheduled, power off when idle
✨ **Automated Setup Scripts** - One-command cluster provisioning and teardown
✨ **Node Registration** - Automatic node metadata registration in etcd
✨ **Proto Compilation** - Build-time proto compilation for all services
✨ **Predictive Scaling Engine** - ML-based workload prediction
✨ **Comprehensive Testing** - End-to-end test suite for power management

---

## Architecture Overview

```
┌─────────────────────────────────────────────────────────┐
│                    GreenScale System                     │
└─────────────────────────────────────────────────────────┘

User creates pod → Controller → Decision Engine → Controller powers ON node → vmEngine
                                                                               ↓
                                                                         Multipass VMs
                                                                               ↑
Pod deleted → Consolidation Engine → Detects idle → Powers OFF node ─────────┘

Components:
- decision_engine (port 50051): Pod placement decisions
- consolidation_engine (port 50052): Workload consolidation + auto power-off
- sustainability_signals (port 50053): Carbon intensity data
- power_management_service (port 8000): REST API for node power control
- predictive_scaling_engine (port 50054): ML-based predictions
- greenscale-controller: Kubernetes operator for pod scheduling
- vmEngine (port 5209): gRPC VM orchestration (runs on HOST, not in k8s)
```

---

## Prerequisites

### Required Software

- **Docker Engine 24+** with Compose plugin, or Docker Desktop
- **Multipass 1.13+** (Windows/macOS/Linux) with virtualization enabled
- **.NET SDK 8.0+** for vmEngine (C#)
- **kubectl 1.30+**
- **Helm 3.12+**
- **grpcurl** (for testing vmEngine)
- **jq** (for JSON processing in scripts)

### System Requirements

- **Disk:** ~25 GB free (Docker images + 3 VMs)
- **RAM:** ~8 GB free (k3s master: 2GB, agent1: 1GB, agent2: 4GB, vmEngine: ~500MB)
- **CPU:** 4+ cores recommended

### Installation Guides

**Docker:**
```bash
# Linux (Ubuntu/Debian)
curl -fsSL https://get.docker.com | sh
sudo usermod -aG docker $USER

# macOS: Download Docker Desktop
# Windows: Download Docker Desktop
```

**Multipass:**
```bash
# Linux (snap)
sudo snap install multipass

# macOS (Homebrew)
brew install multipass

# Windows (Chocolatey)
choco install multipass
```

**.NET SDK 8.0:**
```bash
# Linux (Ubuntu/Debian)
wget https://dot.net/v1/dotnet-install.sh -O dotnet-install.sh
chmod +x dotnet-install.sh
./dotnet-install.sh --channel 8.0

# macOS (Homebrew)
brew install dotnet@8

# Windows: Download from https://dotnet.microsoft.com/download
```

**grpcurl:**
```bash
# Linux
go install github.com/fullstorydev/grpcurl/cmd/grpcurl@latest

# macOS
brew install grpcurl

# Windows (Chocolatey)
choco install grpcurl
```

---

## Quick Start (Automated)

The fastest way to get GreenScale running:

```bash
# 1. Start vmEngine on host
cd pkg/vmengine
ASPNETCORE_URLS="http://0.0.0.0:5209" dotnet run &
cd ../..

# 2. Provision k3s cluster (creates 3 VMs + installs k3s)
./setup/provision-k3s-cluster.sh

# 3. Build all Docker images
docker compose build

# 4. Load images into k3s (or push to GHCR)
./scripts/load-images-to-k3s.sh  # If you have this script
# OR manually load each:
docker save greenscale/decision-engine:dev | \
  multipass exec k3s-master -- sudo ctr --namespace k8s.io images import -

# 5. Deploy monitoring and etcd
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm repo update
helm upgrade --install monitoring prometheus-community/kube-prometheus-stack \
  --namespace monitoring --create-namespace --kubeconfig k3s-kubeconfig.yaml

kubectl --kubeconfig k3s-kubeconfig.yaml apply -f deploy/k8s/etcd-official.yaml

# 6. Deploy GreenScale services
kubectl --kubeconfig k3s-kubeconfig.yaml apply -f deploy/k8s/k8s-greenscale.yaml

# 7. Register nodes in etcd (required for power management)
./setup/init-greenscale-nodes.sh

# 8. Verify deployment
kubectl --kubeconfig k3s-kubeconfig.yaml get pods -n greenscale -o wide

# 9. Run end-to-end test
./test-auto-power-management.sh
```

---

## Detailed Step-by-Step Setup

### Step 1: Start vmEngine on Host

vmEngine **must run on the host machine** (not inside k3s) because it needs access to Multipass.

```bash
cd pkg/vmengine

# Start vmEngine listening on all interfaces
ASPNETCORE_URLS="http://0.0.0.0:5209" dotnet run &

# Verify it's running
grpcurl -plaintext localhost:5209 list
# Expected output: vmmanager.VmManager
```

**Important Network Details:**
- vmEngine listens on `0.0.0.0:5209` (all interfaces)
- Services inside k3s access it via **gateway IP** (usually `10.136.144.1:5209`)
- Find gateway IP: `multipass exec k3s-master -- ip route | grep default`

**Keep vmEngine running throughout the setup and operation!**

---

### Step 2: Provision k3s Cluster

Option A: **Automated** (recommended)

```bash
./setup/provision-k3s-cluster.sh
```

This script:
- Creates 3 Multipass VMs (k3s-master, k3s-agent1, k3s-agent2)
- Installs k3s on master and joins agents
- Exports kubeconfig to `k3s-kubeconfig.yaml`
- Verifies cluster is ready

Option B: **Manual** (if script fails)

<details>
<summary>Click to expand manual provisioning steps</summary>

```bash
# Create VMs
multipass launch 22.04 -n k3s-master -c 2 -m 2G -d 20G
multipass launch 22.04 -n k3s-agent1 -c 1 -m 1G -d 20G
multipass launch 22.04 -n k3s-agent2 -c 4 -m 4G -d 20G

# Install k3s on master
multipass exec k3s-master -- sudo sh -c \
  "curl -sfL https://get.k3s.io | INSTALL_K3S_EXEC='server --write-kubeconfig-mode=644' sh -"

# Get join token and master IP
TOKEN=$(multipass exec k3s-master -- sudo cat /var/lib/rancher/k3s/server/node-token)
MASTER_IP=$(multipass info k3s-master | grep IPv4 | awk '{print $2}')

# Join agents
multipass exec k3s-agent1 -- sh -lc \
  "curl -sfL https://get.k3s.io | K3S_URL=https://$MASTER_IP:6443 K3S_TOKEN=$TOKEN sh -"
multipass exec k3s-agent2 -- sh -lc \
  "curl -sfL https://get.k3s.io | K3S_URL=https://$MASTER_IP:6443 K3S_TOKEN=$TOKEN sh -"

# Export kubeconfig
multipass exec k3s-master -- sudo cat /etc/rancher/k3s/k3s.yaml > k3s-kubeconfig.yaml
sed -i "s/127.0.0.1/$MASTER_IP/g" k3s-kubeconfig.yaml
```
</details>

**Verify cluster:**
```bash
kubectl --kubeconfig k3s-kubeconfig.yaml get nodes
# Expected: 3 nodes (k3s-master, k3s-agent1, k3s-agent2) all Ready
```

---

### Step 3: Build Docker Images

Build all GreenScale services with proto compilation:

```bash
docker compose build
```

This builds:
- `greenscale/decision-engine:dev`
- `greenscale/consolidation-engine:dev` (includes power management integration)
- `greenscale/sustainability-signals:dev`
- `greenscale/power-management-service:dev` (includes vmEngine client)
- `greenscale/controller:dev` (includes auto power-on logic)
- `greenscale/predictive-scaling-engine:dev`

**Proto Compilation:** All services now compile protobuf definitions at Docker build time (not runtime), ensuring faster startup and fewer dependencies.

---

### Step 4: Load Images into k3s

k3s uses containerd, not Docker. Load images into k3s:

**Option A: Direct import** (fastest for local dev)

```bash
for image in decision-engine consolidation-engine sustainability-signals \
             power-management-service controller predictive-scaling-engine; do
  docker save greenscale/${image}:dev | \
    multipass exec k3s-master -- sudo ctr --namespace k8s.io images import -
done
```

**Option B: Push to GHCR** (for team/CI)

<details>
<summary>Click to expand GHCR instructions</summary>

```bash
export GH_USER=<your-github-username>
read -s GHCR_PAT && echo "$GHCR_PAT" | docker login ghcr.io -u "$GH_USER" --password-stdin

for image in decision-engine consolidation-engine sustainability-signals \
             power-management-service controller predictive-scaling-engine; do
  docker tag greenscale/${image}:dev ghcr.io/$GH_USER/${image}:dev
  docker push ghcr.io/$GH_USER/${image}:dev
done

# Update deploy/k8s/k8s-greenscale.yaml to use ghcr.io/$GH_USER/...:dev images
# Then create image pull secret in cluster:
kubectl --kubeconfig k3s-kubeconfig.yaml create namespace greenscale
kubectl --kubeconfig k3s-kubeconfig.yaml -n greenscale \
  create secret docker-registry ghcr-creds \
  --docker-server=ghcr.io \
  --docker-username=$GH_USER \
  --docker-password=$GHCR_PAT
```
</details>

---

### Step 5: Deploy Supporting Infrastructure

#### Deploy Prometheus & Grafana

```bash
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm repo update

helm upgrade --install monitoring prometheus-community/kube-prometheus-stack \
  --namespace monitoring --create-namespace \
  --kubeconfig k3s-kubeconfig.yaml
```

Wait for monitoring pods to be ready:
```bash
kubectl --kubeconfig k3s-kubeconfig.yaml get pods -n monitoring -w
```

#### Deploy etcd (State Database)

```bash
kubectl --kubeconfig k3s-kubeconfig.yaml apply -f deploy/k8s/etcd-official.yaml
```

etcd stores:
- Node metadata (CPU, RAM, VM name, power state)
- Historical consolidation decisions
- Carbon intensity cache

Verify:
```bash
kubectl --kubeconfig k3s-kubeconfig.yaml get pods -n datastore
# Expected: etcd-0 Running
```

---

### Step 6: Deploy GreenScale Services

```bash
kubectl --kubeconfig k3s-kubeconfig.yaml apply -f deploy/k8s/k8s-greenscale.yaml
```

This deploys:
- **decision-engine** (pod placement decisions)
- **consolidation-engine** (workload optimization + auto power-off)
- **sustainability-signals** (carbon intensity data)
- **power-management-service** (VM power control via vmEngine)
- **greenscale-controller** (Kubernetes operator + auto power-on)
- **predictive-scaling-engine** (ML predictions)

**Important:** The deployment configures `VMENGINE_ADDR=10.136.144.1:5209` - this is the gateway IP that allows pods to reach the host-based vmEngine.

Verify all pods are Running:
```bash
kubectl --kubeconfig k3s-kubeconfig.yaml get pods -n greenscale -o wide
```

---

### Step 7: Register Nodes in Power Management Service

**This step is required for auto power management to work!**

```bash
./setup/init-greenscale-nodes.sh
```

This script:
- Registers `k3s-agent1` and `k3s-agent2` in the power management service
- Sets node metadata (CPU cores, RAM, VM name, zone assignment)
- Initializes power state tracking in etcd

Verify registration:
```bash
kubectl --kubeconfig k3s-kubeconfig.yaml -n greenscale \
  exec deploy/power-management-service -- \
  curl -s http://localhost:8000/nodes | jq
```

Expected output:
```json
{
  "nodes": [
    {
      "node_id": "k3s-agent1",
      "metadata": {
        "cpu_cores": 1,
        "memory_gb": 1,
        "multipass_vm_name": "k3s-agent1"
      },
      "state": {
        "power_state": "running",
        "zone": "zone-b"
      }
    },
    {
      "node_id": "k3s-agent2",
      "metadata": {
        "cpu_cores": 4,
        "memory_gb": 4,
        "multipass_vm_name": "k3s-agent2"
      },
      "state": {
        "power_state": "running",
        "zone": "zone-c"
      }
    }
  ]
}
```

---

### Step 8: Deploy ServiceMonitors (Metrics)

Enable Prometheus scraping of GreenScale service metrics:

```bash
kubectl --kubeconfig k3s-kubeconfig.yaml apply -f deploy/monitoring/servicemonitors.yaml
```

Verify ServiceMonitors are created:
```bash
kubectl --kubeconfig k3s-kubeconfig.yaml -n monitoring get servicemonitors | grep greenscale
```

---

## Validation & Testing

### 1. Check All Services Are Healthy

```bash
kubectl --kubeconfig k3s-kubeconfig.yaml get pods -A
```

All pods should show `Running` with `1/1` Ready.

### 2. Test vmEngine Connectivity

From inside the cluster:
```bash
kubectl --kubeconfig k3s-kubeconfig.yaml -n greenscale \
  exec deploy/power-management-service -- \
  curl -v telnet://10.136.144.1:5209
```

Expected: Connection succeeds (or timeout if firewall blocks)

### 3. Test Manual Power Operations

```bash
# Port-forward power management service
kubectl --kubeconfig k3s-kubeconfig.yaml -n greenscale \
  port-forward svc/power-management-service 8080:8000 &

# Test power-on
curl -X POST http://localhost:8080/nodes/k3s-agent1/power-on

# Check node status
curl http://localhost:8080/nodes/k3s-agent1 | jq

# Test power-off
curl -X POST http://localhost:8080/nodes/k3s-agent1/power-off
```

### 4. Test Auto Power-ON (Controller)

```bash
# Ensure k3s-agent1 is stopped
grpcurl -plaintext -d '{"vm_id":"k3s-agent1"}' localhost:5209 vmmanager.VmManager/StopVm

# Create a pod with GreenScale scheduler
cat <<EOF | kubectl --kubeconfig k3s-kubeconfig.yaml apply -f -
apiVersion: v1
kind: Pod
metadata:
  name: test-auto-power
  namespace: default
spec:
  schedulerName: greenscale-scheduler
  containers:
  - name: nginx
    image: nginx:alpine
    resources:
      requests:
        cpu: 100m
        memory: 128Mi
EOF

# Watch controller logs for auto power-on
kubectl --kubeconfig k3s-kubeconfig.yaml logs -n greenscale deploy/greenscale-controller -f
```

Expected log output:
```
[INFO] Pod created: default/test-auto-power
[INFO]   ✓ Decision engine selected: k3s-agent1
[INFO]   → Node k3s-agent1 is stopped, powering on...
[INFO]   ✓ Node k3s-agent1 powered on: Node powered on successfully
[INFO]   ✓ Pod default/test-auto-power bound to node k3s-agent1
```

### 5. Run Comprehensive End-to-End Test

```bash
./test-auto-power-management.sh
```

This test:
- ✅ Verifies all services are running
- ✅ Tests auto power-ON when pods scheduled
- ✅ Tests multiple pod scheduling
- ⏱️ Tests auto power-OFF when nodes idle (requires waiting for consolidation interval)

---

## Accessing Services

### Prometheus

```bash
kubectl --kubeconfig k3s-kubeconfig.yaml -n monitoring \
  port-forward svc/monitoring-kube-prometheus-prometheus 9090:9090
```

Open: http://localhost:9090

**Useful queries:**
- `decision_engine_rpc_requests_total` - Scheduling requests
- `consolidation_engine_last_carbon_g_per_kwh` - Carbon intensity
- `pms_actions_total{action="power-on"}` - Power-on operations
- `rate(node_cpu_seconds_total{mode!="idle"}[5m])` - Node CPU usage

### Grafana

```bash
kubectl --kubeconfig k3s-kubeconfig.yaml -n monitoring \
  port-forward svc/monitoring-grafana 3000:80
```

Open: http://localhost:3000

Default credentials: `admin` / `prom-operator`

Retrieve password if needed:
```bash
kubectl --kubeconfig k3s-kubeconfig.yaml -n monitoring \
  get secret monitoring-grafana -o jsonpath="{.data.admin-password}" | base64 -d
```

### Power Management Service

```bash
kubectl --kubeconfig k3s-kubeconfig.yaml -n greenscale \
  port-forward svc/power-management-service 8080:8000
```

API docs: http://localhost:8080/docs (FastAPI auto-generated)

---

## Configuration Reference

### Environment Variables

#### decision_engine & consolidation_engine
- `SUSTAINABILITY_SIGNALS_ADDR` - Signals service address (default: `sustainability-signals.greenscale.svc.cluster.local:50053`)
- `PROMETHEUS_BASE_URL` - Prometheus API (default: `http://monitoring-kube-prometheus-prometheus.monitoring.svc:9090`)
- `DEFAULT_LOCATION` - Location for carbon queries (default: `local`)
- `DEFAULT_ZONE` - Zone for thermal data (default: `z0`)

#### consolidation_engine (additional)
- `LOW_UTILIZATION_THRESHOLD` - Trigger consolidation below this (default: `0.3`)
- `HIGH_UTILIZATION_THRESHOLD` - Scale up above this (default: `0.8`)
- `POWER_MANAGEMENT_URL` - Power management service (default: `http://power-management-service.greenscale.svc.cluster.local:8000`)
- `CONSOLIDATION_INTERVAL` - How often to run consolidation (default: `300` seconds)

#### power_management_service
- `VMENGINE_ADDR` - vmEngine gRPC address (default: `10.136.144.1:5209`)
- `ETCD_ENDPOINTS` - etcd connection (default: `etcd.datastore.svc.cluster.local:2379`)
- `SIMULATE_BOOT_TIME` - Simulated VM boot delay (default: `30` seconds)
- `SIMULATE_SHUTDOWN_TIME` - Simulated VM shutdown delay (default: `10` seconds)

#### greenscale-controller
- `DECISION_ENGINE_ADDR` - Decision engine address (default: `decision-engine.greenscale.svc.cluster.local:50051`)
- `POWER_MANAGEMENT_URL` - Power management service (default: `http://power-management-service.greenscale.svc.cluster.local:8000`)

### Tuning Consolidation

Edit `deploy/k8s/k8s-greenscale.yaml` consolidation-engine section:

**For aggressive power savings:**
```yaml
- name: LOW_UTILIZATION_THRESHOLD
  value: "0.2"  # Power off at 20% utilization
- name: CONSOLIDATION_INTERVAL
  value: "180"  # Check every 3 minutes
```

**For conservative (avoid thrashing):**
```yaml
- name: LOW_UTILIZATION_THRESHOLD
  value: "0.4"  # Only power off below 40%
- name: CONSOLIDATION_INTERVAL
  value: "600"  # Check every 10 minutes
```

---

## Troubleshooting

### vmEngine Issues

**Problem:** `connection refused` when connecting to vmEngine

**Solution:**
1. Verify vmEngine is running on host:
   ```bash
   pgrep -f "dotnet run.*vmengine"
   ```

2. Check it's listening on all interfaces:
   ```bash
   netstat -tuln | grep 5209
   # Should show: 0.0.0.0:5209 or :::5209
   ```

3. Verify gateway IP is correct:
   ```bash
   multipass exec k3s-master -- ip route | grep default
   # Update VMENGINE_ADDR in deploy/k8s/k8s-greenscale.yaml if different
   ```

4. Test from inside k3s:
   ```bash
   kubectl --kubeconfig k3s-kubeconfig.yaml run test --rm -it --image=alpine -- sh
   # Inside pod:
   apk add curl
   curl -v telnet://10.136.144.1:5209
   ```

### Pods Not Auto-Powering On

**Problem:** Pods stay Pending, nodes don't power on

**Solution:**
1. Check controller logs:
   ```bash
   kubectl --kubeconfig k3s-kubeconfig.yaml logs -n greenscale deploy/greenscale-controller
   ```

2. Verify pod has `schedulerName: greenscale-scheduler`:
   ```bash
   kubectl --kubeconfig k3s-kubeconfig.yaml get pod <pod-name> -o yaml | grep schedulerName
   ```

3. Check decision engine is reachable:
   ```bash
   kubectl --kubeconfig k3s-kubeconfig.yaml -n greenscale exec deploy/greenscale-controller -- \
     curl -v telnet://decision-engine.greenscale.svc.cluster.local:50051
   ```

4. Verify nodes are registered:
   ```bash
   kubectl --kubeconfig k3s-kubeconfig.yaml -n greenscale exec deploy/power-management-service -- \
     curl -s http://localhost:8000/nodes
   ```

### Consolidation Not Powering Off

**Problem:** Idle nodes stay powered on

**Solution:**
1. Check consolidation interval (default 5 minutes):
   ```bash
   kubectl --kubeconfig k3s-kubeconfig.yaml get deploy consolidation-engine -n greenscale \
     -o jsonpath='{.spec.template.spec.containers[0].env[?(@.name=="CONSOLIDATION_INTERVAL")].value}'
   ```

2. Watch consolidation logs:
   ```bash
   kubectl --kubeconfig k3s-kubeconfig.yaml logs -n greenscale deploy/consolidation-engine -f
   ```

3. Manually trigger consolidation (for testing):
   ```bash
   kubectl --kubeconfig k3s-kubeconfig.yaml -n greenscale \
     exec deploy/consolidation-engine -- \
     curl -X POST http://localhost:50052/trigger-consolidation
   ```

4. Check utilization thresholds are met:
   ```bash
   # Query Prometheus for node CPU
   kubectl --kubeconfig k3s-kubeconfig.yaml -n monitoring port-forward svc/monitoring-kube-prometheus-prometheus 9090:9090 &
   curl 'http://localhost:9090/api/v1/query?query=avg%20by%20(instance)%20(rate(node_cpu_seconds_total{mode!="idle"}[5m]))'
   ```

### Image Pull Errors

**Problem:** `ImagePullBackOff` or `ErrImagePull`

**Solution:**
1. Verify images were loaded:
   ```bash
   multipass exec k3s-master -- sudo ctr --namespace k8s.io images list | grep greenscale
   ```

2. If missing, reload:
   ```bash
   docker save greenscale/decision-engine:dev | \
     multipass exec k3s-master -- sudo ctr --namespace k8s.io images import -
   ```

3. Change `imagePullPolicy` to `IfNotPresent`:
   ```yaml
   # In deploy/k8s/k8s-greenscale.yaml
   imagePullPolicy: IfNotPresent
   ```

### Proto Compilation Errors

**Problem:** Service fails to start with proto import errors

**Solution:**
Proto files are compiled at Docker build time now. Rebuild images:
```bash
docker compose build --no-cache
```

---

## Teardown & Cleanup

### Quick Teardown

```bash
# Complete teardown (removes everything)
./setup/master-teardown.sh

# Keep Docker images, clean etcd data
./setup/master-teardown.sh --clean-etcd-data

# Thorough cleanup including Docker images
./setup/master-teardown.sh --clean-docker --clean-etcd-data
```

### Manual Teardown

<details>
<summary>Click to expand manual cleanup steps</summary>

```bash
# 1. Delete k8s resources
kubectl --kubeconfig k3s-kubeconfig.yaml delete -f deploy/k8s/k8s-greenscale.yaml
kubectl --kubeconfig k3s-kubeconfig.yaml delete -f deploy/k8s/etcd-official.yaml
helm --kubeconfig k3s-kubeconfig.yaml uninstall monitoring -n monitoring

# 2. Delete VMs
multipass delete k3s-master k3s-agent1 k3s-agent2 --purge

# 3. Stop vmEngine
pkill -f "dotnet run.*vmengine"

# 4. Clean up kubeconfig
rm k3s-kubeconfig.yaml

# 5. (Optional) Remove Docker images
docker rmi $(docker images --filter=reference='greenscale/*:dev' -q)
```
</details>

---

## Next Steps

### Run E2E Tests

```bash
./test-auto-power-management.sh
```

### Monitor System Operation

```bash
# Terminal 1: Controller logs (auto power-on)
kubectl --kubeconfig k3s-kubeconfig.yaml logs -n greenscale deploy/greenscale-controller -f

# Terminal 2: Consolidation logs (auto power-off)
kubectl --kubeconfig k3s-kubeconfig.yaml logs -n greenscale deploy/consolidation-engine -f

# Terminal 3: Power management logs
kubectl --kubeconfig k3s-kubeconfig.yaml logs -n greenscale deploy/power-management-service -f
```

### Create Test Workloads

```bash
# Deploy multiple test pods
for i in {1..5}; do
  kubectl --kubeconfig k3s-kubeconfig.yaml apply -f - <<EOF
apiVersion: v1
kind: Pod
metadata:
  name: workload-$i
spec:
  schedulerName: greenscale-scheduler
  containers:
  - name: nginx
    image: nginx:alpine
    resources:
      requests:
        cpu: 100m
        memory: 128Mi
EOF
done

# Watch scheduling
kubectl --kubeconfig k3s-kubeconfig.yaml get pods -o wide -w
```

### Tune for Your Use Case

- **Energy Savings:** Lower `LOW_UTILIZATION_THRESHOLD`, reduce `CONSOLIDATION_INTERVAL`
- **Performance:** Raise thresholds, increase boot time allowances
- **Testing:** Set very low thresholds and short intervals

---

## Additional Resources

- **Original Setup:** [SETUP.md](./SETUP.md)
- **Teardown Guide:** [setup/TEARDOWN.md](../setup/TEARDOWN.md)
- **vmEngine Docs:** [docs/VMENGINE.md](./VMENGINE.md)
- **Prometheus Metrics:** [docs/PROMETHEUS_METRICS.md](./PROMETHEUS_METRICS.md)
- **Port Forwarding:** [docs/PORT_FORWARD.md](./PORT_FORWARD.md)

---

## FAQ

**Q: Can I run vmEngine inside k8s?**
A: No, vmEngine needs direct access to Multipass on the host. It must run outside the cluster.

**Q: Why does auto power-off take so long?**
A: Consolidation engine runs periodically (default: 5 minutes). Adjust `CONSOLIDATION_INTERVAL` for faster response.

**Q: Can I use real hardware instead of VMs?**
A: Yes! Replace vmEngine with IPMI/BMC integration in `power_management_service`. The controller and consolidation engine are hardware-agnostic.

**Q: How do I add more nodes?**
A: Create VMs, join to k3s, then register with `./setup/init-greenscale-nodes.sh` or manually via the power management API.

**Q: What if I don't have .NET installed?**
A: vmEngine requires .NET 8.0+. Install it or use an alternative VM orchestration tool with the same gRPC interface.

---

## Support

For issues or questions:
1. Check the troubleshooting section above
2. Review logs: `kubectl logs -n greenscale <pod-name>`
3. Test vmEngine connectivity: `grpcurl -plaintext localhost:5209 list`
4. File an issue on GitHub with logs and system info
