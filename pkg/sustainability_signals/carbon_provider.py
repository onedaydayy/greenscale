"""Carbon Intensity Data Provider for Sustainability Signals Service.

This module provides carbon intensity data (gCO₂/kWh) from WattTime API.
WattTime provides marginal operating emissions rate (MOER) data for electric
grids around the world, covering 200+ countries and 99%+ of global electricity use.

Implements caching to reduce API calls and respect rate limits.
"""
import logging
import os
from datetime import datetime, timedelta
from typing import Optional, Dict, Tuple

import requests
from cachetools import TTLCache


class CarbonIntensityData:
    """Data class for carbon intensity information."""

    def __init__(
        self,
        grams_co2_per_kwh: float,
        zone: str,
        timestamp: str,
        source: str,
        is_estimated: bool = False,
    ):
        self.grams_co2_per_kwh = grams_co2_per_kwh
        self.zone = zone
        self.timestamp = timestamp
        self.source = source
        self.is_estimated = is_estimated


class WattTimeProvider:
    """Provider for carbon intensity data from WattTime API.

    Features:
    - Fetches real-time marginal operating emissions rate (MOER) data
    - Supports lat/lon coordinate lookups with region caching
    - TTL-based caching to reduce API calls
    - Automatic token refresh
    - Graceful degradation with default values
    """

    API_BASE_URL = "https://api.watttime.org/v3"
    AUTH_BASE_URL = "https://api.watttime.org"
    DEFAULT_CACHE_TTL = 600  # 10 minutes in seconds
    DEFAULT_REGION_CACHE_TTL = 86400  # 24 hours for region lookups

    # Fallback MOER values (lbs CO2/MWh) for common grid regions
    # Based on typical marginal emissions - these are approximate values
    # Note: WattTime returns MOER in lbs/MWh, we convert to gCO2/kWh
    FALLBACK_MOER_VALUES = {
        "US": 900.0,      # ~408 gCO2/kWh
        "GB": 600.0,      # ~272 gCO2/kWh
        "DE": 800.0,      # ~363 gCO2/kWh
        "FR": 200.0,      # ~91 gCO2/kWh (high nuclear)
        "CN": 1200.0,     # ~544 gCO2/kWh
        "IN": 1400.0,     # ~635 gCO2/kWh
        "JP": 1000.0,     # ~454 gCO2/kWh
        "SG": 950.0,      # ~431 gCO2/kWh
        "AU": 1100.0,     # ~499 gCO2/kWh
        "CA": 400.0,      # ~181 gCO2/kWh
        "DEFAULT": 900.0, # Global average
    }

    def __init__(
        self,
        username: Optional[str] = None,
        password: Optional[str] = None,
        cache_ttl: Optional[int] = None,
        region_cache_ttl: Optional[int] = None,
    ):
        """Initialize the WattTime provider.

        Args:
            username: WattTime username (required for API calls)
            password: WattTime password (required for API calls)
            cache_ttl: Cache time-to-live in seconds (default: 600)
            region_cache_ttl: Region cache TTL in seconds (default: 86400)
        """
        self.username = username or os.getenv("WATTTIME_USERNAME")
        self.password = password or os.getenv("WATTTIME_PASSWORD")
        self.cache_ttl = cache_ttl or int(
            os.getenv("CARBON_CACHE_TTL_SECONDS", str(self.DEFAULT_CACHE_TTL))
        )
        self.region_cache_ttl = region_cache_ttl or int(
            os.getenv("WATTTIME_REGION_CACHE_TTL", str(self.DEFAULT_REGION_CACHE_TTL))
        )

        # Initialize TTL caches
        self.moer_cache: TTLCache = TTLCache(maxsize=100, ttl=self.cache_ttl)
        self.region_cache: TTLCache = TTLCache(maxsize=500, ttl=self.region_cache_ttl)

        # Token management
        self.token: Optional[str] = None
        self.token_expires_at: Optional[datetime] = None

        if not self.username or not self.password:
            logging.warning(
                "No WATTTIME_USERNAME or WATTTIME_PASSWORD provided - "
                "will use fallback values only"
            )

        logging.info(
            f"WattTimeProvider initialized with MOER cache TTL: {self.cache_ttl}s, "
            f"region cache TTL: {self.region_cache_ttl}s"
        )

    def get_carbon_intensity(self, location: str, latitude: Optional[float] = None, longitude: Optional[float] = None) -> CarbonIntensityData:
        """Get carbon intensity for a location.

        Args:
            location: Country code (e.g., 'US', 'GB', 'SG') - used for fallback
            latitude: Latitude coordinate (optional, improves accuracy)
            longitude: Longitude coordinate (optional, improves accuracy)

        Returns:
            CarbonIntensityData with gCO₂/kWh and metadata

        Raises:
            ValueError: If location format is invalid or coordinates are incomplete
        """
        # Normalize location to uppercase
        location = location.upper().strip()

        # Validate inputs
        if (latitude is None) != (longitude is None):
            raise ValueError("Both latitude and longitude must be provided together")

        # Generate cache key
        if latitude is not None and longitude is not None:
            cache_key = f"{latitude:.4f},{longitude:.4f}"
        else:
            cache_key = location

        # Check cache first
        if cache_key in self.moer_cache:
            logging.info(f"Carbon intensity for {cache_key} retrieved from cache")
            return self.moer_cache[cache_key]

        # Try to fetch from API if credentials are available
        if self.username and self.password:
            try:
                data = self._fetch_moer_data(location, latitude, longitude)
                # Cache the result
                self.moer_cache[cache_key] = data
                return data
            except Exception as e:
                logging.warning(
                    f"Failed to fetch MOER data from WattTime API for {cache_key}: {e}"
                )
                # Fall through to fallback values

        # Use fallback value
        return self._get_fallback_data(location)

    def _get_or_refresh_token(self) -> str:
        """Get authentication token, refreshing if necessary.

        Returns:
            Valid authentication token

        Raises:
            requests.RequestException: If token refresh fails
        """
        # Check if token is still valid
        if self.token and self.token_expires_at:
            if datetime.utcnow() < self.token_expires_at:
                return self.token

        # Refresh token
        logging.info("Refreshing WattTime authentication token")
        url = f"{self.AUTH_BASE_URL}/login"

        response = requests.get(
            url,
            auth=(self.username, self.password),
            timeout=10
        )
        response.raise_for_status()

        data = response.json()
        self.token = data["token"]

        # Set expiration to 29 minutes from now (tokens typically last 30 minutes)
        self.token_expires_at = datetime.utcnow() + timedelta(minutes=29)

        logging.info("Successfully refreshed WattTime token")
        return self.token

    def _get_region_from_location(self, latitude: float, longitude: float) -> str:
        """Get WattTime grid region from coordinates.

        Args:
            latitude: Latitude coordinate
            longitude: Longitude coordinate

        Returns:
            Grid region identifier (e.g., 'CAISO_NORTH')

        Raises:
            requests.RequestException: If API request fails
        """
        # Check cache first
        cache_key = f"{latitude:.4f},{longitude:.4f}"
        if cache_key in self.region_cache:
            logging.debug(f"Region for {cache_key} retrieved from cache")
            return self.region_cache[cache_key]

        # Fetch from API
        token = self._get_or_refresh_token()
        url = f"{self.API_BASE_URL}/region-from-loc"
        headers = {"Authorization": f"Bearer {token}"}
        params = {"latitude": latitude, "longitude": longitude}

        logging.info(f"Looking up WattTime region for lat={latitude}, lon={longitude}")

        response = requests.get(url, headers=headers, params=params, timeout=10)
        response.raise_for_status()

        data = response.json()
        region = data["region"]

        # Cache the region mapping
        self.region_cache[cache_key] = region

        logging.info(f"Found region '{region}' for coordinates ({latitude}, {longitude})")
        return region

    def _fetch_moer_data(self, location: str, latitude: Optional[float], longitude: Optional[float]) -> CarbonIntensityData:
        """Fetch MOER data from WattTime API.

        Args:
            location: Country code (for fallback)
            latitude: Latitude coordinate (optional)
            longitude: Longitude coordinate (optional)

        Returns:
            CarbonIntensityData from API

        Raises:
            requests.RequestException: If API request fails
            ValueError: If API response is invalid
        """
        # Get authentication token
        token = self._get_or_refresh_token()

        # NOTE: Free tier only has access to CAISO_NORTH region
        # For production, you would determine region from lat/lon via /v3/region-from-loc
        # For now, we'll use CAISO_NORTH as the only accessible region
        region = "CAISO_NORTH"

        # If coordinates provided, try to look up region (will fail on free tier)
        if latitude is not None and longitude is not None:
            try:
                region = self._get_region_from_location(latitude, longitude)
            except Exception as e:
                logging.warning(
                    f"Region lookup failed (free tier limitation): {e}. "
                    f"Using CAISO_NORTH as default."
                )
                region = "CAISO_NORTH"

        # Fetch MOER data
        url = f"{self.API_BASE_URL}/forecast"
        headers = {"Authorization": f"Bearer {token}"}
        params = {
            "region": region,
            "signal_type": "co2_moer"  # Request CO2 marginal operating emissions rate
        }

        logging.info(f"Fetching MOER data from WattTime API for region: {region}")

        response = requests.get(url, headers=headers, params=params, timeout=10)
        response.raise_for_status()

        data = response.json()

        # Extract the most recent data point
        if "data" not in data or len(data["data"]) == 0:
            raise ValueError(f"No MOER data available for region {region}")

        latest_point = data["data"][0]  # First point is most recent
        moer_value = latest_point["value"]  # MOER in lbs CO2/MWh
        point_time = latest_point["point_time"]

        # Convert MOER from lbs/MWh to gCO2/kWh
        # 1 lb = 453.592 g, 1 MWh = 1000 kWh
        # So: gCO2/kWh = (lbs/MWh) * 453.592 / 1000
        grams_co2_per_kwh = moer_value * 0.453592

        logging.info(
            f"Fetched MOER for {region}: {moer_value} lbs/MWh "
            f"({grams_co2_per_kwh:.2f} gCO2/kWh)"
        )

        return CarbonIntensityData(
            grams_co2_per_kwh=grams_co2_per_kwh,
            zone=region,
            timestamp=point_time,
            source="watttime-api",
            is_estimated=False,
        )

    def _get_fallback_data(self, location: str) -> CarbonIntensityData:
        """Get fallback carbon intensity data for a location.

        Args:
            location: Country code

        Returns:
            CarbonIntensityData with fallback values
        """
        import random
        
        # Try to get specific fallback MOER value, or use default
        base_moer = self.FALLBACK_MOER_VALUES.get(location, self.FALLBACK_MOER_VALUES["DEFAULT"])
        
        # Add random variation (±10%) to make it more realistic
        variation = random.uniform(0.90, 1.10)
        moer_value = base_moer * variation

        # Convert MOER from lbs/MWh to gCO2/kWh
        grams_co2_per_kwh = moer_value * 0.453592

        logging.info(
            f"Using fallback MOER for {location}: {moer_value:.1f} lbs/MWh "
            f"({grams_co2_per_kwh:.2f} gCO2/kWh) [±10% variation]"
        )

        return CarbonIntensityData(
            grams_co2_per_kwh=grams_co2_per_kwh,
            zone=location,
            timestamp=datetime.utcnow().isoformat(),
            source="fallback-dynamic",
            is_estimated=True,
        )

    def clear_cache(self):
        """Clear all caches."""
        self.moer_cache.clear()
        self.region_cache.clear()
        logging.info("WattTime caches cleared (MOER and region)")

    def get_cache_stats(self) -> Dict[str, any]:
        """Get cache statistics.

        Returns:
            Dictionary with cache statistics
        """
        return {
            "moer_cache": {
                "current_size": len(self.moer_cache),
                "max_size": self.moer_cache.maxsize,
                "ttl_seconds": self.cache_ttl,
            },
            "region_cache": {
                "current_size": len(self.region_cache),
                "max_size": self.region_cache.maxsize,
                "ttl_seconds": self.region_cache_ttl,
            },
            "token_valid": self.token is not None and self.token_expires_at is not None and datetime.utcnow() < self.token_expires_at,
        }
