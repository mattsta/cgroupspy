"""
Tests for cgroupspy.contenttypes module.

Tests dataclass-based content types (DeviceAccess, DeviceThrottle).
"""

import pytest

from cgroupspy.contenttypes import DeviceAccess, DeviceThrottle


class TestDeviceAccess:
    """Tests for DeviceAccess dataclass."""

    def test_immutability(self):
        """DeviceAccess should be frozen (immutable)."""
        device = DeviceAccess("c", 1, 3, 7)

        with pytest.raises(AttributeError):
            device.dev_type = "b"  # type: ignore[misc]

        with pytest.raises(AttributeError):
            device.major = 2  # type: ignore[misc]

    def test_defaults(self):
        """Test default values."""
        device = DeviceAccess()

        assert device.dev_type == "all"
        assert device.major == "*"
        assert device.minor == "*"
        assert device.access == 7  # rwm

    def test_explicit_values(self):
        """Test explicit initialization."""
        device = DeviceAccess("c", 1, 3, 5)  # rw only

        assert device.dev_type == "c"
        assert device.major == 1
        assert device.minor == 3
        assert device.access == 5

    def test_string_access_conversion(self):
        """Test string access flags converted to bitmask."""
        device = DeviceAccess("c", 1, 3, "rwm")  # type: ignore[arg-type]

        assert device.access == 7
        assert device.can_read
        assert device.can_write
        assert device.can_mknod

    def test_can_read_property(self):
        """Test can_read property."""
        device_rwm = DeviceAccess("c", 1, 3, 7)
        assert device_rwm.can_read

        device_wm = DeviceAccess("c", 1, 3, 6)
        assert not device_wm.can_read

    def test_can_write_property(self):
        """Test can_write property."""
        device_rwm = DeviceAccess("c", 1, 3, 7)
        assert device_rwm.can_write

        device_rw = DeviceAccess("c", 1, 3, 3)  # 3 = read(1) + write(2)
        assert device_rw.can_write

        device_r = DeviceAccess("c", 1, 3, 1)
        assert not device_r.can_write

    def test_can_mknod_property(self):
        """Test can_mknod property."""
        device_rwm = DeviceAccess("c", 1, 3, 7)
        assert device_rwm.can_mknod

        device_rw = DeviceAccess("c", 1, 3, 3)
        assert not device_rw.can_mknod

    def test_access_string_property(self):
        """Test access_string property returns correct string."""
        tests = [
            (7, "rwm"),
            (6, "wm"),
            (5, "rm"),
            (4, "m"),
            (3, "rw"),
            (2, "w"),
            (1, "r"),
            (0, ""),
        ]

        for access, expected in tests:
            device = DeviceAccess("c", 1, 3, access)
            assert device.access_string == expected

    def test_str_formatting(self):
        """Test __str__ produces correct cgroup format."""
        device = DeviceAccess("c", 1, 3, 7)
        assert str(device) == "c 1:3 rwm"

        device2 = DeviceAccess("b", 8, 0, 3)
        assert str(device2) == "b 8:0 rw"

        device3 = DeviceAccess("all", "*", "*", 7)
        assert str(device3) == "all *:* rwm"

    def test_from_string_parsing(self):
        """Test from_string class method."""
        device = DeviceAccess.from_string("c 1:3 rwm")

        assert device.dev_type == "c"
        assert device.major == 1
        assert device.minor == 3
        assert device.access == 7

    def test_from_string_wildcards(self):
        """Test from_string with wildcard major/minor."""
        device = DeviceAccess.from_string("a *:* rwm")

        assert device.dev_type == "a"
        assert device.major == "*"
        assert device.minor == "*"
        assert device.access == 7

    def test_from_string_partial_access(self):
        """Test from_string with partial access."""
        device_rw = DeviceAccess.from_string("b 8:0 rw")
        assert device_rw.access == 3
        assert device_rw.access_string == "rw"

        device_r = DeviceAccess.from_string("c 1:1 r")
        assert device_r.access == 1
        assert device_r.access_string == "r"

    def test_from_string_invalid_format(self):
        """Test from_string raises ValueError for invalid format."""
        with pytest.raises(ValueError, match="Invalid device access format"):
            DeviceAccess.from_string("invalid")

        with pytest.raises(ValueError, match="Invalid device access format"):
            DeviceAccess.from_string("c 1:3")  # Missing access

        with pytest.raises(ValueError, match="Invalid device access format"):
            DeviceAccess.from_string("c 1 rwm")  # Missing colon

    def test_equality(self):
        """Test dataclass equality."""
        dev1 = DeviceAccess("c", 1, 3, 7)
        dev2 = DeviceAccess("c", 1, 3, 7)
        dev3 = DeviceAccess("c", 1, 4, 7)

        assert dev1 == dev2
        assert dev1 != dev3

    def test_roundtrip(self):
        """Test str() and from_string() roundtrip."""
        original = DeviceAccess("b", 8, 16, 3)
        serialized = str(original)
        deserialized = DeviceAccess.from_string(serialized)

        assert original == deserialized


class TestDeviceThrottle:
    """Tests for DeviceThrottle dataclass."""

    def test_immutability(self):
        """DeviceThrottle should be frozen (immutable)."""
        throttle = DeviceThrottle(1048576, 8, 0)

        with pytest.raises(AttributeError):
            throttle.limit = 2097152  # type: ignore[misc]

        with pytest.raises(AttributeError):
            throttle.major = 9  # type: ignore[misc]

    def test_explicit_values(self):
        """Test explicit initialization."""
        throttle = DeviceThrottle(1048576, 8, 0)

        assert throttle.limit == 1048576
        assert throttle.major == 8
        assert throttle.minor == 0

    def test_defaults(self):
        """Test default values for major/minor."""
        throttle = DeviceThrottle(1048576)

        assert throttle.limit == 1048576
        assert throttle.major == "*"
        assert throttle.minor == "*"

    def test_wildcard_major_minor(self):
        """Test wildcard major/minor values."""
        throttle = DeviceThrottle(1048576, "*", "*")

        assert throttle.major == "*"
        assert throttle.minor == "*"

    def test_str_formatting(self):
        """Test __str__ produces correct cgroup format."""
        throttle = DeviceThrottle(1048576, 8, 0)
        assert str(throttle) == "8:0 1048576"

        throttle2 = DeviceThrottle(2097152, "*", "*")
        assert str(throttle2) == "*:* 2097152"

    def test_from_string_parsing(self):
        """Test from_string class method."""
        throttle = DeviceThrottle.from_string("8:0 1048576")

        assert throttle.limit == 1048576
        assert throttle.major == 8
        assert throttle.minor == 0

    def test_from_string_wildcards(self):
        """Test from_string with wildcards."""
        throttle = DeviceThrottle.from_string("*:* 1048576")

        assert throttle.limit == 1048576
        assert throttle.major == "*"
        assert throttle.minor == "*"

    def test_from_string_invalid_format(self):
        """Test from_string raises ValueError for invalid format."""
        with pytest.raises(ValueError, match="Invalid device throttle format"):
            DeviceThrottle.from_string("invalid")

        with pytest.raises(ValueError, match="Invalid device throttle format"):
            DeviceThrottle.from_string("8:0")  # Missing limit

        with pytest.raises(ValueError, match="Invalid device throttle format"):
            DeviceThrottle.from_string("8 1048576")  # Missing colon

    def test_equality(self):
        """Test dataclass equality."""
        t1 = DeviceThrottle(1048576, 8, 0)
        t2 = DeviceThrottle(1048576, 8, 0)
        t3 = DeviceThrottle(2097152, 8, 0)

        assert t1 == t2
        assert t1 != t3

    def test_roundtrip(self):
        """Test str() and from_string() roundtrip."""
        original = DeviceThrottle(1048576, 8, 16)
        serialized = str(original)
        deserialized = DeviceThrottle.from_string(serialized)

        assert original == deserialized

    def test_repr(self):
        """Test __repr__ is useful."""
        throttle = DeviceThrottle(1048576, 8, 0)
        repr_str = repr(throttle)

        assert "DeviceThrottle" in repr_str
        assert "1048576" in repr_str


class TestDeviceAccessAdvanced:
    """Advanced tests for DeviceAccess edge cases and integration scenarios."""

    def test_class_constants(self):
        """Test class-level constants are accessible."""
        assert DeviceAccess.TYPE_ALL == "all"
        assert DeviceAccess.TYPE_CHAR == "c"
        assert DeviceAccess.TYPE_BLOCK == "b"
        assert DeviceAccess.ACCESS_UNSPEC == 0
        assert DeviceAccess.ACCESS_READ == 1
        assert DeviceAccess.ACCESS_WRITE == 2
        assert DeviceAccess.ACCESS_MKNOD == 4

    def test_access_int_property(self):
        """Test access_int property returns integer."""
        device = DeviceAccess("c", 1, 3, 7)
        assert device.access_int == 7
        assert isinstance(device.access_int, int)

    def test_hash_for_dict_key(self):
        """Test DeviceAccess can be used as dict key (is hashable)."""
        device1 = DeviceAccess("c", 1, 3, 7)
        device2 = DeviceAccess("c", 1, 3, 7)
        device3 = DeviceAccess("b", 8, 0, 3)

        device_dict = {device1: "null", device3: "sda"}
        assert device_dict[device2] == "null"  # Same hash as device1

    def test_string_access_partial_permissions(self):
        """Test string access with various permission combinations."""
        device_r = DeviceAccess(access="r")
        assert device_r.access == 1
        assert device_r.can_read
        assert not device_r.can_write
        assert not device_r.can_mknod

        device_m = DeviceAccess(access="m")
        assert device_m.access == 4
        assert not device_m.can_read
        assert not device_m.can_write
        assert device_m.can_mknod

        device_wm = DeviceAccess(access="wm")
        assert device_wm.access == 6
        assert not device_wm.can_read
        assert device_wm.can_write
        assert device_wm.can_mknod

    def test_major_minor_normalization_from_string(self):
        """Test major/minor are normalized to int when passed as string."""
        device = DeviceAccess("c", "1", "3", 7)  # type: ignore[arg-type]
        assert device.major == 1
        assert device.minor == 3
        assert isinstance(device.major, int)
        assert isinstance(device.minor, int)

    def test_from_string_block_device(self):
        """Test parsing block device access."""
        device = DeviceAccess.from_string("b 8:16 rw")
        assert device.dev_type == "b"
        assert device.major == 8
        assert device.minor == 16
        assert device.access == 3

    def test_frozen_prevents_modification(self):
        """Test that frozen dataclass prevents modification."""
        device = DeviceAccess("c", 1, 3, 7)
        # Frozen dataclass prevents modifications
        with pytest.raises((AttributeError, TypeError)):
            device.dev_type = "b"  # type: ignore[misc]

    def test_frozen_immutable_fields(self):
        """Test all fields are immutable."""
        device = DeviceAccess("c", 1, 3, 7)

        with pytest.raises(AttributeError):
            device.dev_type = "b"  # type: ignore[misc]
        with pytest.raises(AttributeError):
            device.major = 2  # type: ignore[misc]
        with pytest.raises(AttributeError):
            device.minor = 4  # type: ignore[misc]
        with pytest.raises(AttributeError):
            device.access = 0  # type: ignore[misc]

    def test_common_device_patterns(self):
        """Test common device access patterns."""
        # /dev/null (character device 1:3)
        null_device = DeviceAccess.from_string("c 1:3 rwm")
        assert null_device.dev_type == "c"
        assert null_device.major == 1
        assert null_device.minor == 3

        # /dev/zero (character device 1:5)
        zero_device = DeviceAccess.from_string("c 1:5 rwm")
        assert zero_device.major == 1
        assert zero_device.minor == 5

        # /dev/random (character device 1:8)
        random_device = DeviceAccess.from_string("c 1:8 rm")
        assert random_device.major == 1
        assert random_device.minor == 8
        assert not random_device.can_write

        # Block device (like /dev/sda)
        sda_device = DeviceAccess.from_string("b 8:0 rw")
        assert sda_device.dev_type == "b"
        assert sda_device.major == 8

    def test_empty_access_string(self):
        """Test access string with no permissions."""
        device = DeviceAccess("c", 1, 3, 0)
        assert device.access_string == ""
        assert not device.can_read
        assert not device.can_write
        assert not device.can_mknod


class TestDeviceThrottleAdvanced:
    """Advanced tests for DeviceThrottle edge cases and integration scenarios."""

    def test_limit_normalization_from_string(self):
        """Test limit is normalized to int when passed as other type."""
        throttle = DeviceThrottle("1048576", 8, 0)  # type: ignore[arg-type]
        assert throttle.limit == 1048576
        assert isinstance(throttle.limit, int)

    def test_major_minor_normalization_from_string(self):
        """Test major/minor normalized to int when passed as string."""
        throttle = DeviceThrottle(1048576, "8", "0")  # type: ignore[arg-type]
        assert throttle.major == 8
        assert throttle.minor == 0
        assert isinstance(throttle.major, int)
        assert isinstance(throttle.minor, int)

    def test_hash_for_dict_key(self):
        """Test DeviceThrottle can be used as dict key."""
        t1 = DeviceThrottle(1048576, 8, 0)
        t2 = DeviceThrottle(1048576, 8, 0)
        t3 = DeviceThrottle(2097152, 8, 0)

        throttle_dict = {t1: "1MB", t3: "2MB"}
        assert throttle_dict[t2] == "1MB"  # Same hash as t1

    def test_frozen_prevents_modification(self):
        """Test that frozen dataclass prevents modification."""
        throttle = DeviceThrottle(1048576, 8, 0)
        # Frozen dataclass prevents modifications
        with pytest.raises((AttributeError, TypeError)):
            throttle.limit = 999  # type: ignore[misc]

    def test_frozen_immutable_fields(self):
        """Test all fields are immutable."""
        throttle = DeviceThrottle(1048576, 8, 0)

        with pytest.raises(AttributeError):
            throttle.limit = 2097152  # type: ignore[misc]
        with pytest.raises(AttributeError):
            throttle.major = 9  # type: ignore[misc]
        with pytest.raises(AttributeError):
            throttle.minor = 1  # type: ignore[misc]

    def test_common_throttle_values(self):
        """Test common throttle limit values."""
        # 1 MB/s
        mb1 = DeviceThrottle(1024 * 1024, 8, 0)
        assert mb1.limit == 1048576

        # 10 MB/s
        mb10 = DeviceThrottle(10 * 1024 * 1024, 8, 0)
        assert mb10.limit == 10485760

        # 100 MB/s
        mb100 = DeviceThrottle(100 * 1024 * 1024, 8, 0)
        assert mb100.limit == 104857600

        # 1 GB/s
        gb1 = DeviceThrottle(1024 * 1024 * 1024, 8, 0)
        assert gb1.limit == 1073741824

    def test_large_limit_values(self):
        """Test handling of very large throttle limits."""
        # 10 GB/s
        large_throttle = DeviceThrottle(10 * 1024**3, 8, 0)
        assert large_throttle.limit == 10737418240

        # Verify serialization/deserialization
        serialized = str(large_throttle)
        deserialized = DeviceThrottle.from_string(serialized)
        assert deserialized.limit == 10737418240

    def test_zero_limit(self):
        """Test zero throttle limit (effectively blocks I/O)."""
        throttle = DeviceThrottle(0, 8, 0)
        assert throttle.limit == 0
        assert str(throttle) == "8:0 0"

    def test_from_string_large_numbers(self):
        """Test parsing large numbers from string."""
        throttle = DeviceThrottle.from_string("8:0 10737418240")
        assert throttle.limit == 10737418240

    def test_mixed_wildcards(self):
        """Test mixed wildcard and specific values."""
        throttle1 = DeviceThrottle(1048576, "*", 0)
        assert throttle1.major == "*"
        assert throttle1.minor == 0
        assert str(throttle1) == "*:0 1048576"

        throttle2 = DeviceThrottle(1048576, 8, "*")
        assert throttle2.major == 8
        assert throttle2.minor == "*"
        assert str(throttle2) == "8:* 1048576"


class TestContentTypeIntegration:
    """Integration tests for contenttypes used together."""

    def test_device_access_and_throttle_for_same_device(self):
        """Test DeviceAccess and DeviceThrottle for the same device."""
        # /dev/sda (8:0)
        access = DeviceAccess("b", 8, 0, 3)  # rw
        read_throttle = DeviceThrottle(104857600, 8, 0)  # 100 MB/s read
        write_throttle = DeviceThrottle(52428800, 8, 0)  # 50 MB/s write

        # Verify they reference the same device
        assert access.major == read_throttle.major == write_throttle.major
        assert access.minor == read_throttle.minor == write_throttle.minor

    def test_device_list_simulation(self):
        """Test simulating a list of device access rules."""
        # Typical container device whitelist
        devices = [
            DeviceAccess.from_string("c 1:3 rwm"),  # /dev/null
            DeviceAccess.from_string("c 1:5 rwm"),  # /dev/zero
            DeviceAccess.from_string("c 1:8 rm"),  # /dev/random
            DeviceAccess.from_string("c 1:9 rm"),  # /dev/urandom
            DeviceAccess.from_string("c 5:0 rwm"),  # /dev/tty
            DeviceAccess.from_string("c 5:2 rwm"),  # /dev/ptmx
        ]

        assert len(devices) == 6
        assert all(d.dev_type == "c" for d in devices)

    def test_throttle_list_simulation(self):
        """Test simulating a list of throttle rules."""
        # Multiple disk throttles
        throttles = [
            DeviceThrottle(104857600, 8, 0),  # /dev/sda - 100 MB/s
            DeviceThrottle(52428800, 8, 16),  # /dev/sdb - 50 MB/s
            DeviceThrottle(26214400, 8, 32),  # /dev/sdc - 25 MB/s
        ]

        assert len(throttles) == 3
        total_bandwidth = sum(t.limit for t in throttles)
        assert total_bandwidth == 183500800

    def test_dataclass_comparison_and_sorting(self):
        """Test dataclass comparison for sorting."""
        devices = [
            DeviceAccess("c", 5, 2, 7),
            DeviceAccess("c", 1, 3, 7),
            DeviceAccess("b", 8, 0, 3),
            DeviceAccess("c", 1, 5, 7),
        ]

        # Sort by (dev_type, major, minor)
        sorted_devices = sorted(devices, key=lambda d: (d.dev_type, d.major, d.minor))
        assert sorted_devices[0].major == 8  # Block device first
        assert sorted_devices[1].major == 1  # Then char devices by major:minor
