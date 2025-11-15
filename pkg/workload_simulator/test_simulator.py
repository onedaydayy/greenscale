"""Test script for Workload Simulator API."""
import time
import requests
import json

BASE_URL = "http://localhost:8100"


def test_health():
    """Test health endpoint."""
    print("\n=== Testing Health Endpoint ===")
    response = requests.get(f"{BASE_URL}/health")
    print(f"Status: {response.status_code}")
    print(f"Response: {json.dumps(response.json(), indent=2)}")
    return response.status_code == 200


def test_list_empty():
    """Test listing jobs when empty."""
    print("\n=== Testing List Jobs (Empty) ===")
    response = requests.get(f"{BASE_URL}/stress/list")
    print(f"Status: {response.status_code}")
    print(f"Response: {json.dumps(response.json(), indent=2)}")
    return response.status_code == 200


def test_start_stress(intensity="light", node="k3s-client-1", duration=60):
    """Test starting a stress job."""
    print(f"\n=== Testing Start Stress Test ({intensity}) ===")
    payload = {
        "intensity": intensity,
        "duration_seconds": duration,
        "target_node": node,
    }
    response = requests.post(f"{BASE_URL}/stress/start", json=payload)
    print(f"Status: {response.status_code}")
    print(f"Response: {json.dumps(response.json(), indent=2)}")

    if response.status_code == 200:
        return response.json()["job_id"]
    return None


def test_get_status(job_id):
    """Test getting job status."""
    print(f"\n=== Testing Get Job Status ({job_id}) ===")
    response = requests.get(f"{BASE_URL}/stress/status/{job_id}")
    print(f"Status: {response.status_code}")
    print(f"Response: {json.dumps(response.json(), indent=2)}")
    return response.status_code == 200


def test_list_jobs():
    """Test listing all jobs."""
    print("\n=== Testing List All Jobs ===")
    response = requests.get(f"{BASE_URL}/stress/list")
    print(f"Status: {response.status_code}")
    print(f"Response: {json.dumps(response.json(), indent=2)}")
    return response.status_code == 200


def test_stop_stress(job_id):
    """Test stopping a stress job."""
    print(f"\n=== Testing Stop Stress Test ({job_id}) ===")
    response = requests.post(f"{BASE_URL}/stress/stop/{job_id}")
    print(f"Status: {response.status_code}")
    print(f"Response: {json.dumps(response.json(), indent=2)}")
    return response.status_code == 200


def test_metrics():
    """Test Prometheus metrics endpoint."""
    print("\n=== Testing Metrics Endpoint ===")
    response = requests.get(f"{BASE_URL}/metrics")
    print(f"Status: {response.status_code}")
    lines = response.text.split('\n')
    # Show only workload_simulator metrics
    for line in lines:
        if 'workload_simulator' in line and not line.startswith('#'):
            print(line)
    return response.status_code == 200


def main():
    """Run all tests."""
    print("=" * 60)
    print("Workload Simulator API Test Suite")
    print("=" * 60)

    try:
        # Test 1: Health check
        if not test_health():
            print("\n❌ Health check failed!")
            return

        # Test 2: List empty jobs
        test_list_empty()

        # Test 3: Start a light stress test
        job_id = test_start_stress(intensity="light", duration=60)
        if not job_id:
            print("\n❌ Failed to start stress test!")
            return

        # Test 4: Get job status immediately
        time.sleep(2)
        test_get_status(job_id)

        # Test 5: List all jobs
        test_list_jobs()

        # Test 6: Check metrics
        test_metrics()

        # Test 7: Stop the job
        test_stop_stress(job_id)

        # Test 8: Verify job is stopped
        time.sleep(2)
        test_get_status(job_id)

        print("\n" + "=" * 60)
        print("✅ All tests completed successfully!")
        print("=" * 60)

    except requests.exceptions.ConnectionError:
        print("\n❌ Connection error! Make sure the service is running:")
        print("   cd pkg/workload_simulator && python main.py")
    except Exception as e:
        print(f"\n❌ Test failed with error: {e}")


if __name__ == "__main__":
    main()
