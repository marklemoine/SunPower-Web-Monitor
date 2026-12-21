"""List or update metadata on an existing inverter by its serial number."""

import argparse
import json
from contextlib import closing
from pathlib import Path

from history import gateway_id, inventory
from history_config import load_config
from history_storage import connect


FIELDS = ("name", "roof_group", "orientation", "rated_watts", "display_order")


def save_panel_metadata(db, gateway, serial, edits):
    if not edits or edits.keys() - set(FIELDS):
        raise ValueError("Provide supported panel metadata fields to update")
    for key, value in edits.items():
        if value is None:
            continue
        if key in ("rated_watts", "display_order"):
            if type(value) is not int or value < 1:
                raise ValueError(f"{key} must be a positive integer")
        elif not isinstance(value, str) or len(value) > 120 or not value.strip():
            raise ValueError(f"{key} must be a nonempty string of up to 120 characters")
    with db:
        device = db.execute("SELECT id FROM devices WHERE gateway_id=? AND kind='inverter' AND serial=?",
                            (gateway, serial)).fetchone()
        if device is None:
            raise ValueError("The serial does not match an inverter on the configured gateway")
        columns = ", ".join(edits)
        values = ", ".join("?" for _ in edits)
        updates = ", ".join(f"{key}=excluded.{key}" for key in edits)
        db.execute(f"""INSERT INTO panel_metadata (device_id, {columns}) VALUES (?, {values})
                    ON CONFLICT(device_id) DO UPDATE SET {updates}""", (device["id"], *edits.values()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list")
    edit = commands.add_parser("set")
    edit.add_argument("serial")
    edit.add_argument("--name")
    edit.add_argument("--roof-group")
    edit.add_argument("--orientation")
    edit.add_argument("--rated-watts", type=int)
    edit.add_argument("--display-order", type=int)
    edit.add_argument("--clear", action="append", choices=FIELDS, default=[])
    args = parser.parse_args()
    config = load_config(args.config, require_credentials=False)
    if not config.database.is_file():
        parser.error("the telemetry database does not exist")
    with closing(connect(config.database, read_only=args.command == "list")) as db:
        gateway = gateway_id(db, config)
        if args.command == "list":
            print(json.dumps(inventory(db, gateway, "inverter"), ensure_ascii=True, indent=2))
            return
        if db.execute("PRAGMA user_version").fetchone()[0] < 3:
            parser.error("start the updated collector once to migrate the existing database")
        edits = {key: getattr(args, key) for key in FIELDS if getattr(args, key) is not None}
        if edits.keys() & set(args.clear):
            parser.error("a field cannot be set and cleared in the same command")
        edits.update(dict.fromkeys(args.clear))
        try:
            save_panel_metadata(db, gateway, args.serial, edits)
        except ValueError as error:
            parser.error(str(error))


if __name__ == "__main__":
    main()
