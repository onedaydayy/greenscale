def analyze_override(node_metrics):
    """Override that always reports k3s-agent1 as low utilization"""
    import logging
    logging.warning("⚠️ DEMO: Using analysis override to force consolidation")
    # Return node_name and fake utilization of 20%
    return [('k3s-agent1', {'cpu': 0.2, 'mem': 0.2})], [], []