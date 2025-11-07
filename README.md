# GreenScale

GreenScale is an energy-aware scheduling system for on‑premise Kubernetes clusters. It combines a Python operator (kopf) and several microservices to make placement and consolidation decisions using sustainability signals (grid carbon intensity, thermal data) and hardware power control.

Core components
- decision_engine (gRPC): synchronous placement decisions
- consolidation_engine (gRPC): asynchronous consolidation & migrations
- sustainability_signals (gRPC): carbon/thermal signals
- power_management_service (FastAPI): IPMI abstraction layer (mocked)
- greenscale-controller (kopf): watches Pods and logs events (scaffold)
- **vmengine (gRPC)**: automated Multipass VM management (NEW!)

Observability
- kube-prometheus-stack (Prometheus, Grafana, Node Exporter, kube-state-metrics)
- ServiceMonitors for all GreenScale services

Dev cluster options
- Multipass + k3s (heterogeneous VMs)

Getting started

### Quick Start (Automated with vmEngine) 🚀

**New!** Automated cluster provisioning in one command:

```bash
# 1. Start vmEngine service
cd pkg/vmengine && dotnet run &

# 2. Run automated provisioning
cd ../../setup && ./provision-k3s-cluster.sh

# Result: Complete 3-node k3s cluster ready in ~2 minutes!
```

See [VMENGINE_INTEGRATION.md](VMENGINE_INTEGRATION.md) for details.

### Manual Setup (Traditional)

1) Build images locally
   - `docker compose build`
   - `docker build -t greenscale/controller:dev ./cmd/greenscale-controller`
2) Create a k3s cluster with Multipass VMs
   - **Automated**: `./setup/provision-k3s-cluster.sh` (uses vmEngine)
   - **Manual**: See `docs/SETUP.md` Section 2 for exact commands
3) Load images into the VMs (import via `ctr`) or push to a registry
   - This repo has commands in `docs/SETUP.md` for the import flow
4) Deploy GreenScale
   - `kubectl --kubeconfig k3s-kubeconfig.yaml apply -f deploy/k8s/k8s-greenscale.yaml`
   - `kubectl --kubeconfig k3s-kubeconfig.yaml apply -f deploy/k8s/etcd-official.yaml` (single-node etcd)
5) Deploy monitoring and ServiceMonitors
   - Install kube-prometheus-stack via Helm (see `docs/SETUP.md`)
   - `kubectl --kubeconfig k3s-kubeconfig.yaml apply -f deploy/monitoring/servicemonitors.yaml`

Dashboards & metrics
- Grafana: `kubectl --kubeconfig k3s-kubeconfig.yaml -n monitoring port-forward svc/monitoring-grafana 3000:80`
- Prometheus: `kubectl --kubeconfig k3s-kubeconfig.yaml -n monitoring port-forward svc/monitoring-kube-prometheus-prometheus 9090:9090`
- Check metrics:
  - Search for `decision_engine_rpc_requests_total`, `consolidation_engine_cluster_cpu_utilization_ratio`, `pms_actions_total`, etc.
  - Grafana built-ins: Kubernetes / Compute Resources dashboards (Node/Pod/Cluster)

### Documentation

- **[VMENGINE_INTEGRATION.md](VMENGINE_INTEGRATION.md)** - 🆕 Automated VM provisioning guide
- **[docs/VMENGINE.md](docs/VMENGINE.md)** - 🆕 vmEngine API reference and usage
- **[docs/SETUP.md](docs/SETUP.md)** - Detailed manual setup instructions
- **[quickstart.md](quickstart.md)** - Post-install smoke test guide

### Verify quickly
- Follow `quickstart.md` for a post-install smoke test (pod status, REST smoke test, Prometheus/Grafana queries).
