# Multipass on Windows — Detailed Setup Guide

This doc walks you from a clean Windows 10/11 machine to a working Multipass environment, plus a **k3s** (lightweight Kubernetes) cluster on Multipass VMs. All commands use **PowerShell** (run as Administrator).

---

## 1) Prerequisites

- **Windows 10/11** (Pro/Enterprise recommended; Home works too)
- **Hardware virtualization** enabled in BIOS/UEFI (Intel VT-x / AMD-V)
- **One hypervisor**:
  - **Hyper-V** (preferred) — Windows Pro/Enterprise
  - or **WHPX** (Windows Hypervisor Platform) — Windows Home
- Internet access (downloads ISO & packages)
- Suggested free resources for a 3-VM k3s lab:
  - **CPU**: 7 vCPUs total (2 + 1 + 4)
  - **RAM**: ~7 GB total (2 + 1 + 4)
  - **Disk**: ~60 GB total (20 + 20 + 20)

---

## 2) Enable Windows Virtualization Features

Run PowerShell **as Administrator**:

```powershell
Enable-WindowsOptionalFeature -Online -FeatureName Microsoft-Hyper-V -All -NoRestart
Enable-WindowsOptionalFeature -Online -FeatureName HypervisorPlatform -All -NoRestart
Restart-Computer
```

After reboot, verify:

```powershell
Get-WindowsOptionalFeature -Online -FeatureName Microsoft-Hyper-V,HypervisorPlatform
```

---

## 3) Install Multipass

Download & install Multipass for Windows (official installer).  
After install, verify:

```powershell
multipass version
```

---

## 4) First Run & Basic Commands

```powershell
multipass launch 22.04 -n test
multipass list
multipass shell test
multipass stop test
multipass delete test
multipass purge
```

---

## 5) Create a 3-Node k3s Cluster

### Launch VMs

```powershell
multipass launch 22.04 -n k3s-master -c 2 -m 2G -d 20G
multipass launch 22.04 -n k3s-agent1 -c 1 -m 1G -d 20G
multipass launch 22.04 -n k3s-agent2 -c 4 -m 4G -d 20G
```

### Install k3s

```powershell
multipass exec k3s-master -- sudo sh -c "curl -sfL https://get.k3s.io | INSTALL_K3S_EXEC='server --write-kubeconfig-mode=644' sh -"
$TOKEN = multipass exec k3s-master -- sudo cat /var/lib/rancher/k3s/server/node-token
$MASTER_IP = (multipass info k3s-master | Select-String -Pattern 'IPv4:' | ForEach-Object { ($_ -split '\s+')[1] })
multipass exec k3s-agent1 -- sh -lc "curl -sfL https://get.k3s.io | K3S_URL=https://$MASTER_IP:6443 K3S_TOKEN=$TOKEN sh -"
multipass exec k3s-agent2 -- sh -lc "curl -sfL https://get.k3s.io | K3S_URL=https://$MASTER_IP:6443 K3S_TOKEN=$TOKEN sh -"
```

### Retrieve kubeconfig

```powershell
multipass exec k3s-master -- sudo cat /etc/rancher/k3s/k3s.yaml > k3s-kubeconfig.yaml
(Get-Content k3s-kubeconfig.yaml).Replace('127.0.0.1', $MASTER_IP) | Set-Content k3s-kubeconfig.yaml
$env:KUBECONFIG = (Resolve-Path .\k3s-kubeconfig.yaml)
kubectl get nodes -o wide
```

---

## 6) Transfer Files or Images

```powershell
multipass transfer .\local.txt k3s-master:/home/ubuntu/local.txt
multipass exec k3s-master -- sudo ctr -n k8s.io images import /home/ubuntu/image.tar
```

---

## 7) Networking

```powershell
kubectl --kubeconfig .\k3s-kubeconfig.yaml -n greenscale port-forward svc/power-management-service 8080:8000
Invoke-WebRequest -Uri "http://localhost:8080/health"
```

---

## 8) Cleanup

```powershell
multipass delete --all
multipass purge
```
