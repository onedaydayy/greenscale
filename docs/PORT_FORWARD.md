# Port-Forward Cheat Sheet (GreenScale)

This doc shows two ways to access Prometheus and Grafana for the GreenScale k3s (Multipass) cluster.

Option A — From Windows/WSL using kubeconfig
- Prometheus:
```
kubectl --kubeconfig k3s-kubeconfig.yaml -n monitoring \
  port-forward svc/monitoring-kube-prometheus-prometheus 9090:9090
```
- Grafana:
```
kubectl --kubeconfig k3s-kubeconfig.yaml -n monitoring \
  port-forward svc/monitoring-grafana 3000:80
```
- Grafana admin password (default `prom-operator`, confirm via):
```
kubectl --kubeconfig k3s-kubeconfig.yaml -n monitoring get secret monitoring-grafana \
  -o jsonpath="{.data.admin-password}" | base64 -d ; echo
```
- Open dashboards:
  - Prometheus: http://localhost:9090
  - Grafana: http://localhost:3000

Note: If running from WSL and the kubeconfig server points to the VM’s Hyper‑V IP (172.24.x.x), you may need a Windows portproxy or run kubectl from Windows PowerShell. See docs/SETUP.md for details.

Option B — Run port-forward inside the master VM (bind on VM IP)
- Get master VM IP (PowerShell):
```
$MASTER_IP = (multipass.exe info k3s-master | Select-String -Pattern 'IPv4:' | ForEach-Object { ($_ -split '\s+')[1] })
```
- Prometheus (inside VM):
```
multipass.exe exec k3s-master -- \
  sh -lc "nohup kubectl -n monitoring port-forward --address 0.0.0.0 \
  svc/monitoring-kube-prometheus-prometheus 9090:9090 >/tmp/pf-prometheus.log 2>&1 &"
```
- Grafana (inside VM):
```
multipass.exe exec k3s-master -- \
  sh -lc "nohup kubectl -n monitoring port-forward --address 0.0.0.0 \
  svc/monitoring-grafana 3000:80 >/tmp/pf-grafana.log 2>&1 &"
```
- Open dashboards (via VM IP):
  - Prometheus: http://$MASTER_IP:9090
  - Grafana: http://$MASTER_IP:3000
- Grafana admin password:
```
multipass.exe exec k3s-master -- \
  sh -lc "kubectl -n monitoring get secret monitoring-grafana -o jsonpath='{.data.admin-password}' | base64 -d; echo"
```

Troubleshooting
- If port-forward isn’t reachable:
  - Ensure the process is running in the VM: `multipass.exe exec k3s-master -- pgrep -fa port-forward`
  - Check logs: `multipass.exe exec k3s-master -- tail -n 200 /tmp/pf-prometheus.log`
- If using WSL, prefer Option B to avoid NAT reachability issues.
