# 📊 GreenScale Real-Time Monitoring with Grafana

This monitoring stack provides beautiful real-time dashboards for your HVAC zones and Power Management nodes using Prometheus and Grafana.

## 🌟 Features

### HVAC Zone Monitoring
- **Temperature Gauges**: Real-time temperature for each zone with color-coded thresholds
- **Temperature Trends**: Historical temperature data with smooth graphs
- **Energy Consumption**: Bar gauges showing kWh usage per zone
- **Humidity Tracking**: Monitor humidity levels across zones
- **Cooling Efficiency**: Calculate and display HVAC efficiency ratios

### Power Management Nodes
- **Node Status Table**: Visual status indicators (🟢 ON, 🔴 OFF, 🟡 STANDBY)
- **Power Consumption**: Real-time watts usage with stacked area charts
- **Resource Utilization**: CPU and Memory usage percentages
- **Zone Distribution**: Pie chart showing power distribution across zones

### Environmental Impact
- **Carbon Intensity Gauge**: Real-time gCO2/kWh with thresholds
- **Total Energy Consumption**: Cluster-wide energy usage
- **Energy Savings Counter**: Track cumulative savings from consolidation
- **Zone Power Distribution**: Visual breakdown by datacenter zone

## 🚀 Quick Start

### Option 1: Docker Compose (Recommended)

1. **Start the monitoring stack:**
```bash
cd monitoring
docker-compose up -d
```

2. **Access the dashboards:**
- Grafana: http://localhost:3000 (admin/greenscale)
- Prometheus: http://localhost:9090

3. **Import the dashboard:**
- Login to Grafana
- Go to Dashboards → Import
- Upload `grafana-dashboard.json`
- Select "Prometheus" as the data source

### Option 2: Standalone Python Exporter

```bash
# Install dependencies
pip install prometheus-client requests

# Run the exporter
python greenscale_exporter.py

# Metrics available at http://localhost:9100/metrics
```

## 📈 Dashboard Panels

### Row 1: HVAC Zone Monitoring
```
┌─────────────┬─────────────┬─────────────┐
│ Temperature │ Temperature │    Energy   │
│   Gauges    │   Trends    │ Consumption │
└─────────────┴─────────────┴─────────────┘
```

### Row 2: Power Management Nodes
```
┌─────────────┬─────────────┬─────────────┐
│    Node     │    Power    │  Resource   │
│   Status    │ Consumption │ Utilization │
└─────────────┴─────────────┴─────────────┘
```

### Row 3: Environmental Impact
```
┌─────────────┬─────────────┬─────────────┬─────────────┐
│   Carbon    │   Total     │   Energy    │    Power    │
│  Intensity  │   Energy    │   Saved     │ Distribution│
└─────────────┴─────────────┴─────────────┴─────────────┘
```

## 🎨 Dashboard Features

### Visual Indicators
- **Color Coding**: Green (good) → Yellow (warning) → Red (critical)
- **Real-time Updates**: Auto-refresh every 10 seconds
- **Interactive Tooltips**: Hover for detailed information
- **Time Range Selection**: View last hour, day, week, or custom range

### Thresholds
- **Temperature**: 18°C (optimal) → 24°C (normal) → 28°C (warning)
- **Carbon Intensity**: <200 (green) → 200-300 (yellow) → >300 (red)
- **Power Usage**: Dynamic based on node specifications

## 📊 Available Metrics

### HVAC Metrics
```prometheus
greenscale_hvac_temperature_celsius{zone_id="...", location="..."}
greenscale_hvac_humidity_percent{zone_id="...", location="..."}
greenscale_hvac_energy_consumption_kwh{zone_id="...", location="..."}
greenscale_hvac_cooling_efficiency{zone_id="..."}
```

### Node Metrics
```prometheus
greenscale_node_power_state{node_id="...", zone="...", vm_name="..."}
greenscale_node_power_consumption_watts{node_id="...", zone="..."}
greenscale_node_cpu_cores_total{node_id="..."}
greenscale_node_memory_gb_total{node_id="..."}
greenscale_node_cpu_utilization_percent{node_id="...", zone="..."}
greenscale_node_memory_utilization_percent{node_id="...", zone="..."}
```

### Environmental Metrics
```prometheus
greenscale_carbon_intensity_gco2_kwh{location="...", provider="..."}
greenscale_total_energy_consumption_kwh{cluster="..."}
greenscale_energy_savings_kwh_total{strategy="..."}
```

## 🔧 Customization

### Modify Data Sources
Edit `greenscale_exporter.py` to connect to your actual data sources:
- Connect to etcd for real HVAC data
- Query Power Management Service API
- Integrate with Sustainability Signals service

### Add New Zones
Update the `HVAC_ZONES` array in `greenscale_exporter.py`:
```python
HVAC_ZONES.append({
    "zone_id": "new-zone",
    "location": "SG",
    "base_temp": 22.0,
    # ...
})
```

### Add New Nodes
Update the `NODES` array:
```python
NODES.append({
    "node_id": "k3s-agent3",
    "vm_name": "k3s-agent3",
    # ...
})
```

## 🎬 Demo Mode

The exporter includes realistic simulations:
- Temperature variations based on configured variance
- CPU/Memory utilization fluctuations
- Carbon intensity changes throughout the day
- Random consolidation events for energy savings

Perfect for demonstrations without live infrastructure!

## 🚨 Troubleshooting

### Grafana Can't Connect to Prometheus
- Ensure both containers are on the same network
- Check Prometheus is running: http://localhost:9090
- Verify data source URL in Grafana: http://prometheus:9090

### No Data in Dashboard
- Check exporter is running: http://localhost:9100/metrics
- Verify Prometheus is scraping: http://localhost:9090/targets
- Ensure time range is correct (data starts from when exporter runs)

### Docker Issues on Windows
```powershell
# Use this for Windows Docker Desktop
docker-compose -f docker-compose.yml up -d

# Check logs
docker-compose logs -f greenscale-exporter
```

## 📝 For Your Presentation

### Key Talking Points:
1. **Real-time Monitoring**: "All metrics update every 10 seconds"
2. **Environmental Focus**: "Carbon intensity prominently displayed"
3. **Energy Efficiency**: "Track actual energy savings from consolidation"
4. **Zone Awareness**: "Monitor multiple datacenter zones independently"
5. **Predictive Value**: "Historical trends help predict future needs"

### Demo Flow:
1. Show main dashboard overview
2. Point out temperature variations in HVAC zones
3. Highlight node power status changes
4. Show carbon intensity gauge responding to time of day
5. Demonstrate energy savings accumulation

## 📚 Additional Resources

- [Grafana Documentation](https://grafana.com/docs/)
- [Prometheus Query Examples](https://prometheus.io/docs/prometheus/latest/querying/examples/)
- [Docker Compose Reference](https://docs.docker.com/compose/)

---
*Built for GreenScale - Reducing datacenter carbon footprint through intelligent monitoring*
