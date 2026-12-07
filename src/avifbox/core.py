"""AVIF still-image gate: brands, meta items, grid geometry and pixel budget."""

from __future__ import annotations

ERROR = "invalid avif file"
STAGES = ("ftyp", "meta", "item", "grid", "policy")
POLICIES = ("strict", "relaxed")
DEFAULT_POLICY = "strict"
MAJORS = ("avif", "avis")
BRANDS = ("avif", "avis", "mif1", "miaf", "msf1")
TYPES = ("av01", "grid")
PIXIS = (8, 10, 12)
TOKEN = frozenset("abcdefghijklmnopqrstuvwxyz0123456789")
MAX_BRANDS = 6
MAX_ITEMS = 8
MAX_PROPS = 8
MAX_DIM = 4096
MAX_GRID = 4
MAX_PIXELS = 8000000
MAX_SIZE = 1000000


class Reject(ValueError):
    """Validation failure that remembers the stage which rejected the input."""

    def __init__(self, stage):
        super().__init__(ERROR)
        self.stage = stage


def _count(value, low, high, stage):
    if not isinstance(value, int) or isinstance(value, bool):
        raise Reject(stage)
    if not low <= value <= high:
        raise Reject(stage)
    return value


def _token(value, stage):
    if not isinstance(value, str) or not 1 <= len(value) <= 8:
        raise Reject(stage)
    if any(char not in TOKEN for char in value):
        raise Reject(stage)
    return value


def _power(value, stage):
    number = _count(value, 1, MAX_DIM, stage)
    if number & (number - 1):
        raise Reject(stage)
    return number


def profile(policy=DEFAULT_POLICY):
    """Report the vocabulary, the stage order and the image budgets."""
    if policy not in POLICIES:
        raise ValueError(ERROR)
    return {
        "policy": policy,
        "policies": list(POLICIES),
        "stages": list(STAGES),
        "majors": list(MAJORS),
        "brands": list(BRANDS),
        "types": list(TYPES),
        "pixis": list(PIXIS),
        "max_items": MAX_ITEMS,
        "max_dim": MAX_DIM,
        "max_grid": MAX_GRID,
        "max_pixels": MAX_PIXELS,
    }


def parse_file(document):
    """Validate ftyp, meta items and properties; return the normalised view."""
    if not isinstance(document, dict):
        raise Reject("ftyp")
    if set(document) != {"ftyp", "meta"}:
        raise Reject("ftyp")
    ftyp = document["ftyp"]
    if not isinstance(ftyp, dict) or set(ftyp) != {"major", "compatible"}:
        raise Reject("ftyp")
    major = _token(ftyp["major"], "ftyp")
    if major not in MAJORS:
        raise Reject("ftyp")
    compatible = ftyp["compatible"]
    if not isinstance(compatible, list) or not 1 <= len(compatible) <= MAX_BRANDS:
        raise Reject("ftyp")
    brands = []
    for brand in compatible:
        token = _token(brand, "ftyp")
        if token in brands:
            raise Reject("ftyp")
        brands.append(token)
    if major not in brands:
        raise Reject("ftyp")

    meta = document["meta"]
    if not isinstance(meta, dict) or set(meta) != {"primary", "items", "props"}:
        raise Reject("meta")
    primary = _count(meta["primary"], 1, 16, "meta")
    items = meta["items"]
    if not isinstance(items, list) or not 1 <= len(items) <= MAX_ITEMS:
        raise Reject("meta")
    kept = {}
    order = []
    for raw in items:
        if not isinstance(raw, dict):
            raise Reject("item")
        kind = raw.get("type")
        if kind == "grid":
            expected = {"id", "type", "size", "alpha", "grid"}
        elif kind == "av01":
            expected = {"id", "type", "size", "alpha"}
        else:
            raise Reject("item")
        if set(raw) != expected:
            raise Reject("item")
        identifier = _count(raw["id"], 1, 16, "item")
        if identifier in kept:
            raise Reject("item")
        size = _count(raw["size"], 0, MAX_SIZE, "item")
        if not isinstance(raw["alpha"], bool):
            raise Reject("item")
        entry = {
            "id": identifier,
            "type": kind,
            "size": size,
            "alpha": raw["alpha"],
        }
        if kind == "grid":
            grid = raw["grid"]
            if not isinstance(grid, dict) or set(grid) != {"rows", "cols", "tiles"}:
                raise Reject("item")
            rows = _count(grid["rows"], 1, MAX_GRID, "item")
            cols = _count(grid["cols"], 1, MAX_GRID, "item")
            tiles = grid["tiles"]
            if not isinstance(tiles, list):
                raise Reject("item")
            entry["grid"] = {"rows": rows, "cols": cols, "tiles": list(tiles)}
        kept[identifier] = entry
        order.append(identifier)
    if primary not in kept:
        raise Reject("meta")
    if kept[primary]["type"] not in TYPES:
        raise Reject("meta")
    alphas = [item for item in kept.values() if item["alpha"]]
    if len(alphas) > 1:
        raise Reject("item")
    if alphas and alphas[0]["id"] == primary:
        raise Reject("item")

    props = meta["props"]
    if not isinstance(props, list) or not 1 <= len(props) <= MAX_PROPS:
        raise Reject("item")
    resolved = {}
    for raw in props:
        if not isinstance(raw, dict) or set(raw) != {"item", "ispe", "pixi"}:
            raise Reject("item")
        identifier = _count(raw["item"], 1, 16, "item")
        if identifier not in kept:
            raise Reject("item")
        if identifier in resolved:
            raise Reject("item")
        ispe = raw["ispe"]
        if not isinstance(ispe, dict) or set(ispe) != {"w", "h"}:
            raise Reject("item")
        width = _power(ispe["w"], "item")
        height = _power(ispe["h"], "item")
        pixi = _count(raw["pixi"], 0, 16, "item")
        if pixi not in PIXIS:
            raise Reject("item")
        resolved[identifier] = {"ispe": {"w": width, "h": height}, "pixi": pixi}
    for identifier, item in kept.items():
        if item["type"] == "av01" and identifier not in resolved:
            raise Reject("item")
        if item["type"] == "grid" and identifier in resolved:
            raise Reject("item")
    for item in kept.values():
        if item["type"] != "grid":
            continue
        if item["size"] != 0:
            raise Reject("grid")
        grid = item["grid"]
        if len(grid["tiles"]) != grid["rows"] * grid["cols"]:
            raise Reject("grid")
        if len(set(grid["tiles"])) != len(grid["tiles"]):
            raise Reject("grid")
        for tile in grid["tiles"]:
            if not isinstance(tile, int) or isinstance(tile, bool):
                raise Reject("grid")
            if tile not in kept:
                raise Reject("grid")
            if kept[tile]["type"] != "av01":
                raise Reject("grid")
    return {
        "major": major,
        "brands": brands,
        "primary": primary,
        "items": kept,
        "order": order,
        "props": resolved,
    }


def primary_item(document):
    """Return the primary item record of one file."""
    state = parse_file(document)
    return state["items"][state["primary"]]


def resolve_props(document, identifier):
    """Return the property record of one item; a missing record rejects."""
    state = parse_file(document)
    if identifier not in state["props"]:
        raise Reject("item")
    return dict(state["props"][identifier]["ispe"]), state["props"][identifier]["pixi"]


def grid_dims(document, item, uniform=True):
    """Decode the display size of one grid item from its tile properties."""
    state = parse_file(document)
    if item["type"] != "grid":
        raise Reject("grid")
    grid = item["grid"]
    tiles = grid["tiles"]
    if len(tiles) != grid["rows"] * grid["cols"]:
        raise Reject("grid")
    sizes = []
    for tile in tiles:
        if tile not in state["props"]:
            raise Reject("grid")
        sizes.append(state["props"][tile]["ispe"])
    if uniform and len({(entry["w"], entry["h"]) for entry in sizes}) != 1:
        raise Reject("grid")
    width = max(entry["w"] for entry in sizes)
    height = max(entry["h"] for entry in sizes)
    return {"width": grid["cols"] * width, "height": grid["rows"] * height}


def item_dims(document, item, uniform=True):
    """Display size of any item: a grid expands through its tiles."""
    state = parse_file(document)
    if item["type"] == "grid":
        return grid_dims(document, item, uniform)
    record = state["props"].get(item["id"])
    if record is None:
        raise Reject("item")
    return {"width": record["ispe"]["w"], "height": record["ispe"]["h"]}


def pixel_budget(document, uniform=True):
    """Sum the display pixels of non-tile items only."""
    state = parse_file(document)
    tiles = set()
    for item in state["items"].values():
        if item["type"] == "grid":
            tiles.update(item["grid"]["tiles"])
    total = 0
    for identifier in state["order"]:
        if identifier in tiles:
            continue
        dims = item_dims(document, state["items"][identifier], uniform)
        total += dims["width"] * dims["height"]
    return total


def _reject(stage, reason, policy):
    return {
        "state": "rejected",
        "stage": stage,
        "reason": reason,
        "stages": list(STAGES[: STAGES.index(stage) + 1]),
        "policy": policy,
        "primary": 0,
        "items": 0,
        "tiles": 0,
        "pixels": 0,
        "dims": None,
    }


def check_file(document, policy=DEFAULT_POLICY):
    """Run ftyp, meta, item, grid and policy over one avif file."""
    if policy not in POLICIES:
        raise ValueError(ERROR)
    reasons = {
        "ftyp": "brand_shape",
        "meta": "meta_shape",
        "item": "item_shape",
        "grid": "grid_geometry",
    }
    try:
        state = parse_file(document)
    except Reject as exc:
        return _reject(exc.stage, reasons[exc.stage], policy)
    uniform = policy == "strict"
    try:
        dims = item_dims(document, state["items"][state["primary"]], uniform)
        pixels = pixel_budget(document, uniform)
    except Reject as exc:
        return _reject(exc.stage, reasons[exc.stage], policy)
    limit = MAX_PIXELS if policy == "strict" else MAX_PIXELS * 2
    if pixels > limit:
        return _reject("policy", "pixel_budget", policy)
    tiles = sum(
        len(item["grid"]["tiles"])
        for item in state["items"].values()
        if item["type"] == "grid"
    )
    return {
        "state": "valid",
        "stage": "policy",
        "reason": "",
        "stages": list(STAGES),
        "policy": policy,
        "primary": state["primary"],
        "items": len(state["items"]),
        "tiles": tiles,
        "pixels": pixels,
        "dims": dims,
    }