"""Command line: pixsift scan | ui | report | db-check."""
import argparse
import subprocess
import sys
from pathlib import Path


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="pixsift", description="Find duplicate photos and quarantine them safely.")
    sub = parser.add_subparsers(dest="command", required=True)
    p_scan = sub.add_parser("scan", help="scan a photos folder (read-only) for exact and "
                                         "near duplicates")
    p_scan.add_argument("folder", help=r'any folder on any drive, e.g. "D:\Photos"')
    p_scan.add_argument("--no-exact", action="store_true", help="skip the SHA-256 exact check")
    p_scan.add_argument("--no-near", action="store_true", help="skip the pHash near check")
    sub.add_parser("ui", help="open the review app in your browser")
    p_rep = sub.add_parser("report", help="print the numbers for a scan")
    p_rep.add_argument("--scan-id", type=int, help="default: latest scan")
    sub.add_parser("db-check", help="check the database connection and create/upgrade tables")
    args = parser.parse_args(argv)

    if args.command == "ui":
        from pixsift import config

        app = Path(__file__).with_name("ui.py")
        # Run from the project folder so Streamlit finds .streamlit/config.toml (the theme).
        return subprocess.call([sys.executable, "-m", "streamlit", "run", str(app)],
                               cwd=config.PROJECT_DIR)

    from pixsift import config
    from pixsift.db import init_db
    from pixsift.report import format_report, latest_scan_id, scan_report

    print(f"Connecting to the database at {config.DATABASE_URL.split('@')[-1]} ...", flush=True)
    try:
        engine = init_db()
    except Exception as exc:
        print(f"Cannot reach the database: {exc}\n"
              "Is Docker Desktop running? Then run: docker compose up -d --wait")
        return 2

    if args.command == "db-check":
        print(f"Database OK: {engine.url.render_as_string(hide_password=True)}")
        return 0
    if args.command == "scan":
        from pixsift.scan import run_scan

        last = {"phase": None}

        def show(phase, done, total):
            if phase != last["phase"]:
                print("" if last["phase"] is None else "\n", end="")
                last["phase"] = phase
            line = f"{phase}: {done:,}/{total:,}" if total else f"{phase}..."
            print("\r" + line, end="", flush=True)

        if args.no_exact and args.no_near:
            print("Nothing to do: --no-exact and --no-near switch off both checks.")
            return 1
        scan_id = run_scan(args.folder, progress=show, engine=engine,
                           exact=not args.no_exact, near=not args.no_near)
        print()
        print(format_report(scan_report(engine, scan_id)))
        return 0
    if args.command == "report":
        scan_id = args.scan_id or latest_scan_id(engine)
        if scan_id is None:
            print("No scans yet. Run: pixsift scan <folder>")
            return 1
        print(format_report(scan_report(engine, scan_id)))
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
