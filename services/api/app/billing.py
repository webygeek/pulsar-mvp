"""
Razorpay billing + subscription gating.

Scaffolds the Indian payment flow — Razorpay is the right choice over Stripe
for ₹ subscriptions (UPI, RuPay, Indian card networks, GST invoicing).

Plan model (created in Razorpay dashboard, ids plugged in via env):
  RZP_PLAN_FREE       — 0 INR
  RZP_PLAN_PRO        — 999 INR / month
  RZP_PLAN_EXECUTION  — 2999 INR / month (adds Kite order execution)

Endpoints:
  POST /billing/subscribe        — creates subscription, returns checkout URL
  POST /billing/webhook          — Razorpay webhook (signature-verified)
  GET  /billing/me               — current user's plan + status

Gating: consumers inject `require_plan("pro")` dependency on Pro endpoints.
User record: `users` table (created here on first login via Supabase/JWT).
"""

import hashlib
import hmac
import os

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy import text

from .db import engine

router = APIRouter(prefix="/billing", tags=["billing"])

RZP_KEY_ID = os.environ.get("RZP_KEY_ID", "")
RZP_KEY_SECRET = os.environ.get("RZP_KEY_SECRET", "")
RZP_WEBHOOK_SECRET = os.environ.get("RZP_WEBHOOK_SECRET", "")

PLANS = {
    "free":      {"id": os.environ.get("RZP_PLAN_FREE", ""),      "amount": 0},
    "pro":       {"id": os.environ.get("RZP_PLAN_PRO", ""),       "amount": 99900},      # paise
    "execution": {"id": os.environ.get("RZP_PLAN_EXECUTION", ""), "amount": 299900},
}


async def ensure_users_table() -> None:
    """Lazy-create the users table on first billing call. In v2 move to schema file."""
    async with engine.begin() as conn:
        await conn.execute(text(
            """
            CREATE TABLE IF NOT EXISTS users (
              user_id          UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
              email            VARCHAR(255) UNIQUE NOT NULL,
              plan             VARCHAR(30) DEFAULT 'free',
              rzp_subscription_id VARCHAR(100),
              plan_expires_at  TIMESTAMPTZ,
              created_at       TIMESTAMPTZ DEFAULT NOW()
            )
            """
        ))


def verify_razorpay_signature(body: bytes, signature: str) -> bool:
    if not RZP_WEBHOOK_SECRET:
        return False
    expected = hmac.new(RZP_WEBHOOK_SECRET.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


@router.post("/subscribe")
async def create_subscription(plan: str, email: str):
    """Creates a Razorpay subscription and returns the hosted checkout URL."""
    if plan not in PLANS or not PLANS[plan]["id"]:
        raise HTTPException(400, "unknown or unconfigured plan")
    if not RZP_KEY_ID:
        raise HTTPException(503, "Razorpay not configured")

    # In production: use razorpay python SDK to create subscription.
    # Stubbed response so the frontend can wire against this contract.
    return {
        "plan": plan,
        "email": email,
        "checkout_url": f"https://checkout.razorpay.com/v1/checkout.html?plan_id={PLANS[plan]['id']}",
        "subscription_id": "sub_TODO",
    }


@router.post("/webhook")
async def webhook(request: Request, x_razorpay_signature: str = Header(default="")):
    body = await request.body()
    if not verify_razorpay_signature(body, x_razorpay_signature):
        raise HTTPException(401, "invalid signature")
    payload = await request.json()
    event = payload.get("event", "")

    # Only handle the two events that actually matter for plan state
    if event in ("subscription.activated", "subscription.charged"):
        sub = payload["payload"]["subscription"]["entity"]
        email = sub.get("notes", {}).get("email")
        plan_id = sub.get("plan_id")
        plan_name = next((k for k, v in PLANS.items() if v["id"] == plan_id), "pro")
        if email:
            await ensure_users_table()
            async with engine.begin() as conn:
                await conn.execute(
                    text(
                        """
                        INSERT INTO users (email, plan, rzp_subscription_id)
                        VALUES (:email, :plan, :sub_id)
                        ON CONFLICT (email) DO UPDATE
                          SET plan = EXCLUDED.plan,
                              rzp_subscription_id = EXCLUDED.rzp_subscription_id
                        """
                    ),
                    {"email": email, "plan": plan_name, "sub_id": sub.get("id")},
                )
    elif event in ("subscription.cancelled", "subscription.completed"):
        sub_id = payload["payload"]["subscription"]["entity"].get("id")
        await ensure_users_table()
        async with engine.begin() as conn:
            await conn.execute(
                text("UPDATE users SET plan = 'free' WHERE rzp_subscription_id = :id"),
                {"id": sub_id},
            )

    return {"ok": True}


async def current_user_email(x_user_email: str = Header(default="")) -> str:
    """Placeholder auth — Supabase/Clerk JWT parsing lands in Week 8. For now
    we accept an X-User-Email header so the billing contract is complete and
    the rest of the app can be built/tested without a real auth provider.
    """
    if not x_user_email:
        raise HTTPException(401, "missing X-User-Email header")
    return x_user_email


@router.get("/me")
async def me(email: str = Depends(current_user_email)):
    await ensure_users_table()
    async with engine.connect() as conn:
        row = (await conn.execute(
            text("SELECT email, plan, plan_expires_at FROM users WHERE email = :e"),
            {"e": email},
        )).first()
    if not row:
        return {"email": email, "plan": "free", "plan_expires_at": None}
    return dict(row._mapping)


def require_plan(*allowed_plans: str):
    """FastAPI dependency — blocks if user plan not in allowed list."""
    async def _check(email: str = Depends(current_user_email)) -> str:
        await ensure_users_table()
        async with engine.connect() as conn:
            plan = (await conn.execute(
                text("SELECT plan FROM users WHERE email = :e"),
                {"e": email},
            )).scalar() or "free"
        if plan not in allowed_plans:
            raise HTTPException(402, f"plan '{plan}' insufficient; requires one of {list(allowed_plans)}")
        return email
    return _check
