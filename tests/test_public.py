"""Public smoke tests for the AVIF still image exercise."""

from __future__ import annotations

import pytest

from avifbox import (
    STAGES,
    check_file,
    grid_dims,
    item_dims,
    parse_file,
    pixel_budget,
    primary_item,
    profile,
    resolve_props,
)


def item(identifier, kind="av01", size=4096, alpha=False, rows=None, cols=None,
         tiles=None):
    entry = {"id": identifier, "type": kind, "size": size, "alpha": alpha}
    if kind == "grid":
        entry["grid"] = {"rows": rows, "cols": cols, "tiles": list(tiles or ())}
    return entry


def prop(identifier, width=64, height=64, pixi=8):
    return {"item": identifier, "ispe": {"w": width, "h": height}, "pixi": pixi}


def avif(major="avif", compatible=("avif", "mif1"), primary=1,
         items=None, props=None):
    return {
        "ftyp": {"major": major, "compatible": list(compatible)},
        "meta": {
            "primary": primary,
            "items": list(items if items is not None else [item(1)]),
            "props": list(props if props is not None else [prop(1)]),
        },
    }


def grid_file(rows=1, cols=2):
    tiles = [2 + index for index in range(rows * cols)]
    items = [item(1, kind="grid", size=0, rows=rows, cols=cols, tiles=tiles)]
    props = []
    for tile in tiles:
        items.append(item(tile))
        props.append(prop(tile))
    return avif(primary=1, items=items, props=props)


def test_profile_and_brand_gate():
    prof = profile()
    assert prof["stages"] == list(STAGES)
    assert prof["max_pixels"] == 8000000 and prof["pixis"] == [8, 10, 12]
    assert parse_file(avif())["brands"] == ["avif", "mif1"]
    with pytest.raises(ValueError):
        parse_file(avif(compatible=("mif1",)))
    with pytest.raises(ValueError):
        profile("loose")


def test_primary_item_may_be_a_grid():
    document = grid_file(rows=1, cols=2)
    assert primary_item(document)["type"] == "grid"
    out = check_file(document)
    assert out["state"] == "valid" and out["primary"] == 1
    assert out["dims"] == {"width": 128, "height": 64}


def test_props_must_point_at_real_items():
    ghost = avif(items=[item(1), item(2)], props=[prop(1), prop(2), prop(9)])
    with pytest.raises(ValueError):
        parse_file(ghost)
    assert check_file(ghost)["stage"] == "item"
    assert resolve_props(avif(), 1) == ({"w": 64, "h": 64}, 8)
    with pytest.raises(ValueError):
        resolve_props(avif(), 4)


def test_non_square_grid_geometry():
    document = grid_file(rows=1, cols=2)
    state = parse_file(document)
    assert grid_dims(document, state["items"][1]) == {"width": 128, "height": 64}
    assert item_dims(document, state["items"][1]) == {"width": 128, "height": 64}
    assert item_dims(document, state["items"][2]) == {"width": 64, "height": 64}


def test_pixel_budget_skips_tiles():
    document = grid_file(rows=2, cols=3)
    assert pixel_budget(document) == 192 * 128
    out = check_file(document)
    assert out["pixels"] == 24576 and out["tiles"] == 6 and out["items"] == 7
    assert out["dims"] == {"width": 192, "height": 128}
    assert out["stages"] == list(STAGES)