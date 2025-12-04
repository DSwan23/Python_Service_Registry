import json
import os
from abc import ABC, abstractmethod
from datetime import datetime
from uuid import UUID, uuid4
from typing import Dict, List, Optional

import redis
from pydantic import BaseModel, Field

# --- Utility Functions ---
def json_serializer(obj):
    """Custom JSON serializer for objects not serializable by default json code"""
    if isinstance(obj, datetime):
        return obj.isoformat()
    if isinstance(obj, UUID):
        return str(obj)
    raise TypeError(f"Type {type(obj)} not serializable")

# --- Data Models ---

class ServiceIn(BaseModel):
    """Input model for registering a service."""
    name: str
    host: str
    port: int
    group: Optional[str] = None
    tags: Optional[List[str]] = None
    health_check_url: Optional[str] = None
    metadata: Optional[Dict[str, str]] = None

class Service(ServiceIn):
    """Full service model, including generated fields."""
    service_id: UUID = Field(default_factory=uuid4)
    last_heartbeat: datetime = Field(default_factory=datetime.now)

# --- Storage Interface ---

class ServiceStorage(ABC):
    """Abstract base class for service storage."""

    @abstractmethod
    def register_service(self, service_in: ServiceIn) -> Service:
        """Registers a new service and returns the full service object."""
        pass

    @abstractmethod
    def deregister_service(self, service_id: UUID) -> None:
        """Deregisters a service by its ID."""
        pass

    @abstractmethod
    def get_all_services(self) -> List[Service]:
        """Returns a list of all registered services."""
        pass

    @abstractmethod
    def get_service_by_id(self, service_id: UUID) -> Optional[Service]:
        """Retrieves a single service by its ID."""
        pass

    @abstractmethod
    def get_services_by_name(self, service_name: str) -> List[Service]:
        """Finds all services registered under a specific name."""
        pass

    @abstractmethod
    def update_heartbeat(self, service_id: UUID) -> Optional[Service]:
        """Updates the heartbeat for a service and returns the updated service."""
        pass

    @abstractmethod
    def get_all_services_for_health_check(self) -> List[Service]:
        """Returns all services for the health check."""
        pass

# --- In-Memory Implementation ---

class InMemoryServiceStorage(ServiceStorage):
    """In-memory implementation of the ServiceStorage interface."""
    
    def __init__(self):
        self._services: Dict[UUID, Service] = {}

    def register_service(self, service_in: ServiceIn) -> Service:
        service = Service(**service_in.model_dump())
        self._services[service.service_id] = service
        return service

    def deregister_service(self, service_id: UUID) -> None:
        if service_id in self._services:
            del self._services[service_id]

    def get_all_services(self) -> List[Service]:
        return list(self._services.values())

    def get_service_by_id(self, service_id: UUID) -> Optional[Service]:
        return self._services.get(service_id)

    def get_services_by_name(self, service_name: str) -> List[Service]:
        return [s for s in self._services.values() if s.name == service_name]

    def update_heartbeat(self, service_id: UUID) -> Optional[Service]:
        if service_id in self._services:
            self._services[service_id].last_heartbeat = datetime.now()
            return self._services[service_id]
        return None

    def get_all_services_for_health_check(self) -> List[Service]:
        return list(self._services.values())

# --- Redis Implementation ---

class RedisServiceStorage(ServiceStorage):
    """Redis-backed implementation of the ServiceStorage interface."""

    def __init__(self):
        self.redis_client = redis.Redis(
            host=os.getenv("REDIS_HOST", "localhost"),
            port=int(os.getenv("REDIS_PORT", 6379)),
            db=0,
            decode_responses=True # Important for getting strings back
        )
        self.services_set_key = "services"
    
    def _service_key(self, service_id: UUID) -> str:
        return f"service:{service_id}"

    def register_service(self, service_in: ServiceIn) -> Service:
        service = Service(**service_in.model_dump())
        service_key = self._service_key(service.service_id)
        service_json = json.dumps(service.model_dump(), default=json_serializer)
        
        with self.redis_client.pipeline() as pipe:
            pipe.sadd(self.services_set_key, str(service.service_id))
            pipe.set(service_key, service_json)
            pipe.execute()
            
        return service

    def deregister_service(self, service_id: UUID) -> None:
        service_key = self._service_key(service_id)
        with self.redis_client.pipeline() as pipe:
            pipe.srem(self.services_set_key, str(service_id))
            pipe.delete(service_key)
            pipe.execute()

    def get_all_services(self) -> List[Service]:
        service_ids = self.redis_client.smembers(self.services_set_key)
        if not service_ids:
            return []
        
        service_keys = [self._service_key(uuid) for uuid in service_ids]
        service_json_list = self.redis_client.mget(service_keys)
        
        services = []
        for service_json in filter(None, service_json_list):
            service_dict = json.loads(service_json)
            services.append(Service(**service_dict))
            
        return services

    def get_service_by_id(self, service_id: UUID) -> Optional[Service]:
        service_key = self._service_key(service_id)
        service_json = self.redis_client.get(service_key)
        if not service_json:
            return None
        service_dict = json.loads(service_json)
        return Service(**service_dict)

    def get_services_by_name(self, service_name: str) -> List[Service]:
        # This is inefficient and should be optimized in a real-world scenario
        # with secondary indexes, but is fine for this example.
        all_services = self.get_all_services()
        return [s for s in all_services if s.name == service_name]

    def update_heartbeat(self, service_id: UUID) -> Optional[Service]:
        service = self.get_service_by_id(service_id)
        if not service:
            return None
        
        service.last_heartbeat = datetime.now()
        service_key = self._service_key(service_id)
        service_json = json.dumps(service.model_dump(), default=json_serializer)
        self.redis_client.set(service_key, service_json)
        
        return service

    def get_all_services_for_health_check(self) -> List[Service]:
        return self.get_all_services()
