"""Export one retained raw poll from a local SQLite database."""

import argparse
import gzip
from contextlib import closing
from pathlib import Path

from history_storage import connect


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("poll_id", type=int)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with closing(connect(args.database, read_only=True)) as connection:
        row = connection.execute("SELECT raw_payload_gzip FROM polls WHERE id=?", (args.poll_id,)).fetchone()
    if row is None or row["raw_payload_gzip"] is None:
        parser.exit(1, "The selected poll has no retained raw payload.\n")
    try:
        with args.output.open("xb") as output:
            output.write(gzip.decompress(row["raw_payload_gzip"]))
    except FileExistsError:
        parser.exit(1, "The output file already exists.\n")


if __name__ == "__main__":
    main()
