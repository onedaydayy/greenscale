# GreenScale Controller - Technical Documentation

## Service Overview

**Service Name**: GreenScale Controller
**Type**: Kubernetes Operator
**Language**: Python 3.11+
**Framework**: Kopf (Kubernetes Operator Pythonic Framework)
**Metrics Port**: 9000 (Prometheus)
**Namespace**: `greenscale`

### Purpose

The GreenScale Controller is a **Kubernetes operator** that implements custom pod scheduling logic by intercepting Pod creation events and delegating placement decisions to the Decision Engine, enabling energy-aware, carbon-aware, and thermal-aware workload scheduling.

### Core Responsibilities

1. **Pod Event Watching**: Monitor Kubernetes for Pod creation events
2. **Scheduler Filtering**: Only handle pods with `schedulerName: greenscale-scheduler`
3. **Decision Engine Integration**: Query Decision Engine for optimal node placement
4. **Pod Binding**: Bind pods to selected nodes using Kubernetes API
5. **Consolidation Coordination**: Notify Consolidation Engine of placements to prevent conflicts
6. **System Protection**: Skip scheduling for critical system namespaces
7. **Metrics Export**: Expose Prometheus metrics for monitoring

---

## System Architecture

```
┌─────────────────────────────────────────────────────────────────────────┐
│                      GreenScale Controller                              │
│                         (Kopf Operator)                                 │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                         │
│  ┌──────────────────────┐        ┌─────────────────────────────┐      │
│  │  Kopf Framework      │        │  Event Handlers             │      │
│  │  (watches Pods)      │ ────▶  │  @kopf.on.create('pods')    │      │
│  │                      │        │  pod_created()              │      │
│  └──────────────────────┘        └────────────┬────────────────┘      │
│          ▲                                    │                         │
│          │ Watch API                          │ Decision Query          │
│          │                                    ▼                         │
│  ┌───────┴──────────────┐        ┌─────────────────────────────┐      │
│  │  Kubernetes API      │        │  Decision Engine Client     │      │
│  │  Server              │        │  (gRPC)                     │      │
│  │  ▪ Pod events        │        │  GetOptimalNode()           │      │
│  │  ▪ Binding API       │        └────────────┬────────────────┘      │
│  └──────────────────────┘                     │                         │
│          ▲                                    │ Response: node_name     │
│          │ Bind pod                           ▼                         │
│          │                          ┌─────────────────────────────┐    │
│          └──────────────────────────│  Pod Binding                │    │
│                                     │  POST /api/v1/namespaces/   │    │
│                                     │  {ns}/pods/{name}/binding   │    │
│                                     └─────────────────────────────┘    │
│                                                                         │
│  ┌──────────────────────────────────────────────────────────────┐     │
│  │  Consolidation Integration (Optional)                         │     │
│  │  NotifyPlacement() → Consolidation Engine                     │     │
│  │  Prevents immediate evacuation of newly-used nodes            │     │
│  └──────────────────────────────────────────────────────────────┘     │
└─────────────────────────────────────────────────────────────────────────┘
```

### Communication Patterns

| Direction | Protocol | Endpoint | Purpose |
|-----------|----------|----------|---------|
| **Watch** | Kubernetes API | In-cluster | Watch Pod creation events |
| **Outbound** | gRPC | `decision-engine.greenscale.svc:50051` | Query optimal node placement |
| **Outbound** | gRPC | `consolidation-engine.greenscale.svc:50052` | Send placement notifications |
| **Outbound** | Kubernetes API | In-cluster | Bind pods to nodes |
| **Inbound** | HTTP | `:9000/metrics` | Prometheus metrics scrape |

---

## Data Flow

### Complete Pod Scheduling Flow

```
┌─────────────────────────────────────────────────────────────────────────┐
│ 1. User Creates Pod                                                     │
│    kubectl apply -f pod.yaml                                            │
│    spec:                                                                │
│      schedulerName: greenscale-scheduler  # IMPORTANT: Opt-in to GS     │
│      containers:                                                        │
│      - name: nginx                                                      │
│        resources:                                                       │
│          requests: {cpu: "500m", memory: "512Mi"}                       │
└─────────────────────────────────────────────────────────────────────────┘
           │
           │ Kubernetes API creates Pod object (status: Pending, nodeName: null)
           ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 2. Kopf Detects Pod Creation Event                                      │
│    @kopf.on.create('', 'v1', 'pods')                                    │
│    def pod_created(spec, name, namespace, ...):                         │
└─────────────────────────────────────────────────────────────────────────┘
           │
           │ Filter checks
           ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 3. Filtering Logic                                                      │
│    IF schedulerName != "greenscale-scheduler":                          │
│      SKIP (let default scheduler handle it)                             │
│    IF nodeName is already set:                                          │
│      SKIP (already scheduled)                                           │
│    IF namespace in SKIP_NAMESPACES:                                     │
│      SKIP (system namespace: kube-system, monitoring, etc.)             │
│    IF pod has nodeSelector or nodeAffinity:                             │
│      SKIP (user has specific placement requirements)                    │
│    ELSE:                                                                │
│      PROCEED with GreenScale scheduling                                 │
└─────────────────────────────────────────────────────────────────────────┘
           │
           │ Extract resource requests
           ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 4. Extract Resource Requirements                                        │
│    resource_requests = {}                                               │
│    containers = spec.get('containers', [])                              │
│    if containers:                                                       │
│      resources = containers[0].get('resources', {}).get('requests', {}) │
│      resource_requests = {k: str(v) for k, v in resources.items()}      │
│                                                                          │
│    # Default if not specified                                           │
│    if not resource_requests:                                            │
│      resource_requests = {'cpu': '100m', 'memory': '128Mi'}             │
└─────────────────────────────────────────────────────────────────────────┘
           │
           │ resource_requests (e.g., {"cpu": "500m", "memory": "512Mi"})
           ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 5. Query Decision Engine                                                │
│    stub = DecisionEngineStub(channel)                                   │
│    request = PodPlacementRequest(                                       │
│      namespace = "default",                                             │
│      pod_name = "nginx-pod",                                            │
│      resource_requests = {"cpu": "500m", "memory": "512Mi"}             │
│    )                                                                    │
│    response = stub.GetOptimalNode(request, timeout=10)                  │
│                                                                          │
│    # Response:                                                          │
│    # node_name: "k3s-agent1"                                            │
│    # reason: "cost-optimal (3 candidates), state=running, ..."          │
└─────────────────────────────────────────────────────────────────────────┘
           │
           │ node_name (e.g., "k3s-agent1")
           ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 6. Bind Pod to Node                                                     │
│    binding = client.V1Binding(                                          │
│      metadata = V1ObjectMeta(name=pod_name),                            │
│      target = V1ObjectReference(                                        │
│        kind = "Node",                                                   │
│        name = node_name  # "k3s-agent1"                                 │
│      )                                                                  │
│    )                                                                    │
│                                                                          │
│    k8s_api.create_namespaced_binding(                                   │
│      namespace = namespace,                                             │
│      body = binding                                                     │
│    )                                                                    │
│                                                                          │
│    # Kubernetes updates Pod: spec.nodeName = "k3s-agent1"               │
│    # Pod status changes: Pending → ContainerCreating → Running          │
└─────────────────────────────────────────────────────────────────────────┘
           │
           │ Binding success
           ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 7. Notify Consolidation Engine (Optional)                               │
│    IF consolidation proto available:                                    │
│      stub = ConsolidationEngineStub(channel)                            │
│      notification = PlacementNotification(                              │
│        node_name = "k3s-agent1",                                        │
│        pod_name = "nginx-pod",                                          │
│        namespace = "default"                                            │
│      )                                                                  │
│      stub.NotifyPlacement(notification)                                 │
│                                                                          │
│    # Consolidation Engine marks node as "recently used"                 │
│    # Prevents immediate evacuation (PLACEMENT_COOLDOWN_SECONDS)         │
└─────────────────────────────────────────────────────────────────────────┘
           │
           │ Complete
           ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 8. Pod Running on Optimal Node                                          │
│    kubectl get pod nginx-pod -o wide                                    │
│    # NAME       READY   STATUS    NODE         ...                      │
│    # nginx-pod  1/1     Running   k3s-agent1   ...                      │
└─────────────────────────────────────────────────────────────────────────┘
```

### Timing Characteristics

- **Event Detection**: ~100-500ms (Kubernetes watch latency)
- **Decision Query**: 100-300ms (Decision Engine processing)
- **Binding Operation**: ~50-100ms (Kubernetes API call)
- **Total Scheduling Time**: **250-900ms** (comparable to default scheduler)

---

## Configuration

### Environment Variables

| Variable | Type | Default | Required | Description |
|----------|------|---------|----------|-------------|
| `DECISION_ENGINE_ADDR` | string | `decision-engine.greenscale.svc.cluster.local:50051` | Yes | Decision Engine gRPC address |
| `CONSOLIDATION_ENGINE_ADDR` | string | `consolidation-engine.greenscale.svc.cluster.local:50052` | No | Consolidation Engine gRPC address |
| `POWER_MANAGEMENT_URL` | string | `http://power-management-service.greenscale.svc.cluster.local:8000` | No | Power Management Service URL |
| `METRICS_PORT` | int | `9000` | No | Prometheus metrics HTTP port |

### Skip Namespaces (Hardcoded)

The controller automatically skips these namespaces:
```python
SKIP_NAMESPACES = {
    'kube-system',      # Kubernetes system components
    'kube-public',      # Public cluster info
    'kube-node-lease',  # Node heartbeats
    'greenscale',       # GreenScale services
    'monitoring',       # Prometheus/Grafana
    'datastore'         # etcd
}
```

**Rationale**: System pods must be scheduled by default scheduler to ensure cluster stability.

---

## Kubernetes RBAC

### Required Permissions

```yaml
apiVersion: rbac.authorization.k8s.io/v1
kind: ClusterRole
metadata:
  name: greenscale-controller-role
rules:
- apiGroups: [""]
  resources: ["pods"]
  verbs: ["get", "list", "watch"]
- apiGroups: [""]
  resources: ["pods/binding"]
  verbs: ["create"]
- apiGroups: [""]
  resources: ["pods/status"]
  verbs: ["update"]
- apiGroups: [""]
  resources: ["events"]
  verbs: ["create", "patch"]
- apiGroups: [""]
  resources: ["nodes"]
  verbs: ["get", "list"]
```

### ServiceAccount

```yaml
apiVersion: v1
kind: ServiceAccount
metadata:
  name: greenscale-controller
  namespace: greenscale
---
apiVersion: rbac.authorization.k8s.io/v1
kind: ClusterRoleBinding
metadata:
  name: greenscale-controller-binding
subjects:
- kind: ServiceAccount
  name: greenscale-controller
  namespace: greenscale
roleRef:
  kind: ClusterRole
  name: greenscale-controller-role
  apiGroup: rbac.authorization.k8s.io
```

---

## Deployment

### Kubernetes Deployment

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: greenscale-controller
  namespace: greenscale
spec:
  replicas: 1  # IMPORTANT: Must be 1 (no HA support in current version)
  selector:
    matchLabels:
      app: greenscale-controller
  template:
    metadata:
      labels:
        app: greenscale-controller
    spec:
      serviceAccountName: greenscale-controller
      containers:
      - name: controller
        image: greenscale/controller:dev
        env:
        - name: DECISION_ENGINE_ADDR
          value: "decision-engine.greenscale.svc.cluster.local:50051"
        - name: CONSOLIDATION_ENGINE_ADDR
          value: "consolidation-engine.greenscale.svc.cluster.local:50052"
        - name: METRICS_PORT
          value: "9000"
        ports:
        - containerPort: 9000
          name: metrics
        resources:
          requests:
            memory: "128Mi"
            cpu: "100m"
          limits:
            memory: "512Mi"
            cpu: "500m"
```

---

## Prometheus Metrics

### Exposed Metrics

Available at `:9000/metrics`:

```prometheus
# Placement notifications sent to Consolidation Engine
controller_consolidation_notifications_total{status="success"} 42
controller_consolidation_notifications_total{status="failed"} 2

# Consolidation integration health (1=healthy, 0=unhealthy)
controller_consolidation_integration_health 1
```

---

## Testing

### Test GreenScale Scheduler

**1. Create test pod**:
```yaml
apiVersion: v1
kind: Pod
metadata:
  name: test-greenscale
spec:
  schedulerName: greenscale-scheduler  # Use GreenScale
  containers:
  - name: nginx
    image: nginx
    resources:
      requests:
        cpu: "500m"
        memory: "512Mi"
```

**2. Apply and watch**:
```bash
kubectl apply -f test-pod.yaml

# Watch events
kubectl get events --watch | grep test-greenscale

# Expected output:
# ... Successfully assigned default/test-greenscale to k3s-agent1
```

**3. Verify placement**:
```bash
kubectl get pod test-greenscale -o wide

# NAME              READY   STATUS    NODE        ...
# test-greenscale   1/1     Running   k3s-agent1  ...
```

**4. Check controller logs**:
```bash
kubectl -n greenscale logs -l app=greenscale-controller

# Expected:
# Pod created: default/test-greenscale
# Resource requests: {'cpu': '500m', 'memory': '512Mi'}
# Decision Engine selected node: k3s-agent1
# Successfully bound pod to node k3s-agent1
```

---

## Troubleshooting

### Pod Stays in Pending State

**Diagnosis**:
```bash
# Check pod events
kubectl describe pod <pod-name>

# Check controller logs
kubectl -n greenscale logs -l app=greenscale-controller

# Check Decision Engine
kubectl -n greenscale get pods -l app=decision-engine
```

**Common Causes**:
1. **Decision Engine unavailable**: Controller can't query for node selection
2. **Insufficient capacity**: No nodes have enough resources
3. **Binding failed**: Kubernetes API error

**Solution**:
- Ensure Decision Engine is running and healthy
- Verify cluster has capacity for pod requests
- Check controller RBAC permissions

---

### Pod Scheduled by Default Scheduler

**Diagnosis**:
```bash
kubectl get pod <pod-name> -o yaml | grep schedulerName
```

**Common Causes**:
1. Missing `schedulerName: greenscale-scheduler` in Pod spec
2. Controller not running
3. Pod in skip namespace

**Solution**:
- Add `schedulerName: greenscale-scheduler` to Pod spec
- Verify controller is running: `kubectl -n greenscale get pods -l app=greenscale-controller`
- Check namespace is not in SKIP_NAMESPACES

---

### Consolidation Notifications Failing

**Diagnosis**:
```bash
# Check metrics
curl http://localhost:9000/metrics | grep controller_consolidation_notifications

# Check Consolidation Engine
kubectl -n greenscale get pods -l app=consolidation-engine
```

**Impact**: Non-critical - scheduling still works, but consolidation may be less efficient

**Solution**:
- Ensure Consolidation Engine is running
- Verify gRPC connectivity
- Check consolidation proto is compiled in controller image

---

## Kopf Framework Details

### Operator Lifecycle

**Startup**:
```python
@kopf.on.startup()
def configure(settings: kopf.OperatorSettings, **_):
    # Initialize gRPC clients
    # Start Prometheus metrics server
    # Configure logging
```

**Pod Creation**:
```python
@kopf.on.create('', 'v1', 'pods')
def pod_created(spec, name, namespace, logger, **kwargs):
    # Handle pod scheduling
```

### Event Handling

- **Watch Mode**: Kopf uses Kubernetes watch API (efficient, real-time)
- **Retry Logic**: Kopf automatically retries on transient failures
- **Idempotency**: Handler is idempotent (safe to run multiple times)

---

## Comparison: Default Scheduler vs. GreenScale

| Feature | Default Scheduler | GreenScale Scheduler |
|---------|------------------|----------------------|
| **Decision Criteria** | Resource availability, node affinity | Energy, carbon, thermal, resource availability |
| **Latency** | ~100ms | ~300ms |
| **Opt-in** | Default | Must set `schedulerName: greenscale-scheduler` |
| **Consolidation Aware** | No | Yes (notifies Consolidation Engine) |
| **Sustainability Signals** | No | Yes (carbon intensity, HVAC thermal) |

---

## Related Documentation

- **Main README**: `cmd/greenscale-controller/README.md`
- **Decision Engine**: `pkg/decision_engine/README.md`
- **Consolidation Engine**: `pkg/consolidation_engine/README.md`
- **Kopf Documentation**: https://kopf.readthedocs.io/
- **Kubernetes Scheduling**: https://kubernetes.io/docs/concepts/scheduling-eviction/
