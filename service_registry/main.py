import asyncio
import json
import os
from datetime import datetime, timedelta
from uuid import UUID
from typing import List, Optional

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect, Query
from fastapi.responses import FileResponse

from logger import get_logger
from storage import (
    Service, 
    ServiceIn, 
    InMemoryServiceStorage, 
    RedisServiceStorage,
    ServiceStorage,
    json_serializer
)
from connection_manager import ConnectionManager

# --- Configuration ---
HEARTBEAT_TIMEOUT_SECONDS = 30
HEALTH_CHECK_INTERVAL_SECONDS = 5
logger = get_logger(__name__)

# --- App, Storage, and Connection Manager Initialization ---

def get_storage_from_env() -> ServiceStorage:
    """Factory function to get the storage backend based on env vars."""
    storage_type = os.getenv("STORAGE_TYPE", "inmemory").lower()
    if storage_type == "redis":
        logger.info("Using Redis storage backend.")
        return RedisServiceStorage()
    logger.info("Using in-memory storage backend.")
    return InMemoryServiceStorage()

app = FastAPI(title="Python Service Registry")
storage: ServiceStorage = get_storage_from_env()
manager = ConnectionManager()
background_task = None

# --- Utility Functions ---

async def broadcast_services():
    """Fetches all services and broadcasts them to connected clients."""
    services = storage.get_all_services()
    # Pydantic models need to be converted to dicts for JSON serialization
    services_dict = [service.model_dump() for service in services]
    await manager.broadcast(json.dumps(services_dict, default=json_serializer))

# --- Background Health Check ---
async def check_services_health():
    """Periodically checks for and removes inactive services."""
    while True:
        await asyncio.sleep(HEALTH_CHECK_INTERVAL_SECONDS)
        current_time = datetime.now()
        
        all_services = storage.get_all_services_for_health_check()
        changed = False
        
        for service in all_services:
            if (current_time - service.last_heartbeat).total_seconds() > HEARTBEAT_TIMEOUT_SECONDS:
                logger.info(f"Service {service.name} ({service.service_id}) timed out. Removing.")
                storage.deregister_service(service.service_id)
                changed = True
        
        if changed:
            await broadcast_services()

# --- Application Lifecycle Events ---
@app.on_event("startup")
async def startup_event():
    """Start the health check background task."""
    global background_task
    background_task = asyncio.create_task(check_services_health())
    logger.info("Background health check task started.")

@app.on_event("shutdown")
async def shutdown_event():
    """Gracefully stop the background task."""
    if background_task:
        background_task.cancel()
    logger.info("Application shutting down.")

# --- API Endpoints ---
@app.post("/register", response_model=Service, status_code=201)
async def register_service(service_in: ServiceIn):
    """Register a new service."""
    service = storage.register_service(service_in)
    await broadcast_services()
    logger.info(f"Service '{service.name}' ({service.service_id}) registered.")
    return service

@app.delete("/deregister/{service_id}", status_code=204)
async def deregister_service(service_id: UUID):
    """Deregister an existing service."""
    storage.deregister_service(service_id)
    await broadcast_services()
    logger.info(f"Service ({service_id}) deregistered.")
    return

@app.put("/heartbeat/{service_id}", response_model=Service)
async def service_heartbeat(service_id: UUID):
    """Receive a heartbeat from a service to keep it alive."""
    updated_service = storage.update_heartbeat(service_id)
    if not updated_service:
        raise HTTPException(status_code=404, detail="Service not found")
    # Broadcasting on every heartbeat might be too chatty.
    # For now, we'll do it to show real-time state change.
    await broadcast_services()
    return updated_service

@app.get("/services", response_model=List[Service])
def get_all_services(
    group: Optional[str] = None,
    tags: Optional[List[str]] = Query(None)
):
    """
    Get a list of all active services, with optional filtering.
    - **group**: Filter by a specific service group.
    - **tags**: Filter by services that have ALL of the specified tags.
    """
    services = storage.get_all_services()
    
    if group:
        services = [s for s in services if s.group == group]
    
    if tags:
        services = [
            s for s in services if s.tags and set(tags).issubset(s.tags)
        ]
        
    return services

@app.get("/services/{service_id}", response_model=Service)
def get_service_by_id(service_id: UUID):
    """Retrieve a service by its unique ID."""
    service = storage.get_service_by_id(service_id)
    if not service:
        raise HTTPException(status_code=404, detail="Service not found")
    return service

@app.get("/services/name/{service_name}", response_model=List[Service])
def get_services_by_name(service_name: str):
    """Find all services registered under a specific name."""
    return storage.get_services_by_name(service_name)

# --- WebSocket Endpoint ---
@app.websocket("/ws/services")
async def websocket_endpoint(websocket: WebSocket):
    """WebSocket endpoint for real-time service updates."""
    await manager.connect(websocket)
    # Send initial list of services on connect
    await broadcast_services()
    try:
        while True:
            # Keep the connection alive
            await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(websocket)
        logger.info(f"Client disconnected: {websocket.client}")

# --- UI Endpoint ---
@app.get("/", include_in_schema=False)
async def read_index():
    """Serves the frontend HTML file."""
    return FileResponse('static/index.html')
