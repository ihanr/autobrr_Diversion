from autobrr_diversion.sizes import to_bytes


def test_converts_mib_and_gib_to_bytes():
    assert to_bytes("500", "MiB") == 500 * 1024**2
    assert to_bytes("20", "GiB") == 20 * 1024**3
