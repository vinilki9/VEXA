"""Run focused regression checks and optional builds on Windows or Linux.

Run from the full TEST project after applying the patch:
    python tools/verify_fix67.py
    python tools/verify_fix67.py --android --web --server-host 10.0.2.2
The runner uses dependencies already installed in the selected environment.
"""
import argparse
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys


TESTS = [
    "test_pricing.py", "test_price_breakdown.py", "test_passenger_location_sql.py",
    "test_position_ttl_70.py", "test_order_diagnostics_69.py", "test_dispatch_monitoring_67.py", "test_dispatch_heartbeat_schema_67.py", "test_admin_summary_66.py",
    "test_driver_order_contract_65.py", "test_order_indexes_65.py",
    "test_dispatch_retries_52.py", "test_support_receipts_64.py",
]


def run(command, directory, environment):
    print("\n" + " ".join(str(part) for part in command), flush=True)
    try:
        completed = subprocess.run(command, cwd=directory, env=environment, check=False)
        return completed.returncode == 0
    except OSError as error:
        print(str(error), file=sys.stderr)
        return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--android", action="store_true", help="Build both Android debug APKs")
    parser.add_argument("--web", action="store_true", help="Run both web builds and the session-race test")
    parser.add_argument("--server-host", default="10.0.2.2", help="Direct debug server host")
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9.-]{1,253}", args.server_host):
        parser.error("--server-host must contain a hostname or IPv4 address without a port")
    root = Path(__file__).resolve().parents[1]
    environment = os.environ.copy()
    environment["PYTHONPATH"] = str(root / "backend") + os.pathsep + environment.get("PYTHONPATH", "")
    outcomes = []
    outcomes.append(run([sys.executable, "-m", "compileall", "-q", "backend/app", "backend/migrations"], root, environment))
    for pattern in TESTS:
        path = root / "backend" / "tests" / pattern
        if not path.is_file():
            print("Missing test file " + str(path), file=sys.stderr)
            outcomes.append(False)
            continue
        outcomes.append(run([sys.executable, "-m", "unittest", "discover",
                             "-s", "backend/tests", "-p", pattern], root, environment))
    if args.web:
        npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
        node = shutil.which("node")
        if not npm or not node:
            print("Install Node.js and project web dependencies before --web.", file=sys.stderr)
            outcomes.append(False)
        else:
            for project in ("dispatcher", "platform-admin"):
                outcomes.append(run([npm, "run", "build"], root / project, environment))
            outcomes.append(run([node, "tests/session-races.cjs"], root / "dispatcher", environment))
    if args.android:
        for project in ("client", "driver"):
            directory = root / "android" / project
            wrapper = directory / ("gradlew.bat" if os.name == "nt" else "gradlew")
            command = [str(wrapper)] if os.name == "nt" else ["bash", str(wrapper)]
            outcomes.append(run(command + [":app:assembleDebug", "-PvexaPreview=false",
                "-PvexaDirectLocal=true", "-PvexaServerHost=" + args.server_host], directory, environment))
    print("\nSuccessful steps " + str(sum(outcomes)) + "/" + str(len(outcomes)))
    return 0 if all(outcomes) else 1


if __name__ == "__main__":
    raise SystemExit(main())
