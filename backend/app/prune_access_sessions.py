"""Optional maintenance: python -m app.prune_access_sessions --retention-days 30."""
import argparse
from datetime import timedelta
from app.access_sessions import prune_expired_sessions, utcnow
from app.database import SessionLocal

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--retention-days", type=int, required=True)
    args = parser.parse_args()
    if not 1 <= args.retention_days <= 365:
        parser.error("retention must be 1..365 days")
    with SessionLocal() as db:
        count = prune_expired_sessions(db, utcnow() - timedelta(days=args.retention_days))
        db.commit()
    print(f"Expired sessions removed: {count}")

if __name__ == "__main__":
    main()
