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
DISCLAIMED. IN NO EVENT SHALL CLOUDSIGMA AG BE LIABLE FOR ANY
DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES
(INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES;
LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND
ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT
(INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS
SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
"""

from dataclasses import dataclass
from typing import ClassVar, Literal, Self


@dataclass(slots=True, frozen=True)
class DeviceAccess:
    """
    Immutable device access specification for cgroups devices controller.

    Represents device access permissions with type safety and efficient memory usage.

    Attributes:
        dev_type: Device type ('all', 'c' for char, 'b' for block)
        major: Device major number or '*' for wildcard
        minor: Device minor number or '*' for wildcard
        access: Access permissions bitmask (read=1, write=2, mknod=4)
    """

    # Class constants for device types
    TYPE_ALL: ClassVar[str] = "all"
    TYPE_CHAR: ClassVar[str] = "c"
    TYPE_BLOCK: ClassVar[str] = "b"

    # Access permission flags
    ACCESS_UNSPEC: ClassVar[int] = 0
    ACCESS_READ: ClassVar[int] = 1
    ACCESS_WRITE: ClassVar[int] = 2
    ACCESS_MKNOD: ClassVar[int] = 4

    # Instance fields
    dev_type: Literal["all", "c", "b"] = "all"
    major: int | Literal["*"] | str = "*"
    minor: int | Literal["*"] | str = "*"
    access: int | str = 7  # rwm by default (1 | 2 | 4), accepts "rwm" string format

    def __post_init__(self) -> None:
        """Validate and normalize access flags and device numbers."""
        # Normalize access flags if passed as string
        if isinstance(self.access, str):
            # Convert string like "rwm" to bitmask
            value = 0
            if "r" in self.access:
                value |= self.ACCESS_READ
            if "w" in self.access:
                value |= self.ACCESS_WRITE
            if "m" in self.access:
                value |= self.ACCESS_MKNOD
            # Use object.__setattr__ since we're frozen
            object.__setattr__(self, "access", value)

        # Normalize major/minor to int or "*"
        if (
            self.major is not None
            and self.major != "*"
            and not isinstance(self.major, int)
        ):
            object.__setattr__(self, "major", int(self.major))
        if (
            self.minor is not None
            and self.minor != "*"
            and not isinstance(self.minor, int)
        ):
            object.__setattr__(self, "minor", int(self.minor))

    @property
    def access_int(self) -> int:
        """Get access as integer (after normalization in __post_init__)."""
        assert isinstance(self.access, int), (
            "access should be normalized to int in __post_init__"
        )
        return self.access

    @property
    def can_read(self) -> bool:
        """Check if read access is permitted."""
        return bool(self.access_int & self.ACCESS_READ)

    @property
    def can_write(self) -> bool:
        """Check if write access is permitted."""
        return bool(self.access_int & self.ACCESS_WRITE)

    @property
    def can_mknod(self) -> bool:
        """Check if mknod (device node creation) is permitted."""
        return bool(self.access_int & self.ACCESS_MKNOD)

    @property
    def access_string(self) -> str:
        """
        Convert access bitmask to string representation.

        Returns:
            String like "rwm", "rw", "r", etc.
        """
        return "".join(
            [
                "r" if self.can_read else "",
                "w" if self.can_write else "",
                "m" if self.can_mknod else "",
            ]
        )

    def __str__(self) -> str:
        """Format as cgroup file format: 'c 1:3 rwm'"""
        return f"{self.dev_type} {self.major}:{self.minor} {self.access_string}"

    @classmethod
    def from_string(cls, value: str) -> Self:
        """
        Parse device access from cgroup file format.

        Args:
            value: String like "c 1:3 rwm" or "b *:* rwm"

        Returns:
            DeviceAccess instance

        Raises:
            ValueError: If format is invalid

        Examples:
            >>> DeviceAccess.from_string("c 1:3 rwm")
            DeviceAccess(dev_type='c', major=1, minor=3, access=7)
        """
        try:
            dev_type, major_minor, access_string = value.split()
            major_str, minor_str = major_minor.split(":")

            major: int | Literal["*"] = int(major_str) if major_str != "*" else "*"
            minor: int | Literal["*"] = int(minor_str) if minor_str != "*" else "*"

            # Convert access string to bitmask
            access_mode = 0
            for idx, char in enumerate("rwm"):
                if char in access_string:
                    access_mode |= 1 << idx

            return cls(dev_type, major, minor, access_mode)  # type: ignore[arg-type]
        except (ValueError, AttributeError) as e:
            raise ValueError(
                f"Invalid device access format: {value!r}. "
                f"Expected format: '[type] [major]:[minor] [access]'"
            ) from e


@dataclass(slots=True, frozen=True)
class DeviceThrottle:
    """
    Immutable device throttle specification for cgroups blkio controller.

    Represents I/O throttling limits with efficient memory usage.

    Attributes:
        limit: Throttle limit in bytes per second
        major: Device major number or '*' for wildcard
        minor: Device minor number or '*' for wildcard
    """

    limit: int
    major: int | Literal["*"] = "*"
    minor: int | Literal["*"] = "*"

    def __post_init__(self) -> None:
        """Normalize major/minor to int or '*'."""
        if (
            self.major is not None
            and self.major != "*"
            and not isinstance(self.major, int)
        ):
            object.__setattr__(self, "major", int(self.major))
        if (
            self.minor is not None
            and self.minor != "*"
            and not isinstance(self.minor, int)
        ):
            object.__setattr__(self, "minor", int(self.minor))
        if not isinstance(self.limit, int):
            object.__setattr__(self, "limit", int(self.limit))

    def __str__(self) -> str:
        """Format as cgroup file format: '8:0 1048576'"""
        return f"{self.major}:{self.minor} {self.limit}"

    @classmethod
    def from_string(cls, value: str) -> Self:
        """
        Parse device throttle from cgroup file format.

        Args:
            value: String like "8:0 1048576" (major:minor limit)

        Returns:
            DeviceThrottle instance

        Raises:
            ValueError: If format is invalid

        Examples:
            >>> DeviceThrottle.from_string("8:0 1048576")
            DeviceThrottle(limit=1048576, major=8, minor=0)
        """
        try:
            major_minor, limit_str = value.split()
            major_str, minor_str = major_minor.split(":")

            major: int | Literal["*"] = int(major_str) if major_str != "*" else "*"
            minor: int | Literal["*"] = int(minor_str) if minor_str != "*" else "*"

            return cls(int(limit_str), major, minor)
        except (ValueError, AttributeError) as e:
            raise ValueError(
                f"Invalid device throttle format: {value!r}. "
                f"Expected format: '[major]:[minor] [limit]'"
            ) from e
