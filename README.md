# GreenScale: Energy-Aware Kubernetes Scheduling System

> **A comprehensive microservices-based platform for sustainability-driven workload management in on-premise Kubernetes clusters**

[![License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![.NET](https://img.shields.io/badge/.NET-9.0-purple.svg)](https://dotnet.microsoft.com/)
[![k3s](https://img.shields.io/badge/kubernetes-k3s-326CE5.svg)](https://k3s.io/)

---

## 📋 Table of Contents

- [Project Overview](#-project-overview)
- [Key Features](#-key-features)
- [System Architecture](#-system-architecture)
- [Quick Start](#-quick-start)
- [Usage Examples](#-usage-examples)
- [Documentation](#-documentation)
- [Contributing](#-contributing)
- [License](#-license)

---

## 🎯 Project Overview

**GreenScale** is an intelligent, energy-aware scheduling system designed for on-premise Kubernetes clusters. It optimizes pod placement and workload consolidation based on multiple sustainability signals:

- ⚡ **Real-time power consumption** from node metrics
- 🌡️ **Thermal efficiency** from datacenter HVAC zones
- 🌍 **Carbon intensity** from grid composition data
- 🤖 **ML-powered predictions** for proactive scaling

### Problem Statement

Traditional Kubernetes schedulers focus solely on resource availability and constraints, ignoring:
- Energy efficiency and power consumption (~1-2% of global electricity used by datacenters)
- Carbon footprint of workload placement
- Thermal characteristics of datacenter zones
- Opportunities for workload consolidation (clusters often run at 20-30% utilization)

### Solution

GreenScale extends Kubernetes with a **multi-layer decision framework**:

**Core Engines:**
1. **Decision Engine** - Energy-aware pod placement using weighted cost function
2. **Consolidation Engine** - Automated workload consolidation and node power-down
3. **Predictive Scaling Engine** - ML-based resource forecasting (LSTM + XGBoost)
4. **Power Monitor** - Real-time power consumption tracking
5. **Sustainability Signals** - Carbon intensity and thermal data aggregation

**Supporting Services:**
6. **Power Management Service** - Node lifecycle control and VM management
7. **BMS Data Feeder** - HVAC zone thermal simulation
8. **Workload Simulator** - Stress testing and load generation
9. **Control Panel** - Web-based monitoring dashboard
10. **vmEngine** - VM provisioning and lifecycle management
11. **GreenScale Controller** - Kubernetes operator for pod scheduling

**Result:** Reduce datacenter energy consumption and carbon footprint while maintaining workload performance.

### Target Users

- **DevOps Engineers** - Managing on-premise Kubernetes clusters
- **Sustainability Teams** - Tracking datacenter carbon footprint
- **Researchers** - Exploring energy-aware scheduling algorithms
- **Students** - Learning about distributed systems and green computing

---

## ✨ Key Features

### Core Engine Capabilities

#### 1️⃣ Energy-Aware Pod Placement (Decision Engine)
- Multi-factor cost function weighing energy, thermal, and carbon metrics
- Real-time hardware power models (TDP-based calculations)
- Configurable weights to prioritize different sustainability goals
- Wake-up penalty to discourage powering idle nodes
- gRPC API for scheduler integration

#### 2️⃣ Intelligent Workload Consolidation (Consolidation Engine)
- Automated pod migration from underutilized nodes (<30% CPU by default)
- Graceful power-down of idle nodes
- ML-guided consolidation to avoid thrashing
- Real-time energy savings tracking (kWh and USD)
- Placement cooldown to prevent conflicts (5-min default)

#### 3️⃣ Predictive Scaling (Predictive Scaling Engine)
- Hybrid ML model (LSTM + XGBoost) for 5-15 minute forecasts
- Prevents reactive scaling through proactive decisions
- Time-series feature engineering with lag features
- Automatic model retraining with 7+ days of data
- Confidence scoring for scaling recommendations

#### 4️⃣ Real-Time Power Monitoring (Power Monitor)
- Linear power model: `P = P_idle + (P_max - P_idle) × CPU_utilization`
- Integration with Prometheus node_exporter
- Per-node and cluster-wide power metrics
- Carbon emissions calculation (gCO₂)
- Cumulative energy tracking (kWh)

#### 5️⃣ Sustainability Signals (Sustainability Signals Service)
- WattTime MOER API integration for real-time carbon intensity
- HVAC zone thermal simulation (4 datacenter zones)
- Intelligent caching (10-min TTL for carbon, 24h for regions)
- Fallback values for API unavailability
- gRPC API for carbon and thermal data queries

### Supporting Service Capabilities

#### 6️⃣ Node Lifecycle Management (Power Management Service)
- REST API for node registration and power control
- Integration with vmEngine for VM lifecycle operations
- Periodic VM state synchronization (30s default interval)
- etcd-backed persistent node metadata and state
- Prometheus metrics for node power state

#### 7️⃣ HVAC Simulation (BMS Data Feeder)
- Realistic thermal data generation for 4 HVAC zones
- Time-of-day temperature variations
- Humidity and energy consumption tracking
- Automatic etcd updates (30s interval)
- Prometheus metrics for zone conditions

#### 8️⃣ Load Testing (Workload Simulator)
- REST API for stress test generation
- Configurable CPU/memory intensity (low/medium/high)
- Kubernetes Job-based workload deployment
- Duration and replica count control
- Integration with Control Panel

#### 9️⃣ Monitoring Dashboard (Control Panel)
- Web-based cluster introspection interface
- Real-time pod and node status visualization
- Decision and consolidation event logs
- Integrated workload simulator controls
- Health checks for all GreenScale services

#### 🔟 VM Management (vmEngine)
- gRPC API for Multipass VM operations
- Provision, start, stop, delete VM lifecycle
- C#/.NET implementation for Windows/Linux/macOS
- VM info queries and command execution
- Host networking for external access

#### 1️⃣1️⃣ Kubernetes Integration (GreenScale Controller)
- Custom Kubernetes operator (kopf-based) for pod scheduling
- Watches pod creation events and schedules to optimal nodes
- Automatic integration with Decision Engine (gRPC)
- Sends placement notifications to Consolidation Engine
- Skips system namespaces (kube-system, monitoring, greenscale, datastore)
- Prometheus metrics for scheduling operations
- RBAC-compliant cluster access

### Cross-Cutting Features

#### 📈 Full Observability
- Prometheus metrics from all 11 services
- Pre-built Grafana dashboards with 20+ panels
- Service health checks (gRPC + HTTP)
- Structured JSON logging with correlation IDs
- Distributed tracing support

#### 🔒 Security & Reliability
- etcd-backed persistent state
- Graceful degradation on service failures
- Automatic retry logic with exponential backoff
- Input validation and error handling
- Kubernetes RBAC integration

### Automation Features

#### 🚀 One-Command Deployment
```bash
./setup/deploy-all.sh --customer-vms 2
```
Provisions VMs, sets up k3s cluster, deploys all services, and configures monitoring in ~5-7 minutes.

#### 🔄 VM State Synchronization
- Automatic sync between vmEngine and etcd (30s default interval)
- Auto-detection of manually started/stopped VMs
- Graceful state conflict resolution

#### 🎛️ Control Panel
- Web-based dashboard for cluster introspection
- Real-time pod and node status
- Decision and consolidation event logs
- Integrated workload simulator

---

## 🏗️ System Architecture

### High-Level Overview

```
┌──────────────────────────────────────────────────────────────────┐
│                     Kubernetes Cluster (k3s)                     │
│                                                                  │
│  ┌────────────────────────────────────────────────────────────┐ │
│  │                  GreenScale Services                       │ │
│  │                                                            │ │
│  │  Decision Engine ──┐                                       │ │
│  │  (Pod Placement)   │                                       │ │
│  │                    ├──▶ Sustainability Signals ◄───────┐   │ │
│  │  Consolidation     │     (Carbon + Thermal)             │   │ │
│  │  Engine            │              │                     │   │ │
│  │  (Optimization) ───┘              │                     │   │ │
│  │                                   │                     │   │ │
│  │  Predictive Scaling ──────────────┘                     │   │ │
│  │  (ML Forecasting)                                       │   │ │
│  │                                                          │   │ │
│  │  Power Monitor ◄──────────────────────────────────────┐ │   │ │
│  │  (Metrics)                                            │ │   │ │
│  │                                                        │ │   │ │
│  │  Power Management ◄─── Consolidation Engine          │ │   │ │
│  │  Service (Node Control)                               │ │   │ │
│  │         │                                              │ │   │ │
│  │         └──▶ vmEngine (VM Lifecycle) ───▶ Multipass   │ │   │ │
│  │                                                        │ │   │ │
│  │  BMS Data Feeder ──────────────────────────────────────┘   │ │
│  │  (HVAC Simulation)                                         │ │
│  └────────────────────────────────────────────────────────────┘ │
│                                                                  │
│  ┌────────────────────────────────────────────────────────────┐ │
│  │  Infrastructure: etcd, Prometheus, Grafana                 │ │
│  └────────────────────────────────────────────────────────────┘ │
└──────────────────────────────────────────────────────────────────┘
```

### Microservices

| Service | Port | Protocol | Purpose |
|---------|------|----------|---------|
| **Decision Engine** | 50051 | gRPC | Energy-aware pod placement |
| **Consolidation Engine** | 50052 | gRPC | Workload consolidation |
| **Predictive Scaling** | 50054 (gRPC), 9004 (metrics) | gRPC | ML-based forecasting |
| **Sustainability Signals** | 50053 | gRPC | Carbon/thermal data |
| **Power Management** | 8000 | REST | Node lifecycle control |
| **Power Monitor** | 9003 | Metrics | Power consumption tracking |
| **BMS Data Feeder** | 9002 | Metrics | HVAC simulation |
| **Workload Simulator** | 8100 | REST | Stress testing |
| **Control Panel** | 8200 | REST+Web | Dashboard |
| **vmEngine** | 5209 | gRPC | VM management |
| **GreenScale Controller** | - | Operator | Kubernetes operator |

**For detailed architecture diagrams, data flows, and technical specifications, see [SERVICE_DOCUMENTATION.md](SERVICE_DOCUMENTATION.md).**

---

## 🚀 Quick Start

### Prerequisites

- **OS:** Linux, macOS, or Windows with WSL2
- **Docker:** 24+ with Compose plugin
- **Multipass:** 1.13+ (VM provisioning)
- **.NET SDK:** 9.0+ (for vmEngine)
- **kubectl:** 1.30+
- **Helm:** 3.12+
- **Resources:** 20GB disk, 8GB RAM (16GB recommended)

### Installation

#### 1. Install Dependencies

**Docker:**
```bash
# Linux
curl -fsSL https://get.docker.com | sh

# macOS/Windows: Install Docker Desktop
```

**Multipass:**
```bash
# Linux
sudo snap install multipass

# macOS
brew install multipass

# Windows
winget install Canonical.Multipass
```

**.NET SDK:**
```bash
# Linux/macOS
curl -fsSL https://dot.net/v1/dotnet-install.sh | bash -s -- --channel 9.0

# Windows
winget install Microsoft.DotNet.SDK.9
```

**kubectl and Helm:**
```bash
# kubectl
curl -LO "https://dl.k8s.io/release/$(curl -L -s https://dl.k8s.io/release/stable.txt)/bin/linux/amd64/kubectl"
sudo install kubectl /usr/local/bin/

# Helm
curl https://raw.githubusercontent.com/helm/helm/main/scripts/get-helm-3 | bash
```

#### 2. Clone Repository

```bash
git clone <repository-url>
cd CSC3104_Group11
```

#### 3. Deploy GreenScale

**Option A: Automated Deployment (Recommended)**

```bash
# Terminal 1: Start vmEngine from the root dir
./run-vmengine.sh

# Terminal 2: Deploy everything
cd setup
# specify you want the docker images rebuilt
./deploy-all.sh --rebuild --customer-vms 2
```

**What this does:**
- Provisions 5 VMs (1 master + 2 core agents + 2 customer nodes)
- Installs k3s cluster
- Builds and deploys all Docker images
- Configures etcd with node metadata and HVAC zones
- Deploys Prometheus and Grafana monitoring

**Time:** ~5-7 minutes

**Option B: Manual Deployment**

See the [Detailed Setup Guide](docs/SETUP.md) for step-by-step manual installation.

#### 4. Verify Deployment

```bash
# Check cluster nodes
kubectl --kubeconfig k3s-kubeconfig.yaml get nodes

# Check GreenScale pods (all should be Running)
kubectl --kubeconfig k3s-kubeconfig.yaml get pods -n greenscale

# Check monitoring stack
kubectl --kubeconfig k3s-kubeconfig.yaml get pods -n monitoring
```

#### 5. Access Dashboards

**Grafana:**
```bash
./setup/access-grafana.sh
# Opens http://localhost:3000
# Login: admin / prom-operator
```

**Prometheus:**
```bash
kubectl --kubeconfig k3s-kubeconfig.yaml -n monitoring \
  port-forward svc/monitoring-kube-prometheus-prometheus 9090:9090
# Open http://localhost:9090
```

**Control Panel:**
```bash
cd pkg/control_panel
./setup.sh # automatically creates venv and compiles protobufs
./run.sh
# Open http://localhost:8200
```

---

## 💡 Usage Examples

### Example 1: Energy-Aware Pod Placement

```bash
# Create deployment
kubectl --kubeconfig k3s-kubeconfig.yaml create deployment nginx --image=nginx --replicas=5

# Watch Decision Engine make placement decisions
kubectl --kubeconfig k3s-kubeconfig.yaml -n greenscale \
  logs -f deployment/decision-engine | grep "Optimal node"

# Output shows cost breakdown:
# INFO - Optimal node for nginx-xxx: k3s-agent-2 (cost: 3.45)
# INFO -   CPU: 0.25, Power: 0.68, Carbon: 0.92, Thermal: 0.45
```

### Example 2: Trigger Consolidation

```bash
# Create workload
kubectl --kubeconfig k3s-kubeconfig.yaml create deployment test --image=nginx --replicas=10

# Scale down to trigger consolidation
kubectl --kubeconfig k3s-kubeconfig.yaml scale deployment test --replicas=2

# Watch consolidation happen
kubectl --kubeconfig k3s-kubeconfig.yaml -n greenscale \
  logs -f deployment/consolidation-engine

# Check energy savings
kubectl --kubeconfig k3s-kubeconfig.yaml -n greenscale \
  port-forward svc/power-monitor 9003:9003 &

curl http://localhost:9003/metrics | grep greenscale_energy_saved_kwh
# greenscale_energy_saved_kwh 2.45
```

### Example 3: Stress Test with Workload Simulator

```bash
# Port-forward simulator
kubectl --kubeconfig k3s-kubeconfig.yaml -n greenscale \
  port-forward svc/workload-simulator 8100:8100 &

# Trigger heavy stress test
curl -X POST http://localhost:8100/stress/heavy \
  -H "Content-Type: application/json" \
  -d '{"duration_seconds": 600, "replicas": 10}'

# Monitor cluster response
watch kubectl --kubeconfig k3s-kubeconfig.yaml top nodes
```

### Example 4: Query Carbon Intensity

```bash
# Port-forward Sustainability Signals
kubectl --kubeconfig k3s-kubeconfig.yaml -n greenscale \
  port-forward svc/sustainability-signals 50053:50053 &

# Get current carbon intensity
grpcurl -plaintext -d '{}' \
  localhost:50053 sustainability_signals.SustainabilitySignals/GetCarbonIntensity

# Response:
# {
#   "carbon_intensity_gco2_kwh": 385.2,
#   "source": "watttime",
#   "timestamp": 1707123456
# }
```

**For more examples and detailed usage scenarios, see [Example Usage](SERVICE_DOCUMENTATION.md#example-usage) in the technical documentation.**

---

## 📚 Documentation

### General Documentation

- **README** (this file) - Project overview and quick start
- **[SETUP Guide](docs/SETUP.md)** - Detailed manual setup instructions
- **[Quickstart](quickstart.md)** - Post-deployment verification checklist

### Technical Documentation

- **[SERVICE_DOCUMENTATION.md](SERVICE_DOCUMENTATION.md)** - Comprehensive technical guide including:
  - Detailed service architecture and data flows
  - API definitions for all services (gRPC/REST)
  - Configuration reference
  - Running services locally
  - Testing procedures
  - Troubleshooting guides
  - Performance tuning
  - Security considerations
  - Backup and recovery

### Specialized Documentation

- **[vmEngine API](docs/VMENGINE.md)** - VM management API reference
- **[Prometheus Metrics](docs/PROMETHEUS_METRICS.md)** - Complete metrics catalog
- **[Port Forwarding](docs/PORT_FORWARD.md)** - Service access guide
- **[Multipass Setup](docs/multipass_setup_guide.md)** - VM hypervisor installation

### Folder Structure

```
CSC3104_Group11/
├── pkg/                          # Microservices source code (11 services)
│   ├── decision_engine/          # Energy-aware pod placement
│   ├── consolidation_engine/     # Workload consolidation
│   ├── predictive_scaling_engine/# ML forecasting
│   ├── sustainability_signals/   # Carbon/thermal data
│   ├── power_management_service/ # Node lifecycle
│   ├── power_monitor/            # Power consumption tracking
│   ├── bms_data_feeder/          # HVAC simulation
│   ├── workload_simulator/       # Stress testing
│   ├── control_panel/            # Web dashboard
│   └── vmengine/                 # VM management (C#)
│
├── cmd/                          # Kubernetes operator
│   └── greenscale-controller/    # Pod scheduling operator
│
├── deploy/                       # Kubernetes manifests
│   ├── k8s/                      # Service deployments
│   └── monitoring/               # Prometheus/Grafana configs
│
├── setup/                        # Deployment automation scripts
│   ├── deploy-all.sh             # One-command deployment
│   ├── master-teardown.sh        # Complete cleanup
│   └── [helper scripts]
│
├── docs/                         # Documentation
├── monitoring/                   # Standalone monitoring stack
├── docker-compose.yml            # Local development
└── SERVICE_DOCUMENTATION.md      # Technical documentation
```

---

## 🔧 Configuration

### Quick Configuration

GreenScale uses environment variables for configuration. Key settings:

**Decision Engine Weights:**
```yaml
WEIGHT_ENERGY: "1.0"       # Energy cost weight (default)
WEIGHT_WAKEUP: "1.0"       # Wake-up penalty weight (default)
WEIGHT_THERMAL: "0.5"      # Thermal cost weight (default)
WEIGHT_RENEWABLE: "0.5"    # Renewable/carbon mismatch weight (default)
CPU_POWER_DELTA_WATTS: "50.0"    # Dynamic CPU power per core
MEM_POWER_DELTA_WATTS: "20.0"    # Dynamic memory power per GB
WAKEUP_PENALTY_VALUE: "1000.0"   # Cold boot penalty value
```

**Consolidation Thresholds:**
```yaml
LOW_UTILIZATION_THRESHOLD: "0.50"          # Nodes below 50% are consolidation candidates
HIGH_UTILIZATION_THRESHOLD: "0.80"         # Nodes above 80% cannot receive workloads
CONSOLIDATION_COOLDOWN_SECONDS: "600"      # Min time between consolidations (10 min)
PLACEMENT_COOLDOWN_SECONDS: "300"          # Avoid consolidating recently placed nodes (5 min)
```

**For complete configuration reference, see [Configuration Guide](SERVICE_DOCUMENTATION.md#configuration).**

---

## 🧪 Testing

### Smoke Test

```bash
# 1. Verify all services running
kubectl --kubeconfig k3s-kubeconfig.yaml get pods -n greenscale
# All pods should be Running

# 2. Test Decision Engine
grpcurl -plaintext localhost:50051 grpc.health.v1.Health/Check

# 3. Check Grafana dashboard
./setup/access-grafana.sh

# 4. Verify metrics collection
curl http://localhost:9003/metrics | grep greenscale_node_power_watts
```

### Integration Test

```bash
# Deploy test workload
kubectl create deployment test-nginx --image=nginx --replicas=5

# Scale down to trigger consolidation
kubectl scale deployment test-nginx --replicas=1

# Verify consolidation and energy savings
kubectl -n greenscale logs deployment/consolidation-engine | grep "Energy saved"
```

**For comprehensive testing procedures, see [Testing Guide](SERVICE_DOCUMENTATION.md#testing).**

---

## 🚢 Deployment

### Production Considerations

1. **High Availability** - Run multiple replicas of stateless services (Decision Engine, Sustainability Signals)
2. **Persistent Storage** - Use PersistentVolumes for ML models and etcd data
3. **Resource Limits** - Set appropriate CPU/memory limits for all services
4. **Monitoring** - Configure Prometheus alerts for critical failures
5. **Backup Strategy** - Daily etcd snapshots and model backups

**For detailed deployment guide, see [Deployment Documentation](SERVICE_DOCUMENTATION.md#deployment).**

---

## 🔧 Troubleshooting

### Common Issues

**Pods stuck in Pending:**
```bash
# Check Decision Engine logs
kubectl -n greenscale logs deployment/decision-engine

# Verify nodes are registered
kubectl -n datastore exec etcd-0 -- etcdctl get /greenscale/nodes/ --prefix
```

**No consolidation happening:**
```bash
# Check CPU threshold
kubectl -n greenscale logs deployment/consolidation-engine | grep threshold

# Verify Predictive Scaling recommendation
kubectl -n greenscale logs deployment/predictive-scaling-engine
```

**Power monitoring shows zero:**
```bash
# Verify node metadata in etcd
kubectl -n datastore exec etcd-0 -- etcdctl get /greenscale/nodes/k3s-master/metadata

# Check Prometheus scraping
kubectl -n monitoring port-forward svc/monitoring-kube-prometheus-prometheus 9090:9090
# Visit http://localhost:9090/targets
```

**For comprehensive troubleshooting, see [Troubleshooting Guide](SERVICE_DOCUMENTATION.md#troubleshooting).**

---

## 🤝 Contributing

We welcome contributions! Please follow these steps:

1. Fork the repository
2. Create a feature branch (`git checkout -b feature/amazing-feature`)
3. Commit your changes (`git commit -m 'Add amazing feature'`)
4. Push to the branch (`git push origin feature/amazing-feature`)
5. Open a Pull Request

### Development Guidelines

- Follow existing code style (PEP 8 for Python, C# conventions)
- Add unit tests for new features
- Update documentation for API changes
- Test with `./setup/deploy-all.sh` before submitting PR

---

## 📄 License

This project is licensed under the [MIT License](LICENSE).

---

## 🙏 Acknowledgments

- **WattTime** for providing carbon intensity API
- **Canonical** for Multipass VM management
- **Prometheus Community** for monitoring stack
- **Kubernetes Community** for k3s
- **CNCF** for cloud-native computing ecosystem

---

## 📞 Support & Resources

- **Documentation:** [SERVICE_DOCUMENTATION.md](SERVICE_DOCUMENTATION.md)
- **Issues:** [GitHub Issues](https://github.com/your-org/greenscale/issues)
- **Discussions:** [GitHub Discussions](https://github.com/your-org/greenscale/discussions)
- **WattTime API:** https://www.watttime.org/api-documentation/
- **k3s Docs:** https://docs.k3s.io/
- **Multipass Docs:** https://multipass.run/docs

---

## 📊 Project Status

**Current Version:** 1.0.0
**Status:** Production-ready for on-premise deployments
**Last Updated:** 2025-01-18

### Roadmap

- [ ] Multi-cluster federation support
- [ ] Advanced ML models (Transformer-based forecasting)
- [ ] Real-time carbon intensity forecasting
- [ ] Integration with cloud providers (AWS, Azure, GCP)
- [ ] Enhanced security (mTLS, RBAC policies)
- [ ] Performance optimizations (caching, batching)

---

**Built with ❤️ for a more sustainable future in cloud computing**

---

*For technical details, architecture diagrams, and API specifications, please refer to [SERVICE_DOCUMENTATION.md](SERVICE_DOCUMENTATION.md).*
