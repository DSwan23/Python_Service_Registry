# Architectural Tradeoffs

This document outlines key architectural decisions made during the development of the service registry and the tradeoffs involved.

## Health Check Mechanism: Passive vs. Active

The registry needs to know whether registered services are healthy and available. There are two primary architectural patterns for this: the passive heartbeat model and the active polling model. We have implemented the **passive heartbeat model**.

---

### 1. Passive Health Checks (The Current Model: Services Send Heartbeats)

In this model, the responsibility is on the services. Each service must periodically send a "heartbeat" signal to the registry to indicate it is still alive.

*   **How It Works**:
    1.  A service registers and receives a unique ID.
    2.  The service runs a background task to periodically send a `PUT` request to the registry's `/heartbeat/{service_id}` endpoint.
    3.  The registry maintains a `last_heartbeat` timestamp for each service.
    4.  If the registry's background worker notices that a service's timestamp has not been updated within a predefined timeout period (e.g., 30 seconds), it assumes the service is unhealthy and removes it from the registry.

*   **Pros**:
    *   **Highly Scalable for the Registry**: The registry's workload is low and constant, regardless of the number of services. It primarily listens for incoming traffic and doesn't need to initiate thousands of outbound connections. This makes the registry itself lightweight and efficient.
    *   **Network Simplicity**: In most network topologies (especially with cloud environments, NAT, and firewalls), allowing services to make outbound calls to a central registry is far simpler and more reliable than configuring the network to allow the registry to make inbound calls to every single service.
    *   **Low Latency Detection**: Failure detection can be very fast. If you set a 10-second timeout, you know within 10 seconds of the *last expected heartbeat* that a service is likely down.

*   **Cons**:
    *   **Incomplete Health Picture**: This is the most significant drawback. A heartbeat only proves that the service process is running and has network connectivity to the registry. It does **not** guarantee the service is actually functional. For example, a service could be successfully sending heartbeats while its database connection is broken and all of its own API endpoints are returning errors.
    *   **Couples Services to the Registry**: Every service needs to contain logic for scheduling and sending heartbeats. While often minimal, this adds a small amount of boilerplate code and a direct dependency on the registry's API.

### 2. Active Health Checks (Registry Polls the Services)

In this model, the responsibility is on the registry. It periodically initiates a connection to each service and calls a specific health endpoint (like the `health_check_url` field we have in our data model) to check its status.

*   **How It Works**:
    1.  A service registers with its location and a specific health check endpoint (e.g., `/health`).
    2.  The registry's background worker iterates through all services.
    3.  For each service, it makes an HTTP request (e.g., `GET /health`).
    4.  If the service responds with a success status code (e.g., 200 OK) within a timeout, it is considered healthy. If it fails to respond or returns an error code, the registry marks it as unhealthy.

*   **Pros**:
    *   **More Accurate Health Status**: This is the biggest advantage. A service's `/health` endpoint can be designed to run a "deep" check on its own critical dependencies (databases, other APIs, etc.) before returning a healthy status. This gives a much more reliable signal of whether the service is truly functional.
    *   **Centralized Control**: The entire health check logic (frequency, timeouts, retry policies) is managed in one place—the registry. Changes can be made without needing to redeploy every service.
    *   **Simpler Services**: Services only need to provide a simple health check endpoint. They don't need to manage any background scheduling or heartbeat logic.

*   **Cons**:
    *   **Scalability Challenges for the Registry**: The registry's workload and resource consumption increase linearly with the number of services. Polling thousands of services every few seconds can become a major performance bottleneck for the registry itself.
    *   **Network Complexity**: The registry must be able to establish a direct network connection *to* every single registered service. This can be very difficult in environments with strict firewalls, private subnets, container networking (e.g., Docker, Kubernetes), or service meshes.

### Conclusion

The **passive heartbeat model** was chosen for this implementation primarily because it is more scalable and operationally simpler from the registry's perspective. It is a common pattern for large-scale, distributed systems where the performance of the central registry is critical.

The downside is the lower fidelity of the health signal. To mitigate this, a hybrid approach could be adopted in the future:
*   Continue with frequent heartbeats for basic "liveness" checks.
*   Implement an optional, less frequent active poll from the registry to perform a "deep" health check for services that provide a `health_check_url`.

### Further Reading

For more in-depth discussion on this topic, see the following resources:

*   **Microsoft Azure Documentation**: [Health Endpoint Monitoring pattern](https://learn.microsoft.com/en-us/azure/architecture/patterns/health-endpoint-monitoring) - A comprehensive overview of the active polling pattern and its implementation considerations.
*   **Microservices.io**: [Health Check API](https://microservices.io/patterns/observability/health-check-api.html) - Describes the pattern of exposing a health check API endpoint, which is the foundation of the active polling model.
*   **Arpit Bhayani's Blog**: [Heartbeats in Distributed Systems](https://arpitbhayani.me/blogs/heartbeats-in-distributed-systems) - A clear, illustrated explanation of the heartbeat mechanism (passive model) and its use in distributed systems.
