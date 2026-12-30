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


def list_all_users():
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT u.id, u.email, u.created_at,
                       COALESCE((
                           SELECT p.name FROM subscriptions s JOIN plans p ON p.id = s.plan_id
                           WHERE s.user_id = u.id AND s.active = TRUE AND s.expires_at > NOW()
                           ORDER BY s.expires_at DESC LIMIT 1
                       ), 'free') as plan_name,
                       COALESCE((
                           SELECT p.title FROM subscriptions s JOIN plans p ON p.id = s.plan_id
                           WHERE s.user_id = u.id AND s.active = TRUE AND s.expires_at > NOW()
                           ORDER BY s.expires_at DESC LIMIT 1
                       ), 'رایگان') as plan_title,
                       (SELECT s.expires_at FROM subscriptions s
                        WHERE s.user_id = u.id AND s.active = TRUE AND s.expires_at > NOW()
                        ORDER BY s.expires_at DESC LIMIT 1) as expires_at,
                       COALESCE((
                           SELECT p.daily_chars FROM subscriptions s JOIN plans p ON p.id = s.plan_id
                           WHERE s.user_id = u.id AND s.active = TRUE AND s.expires_at > NOW()
                           ORDER BY s.expires_at DESC LIMIT 1
                       ), 5000) as daily_chars,
                       COALESCE((SELECT chars_used FROM usage WHERE user_id = u.id AND date = CURRENT_DATE), 0) as used_today
                FROM users u
                ORDER BY u.created_at DESC
                LIMIT 500
            """)
            return [
                {
                    "id": r[0], "email": r[1],
                    "created_at": r[2].isoformat() if r[2] else None,
                    "plan_name": r[3] or "free",
                    "plan_title": r[4] or "رایگان",
                    "expires_at": r[5].isoformat() if r[5] else None,
                    "daily_chars": r[6] if r[6] is not None else 5000,
                    "used_today": r[7] or 0,
                }
                for r in cur.fetchall()
            ]


def list_all_subscriptions():
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT s.id, s.user_id, u.email, p.title, p.name,
                       s.started_at, s.expires_at, s.active,
                       (s.expires_at > NOW() AND s.active = TRUE) as is_currently_active
                FROM subscriptions s
                LEFT JOIN users u ON u.id = s.user_id
                JOIN plans p ON p.id = s.plan_id
                ORDER BY s.id DESC
                LIMIT 500
            """)
            return [
                {
                    "id": r[0], "user_id": r[1], "email": r[2],
                    "title": r[3], "name": r[4],
                    "started_at": r[5].isoformat() if r[5] else None,
                    "expires_at": r[6].isoformat() if r[6] else None,
                    "active": r[7],
                    "is_currently_active": r[8],
                }
                for r in cur.fetchall()
            ]


def list_all_payments():
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT pay.id, pay.user_id, u.email, p.title, p.name,
                       pay.amount_toman, pay.status, pay.ref_id, pay.authority,
                       pay.created_at, pay.paid_at
                FROM payments pay
                LEFT JOIN users u ON u.id = pay.user_id
                JOIN plans p ON p.id = pay.plan_id
                ORDER BY pay.id DESC
                LIMIT 500
            """)
            return [
                {
                    "id": r[0], "user_id": r[1], "email": r[2],
                    "plan_title": r[3], "plan_name": r[4],
                    "amount_toman": r[5], "status": r[6],
                    "ref_id": r[7], "authority": r[8],
                    "created_at": r[9].isoformat() if r[9] else None,
                    "paid_at": r[10].isoformat() if r[10] else None,
                }
                for r in cur.fetchall()
            ]


def get_user_by_email(email: str):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, email FROM users WHERE email = %s", (email,))
            row = cur.fetchone()
            return {"id": row[0], "email": row[1]} if row else None


def cancel_all_user_subscriptions(user_id: str):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                UPDATE subscriptions SET active = FALSE
                WHERE user_id = %s AND active = TRUE
            """, (user_id,))


def record_manual_payment(user_id: str, plan_id: int, ref_id: str = None):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT duration_days, price_toman FROM plans WHERE id = %s", (plan_id,))
            row = cur.fetchone()
            if not row:
                raise ValueError("پلن پیدا نشد")
            days = int(row[0])
            amount = int(row[1])

            cur.execute("""
                INSERT INTO payments (user_id, plan_id, amount_toman, ref_id, status, paid_at)
                VALUES (%s, %s, %s, %s, 'paid', NOW()) RETURNING id
            """, (user_id, plan_id, amount, ref_id))
            payment_id = cur.fetchone()[0]

            cur.execute("""
                INSERT INTO subscriptions (user_id, plan_id, expires_at)
                VALUES (%s, %s, NOW() + (INTERVAL '1 day' * %s)) RETURNING id
            """, (user_id, plan_id, days))
            sub_id = cur.fetchone()[0]

            return int(payment_id), int(sub_id)


def get_user_payments(user_id: str, limit: int = 50):
    """لیست پرداخت‌های یک کاربر"""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT pay.id, p.title, p.name, pay.amount_toman,
                       pay.status, pay.ref_id, pay.created_at, pay.paid_at
                FROM payments pay
                JOIN plans p ON p.id = pay.plan_id
                WHERE pay.user_id = %s
                ORDER BY pay.id DESC
                LIMIT %s
            """, (user_id, limit))
            return [
                {
                    "id": r[0], "plan_title": r[1], "plan_name": r[2],
                    "amount_toman": r[3], "status": r[4],
                    "ref_id": r[5],
                    "created_at": r[6].isoformat() if r[6] else None,
                    "paid_at": r[7].isoformat() if r[7] else None,
                }
                for r in cur.fetchall()
            ]


def create_pending_payment(user_id: str, plan_id: int):
    """یک درخواست پرداخت pending می‌سازد. اگر درخواست pending تکراری برای همین پلن وجود دارد، همان را برمی‌گرداند."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT duration_days, price_toman, title FROM plans WHERE id = %s", (plan_id,))
            row = cur.fetchone()
            if not row:
                raise ValueError("پلن پیدا نشد")
            days, amount, title = int(row[0]), int(row[1]), row[2]
            if amount == 0:
                raise ValueError("پلن رایگان نیازی به پرداخت ندارد")

            # بررسی pending قبلی برای همین کاربر و پلن
            cur.execute("""
                SELECT id FROM payments
                WHERE user_id = %s AND plan_id = %s AND status = 'pending'
                  AND created_at > NOW() - INTERVAL '1 day'
                ORDER BY id DESC LIMIT 1
            """, (user_id, plan_id))
            existing = cur.fetchone()
            if existing:
                return {"payment_id": int(existing[0]), "duplicate": True, "amount_toman": amount, "plan_title": title}

            cur.execute("""
                INSERT INTO payments (user_id, plan_id, amount_toman, status)
                VALUES (%s, %s, %s, 'pending') RETURNING id
            """, (user_id, plan_id, amount))
            pid = cur.fetchone()[0]
            return {"payment_id": int(pid), "duplicate": False, "amount_toman": amount, "plan_title": title}


def list_pending_payments():
    """لیست پرداخت‌های pending برای نمایش به ادمین"""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT pay.id, pay.user_id, u.email, p.title, p.name,
                       pay.amount_toman, pay.created_at
                FROM payments pay
                LEFT JOIN users u ON u.id = pay.user_id
                JOIN plans p ON p.id = pay.plan_id
                WHERE pay.status = 'pending'
                ORDER BY pay.id DESC
                LIMIT 200
            """)
            return [
                {
                    "id": r[0], "user_id": r[1], "email": r[2],
                    "plan_title": r[3], "plan_name": r[4],
                    "amount_toman": r[5],
                    "created_at": r[6].isoformat() if r[6] else None,
                }
                for r in cur.fetchall()
            ]


def get_user_payments(user_id: str, limit: int = 50):
    """لیست پرداخت‌های یک کاربر"""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT pay.id, p.title, p.name, pay.amount_toman,
                       pay.status, pay.ref_id, pay.created_at, pay.paid_at
                FROM payments pay
                JOIN plans p ON p.id = pay.plan_id
                WHERE pay.user_id = %s
                ORDER BY pay.id DESC
                LIMIT %s
            """, (user_id, limit))
            return [
                {
                    "id": r[0], "plan_title": r[1], "plan_name": r[2],
                    "amount_toman": r[3], "status": r[4],
                    "ref_id": r[5],
                    "created_at": r[6].isoformat() if r[6] else None,
                    "paid_at": r[7].isoformat() if r[7] else None,
                }
                for r in cur.fetchall()
            ]


def create_pending_payment(user_id: str, plan_id: int):
    """یک درخواست پرداخت pending می‌سازد. اگر درخواست pending تکراری برای همین پلن وجود دارد، همان را برمی‌گرداند."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT duration_days, price_toman, title FROM plans WHERE id = %s", (plan_id,))
            row = cur.fetchone()
            if not row:
                raise ValueError("پلن پیدا نشد")
            days, amount, title = int(row[0]), int(row[1]), row[2]
            if amount == 0:
                raise ValueError("پلن رایگان نیازی به پرداخت ندارد")

            # بررسی pending قبلی برای همین کاربر و پلن
            cur.execute("""
                SELECT id FROM payments
                WHERE user_id = %s AND plan_id = %s AND status = 'pending'
                  AND created_at > NOW() - INTERVAL '1 day'
                ORDER BY id DESC LIMIT 1
            """, (user_id, plan_id))
            existing = cur.fetchone()
            if existing:
                return {"payment_id": int(existing[0]), "duplicate": True, "amount_toman": amount, "plan_title": title}

            cur.execute("""
                INSERT INTO payments (user_id, plan_id, amount_toman, status)
                VALUES (%s, %s, %s, 'pending') RETURNING id
            """, (user_id, plan_id, amount))
            pid = cur.fetchone()[0]
            return {"payment_id": int(pid), "duplicate": False, "amount_toman": amount, "plan_title": title}


def list_pending_payments():
    """لیست پرداخت‌های pending برای نمایش به ادمین"""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT pay.id, pay.user_id, u.email, p.title, p.name,
                       pay.amount_toman, pay.created_at
                FROM payments pay
                LEFT JOIN users u ON u.id = pay.user_id
                JOIN plans p ON p.id = pay.plan_id
                WHERE pay.status = 'pending'
                ORDER BY pay.id DESC
                LIMIT 200
            """)
            return [
                {
                    "id": r[0], "user_id": r[1], "email": r[2],
                    "plan_title": r[3], "plan_name": r[4],
                    "amount_toman": r[5],
                    "created_at": r[6].isoformat() if r[6] else None,
                }
                for r in cur.fetchall()
            ]


def approve_payment(payment_id: int, ref_id: str = None):
    """پرداخت pending را به paid تبدیل و اشتراک را فعال می‌کند"""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT user_id, plan_id, status
                FROM payments WHERE id = %s
            """, (payment_id,))
            row = cur.fetchone()
            if not row:
                raise ValueError("پرداخت پیدا نشد")
            user_id, plan_id, status = row[0], row[1], row[2]
            if status != "pending":
                raise ValueError(f"این پرداخت قبلاً پردازش شده (وضعیت: {status})")

            cur.execute("""
                UPDATE payments
                SET status = 'paid', paid_at = NOW(), ref_id = COALESCE(%s, ref_id)
                WHERE id = %s
            """, (ref_id, payment_id))

            cur.execute("SELECT duration_days FROM plans WHERE id = %s", (plan_id,))
            plan_row = cur.fetchone()
            if not plan_row:
                raise ValueError("پلن پیدا نشد")
            days = int(plan_row[0])

            cur.execute("""
                INSERT INTO subscriptions (user_id, plan_id, expires_at)
                VALUES (%s, %s, NOW() + (INTERVAL '1 day' * %s)) RETURNING id
            """, (user_id, plan_id, days))
            sub_id = cur.fetchone()[0]
            return int(sub_id)


def reject_payment(payment_id: int):
    """پرداخت pending را به failed تبدیل می‌کند"""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT status FROM payments WHERE id = %s", (payment_id,))
            row = cur.fetchone()
            if not row:
                raise ValueError("پرداخت پیدا نشد")
            if row[0] != "pending":
                raise ValueError(f"این پرداخت قبلاً پردازش شده (وضعیت: {row[0]})")
            cur.execute("""
                UPDATE payments SET status = 'failed' WHERE id = %s
            """, (payment_id,))
            return True


def get_usage_history(user_id: str, days: int = 7):
    """مصرف روزانه در N روز اخیر. تاریخ‌های بدون استفاده هم با مقدار ۰ برمی‌گردند."""
    from datetime import date, timedelta
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT date, chars_used FROM usage
                WHERE user_id = %s AND date >= CURRENT_DATE - INTERVAL '%s days'
            """, (user_id, days - 1))
            rows = {r[0].isoformat(): int(r[1]) for r in cur.fetchall()}

    today = date.today()
    result = []
    for i in range(days - 1, -1, -1):
        d = today - timedelta(days=i)
        label = "امروز" if i == 0 else ("دیروز" if i == 1 else f"{i} روز پیش")
        result.append({
            "date": d.isoformat(),
            "label": label,
            "chars_used": rows.get(d.isoformat(), 0),
        })
    return result
