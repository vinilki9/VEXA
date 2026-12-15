"""Read-only internal accounting reconciliation; NOT a bank reconciliation.

CLI prints aggregate counts only, never driver IDs, credentials or amounts.
Run on a restored copy before deployment; does not repair or credit anything.
"""
import json
from sqlalchemy import select, func, and_, or_, cast, String, BigInteger, case, literal, text
from sqlalchemy.orm import Session, aliased
from app.models import (DriverWallet, DriverWalletTransaction, DriverPayoutRequest,
                        DriverFinanceTransaction, TripPaymentConfirmation, Order, DriverProfile,
                        DriverPayoutMethod)


def reconcile(db: Session) -> dict[str, int]:
    w, t, p = DriverWallet, DriverWalletTransaction, DriverPayoutRequest
    f, c = DriverFinanceTransaction, TripPaymentConfirmation
    ledger = select(t.driver_user_id.label('driver'),
                    func.sum(t.balance_change_kopecks).label('balance'),
                    func.sum(t.reserved_change_kopecks).label('reserved')).group_by(t.driver_user_id).subquery()
    pending = select(p.driver_user_id.label('driver'), func.sum(p.amount_kopecks).label('amount')).where(
        p.status.in_(['pending', 'processing'])).group_by(p.driver_user_id).subquery()
    def count(stmt):
        return int(db.scalar(stmt.execution_options(autoflush=False)) or 0)
    credits = select(t.order_id.label('order_id'), t.driver_user_id.label('driver'),
                     func.count(t.id).label('n'), func.sum(t.balance_change_kopecks).label('amount')).where(
        t.transaction_type == 'electronic_earning_credit').group_by(t.order_id,t.driver_user_id).subquery()
    report = {
        'wallets': count(select(func.count()).select_from(w)),
        'missing_wallets': count(select(func.count()).select_from(DriverProfile).outerjoin(w, w.driver_user_id == DriverProfile.user_id).where(w.driver_user_id.is_(None))),
        'balance_ledger_mismatches': count(select(func.count()).select_from(w).outerjoin(ledger, ledger.c.driver == w.driver_user_id).where(w.balance_kopecks != func.coalesce(ledger.c.balance, 0))),
        'reserve_ledger_mismatches': count(select(func.count()).select_from(w).outerjoin(ledger, ledger.c.driver == w.driver_user_id).where(w.reserved_kopecks != func.coalesce(ledger.c.reserved, 0))),
        'reserve_request_mismatches': count(select(func.count()).select_from(w).outerjoin(pending, pending.c.driver == w.driver_user_id).where(w.reserved_kopecks != func.coalesce(pending.c.amount, 0))),
        'credits_without_matching_finance_or_payment': count(select(func.count()).select_from(credits).outerjoin(f, and_(f.order_id == credits.c.order_id, f.driver_user_id == credits.c.driver, f.transaction_type == 'completed_trip')).outerjoin(c, c.order_id == credits.c.order_id).outerjoin(Order, Order.id == credits.c.order_id).where((f.id.is_(None)) | (c.order_id.is_(None)) | (Order.id.is_(None)) | (Order.status != 'completed') | (Order.payment_method.not_in(['card','sbp'])) | (c.amount_kopecks != f.fare_kopecks) | (credits.c.n != 1) | (credits.c.amount != f.driver_earning_kopecks))),
        'confirmed_completed_awaiting_credit': count(select(func.count()).select_from(f).join(c, c.order_id == f.order_id).join(Order, Order.id == f.order_id).outerjoin(credits, and_(credits.c.order_id == f.order_id, credits.c.driver == f.driver_user_id)).where(f.transaction_type == 'completed_trip', Order.status == 'completed', Order.payment_method.in_(['card','sbp']), credits.c.order_id.is_(None))),
        'mock_confirmations': count(select(func.count()).select_from(c).where(c.provider == 'mock')),
        'mock_payouts': count(select(func.count()).select_from(p).where(p.provider == 'mock')),
    }
    report.update(reconcile_operations(db))
    return report


def _uuid_text(column):
    # SQLAlchemy UUID storage differs: SQLite uses hex, PostgreSQL dashed text.
    raw = func.replace(cast(column, String), '-', '')
    return (func.substr(raw, 1, 8) + literal('-') + func.substr(raw, 9, 4)
            + literal('-') + func.substr(raw, 13, 4) + literal('-')
            + func.substr(raw, 17, 4) + literal('-') + func.substr(raw, 21, 12))


def _key(prefix, column, suffix):
    return literal(prefix) + _uuid_text(column) + literal(suffix)


def reconcile_operations(db: Session) -> dict[str, int]:
    """Detect individual inconsistencies even when totals cancel out.

    Compare stored historical order/finance fields, not current driver branch or
    current commission policy. Legacy missing entries need manual reconciliation.
    No mutations, no autoflush, and no payment-provider calls.
    """
    f, t, p, o, m = (DriverFinanceTransaction, DriverWalletTransaction,
                      DriverPayoutRequest, Order, DriverPayoutMethod)
    cash = ('cash', 'driver_transfer')
    electronic = ('card', 'sbp')
    final = ('completed', 'failed', 'rejected')
    def count(stmt):
        return int(db.scalar(stmt.execution_options(autoflush=False)) or 0)
    def rows(model):
        return select(func.count()).select_from(model)
    trip = and_(f.order_id == o.id, f.transaction_type == 'completed_trip')
    # Integer arithmetic for HALF_UP to one kopeck at stored 2-decimal rate.
    # Cast before multiplication to avoid PostgreSQL 32-bit integer overflow.
    numerator = cast(f.fare_kopecks, BigInteger) * cast(func.round(f.commission_rate_percent * 100), BigInteger)
    rounded = cast(f.commission_kopecks, BigInteger) * 10000
    fare = func.coalesce(o.price_kopecks, cast(o.price_rub, BigInteger) * 100)
    scope_bad = or_(o.id.is_(None), o.status.is_distinct_from('completed'),
                    f.driver_user_id.is_distinct_from(o.driver_user_id),
                    f.city_id.is_distinct_from(o.city_id), f.branch_id.is_distinct_from(o.branch_id),
                    f.payment_method.is_distinct_from(o.payment_method), f.fare_kopecks.is_distinct_from(fare))
    arithmetic_bad = or_(f.driver_earning_kopecks != f.fare_kopecks - f.commission_kopecks,
                         numerator < rounded - 5000, numerator >= rounded + 5000,
                         f.payment_method.not_in(cash + electronic),
                         f.balance_change_kopecks != case((f.payment_method.in_(cash), -f.commission_kopecks), else_=0))
    commission_match = and_(t.driver_user_id == f.driver_user_id, t.order_id == f.order_id,
                            t.transaction_type == 'commission_debit',
                            t.idempotency_key == _key('trip:', f.order_id, ':completed'),
                            t.payment_method == f.payment_method,
                            t.balance_change_kopecks == -f.commission_kopecks,
                            t.reserved_change_kopecks == 0)
    credit = and_(t.transaction_type == 'electronic_earning_credit',
                  t.idempotency_key == _key('trip:', o.id, ':paid'),
                  t.driver_user_id == o.driver_user_id, t.payment_method == o.payment_method,
                  t.reserved_change_kopecks == 0)
    reserve, settled = aliased(t), aliased(t)
    reserve_match = and_(reserve.driver_user_id == p.driver_user_id,
                         reserve.idempotency_key == _key('payout:', p.id, ':reserve'))
    settle_match = and_(settled.driver_user_id == p.driver_user_id,
                        settled.idempotency_key == _key('payout:', p.id, ':settled'))
    reserve_bad = or_(reserve.id.is_(None), reserve.transaction_type != 'payout_reserve',
                      reserve.order_id.is_not(None), reserve.balance_change_kopecks != 0,
                      reserve.reserved_change_kopecks != p.amount_kopecks)
    settle_bad = or_(and_(p.status.in_(final), or_(settled.id.is_(None), settled.order_id.is_not(None),
                        settled.transaction_type != case((p.status == 'completed', 'payout_completed'), else_='payout_release'),
                        settled.balance_change_kopecks != case((p.status == 'completed', -p.amount_kopecks), else_=0),
                        settled.reserved_change_kopecks != -p.amount_kopecks)),
                     and_(p.status.in_(('pending', 'processing')), settled.id.is_not(None)))
    payout_link = and_(p.driver_user_id == t.driver_user_id,
                       or_(and_(t.transaction_type == 'payout_reserve', t.idempotency_key == _key('payout:', p.id, ':reserve')),
                           and_(t.transaction_type.in_(('payout_completed', 'payout_release')), t.idempotency_key == _key('payout:', p.id, ':settled'))))
    return {
        'completed_orders_without_finance': count(rows(o).outerjoin(f, trip).where(o.status == 'completed', f.id.is_(None))),
        'finance_order_mismatches': count(rows(f).outerjoin(o, f.order_id == o.id).where(f.transaction_type == 'completed_trip', scope_bad)),
        'finance_arithmetic_mismatches': count(rows(f).where(f.transaction_type == 'completed_trip', arithmetic_bad)),
        'cash_finance_without_valid_debit': count(rows(f).outerjoin(t, commission_match).where(f.transaction_type == 'completed_trip', f.payment_method.in_(cash), t.id.is_(None))),
        'invalid_commission_debits': count(rows(t).outerjoin(f, and_(f.transaction_type == 'completed_trip', f.payment_method.in_(cash), commission_match)).where(t.transaction_type == 'commission_debit', f.id.is_(None))),
        'invalid_credit_metadata': count(rows(t).outerjoin(o, and_(t.order_id == o.id, credit)).where(t.transaction_type == 'electronic_earning_credit', o.id.is_(None))),
        'payout_method_mismatches': count(rows(p).outerjoin(m, p.payout_method_id == m.id).where(or_(m.id.is_(None), m.driver_user_id.is_distinct_from(p.driver_user_id), m.provider.is_distinct_from(p.provider)))),
        'payout_reserve_entry_mismatches': count(rows(p).outerjoin(reserve, reserve_match).where(reserve_bad)),
        'payout_settlement_entry_mismatches': count(rows(p).outerjoin(settled, settle_match).where(settle_bad)),
        'orphan_payout_entries': count(rows(t).outerjoin(p, payout_link).where(t.transaction_type.in_(('payout_reserve','payout_completed','payout_release')), p.id.is_(None))),
    }


CRITICAL_COUNTERS = (
    'missing_wallets', 'balance_ledger_mismatches', 'reserve_ledger_mismatches',
    'reserve_request_mismatches', 'credits_without_matching_finance_or_payment',
    'confirmed_completed_awaiting_credit', 'completed_orders_without_finance',
    'finance_order_mismatches', 'finance_arithmetic_mismatches',
    'cash_finance_without_valid_debit', 'invalid_commission_debits', 'invalid_credit_metadata',
    'payout_method_mismatches', 'payout_reserve_entry_mismatches',
    'payout_settlement_entry_mismatches', 'orphan_payout_entries',
)


def audit_exit_code(report, provider):
    contamination = provider != 'mock' and (report['mock_confirmations'] or report['mock_payouts'])
    return int(bool(contamination or any(report[k] for k in CRITICAL_COUNTERS)))


def main() -> int:
    from app.database import engine
    from app import organization_models  # register model dependencies
    # PostgreSQL repeatable-read read-only snapshot for a consistent report.
    if engine.dialect.name == 'postgresql':
        with engine.connect().execution_options(isolation_level='REPEATABLE READ') as conn:
            with conn.begin():
                conn.execute(text('SET TRANSACTION READ ONLY'))
                with Session(bind=conn, autoflush=False) as db:
                    report = reconcile(db)
    else:
        with Session(engine, autoflush=False) as db:
            report = reconcile(db)
    print(json.dumps(report, indent=2, sort_keys=True))
    from app.config import settings
    return audit_exit_code(report, settings.wallet_provider)


if __name__ == '__main__':
    raise SystemExit(main())
