from decimal import Decimal


UNITS = {"MiB": 1024**2, "GiB": 1024**3}


def to_bytes(value: str, unit: str) -> int:
    if unit not in UNITS:
        raise ValueError("Unsupported size unit")
    result = Decimal(value) * UNITS[unit]
    if result != result.to_integral_value() or result < 0:
        raise ValueError("Size must be a non-negative whole number of bytes")
    return int(result)


def format_size(size_bytes: int) -> str:
    if size_bytes % UNITS["GiB"] == 0:
        return f"{size_bytes // UNITS['GiB']} GiB"
    return f"{size_bytes / UNITS['MiB']:g} MiB"
