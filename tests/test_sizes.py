from autobrr_diversion.sizes import format_size, to_bytes


def test_converts_mib_and_gib_to_bytes():
    assert to_bytes("500", "MiB") == 500 * 1024**2
    assert to_bytes("20", "GiB") == 20 * 1024**3


def test_formats_any_size_at_least_one_gib_as_gib():
    assert format_size(int(1.5 * 1024**3)) == "1.5 GiB"
