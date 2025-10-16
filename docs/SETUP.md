## 3. Publish Images to GitHub Container Registry (GHCR)

We use GHCR to host GreenScale images for the k3s VMs. Authentication is HTTPS with a GitHub Personal Access Token (PAT), not SSH.

1) Create a PAT with scope `write:packages` (push) and `read:packages` (pull). Do not commit it.

2) Login, tag, and push images (assumes your GitHub user is `c0dn`)
```
export GH_USER=c0dn
read -s GHCR_PAT && echo "$GHCR_PAT" | docker login ghcr.io -u "$GH_USER" --password-stdin

docker tag greenscale/decision-engine:dev ghcr.io/$GH_USER/decision-engine:dev
docker tag greenscale/consolidation-engine:dev ghcr.io/$GH_USER/consolidation-engine:dev
docker tag greenscale/sustainability-signals:dev ghcr.io/$GH_USER/sustainability-signals:dev
docker tag greenscale/power-management-service:dev ghcr.io/$GH_USER/power-management-service:dev
docker tag greenscale/controller:dev ghcr.io/$GH_USER/greenscale-controller:dev

docker push ghcr.io/$GH_USER/decision-engine:dev
docker push ghcr.io/$GH_USER/consolidation-engine:dev
docker push ghcr.io/$GH_USER/sustainability-signals:dev
docker push ghcr.io/$GH_USER/power-management-service:dev
docker push ghcr.io/$GH_USER/greenscale-controller:dev
```

3) Allow cluster pulls (imagePullSecret in `greenscale`)
```
kubectl --kubeconfig k3s-kubeconfig.yaml -n greenscale \
  create secret docker-registry ghcr-creds \
  --docker-server=ghcr.io \
  --docker-username=$GH_USER \
  --docker-password=$GHCR_PAT \
  --docker-email=you@example.com

kubectl --kubeconfig k3s-kubeconfig.yaml -n greenscale \
  patch serviceaccount default -p '{"imagePullSecrets":[{"name":"ghcr-creds"}]}'
```

4) Update Deployment images to GHCR and roll
- Edit `deploy/k8s/k8s-greenscale.yaml` image fields to `ghcr.io/$GH_USER/...:dev`
- Apply and restart:
```
kubectl --kubeconfig k3s-kubeconfig.yaml apply -f deploy/k8s/k8s-greenscale.yaml
kubectl --kubeconfig k3s-kubeconfig.yaml -n greenscale rollout restart deploy
```

## 4. Deploying Supporting Infrastructure

Install Prometheus + Grafana via kube-prometheus-stack. For etcd, use the official single-node manifest in this repo.

```
# Prometheus + Grafana (kube-prometheus-stack)
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm repo update
helm upgrade --install monitoring prometheus-community/kube-prometheus-stack \
  --namespace monitoring --create-namespace

# etcd (official image, single-node for dev)
kubectl --kubeconfig k3s-kubeconfig.yaml apply -f deploy/k8s/etcd-official.yaml
```

Check deployments:

```
kubectl --kubeconfig k3s-kubeconfig.yaml get pods -n monitoring
kubectl --kubeconfig k3s-kubeconfig.yaml get svc -n monitoring
kubectl --kubeconfig k3s-kubeconfig.yaml get pods -n datastore
```

Grafana credentials (default for kube-prometheus-stack):

- Username: admin
- Password: retrieve with: `kubectl get secret --namespace monitoring monitoring-grafana -o jsonpath="{.data.admin-password}" | base64 -d ; echo`

Port-forward to access Grafana locally:

```
kubectl -n monitoring port-forward svc/monitoring-grafana 3000:80
# Visit http://localhost:3000
```

## 5. Running and Testing

Apply manifests to run GreenScale services and controller in the k3s cluster. The repo includes `deploy/k8s/k8s-greenscale.yaml`:

```
---
apiVersion: v1
kind: Namespace
metadata:
  name: greenscale
---
apiVersion: apps/v1
kind: Deployment
metadata:
  name: decision-engine
  namespace: greenscale
spec:
  replicas: 1
  selector:
    matchLabels: { app: decision-engine }
  template:
    metadata:
      labels: { app: decision-engine }
    spec:
      containers:
        - name: decision-engine
          image: greenscale/decision-engine:dev
          imagePullPolicy: IfNotPresent
          ports:
            - containerPort: 50051
            - containerPort: 9000 # metrics
          env:
            - name: SUSTAINABILITY_SIGNALS_ADDR
              value: "sustainability-signals.greenscale.svc.cluster.local:50053"
            - name: DEFAULT_LOCATION
              value: "local"
            - name: DEFAULT_ZONE
              value: "z0"
            - name: METRICS_PORT
              value: "9000"
---
apiVersion: v1
kind: Service
metadata:
  name: decision-engine
  namespace: greenscale
spec:
  selector: { app: decision-engine }
  ports:
    - name: grpc
      port: 50051
      targetPort: 50051
    - name: metrics
      port: 9000
      targetPort: 9000
---
apiVersion: apps/v1
kind: Deployment
metadata:
  name: consolidation-engine
  namespace: greenscale
spec:
  replicas: 1
  selector:
    matchLabels: { app: consolidation-engine }
  template:
    metadata:
      labels: { app: consolidation-engine }
    spec:
      containers:
        - name: consolidation-engine
          image: greenscale/consolidation-engine:dev
          imagePullPolicy: IfNotPresent
          env:
            - name: PORT
              value: "50052"
            - name: SUSTAINABILITY_SIGNALS_ADDR
              value: "sustainability-signals.greenscale.svc.cluster.local:50053"
            - name: DEFAULT_LOCATION
              value: "local"
            - name: DEFAULT_ZONE
              value: "z0"
            - name: METRICS_PORT
              value: "9000"
          ports:
            - containerPort: 50052
            - containerPort: 9000 # metrics
---
apiVersion: v1
kind: Service
metadata:
  name: consolidation-engine
  namespace: greenscale
spec:
  selector: { app: consolidation-engine }
  ports:
    - name: grpc
      port: 50052
      targetPort: 50052
    - name: metrics
      port: 9000
      targetPort: 9000
---
apiVersion: apps/v1
kind: Deployment
metadata:
  name: sustainability-signals
  namespace: greenscale
spec:
  replicas: 1
  selector:
    matchLabels: { app: sustainability-signals }
  template:
    metadata:
      labels: { app: sustainability-signals }
    spec:
      containers:
        - name: sustainability-signals
          image: greenscale/sustainability-signals:dev
          imagePullPolicy: IfNotPresent
          env:
            - name: PORT
              value: "50053"
            - name: METRICS_PORT
              value: "9000"
          ports:
            - containerPort: 50053
            - containerPort: 9000 # metrics
---
apiVersion: v1
kind: Service
metadata:
  name: sustainability-signals
  namespace: greenscale
spec:
  selector: { app: sustainability-signals }
  ports:
    - name: grpc
      port: 50053
      targetPort: 50053
    - name: metrics
      port: 9000
      targetPort: 9000
---
apiVersion: apps/v1
kind: Deployment
metadata:
  name: power-management-service
  namespace: greenscale
spec:
  replicas: 1
  selector:
    matchLabels: { app: power-management-service }
  template:
    metadata:
      labels: { app: power-management-service }
    spec:
      containers:
        - name: power-management-service
          image: greenscale/power-management-service:dev
          imagePullPolicy: IfNotPresent
          ports: [{ containerPort: 8000 }]
---
apiVersion: v1
kind: Service
metadata:
  name: power-management-service
  namespace: greenscale
spec:
  selector: { app: power-management-service }
  ports:
    - name: http
      port: 8000
      targetPort: 8000
    - name: metrics
      port: 9000
      targetPort: 8000
---
apiVersion: apps/v1
kind: Deployment
metadata:
  name: greenscale-controller
  namespace: greenscale
spec:
  replicas: 1
  selector:
    matchLabels: { app: greenscale-controller }
  template:
    metadata:
      labels: { app: greenscale-controller }
    spec:
      serviceAccountName: greenscale-controller
      containers:
        - name: controller
          image: greenscale/controller:dev
          imagePullPolicy: IfNotPresent
---
apiVersion: v1
kind: ServiceAccount
metadata:
  name: greenscale-controller
  namespace: greenscale
---
apiVersion: rbac.authorization.k8s.io/v1
kind: ClusterRole
metadata:
  name: greenscale-controller
rules:
  - apiGroups: [""]
    resources: ["pods"]
    verbs: ["get", "list", "watch"]
---
apiVersion: rbac.authorization.k8s.io/v1
kind: ClusterRoleBinding
metadata:
  name: greenscale-controller
roleRef:
  apiGroup: rbac.authorization.k8s.io
  kind: ClusterRole
  name: greenscale-controller
subjects:
  - kind: ServiceAccount
    name: greenscale-controller
    namespace: greenscale
```

Apply the manifests:

```
kubectl --kubeconfig k3s-kubeconfig.yaml apply -f deploy/k8s/k8s-greenscale.yaml
kubectl --kubeconfig k3s-kubeconfig.yaml get pods -n greenscale -o wide
```

Tail logs, for example the controller:

```
kubectl --kubeconfig k3s-kubeconfig.yaml logs -n greenscale deploy/greenscale-controller -f
```

Smoke test the Power Management Service (port-forward):

```
kubectl --kubeconfig k3s-kubeconfig.yaml -n greenscale port-forward svc/power-management-service 8080:8000
curl -X POST http://localhost:8080/nodes/node-1/power-on
curl -X POST http://localhost:8080/nodes/node-1/power-off
```

Apply ServiceMonitors to scrape service metrics (requires kube-prometheus-stack):

```
kubectl --kubeconfig k3s-kubeconfig.yaml apply -f deploy/monitoring/servicemonitors.yaml
kubectl --kubeconfig k3s-kubeconfig.yaml -n monitoring get servicemonitors
```

## 6. Accessing Dashboards

Prometheus UI
- Port-forward:
```
kubectl --kubeconfig k3s-kubeconfig.yaml -n monitoring port-forward \
  svc/monitoring-kube-prometheus-prometheus 9090:9090
```
- Open http://localhost:9090
- Verify targets are scraping: Status -> Targets, look for `kubernetes-service-endpoints` entries for GreenScale services.
- Try queries:
  - `decision_engine_rpc_requests_total`
  - `consolidation_engine_cluster_cpu_utilization_ratio`
  - `decision_engine_cluster_memory_utilization_ratio`
  - `pms_actions_total`

Grafana UI
- Port-forward:
```
kubectl --kubeconfig k3s-kubeconfig.yaml -n monitoring port-forward \
  svc/monitoring-grafana 3000:80
```
- Open http://localhost:3000
- Credentials: default is `admin` / `prom-operator`. To confirm (or if your deployment overrides it), run:
```
kubectl --kubeconfig k3s-kubeconfig.yaml -n monitoring get secret monitoring-grafana \
  -o jsonpath="{.data.admin-password}" | base64 -d ; echo
```
- Built-in dashboards to check:
  - Kubernetes / Compute Resources / Cluster
  - Kubernetes / Compute Resources / Node (Pods)
  - Kubernetes / Compute Resources / Namespace (Pods)
  - Explore custom metrics: search for `decision_engine_` or `consolidation_engine_`.

## 7. docker-compose.yml (local only)

The project ships a `docker-compose.yml` for local testing outside of Kubernetes. See the root of the repository and run:

```
docker compose up --build
```

## 8. End-to-End Test Commands (Cheat Sheet)

From a clean checkout:

```
# 1) Build all microservice images locally
docker compose build

# 2) Create Multipass VMs and k3s
multipass.exe launch 22.04 -n k3s-master -c 2 -m 2G -d 20G
multipass.exe launch 22.04 -n k3s-agent1 -c 1 -m 1G -d 20G
multipass.exe launch 22.04 -n k3s-agent2 -c 4 -m 4G -d 20G
multipass.exe exec k3s-master -- sudo sh -c "curl -sfL https://get.k3s.io | INSTALL_K3S_EXEC='server --write-kubeconfig-mode=644' sh -"
$TOKEN = multipass.exe exec k3s-master -- sudo cat /var/lib/rancher/k3s/server/node-token
$MASTER_IP = (multipass.exe info k3s-master | Select-String -Pattern 'IPv4:' | ForEach-Object { ($_ -split '\s+')[1] })
multipass.exe exec k3s-agent1 -- sh -lc "curl -sfL https://get.k3s.io | K3S_URL=https://$MASTER_IP:6443 K3S_TOKEN=$TOKEN sh -"
multipass.exe exec k3s-agent2 -- sh -lc "curl -sfL https://get.k3s.io | K3S_URL=https://$MASTER_IP:6443 K3S_TOKEN=$TOKEN sh -"

# 3) Generate kubeconfig (Windows PowerShell)
multipass.exe exec k3s-master -- sudo cat /etc/rancher/k3s/k3s.yaml > k3s-kubeconfig.yaml
(Get-Content k3s-kubeconfig.yaml).replace('127.0.0.1', $MASTER_IP) | Set-Content k3s-kubeconfig.yaml

# 4) Deploy infra (Prometheus, Grafana) and etcd (official manifest)
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm repo update
helm upgrade --install monitoring prometheus-community/kube-prometheus-stack -n monitoring --create-namespace
kubectl --kubeconfig k3s-kubeconfig.yaml apply -f deploy/k8s/etcd-official.yaml

# 5) Deploy GreenScale services and controller
kubectl --kubeconfig k3s-kubeconfig.yaml apply -f deploy/k8s/k8s-greenscale.yaml
kubectl --kubeconfig k3s-kubeconfig.yaml -n greenscale get pods -o wide

# 6) Verify controller logs
kubectl --kubeconfig k3s-kubeconfig.yaml logs -n greenscale deploy/greenscale-controller -f

# 7) Port-forward PMS and test REST
kubectl --kubeconfig k3s-kubeconfig.yaml -n greenscale port-forward svc/power-management-service 8080:8000 &
sleep 2
curl -X POST http://localhost:8080/nodes/node-1/power-on
curl -X POST http://localhost:8080/nodes/node-1/power-off

# 8) (Optional) Simulate node conditions
kubectl drain <worker-node-name> --ignore-daemonsets --delete-emptydir-data
kubectl uncordon <worker-node-name>
```

Notes on Node Simulation:
- Adjust the number of Multipass worker VMs in `docs/SETUP.md` Section 2 to simulate different cluster sizes.
- Use node labels (already provided in the k3s multipass setup) to emulate racks/zones and test placement filtering.

## 8. Metrics Integration (Prometheus & Grafana)

Overview
- This setup uses the `kube-prometheus-stack` Helm chart, which includes:
  - Prometheus Operator + Prometheus
  - Grafana
  - Node Exporter (as a DaemonSet on each node)
  - kube-state-metrics

Node metrics via Node Exporter
- CPU usage (per node) example PromQL:
```
1 - avg by (instance) (rate(node_cpu_seconds_total{mode="idle"}[2m]))
```
- Memory usage (per node):
```
1 - (node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes)
```

Access Prometheus and Grafana
```
# Prometheus (find actual service if name differs)
kubectl -n monitoring get svc | grep prometheus
kubectl -n monitoring port-forward svc/monitoring-kube-prometheus-prometheus 9090:9090
# Visit http://localhost:9090

# Grafana
kubectl -n monitoring port-forward svc/monitoring-grafana 3000:80
# Visit http://localhost:3000 (default admin/prom-operator; override instructions below)
```

Feeding metrics to Decision/Consolidation Engines
- Engines can query Prometheus’ HTTP API inside the cluster.
- Common in-cluster URL (verify with `kubectl -n monitoring get svc`):
  - `http://monitoring-kube-prometheus-prometheus.monitoring.svc:9090`
  - Or `http://prometheus-operated.monitoring.svc:9090` (if present)
- Set in `k8s-greenscale.yaml` as env for the engines (example already shown for `SUSTAINABILITY_SIGNALS_ADDR`; add similar):
```
env:
  - name: PROMETHEUS_BASE_URL
    value: "http://monitoring-kube-prometheus-prometheus.monitoring.svc:9090"
```

Quick Python example to query Prometheus (inside engines)
```
import os, requests
base = os.getenv('PROMETHEUS_BASE_URL', 'http://monitoring-kube-prometheus-prometheus.monitoring.svc:9090')
q_cpu = '1 - avg by (instance) (rate(node_cpu_seconds_total{mode="idle"}[2m]))'
r = requests.get(f"{base}/api/v1/query", params={"query": q_cpu}, timeout=3)
r.raise_for_status()
print(r.json()["data"]["result"])  # vector results with per-node values
```

Instrumenting GreenScale services (optional but recommended)
- Expose app metrics for Prometheus using one of:
  - gRPC services: `prometheus_client.start_http_server(9000)` and custom counters/histograms.
  - FastAPI service: `prometheus-fastapi-instrumentator` to expose `/metrics`.
- Example ServiceMonitor to scrape a service with a named `metrics` port:
```
apiVersion: monitoring.coreos.com/v1
kind: ServiceMonitor
metadata:
  name: greenscale-decision-engine
  namespace: monitoring
spec:
  namespaceSelector:
    matchNames: ["greenscale"]
  selector:
    matchLabels:
      app: decision-engine
  endpoints:
    - port: metrics
      interval: 30s
```
Note: Ensure the corresponding Service in `greenscale` exposes a named port `metrics` for the metrics endpoint.

Grafana Dashboards
- kube-prometheus-stack ships with standard Node Exporter and Kubernetes dashboards pre-loaded.
- Add custom dashboards for GreenScale by importing JSON or creating new ones, querying your custom metrics.
