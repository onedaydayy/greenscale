import os
from fastapi import FastAPI, Response
from prometheus_client import Counter, generate_latest, CONTENT_TYPE_LATEST

app = FastAPI(title="GreenScale Power Management Service")

PMS_ACTIONS = Counter("pms_actions_total", "Power actions executed", ["action"]) 


@app.post("/nodes/{node_id}/power-on")
async def power_on(node_id: str):
    # Placeholder: In reality, invoke IPMI or other BMC controls.
    print(f"[PMS] Power ON requested for node: {node_id}")
    PMS_ACTIONS.labels("power_on").inc()
    return {"node_id": node_id, "action": "power-on", "status": "success"}


@app.post("/nodes/{node_id}/power-off")
async def power_off(node_id: str):
    # Placeholder: In reality, invoke IPMI or other BMC controls.
    print(f"[PMS] Power OFF requested for node: {node_id}")
    PMS_ACTIONS.labels("power_off").inc()
    return {"node_id": node_id, "action": "power-off", "status": "success"}


@app.get("/metrics")
async def metrics():
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("PORT", "8000"))
    uvicorn.run("main:app", host="0.0.0.0", port=port, reload=False)
