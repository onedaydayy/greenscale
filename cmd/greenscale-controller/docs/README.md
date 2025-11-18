# GreenScale Controller

**Kubernetes operator that integrates energy-aware pod scheduling into Kubernetes**

## Overview

The GreenScale Controller is a **Kubernetes operator** built with Kopf that watches Pod creation events and schedules them to optimal nodes using the Decision Engine's energy-aware placement algorithm. It replaces the default Kubernetes scheduler for pods that explicitly request `schedulerName: greenscale-scheduler`.

## Features

- **Event-Driven Scheduling**: Watches Pod creation events in real-time
- **Energy-Aware Placement**: Queries Decision Engine for optimal node selection
- **Kubernetes Integration**: Uses native Kubernetes binding API
- **Consolidation Coordination**: Notifies Consolidation Engine of placements
- **System Namespace Protection**: Skips scheduling for critical system pods
- **Prometheus Metrics**: Exposes scheduling statistics and health metrics

## Architecture

```
Pod Creation → GreenScale Controller → Decision Engine → Node Binding
                      │
                      └──▶ Consolidation Engine (notification)
```

## How It Works

1. **Pod Created**: User creates pod with `schedulerName: greenscale-scheduler`
2. **Controller Detects**: Kopf watches for Pod creation events
3. **Decision Query**: Controller calls Decision Engine with pod resource requests
4. **Optimal Node**: Decision Engine returns best node based on energy/carbon/thermal
5. **Binding**: Controller binds pod to selected node via Kubernetes API
6. **Notification**: Controller notifies Consolidation Engine to prevent immediate evacuation

## Configuration

| Variable | Default | Description |
|----------|---------|-------------|
| `DECISION_ENGINE_ADDR` | `decision-engine.greenscale.svc.cluster.local:50051` | Decision Engine gRPC address |
| `CONSOLIDATION_ENGINE_ADDR` | `consolidation-engine.greenscale.svc.cluster.local:50052` | Consolidation Engine gRPC address |
| `POWER_MANAGEMENT_URL` | `http://power-management-service.greenscale.svc.cluster.local:8000` | Power Management Service URL |
| `METRICS_PORT` | `9000` | Prometheus metrics port |

## Deployment

### Kubernetes

```bash
kubectl apply -f deploy/k8s/k8s-greenscale.yaml
```

### RBAC Requirements

The controller needs permissions to:
- Watch Pods (`get`, `list`, `watch`)
- Create Pod bindings (`create`)
- Update Pod status (`update`)

## Usage

### Deploy Pod with GreenScale Scheduler

```yaml
apiVersion: v1
kind: Pod
metadata:
  name: my-app
spec:
  schedulerName: greenscale-scheduler  # Use GreenScale instead of default scheduler
  containers:
  - name: nginx
    image: nginx
    resources:
      requests:
        cpu: "500m"
        memory: "512Mi"
```

### Check Scheduling

```bash
# Watch pod events
kubectl get events --watch | grep my-app

# Check pod placement
kubectl get pod my-app -o wide

# View controller logs
kubectl -n greenscale logs -l app=greenscale-controller
```

## Prometheus Metrics

- `controller_consolidation_notifications_total` - Notifications sent to Consolidation Engine
- `controller_consolidation_integration_health` - Integration health status

## Troubleshooting

**Pod stays in Pending state**:
- Check Decision Engine is running and reachable
- Verify sufficient cluster capacity
- Check controller logs for errors

**Pods scheduled by default scheduler**:
- Ensure `schedulerName: greenscale-scheduler` is set in Pod spec
- Check controller is running

## Related Documentation

- **Technical Reference**: `SERVICE_DOCUMENTATION.md`
- **Decision Engine**: `pkg/decision_engine/README.md`
- **Consolidation Engine**: `pkg/consolidation_engine/README.md`
- **Kopf Documentation**: https://kopf.readthedocs.io/
