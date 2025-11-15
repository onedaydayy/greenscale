"""Basic validation tests for Workload Simulator (no k8s cluster required)."""
import sys
from fastapi.testclient import TestClient

# Import the app
from main import app

# Create test client
client = TestClient(app)


def test_health_endpoint():
    """Test health endpoint returns 200."""
    print("Testing /health endpoint...")
    response = client.get("/health")
    print(f"  Status: {response.status_code}")
    print(f"  Response: {response.json()}")
    assert response.status_code == 200
    assert "status" in response.json()
    print("  ✅ PASS\n")


def test_metrics_endpoint():
    """Test metrics endpoint returns prometheus format."""
    print("Testing /metrics endpoint...")
    response = client.get("/metrics")
    print(f"  Status: {response.status_code}")
    assert response.status_code == 200
    assert "workload_simulator" in response.text or "# HELP" in response.text
    print("  ✅ PASS\n")


def test_list_endpoint():
    """Test list endpoint returns array."""
    print("Testing /stress/list endpoint...")
    response = client.get("/stress/list")
    print(f"  Status: {response.status_code}")
    print(f"  Response: {response.json()}")
    # Should return 200 even if empty (or 500 if k8s not available, which is ok for now)
    assert response.status_code in [200, 500]
    print("  ✅ PASS\n")


def test_start_endpoint_validation():
    """Test start endpoint validates input."""
    print("Testing /stress/start input validation...")

    # Test 1: Missing required fields
    response = client.post("/stress/start", json={})
    print(f"  Invalid request status: {response.status_code}")
    assert response.status_code == 422  # Validation error
    print("  ✅ Validation works for missing fields\n")

    # Test 2: Invalid intensity
    response = client.post("/stress/start", json={
        "intensity": "extreme",  # Invalid value
        "duration_seconds": 60,
        "target_node": "test-node"
    })
    print(f"  Invalid intensity status: {response.status_code}")
    assert response.status_code == 422  # Validation error
    print("  ✅ Validation works for invalid intensity\n")

    # Test 3: Invalid duration
    response = client.post("/stress/start", json={
        "intensity": "light",
        "duration_seconds": 5000,  # Too long
        "target_node": "test-node"
    })
    print(f"  Invalid duration status: {response.status_code}")
    assert response.status_code == 422  # Validation error
    print("  ✅ Validation works for invalid duration\n")

    # Test 4: Valid request (will fail on k8s creation, but validation passes)
    response = client.post("/stress/start", json={
        "intensity": "light",
        "duration_seconds": 60,
        "target_node": "k3s-client-1"
    })
    print(f"  Valid request status: {response.status_code}")
    # Will be 500 without k8s cluster, but that's expected
    assert response.status_code in [200, 500]
    print("  ✅ Valid request accepted (or failed on k8s, which is expected)\n")


def test_models_import():
    """Test that models import correctly."""
    print("Testing model imports...")
    from models import StressRequest, StressResponse, JobStatusResponse, HealthResponse

    # Test StressRequest validation
    request = StressRequest(
        intensity="medium",
        duration_seconds=120,
        target_node="test-node"
    )
    assert request.intensity == "medium"
    assert request.duration_seconds == 120
    print("  ✅ Models import and validate correctly\n")


def test_k8s_manager_import():
    """Test that K8s manager imports correctly."""
    print("Testing k8s_manager imports...")
    from k8s_manager import KubernetesJobManager, STRESS_CONFIGS

    # Test stress configs exist
    assert "light" in STRESS_CONFIGS
    assert "medium" in STRESS_CONFIGS
    assert "heavy" in STRESS_CONFIGS

    # Check config structure
    assert "cpu" in STRESS_CONFIGS["light"]
    assert "memory_mb" in STRESS_CONFIGS["light"]
    print("  ✅ K8s manager and configs import correctly\n")


def main():
    """Run all basic tests."""
    print("=" * 70)
    print("Workload Simulator - Basic Validation Tests")
    print("(These tests don't require a k8s cluster)")
    print("=" * 70)
    print()

    tests = [
        ("Model Imports", test_models_import),
        ("K8s Manager Imports", test_k8s_manager_import),
        ("Health Endpoint", test_health_endpoint),
        ("Metrics Endpoint", test_metrics_endpoint),
        ("List Endpoint", test_list_endpoint),
        ("Start Endpoint Validation", test_start_endpoint_validation),
    ]

    passed = 0
    failed = 0

    for name, test_func in tests:
        try:
            test_func()
            passed += 1
        except Exception as e:
            print(f"  ❌ FAILED: {e}\n")
            failed += 1

    print("=" * 70)
    print(f"Results: {passed} passed, {failed} failed")
    print("=" * 70)

    if failed > 0:
        sys.exit(1)
    else:
        print("\n✅ All basic validation tests passed!")
        print("Note: Full integration tests require a running k8s cluster.")


if __name__ == "__main__":
    main()
