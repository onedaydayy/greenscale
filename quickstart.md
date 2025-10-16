# GreenScale Quickstart Verification

Use this checklist after provisioning the Multipass + k3s environment (see `docs/SETUP.md`).

## 1. Confirm cluster health
```
kubectl --kubeconfig k3s-kubeconfig.yaml get nodes -o wide
kubectl --kubeconfig k3s-kubeconfig.yaml get pods -n greenscale -o wide
kubectl --kubeconfig k3s-kubeconfig.yaml get pods -n monitoring -o wide
kubectl --kubeconfig k3s-kubeconfig.yaml get pods -n datastore -o wide
```
Expect all pods to be `Running` (etcd, Prometheus, Grafana, GreenScale services, controller).

## 2. Exercise the Power Management Service
```
kubectl --kubeconfig k3s-kubeconfig.yaml -n greenscale port-forward \
  svc/power-management-service 8080:8000 &
sleep 2
curl -X POST http://localhost:8080/nodes/demo-node/power-on
curl -X POST http://localhost:8080/nodes/demo-node/power-off
kill %1
```
This increments the `pms_actions_total` counter scraped by Prometheus.

## 3. Access dashboards
- Prometheus UI (via existing VM port-forward): `http://172.24.3.74:9090`
- Grafana UI: `http://172.24.3.74:3000`
  - Login with `admin` / `prom-operator`
  - Optional: verify via Kubernetes port-forward commands in `docs/SETUP.md` or `docs/PORT_FORWARD.md`.

## 4. Run quick Prometheus queries
In Prometheus (Graph tab) or Grafana Explore:
- `up{job=~"serviceMonitor/.*/greenscale-.*"}` → GreenScale scrape targets should be `1`.
- `sum by (job) (rate(scrape_samples_scraped{job=~"serviceMonitor/.*/greenscale-.*"}[2m]))` → shows ingestion rate per GreenScale job.
- `pms_actions_total` or `increase(pms_actions_total[5m])` → confirms Step 2 events were captured.
- `decision_engine_cluster_cpu_utilization_ratio` and `decision_engine_cluster_memory_utilization_ratio` → baseline sustainability metrics.

## 5. Optional gRPC exercise
If you want to see the decision/consolidation counters change, deploy a temporary client pod (requires `grpcurl` or custom script) and invoke the gRPC endpoints. After each call, check:
- `increase(decision_engine_rpc_requests_total[5m])`
- `increase(consolidation_engine_rpc_requests_total[5m])`

## 6. Shut down port-forwards (optional)
If you started temporary port-forwards from your machine, stop them when done:
```
# list & kill processes as needed
pkill -f "port-forward.*greenscale"
```

You now have a verified GreenScale environment with metrics flowing into Prometheus and Grafana.
