import os
import base64
from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from billing import get_dashboard_stats

router = APIRouter(prefix="/admin")

ADMIN_USER = os.getenv("ADMIN_USER", "admin")
ADMIN_PASS = os.getenv("ADMIN_PASS", "")


def _check_auth(request: Request):
    if not ADMIN_PASS:
        return False, "ADMIN_PASS not set in .env"
    auth = request.headers.get("authorization", "")
    if not auth.startswith("Basic "):
        return None, "auth required"
    try:
        decoded = base64.b64decode(auth[6:]).decode().split(":", 1)
        if decoded[0] == ADMIN_USER and decoded[1] == ADMIN_PASS:
            return True, None
    except Exception:
        pass
    return None, "invalid"


def _render_dashboard(stats: dict) -> str:
    return f"""
<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>پنل مدیریت | پارس‌گو</title>
<link href="https://fonts.googleapis.com/css2?family=Vazirmatn:wght@400;600;700;800&display=swap" rel="stylesheet">
<style>
  * {{ margin:0; padding:0; box-sizing:border-box; }}
  body {{ font-family:'Vazirmatn',Tahoma,sans-serif; background:#0a0f1e; color:#f8fafc; min-height:100vh; padding:24px; }}
  .container {{ max-width:960px; margin:0 auto; }}
  h1 {{ margin-bottom:24px; font-size:24px; }}
  .grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(180px,1fr)); gap:14px; margin-bottom:24px; }}
  .stat {{ background:#131a2e; border:1px solid rgba(148,163,184,.12); border-radius:16px; padding:18px; }}
  .stat-label {{ color:#94a3b8; font-size:12px; margin-bottom:6px; }}
  .stat-value {{ font-size:26px; font-weight:800; color:#a78bfa; }}
  .stat-value.green {{ color:#34d399; }}
  .stat-value.warn {{ color:#fbbf24; }}
  .footer {{ margin-top:24px; padding-top:16px; border-top:1px solid rgba(148,163,184,.12); color:#94a3b8; font-size:13px; }}
  a {{ color:#818cf8; text-decoration:none; }}
  a:hover {{ text-decoration:underline; }}
  code {{ background:#1a2338; padding:2px 6px; border-radius:5px; font-size:12px; }}
</style>
</head>
<body>
<div class="container">
  <h1>📊 پنل مدیریت پارس‌گو</h1>
  <div class="grid">
    <div class="stat">
      <div class="stat-label">کاربران</div>
      <div class="stat-value">{stats['total_users']:,}</div>
    </div>
    <div class="stat">
      <div class="stat-label">اشتراک‌های فعال</div>
      <div class="stat-value green">{stats['active_subscriptions']:,}</div>
    </div>
    <div class="stat">
      <div class="stat-label">پرداخت موفق</div>
      <div class="stat-value green">{stats['paid_payments']:,}</div>
    </div>
    <div class="stat">
      <div class="stat-label">پرداخت در انتظار</div>
      <div class="stat-value warn">{stats['pending_payments']:,}</div>
    </div>
    <div class="stat">
      <div class="stat-label">درآمد کل (تومان)</div>
      <div class="stat-value green">{stats['total_revenue_toman']:,}</div>
    </div>
    <div class="stat">
      <div class="stat-label">مصرف امروز (کاراکتر)</div>
      <div class="stat-value">{stats['today_chars_used']:,}</div>
    </div>
  </div>
  <div class="footer">
    <p>APIهای مرتبط: <code>/api/plans</code> · <code>/api/subscription</code></p>
    <p style="margin-top:8px;"><a href="/">← بازگشت به صفحه اصلی</a></p>
  </div>
</div>
</body>
</html>
"""


@router.get("/dashboard", response_class=HTMLResponse)
def dashboard(request: Request):
    ok, err = _check_auth(request)
    if ok is not True:
        headers = {"WWW-Authenticate": 'Basic realm="ParsGoo Admin"'}
        return HTMLResponse(f"<h1>احراز هویت لازم است</h1><p>{err}</p>", status_code=401, headers=headers)
    stats = get_dashboard_stats()
    return HTMLResponse(_render_dashboard(stats))
