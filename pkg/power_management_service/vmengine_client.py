"""vmEngine gRPC client for power management service.

This module provides a Python client to interact with the vmEngine gRPC service
for VM lifecycle management (start, stop, provision, delete).
"""

import logging
import grpc
from typing import Optional, Tuple
import subprocess
import sys
import os
from pathlib import Path


# Import generated modules (pre-compiled in Docker image)
try:
    import vmmanager_pb2 as vm_pb2
    import vmmanager_pb2_grpc as vm_pb2_grpc
except ImportError as e:
    logging.error(f"Failed to import generated proto modules: {e}")
    logging.error("Make sure vmmanager proto is compiled")
    raise


class VmEngineClient:
    """Client for interacting with vmEngine gRPC service."""

    def __init__(self, address: str = "vmengine.greenscale.svc.cluster.local:5209"):
        """Initialize vmEngine client.

        Args:
            address: vmEngine gRPC service address (host:port)
        """
        self.address = address
        self.channel = None
        self.stub = None
        self._connect()

    def _connect(self):
        """Establish gRPC connection to vmEngine."""
        try:
            self.channel = grpc.insecure_channel(self.address)
            self.stub = vm_pb2_grpc.VmManagerStub(self.channel)
            logging.info(f"Connected to vmEngine at {self.address}")
        except Exception as e:
            logging.error(f"Failed to connect to vmEngine: {e}")
            raise

    def start_vm(self, vm_name: str) -> Tuple[bool, str]:
        """Start a stopped VM.

        Args:
            vm_name: Name of the VM to start

        Returns:
            Tuple of (success: bool, message: str)
        """
        try:
            request = vm_pb2.StartVmRequest(vm_id=vm_name)
            response = self.stub.StartVm(request, timeout=120)

            logging.info(f"StartVm({vm_name}): {response.message}")
            return response.success, response.message

        except grpc.RpcError as e:
            error_msg = f"gRPC error starting VM {vm_name}: {e.code()} - {e.details()}"
            logging.error(error_msg)
            return False, error_msg
        except Exception as e:
            error_msg = f"Unexpected error starting VM {vm_name}: {e}"
            logging.error(error_msg)
            return False, error_msg

    def stop_vm(self, vm_name: str, force: bool = False) -> Tuple[bool, str]:
        """Stop a running VM.

        Args:
            vm_name: Name of the VM to stop
            force: Whether to force stop the VM

        Returns:
            Tuple of (success: bool, message: str)
        """
        try:
            request = vm_pb2.StopVmRequest(vm_id=vm_name, force=force)
            response = self.stub.StopVm(request, timeout=120)

            logging.info(f"StopVm({vm_name}, force={force}): {response.message}")
            return response.success, response.message

        except grpc.RpcError as e:
            error_msg = f"gRPC error stopping VM {vm_name}: {e.code()} - {e.details()}"
            logging.error(error_msg)
            return False, error_msg
        except Exception as e:
            error_msg = f"Unexpected error stopping VM {vm_name}: {e}"
            logging.error(error_msg)
            return False, error_msg

    def get_vm_info(self, vm_name: str) -> Optional[dict]:
        """Get information about a VM.

        Args:
            vm_name: Name of the VM

        Returns:
            Dict with VM info, or None if VM not found
        """
        try:
            request = vm_pb2.GetVmInfoRequest(vm_id=vm_name)
            response = self.stub.GetVmInfo(request, timeout=10)

            if not response.success:
                logging.warning(f"GetVmInfo({vm_name}): {response.message}")
                return None

            vm_info = response.vm_info
            return {
                "name": vm_info.name,
                "state": vm_info.state,
                "ipv4": vm_info.ipv4,
                "image": vm_info.image,
                "cpus": vm_info.cpus,
                "memory": vm_info.memory,
                "disk": vm_info.disk,
            }

        except grpc.RpcError as e:
            logging.error(f"gRPC error getting VM info for {vm_name}: {e.code()} - {e.details()}")
            return None
        except Exception as e:
            logging.error(f"Unexpected error getting VM info for {vm_name}: {e}")
            return None

    def provision_vm(
        self,
        name: str,
        cpus: int = 1,
        memory: str = "1G",
        disk: str = "5G",
        image: str = "22.04"
    ) -> Tuple[bool, str, Optional[str]]:
        """Provision a new VM.

        Args:
            name: VM name
            cpus: Number of vCPUs
            memory: Memory allocation (e.g., "1G", "512M")
            disk: Disk space (e.g., "5G", "10G")
            image: Ubuntu image (e.g., "22.04", "jammy")

        Returns:
            Tuple of (success: bool, message: str, vm_id: Optional[str])
        """
        try:
            request = vm_pb2.ProvisionVmRequest(
                name=name,
                cpus=cpus,
                memory=memory,
                disk=disk,
                image=image
            )
            response = self.stub.ProvisionVm(request, timeout=300)

            logging.info(f"ProvisionVm({name}): {response.message}")
            return response.success, response.message, response.vm_id if response.success else None

        except grpc.RpcError as e:
            error_msg = f"gRPC error provisioning VM {name}: {e.code()} - {e.details()}"
            logging.error(error_msg)
            return False, error_msg, None
        except Exception as e:
            error_msg = f"Unexpected error provisioning VM {name}: {e}"
            logging.error(error_msg)
            return False, error_msg, None

    def delete_vm(self, vm_name: str, purge: bool = True) -> Tuple[bool, str]:
        """Delete a VM.

        Args:
            vm_name: Name of the VM to delete
            purge: Whether to purge the VM immediately

        Returns:
            Tuple of (success: bool, message: str)
        """
        try:
            request = vm_pb2.DeleteVmRequest(vm_id=vm_name, purge=purge)
            response = self.stub.DeleteVm(request, timeout=120)

            logging.info(f"DeleteVm({vm_name}, purge={purge}): {response.message}")
            return response.success, response.message

        except grpc.RpcError as e:
            error_msg = f"gRPC error deleting VM {vm_name}: {e.code()} - {e.details()}"
            logging.error(error_msg)
            return False, error_msg
        except Exception as e:
            error_msg = f"Unexpected error deleting VM {vm_name}: {e}"
            logging.error(error_msg)
            return False, error_msg

    def list_vms(self) -> list:
        """List all VMs.

        Returns:
            List of VM info dicts
        """
        try:
            request = vm_pb2.ListVmsRequest()
            response = self.stub.ListVms(request, timeout=10)

            vms = []
            for vm_info in response.vms:
                vms.append({
                    "name": vm_info.name,
                    "state": vm_info.state,
                    "ipv4": vm_info.ipv4,
                    "image": vm_info.image,
                    "cpus": vm_info.cpus,
                    "memory": vm_info.memory,
                    "disk": vm_info.disk,
                })

            return vms

        except grpc.RpcError as e:
            logging.error(f"gRPC error listing VMs: {e.code()} - {e.details()}")
            return []
        except Exception as e:
            logging.error(f"Unexpected error listing VMs: {e}")
            return []

    def close(self):
        """Close the gRPC channel."""
        if self.channel:
            self.channel.close()
            logging.info("vmEngine client connection closed")


# Convenience function for getting a client instance
def get_vmengine_client(address: Optional[str] = None) -> VmEngineClient:
    """Get a vmEngine client instance.

    Args:
        address: Optional custom address. If None, uses environment variable
                 VMENGINE_ADDR or default "vmengine.greenscale.svc.cluster.local:5209"

    Returns:
        VmEngineClient instance
    """
    if address is None:
        address = os.getenv(
            "VMENGINE_ADDR",
            "vmengine.greenscale.svc.cluster.local:5209"
        )

    return VmEngineClient(address)
