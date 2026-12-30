import os
from datetime import datetime, timedelta
from db import get_conn


def ensure_billing_tables():
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
            CREATE TABLE IF NOT EXISTS plans (
                id SERIAL PRIMARY KEY,
                name TEXT UNIQUE NOT NULL,
                title TEXT NOT NULL,
                daily_chars INTEGER NOT NULL,
                price_toman INTEGER NOT NULL DEFAULT 0,
                duration_days INTEGER NOT NULL DEFAULT 30
            );
            CREATE TABLE IF NOT EXISTS subscriptions (
                id SERIAL PRIMARY KEY,
                user_id TEXT NOT NULL,
                plan_id INTEGER NOT NULL REFERENCES plans(id),
                started_at TIMESTAMP NOT NULL DEFAULT NOW(),
                expires_at TIMESTAMP NOT NULL,
                active BOOLEAN NOT NULL DEFAULT TRUE
            );
            CREATE INDEX IF NOT EXISTS idx_sub_user ON subscriptions(user_id);
            CREATE INDEX IF NOT EXISTS idx_sub_expires ON subscriptions(expires_at);
            CREATE TABLE IF NOT EXISTS payments (
                id SERIAL PRIMARY KEY,
                user_id TEXT NOT NULL,
                plan_id INTEGER NOT NULL REFERENCES plans(id),
                amount_toman INTEGER NOT NULL,
                authority TEXT UNIQUE,
                ref_id TEXT,
                status TEXT NOT NULL DEFAULT 'pending',
                created_at TIMESTAMP NOT NULL DEFAULT NOW(),
                paid_at TIMESTAMP
            );
            CREATE INDEX IF NOT EXISTS idx_pay_user ON payments(user_id);
            CREATE INDEX IF NOT EXISTS idx_pay_authority ON payments(authority);
            """)
            cur.execute("SELECT COUNT(*) FROM plans")
            if cur.fetchone()[0] == 0:
                cur.executemany(
                    "INSERT INTO plans (name, title, daily_chars, price_toman, duration_days) VALUES (%s,%s,%s,%s,%s)",
                    [
                        ("free", "رایگان", 5000, 0, 30),
                        ("basic", "پایه", 50000, 50000, 30),
                        ("pro", "حرفه‌ای", 0, 200000, 30),
                    ],
                )


def get_user_quota(user_id: str):
    """برمی‌گرداند (daily_chars, plan_name). daily_chars=0 یعنی نامحدود"""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT p.daily_chars, p.name
                FROM subscriptions s JOIN plans p ON p.id = s.plan_id
                WHERE s.user_id = %s AND s.active = TRUE AND s.expires_at > NOW()
                ORDER BY s.expires_at DESC LIMIT 1
            """, (user_id,))
            row = cur.fetchone()
            if row:
                return row[0], row[1]
            cur.execute("SELECT daily_chars, name FROM plans WHERE name = 'free'")
            row = cur.fetchone()
            return (row[0], row[1]) if row else (5000, "free")


def get_effective_quota(user_id: str) -> int:
    chars, _ = get_user_quota(user_id)
    return chars


def list_plans():
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, name, title, daily_chars, price_toman, duration_days FROM plans ORDER BY price_toman ASC")
            return [
                {"id": r[0], "name": r[1], "title": r[2], "daily_chars": r[3],
                 "price_toman": r[4], "duration_days": r[5]}
                for r in cur.fetchall()
            ]


def get_user_subscription(user_id: str):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT s.id, s.plan_id, p.title, p.name, s.started_at, s.expires_at, p.daily_chars
                FROM subscriptions s JOIN plans p ON p.id = s.plan_id
                WHERE s.user_id = %s AND s.active = TRUE AND s.expires_at > NOW()
                ORDER BY s.expires_at DESC LIMIT 1
            """, (user_id,))
            row = cur.fetchone()
            if not row:
                return None
            return {
                "id": row[0], "plan_id": row[1], "title": row[2], "name": row[3],
                "started_at": row[4].isoformat() if row[4] else None,
                "expires_at": row[5].isoformat() if row[5] else None,
                "daily_chars": row[6],
            }


def get_dashboard_stats():
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM users")
            users = cur.fetchone()[0]
            cur.execute("SELECT COUNT(*) FROM subscriptions WHERE active = TRUE AND expires_at > NOW()")
            active_subs = cur.fetchone()[0]
            cur.execute("SELECT COUNT(*), COALESCE(SUM(amount_toman), 0) FROM payments WHERE status = 'paid'")
            row = cur.fetchone()
            paid_count = row[0]
            revenue = row[1]
            cur.execute("SELECT COUNT(*) FROM payments WHERE status = 'pending'")
            pending = cur.fetchone()[0]
            cur.execute("SELECT COALESCE(SUM(chars_used), 0) FROM usage WHERE date = CURRENT_DATE")
            today_chars = cur.fetchone()[0]
            return {
                "total_users": int(users),
                "active_subscriptions": int(active_subs),
                "paid_payments": int(paid_count),
                "pending_payments": int(pending),
                "total_revenue_toman": int(revenue),
                "today_chars_used": int(today_chars),
            }


def activate_subscription(user_id: str, plan_id: int) -> int:
    """اشتراک جدید می‌سازد و id آن را برمی‌گرداند."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT duration_days FROM plans WHERE id = %s", (plan_id,))
            row = cur.fetchone()
            if not row:
                raise ValueError("plan not found")
            days = int(row[0])
            expires = datetime.utcnow() + timedelta(days=days)
            cur.execute("""
                INSERT INTO subscriptions (user_id, plan_id, expires_at)
                VALUES (%s, %s, %s) RETURNING id
            """, (user_id, plan_id, expires))
            sub_id = cur.fetchone()[0]
            return int(sub_id)
