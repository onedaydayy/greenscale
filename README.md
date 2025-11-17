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

## Getting Started

### Quick Start (Recommended) 🚀

Deploy a complete GreenScale cluster with 2 customer VMs for demonstration in one command:

```bash
# Prerequisites: Install .NET SDK, Docker, Multipass, kubectl, helm, grpcurl

# 1. Start vmEngine service
cd pkg/vmengine && dotnet run &

# 2. One-shot deployment (uses existing Docker images)
    cd ../../setup && ./deploy-all.sh --customer-vms 2

# Result: Fully operational 5-node cluster in ~5-7 minutes!
```

**What gets deployed:**
- **Core nodes:** k3s-master (2 CPU/2 GB), k3s-agent1 (1 CPU/1 GB), k3s-agent2 (4 CPU/4 GB)
- **Customer nodes:** k3s-client-1, k3s-client-2 (2 CPU/2 GB each)
- **Services:** Decision engine, consolidation engine, sustainability signals, power management, BMS data feeder, predictive scaling, power monitor, workload simulator, control panel
- **Infrastructure:** etcd datastore, HVAC zone configurations, node registrations
- **Monitoring:** Prometheus, Grafana, Node Exporter, kube-state-metrics, ServiceMonitors

**First-time setup** (rebuild Docker images):
```bash
./setup/deploy-all.sh --customer-vms 2 --rebuild
```

**Performance features:**
- Parallel VM provisioning and k3s node joins
- Concurrent image distribution to all nodes
- Parallel node registration and HVAC zone initialization
- Skip image rebuilds by default for faster iteration

### Post-Deployment Verification

**Check cluster status:**
```bash
kubectl --kubeconfig k3s-kubeconfig.yaml get nodes -o wide
kubectl --kubeconfig k3s-kubeconfig.yaml get pods -n greenscale
kubectl --kubeconfig k3s-kubeconfig.yaml get pods -n monitoring
```

**Access Grafana dashboard:**
```bash
./setup/access-grafana.sh
# Opens http://localhost:3000 (admin / prom-operator)
```

**Access Prometheus:**
```bash
kubectl --kubeconfig k3s-kubeconfig.yaml -n monitoring port-forward svc/monitoring-kube-prometheus-prometheus 9090:9090
# Opens http://localhost:9090
```

**Run comprehensive smoke tests:**
```bash
# Follow quickstart.md for detailed verification
# Includes: pod status checks, REST API tests, Prometheus metrics validation
```

### Advanced Deployment Options

**Customize VM count:**
```bash
./setup/deploy-all.sh --customer-vms 0   # Core nodes only
./setup/deploy-all.sh --customer-vms 3   # 3 customer VMs
```

**Skip monitoring stack:**
```bash
./setup/deploy-all.sh --customer-vms 2 --skip-monitoring
```

**Clean existing deployment first:**
```bash
./setup/deploy-all.sh --customer-vms 2 --clean
```

**Complete teardown:**
```bash
./setup/master-teardown.sh                    # Standard cleanup
./setup/master-teardown.sh --clean-docker     # Also remove Docker images
```

**Manual step-by-step deployment:**

For granular control over the deployment process, see [docs/SETUP.md](docs/SETUP.md) for detailed instructions on:
1. Building Docker images individually
2. Provisioning k3s cluster manually
3. Loading images via `ctr` or registry
4. Deploying services incrementally
5. Configuring monitoring stack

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
