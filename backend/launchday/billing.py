import asyncio
import calendar
from dataclasses import dataclass
from datetime import date, datetime, timezone
from urllib.parse import quote
from uuid import uuid4

import httpx

from .config import Settings
from .store import Store


@dataclass(frozen=True)
class Plan:
    key: str
    name: str
    amount: str
    active_projects_limit: int | None
    description: str
    features: tuple[str, ...]


PLANS = {
    "starter": Plan(
        "starter", "Starter", "9.00", 3, "Research a few ideas properly",
        (
            "Full research team: Qualifier, Scout, Researchers, Analyst, Strategist and Planner",
            "Downloadable launch plan for each project",
            "Chat about saved project findings",
            "One MVP landing page per project, built by Codex",
            "On-demand Upgrader to fill missing or stale evidence",
        ),
    ),
    "pro": Plan(
        "pro", "Pro", "20.00", None, "Your research team keeps working while you build",
        (
            "Everything in Starter",
            "Watcher monitors competitors on a schedule",
            "Automatic plan updates when the market changes, with full revision history and a change log showing old and new values",
            "Chat with web research when saved findings don't answer your question",
        ),
    ),
}


def public_plans() -> list[dict]:
    return [
        {"id": p.key, "name": p.name, "amount": p.amount, "currency": "EUR",
         "interval": "1 month", "active_projects_limit": p.active_projects_limit,
         "description": p.description, "features": list(p.features)}
        for p in PLANS.values()
    ]


def next_month(value: date) -> date:
    year = value.year + (value.month == 12)
    month = 1 if value.month == 12 else value.month + 1
    return date(year, month, min(value.day, calendar.monthrange(year, month)[1]))


class MollieGateway:
    def __init__(self, settings: Settings):
        self.api_key = settings.mollie_api_key.get_secret_value().strip()
        self.local_test_mode = settings.mollie_local_test_mode and self.api_key.startswith("test_")
        self.base_url = settings.public_app_url.strip().rstrip("/")
        if self.local_test_mode and not self.base_url:
            self.base_url = "http://127.0.0.1:8000"

    async def request(self, method: str, path: str, payload: dict | None = None,
                      idempotency_key: str | None = None) -> dict:
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.request(method, "https://api.mollie.com/v2" + path,
                                            headers=headers, json=payload)
            response.raise_for_status()
            return response.json() if response.content else {}

    async def create_customer(self, email: str) -> dict:
        return await self.request("POST", "/customers", {"name": email, "email": email},
                                  idempotency_key=str(uuid4()))

    async def create_first_payment(self, customer_id: str, checkout_id: str, plan: Plan) -> dict:
        payload = {
            "amount": {"currency": "EUR", "value": plan.amount},
            "description": f"FirstLaunch {plan.name} — first month",
            "customerId": customer_id,
            "sequenceType": "first",
            "redirectUrl": self.base_url + "/#/billing",
            "metadata": {"checkout_id": checkout_id, "plan_id": plan.key},
        }
        if not self.local_test_mode:
            payload["webhookUrl"] = self.base_url + "/api/billing/webhook"
        return await self.request("POST", "/payments", payload, idempotency_key=checkout_id)

    async def get_payment(self, payment_id: str) -> dict:
        return await self.request("GET", "/payments/" + quote(payment_id, safe=""))

    async def create_subscription(self, customer_id: str, checkout_id: str, plan: Plan) -> dict:
        payload = {
            "amount": {"currency": "EUR", "value": plan.amount},
            "interval": "1 month",
            "startDate": next_month(date.today()).isoformat(),
            "description": f"FirstLaunch {plan.name} monthly",
            "metadata": {"checkout_id": checkout_id, "plan_id": plan.key},
        }
        if not self.local_test_mode:
            payload["webhookUrl"] = self.base_url + "/api/billing/webhook"
        return await self.request(
            "POST", f"/customers/{quote(customer_id, safe='')}/subscriptions", payload,
            idempotency_key=checkout_id,
        )


class BillingService:
    def __init__(self, store: Store, settings: Settings):
        self.store = store
        self.gateway = MollieGateway(settings)
        self.webhook_lock = asyncio.Lock()

    async def checkout(self, email: str, plan_key: str) -> str:
        plan = PLANS[plan_key]
        with self.store.connect() as db:
            row = db.execute("SELECT customer_id FROM billing_customers WHERE email=?", (email,)).fetchone()
        if row:
            customer_id = row["customer_id"]
        else:
            customer = await self.gateway.create_customer(email)
            customer_id = customer["id"]
            with self.store.connect(write=True) as db:
                db.execute("INSERT OR IGNORE INTO billing_customers (email, customer_id) VALUES (?, ?)",
                           (email, customer_id))
                row = db.execute("SELECT customer_id FROM billing_customers WHERE email=?", (email,)).fetchone()
                customer_id = row["customer_id"]

        checkout_id = str(uuid4())
        with self.store.connect(write=True) as db:
            db.execute(
                "INSERT INTO billing_checkouts (id,email,customer_id,plan_id,status,created_at) VALUES (?,?,?,?,?,?)",
                (checkout_id, email, customer_id, plan_key, "creating", datetime.now(timezone.utc).isoformat()),
            )
        try:
            payment = await self.gateway.create_first_payment(customer_id, checkout_id, plan)
            checkout_url = payment.get("_links", {}).get("checkout", {}).get("href")
            if not checkout_url:
                raise ValueError("Mollie did not return a checkout URL")
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            with self.store.connect(write=True) as db:
                db.execute("UPDATE billing_checkouts SET status='failed' WHERE id=?", (checkout_id,))
            raise RuntimeError("Mollie could not create the checkout.") from exc
        with self.store.connect(write=True) as db:
            db.execute("UPDATE billing_checkouts SET payment_id=?, status='open' WHERE id=?",
                       (payment["id"], checkout_id))
        return checkout_url

    async def handle_webhook(self, payment_id: str) -> None:
        async with self.webhook_lock:
            payment = await self.gateway.get_payment(payment_id)
            checkout_id = (payment.get("metadata") or {}).get("checkout_id")
            if payment.get("sequenceType") == "first" and checkout_id:
                with self.store.connect() as db:
                    attempt = db.execute("SELECT * FROM billing_checkouts WHERE id=?", (checkout_id,)).fetchone()
                if not attempt or attempt["customer_id"] != payment.get("customerId"):
                    return
                plan = PLANS.get(attempt["plan_id"])
                if not plan or payment.get("amount") != {"currency": "EUR", "value": plan.amount}:
                    return
                if payment.get("status") != "paid" or attempt["subscription_id"]:
                    return
                with self.store.connect(write=True) as db:
                    db.execute("UPDATE billing_checkouts SET status='activating' WHERE id=?", (checkout_id,))
                subscription = await self.gateway.create_subscription(attempt["customer_id"], checkout_id, plan)
                start = date.today()
                end = next_month(start)
                with self.store.connect(write=True) as db:
                    db.execute(
                        """INSERT INTO billing_subscriptions
                        (customer_id,email,mollie_subscription_id,plan_id,status,period_start,period_end,last_payment_id)
                        VALUES (?,?,?,?,?,?,?,?)
                        ON CONFLICT(customer_id) DO UPDATE SET email=excluded.email,
                        mollie_subscription_id=excluded.mollie_subscription_id, plan_id=excluded.plan_id,
                        status='active', period_start=excluded.period_start, period_end=excluded.period_end,
                        last_payment_id=excluded.last_payment_id""",
                        (attempt["customer_id"],attempt["email"],subscription["id"],plan.key,
                         "active",start.isoformat(),end.isoformat(),payment_id),
                    )
                    db.execute("UPDATE billing_checkouts SET status='active', subscription_id=? WHERE id=?",
                               (subscription["id"], checkout_id))
                return

            subscription_id = payment.get("subscriptionId")
            if not subscription_id:
                return
            with self.store.connect() as db:
                current = db.execute("SELECT * FROM billing_subscriptions WHERE mollie_subscription_id=?",
                                     (subscription_id,)).fetchone()
            if not current or current["customer_id"] != payment.get("customerId") or current["last_payment_id"] == payment_id:
                return
            if payment.get("status") == "paid":
                start = date.fromisoformat(current["period_end"])
                end = next_month(start)
                with self.store.connect(write=True) as db:
                    db.execute("""UPDATE billing_subscriptions SET status='active',period_start=?,period_end=?,
                        last_payment_id=? WHERE mollie_subscription_id=?""",
                        (start.isoformat(),end.isoformat(),payment_id,subscription_id))
            elif payment.get("status") in {"failed", "canceled", "expired"}:
                with self.store.connect(write=True) as db:
                    db.execute("UPDATE billing_subscriptions SET status='past_due' WHERE mollie_subscription_id=?",
                               (subscription_id,))
