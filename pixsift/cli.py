"""Command line: pixsift scan | embed | ui | report | delete-scan | db-check."""
import argparse
import subprocess
import sys
import time
from pathlib import Path


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pixsift", description="Find duplicate photos and quarantine them safely.")
    sub = parser.add_subparsers(dest="command", required=True)
    p_scan = sub.add_parser("scan", help="scan a photos folder (read-only) for exact and "
                                         "near duplicates")
    p_scan.add_argument("folder", help=r'any folder on any drive, e.g. "D:\Photos"')
    p_scan.add_argument("--no-exact", action="store_true", help="skip the SHA-256 exact check")
    p_scan.add_argument("--no-near", action="store_true", help="skip the pHash near check")
    p_scan.add_argument("--full", action="store_true",
                        help="read every file again (default: unchanged files take their "
                             "results from earlier scans)")
    p_emb = sub.add_parser("embed", help="CLIP for a saved scan: similar shots + text search "
                                         "(resumes where a stopped run left off)")
    p_emb.add_argument("--scan-id", type=int, help="default: latest scan")
    sub.add_parser("ui", help="open the review app in your browser")
    p_rep = sub.add_parser("report", help="print the numbers for a scan")
    p_rep.add_argument("--scan-id", type=int, help="default: latest scan")
    p_del = sub.add_parser("delete-scan", help="delete saved scans from the database (photos, "
                                               "quarantine and CLIP vectors are kept)")
    p_del.add_argument("scan_ids", type=int, nargs="+", metavar="ID")
    sub.add_parser("db-check", help="check the database connection and create/upgrade tables")
    return parser


def cmd_ui() -> int:
    from pixsift import config

    app = Path(__file__).parent / "ui" / "app.py"
    # Run from the project folder so Streamlit finds .streamlit/config.toml (the theme).
    return subprocess.call([sys.executable, "-m", "streamlit", "run", str(app)],
                           cwd=config.PROJECT_DIR)


def connect():
    """The database engine, or None after printing how to start the database."""
    from pixsift import config
    from pixsift.db import init_db

    print(f"Connecting to the database at {config.DATABASE_URL.split('@')[-1]} ...", flush=True)
    try:
        return init_db()
    except Exception as exc:
        print(f"Cannot reach the database: {exc}\n"
              "Is Docker Desktop running? Then run: docker compose up -d --wait")
        return None


def cmd_db_check(engine) -> int:
    print(f"Database OK: {engine.url.render_as_string(hide_password=True)}")
    return 0


def cmd_scan(engine, args) -> int:
    from pixsift import config
    from pixsift.report import format_report, scan_report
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
    try:
        scan_id = run_scan(args.folder, progress=show, engine=engine,
                           exact=not args.no_exact, near=not args.no_near,
                           reuse=config.REUSE_DEFAULT and not args.full)
    except (NotADirectoryError, ValueError) as exc:
        print(f"Cannot scan: {exc}")
        return 1
    print()
    print(format_report(scan_report(engine, scan_id)))
    return 0


def cmd_embed(engine, args) -> int:
    from pixsift.embed import embed_status, run_embed
    from pixsift.report import format_report, latest_scan_id, scan_report

    scan_id = args.scan_id or latest_scan_id(engine)
    if scan_id is None:
        print("No scans yet. Run: pixsift scan <folder>")
        return 1
    done, total = embed_status(engine, scan_id)
    if total and done >= total:
        print(f"CLIP already done for scan #{scan_id} ({total:,} images); rebuilding similar "
              "groups only.")
    elif done:
        print(f"Resuming CLIP for scan #{scan_id}: {done:,} of {total:,} images already have a "
              f"vector, {total - done:,} left.")
    print(f"CLIP for scan #{scan_id} (first run downloads the model, about 600 MB) ...",
          flush=True)
    started = time.perf_counter()

    def show(phase, done, total):
        rate = done / (time.perf_counter() - started)
        left = (total - done) / rate if rate else 0
        print(f"\r{phase}: {done:,}/{total:,}  {rate:,.1f} images/s  about {left / 60:,.0f} min "
              "left   ", end="", flush=True)

    result = run_embed(engine, scan_id, progress=show)
    print(f"\nSimilar groups: {result['similar_groups']:,}")
    print(format_report(scan_report(engine, scan_id)))
    return 0


def cmd_report(engine, args) -> int:
    from pixsift.report import format_report, latest_scan_id, scan_report

    scan_id = args.scan_id or latest_scan_id(engine)
    if scan_id is None:
        print("No scans yet. Run: pixsift scan <folder>")
        return 1
    print(format_report(scan_report(engine, scan_id)))
    return 0


def cmd_delete_scan(engine, args) -> int:
    from pixsift.store import delete_scans

    ids = sorted(set(args.scan_ids))
    answer = input(f"Delete scan(s) {', '.join(f'#{i}' for i in ids)} from the database? "
                   "This cannot be undone. Photos, quarantine and CLIP vectors are kept. "
                   "Type yes: ")
    if answer.strip().lower() != "yes":
        print("Nothing deleted.")
        return 1
    deleted, refused = delete_scans(engine, ids)
    for scan_id in deleted:
        print(f"Deleted scan #{scan_id}")
    for scan_id, why in refused.items():
        print(f"Kept scan #{scan_id}: {why}")
    return 1 if refused else 0


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "ui":
        return cmd_ui()
    engine = connect()
    if engine is None:
        return 2
    if args.command == "db-check":
        return cmd_db_check(engine)
    if args.command == "scan":
        return cmd_scan(engine, args)
    if args.command == "embed":
        return cmd_embed(engine, args)
    if args.command == "report":
        return cmd_report(engine, args)
    if args.command == "delete-scan":
        return cmd_delete_scan(engine, args)
    return 1


if __name__ == "__main__":
    sys.exit(main())
