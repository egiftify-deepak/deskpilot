from deskpilot.screen import MAX_LONG_EDGE, Geometry, fits_limits, target_size


def test_target_size_fits_limits_and_long_edge():
    for phys in [(1920, 1080), (2560, 1440), (3840, 2160), (1366, 768), (3440, 1440), (1080, 1920)]:
        for edge in (1024, 1280, 1600, 1920):
            w, h = target_size(*phys, edge)
            assert max(w, h) <= edge
            assert fits_limits(w, h)


def test_target_size_keeps_aspect():
    w, h = target_size(3840, 2160, 1280)
    assert (w, h) == (1280, 720)


def test_small_screens_are_not_upscaled():
    assert target_size(1024, 768, 1600) == (1024, 768)


def test_large_long_edge_shrinks_to_token_limit():
    w, h = target_size(3840, 2160, MAX_LONG_EDGE)
    assert fits_limits(w, h)
    assert w <= 2576


def test_geometry_round_trip_with_offset_monitor():
    g = Geometry(left=-1920, top=0, phys_width=3840, phys_height=2160, width=1280, height=720)
    assert g.to_physical(0, 0) == (-1920, 0)
    assert g.to_physical(640, 360) == (-1920 + 1920, 1080)
    assert g.to_model(-1920 + 1920, 1080) == (640, 360)


def test_geometry_clamps_out_of_range():
    g = Geometry(0, 0, 1920, 1080, 1280, 720)
    px, py = g.to_physical(5000, -20)
    assert 0 <= px <= 1919 and py == 0
