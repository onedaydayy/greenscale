"""Configuration management for Power Management Service."""
import os
from typing import Tuple


class Settings:
    """Application settings loaded from environment variables."""

    def __init__(self):
        # Server configuration
        self.PORT: int = int(os.getenv("PORT", "8000"))

        # etcd configuration
        self.ETCD_ENDPOINTS: str = os.getenv(
            "ETCD_ENDPOINTS", "etcd.datastore.svc.cluster.local:2379"
        )

        # Simulation parameters
        self.SIMULATE_BOOT_TIME: int = int(os.getenv("SIMULATE_BOOT_TIME", "30"))
        self.SIMULATE_SHUTDOWN_TIME: int = int(os.getenv("SIMULATE_SHUTDOWN_TIME", "10"))

        # VM state synchronization
        self.SYNC_ENABLED: bool = os.getenv("SYNC_ENABLED", "true").lower() == "true"
        self.SYNC_INTERVAL_SECONDS: int = int(os.getenv("SYNC_INTERVAL_SECONDS", "30"))

        # etcd key prefix
        self.ETCD_PREFIX: str = "/greenscale/nodes"

    def get_etcd_host_port(self) -> Tuple[str, int]:
        """Parse ETCD_ENDPOINTS into host and port tuple."""
        if ":" in self.ETCD_ENDPOINTS:
            host, port_str = self.ETCD_ENDPOINTS.split(":", 1)
            return host, int(port_str)
        return self.ETCD_ENDPOINTS, 2379


# Global settings instance
settings = Settings()
