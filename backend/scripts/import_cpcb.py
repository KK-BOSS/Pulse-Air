"""Import archived CPCB station files (hourly CSV) as raw readings.

Run from the backend folder, venv active:
    python scripts/import_cpcb.py --dry-run     # report only, nothing is written
    python scripts/import_cpcb.py               # import all three stations
    python scripts/import_cpcb.py --sites 301   # one station

The CSV files are read-only. Raw readings are never overwritten; running the import
again skips everything that is already stored.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app
from services import cpcb_import_service as svc


def main():
    here = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--db-dir", type=Path, default=here.parents[1] / "Database")
    parser.add_argument("--sites", type=int, nargs="+", default=sorted(svc.STATIONS))
    parser.add_argument("--dry-run", action="store_true", help="do everything except writing to the database")
    args = parser.parse_args()

    try:
        files = svc.find_files(args.db_dir, args.sites)
    except svc.ImportError_ as exc:
        sys.exit(str(exc))
    if not files:
        sys.exit(f"No CPCB files found in {args.db_dir}")

    app = create_app()
    with app.app_context():
        print(f"Database: {app.config['SQLALCHEMY_DATABASE_URI']}")
        print("DRY RUN - nothing will be written\n" if args.dry_run else "")
        for site in args.sites:
            try:
                r = svc.import_station(files, site, dry_run=args.dry_run)
            except svc.ImportError_ as exc:
                print(f"site {site}: {exc}")
                continue
            print(f"{r.sensor_id}  (site {site}, {r.files} files)")
            print(f"  rows read {r.rows_read} | inserted {r.inserted} | already stored {r.skipped_existing} "
                  f"| all-missing skipped {r.skipped_all_missing} | duplicate timestamps {r.duplicate_timestamps}")
            print(f"  range (UTC) {r.first_utc} -> {r.last_utc}")
            print(f"  missing values (stored as NULL): {r.nulls}")
            if r.invalid_to_null:
                print(f"  invalid values stored as NULL: {r.invalid_to_null}")


if __name__ == "__main__":
    main()
