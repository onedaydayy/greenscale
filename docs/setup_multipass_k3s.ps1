# setup_multipass_k3s.ps1
# Creates a 3-node k3s cluster using Multipass and retrieves kubeconfig automatically

Write-Host "Starting Multipass k3s setup..." -ForegroundColor Cyan

# Launch VMs
multipass launch 22.04 -n k3s-master -c 2 -m 2G -d 20G
multipass launch 22.04 -n k3s-agent1 -c 1 -m 1G -d 20G
multipass launch 22.04 -n k3s-agent2 -c 4 -m 4G -d 20G

# Install k3s master
Write-Host "Installing k3s master..."
multipass exec k3s-master -- sudo sh -c "curl -sfL https://get.k3s.io | INSTALL_K3S_EXEC='server --write-kubeconfig-mode=644' sh -"

# Retrieve join token & master IP
$TOKEN = multipass exec k3s-master -- sudo cat /var/lib/rancher/k3s/server/node-token
$MASTER_IP = (multipass info k3s-master | Select-String -Pattern 'IPv4:' | ForEach-Object { ($_ -split '\s+')[1] })
Write-Host "Master IP: $MASTER_IP"

# Install agents
Write-Host "Installing k3s agents..."
multipass exec k3s-agent1 -- sh -lc "curl -sfL https://get.k3s.io | K3S_URL=https://$MASTER_IP:6443 K3S_TOKEN=$TOKEN sh -"
multipass exec k3s-agent2 -- sh -lc "curl -sfL https://get.k3s.io | K3S_URL=https://$MASTER_IP:6443 K3S_TOKEN=$TOKEN sh -"

# Export kubeconfig
Write-Host "Exporting kubeconfig..."
multipass exec k3s-master -- sudo cat /etc/rancher/k3s/k3s.yaml > k3s-kubeconfig.yaml
(Get-Content k3s-kubeconfig.yaml).Replace('127.0.0.1', $MASTER_IP) | Set-Content k3s-kubeconfig.yaml
$env:KUBECONFIG = (Resolve-Path .\k3s-kubeconfig.yaml)

Write-Host "Cluster nodes:"
kubectl get nodes -o wide

Write-Host "Multipass k3s setup completed successfully!" -ForegroundColor Green
