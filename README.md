# Python Service Registry

A simple service registry implemented with FastAPI, featuring a real-time web UI, swappable backends, and a client library.

## Features

*   **Service Registration**: Register a new service, optionally with custom metadata, group, and tags.
*   **Service Deregistration**: Remove a service from the registry.
*   **Service Discovery**: Find and list registered services via a REST API, including filtering by group and tags.
*   **Basic Health Checking**: Automatic removal of inactive services.
*   **Real-time UI**: A web dashboard that subscribes to service updates via WebSockets.
*   **Pluggable Storage**: Supports both in-memory and Redis storage backends.
*   **Python Client Library**: A `service_registry/client.py` module provides a simple async client for interacting with the registry.

## Web UI

A simple web interface is available to monitor the service registry in real-time. Once the application is running, open your web browser to:

`http://127.0.0.1:8000`

## Python Client Library

The `service_registry/client.py` module provides an easy-to-use asynchronous client for your services to communicate with the registry.

### Example Usage

Here is how a service can use the client to register itself and automatically send heartbeats.

```python
import asyncio
from service_registry.client import RegistryClient # Updated import

async def main():
    # Initialize the client
    client = RegistryClient("http://localhost:8000")

    try:
        # Register the service and start the background heartbeat task
        my_service = await client.register_and_heartbeat(
            name="my-awesome-app",
            host="127.0.0.1",
            port=8081,
            group="web-apps",
            tags=["production", "v2"],
            metadata={"owner": "my-team"}
        )
        print(f"Service '{my_service.name}' is registered and heartbeating.")
        
        # Your application's main logic would run here
        # For this example, we'll just wait
        await asyncio.sleep(60)

    finally:
        # Cleanly deregister and shut down the client
        if 'my_service' in locals() and my_service:
            print("Deregistering service...")
            await client.deregister_service(my_service.service_id)
        
        print("Closing client...")
        await client.close()

if __name__ == "__main__":
    asyncio.run(main())
```

### Discovering Other Services

The client can also be used to discover other services registered with the registry.

```python
# Find all services in the 'backend-services' group with the 'critical' tag
critical_backends = await client.get_services(
    group="backend-services", 
    tags=["critical"]
)
for service in critical_backends:
    print(f"Found critical backend: {service.name} at {service.host}:{service.port}")
```

## Health Check Mechanism

The service registry uses a passive, heartbeat-based health check system to ensure the list of services is up-to-date.
For a detailed discussion of this choice, see the [Architectural Tradeoffs](./TRADEOFFS.md) document.

## Configuration

The application can be configured using environment variables:

*   `STORAGE_TYPE`: Specifies the storage backend to use.
    *   `inmemory` (default): Stores data in a dictionary that is lost on restart.
    *   `redis`: Uses a Redis server for persistence.
*   `REDIS_HOST`: The hostname of the Redis server (defaults to `localhost`).
*   `REDIS_PORT`: The port of the Redis server (defaults to `6379`).

## API Endpoints
(Details omitted for brevity, see `/docs` for the full interactive API)

## Requirements

*   Python 3.x
*   `httpx` (for the client library)
*   `redis` (if using the Redis storage backend)

## Setup and Operating Instructions

### Running Locally (with In-Memory Storage)

1.  **Install dependencies**:
    ```bash
    pip install -r requirements.txt
    ```
2.  **Run the application**:
    ```bash
    uvicorn service_registry.main:app --reload # Updated command
    ```

### Running with Docker Compose (Recommended for Redis)

This is the easiest way to run the service registry with a persistent Redis backend.

1.  **Prerequisites**: Docker and Docker Compose installed.
2.  **Run**: `docker-compose up --build`
    This will build the image and start both the service registry and a Redis container.

---

Once the application is running, you can access it:

*   **Web UI**: `http://127.0.0.1:8000`
*   **API Documentation**: `http://127.0.0.1:8000/docs`

## Next Steps and Future Enhancements

This project serves as a strong foundation for a real-world service registry. For a detailed breakdown of potential next steps and more advanced features that could be implemented, please see the [Future Enhancements](./FUTURE_ENHANCEMENTS.md) document.
