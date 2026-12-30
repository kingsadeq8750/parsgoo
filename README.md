# پارس‌گو (ParsGoo)

پلتفرم TTS چندزبانه فارسی-کوردی

## ساختار
- main.py: FastAPI (auth, tts, plans, admin)
- auth.py: JWT + bcrypt
- db.py: psycopg + helpers
- billing.py: plans, subscriptions, payments
- admin.py: /admin/dashboard (Basic Auth)
- tts_engine.py: Edge TTS فارسی (قابل تعمیم به کوردی)
- normalize.py: نرمال‌سازی فارسی
- errors.py: کدهای خطای EXXXX
- static/: UI + PWA

## اجرا
docker compose up -d --build

## وضعیت
- زبان‌ها: فارسی (فعال) + کوردی (در حال توسعه)
- پرداخت: آماده، منتظر merchant_id زرین‌پال