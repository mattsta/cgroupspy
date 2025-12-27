"""
cgroupspy - Python library for managing Linux cgroups v1 and v2.

Copyright (c) 2014-2025, CloudSigma AG
Licensed under BSD-3-Clause

This library provides a pythonic way to manage and represent cgroups.
It provides interfaces that convert python objects to cgroups compatible
strings and vice versa.

Supports both cgroups v1 (multi-hierarchy) and v2 (unified hierarchy).
"""

from cgroupspy.contenttypes import DeviceAccess, DeviceThrottle
from cgroupspy.controllers import (
    BlkIOController,
    Controller,
    CpuAcctController,
    CpuController,
    CpuSetController,
    DevicesController,
    FreezerController,
    MemoryController,
    NetClsController,
    NetPrioController,
    PidsController,
)
from cgroupspy.nodes import Node, NodeControlGroup, NodeVM
from cgroupspy.supervisor import (
    ContainerSpec,
    Event,
    EventBus,
    EventType,
    ProcessState,
    RestartPolicy,
    SupervisedProcess,
    SupervisionTree,
    SystemManager,
)
from cgroupspy.trees import BaseTree, GroupedTree, Tree, VMTree
from cgroupspy.utils import (
    get_available_controllers,
    get_current_process_cgroups,
    get_process_cgroups,
)

__version__ = "0.3.0"
__all__ = [
    # Public API - Tree classes
    "Tree",
    "GroupedTree",
    "VMTree",
    "BaseTree",
    # Node classes
    "Node",
    "NodeControlGroup",
    "NodeVM",
    # Controllers
    "Controller",
    "CpuController",
    "CpuAcctController",
    "CpuSetController",
    "MemoryController",
    "DevicesController",
    "BlkIOController",
    "NetClsController",
    "NetPrioController",
    "PidsController",
    "FreezerController",
    # Content types
    "DeviceAccess",
    "DeviceThrottle",
    # Supervisor classes
    "ContainerSpec",
    "Event",
    "EventBus",
    "EventType",
    "ProcessState",
    "RestartPolicy",
    "SupervisedProcess",
    "SupervisionTree",
    "SystemManager",
    # Utility functions
    "get_available_controllers",
    "get_process_cgroups",
    "get_current_process_cgroups",
    # Version
    "__version__",
]
