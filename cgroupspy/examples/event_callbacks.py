#!/usr/bin/env python3
"""
Complete examples of event callback system.

Shows how to attach monitoring, notifications, and custom logic
to system events with auto-detection of async/sync handlers.

Note: cgroupspy uses loguru for all logging (not standard logging module).
"""

import asyncio
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

# cgroupspy uses loguru for structured logging
from loguru import logger

from cgroupspy.supervisor import Event, EventType, SystemManager

# Configure loguru (optional - customize output format)
logger.remove()  # Remove default handler
logger.add(
    sys.stdout,
    format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level: <8}</level> | <cyan>{name}</cyan>:<cyan>{function}</cyan> - <level>{message}</level>",
    level="INFO",
)


# ============================================================================
# SYNC CALLBACKS (Simple, Immediate)
# ============================================================================


def log_all_events(event: Event):
    """Log all events with complete context."""
    logger.info(f"EVENT: {event.event_type.value} - {event.service_name}")
    logger.debug(f"  Context: {json.dumps(event.to_dict(), indent=2)}")


def notify_on_restart(event: Event):
    """Print notification when service restarts."""
    print(f"\n{'=' * 60}")
    print(f"🔄 SERVICE RESTARTED: {event.service_name}")
    print(f"{'=' * 60}")
    print(f"  Previous PID: {event.previous_pid}")
    print(f"  New PID: {event.pid}")
    print(f"  Previous runtime: {event.previous_runtime_seconds:.1f}s")
    print(f"  Reason: {event.reason}")
    print(f"  Restart count: {event.additional_context.get('restart_count', 'N/A')}")
    print(f"  Host: {event.hostname}")
    print(f"  cgroup: {event.cgroup_path}")
    print(f"  Memory: {event.memory_usage_mb:.0f}MB / {event.memory_limit_mb:.0f}MB")
    print(f"{'=' * 60}\n")


def alert_on_failure(event: Event):
    """Alert when service fails."""
    print(f"\n🚨 ALERT: {event.service_name} FAILED!")
    print(f"  Reason: {event.reason}")
    print(f"  Error: {event.error}")
    print(f"  PID: {event.previous_pid}")
    print(f"  Uptime: {event.uptime_seconds:.1f}s before failure")

    # In production: Send to PagerDuty, Slack, etc.


def track_resource_threshold(event: Event):
    """Track resource threshold violations."""
    print(f"\n⚠️  RESOURCE THRESHOLD: {event.service_name}")
    print(f"  {event.reason}")
    print(f"  Memory: {event.memory_usage_mb:.0f}MB / {event.memory_limit_mb:.0f}MB")


# ============================================================================
# ASYNC CALLBACKS (For I/O operations like HTTP requests)
# ============================================================================


async def send_to_slack(event: Event):
    """
    Send notification to Slack (async).

    Automatically runs in event loop - no blocking!
    """
    # Simulated async HTTP request
    await asyncio.sleep(0.1)  # Simulates network delay

    message = {
        "text": f"Service {event.service_name}: {event.event_type.value}",
        "attachments": [
            {
                "color": "danger" if "FAILED" in event.event_type.value else "good",
                "fields": [
                    {"title": "PID", "value": str(event.pid), "short": True},
                    {"title": "Host", "value": event.hostname, "short": True},
                    {
                        "title": "Memory",
                        "value": f"{event.memory_usage_mb:.0f}MB",
                        "short": True,
                    },
                    {"title": "Reason", "value": event.reason or "N/A", "short": True},
                ],
            }
        ],
    }

    # In production: await aiohttp.post('https://hooks.slack.com/...', json=message)
    logger.info(f"[SLACK] Would send: {message['text']}")


async def update_prometheus(event: Event):
    """
    Update Prometheus metrics (async).

    Pushes metrics to Prometheus pushgateway.
    """
    await asyncio.sleep(0.05)

    f"""
cgroupspy_service_restarts{{service="{event.service_name}"}} {event.additional_context.get("restart_count", 0)}
cgroupspy_service_uptime_seconds{{service="{event.service_name}"}} {event.uptime_seconds or 0}
cgroupspy_memory_usage_bytes{{service="{event.service_name}"}} {int((event.memory_usage_mb or 0) * 1024**2)}
"""

    # In production: await aiohttp.post('http://prometheus-pushgateway:9091/metrics/job/cgroupspy', data=metrics)
    logger.debug(f"[PROMETHEUS] Would push metrics for {event.service_name}")


async def trigger_pagerduty(event: Event):
    """
    Trigger PagerDuty incident on critical failures (async).
    """
    if event.event_type != EventType.SERVICE_FAILED:
        return

    await asyncio.sleep(0.1)

    # In production: await aiohttp.post('https://events.pagerduty.com/v2/enqueue', json=incident)
    logger.warning(f"[PAGERDUTY] Would trigger incident for {event.service_name}")


# ============================================================================
# CUSTOM LOGIC CALLBACKS
# ============================================================================


def auto_scale_on_restart(event: Event):
    """
    Auto-scale if service restarts too frequently.

    If a service keeps restarting, spawn additional instances.
    """
    if event.event_type != EventType.SERVICE_RESTARTED:
        return

    restart_count = event.additional_context.get("restart_count", 0)

    if restart_count > 3:
        logger.warning(
            f"{event.service_name} restarted {restart_count} times - considering scale-out"
        )
        # In production: Trigger auto-scaler to add instances


def circuit_breaker(event: Event):
    """
    Implement circuit breaker pattern.

    If service fails repeatedly, stop trying to restart it temporarily.
    """
    if event.event_type == EventType.SERVICE_FAILED:
        failure_count = event.additional_context.get("consecutive_failures", 0)

        if failure_count > 5:
            logger.error(
                f"Circuit breaker OPEN for {event.service_name} - too many failures"
            )
            # In production: Mark service as unhealthy in load balancer


def dependency_health_propagation(event: Event):
    """
    Propagate health status to dependent services.

    If a dependency fails health check, warn its dependents.
    """
    if event.event_type == EventType.HEALTH_CHECK_FAILED:
        logger.warning(
            f"{event.service_name} health check failed - may impact dependent services"
        )
        # In production: Check if dependents should be marked unhealthy too


# ============================================================================
# MONITORING INTEGRATION
# ============================================================================


class ComprehensiveMonitor:
    """Complete monitoring integration with events."""

    def __init__(self, manager: SystemManager):
        self.manager = manager
        self.event_history: list[Event] = []

        # Register all handlers
        self._register_handlers()

    def _register_handlers(self):
        """Register event handlers for comprehensive monitoring."""
        from cgroupspy.supervisor import EventBus

        bus = (
            self.manager.supervision.services[
                list(self.manager.supervision.services.keys())[0]
            ].event_bus
            if self.manager.supervision.services
            else EventBus()
        )

        # Log all events
        bus.on(EventType.SERVICE_STARTING, self.on_service_event)
        bus.on(EventType.SERVICE_STARTED, self.on_service_event)
        bus.on(EventType.SERVICE_STOPPED, self.on_service_event)
        bus.on(EventType.SERVICE_FAILED, self.on_service_event)
        bus.on(EventType.SERVICE_RESTARTING, self.on_restart)
        bus.on(EventType.SERVICE_RESTARTED, self.on_restart)
        bus.on(EventType.HEALTH_CHECK_FAILED, self.on_health_failure)
        bus.on(EventType.HEALTH_CHECK_PASSED, self.on_health_pass)

    def on_service_event(self, event: Event):
        """Handle any service event."""
        self.event_history.append(event)

        logger.info(
            f"{event.event_type.value}: {event.service_name} "
            f"(PID {event.pid}, uptime {event.uptime_seconds:.0f}s)"
        )

    def on_restart(self, event: Event):
        """Handle restart events with full context."""
        print(f"\n{'=' * 70}")
        print(f"🔄 RESTART EVENT: {event.service_name}")
        print(f"{'=' * 70}")
        print(f"  Event: {event.event_type.value}")
        print(
            f"  Timestamp: {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(event.timestamp))}"
        )
        print("\n  Process Information:")
        print(f"    Current PID: {event.pid}")
        print(f"    Previous PID: {event.previous_pid}")
        print(
            f"    Process started: {time.strftime('%H:%M:%S', time.localtime(event.start_time)) if event.start_time else 'N/A'}"
        )
        print(
            f"    Previous start: {time.strftime('%H:%M:%S', time.localtime(event.previous_start_time)) if event.previous_start_time else 'N/A'}"
        )
        print(
            f"    Current uptime: {event.uptime_seconds:.1f}s"
            if event.uptime_seconds
            else "    Current uptime: Starting..."
        )
        print(
            f"    Previous runtime: {event.previous_runtime_seconds:.1f}s"
            if event.previous_runtime_seconds
            else "    Previous runtime: N/A"
        )
        print("\n  Host Information:")
        print(f"    Hostname: {event.hostname}")
        print(f"    cgroup path: {event.cgroup_path}")
        print("\n  Resource Usage:")
        print(f"    CPU shares: {event.cpu_shares}")
        print(
            f"    Memory: {event.memory_usage_mb:.1f}MB / {event.memory_limit_mb:.0f}MB"
            if event.memory_usage_mb
            else "    Memory: N/A"
        )
        print("\n  Event Context:")
        print(f"    Reason: {event.reason}")
        for key, value in event.additional_context.items():
            print(f"    {key}: {value}")
        print(f"{'=' * 70}\n")

    def on_health_failure(self, event: Event):
        """Handle health check failures."""
        failures = event.additional_context.get("consecutive_failures", 0)
        logger.warning(
            f"Health check failed for {event.service_name} ({failures} consecutive failures)"
        )

    def on_health_pass(self, event: Event):
        """Handle health check passes."""
        logger.debug(f"Health check passed for {event.service_name}")

    def get_event_summary(self) -> dict:
        """Get summary of all events."""
        event_counts: dict[str, int] = {}

        for event in self.event_history:
            event_type = event.event_type.value
            event_counts[event_type] = event_counts.get(event_type, 0) + 1

        return {
            "total_events": len(self.event_history),
            "event_counts": event_counts,
            "recent_events": [e.to_dict() for e in self.event_history[-10:]],
        }


# ============================================================================
# MAIN EXAMPLE
# ============================================================================


def main():
    """
    Complete example with event callbacks.

    Shows:
    - Sync callbacks (immediate)
    - Async callbacks (non-blocking)
    - Custom monitoring logic
    - Integration with external systems
    """
    logger.info("Starting cgroupspy with event callbacks")

    # Create system manager
    manager = SystemManager(specs_dir=Path(__file__).parent / "services")

    # Load services
    manager.load_all_services()

    # Get shared event bus from first service
    if manager.supervision.services:
        event_bus = list(manager.supervision.services.values())[0].event_bus

        # Register SYNC handlers
        event_bus.on(EventType.SERVICE_RESTARTED, notify_on_restart)
        event_bus.on(EventType.SERVICE_FAILED, alert_on_failure)
        event_bus.on(EventType.RESOURCE_THRESHOLD, track_resource_threshold)

        # Register ASYNC handlers (automatically detected!)
        event_bus.on(EventType.SERVICE_FAILED, send_to_slack)
        event_bus.on(EventType.SERVICE_STARTED, update_prometheus)
        event_bus.on(EventType.SERVICE_FAILED, trigger_pagerduty)

        # Register custom logic
        event_bus.on(EventType.SERVICE_RESTARTED, auto_scale_on_restart)
        event_bus.on(EventType.SERVICE_FAILED, circuit_breaker)

        logger.info("Registered event handlers:")
        logger.info("  Sync: log_all, notify_restart, alert_failure, track_threshold")
        logger.info("  Async: slack, prometheus, pagerduty")
        logger.info("  Custom: auto_scale, circuit_breaker")

    # Start all services
    logger.info("\nStarting services...")
    results = manager.supervision.start_all(wait_for_health=True)

    for service, success in results.items():
        status = "✓" if success else "✗"
        logger.info(f"  {status} {service}")

    # Show system stats
    stats = manager.supervision.get_system_stats()
    logger.info(f"\nSystem: {stats['running']}/{stats['total_services']} running")

    # Monitor creates comprehensive monitoring
    monitor = ComprehensiveMonitor(manager)

    # Simulate some events
    logger.info("\nSimulating service lifecycle events...")

    time.sleep(2)

    # Trigger restart (will emit events with full context!)
    if "backend" in manager.supervision.services:
        logger.info("Triggering backend restart...")
        manager.restart_service("backend")

    time.sleep(2)

    # Show event summary
    summary = monitor.get_event_summary()
    print(f"\n{'=' * 60}")
    print("EVENT SUMMARY")
    print(f"{'=' * 60}")
    print(f"Total events: {summary['total_events']}")
    print("\nEvent counts:")
    for event_type, count in sorted(summary["event_counts"].items()):
        print(f"  {event_type}: {count}")

    print("\nRecent events (last 5):")
    for event_dict in summary["recent_events"][-5:]:
        print(f"  {event_dict['event_type']}: {event_dict['service_name']}")
        if event_dict["process"]["pid"]:
            print(f"    PID: {event_dict['process']['pid']}")
        if event_dict["context"]["reason"]:
            print(f"    Reason: {event_dict['context']['reason']}")

    print(f"{'=' * 60}\n")

    logger.info("Event system demonstration complete!")
    logger.info("In production, events would be sent to:")
    logger.info("  - Prometheus (metrics)")
    logger.info("  - Slack (notifications)")
    logger.info("  - PagerDuty (incidents)")
    logger.info("  - Custom logic (auto-scaling, circuit breakers)")


if __name__ == "__main__":
    main()
