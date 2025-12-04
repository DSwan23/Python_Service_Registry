import asyncio
import json
import os
from datetime import datetime
from typing import Dict, List, Optional, Any
from uuid import UUID

import httpx
from pydantic import BaseModel, Field

from logger import get_logger
from storage import Service, ServiceIn, json_serializer

logger = get_logger(__name__)

class RegistryClient:
    def __init__(self, registry_url: str = "http://localhost:8000"):
        self.registry_url = registry_url
        self._client = httpx.AsyncClient(base_url=self.registry_url)
        self._heartbeat_tasks: Dict[UUID, asyncio.Task] = {}

    async def _call_api(self, method: str, path: str, **kwargs) -> Any:
        try:
            response = await self._client.request(method, path, **kwargs)
            response.raise_for_status()
            if response.status_code == 204: # No Content
                return None
            return response.json()
        except httpx.HTTPStatusError as e:
            logger.error(f"HTTP error occurred: {e.response.status_code} - {e.response.text}")
            raise
        except httpx.RequestError as e:
            logger.error(f"An error occurred while requesting {e.request.url!r}.")
            raise

    async def register_service(self, service_in: ServiceIn) -> Service:
        """Registers a new service with the registry."""
        data = service_in.model_dump(mode="json")
        response_data = await self._call_api("POST", "/register", json=data)
        return Service(**response_data)

    async def deregister_service(self, service_id: UUID):
        """Deregisters a service from the registry."""
        await self._call_api("DELETE", f"/deregister/{service_id}")
        if service_id in self._heartbeat_tasks:
            self._heartbeat_tasks[service_id].cancel()
            del self._heartbeat_tasks[service_id]

    async def send_heartbeat(self, service_id: UUID) -> Service:
        """Sends a heartbeat for a registered service."""
        response_data = await self._call_api("PUT", f"/heartbeat/{service_id}")
        return Service(**response_data)

    async def get_services(
        self,
        group: Optional[str] = None,
        tags: Optional[List[str]] = None
    ) -> List[Service]:
        """Retrieves a list of services, with optional filtering."""
        params = {}
        if group:
            params["group"] = group
        if tags:
            params["tags"] = tags
        
        response_data = await self._call_api("GET", "/services", params=params)
        return [Service(**s) for s in response_data]

    async def get_service_by_id(self, service_id: UUID) -> Optional[Service]:
        """Retrieves a single service by its ID."""
        try:
            response_data = await self._call_api("GET", f"/services/{service_id}")
            return Service(**response_data)
        except httpx.HTTPStatusError as e:
            if e.response.status_code == 404:
                return None
            raise

    async def get_services_by_name(self, service_name: str) -> List[Service]:
        """Retrieves a list of services by name."""
        response_data = await self._call_api("GET", f"/services/name/{service_name}")
        return [Service(**s) for s in response_data]

    async def _heartbeat_loop(self, service_id: UUID, interval_seconds: int = 20):
        """Background task to continuously send heartbeats."""
        try:
            while True:
                await self.send_heartbeat(service_id)
                logger.info(f"Heartbeat sent for service {service_id}")
                await asyncio.sleep(interval_seconds)
        except asyncio.CancelledError:
            logger.info(f"Heartbeat loop for service {service_id} cancelled.")
        except Exception as e:
            logger.error(f"Error in heartbeat loop for service {service_id}: {e}", exc_info=True)

    async def register_and_heartbeat(
        self,
        name: str,
        host: str,
        port: int,
        health_check_url: Optional[str] = None,
        group: Optional[str] = None,
        tags: Optional[List[str]] = None,
        metadata: Optional[Dict[str, str]] = None,
        heartbeat_interval_seconds: int = 20
    ) -> Service:
        """
        Registers a service and starts a background task to send heartbeats.
        Returns the registered Service object.
        """
        service_in = ServiceIn(
            name=name,
            host=host,
            port=port,
            health_check_url=health_check_url,
            group=group,
            tags=tags,
            metadata=metadata
        )
        registered_service = await self.register_service(service_in)
        
        heartbeat_task = asyncio.create_task(
            self._heartbeat_loop(registered_service.service_id, heartbeat_interval_seconds)
        )
        self._heartbeat_tasks[registered_service.service_id] = heartbeat_task
        logger.info(f"Service '{name}' registered with ID {registered_service.service_id} and heartbeat started.")
        return registered_service

    async def stop_heartbeat(self, service_id: UUID):
        """Stops the background heartbeat task for a given service."""
        if service_id in self._heartbeat_tasks:
            self._heartbeat_tasks[service_id].cancel()
            await asyncio.gather(self._heartbeat_tasks[service_id], return_exceptions=True)
            del self._heartbeat_tasks[service_id]
            logger.info(f"Heartbeat for service {service_id} stopped.")
        else:
            logger.warning(f"No active heartbeat found for service {service_id}.")

    async def close(self):
        """Closes the HTTP client and cancels all active heartbeat tasks."""
        for service_id, task in list(self._heartbeat_tasks.items()):
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            del self._heartbeat_tasks[service_id]
        await self._client.aclose()
        logger.info("Registry client closed and all heartbeat tasks cancelled.")

# Example Usage (for testing the client)
async def main():
    client = RegistryClient()

    # Register a new service and start heartbeating
    my_service = await client.register_and_heartbeat(
        name="my-app",
        host="127.0.0.1",
        port=8081,
        group="frontend",
        tags=["web", "production"],
        metadata={"owner": "dev-team", "version": "1.0.0"}
    )
    logger.info(f"Registered service: {my_service.model_dump_json(indent=2)}")

    another_service = await client.register_and_heartbeat(
        name="my-db",
        host="127.0.0.1",
        port=5432,
        group="backend",
        tags=["database", "postgres"],
        metadata={"owner": "data-team"}
    )
    logger.info(f"Registered service: {another_service.model_dump_json(indent=2)}")

    await asyncio.sleep(5)

    logger.info("\nGetting all services:")
    all_services = await client.get_services()
    for s in all_services:
        logger.info(f" - {s.name} ({s.service_id}) in group {s.group} with tags {s.tags}")

    logger.info("\nGetting services in 'frontend' group:")
    frontend_services = await client.get_services(group="frontend")
    for s in frontend_services:
        logger.info(f" - {s.name} ({s.service_id})")

    logger.info("\nGetting services with 'database' tag:")
    db_services = await client.get_services(tags=["database"])
    for s in db_services:
        logger.info(f" - {s.name} ({s.service_id})")
    
    logger.info("\nDeregistering my-app:")
    await client.deregister_service(my_service.service_id)

    logger.info("\nGetting all services after deregistration:")
    all_services_after = await client.get_services()
    for s in all_services_after:
        logger.info(f" - {s.name} ({s.service_id})")
    
    await client.close()

if __name__ == "__main__":
    asyncio.run(main())
