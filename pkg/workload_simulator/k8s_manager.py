"""Kubernetes Job management for stress testing."""
import os
import time
import logging
from typing import Dict, List, Optional
from datetime import datetime, timezone
from kubernetes import client, config
from kubernetes.client.rest import ApiException

logger = logging.getLogger(__name__)

# Stress level configurations (optimized for 2GB customer nodes)
# Format: (cpu_cores, memory_mb for pod limit, memory_mb for stress allocation)
# Note: stress_memory_mb is lower than memory_mb to leave overhead for container
STRESS_CONFIGS = {
    "light": {"cpu": 1, "memory_mb": 450, "stress_memory_mb": 350},   # 40% CPU, ~20% of 2GB
    "medium": {"cpu": 1, "memory_mb": 650, "stress_memory_mb": 550},  # 70% CPU, ~30% of 2GB
    "heavy": {"cpu": 2, "memory_mb": 900, "stress_memory_mb": 750},   # 95% CPU, ~40% of 2GB
}


class KubernetesJobManager:
    """Manages Kubernetes Jobs for stress testing."""

    def __init__(self, namespace: str = "default"):
        """Initialize Kubernetes client.

        Args:
            namespace: Kubernetes namespace for stress test jobs
        """
        self.namespace = namespace

        # Load k8s config (in-cluster or local kubeconfig)
        try:
            config.load_incluster_config()
            logger.info("[K8sManager] Loaded in-cluster config")
        except Exception:
            try:
                config.load_kube_config()
                logger.info("[K8sManager] Loaded kubeconfig")
            except Exception as e:
                logger.warning(f"[K8sManager] Failed to load k8s config: {e}")

        self.batch_v1 = client.BatchV1Api()
        self.core_v1 = client.CoreV1Api()

    def create_stress_job(
        self,
        intensity: str,
        duration_seconds: int,
        target_node: str,
    ) -> str:
        """Create a stress test Kubernetes Job.

        Args:
            intensity: Stress level (light/medium/heavy)
            duration_seconds: Test duration
            target_node: Target node name

        Returns:
            Job ID (job name)
        """
        if intensity not in STRESS_CONFIGS:
            raise ValueError(f"Invalid intensity: {intensity}")

        config = STRESS_CONFIGS[intensity]

        # Generate unique job ID
        timestamp = int(time.time())
        job_id = f"stress-{intensity}-{timestamp}"

        # Build stress command
        # Note: polinux/stress image has 'stress' command, not 'stress-ng'
        # Example: stress --cpu 2 --vm 1 --vm-bytes 350M --timeout 300s
        stress_cmd = [
            "stress",
            "--cpu", str(config["cpu"]),
            "--vm", "1",
            "--vm-bytes", f"{config['stress_memory_mb']}M",
            "--timeout", f"{duration_seconds}s",
            "--verbose",
        ]

        # Create Job manifest
        job_manifest = client.V1Job(
            api_version="batch/v1",
            kind="Job",
            metadata=client.V1ObjectMeta(
                name=job_id,
                namespace=self.namespace,
                labels={
                    "app": "workload-simulator",
                    "intensity": intensity,
                    "target-node": target_node,
                },
                annotations={
                    "greenscale.io/intensity": intensity,
                    "greenscale.io/duration": str(duration_seconds),
                    "greenscale.io/target-node": target_node,
                },
            ),
            spec=client.V1JobSpec(
                ttl_seconds_after_finished=300,  # Auto-cleanup after 5 minutes
                backoff_limit=0,  # Don't retry on failure
                template=client.V1PodTemplateSpec(
                    metadata=client.V1ObjectMeta(
                        labels={
                            "app": "workload-simulator",
                            "job-name": job_id,
                        }
                    ),
                    spec=client.V1PodSpec(
                        restart_policy="Never",
                        node_selector={"kubernetes.io/hostname": target_node},
                        containers=[
                            client.V1Container(
                                name="stress",
                                image="polinux/stress",
                                command=stress_cmd,
                                resources=client.V1ResourceRequirements(
                                    requests={
                                        "cpu": f"{config['cpu'] * 100}m",
                                        "memory": f"{config['memory_mb']}Mi",
                                    },
                                    limits={
                                        "cpu": str(config["cpu"]),
                                        "memory": f"{config['memory_mb']}Mi",
                                    },
                                ),
                            )
                        ],
                    ),
                ),
            ),
        )

        # Create job
        try:
            self.batch_v1.create_namespaced_job(
                namespace=self.namespace,
                body=job_manifest,
            )
            logger.info(f"[K8sManager] Created stress job: {job_id}")
            return job_id

        except ApiException as e:
            logger.error(f"[K8sManager] Failed to create job {job_id}: {e}")
            raise

    def get_job_status(self, job_id: str) -> Optional[Dict]:
        """Get status of a stress test job.

        Args:
            job_id: Job name

        Returns:
            Job status dict or None if not found
        """
        try:
            job = self.batch_v1.read_namespaced_job(
                name=job_id,
                namespace=self.namespace,
            )

            # Determine job status
            if job.status.active:
                status = "running"
            elif job.status.succeeded:
                status = "completed"
            elif job.status.failed:
                status = "failed"
            else:
                status = "pending"

            # Calculate elapsed time
            start_time = job.status.start_time
            completion_time = job.status.completion_time
            elapsed_seconds = None

            if start_time:
                if completion_time:
                    elapsed_seconds = int((completion_time - start_time).total_seconds())
                else:
                    now = datetime.now(timezone.utc)
                    elapsed_seconds = int((now - start_time).total_seconds())

            return {
                "job_id": job_id,
                "status": status,
                "intensity": job.metadata.annotations.get("greenscale.io/intensity"),
                "target_node": job.metadata.annotations.get("greenscale.io/target-node"),
                "duration_seconds": int(job.metadata.annotations.get("greenscale.io/duration", 0)),
                "start_time": start_time.isoformat() if start_time else None,
                "completion_time": completion_time.isoformat() if completion_time else None,
                "elapsed_seconds": elapsed_seconds,
            }

        except ApiException as e:
            if e.status == 404:
                return None
            logger.error(f"[K8sManager] Failed to get job {job_id}: {e}")
            raise

    def list_jobs(self) -> List[Dict]:
        """List all stress test jobs.

        Returns:
            List of job status dicts
        """
        try:
            jobs = self.batch_v1.list_namespaced_job(
                namespace=self.namespace,
                label_selector="app=workload-simulator",
            )

            return [
                self.get_job_status(job.metadata.name)
                for job in jobs.items
                if self.get_job_status(job.metadata.name) is not None
            ]

        except ApiException as e:
            logger.error(f"[K8sManager] Failed to list jobs: {e}")
            return []

    def delete_job(self, job_id: str) -> bool:
        """Delete a stress test job.

        Args:
            job_id: Job name

        Returns:
            True if deleted, False if not found
        """
        try:
            self.batch_v1.delete_namespaced_job(
                name=job_id,
                namespace=self.namespace,
                propagation_policy="Foreground",  # Delete pods too
            )
            logger.info(f"[K8sManager] Deleted stress job: {job_id}")
            return True

        except ApiException as e:
            if e.status == 404:
                logger.warning(f"[K8sManager] Job {job_id} not found")
                return False
            logger.error(f"[K8sManager] Failed to delete job {job_id}: {e}")
            raise
