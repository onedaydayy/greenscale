# GreenScale Environment Setup

This guide walks you from an empty workstation to a fully running GreenScale environment. Follow the steps in order. Reference material and optional integrations are collected toward the end so the main flow stays linear.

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
docker build -t greenscale/controller:dev cmd/greenscale-controller
```

### 2. (Optional) Publish images to GitHub Container Registry (GHCR)

Publishing lets the k3s cluster pull images without relying on your local Docker daemon.

1. Create a PAT with `write:packages` and `read:packages` scopes. Keep it out of version control.
2. Authenticate and push (replace `GH_USER` with your GitHub handle):

   ```bash
   export GH_USER=<your-github-username>
   read -s GHCR_PAT && echo "$GHCR_PAT" | docker login ghcr.io -u "$GH_USER" --password-stdin

   for image in decision-engine consolidation-engine sustainability-signals power-management-service greenscale-controller; do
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

Launch a three-node k3s cluster (one server, two agents). Run these in PowerShell (Windows) or a shell with Multipass available:

```powershell
multipass.exe launch 22.04 -n k3s-master -c 2 -m 2G -d 20G
multipass.exe launch 22.04 -n k3s-agent1 -c 1 -m 1G -d 20G
multipass.exe launch 22.04 -n k3s-agent2 -c 4 -m 4G -d 20G
multipass.exe exec k3s-master -- sudo sh -c "curl -sfL https://get.k3s.io | INSTALL_K3S_EXEC='server --write-kubeconfig-mode=644' sh -"

$TOKEN = multipass.exe exec k3s-master -- sudo cat /var/lib/rancher/k3s/server/node-token
$MASTER_IP = (multipass.exe info k3s-master | Select-String -Pattern 'IPv4:' | ForEach-Object { ($_ -split '\s+')[1] })

multipass.exe exec k3s-agent1 -- sh -lc "curl -sfL https://get.k3s.io | K3S_URL=https://$MASTER_IP:6443 K3S_TOKEN=$TOKEN sh -"
multipass.exe exec k3s-agent2 -- sh -lc "curl -sfL https://get.k3s.io | K3S_URL=https://$MASTER_IP:6443 K3S_TOKEN=$TOKEN sh -"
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

### Feeding Prometheus into the engines

Within the cluster, Prometheus is available at `http://monitoring-kube-prometheus-prometheus.monitoring.svc:9090` (verify with `kubectl -n monitoring get svc`). Set this URL via the `PROMETHEUS_BASE_URL` environment variable in the deployments if needed.

Example Python snippet inside an engine:

```python
import os
import requests

base = os.getenv("PROMETHEUS_BASE_URL", "http://monitoring-kube-prometheus-prometheus.monitoring.svc:9090")
query = '1 - avg by (instance) (rate(node_cpu_seconds_total{mode="idle"}[2m]))'
response = requests.get(f"{base}/api/v1/query", params={"query": query}, timeout=3)
response.raise_for_status()
print(response.json()["data"]["result"])
```

## Appendix: Local-only docker-compose workflow

For local testing without Kubernetes, run everything via Docker Compose:

```bash
docker compose up --build
```

This is useful for quick API prototyping but does not provision monitoring, etcd, or the controller/operator environment provided by k3s.
