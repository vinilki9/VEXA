"""In-memory, development-only bank emulator. No HTTP or actual funds.

A new instance represents a new simulated bank; its state is NOT persistent.
Never expose its simulation controls through a public API.
"""
from dataclasses import dataclass
import hashlib
import hmac
import json
import secrets
from uuid import UUID, uuid4

from app.payment_providers import ProviderPayout, VerifiedPayment
from app.wallet_service import require_mock_mode


@dataclass(frozen=True)
class _Payout:
    payout_id: UUID
    recipient_token: str
    amount_kopecks: int
    status: str


class MockPaymentProvider:
    def __init__(self):
        require_mock_mode()
        self._secret = secrets.token_bytes(32)
        self._payments: dict[str, bytes] = {}
        self._payouts: dict[str, _Payout] = {}

    def simulate_payment(self, order_id: UUID, amount_kopecks: int, *,
                         status: str = 'confirmed') -> tuple[bytes, dict[str, str]]:
        require_mock_mode()
        if type(amount_kopecks) is not int or not 0 < amount_kopecks <= 2**63 - 1:
            raise ValueError('Invalid mock payment amount')
        if status not in {'confirmed', 'pending', 'failed'}:
            raise ValueError('Invalid mock payment status')
        reference = f'mock-payment-{uuid4()}'
        body = json.dumps({'order_id': str(order_id), 'payment_id': reference,
                           'amount_kopecks': amount_kopecks, 'currency': 'RUB',
                           'status': status}, separators=(',', ':')).encode()
        self._payments[reference] = body
        return body, {'x-vexa-mock-signature': hmac.new(self._secret, body, hashlib.sha256).hexdigest()}

    async def verify_callback(self, body: bytes, headers: dict[str, str]) -> VerifiedPayment:
        require_mock_mode()
        if len(body) > 4096:
            raise ValueError('Mock callback too large')
        signature = headers.get('x-vexa-mock-signature', '')
        expected = hmac.new(self._secret, body, hashlib.sha256).hexdigest()
        if not isinstance(signature, str) or not signature.isascii() or not hmac.compare_digest(signature, expected):
            raise ValueError('Invalid mock callback signature')
        data = json.loads(body)
        if self._payments.get(data['payment_id']) != body:
            raise ValueError('Mock payment not found')
        if data['status'] != 'confirmed' or data['currency'] != 'RUB':
            raise ValueError('Mock payment not finally confirmed in RUB')
        return VerifiedPayment(UUID(data['order_id']), 'mock', data['payment_id'], data['amount_kopecks'])

    async def create_payout(self, *, payout_id: UUID, recipient_token: str,
                            amount_kopecks: int) -> ProviderPayout:
        require_mock_mode()
        if not recipient_token or type(amount_kopecks) is not int or not 1000 <= amount_kopecks <= 2**63 - 1:
            raise ValueError('Invalid mock payout parameters')
        external_id = f'demo-{payout_id}'
        previous = self._payouts.get(external_id)
        if previous is not None:
            if (previous.recipient_token, previous.amount_kopecks) != (recipient_token, amount_kopecks):
                raise ValueError('Mock payout idempotency conflict')
            return ProviderPayout(external_id, previous.status)
        self._payouts[external_id] = _Payout(payout_id, recipient_token, amount_kopecks, 'processing')
        return ProviderPayout(external_id, 'processing')

    async def get_payout(self, external_id: str) -> ProviderPayout:
        require_mock_mode()
        previous = self._payouts.get(external_id)
        return ProviderPayout(external_id, previous.status if previous else 'unknown')

    def simulate_payout_status(self, external_id: str, status: str) -> None:
        require_mock_mode()
        previous = self._payouts.get(external_id)
        if previous is None or status not in {'completed', 'failed'}:
            raise ValueError('Invalid mock payout transition')
        if previous.status not in {'processing', status}:
            raise ValueError('Mock payout already final')
        self._payouts[external_id] = _Payout(previous.payout_id, previous.recipient_token,
                                             previous.amount_kopecks, status)
