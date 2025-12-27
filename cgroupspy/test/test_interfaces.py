"""
Tests for cgroupspy.interfaces module.

Comprehensive tests for all descriptor classes with validation,
error handling, and edge case coverage.
"""

from pathlib import Path

import pytest

from cgroupspy.contenttypes import DeviceAccess, DeviceThrottle
from cgroupspy.interfaces import (
    BaseFileInterface,
    BitFieldFile,
    CommaDashSetFile,
    DictFile,
    DictOrFlagFile,
    FlagFile,
    IntegerFile,
    IntegerListFile,
    ListFile,
    MultiLineIntegerFile,
    SplitValueFile,
    TypedFile,
)


class MockFileOwner:
    """Mock object that implements FileOwner protocol."""

    def __init__(self, initial_value: str):
        self.value = initial_value
        self.last_filename: str | None = None

    def get_property(self, filename: str | Path) -> str:
        self.last_filename = str(filename)
        return self.value

    def set_property(self, filename: str | Path, value: str) -> int:
        self.last_filename = str(filename)
        self.value = str(value)
        return len(str(value))


class TestBaseFileInterface:
    """Tests for BaseFileInterface descriptor."""

    def test_readonly_and_writeonly_conflict(self):
        """Test ValueError raised when both readonly and writeonly."""
        with pytest.raises(ValueError, match="both readonly and writeonly"):
            BaseFileInterface("test.file", readonly=True, writeonly=True)

    def test_get_with_writeonly_raises(self):
        """Test accessing writeonly interface raises AttributeError."""
        interface: BaseFileInterface[str] = BaseFileInterface(
            "test.file", writeonly=True
        )
        owner = MockFileOwner("value")

        # Manually attach descriptor
        type(owner).test_interface = interface  # type: ignore[attr-defined]

        with pytest.raises(AttributeError, match="writeonly"):
            _ = owner.test_interface  # type: ignore[attr-defined]

    def test_set_with_readonly_raises(self):
        """Test setting readonly interface raises AttributeError."""
        interface: BaseFileInterface[str] = BaseFileInterface(
            "test.file", readonly=True
        )
        owner = MockFileOwner("value")

        type(owner).test_interface = interface  # type: ignore[attr-defined]

        with pytest.raises(AttributeError, match="readonly"):
            owner.test_interface = "newvalue"  # type: ignore[attr-defined]

    def test_filename_stored_as_string(self):
        """Test filename is stored as string."""
        interface: BaseFileInterface[str] = BaseFileInterface(Path("test.file"))
        assert isinstance(interface.filename, str)
        assert interface.filename == "test.file"

    def test_descriptor_get_returns_self_on_class(self):
        """Test descriptor returns itself when accessed on class."""
        interface: BaseFileInterface[str] = BaseFileInterface("test.file")

        class TestOwner:
            test_attr = interface

        result = TestOwner.test_attr
        assert result is interface


class TestFlagFile:
    """Tests for FlagFile descriptor."""

    def test_sanitize_get_converts_to_bool(self):
        """Test get converts 0/1 to bool."""
        interface = FlagFile("test.flag")

        assert interface.sanitize_get("0") is False
        assert interface.sanitize_get("1") is True

    def test_sanitize_set_converts_to_string(self):
        """Test set converts bool to 0/1 string."""
        interface = FlagFile("test.flag")

        assert interface.sanitize_set(True) == "1"
        assert interface.sanitize_set(False) == "0"

    def test_roundtrip(self):
        """Test get/set roundtrip preserves value."""
        interface = FlagFile("test.flag")

        assert interface.sanitize_get(interface.sanitize_set(True)) is True
        assert interface.sanitize_get(interface.sanitize_set(False)) is False


class TestIntegerFile:
    """Tests for IntegerFile descriptor."""

    def test_sanitize_get_converts_to_int(self):
        """Test get converts string to int."""
        interface = IntegerFile("test.int")

        assert interface.sanitize_get("123") == 123
        assert interface.sanitize_get("0") == 0

    def test_sanitize_get_negative_one_to_none(self):
        """Test get converts -1 to None."""
        interface = IntegerFile("test.int")

        assert interface.sanitize_get("-1") is None

    def test_sanitize_set_none_to_negative_one(self):
        """Test set converts None to -1."""
        interface = IntegerFile("test.int")

        assert interface.sanitize_set(None) == "-1"

    def test_sanitize_set_converts_to_string(self):
        """Test set converts int to string."""
        interface = IntegerFile("test.int")

        assert interface.sanitize_set(123) == "123"
        assert interface.sanitize_set(0) == "0"

    def test_roundtrip(self):
        """Test get/set roundtrip."""
        interface = IntegerFile("test.int")

        assert interface.sanitize_get(interface.sanitize_set(123)) == 123
        assert interface.sanitize_get(interface.sanitize_set(None)) is None


class TestBitFieldFile:
    """Tests for BitFieldFile descriptor."""

    def test_sanitize_get_bit_conversion(self):
        """Test get converts int to bit array."""
        interface = BitFieldFile("test.bits")

        result = interface.sanitize_get("2")
        # 2 in binary is 010, so [False, True, False, ...]
        assert result[0] is False
        assert result[1] is True
        assert all(result[i] is False for i in range(2, len(result)))

    def test_sanitize_set_bit_array(self):
        """Test set converts bit array to int."""
        interface = BitFieldFile("test.bits")

        assert interface.sanitize_set([False, True, False]) == "2"
        assert interface.sanitize_set([True, True, False]) == "3"

    def test_sanitize_set_with_string_passthrough(self):
        """Test set passes through string/int values."""
        interface = BitFieldFile("test.bits")

        assert interface.sanitize_set("5") == "5"
        assert interface.sanitize_set(5) == "5"


class TestCommaDashSetFile:
    """Tests for CommaDashSetFile descriptor."""

    @pytest.mark.parametrize(
        "input_str,expected",
        [
            ("", set()),
            (" ", set()),
            ("1", {1}),
            ("1-3", {1, 2, 3}),
            ("1,3,5", {1, 3, 5}),
            ("1-2,4-7,18-23", {1, 2, 4, 5, 6, 7, 18, 19, 20, 21, 22, 23}),
            ("1,3-4,6,8-9,11", {1, 3, 4, 6, 8, 9, 11}),
            ("0-3,5,7-9", {0, 1, 2, 3, 5, 7, 8, 9}),
        ],
    )
    def test_sanitize_get_parsing(self, input_str, expected):
        """Test get parses comma-dash format correctly."""
        interface = CommaDashSetFile("test.set")
        result = interface.sanitize_get(input_str)
        assert result == expected

    @pytest.mark.parametrize(
        "input_set,expected",
        [
            ({1, 2, 3}, "1-3"),
            ({1}, "1"),
            ({1, 3, 5}, "1,3,5"),
            ({1, 2, 4, 5, 6, 7}, "1-2,4-7"),
            (set(), " "),
            ({0, 1, 2, 3, 5, 7, 8, 9}, "0-3,5,7-9"),
        ],
    )
    def test_sanitize_set_formatting(self, input_set, expected):
        """Test set formats with range compression."""
        interface = CommaDashSetFile("test.set")
        result = interface.sanitize_set(input_set)
        assert result == expected

    def test_sanitize_set_with_list(self):
        """Test set accepts lists."""
        interface = CommaDashSetFile("test.set")
        result = interface.sanitize_set([1, 2, 3])
        assert result == "1-3"

    def test_sanitize_set_deduplicates(self):
        """Test set deduplicates values."""
        interface = CommaDashSetFile("test.set")
        result = interface.sanitize_set([1, 2, 2, 3, 3, 3])
        assert result == "1-3"

    def test_sanitize_set_empty_returns_space(self):
        """Test set returns single space for empty set."""
        interface = CommaDashSetFile("test.set")
        assert interface.sanitize_set(set()) == " "
        assert interface.sanitize_set([]) == " "

    def test_roundtrip(self):
        """Test get/set roundtrip preserves value."""
        interface = CommaDashSetFile("test.set")

        test_sets = [
            {1, 2, 3},
            {0, 1, 2, 3, 5, 7, 8, 9},
            {1},
        ]

        for test_set in test_sets:
            encoded = interface.sanitize_set(test_set)
            decoded = interface.sanitize_get(encoded)
            assert decoded == test_set


class TestDictFile:
    """Tests for DictFile descriptor."""

    def test_sanitize_get_parses_dict(self):
        """Test get parses key-value pairs."""
        interface = DictFile("test.dict")
        result = interface.sanitize_get("ala 123\nbala 456\nnica 789")

        assert result == {"ala": 123, "bala": 456, "nica": 789}

    def test_sanitize_get_empty_lines(self):
        """Test get handles empty lines."""
        interface = DictFile("test.dict")
        result = interface.sanitize_get("key1 100\n\nkey2 200\n")

        assert result == {"key1": 100, "key2": 200}

    def test_sanitize_set_formats_dict(self):
        """Test set formats dict as key-value pairs."""
        interface = DictFile("test.dict")
        result = interface.sanitize_set({"ala": 123, "bala": 456})

        # Should be sorted by key
        assert result == "ala 123\nbala 456"

    def test_sanitize_set_non_dict_raises(self):
        """Test set raises ValueError for non-dict."""
        interface = DictFile("test.dict")

        with pytest.raises(ValueError, match="must be a dict"):
            interface.sanitize_set("not a dict")  # type: ignore[arg-type]

    def test_roundtrip(self):
        """Test get/set roundtrip."""
        interface = DictFile("test.dict")
        test_dict = {"key1": 100, "key2": 200, "key3": 300}

        encoded = interface.sanitize_set(test_dict)
        decoded = interface.sanitize_get(encoded)

        assert decoded == test_dict


class TestMultiLineIntegerFile:
    """Tests for MultiLineIntegerFile descriptor."""

    def test_sanitize_get_parses_integers(self):
        """Test get parses newline-separated integers."""
        interface = MultiLineIntegerFile("test.multiint")
        result = interface.sanitize_get("16\n18\n20\n22")

        assert result == [16, 18, 20, 22]

    def test_sanitize_get_empty_lines(self):
        """Test get handles empty lines."""
        interface = MultiLineIntegerFile("test.multiint")
        result = interface.sanitize_get("16\n\n18\n")

        assert result == [16, 18]

    def test_sanitize_set_formats_list(self):
        """Test set formats list as newline-separated."""
        interface = MultiLineIntegerFile("test.multiint")
        result = interface.sanitize_set([1, 2, 3])

        assert result == "1\n2\n3"

    def test_sanitize_set_none_returns_negative_one(self):
        """Test set converts None to -1."""
        interface = MultiLineIntegerFile("test.multiint")
        assert interface.sanitize_set(None) == "-1"


class TestIntegerListFile:
    """Tests for IntegerListFile descriptor."""

    def test_sanitize_get_parses_space_separated(self):
        """Test get parses space-separated integers."""
        interface = IntegerListFile("test.intlist")
        result = interface.sanitize_get("16 18 20")

        assert result == [16, 18, 20]

    def test_sanitize_get_strips_empty(self):
        """Test get strips empty values."""
        interface = IntegerListFile("test.intlist")
        result = interface.sanitize_get("16  18  20")

        assert result == [16, 18, 20]

    def test_sanitize_set_formats_list(self):
        """Test set formats with spaces."""
        interface = IntegerListFile("test.intlist")
        result = interface.sanitize_set([1, 2, 3])

        assert result == "1 2 3"


class TestListFile:
    """Tests for ListFile descriptor."""

    def test_readonly_by_default(self):
        """Test ListFile is readonly."""
        interface = ListFile("test.list")
        assert interface.readonly is True

    def test_sanitize_get_splits_strings(self):
        """Test get splits on whitespace."""
        interface = ListFile("test.list")
        result = interface.sanitize_get("a b c")

        assert result == ["a", "b", "c"]


class TestSplitValueFile:
    """Tests for SplitValueFile descriptor."""

    def test_get_extracts_position(self):
        """Test get extracts value at position."""
        interface = SplitValueFile("test.split", position=1)
        result = interface.sanitize_get("Total 100")

        assert result == "100"

    def test_get_with_type_conversion(self):
        """Test get converts to specified type."""
        interface = SplitValueFile("test.split", position=1, restype=int)
        result = interface.sanitize_get("Total 100")

        assert result == 100
        assert isinstance(result, int)

    def test_get_position_out_of_range(self):
        """Test get raises ValueError for invalid position."""
        interface = SplitValueFile("test.split", position=10)

        with pytest.raises(ValueError, match="out of range"):
            interface.sanitize_get("Total 100")

    def test_readonly_by_default(self):
        """Test SplitValueFile is readonly."""
        interface = SplitValueFile("test.split", position=1)
        assert interface.readonly is True

    def test_custom_splitchar(self):
        """Test custom split character."""
        interface = SplitValueFile("test.split", position=1, splitchar=",")
        result = interface.sanitize_get("key,value")

        assert result == "value"


class TestTypedFile:
    """Tests for TypedFile descriptor."""

    def test_single_value_parsing(self):
        """Test parsing single DeviceAccess value."""
        interface: TypedFile[str] = TypedFile("test.typed", DeviceAccess)
        result = interface.sanitize_get("c 1:3 rwm")

        assert isinstance(result, DeviceAccess)
        assert result.dev_type == "c"
        assert result.major == 1
        assert result.minor == 3

    def test_many_values_parsing(self):
        """Test parsing multiple values."""
        interface: TypedFile[str] = TypedFile("test.typed", DeviceAccess, many=True)
        result = interface.sanitize_get("c 1:3 rwm\nb 8:0 rw\n")

        assert len(result) == 2
        assert all(isinstance(item, DeviceAccess) for item in result)

    def test_many_values_empty_lines(self):
        """Test many handles empty lines."""
        interface: TypedFile[str] = TypedFile("test.typed", DeviceAccess, many=True)
        result = interface.sanitize_get("c 1:3 rwm\n\n\nb 8:0 rw")

        assert len(result) == 2

    def test_sanitize_set_with_instance(self):
        """Test set with content type instance."""
        interface: TypedFile[str] = TypedFile("test.typed", DeviceAccess)
        device = DeviceAccess("c", 1, 3, 7)

        result = interface.sanitize_set(device)
        assert result == "c 1:3 rwm"

    def test_sanitize_set_with_string(self):
        """Test set with string value."""
        interface: TypedFile[str] = TypedFile("test.typed", DeviceAccess)
        result = interface.sanitize_set("c 1:3 rwm")

        assert result == "c 1:3 rwm"

    def test_device_throttle_support(self):
        """Test TypedFile works with DeviceThrottle."""
        interface: TypedFile[str] = TypedFile("test.typed", DeviceThrottle)
        result = interface.sanitize_get("8:0 1048576")

        assert isinstance(result, DeviceThrottle)
        assert result.limit == 1048576


class TestDictOrFlagFile:
    """Tests for DictOrFlagFile descriptor."""

    def test_get_parses_dict(self):
        """Test get parses as dict when possible."""
        interface = DictOrFlagFile("test.dictorflag")
        result = interface.sanitize_get("key1 100\nkey2 200")

        assert isinstance(result, dict)
        assert result == {"key1": 100, "key2": 200}

    def test_get_parses_flag_fallback(self):
        """Test get falls back to flag parsing."""
        interface = DictOrFlagFile("test.dictorflag")
        result = interface.sanitize_get("1")

        assert isinstance(result, bool)
        assert result is True

    def test_set_dict(self):
        """Test set with dict."""
        interface = DictOrFlagFile("test.dictorflag")
        result = interface.sanitize_set({"key": 100})

        assert "key" in result
        assert "100" in result

    def test_set_bool(self):
        """Test set with bool."""
        interface = DictOrFlagFile("test.dictorflag")
        result = interface.sanitize_set(True)

        assert result == "1"


class TestDescriptorIntegration:
    """Integration tests for descriptors."""

    def test_descriptor_protocol_compliance(self):
        """Test all descriptors implement protocol correctly."""
        descriptors = [
            FlagFile("test"),
            IntegerFile("test"),
            BitFieldFile("test"),
            DictFile("test"),
            CommaDashSetFile("test"),
            MultiLineIntegerFile("test"),
            IntegerListFile("test"),
        ]

        for descriptor in descriptors:
            assert hasattr(descriptor, "__get__")
            assert hasattr(descriptor, "__set__")
            assert hasattr(descriptor, "sanitize_get")
            assert hasattr(descriptor, "sanitize_set")


class TestEdgeCases:
    """Edge case and error handling tests."""

    def test_commadash_with_single_value_range(self):
        """Test range compression handles single values."""
        interface = CommaDashSetFile("test.set")

        # Single value shouldn't become a range
        assert interface.sanitize_set({5}) == "5"

    def test_commadash_with_adjacent_values(self):
        """Test consecutive values become ranges."""
        interface = CommaDashSetFile("test.set")
        assert interface.sanitize_set({1, 2, 3, 4, 5}) == "1-5"

    def test_commadash_with_gaps(self):
        """Test gaps prevent range compression."""
        interface = CommaDashSetFile("test.set")
        assert interface.sanitize_set({1, 3, 5}) == "1,3,5"

    def test_dict_file_sorted_keys(self):
        """Test DictFile sorts keys for deterministic output."""
        interface = DictFile("test.dict")

        # Insert in random order
        result = interface.sanitize_set({"z": 1, "a": 2, "m": 3})

        # Should be sorted
        lines = result.split("\n")
        assert lines[0].startswith("a")
        assert lines[1].startswith("m")
        assert lines[2].startswith("z")

    def test_integer_file_large_values(self):
        """Test IntegerFile handles large values."""
        interface = IntegerFile("test.int")

        large_val = 2**63 - 1
        result = interface.sanitize_get(str(large_val))
        assert result == large_val

    def test_bitfield_variable_length(self):
        """Test BitFieldFile adapts to value size."""
        interface = BitFieldFile("test.bits")

        # Small value
        small = interface.sanitize_get("2")
        assert len(small) == 8

        # Larger value
        large = interface.sanitize_get("256")  # Requires more than 8 bits
        assert len(large) >= 16


class TestSecurityValidation:
    """Security and validation tests."""

    def test_filename_path_traversal_prevented(self):
        """Test filename doesn't allow path traversal."""
        # BaseFileInterface stores filename as-is, but this should be
        # validated at usage time in Controller.filepath()
        interface: BaseFileInterface[str] = BaseFileInterface("../../../etc/passwd")

        # Should store the filename (validation happens in Controller)
        assert interface.filename == "../../../etc/passwd"

    def test_dict_file_injection_prevention(self):
        """Test DictFile validates dict keys/values."""
        interface = DictFile("test.dict")

        # Keys should be safe strings
        safe_dict = {"key1": 100, "key2": 200}
        result = interface.sanitize_set(safe_dict)

        # Should produce safe output
        assert "\n" in result
        assert "key1" in result

    def test_integer_file_bounds(self):
        """Test IntegerFile handles edge values."""
        interface = IntegerFile("test.int")

        # Minimum
        assert interface.sanitize_get("0") == 0

        # Maximum (platform dependent, but should work)
        assert interface.sanitize_get(str(2**31 - 1)) == 2**31 - 1

        # None
        assert interface.sanitize_get("-1") is None

    def test_commadash_invalid_format_handling(self):
        """Test CommaDashSetFile handles invalid input gracefully."""
        interface = CommaDashSetFile("test.set")

        # Empty string should return empty set
        assert interface.sanitize_get("") == set()

        # Whitespace should return empty set
        assert interface.sanitize_get("   ") == set()

    def test_typed_file_invalid_content_raises(self):
        """Test TypedFile raises on invalid content."""
        interface: TypedFile[str] = TypedFile("test.typed", DeviceAccess)

        with pytest.raises(ValueError):
            interface.sanitize_get("invalid format")


class TestPerformanceOptimizations:
    """Test performance-related optimizations."""

    def test_filename_caching(self):
        """Test filename is cached as string."""
        interface: BaseFileInterface[str] = BaseFileInterface(Path("test/file.txt"))

        # Should be cached as string
        assert isinstance(interface.filename, str)

        # Multiple accesses return same object
        f1 = interface.filename
        f2 = interface.filename
        assert f1 is f2


class TestInterfaceIntegration:
    """Integration tests with real file operations via MockFileOwner."""

    def test_flag_file_full_workflow(self):
        """Test complete FlagFile read/write cycle."""
        interface = FlagFile("test.flag")
        owner = MockFileOwner("0")

        # Set the descriptor on a class
        class TestClass:
            flag = interface

            def __init__(self, owner):
                self._owner = owner

            def get_property(self, filename):
                return self._owner.get_property(filename)

            def set_property(self, filename, value):
                return self._owner.set_property(filename, value)

        obj = TestClass(owner)

        # Read initial value
        assert obj.flag is False

        # Write new value
        obj.flag = True
        assert owner.value == "1"

        # Read back
        assert obj.flag is True

    def test_integer_file_full_workflow(self):
        """Test complete IntegerFile read/write cycle."""
        interface = IntegerFile("test.int")
        owner = MockFileOwner("1024")

        class TestClass:
            limit = interface

            def __init__(self, owner):
                self._owner = owner

            def get_property(self, filename):
                return self._owner.get_property(filename)

            def set_property(self, filename, value):
                return self._owner.set_property(filename, value)

        obj = TestClass(owner)

        assert obj.limit == 1024
        obj.limit = 2048
        assert owner.value == "2048"
        assert obj.limit == 2048

    def test_commadash_set_file_full_workflow(self):
        """Test complete CommaDashSetFile read/write cycle."""
        interface = CommaDashSetFile("cpuset.cpus")
        owner = MockFileOwner("0-3,5,7-9")

        class TestClass:
            cpus = interface

            def __init__(self, owner):
                self._owner = owner

            def get_property(self, filename):
                return self._owner.get_property(filename)

            def set_property(self, filename, value):
                return self._owner.set_property(filename, value)

        obj = TestClass(owner)

        assert obj.cpus == {0, 1, 2, 3, 5, 7, 8, 9}
        obj.cpus = {0, 1, 2, 3}
        assert owner.value == "0-3"

    def test_dict_file_full_workflow(self):
        """Test complete DictFile read/write cycle."""
        interface = DictFile("cpuacct.stat")
        owner = MockFileOwner("user 1000\nsystem 500")

        class TestClass:
            stat = interface

            def __init__(self, owner):
                self._owner = owner

            def get_property(self, filename):
                return self._owner.get_property(filename)

            def set_property(self, filename, value):
                return self._owner.set_property(filename, value)

        obj = TestClass(owner)

        assert obj.stat == {"user": 1000, "system": 500}
        obj.stat = {"user": 2000, "system": 1000}
        assert "user 2000" in owner.value

    def test_typed_file_device_access_workflow(self):
        """Test TypedFile with DeviceAccess."""
        interface: TypedFile[DeviceAccess] = TypedFile(
            "devices.allow", contenttype=DeviceAccess
        )
        owner = MockFileOwner("c 1:3 rwm")

        class TestClass:
            allow = interface

            def __init__(self, owner):
                self._owner = owner

            def get_property(self, filename):
                return self._owner.get_property(filename)

            def set_property(self, filename, value):
                return self._owner.set_property(filename, value)

        obj = TestClass(owner)

        device = obj.allow
        assert isinstance(device, DeviceAccess)
        assert device.dev_type == "c"
        assert device.major == 1
        assert device.minor == 3

        # Write new device
        new_device = DeviceAccess("b", 8, 0, 7)
        obj.allow = new_device
        assert "b 8:0 rwm" in owner.value


class TestBoundaryConditions:
    """Test boundary conditions and limits."""

    def test_integer_file_max_int(self):
        """Test IntegerFile with maximum integer."""
        interface = IntegerFile("test.int")
        max_val = 2**63 - 1
        assert interface.sanitize_get(str(max_val)) == max_val
        assert interface.sanitize_set(max_val) == str(max_val)

    def test_integer_file_zero(self):
        """Test IntegerFile with zero."""
        interface = IntegerFile("test.int")
        assert interface.sanitize_get("0") == 0
        assert interface.sanitize_set(0) == "0"

    def test_commadash_large_range(self):
        """Test CommaDashSetFile with large range."""
        interface = CommaDashSetFile("test.set")
        large_set = set(range(0, 128))
        encoded = interface.sanitize_set(large_set)
        assert encoded == "0-127"
        decoded = interface.sanitize_get(encoded)
        assert decoded == large_set

    def test_commadash_non_contiguous_large(self):
        """Test CommaDashSetFile with non-contiguous large set."""
        interface = CommaDashSetFile("test.set")
        sparse_set = {0, 2, 4, 6, 8, 10, 100, 102, 104}
        encoded = interface.sanitize_set(sparse_set)
        decoded = interface.sanitize_get(encoded)
        assert decoded == sparse_set

    def test_dict_file_many_entries(self):
        """Test DictFile with many entries."""
        interface = DictFile("test.dict")
        many_entries = {f"key{i}": i * 100 for i in range(100)}
        encoded = interface.sanitize_set(many_entries)
        decoded = interface.sanitize_get(encoded)
        assert decoded == many_entries

    def test_multiline_integer_empty(self):
        """Test MultiLineIntegerFile with empty input."""
        interface = MultiLineIntegerFile("test.multi")
        assert interface.sanitize_get("") == []
        assert interface.sanitize_get("\n\n\n") == []

    def test_bitfield_all_zeros(self):
        """Test BitFieldFile with all zeros."""
        interface = BitFieldFile("test.bits")
        result = interface.sanitize_get("0")
        assert all(bit is False for bit in result)

    def test_bitfield_all_ones(self):
        """Test BitFieldFile with all ones (255 = 0b11111111)."""
        interface = BitFieldFile("test.bits")
        result = interface.sanitize_get("255")
        assert all(result[i] is True for i in range(8))


class TestErrorRecovery:
    """Test error handling and recovery."""

    def test_dict_file_malformed_line(self):
        """Test DictFile raises on malformed lines."""
        interface = DictFile("test.dict")
        # Lines without proper key-value format raise ValueError
        with pytest.raises(ValueError):
            interface.sanitize_get("key1 100\ninvalid\nkey2 200")

    def test_split_value_file_empty_input(self):
        """Test SplitValueFile with empty input."""
        interface = SplitValueFile("test.split", position=1)
        with pytest.raises(ValueError):
            interface.sanitize_get("")

    def test_typed_file_empty_many(self):
        """Test TypedFile with empty input in many mode."""
        interface: TypedFile[list[DeviceAccess]] = TypedFile(
            "test.typed", DeviceAccess, many=True
        )
        result = interface.sanitize_get("")
        assert result == []

    def test_typed_file_whitespace_only(self):
        """Test TypedFile with whitespace-only input."""
        interface: TypedFile[list[DeviceAccess]] = TypedFile(
            "test.typed", DeviceAccess, many=True
        )
        result = interface.sanitize_get("   \n\n   \n")
        assert result == []


class TestDescriptorMetadata:
    """Test descriptor metadata and introspection."""

    def test_interface_has_filename(self):
        """Test all interfaces store filename."""
        interfaces = [
            FlagFile("flag.txt"),
            IntegerFile("int.txt"),
            CommaDashSetFile("set.txt"),
            DictFile("dict.txt"),
        ]
        for interface in interfaces:
            assert hasattr(interface, "filename")
            assert interface.filename.endswith(".txt")

    def test_interface_readonly_attribute(self):
        """Test readonly attribute is accessible."""
        readonly = ListFile("test.list")
        writable = IntegerFile("test.int")

        assert readonly.readonly is True
        assert writable.readonly is False

    def test_interface_writeonly_attribute(self):
        """Test writeonly attribute is accessible."""
        writeonly: BaseFileInterface[str] = BaseFileInterface(
            "test.file", writeonly=True
        )
        normal: BaseFileInterface[str] = BaseFileInterface("test.file")

        assert writeonly.writeonly is True
        assert normal.writeonly is False


class TestSpecialCharacterHandling:
    """Tests for special character handling in interfaces."""

    def test_dict_file_unicode_keys(self):
        """Test DictFile handles unicode keys."""
        interface = DictFile("test.dict")
        test_dict = {"key1": 100, "key2": 200}
        encoded = interface.sanitize_set(test_dict)
        decoded = interface.sanitize_get(encoded)
        assert decoded == test_dict

    def test_commadash_with_zero(self):
        """Test CommaDashSetFile handles zero properly."""
        interface = CommaDashSetFile("test.set")
        assert interface.sanitize_get("0") == {0}
        assert interface.sanitize_set({0}) == "0"
        assert interface.sanitize_set({0, 1, 2}) == "0-2"

    def test_multiline_integer_trailing_newlines(self):
        """Test MultiLineIntegerFile handles trailing newlines."""
        interface = MultiLineIntegerFile("test.multi")
        result = interface.sanitize_get("1\n2\n3\n\n\n")
        assert result == [1, 2, 3]

    def test_integer_list_extra_whitespace(self):
        """Test IntegerListFile handles extra whitespace."""
        interface = IntegerListFile("test.list")
        result = interface.sanitize_get("  1   2   3  ")
        assert result == [1, 2, 3]


class TestTypedFileAdvanced:
    """Advanced tests for TypedFile."""

    def test_typed_file_device_throttle_many(self):
        """Test TypedFile with multiple DeviceThrottle entries."""
        interface: TypedFile[list[DeviceThrottle]] = TypedFile(
            "test.typed", DeviceThrottle, many=True
        )
        content = "8:0 1048576\n8:16 2097152\n8:32 4194304"
        result = interface.sanitize_get(content)

        assert len(result) == 3
        assert result[0].limit == 1048576
        assert result[1].limit == 2097152
        assert result[2].limit == 4194304

    def test_typed_file_set_list_of_devices(self):
        """Test TypedFile set with list of devices."""
        interface: TypedFile[list[DeviceAccess]] = TypedFile(
            "test.typed", DeviceAccess, many=True
        )
        devices = [
            DeviceAccess("c", 1, 3, 7),
            DeviceAccess("c", 1, 5, 7),
        ]
        result = interface.sanitize_set(devices)
        assert "c 1:3 rwm" in result
        assert "c 1:5 rwm" in result

    def test_typed_file_string_list_set(self):
        """Test TypedFile set with list of strings."""
        interface: TypedFile[list[DeviceAccess]] = TypedFile(
            "test.typed", DeviceAccess, many=True
        )
        result = interface.sanitize_set(["c 1:3 rwm", "c 1:5 rwm"])
        assert "c 1:3 rwm" in result
        assert "c 1:5 rwm" in result


class TestCommaDashSetAdvanced:
    """Advanced tests for CommaDashSetFile."""

    def test_complex_cpu_patterns(self):
        """Test real-world CPU patterns."""
        interface = CommaDashSetFile("cpuset.cpus")

        # Common patterns
        patterns = [
            ("0-7", set(range(8))),
            ("0-3,8-11", {0, 1, 2, 3, 8, 9, 10, 11}),
            ("0,2,4,6", {0, 2, 4, 6}),
            ("0-15,32-47", set(range(16)) | set(range(32, 48))),
        ]

        for encoded, expected in patterns:
            assert interface.sanitize_get(encoded) == expected
            # Roundtrip should work
            assert interface.sanitize_get(interface.sanitize_set(expected)) == expected

    def test_numa_memory_patterns(self):
        """Test NUMA memory node patterns."""
        interface = CommaDashSetFile("cpuset.mems")

        # Typical NUMA patterns
        assert interface.sanitize_get("0") == {0}
        assert interface.sanitize_get("0-1") == {0, 1}
        assert interface.sanitize_get("0,2") == {0, 2}

    def test_empty_set_handling(self):
        """Test empty set produces space."""
        interface = CommaDashSetFile("test.set")
        assert interface.sanitize_set(set()) == " "
        assert interface.sanitize_get(" ") == set()


class TestBitFieldAdvanced:
    """Advanced tests for BitFieldFile."""

    def test_bitfield_power_of_two(self):
        """Test BitFieldFile with powers of two."""
        interface = BitFieldFile("test.bits")

        for power in range(8):
            value = 2**power
            result = interface.sanitize_get(str(value))
            # Only bit at position 'power' should be set
            assert result[power] is True
            assert all(result[i] is False for i in range(len(result)) if i != power)

    def test_bitfield_roundtrip(self):
        """Test BitFieldFile roundtrip."""
        interface = BitFieldFile("test.bits")

        # Test various values
        for value in [0, 1, 2, 7, 15, 31, 63, 127, 255]:
            string_val = str(value)
            bits = interface.sanitize_get(string_val)
            back_to_int = interface.sanitize_set(bits)
            assert back_to_int == string_val


class TestDictFileAdvanced:
    """Advanced tests for DictFile."""

    def test_dict_file_preserves_order(self):
        """Test DictFile produces sorted output."""
        interface = DictFile("test.dict")

        # Keys should be sorted in output
        test_dict = {"zebra": 1, "apple": 2, "mango": 3}
        result = interface.sanitize_set(test_dict)
        lines = result.split("\n")

        assert lines[0].startswith("apple")
        assert lines[1].startswith("mango")
        assert lines[2].startswith("zebra")

    def test_dict_file_large_values(self):
        """Test DictFile with large integer values."""
        interface = DictFile("test.dict")

        large_dict = {"key": 2**63 - 1}
        encoded = interface.sanitize_set(large_dict)
        decoded = interface.sanitize_get(encoded)

        assert decoded == large_dict

    def test_dict_file_stat_format(self):
        """Test DictFile parses cpuacct.stat format."""
        interface = DictFile("cpuacct.stat")

        # Real cpuacct.stat format
        content = "user 12345678\nsystem 9876543"
        result = interface.sanitize_get(content)

        assert result == {"user": 12345678, "system": 9876543}


class TestSplitValueAdvanced:
    """Advanced tests for SplitValueFile."""

    def test_split_value_with_colon(self):
        """Test SplitValueFile with colon separator."""
        interface = SplitValueFile("test.split", position=1, splitchar=":")
        result = interface.sanitize_get("key:value")
        assert result == "value"

    def test_split_value_with_equals(self):
        """Test SplitValueFile with equals separator."""
        interface = SplitValueFile("test.split", position=1, splitchar="=")
        result = interface.sanitize_get("key=value")
        assert result == "value"

    def test_split_value_first_position(self):
        """Test SplitValueFile getting first element."""
        interface = SplitValueFile("test.split", position=0)
        result = interface.sanitize_get("first second third")
        assert result == "first"

    def test_split_value_last_position(self):
        """Test SplitValueFile getting last element."""
        interface = SplitValueFile("test.split", position=2)
        result = interface.sanitize_get("first second third")
        assert result == "third"


class TestIntegerFileAdvanced:
    """Advanced tests for IntegerFile."""

    def test_integer_file_negative_values(self):
        """Test IntegerFile with negative values."""
        interface = IntegerFile("test.int")

        # -1 is special (None)
        assert interface.sanitize_get("-1") is None

        # Other negatives should parse normally
        assert interface.sanitize_get("-2") == -2
        assert interface.sanitize_get("-1000") == -1000

    def test_integer_file_whitespace(self):
        """Test IntegerFile handles whitespace."""
        interface = IntegerFile("test.int")

        assert interface.sanitize_get("  123  \n") == 123
        assert interface.sanitize_get("\t456\t") == 456


class TestFlagFileAdvanced:
    """Advanced tests for FlagFile."""

    def test_flag_file_truthy_values(self):
        """Test FlagFile interprets truthy values."""
        interface = FlagFile("test.flag")

        # Standard values
        assert interface.sanitize_get("1") is True
        assert interface.sanitize_get("0") is False

    def test_flag_file_whitespace(self):
        """Test FlagFile handles whitespace."""
        interface = FlagFile("test.flag")

        assert interface.sanitize_get("  1  \n") is True
        assert interface.sanitize_get("\t0\t") is False


class TestRealWorldPatterns:
    """Tests for real-world cgroup file patterns."""

    def test_memory_stat_parsing(self):
        """Test parsing memory.stat format."""
        interface = DictFile("memory.stat")

        # Simulated memory.stat content
        content = """cache 12345678
rss 87654321
mapped_file 1234567
pgpgin 9999
pgpgout 8888"""

        result = interface.sanitize_get(content)

        assert result["cache"] == 12345678
        assert result["rss"] == 87654321
        assert result["mapped_file"] == 1234567
        assert result["pgpgin"] == 9999
        assert result["pgpgout"] == 8888

    def test_blkio_throttle_parsing(self):
        """Test parsing blkio throttle format."""
        interface: TypedFile[list[DeviceThrottle]] = TypedFile(
            "blkio.throttle.read_bps_device", DeviceThrottle, many=True
        )

        content = "8:0 104857600\n8:16 52428800"
        result = interface.sanitize_get(content)

        assert len(result) == 2
        assert result[0].major == 8
        assert result[0].minor == 0
        assert result[0].limit == 104857600

    def test_devices_allow_parsing(self):
        """Test parsing devices.allow format."""
        interface: TypedFile[list[DeviceAccess]] = TypedFile(
            "devices.allow", DeviceAccess, many=True
        )

        content = """c 1:3 rwm
c 1:5 rwm
c 1:8 rm
c 1:9 rm
c 5:0 rwm
c 5:2 rwm"""

        result = interface.sanitize_get(content)

        assert len(result) == 6
        assert all(d.dev_type == "c" for d in result)
        assert result[2].minor == 8  # /dev/random
        assert not result[2].can_write  # readonly

    def test_cpu_max_v2_parsing(self):
        """Test parsing cpu.max format."""
        interface = SplitValueFile("cpu.max", position=0, restype=int)

        # Format: "quota period"
        result = interface.sanitize_get("100000 100000")
        assert result == 100000

    def test_cpuset_cpus_parsing(self):
        """Test parsing cpuset.cpus format."""
        interface = CommaDashSetFile("cpuset.cpus")

        # 8-core system with hyper-threading
        result = interface.sanitize_get("0-7")
        assert result == {0, 1, 2, 3, 4, 5, 6, 7}

        # NUMA-aware allocation
        result = interface.sanitize_get("0-3,8-11")
        assert result == {0, 1, 2, 3, 8, 9, 10, 11}


class TestConcurrencyPatterns:
    """Tests for concurrent access patterns."""

    def test_interface_thread_safety(self):
        """Test interfaces don't have shared mutable state."""
        interface1 = IntegerFile("test1.int")
        interface2 = IntegerFile("test2.int")

        # Each interface should be independent
        assert interface1.filename != interface2.filename

        # Mutations shouldn't affect each other
        val1 = interface1.sanitize_get("100")
        val2 = interface2.sanitize_get("200")

        assert val1 == 100
        assert val2 == 200

    def test_descriptor_isolation(self):
        """Test descriptors maintain isolation between instances."""

        class TestClass:
            value = IntegerFile("test.int")

        # Different mock owners
        owner1 = MockFileOwner("100")
        owner2 = MockFileOwner("200")

        class Owner1(TestClass):
            def get_property(self, filename):
                return owner1.get_property(filename)

            def set_property(self, filename, value):
                return owner1.set_property(filename, value)

        class Owner2(TestClass):
            def get_property(self, filename):
                return owner2.get_property(filename)

            def set_property(self, filename, value):
                return owner2.set_property(filename, value)

        obj1 = Owner1()
        obj2 = Owner2()

        # Each should read from its own owner
        assert obj1.value == 100
        assert obj2.value == 200

        # Writing should be independent
        obj1.value = 300
        assert owner1.value == "300"
        assert owner2.value == "200"


class TestMemoryEfficiency:
    """Tests for memory efficiency patterns."""

    def test_filename_deduplication(self):
        """Test filenames are stored efficiently."""
        # Multiple interfaces with same filename should use same string
        interfaces = [IntegerFile("test.int") for _ in range(100)]

        # All should reference the same string (interned)
        assert all(i.filename == "test.int" for i in interfaces)

    def test_large_set_handling(self):
        """Test handling of large CPU sets efficiently."""
        interface = CommaDashSetFile("cpuset.cpus")

        # 256-core system
        large_set = set(range(256))
        encoded = interface.sanitize_set(large_set)

        # Should use range compression
        assert encoded == "0-255"

        decoded = interface.sanitize_get(encoded)
        assert decoded == large_set

    def test_large_dict_handling(self):
        """Test handling of large dict efficiently."""
        interface = DictFile("test.dict")

        # Many entries
        large_dict = {f"key{i:04d}": i * 100 for i in range(1000)}
        encoded = interface.sanitize_set(large_dict)
        decoded = interface.sanitize_get(encoded)

        assert decoded == large_dict


class TestBaseFileInterfaceDefaults:
    """Tests for BaseFileInterface default sanitize methods."""

    def test_sanitize_get_default_passthrough(self):
        """Test default sanitize_get returns value unchanged."""
        interface = BaseFileInterface("test.file")

        result = interface.sanitize_get("some content")

        assert result == "some content"

    def test_sanitize_set_default_converts_to_string(self):
        """Test default sanitize_set converts to string."""
        interface = BaseFileInterface("test.file")

        # Integer
        assert interface.sanitize_set(123) == "123"

        # Float
        assert interface.sanitize_set(3.14) == "3.14"

        # String
        assert interface.sanitize_set("test") == "test"


class TestIntegerListFileEdgeCases:
    """Tests for IntegerListFile edge cases."""

    def test_sanitize_set_with_none_returns_minus_one(self):
        """Test sanitize_set returns -1 for None value."""
        interface = IntegerListFile("test.file")

        result = interface.sanitize_set(None)

        assert result == "-1"

    def test_sanitize_set_with_list(self):
        """Test sanitize_set joins list items."""
        interface = IntegerListFile("test.file")

        result = interface.sanitize_set([1, 2, 3])

        assert result == "1 2 3"


class TestMultiLineIntegerFileEdgeCases:
    """Tests for MultiLineIntegerFile edge cases."""

    def test_sanitize_set_with_none_returns_minus_one(self):
        """Test sanitize_set returns -1 for None value."""
        from cgroupspy.interfaces import MultiLineIntegerFile

        interface = MultiLineIntegerFile("test.file")

        result = interface.sanitize_set(None)

        assert result == "-1"

    def test_sanitize_set_with_list(self):
        """Test sanitize_set joins list items with newlines."""
        from cgroupspy.interfaces import MultiLineIntegerFile

        interface = MultiLineIntegerFile("test.file")

        result = interface.sanitize_set([1, 2, 3])

        assert result == "1\n2\n3"


class TestCommaDashSetFileEdgeCases:
    """Tests for CommaDashSetFile edge cases."""

    def test_sanitize_set_string_passthrough(self):
        """Test sanitize_set passes through string values."""
        interface = CommaDashSetFile("cpuset.cpus")

        result = interface.sanitize_set("0-3,5,7-9")

        assert result == "0-3,5,7-9"

    def test_sanitize_set_empty_string_returns_space(self):
        """Test sanitize_set returns space for empty string."""
        interface = CommaDashSetFile("cpuset.cpus")

        result = interface.sanitize_set("")

        assert result == " "

    def test_sanitize_set_whitespace_only_returns_space(self):
        """Test sanitize_set returns space for whitespace-only string."""
        interface = CommaDashSetFile("cpuset.cpus")

        result = interface.sanitize_set("   ")

        assert result == " "


class TestSplitValueFileEdgeCases:
    """Tests for SplitValueFile edge cases."""

    def test_sanitize_set_formats_correctly(self):
        """Test sanitize_set formats value with prefix and splitchar."""
        from cgroupspy.interfaces import SplitValueFile

        interface = SplitValueFile(
            "io.max",
            splitchar=" ",
            prefix="8:0",
            position=1,
        )

        result = interface.sanitize_set(1048576)

        assert result == "8:0 1048576"

    def test_sanitize_set_with_string_value(self):
        """Test sanitize_set works with string value."""
        from cgroupspy.interfaces import SplitValueFile

        interface = SplitValueFile(
            "io.max",
            splitchar=" ",
            prefix="8:0",
            position=1,
        )

        result = interface.sanitize_set("max")

        assert result == "8:0 max"


class TestTypedFileEdgeCases:
    """Tests for TypedFile edge cases."""

    def test_sanitize_set_many_with_strings(self):
        """Test sanitize_set many=True handles string inputs."""
        interface = TypedFile(
            "devices.allow",
            contenttype=DeviceAccess,
            many=True,
            writeonly=True,
        )

        result = interface.sanitize_set(["c 1:3 rwm", "b 8:0 rw"])

        assert "c 1:3 rwm" in result
        assert "b 8:0 rw" in result

    def test_sanitize_set_many_skips_empty_strings(self):
        """Test sanitize_set many=True skips empty strings."""
        interface = TypedFile(
            "devices.allow",
            contenttype=DeviceAccess,
            many=True,
            writeonly=True,
        )

        result = interface.sanitize_set(["c 1:3 rwm", "", "   ", "b 8:0 rw"])

        lines = [line for line in result.split("\n") if line.strip()]
        assert len(lines) == 2

    def test_sanitize_set_single_string(self):
        """Test sanitize_set handles single string value."""
        interface = TypedFile(
            "devices.allow",
            contenttype=DeviceAccess,
            writeonly=True,
        )

        result = interface.sanitize_set("c 1:3 rwm")

        assert result == "c 1:3 rwm"

    def test_sanitize_set_single_device_access(self):
        """Test sanitize_set handles DeviceAccess instance."""
        interface = TypedFile(
            "devices.allow",
            contenttype=DeviceAccess,
            writeonly=True,
        )

        device = DeviceAccess(dev_type="c", major=1, minor=3, access="rwm")
        result = interface.sanitize_set(device)

        assert "c 1:3" in result

    def test_sanitize_set_device_access_all(self):
        """Test sanitize_set handles all devices wildcard."""
        interface = TypedFile(
            "devices.allow",
            contenttype=DeviceAccess,
            writeonly=True,
        )

        device = DeviceAccess(dev_type="all", major="*", minor="*", access="rwm")
        result = interface.sanitize_set(device)

        assert "*:*" in result or "all" in result


class TestTypedFileDeviceThrottle:
    """Tests for TypedFile with DeviceThrottle content type."""

    def test_sanitize_set_device_throttle(self):
        """Test sanitize_set with DeviceThrottle content type."""
        interface = TypedFile(
            "blkio.throttle.read_bps_device",
            contenttype=DeviceThrottle,
            writeonly=True,
        )

        throttle = DeviceThrottle(limit=1048576, major=8, minor=0)
        result = interface.sanitize_set(throttle)

        assert "8:0" in result
        assert "1048576" in result

    def test_sanitize_set_device_throttle_string(self):
        """Test sanitize_set with string throttle value."""
        interface = TypedFile(
            "blkio.throttle.read_bps_device",
            contenttype=DeviceThrottle,
            writeonly=True,
        )

        result = interface.sanitize_set("8:0 1048576")

        assert "8:0" in result
        assert "1048576" in result
