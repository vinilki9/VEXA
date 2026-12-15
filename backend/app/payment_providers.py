"""Provider adapter contract for future T-Bank / Tochka integration.

No real provider is configured. FIX105 adds a local-only implementation. Do not interpret an
HTTP 200 from a payment page as verified settlement: only verified signed
callbacks or authenticated server-side status polling should produce
VerifiedPayment events.
"""
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID


@dataclass(frozen=True)
class VerifiedPayment:
    order_id: UUID
    provider: str
    provider_payment_id: str
    amount_kopecks: int
    # A real adapter must check signature, final status, currency and payee.


@dataclass(frozen=True)
class ProviderPayout:
    external_id: str
    status: str  # processing / completed / failed / unknown


class PaymentProvider(Protocol):
    async def verify_callback(self, body: bytes, headers: dict[str, str]) -> VerifiedPayment:
        """Reject invalid signatures; verify order/amount with bank server.
        Duplicate valid events must be applied idempotently by the ledger."""
        ...

    async def create_payout(self, *, payout_id: UUID, recipient_token: str,
                            amount_kopecks: int) -> ProviderPayout:
        """Submit request with a stable bank idempotency key derived from payout_id."""
        ...

    async def get_payout(self, external_id: str) -> ProviderPayout:
        """Bank status reconciliation; unknown must never trigger another transfer."""
        ...
