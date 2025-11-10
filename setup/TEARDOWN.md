# GreenScale Teardown Guide

This directory contains multiple teardown scripts for different cleanup scenarios. Choose the appropriate script based on your needs.

## Quick Reference

| Script | Purpose | Use Case |
|--------|---------|----------|
| `master-teardown.sh` | Complete system cleanup | Full teardown including host processes |
| `teardown-greenscale.sh` | GreenScale services only | Clean k8s resources, keep VMs running |
| `cleanup-k3s-cluster.sh` | k3s cluster VMs | Delete k3s VMs via vmEngine |
| `cleanup-all-vms.sh` | Nuclear option | Delete ALL Multipass VMs |

---

## 1. master-teardown.sh (Recommended)

**Complete system teardown including host processes and optional Docker cleanup.**

### Usage

```bash
./setup/master-teardown.sh [options]
```

### Options

- `--clean-docker` - Remove built Docker images (greenscale/*:dev)
- `--keep-vmengine` - Don't stop vmEngine process on host
- `--clean-etcd-data` - Remove etcd persistent volume data
- `--help` - Show help message

### What it does

1. **Stops vmEngine process** on host (PID tracking and cleanup)
2. **Deletes test workloads** in default namespace (auto-power-test, workload-*, test-*)
3. **Runs teardown-greenscale.sh** to clean k8s resources
4. **Optionally removes Docker images** (with --clean-docker)
5. **Optionally cleans etcd data** (with --clean-etcd-data)
6. **Cleans proto build artifacts** (generated _pb2.py files)
7. **Removes temporary test files** (/tmp/*.yaml)

### Examples

```bash
# Standard cleanup (keeps Docker images, etcd data)
./setup/master-teardown.sh

# Complete cleanup including Docker images
./setup/master-teardown.sh --clean-docker

# Clean everything including persistent data
./setup/master-teardown.sh --clean-docker --clean-etcd-data

# Clean k8s but keep vmEngine running
./setup/master-teardown.sh --keep-vmengine
```

### When to use

- End of development session (full cleanup)
- Before redeploying from scratch
- Switching branches with different configurations
- Troubleshooting deployment issues

---

## 2. teardown-greenscale.sh

**Removes GreenScale Kubernetes resources and destroys k3s cluster VMs.**

### Usage

```bash
./setup/teardown-greenscale.sh
```

### What it does

1. Deletes GreenScale deployments and services (greenscale namespace)
2. Removes monitoring stack (Prometheus, Grafana)
3. Deletes etcd datastore
4. Removes namespaces (greenscale, monitoring, datastore)
5. Destroys k3s cluster VMs (calls cleanup-k3s-cluster.sh)
6. Cleans up local artifacts (kubeconfig, proto files)

### When to use

- Redeploy GreenScale services with new configuration
- Clean slate for testing scheduling logic
- After modifying service definitions
- **Does not** stop vmEngine process on host

---

## 3. cleanup-k3s-cluster.sh

**Deletes k3s cluster VMs (master and agents) via vmEngine.**

### Usage

```bash
./setup/cleanup-k3s-cluster.sh
```

### Environment Variables

- `VMENGINE_HOST` - vmEngine address (default: localhost:5209)

### What it does

1. Connects to vmEngine gRPC service
2. Deletes k3s-master, k3s-agent1, k3s-agent2 VMs
3. Falls back to direct multipass commands if vmEngine unavailable
4. Removes k3s-kubeconfig.yaml

### When to use

- Recreate k3s cluster with different configuration
- Fix corrupted k3s cluster state
- Change VM resource allocations
- Part of teardown-greenscale.sh workflow

---

## 4. cleanup-all-vms.sh (Nuclear Option)

**Deletes ALL Multipass VMs managed by vmEngine.**

### Usage

```bash
./setup/cleanup-all-vms.sh
```

### What it does

1. Lists all VMs via vmEngine
2. **Prompts for confirmation** (requires typing "yes")
3. Deletes every VM found
4. Falls back to multipass if vmEngine unavailable

### When to use

⚠️ **Use with caution!** This deletes EVERY VM, not just GreenScale VMs.

- Complete system reset
- Cleaning up after multiple deployments
- Removing all test/development VMs
- **Only use if you're sure you want to delete everything**

---

## Recovery After Teardown

### Standard Recovery (after master-teardown.sh)

```bash
# 1. Start vmEngine (if stopped)
cd pkg/vmengine
ASPNETCORE_URLS="http://0.0.0.0:5209" dotnet run

# 2. Provision k3s cluster
./setup/provision-k3s-cluster.sh

# 3. Register nodes in etcd
./setup/init-greenscale-nodes.sh

# 4. Build service images
docker compose build

# 5. Deploy to k3s
kubectl --kubeconfig k3s-kubeconfig.yaml apply -f deploy/k8s/etcd-official.yaml
kubectl --kubeconfig k3s-kubeconfig.yaml apply -f deploy/k8s/k8s-greenscale.yaml

# 6. Deploy monitoring (optional)
helm --kubeconfig k3s-kubeconfig.yaml install monitoring \
    prometheus-community/kube-prometheus-stack \
    -n monitoring --create-namespace \
    -f deploy/monitoring/prometheus-values.yaml
```

### Quick Recovery (after teardown-greenscale.sh)

If vmEngine is still running:

```bash
./setup/provision-k3s-cluster.sh
./setup/init-greenscale-nodes.sh
kubectl --kubeconfig k3s-kubeconfig.yaml apply -f deploy/k8s/
```

---

## Troubleshooting

### vmEngine won't stop

```bash
# Find vmEngine processes
pgrep -f "dotnet run.*vmengine"

# Force kill
pkill -9 -f "dotnet run.*vmengine"
```

### VMs won't delete via vmEngine

```bash
# Fall back to direct multipass
multipass list
multipass delete k3s-master k3s-agent1 k3s-agent2 --purge
```

### Kubernetes resources stuck in Terminating

```bash
# Force delete pods
kubectl --kubeconfig k3s-kubeconfig.yaml delete pods --all -n greenscale --force --grace-period=0

# Force delete namespace
kubectl --kubeconfig k3s-kubeconfig.yaml delete namespace greenscale --force --grace-period=0
```

### Clean up Docker build cache

```bash
# Remove dangling images
docker image prune -f

# Remove all build cache
docker builder prune -af
```

---

## Script Dependencies

### Required Tools

- `kubectl` - Kubernetes CLI
- `docker` - Container runtime (for image cleanup)
- `grpcurl` - gRPC CLI client (for vmEngine communication)
- `jq` - JSON processor
- `multipass` - VM management (fallback when vmEngine unavailable)

### Check Dependencies

```bash
# Check if required tools are installed
command -v kubectl && echo "✓ kubectl installed" || echo "✗ kubectl missing"
command -v docker && echo "✓ docker installed" || echo "✗ docker missing"
command -v grpcurl && echo "✓ grpcurl installed" || echo "✗ grpcurl missing"
command -v jq && echo "✓ jq installed" || echo "✗ jq missing"
command -v multipass && echo "✓ multipass installed" || echo "✗ multipass missing"
```

---

## Best Practices

1. **Use master-teardown.sh for daily development** - It's the most comprehensive and safe
2. **Always review what will be deleted** - Scripts show what they're deleting
3. **Keep vmEngine running across teardowns** - Use `--keep-vmengine` if doing multiple iterations
4. **Clean Docker images periodically** - Use `--clean-docker` to reclaim disk space
5. **Backup etcd data before --clean-etcd-data** - If you have important node configurations
6. **Test in order**: master-teardown → provision → deploy → test

---

## Quick Commands Cheat Sheet

```bash
# Standard teardown (most common)
./setup/master-teardown.sh

# Full cleanup for fresh start
./setup/master-teardown.sh --clean-docker --clean-etcd-data

# Quick k8s cleanup, keep vmEngine
./setup/master-teardown.sh --keep-vmengine

# Just delete VMs
./setup/cleanup-k3s-cluster.sh

# Nuclear option (confirmation required)
./setup/cleanup-all-vms.sh

# Check what's running
kubectl --kubeconfig k3s-kubeconfig.yaml get pods -A
multipass list
pgrep -f vmengine
docker images | grep greenscale
```
