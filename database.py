from supabase import create_client
from config import SUPABASE_URL, SUPABASE_KEY

supabase = create_client(SUPABASE_URL, SUPABASE_KEY)


# ── User Functions ──────────────────────────────────────────────────────────

def get_user(user_id: int):
    res = supabase.table("users").select("*").eq("user_id", user_id).execute()
    return res.data[0] if res.data else None


def create_user(user_id: int, username: str, full_name: str, referred_by: int = None):
    data = {
        "user_id": user_id,
        "username": username or "",
        "full_name": full_name or "",
        "referred_by": referred_by,
        "balance": 0.00,
    }
    supabase.table("users").upsert(data).execute()


def get_balance(user_id: int) -> float:
    user = get_user(user_id)
    return float(user["balance"]) if user else 0.0


def update_balance(user_id: int, amount: float):
    user = get_user(user_id)
    if user:
        new_bal = float(user["balance"]) + amount
        supabase.table("users").update({"balance": new_bal}).eq("user_id", user_id).execute()


def deduct_balance(user_id: int, amount: float) -> bool:
    user = get_user(user_id)
    if user and float(user["balance"]) >= amount:
        new_bal = float(user["balance"]) - amount
        supabase.table("users").update({"balance": new_bal}).eq("user_id", user_id).execute()
        return True
    return False


# ── Referral Functions ──────────────────────────────────────────────────────

def already_referred(referred_id: int) -> bool:
    res = supabase.table("referrals").select("id").eq("referred_id", referred_id).execute()
    return bool(res.data)


def add_referral(referrer_id: int, referred_id: int, amount: float = 0.50):
    supabase.table("referrals").insert({
        "referrer_id": referrer_id,
        "referred_id": referred_id,
        "amount": amount,
    }).execute()


def get_referral_list(referrer_id: int):
    res = (
        supabase.table("referrals")
        .select("referred_id, amount, created_at")
        .eq("referrer_id", referrer_id)
        .order("created_at", desc=True)
        .execute()
    )
    return res.data or []


def get_referral_count(referrer_id: int) -> int:
    return len(get_referral_list(referrer_id))


# ── Withdraw Functions ──────────────────────────────────────────────────────

def create_withdraw_request(user_id: int, amount: float, upi_id: str):
    supabase.table("withdraw_requests").insert({
        "user_id": user_id,
        "amount": amount,
        "upi_id": upi_id,
        "status": "pending",
    }).execute()


def get_pending_withdrawals():
    res = (
        supabase.table("withdraw_requests")
        .select("*")
        .eq("status", "pending")
        .order("requested_at")
        .execute()
    )
    return res.data or []


def get_withdraw_request(request_id: int):
    res = supabase.table("withdraw_requests").select("*").eq("id", request_id).execute()
    return res.data[0] if res.data else None


def update_withdraw_status(request_id: int, status: str):
    supabase.table("withdraw_requests").update({
        "status": status,
        "processed_at": "now()",
    }).eq("id", request_id).execute()


def get_user_withdrawals(user_id: int):
    res = (
        supabase.table("withdraw_requests")
        .select("*")
        .eq("user_id", user_id)
        .order("requested_at", desc=True)
        .execute()
    )
    return res.data or []


# ── Admin Functions ─────────────────────────────────────────────────────────

def get_all_users():
    res = supabase.table("users").select("*").execute()
    return res.data or []
