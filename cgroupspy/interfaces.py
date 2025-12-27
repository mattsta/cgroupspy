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

from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any, Protocol, Self, TypeVar

from cgroupspy.contenttypes import DeviceAccess, DeviceThrottle

T = TypeVar("T")


class FileOwner(Protocol):
    """Protocol for objects that own cgroup files (e.g., Controller)."""

    def get_property(self, filename: str | Path) -> str:
        """Read a cgroup property file."""
        ...

    def set_property(self, filename: str | Path, value: str) -> int:
        """Write a cgroup property file."""
        ...


class BaseFileInterface[T]:
    """
    Base descriptor for cgroup file interfaces.

    Implements the descriptor protocol for reading/writing cgroup files
    with automatic type conversion.

    Type parameter T indicates the Python type this descriptor returns/accepts.
    """

    def __init__(
        self, filename: str | Path, readonly: bool = False, writeonly: bool = False
    ) -> None:
        if readonly and writeonly:
            raise ValueError("Interface cannot be both readonly and writeonly")

        self.filename = str(filename)
        self._readonly = readonly
        self._writeonly = writeonly

    @property
    def readonly(self) -> bool:
        """Check if this interface is readonly."""
        return self._readonly

    @property
    def writeonly(self) -> bool:
        """Check if this interface is writeonly."""
        return self._writeonly

    def __get__(self, instance: FileOwner | None, owner: type[object]) -> T | Self:
        if instance is None:
            return self
        if self.writeonly:
            raise AttributeError(f"Interface {self.filename} is writeonly")

        value = instance.get_property(self.filename)
        return self.sanitize_get(value)

    def __set__(self, instance: FileOwner, value: T) -> None:
        if self.readonly:
            raise AttributeError(f"Interface {self.filename} is readonly")

        sanitized = self.sanitize_set(value)
        if sanitized is not None:
            instance.set_property(self.filename, sanitized)

    def sanitize_get(self, value: str) -> T:
        """Override in subclasses to parse cgroup file content."""
        return value  # type: ignore[return-value]

    def sanitize_set(self, value: T) -> str | None:
        """Override in subclasses to format Python value for cgroup file."""
        return str(value)


class FlagFile(BaseFileInterface[bool]):
    """Descriptor for boolean flags (converts True/False to 1/0)."""

    def sanitize_get(self, value: str) -> bool:
        return bool(int(value))

    def sanitize_set(self, value: bool) -> str:
        return str(int(bool(value)))


class BitFieldFile(BaseFileInterface[list[bool]]):
    """
    Descriptor for bit field values.

    Example: '2' becomes [False, True, False, False, False, False, False, False]
    """

    def sanitize_get(self, value: str) -> list[bool]:
        v = int(value)
        # Calculate the length of the value in bits by converting to hex
        length = (len(hex(v)) - 2) * 4
        # Increase length to the next multiple of 8
        length += 7 - (length - 1) % 8
        return [bool((v >> i) & 1) for i in range(length)]

    def sanitize_set(self, value: Iterable[bool] | str | int) -> str:
        if isinstance(value, (str, int)):
            return str(int(value))
        # Convert iterable of bools to integer
        return str(sum((int(bool(bit)) << i) for i, bit in enumerate(value)))


class IntegerFile(BaseFileInterface[int | None]):
    """Descriptor for single integer values (-1 represents None)."""

    def sanitize_get(self, value: str) -> int | None:
        val = int(value)
        return None if val == -1 else val

    def sanitize_set(self, value: int | None) -> str:
        return str(-1 if value is None else int(value))


class DictFile(BaseFileInterface[dict[str, int]]):
    """Descriptor for dictionary files (key-value pairs)."""

    def sanitize_get(self, value: str) -> dict[str, int]:
        res: dict[str, int] = {}
        for line in value.strip().split("\n"):
            if not line.strip():
                continue
            key, val = line.split()
            res[key] = int(val)
        return res

    def sanitize_set(self, value: dict[str, int]) -> str:
        if not isinstance(value, dict):
            raise ValueError(f"Value {value!r} must be a dict")

        keys = sorted(value.keys())
        return "\n".join(f"{k} {value[k]}" for k in keys)


class ListFile(BaseFileInterface[list[str]]):
    """Descriptor for space-separated list files (readonly)."""

    def __init__(self, filename: str | Path) -> None:
        super().__init__(filename, readonly=True)

    def sanitize_get(self, value: str) -> list[str]:
        return value.split()


class IntegerListFile(BaseFileInterface[list[int]]):
    """Descriptor for space-separated integer lists."""

    def sanitize_get(self, value: str) -> list[int]:
        return [int(v) for v in value.split() if v.strip()]

    def sanitize_set(self, value: Sequence[int] | None) -> str:
        if value is None:
            return "-1"
        return " ".join(str(v) for v in value)


class CommaDashSetFile(BaseFileInterface[set[int]]):
    """
    Descriptor for comma-dash CPU/memory sets.

    Examples:
        '0-3,5,7-9' -> {0, 1, 2, 3, 5, 7, 8, 9}
        {0, 1, 2, 3} -> '0-3'
    """

    def sanitize_get(self, value: str) -> set[int]:
        """Parse '0-3,5,7-9' -> {0,1,2,3,5,7,8,9}"""
        elems: list[int] = []
        for group in value.strip().split(","):
            if not group.strip():
                continue
            if "-" in group:
                start, end = group.split("-", 1)
                elems.extend(range(int(start), int(end) + 1))
            else:
                elems.append(int(group))
        return set(elems)

    def sanitize_set(self, value: set[int] | Sequence[int] | str) -> str:
        """Convert set/list to comma-dash format with range compression."""
        if not value:
            return " "  # Empty set writes single space

        if isinstance(value, str):
            # Already formatted or pass-through
            return value.strip() or " "

        # Convert to sorted list
        sorted_vals = sorted(set(value))

        # Compress consecutive ranges
        ranges: list[str] = []
        i = 0
        while i < len(sorted_vals):
            start = sorted_vals[i]
            end = start

            # Find end of consecutive sequence
            while i + 1 < len(sorted_vals) and sorted_vals[i + 1] == end + 1:
                i += 1
                end = sorted_vals[i]

            # Format as single value or range
            if start == end:
                ranges.append(str(start))
            else:
                ranges.append(f"{start}-{end}")

            i += 1

        return ",".join(ranges)


class MultiLineIntegerFile(BaseFileInterface[list[int]]):
    """Descriptor for newline-separated integer lists."""

    def sanitize_get(self, value: str) -> list[int]:
        return [int(val) for val in value.strip().split("\n") if val.strip()]

    def sanitize_set(self, value: Sequence[int] | None) -> str:
        if value is None:
            return "-1"
        return "\n".join(str(x) for x in value)


class SplitValueFile(BaseFileInterface[str | int]):
    """
    Descriptor for files with positional values.

    Example: Getting int(10) for file with value 'Total 10'.
    """

    def __init__(
        self,
        filename: str | Path,
        position: int,
        restype: type[int] | type[str] | None = None,
        splitchar: str = " ",
        prefix: str = "Total",
    ) -> None:
        super().__init__(filename, readonly=True)
        self.position = position
        self.restype = restype
        self.splitchar = splitchar
        self.prefix = prefix

    def sanitize_get(self, value: str) -> str | int:
        parts = value.strip().split(self.splitchar)
        if self.position >= len(parts):
            raise ValueError(
                f"Position {self.position} out of range for value {value!r}"
            )
        res = parts[self.position]
        if self.restype and not isinstance(res, self.restype):
            return self.restype(res)
        return res

    def sanitize_set(self, value: str | int) -> str:
        return f"{self.prefix}{self.splitchar}{value}"


class TypedFile(BaseFileInterface[T]):
    """
    Descriptor for files with custom content types.

    Supports parsing and formatting using BaseContentType subclasses.
    """

    def __init__(
        self,
        filename: str | Path,
        contenttype: type[DeviceAccess] | type[DeviceThrottle] = DeviceAccess,
        readonly: bool = False,
        writeonly: bool = False,
        many: bool = False,
    ) -> None:
        self.contenttype = contenttype
        self.many = many
        super().__init__(filename, readonly=readonly, writeonly=writeonly)

    def sanitize_set(self, value: Any) -> str:
        if isinstance(value, self.contenttype):
            return str(value)

        if self.many:
            items: list[str] = []
            for entry in value:
                if isinstance(entry, str):
                    entry = entry.strip()
                    if not entry:
                        continue
                    items.append(str(self.contenttype.from_string(entry)))
                else:
                    items.append(str(entry))
            return "\n".join(items)
        else:
            if isinstance(value, str):
                return str(self.contenttype.from_string(value))
            return str(value)

    def sanitize_get(self, value: str) -> Any:
        if self.many:
            result: list[Any] = []
            for line in value.splitlines():
                line = line.strip()
                if not line:
                    continue
                result.append(self.contenttype.from_string(line))
            return result

        return self.contenttype.from_string(value)


class DictOrFlagFile(BaseFileInterface[dict[str, int] | bool]):
    """
    Descriptor that tries dict parsing first, falls back to flag.

    Used for cgroup files that can contain either format.
    """

    def __init__(
        self, filename: str | Path, readonly: bool = False, writeonly: bool = False
    ) -> None:
        super().__init__(filename, readonly=readonly, writeonly=writeonly)
        self._dict_interface = DictFile(filename)
        self._flag_interface = FlagFile(filename)

    def sanitize_get(self, value: str) -> dict[str, int] | bool:
        try:
            return self._dict_interface.sanitize_get(value)
        except (ValueError, AttributeError):
            return self._flag_interface.sanitize_get(value)

    def sanitize_set(self, value: dict[str, int] | bool) -> str:
        if isinstance(value, dict):
            return self._dict_interface.sanitize_set(value)
        else:
            return self._flag_interface.sanitize_set(value)
