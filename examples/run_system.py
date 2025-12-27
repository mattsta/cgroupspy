#!/usr/bin/env python3
"""
Example: Run complete system with supervision.

Loads all .toml service specs and manages them with:
- Automatic startup ordering (dependencies)
- Health checking
- Automatic restarts on failure
- Resource monitoring
- Graceful shutdown

Usage:
    sudo python3 examples/run_system.py
"""

import signal
import sys
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

# cgroupspy uses loguru for structured logging
from loguru import logger

from cgroupspy.supervisor import SystemManager

# Configure loguru
logger.remove()  # Remove default handler
logger.add(
    sys.stdout,
    format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> [<level>{level}</level>] <level>{message}</level>",
    level="INFO",
)


def main():
    """Main entry point."""
    # Check if running as root
    import os

    if os.geteuid() != 0:
        logger.error("This script must be run as root (for cgroup operations)")
        logger.info("Try: sudo python3 examples/run_system.py")
        sys.exit(1)

    # Create system manager
    specs_dir = Path(__file__).parent / "services"
    manager = SystemManager(specs_dir=specs_dir)

    logger.info("=" * 60)
    logger.info("cgroupspy System Manager - systemd replacement")
    logger.info("=" * 60)

    # Load all service specs
    logger.info(f"Loading services from {specs_dir}")
    manager.load_all_services()

    # Show loaded services
    logger.info("\nLoaded services:")
    for name, service in manager.supervision.services.items():
        spec = service.spec
        logger.info(f"  {name}:")
        logger.info(f"    Command: {' '.join(spec.command)}")
        logger.info(
            f"    CPU: {spec.cpu_shares} shares, {spec.cpu_quota_percent}% quota"
        )
        logger.info(f"    Memory: {spec.memory_limit_mb}MB")
        logger.info(
            f"    Disk I/O: {spec.disk_read_mb_s}MB/s read, {spec.disk_write_mb_s}MB/s write"
        )
        logger.info(f"    Restart: {spec.restart_policy}")
        if spec.depends_on:
            logger.info(f"    Depends: {', '.join(spec.depends_on)}")

    # Setup signal handlers
    def shutdown_handler(signum, frame):
        logger.info("\nReceived shutdown signal - stopping all services")
        manager.stop_all()
        sys.exit(0)

    signal.signal(signal.SIGINT, shutdown_handler)
    signal.signal(signal.SIGTERM, shutdown_handler)

    # Start critical services first
    logger.info("\n" + "=" * 60)
    logger.info("Starting services (dependency order)")
    logger.info("=" * 60)

    # Start in dependency order
    start_order = ["cache", "database", "backend", "worker", "nginx"]

    for service_name in start_order:
        if service_name in manager.supervision.services:
            logger.info(f"\nStarting {service_name}...")
            success = manager.start_service(service_name)
            if success:
                logger.info(f"✓ {service_name} started")
            else:
                logger.error(f"✗ {service_name} failed to start")

            # Show stats
            stats = manager.status(service_name)
            if stats:
                logger.info(f"  State: {stats['state']}")
                logger.info(f"  PID: {stats.get('pid', 'N/A')}")
                if stats.get("memory_usage_mb"):
                    logger.info(
                        f"  Memory: {stats['memory_usage_mb']:.1f}MB / "
                        f"{stats['memory_limit_mb']:.0f}MB"
                    )

    # Show system status
    logger.info("\n" + "=" * 60)
    logger.info("System Status")
    logger.info("=" * 60)

    all_stats = manager.status()
    for name, stats in all_stats.items():
        logger.info(f"\n{name}:")
        logger.info(f"  State: {stats['state']}")
        logger.info(f"  PID: {stats.get('pid', 'Not running')}")
        logger.info(f"  Restarts: {stats['restart_count']}")
        if stats.get("cpu_shares"):
            logger.info(f"  CPU: {stats['cpu_shares']} shares")
        if stats.get("memory_usage_mb") is not None:
            logger.info(
                f"  Memory: {stats['memory_usage_mb']:.1f}MB / "
                f"{stats.get('memory_limit_mb', 0):.0f}MB"
            )

    # Run supervision loop
    logger.info("\n" + "=" * 60)
    logger.info("Supervision active - monitoring services")
    logger.info("Press Ctrl+C to shutdown")
    logger.info("=" * 60)

    manager.run()


if __name__ == "__main__":
    main()
