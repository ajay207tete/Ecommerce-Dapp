import asyncio

from backend.payment_handler import CashfreePayment, NOWPaymentsHandler


class FakeResponse:
    def __init__(self, data):
        self.data = data

    def raise_for_status(self):
        return None

    def json(self):
        return self.data


class FakeAsyncClient:
    requests = []
    response_data = {}

    def __init__(self, *args, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return None

    async def post(self, url, json, headers):
        self.requests.append({"url": url, "json": json, "headers": headers})
        return FakeResponse(self.response_data)


def test_cashfree_create_order_uses_configured_sandbox_and_inr(monkeypatch):
    FakeAsyncClient.requests = []
    FakeAsyncClient.response_data = {"payment_session_id": "session"}
    monkeypatch.setattr("backend.payment_handler.httpx.AsyncClient", FakeAsyncClient)
    monkeypatch.setenv("CASHFREE_CLIENT_ID", "client")
    monkeypatch.setenv("CASHFREE_CLIENT_SECRET", "secret")
    monkeypatch.setenv("CASHFREE_ENV", "sandbox")
    monkeypatch.setenv("BACKEND_URL", "https://api.example.test/")

    result = asyncio.run(CashfreePayment().create_order({
        "order_id": "thruster_123",
        "amount": 1250.5,
        "user_id": "user-1",
        "customer_email": "buyer@example.test",
        "customer_phone": "9876543210",
        "return_url": "https://shop.example.test/payment-success"
    }))

    request = FakeAsyncClient.requests[0]
    assert result["payment_session_id"] == "session"
    assert request["url"] == "https://sandbox.cashfree.com/pg/orders"
    assert request["json"]["order_amount"] == 1250.5
    assert request["json"]["order_currency"] == "INR"
    assert request["json"]["order_meta"]["notify_url"] == "https://api.example.test/api/webhooks/cashfree"


def test_nowpayments_quotes_inr_total_in_selected_crypto(monkeypatch):
    FakeAsyncClient.requests = []
    FakeAsyncClient.response_data = {"payment_id": 123, "pay_amount": 0.00042}
    monkeypatch.setattr("backend.payment_handler.httpx.AsyncClient", FakeAsyncClient)
    monkeypatch.setenv("NOWPAYMENTS_API_KEY", "api-key")
    monkeypatch.setenv("BACKEND_URL", "https://api.example.test/")

    result = asyncio.run(NOWPaymentsHandler().create_payment({
        "order_id": "order-1",
        "amount": 1250.5,
        "price_currency": "inr",
        "pay_currency": "btc"
    }))

    request = FakeAsyncClient.requests[0]
    assert result["payment_id"] == 123
    assert request["url"] == "https://api.nowpayments.io/v1/payment"
    assert request["json"]["price_amount"] == 1250.5
    assert request["json"]["price_currency"] == "inr"
    assert request["json"]["pay_currency"] == "btc"
