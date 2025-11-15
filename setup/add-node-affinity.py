#!/usr/bin/env python3
"""
Add node affinity to GreenScale deployment manifest to exclude customer nodes.
This ensures system pods only run on core nodes (k3s-master, k3s-agent1, k3s-agent2).
"""

import yaml
from pathlib import Path

MANIFEST_PATH = Path(__file__).parent.parent / "deploy" / "k8s" / "k8s-greenscale.yaml"

# Node affinity to require core nodes (exclude customer nodes)
NODE_AFFINITY = {
    'nodeAffinity': {
        'requiredDuringSchedulingIgnoredDuringExecution': {
            'nodeSelectorTerms': [{
                'matchExpressions': [{
                    'key': 'greenscale.io/node-type',
                    'operator': 'In',
                    'values': ['core']
                }]
            }]
        }
    }
}

def main():
    print(f"Reading manifest: {MANIFEST_PATH}")

    # Load all documents from the manifest
    with open(MANIFEST_PATH, 'r') as f:
        docs = list(yaml.safe_load_all(f))

    modified_count = 0

    for doc in docs:
        if not doc or doc.get('kind') != 'Deployment':
            continue

        # Get deployment name
        name = doc.get('metadata', {}).get('name', 'unknown')

        # Skip non-GreenScale deployments (if any)
        if not name or name in ['etcd', 'prometheus', 'grafana']:
            continue

        # Navigate to pod template spec
        spec = doc.get('spec', {})
        template = spec.get('template', {})
        pod_spec = template.get('spec', {})

        # Get or create affinity section
        affinity = pod_spec.get('affinity', {})

        # Add node affinity (merge with existing affinity)
        affinity['nodeAffinity'] = NODE_AFFINITY['nodeAffinity']
        pod_spec['affinity'] = affinity

        print(f"  ✓ Added node affinity to: {name}")
        modified_count += 1

    # Write back to file with proper YAML formatting
    print(f"\nWriting updated manifest...")
    with open(MANIFEST_PATH, 'w') as f:
        f.write("# GreenScale Microservices Deployment\n")
        f.write("# All services have node affinity to run only on core nodes (greenscale.io/node-type=core)\n")
        f.write("# This prevents system pods from running on customer VMs\n")
        f.write("---\n")
        yaml.dump_all(docs, f, default_flow_style=False, sort_keys=False)

    print(f"✓ Updated {modified_count} deployments")
    print(f"✓ Manifest saved to: {MANIFEST_PATH}")

if __name__ == '__main__':
    main()
