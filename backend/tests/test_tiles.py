import math

from app.services import tiles as T


def test_zoom14_known_tiles():
    # London (OSM wiki example area) and the origin.
    x, y = T.to_tile_f(51.5074, -0.1278)
    assert (math.floor(x), math.floor(y)) == (8186, 5448)
    assert T.to_tile_f(0, 0) == (8192.0, 8192.0)
    w, s, e, n = T.tile_bounds(8186, 5448)
    assert w < -0.1278 < e and s < 51.5074 < n


def test_traversal_is_gap_free_and_matches_brute_force():
    a, b = (10.2, 20.7), (17.9, 14.1)
    walked = list(T.segment_tiles(a, b))
    assert walked[0] == (10, 20) and walked[-1] == (17, 14)
    for p, q in zip(walked, walked[1:], strict=False):
        assert abs(p[0] - q[0]) + abs(p[1] - q[1]) == 1  # 4-connected: no diagonal skips
    sampled = {(math.floor(a[0] + (b[0] - a[0]) * t / 10_000), math.floor(a[1] + (b[1] - a[1]) * t / 10_000)) for t in range(10_001)}
    assert sampled <= set(walked)


def test_exact_corner_crossing_counts_both_side_tiles():
    assert set(T.segment_tiles((0.5, 0.5), (1.5, 1.5))) == {(0, 0), (1, 0), (0, 1), (1, 1)}
    assert list(T.segment_tiles((3.2, 4.4), (3.8, 4.9))) == [(3, 4)]


def test_max_square_and_cluster_shapes():
    block = {(x, y) for x in range(4) for y in range(4)}
    l_shape = block | {(x, 4) for x in range(10)} | {(x, 5) for x in range(10)}
    assert T.max_square(l_shape) == {"size": 4, "x": 0, "y": 0}
    ring = {(x, y) for x in range(5) for y in range(5)} - {(2, 2)}
    assert T.max_square(ring)["size"] == 2 and len(T.cluster(ring)) == 1  # four isolated interior tiles around the hole
    islands = {(x, y) for x in range(3) for y in range(3)} | {(x + 10, y) for x in range(4) for y in range(4)}
    assert T.cluster(islands) == {(11, 1), (12, 1), (11, 2), (12, 2)}
    assert T.max_square(set()) == {"size": 0, "x": 0, "y": 0}


def test_next_square_gap_finds_fewest_missing():
    tiles = {(x, y) for x in range(3) for y in range(3)} | {(3, 0), (3, 1)}
    gap = T.next_square_gap(tiles, 4)
    assert gap["missing"] == 16 - 11 and (gap["x"], gap["y"]) == (0, -1)  # ties go north-west
    assert T.next_square_gap(set(), 2) is None


def test_track_tiles_from_lat_lon_segments():
    x, y = T.to_tile_f(47.40, 8.50)
    w, s, e, n = T.tile_bounds(math.floor(x), math.floor(y))
    across = [(47.40, w - 0.001), (47.40, e + 0.001)]  # straight across one tile, into both neighbours
    assert T.track_tiles([across]) == {(math.floor(x) + d, math.floor(y)) for d in (-1, 0, 1)}
