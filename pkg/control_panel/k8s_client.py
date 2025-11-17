"""Kubernetes client wrapper for Control Panel."""
import logging
import time
from typing import List, Dict, Optional
from kubernetes import client
from kubernetes.client.rest import ApiException

logger = logging.getLogger(__name__)


class KubernetesClient:
    """Kubernetes API client wrapper."""

    def __init__(self, greenscale_namespace: str = "greenscale"):
        """Initialize Kubernetes client.

        Args:
            greenscale_namespace: Namespace where GreenScale services run
        """
        self.core_v1 = client.CoreV1Api()
        self.batch_v1 = client.BatchV1Api()
        self.apps_v1 = client.AppsV1Api()
        self.greenscale_namespace = greenscale_namespace

    def list_nodes(self) -> List[str]:
        """List all cluster nodes.

        Returns:
            List of node names
        """
        try:
            nodes = self.core_v1.list_node()
            return [node.metadata.name for node in nodes.items]
        except Exception as e:
            logger.error(f"[K8sClient] Failed to list nodes: {e}")
            return []

    def get_node_status(self) -> List[Dict]:
        """Get detailed status for all nodes.

        Returns:
            List of node status dictionaries
        """
        try:
            nodes = self.core_v1.list_node()
            node_statuses = []

            for node in nodes.items:
                # Extract node info
                name = node.metadata.name
                allocatable = node.status.allocatable
                capacity = node.status.capacity

                # Get CPU/memory
                cpu_cores = int(allocatable.get("cpu", "0"))
                memory_bytes = self._parse_memory(allocatable.get("memory", "0"))
                memory_gb = round(memory_bytes / (1024**3), 2)

                # Get node conditions (Ready status)
                status = "Unknown"
                for condition in node.status.conditions or []:
                    if condition.type == "Ready":
                        status = "Ready" if condition.status == "True" else "NotReady"
                        break

                # Get zone label if exists
                zone = node.metadata.labels.get("greenscale.io/zone", None)

                # Check for taints (especially consolidation cooldown taint)
                is_tainted = False
                taint_info = []
                if node.spec.taints:
                    for taint in node.spec.taints:
                        # Only consider NoSchedule/NoExecute taints (not PreferNoSchedule)
                        if taint.effect in ["NoSchedule", "NoExecute"]:
                            is_tainted = True
                            taint_info.append(f"{taint.key}={taint.effect}")

                # Get pod count and resource usage
                pod_count, cpu_used, memory_used_gb = self._get_node_usage(name)

                node_statuses.append(
                    {
                        "node_name": name,
                        "cpu_cores": cpu_cores,
                        "cpu_used": cpu_used,
                        "memory_total_gb": memory_gb,
                        "memory_used_gb": memory_used_gb,
                        "pod_count": pod_count,
                        "status": status,
                        "zone": zone,
                        "is_tainted": is_tainted,
                        "taint_info": taint_info,
                    }
                )

            return node_statuses

        except Exception as e:
            logger.error(f"[K8sClient] Failed to get node status: {e}")
            return []

    def _get_node_usage(self, node_name: str) -> tuple:
        """Get resource usage for a node.

        Args:
            node_name: Node name

        Returns:
            Tuple of (pod_count, cpu_used_cores, memory_used_gb)
        """
        try:
            # List all pods on this node
            pods = self.core_v1.list_pod_for_all_namespaces(
                field_selector=f"spec.nodeName={node_name}"
            )

            pod_count = len(pods.items)
            cpu_used = 0.0
            memory_used = 0.0

            for pod in pods.items:
                if pod.spec.containers:
                    for container in pod.spec.containers:
                        if container.resources and container.resources.requests:
                            # Parse CPU request (e.g., "100m" or "1")
                            cpu_req = container.resources.requests.get("cpu", "0")
                            cpu_used += self._parse_cpu(cpu_req)

                            # Parse memory request (e.g., "256Mi" or "1Gi")
                            mem_req = container.resources.requests.get("memory", "0")
                            memory_used += self._parse_memory(mem_req)

            memory_used_gb = round(memory_used / (1024**3), 2)

            return pod_count, round(cpu_used, 2), memory_used_gb

        except Exception as e:
            logger.error(f"[K8sClient] Failed to get usage for node {node_name}: {e}")
            return 0, 0.0, 0.0

    def read_pod_logs(
        self, pod_name: str, namespace: str = None, tail_lines: int = 1000
    ) -> str:
        """Read logs from a pod.

        Args:
            pod_name: Pod name (can include prefix for label selector)
            namespace: Namespace (default: greenscale_namespace)
            tail_lines: Number of recent lines to fetch

        Returns:
            Pod logs as string
        """
        if namespace is None:
            namespace = self.greenscale_namespace

        try:
            # If pod_name is a deployment/label selector, get all matching pods
            if "/" in pod_name or "=" in pod_name:
                # It's a label selector
                pods = self.core_v1.list_namespaced_pod(
                    namespace=namespace, label_selector=pod_name
                )
                if not pods.items:
                    logger.warning(f"[K8sClient] No pods found for selector: {pod_name}")
                    return ""

                # Try to read logs from all pods, skip ones on unreachable nodes
                all_logs = []
                for pod in pods.items:
                    # Skip pods that are not running
                    if pod.status.phase not in ["Running", "Succeeded"]:
                        logger.debug(f"[K8sClient] Skipping pod {pod.metadata.name} in phase {pod.status.phase}")
                        continue

                    try:
                        logs = self.core_v1.read_namespaced_pod_log(
                            name=pod.metadata.name, namespace=namespace, tail_lines=tail_lines
                        )
                        if logs:
                            all_logs.append(logs)
                    except ApiException as api_err:
                        # Skip pods on unreachable nodes (502 Bad Gateway)
                        if api_err.status == 502:
                            logger.debug(f"[K8sClient] Skipping pod {pod.metadata.name} on unreachable node (502)")
                        else:
                            logger.warning(f"[K8sClient] Failed to read logs from pod {pod.metadata.name}: {api_err}")
                    except Exception as pod_err:
                        logger.warning(f"[K8sClient] Error reading logs from pod {pod.metadata.name}: {pod_err}")

                return "\n".join(all_logs) if all_logs else ""
            else:
                # Direct pod name - try to read logs
                logs = self.core_v1.read_namespaced_pod_log(
                    name=pod_name, namespace=namespace, tail_lines=tail_lines
                )
                return logs

        except Exception as e:
            logger.error(f"[K8sClient] Failed to read logs for {pod_name}: {e}")
            return ""

    @staticmethod
    def _parse_cpu(cpu_str: str) -> float:
        """Parse CPU quantity (e.g., '100m' or '1').

        Args:
            cpu_str: CPU quantity string

        Returns:
            CPU in cores (float)
        """
        if not cpu_str or cpu_str == "0":
            return 0.0

        if cpu_str.endswith("m"):
            # Millicores
            return float(cpu_str[:-1]) / 1000.0
        else:
            # Cores
            return float(cpu_str)

    @staticmethod
    def _parse_memory(mem_str: str) -> float:
        """Parse memory quantity (e.g., '256Mi' or '1Gi').

        Args:
            mem_str: Memory quantity string

        Returns:
            Memory in bytes (float)
        """
        if not mem_str or mem_str == "0":
            return 0.0

        # Remove 'i' suffix if present (Ki, Mi, Gi)
        mem_str = mem_str.rstrip("i")

        units = {
            "K": 1024,
            "M": 1024**2,
            "G": 1024**3,
            "T": 1024**4,
            "k": 1000,
            "m": 1000**2,
            "g": 1000**3,
            "t": 1000**4,
        }

        for suffix, multiplier in units.items():
            if mem_str.endswith(suffix):
                return float(mem_str[:-1]) * multiplier

        # No unit, assume bytes
        return float(mem_str)

    def list_all_pods(self) -> List[Dict]:
        """List all pods in the cluster with node mapping.

        Returns:
            List of pod info dictionaries
        """
        try:
            pods = self.core_v1.list_pod_for_all_namespaces()
            pod_list = []

            for pod in pods.items:
                pod_list.append({
                    "pod_name": pod.metadata.name,
                    "namespace": pod.metadata.namespace,
                    "node_name": pod.spec.node_name,
                    "status": pod.status.phase,
                    "labels": pod.metadata.labels or {},
                })

            return pod_list

        except Exception as e:
            logger.error(f"[K8sClient] Failed to list pods: {e}")
            return []

    def list_customer_workloads(self) -> List[Dict]:
        """List customer workload pods from deployments.

        Returns:
            List of customer pod dictionaries with managed status
        """
        try:
            pods = self.core_v1.list_namespaced_pod(
                namespace="default",
                label_selector="app=customer-demo",
            )

            workloads = []
            for pod in pods.items:
                # Extract resource requests from first container
                cpu_request = "N/A"
                memory_request = "N/A"
                if pod.spec.containers:
                    container = pod.spec.containers[0]
                    if container.resources and container.resources.requests:
                        cpu_request = container.resources.requests.get("cpu", "N/A")
                        memory_request = container.resources.requests.get("memory", "N/A")

                # Check if pod has owner reference (managed by controller)
                managed = "No"
                owner_name = None
                if pod.metadata.owner_references:
                    for ref in pod.metadata.owner_references:
                        if ref.kind == "ReplicaSet":
                            managed = "Yes (Deployment)"
                            # Extract deployment name from replicaset name (removes random suffix)
                            owner_name = "-".join(ref.name.split("-")[:-1])
                            break

                workloads.append({
                    "pod_name": pod.metadata.name,
                    "namespace": pod.metadata.namespace,
                    "node_name": pod.spec.node_name,
                    "status": pod.status.phase,
                    "labels": pod.metadata.labels or {},
                    "cpu_request": cpu_request,
                    "memory_request": memory_request,
                    "managed": managed,  # NEW: Shows if managed by controller
                    "deployment_name": owner_name,  # NEW: Parent deployment name
                })

            return workloads

        except Exception as e:
            logger.error(f"[K8sClient] Failed to list customer workloads: {e}")
            return []

    def deploy_customer_workload(
        self,
        workload_name: Optional[str] = None,
        target_node: Optional[str] = None,
        cpu_request: str = "100m",
        memory_request: str = "128Mi",
    ) -> Dict:
        """Deploy a customer workload as a managed Deployment.

        Creates a Deployment (not standalone Pod) to ensure:
        - Automatic pod recreation after eviction
        - Survives node consolidation
        - Managed by ReplicaSet controller

        Args:
            workload_name: Workload name (auto-generated if not provided)
            target_node: Target node (optional)
            cpu_request: CPU request
            memory_request: Memory request

        Returns:
            Deployment info dictionary
        """
        try:
            # Generate workload name if not provided
            if not workload_name:
                timestamp = int(time.time())
                workload_name = f"customer-demo-{timestamp}"

            # Build pod template spec
            pod_spec = client.V1PodSpec(
                scheduler_name="greenscale-scheduler",  # Use GreenScale scheduler for energy-aware placement
                restart_policy="Always",
                containers=[
                    client.V1Container(
                        name="nginx",
                        image="nginx:alpine",
                        resources=client.V1ResourceRequirements(
                            requests={
                                "cpu": cpu_request,
                                "memory": memory_request,
                            },
                            limits={
                                "cpu": cpu_request,
                                "memory": memory_request,
                            },
                        ),
                    )
                ],
            )

            # Add node selector if target node specified
            if target_node:
                pod_spec.node_selector = {"kubernetes.io/hostname": target_node}
                # If user specifies target node, use default scheduler instead
                pod_spec.scheduler_name = "default-scheduler"

            # Create Deployment (managed workload with auto-recreation)
            deployment = client.V1Deployment(
                api_version="apps/v1",
                kind="Deployment",
                metadata=client.V1ObjectMeta(
                    name=workload_name,
                    namespace="default",
                    labels={
                        "app": "customer-demo",
                        "managed-by": "greenscale-control-panel",
                    },
                ),
                spec=client.V1DeploymentSpec(
                    replicas=1,  # Single pod instance
                    selector=client.V1LabelSelector(
                        match_labels={
                            "app": "customer-demo",
                            "workload-id": workload_name,  # Unique selector per deployment
                        }
                    ),
                    template=client.V1PodTemplateSpec(
                        metadata=client.V1ObjectMeta(
                            labels={
                                "app": "customer-demo",
                                "workload-id": workload_name,
                                "managed-by": "greenscale-control-panel",
                            }
                        ),
                        spec=pod_spec,
                    ),
                ),
            )

            # Create deployment via AppsV1Api
            created_deployment = self.apps_v1.create_namespaced_deployment(
                namespace="default",
                body=deployment,
            )

            logger.info(f"[K8sClient] Created customer deployment: {workload_name} (managed, auto-recreates)")

            return {
                "pod_name": workload_name,  # Deployment name (actual pod gets unique suffix)
                "namespace": created_deployment.metadata.namespace,
                "status": "created",
                "message": f"Customer deployment {workload_name} created successfully (managed, survives consolidation)",
            }

        except Exception as e:
            logger.error(f"[K8sClient] Failed to create customer deployment: {e}")
            raise

    def delete_customer_workload(self, name: str) -> bool:
        """Delete a customer workload deployment.

        Deletes the Deployment, which will cascade to ReplicaSet and Pods.
        Accepts either a deployment name OR a pod name (will lookup parent deployment).

        Args:
            name: Deployment name OR pod name

        Returns:
            True if deleted successfully
        """
        try:
            # Try to determine if this is a pod name or deployment name
            # Pod names have format: deployment-name-replicaset-hash-pod-hash
            # Deployment names have format: deployment-name

            deployment_name = name

            # If the name looks like a pod (has extra suffixes), try to lookup the pod first
            if name.count('-') >= 2:  # Likely a pod name (has RS + pod suffixes)
                try:
                    pod = self.core_v1.read_namespaced_pod(
                        name=name,
                        namespace="default"
                    )

                    # Extract deployment name from owner references
                    if pod.metadata.owner_references:
                        for ref in pod.metadata.owner_references:
                            if ref.kind == "ReplicaSet":
                                # Remove ReplicaSet hash suffix to get deployment name
                                deployment_name = "-".join(ref.name.split("-")[:-1])
                                logger.info(
                                    f"[K8sClient] Resolved pod {name} to deployment {deployment_name}"
                                )
                                break
                except ApiException as e:
                    if e.status != 404:
                        logger.warning(f"[K8sClient] Could not lookup pod {name}: {e}")
                    # If pod lookup fails, treat 'name' as deployment name and continue

            # Delete the deployment (cascade to pods)
            self.apps_v1.delete_namespaced_deployment(
                name=deployment_name,
                namespace="default",
                body=client.V1DeleteOptions(
                    propagation_policy="Foreground",  # Delete pods first, then replicaset
                    grace_period_seconds=5,
                ),
            )
            logger.info(f"[K8sClient] Deleted customer deployment: {deployment_name}")
            return True

        except ApiException as e:
            if e.status == 404:
                logger.warning(f"[K8sClient] Deployment {deployment_name} not found")
                return False
            logger.error(f"[K8sClient] Failed to delete deployment {deployment_name}: {e}")
            raise
