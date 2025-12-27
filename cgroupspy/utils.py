"""
Copyright (c) 2014-2025, CloudSigma AG
All rights reserved.

Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions are met:
    * Redistributions of source code must retain the above copyright
      notice, this list of conditions and the following disclaimer.
    * Redistributions in binary form must reproduce the above copyright
      notice, this list of conditions and the following disclaimer in the
      documentation and/or other materials provided with the distribution.
    * Neither the name of the CloudSigma AG nor the
      names of its contributors may be used to endorse or promote products
      derived from this software without specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS" AND
ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED
WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
DISCLAIMED. IN NO EVENT SHALL CloudSigma AG BE LIABLE FOR ANY
DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES
(INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES;
LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND
ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT
(INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS
SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
"""

from collections.abc import Generator
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from cgroupspy.nodes import Node, NodeControlGroup


def walk_tree(root: "Node | NodeControlGroup") -> Generator["Node | NodeControlGroup"]:
    """
    Pre-order depth-first tree traversal.

    Yields the root node first, then recursively yields all children.

    Args:
        root: The root node to start traversal from

    Yields:
        Nodes in pre-order (parent before children)
    """
    yield root

    for child in root.children:
        yield from walk_tree(child)


def walk_up_tree(
    root: "Node | NodeControlGroup",
) -> Generator["Node | NodeControlGroup"]:
    """
    Post-order depth-first tree traversal.

    Yields all children first, then the root node.

    Args:
        root: The root node to start traversal from

    Yields:
        Nodes in post-order (children before parent)
    """
    for child in root.children:
        yield from walk_up_tree(child)

    yield root


def split_path_components(path: str | Path) -> list[str]:
    """
    Split a path into its component parts.

    Handles trailing slashes and root path normalization.

    Args:
        path: Path to split (str or pathlib.Path)

    Returns:
        List of path components, excluding root "/"

    Examples:
        >>> split_path_components("/sys/fs/cgroup/")
        ['sys', 'fs', 'cgroup']
        >>> split_path_components("memory/mygroup")
        ['memory', 'mygroup']
    """
    p = Path(path) if isinstance(path, str) else path

    # Get parts, filtering out root "/"
    return [part for part in p.parts if part != "/"]


def get_available_controllers() -> dict[str, dict[str, int]]:
    """
    Parse /proc/cgroups to get available controllers.

    Returns:
        Dict mapping controller name to info dict with keys:
            - hierarchy: Hierarchy ID (0 if not mounted or v2)
            - num_cgroups: Number of cgroups using this controller
            - enabled: 1 if enabled, 0 if disabled

    Example:
        >>> controllers = get_available_controllers()
        >>> print(controllers['memory'])
        {'hierarchy': 3, 'num_cgroups': 42, 'enabled': 1}

    Note:
        Requires Linux /proc/cgroups file
    """
    controllers = {}

    try:
        proc_cgroups = Path("/proc/cgroups")
        if not proc_cgroups.exists():
            return controllers

        lines = proc_cgroups.read_text().strip().split("\n")

        for line in lines:
            if line.startswith("#"):
                continue  # Skip header

            parts = line.split()
            if len(parts) >= 4:
                name = parts[0]
                controllers[name] = {
                    "hierarchy": int(parts[1]),
                    "num_cgroups": int(parts[2]),
                    "enabled": int(parts[3]),
                }

    except (FileNotFoundError, PermissionError, ValueError):
        # /proc/cgroups not available or not readable
        pass

    return controllers


def get_process_cgroups(pid: int) -> dict[str, str]:
    """
    Parse /proc/PID/cgroup to get process cgroup membership.

    Args:
        pid: Process ID to query

    Returns:
        Dict mapping controller name (or "unified" for v2) to cgroup path

    Example:
        >>> cgroups = get_process_cgroups(1234)
        >>> print(cgroups)
        {'memory': '/user.slice/user-1000.slice',
         'cpu': '/user.slice/user-1000.slice',
         'unified': '/user.slice/user-1000.slice/session-1.scope'}

    Note:
        For v2 unified hierarchy, controller name will be empty string or "unified"
    """
    cgroups = {}

    try:
        proc_cgroup = Path(f"/proc/{pid}/cgroup")
        if not proc_cgroup.exists():
            return cgroups

        lines = proc_cgroup.read_text().strip().split("\n")

        for line in lines:
            parts = line.split(":", 2)
            if len(parts) == 3:
                hierarchy_id = parts[0]
                controller_list = parts[1]
                cgroup_path = parts[2]

                # v2 unified hierarchy has empty controller list
                if hierarchy_id == "0" and not controller_list:
                    cgroups["unified"] = cgroup_path
                elif controller_list:
                    # v1: Can have multiple controllers comma-separated
                    for controller in controller_list.split(","):
                        cgroups[controller] = cgroup_path

    except (FileNotFoundError, PermissionError, ValueError):
        # /proc/PID/cgroup not available
        pass

    return cgroups


def get_current_process_cgroups() -> dict[str, str]:
    """
    Get cgroup membership for the current process.

    Returns:
        Dict mapping controller name to cgroup path

    Example:
        >>> cgroups = get_current_process_cgroups()
        >>> print(cgroups['memory'])
        '/user.slice/user-1000.slice'
    """
    import os

    return get_process_cgroups(os.getpid())
