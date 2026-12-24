"""Capture item metadata or resolve Cliloc IDs from Stealth or a local file."""

import argparse
import json
import struct
import sys
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path

_CAPTURE_DIR = Path(__file__).resolve().parents[1] / "captures"
_CLILOC_ENTRY = struct.Struct("<IBH")


def _tooltip_record(record):
    # Stealth bindings do not all use the same field names.
    if isinstance(record, Mapping):
        names = record.keys()
        read = record.get
    else:
        names = dir(record)

        def read(name):
            return getattr(record, name)

    fields = {
        name.replace("_", "").casefold(): name
        for name in names if isinstance(name, str) and not name.startswith("_")
    }
    id_field = next((fields[k] for k in ("clilocid", "cliloc", "id") if k in fields), None)
    if id_field is None:
        available = ", ".join(sorted(fields.values())) or "none"
        raise ValueError(
            f"{type(record).__name__}: no Cliloc ID field (fields: {available})"
        )
    params_field = next((fields[k] for k in ("params", "parameters") if k in fields), None)
    params = read(params_field) if params_field else None
    if isinstance(params, str):
        params = [params]
    return int(read(id_field) or 0), list(params or [])


def capture(client, serials, cliloc_ids, *, skip_missing=False):
    """Return a read-only snapshot of the requested items and Cliloc IDs."""
    ids = set(cliloc_ids)
    items = []
    missing = []
    for serial in dict.fromkeys(serials):
        item_type = int(client.GetType(serial) or 0)
        if not item_type:
            if skip_missing:
                missing.append(f"0x{serial:08X}")
                continue
            raise ValueError(f"No item type returned for serial 0x{serial:08X}.")
        tooltips = []
        warnings = []
        for record in client.GetTooltipRec(serial) or []:
            try:
                cliloc_id, params = _tooltip_record(record)
            except (AttributeError, TypeError, ValueError) as exc:
                warnings.append(str(exc))
                continue
            if cliloc_id <= 0:
                continue
            ids.add(cliloc_id)
            tooltips.append({"id": cliloc_id, "params": params})
        item = {
            "serial": f"0x{serial:08X}",
            "type_id": f"0x{item_type:04X}",
            "tooltips": tooltips,
        }
        if warnings:
            item["tooltip_warnings"] = list(dict.fromkeys(warnings))
        items.append(item)

    clilocs = {}
    lookup_warnings = {}
    for cliloc_id in sorted(ids):
        key = str(cliloc_id)
        try:
            clilocs[key] = client.GetClilocByID(cliloc_id, []) or None
        except ConnectionError:
            raise
        except (AttributeError, OSError, RuntimeError, TypeError, ValueError) as exc:
            clilocs[key] = None
            lookup_warnings[key] = str(exc)
    snapshot = {"items": items, "clilocs": clilocs}
    if lookup_warnings:
        snapshot["cliloc_warnings"] = lookup_warnings
    if missing:
        snapshot["missing_item_serials"] = missing
    return snapshot


def _container_items(client, serial):
    if not client.IsContainer(serial):
        raise ValueError(f"0x{serial:08X} is not a container.")
    # Wildcard type and hue. Stealth searches only items it already knows about.
    first = client.FindTypeEx(0xFFFF, 0xFFFF, serial, True)
    if not first:
        return []
    found = [int(first), *(int(item) for item in (client.GetFindedList() or ()) if item)]
    return list(dict.fromkeys(found))


def load_cliloc_file(path: Path, cliloc_ids=None):
    """Read an uncompressed Cliloc file, optionally selecting specific IDs."""
    requested = set(cliloc_ids) if cliloc_ids is not None else None
    clilocs = {}
    with path.open("rb") as source:
        header = source.read(6)
        if len(header) != 6:
            raise ValueError("Truncated Cliloc file header.")
        if header[3] == 0x8E:
            raise ValueError("This Cliloc file is compressed; provide an uncompressed copy.")
        while True:
            entry = source.read(_CLILOC_ENTRY.size)
            if not entry:
                break
            if len(entry) != _CLILOC_ENTRY.size:
                raise ValueError("Truncated Cliloc entry header.")
            cliloc_id, _flags, length = _CLILOC_ENTRY.unpack(entry)
            text = source.read(length)
            if len(text) != length:
                raise ValueError(f"Truncated text for Cliloc {cliloc_id}.")
            if requested is None or cliloc_id in requested:
                clilocs[str(cliloc_id)] = text.decode("utf-8")
    snapshot = {"file": path.name, "clilocs": clilocs}
    if requested is not None:
        snapshot["missing_cliloc_ids"] = sorted(requested - {int(key) for key in clilocs})
    return snapshot


def load_cliloc_ids(path: Path):
    """Read the cliloc_ids array emitted by the ServUO crafting exporter."""
    with path.open("r", encoding="utf-8") as source:
        data = json.load(source)
    ids = data.get("cliloc_ids") if isinstance(data, Mapping) else None
    if not isinstance(ids, list):
        raise TypeError("JSON must contain a cliloc_ids array.")
    normalized = set()
    for value in ids:
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise ValueError(f"Invalid Cliloc ID in {path}: {value!r}.")
        normalized.add(value)
    return sorted(normalized)


def _write_snapshot(snapshot, path, *, default_prefix=None):
    text = json.dumps(snapshot, ensure_ascii=False, indent=2)
    if path is None and default_prefix is not None:
        _CAPTURE_DIR.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        path = _CAPTURE_DIR / f"{default_prefix}-{timestamp}.json"
    if path is None:
        print(text)
    else:
        with path.open("x", encoding="utf-8") as output:
            output.write(text + "\n")
        print(f"Saved capture to {path.resolve()}")


def _positive_id(value):
    try:
        number = int(value, 0)
    except ValueError:
        raise argparse.ArgumentTypeError(f"Invalid ID: {value}") from None
    if not 0 < number <= 0xFFFFFFFF:
        raise argparse.ArgumentTypeError(f"ID out of range: {value}")
    return number


def _script_args(argv):
    # Stealth's Python launcher passes the script path and a numeric token.
    # Strip only that launcher signature; leave normal CLI errors intact.
    if (
        len(argv) == 2
        and argv[1].isascii()
        and argv[1].isdecimal()
        and Path(argv[0]).resolve() == Path(__file__).resolve()
    ):
        return []
    return argv


def main(argv=None):
    """Capture selected items, resolve ID lists, or export a local Cliloc file."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--item", action="append", type=_positive_id, default=[],
        help="Object serial (not art ID); repeat for multiple items.",
    )
    parser.add_argument(
        "--cliloc", action="append", type=_positive_id, default=[],
        help="Cliloc ID; repeat for multiple IDs.",
    )
    parser.add_argument(
        "--cliloc-ids-json", type=Path,
        help="JSON file with a cliloc_ids array (for example, ServUO export output).",
    )
    parser.add_argument(
        "--container", action="append", type=_positive_id, default=[],
        help="Scan known contents of an opened container by serial; repeatable.",
    )
    parser.add_argument(
        "--cliloc-file", type=Path,
        help="Export a local uncompressed Cliloc file without connecting to Stealth.",
    )
    parser.add_argument("--source", help="Optional shard, client build, and locale label.")
    parser.add_argument("--output", type=Path, help="Write to the specified new JSON file.")
    args = parser.parse_args(_script_args(sys.argv[1:]) if argv is None else argv)

    try:
        cliloc_ids = load_cliloc_ids(args.cliloc_ids_json) if args.cliloc_ids_json else []
    except (OSError, json.JSONDecodeError, TypeError, ValueError) as exc:
        parser.error(f"Could not read Cliloc IDs: {exc}")
    if args.cliloc_ids_json and not cliloc_ids:
        parser.error(f"No Cliloc IDs found in {args.cliloc_ids_json}.")

    if args.cliloc_file:
        if args.item or args.container or args.cliloc:
            parser.error("--cliloc-file cannot be combined with live capture options.")
        try:
            snapshot = load_cliloc_file(args.cliloc_file, cliloc_ids or None)
            if args.source:
                snapshot["source"] = args.source
            _write_snapshot(snapshot, args.output, default_prefix="clilocs")
        except (OSError, ValueError) as exc:
            parser.exit(1, f"Could not export Cliloc file: {exc}\n")
        return

    import stealth

    if not args.item and not args.cliloc and not args.container and not cliloc_ids:
        print("Target an item or opened container within 15 seconds.", file=sys.stderr)
        stealth.ClientRequestObjectTarget()
        response = (
            stealth.ClientTargetResponse() if stealth.WaitForClientTargetResponse(15000)
            else None
        )
        serial = int((response or {}).get("ID") or 0)
        if not serial:
            parser.exit(1, "No item selected.\n")
        if stealth.IsContainer(serial):
            args.container.append(serial)
        else:
            args.item.append(serial)

    try:
        serials = list(args.item)
        containers = []
        for serial in dict.fromkeys(args.container):
            contents = _container_items(stealth, serial)
            serials.extend(contents)
            containers.append({"serial": f"0x{serial:08X}", "items_found": len(contents)})
        snapshot = capture(
            stealth,
            serials,
            [*args.cliloc, *cliloc_ids],
            skip_missing=bool(containers),
        )
        if containers:
            snapshot["containers"] = containers
            snapshot["type_ids"] = sorted({item["type_id"] for item in snapshot["items"]})
            if not snapshot["items"]:
                print("No known contents. Open the container and try again.", file=sys.stderr)
        if args.source:
            snapshot["source"] = args.source
        _write_snapshot(snapshot, args.output, default_prefix="items" if containers else None)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Could not capture metadata: {exc}\n")


if __name__ == "__main__":
    main()
