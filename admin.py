import os
import shutil
import base64
from fastapi import APIRouter, Request, Form
from fastapi.responses import HTMLResponse, RedirectResponse

from billing import (
    approve_payment, reject_payment, list_pending_payments,
    get_dashboard_stats, list_all_users, list_all_subscriptions, list_all_payments,
    list_plans, activate_subscription, cancel_all_user_subscriptions,
    record_manual_payment, get_user_by_email,
)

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


def _unauth_response(err):
    headers = {"WWW-Authenticate": 'Basic realm="ParsGoo Admin"'}
    return HTMLResponse(f"<h1>احراز هویت لازم است</h1><p>{err}</p>", status_code=401, headers=headers)


def _layout(title: str, body: str, active: str = "dashboard", msg: str = None):
    nav_items = [
        ("dashboard", "/admin/dashboard", "📊 داشبورد"),
        ("users", "/admin/users", "👥 کاربران"),
        ("subscriptions", "/admin/subscriptions", "💎 اشتراک‌ها"),
        ("payments", "/admin/payments", "💰 پرداخت‌ها"),
    ]
    nav_html = ""
    for key, url, label in nav_items:
        cls = "nav-item active" if key == active else "nav-item"
        nav_html += f'<a href="{url}" class="{cls}">{label}</a>'

    msg_html = ""
    if msg:
        messages = {
            "activated": ("✅ اشتراک با موفقیت فعال شد", "success"),
            "cancelled": ("✅ اشتراک لغو شد", "success"),
            "payment_recorded": ("✅ پرداخت ثبت و اشتراک فعال شد", "success"),
            "error": ("❌ خطا در انجام عملیات", "error"),
        }
        text, kind = messages.get(msg, ("", "info"))
        if text:
            msg_html = f'<div class="flash flash-{kind}">{text}</div>'

    return f"""<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{title} | پارس‌گو ادمین</title>
<link href="https://fonts.googleapis.com/css2?family=Vazirmatn:wght@400;500;600;700;800&display=swap" rel="stylesheet">
<style>
  * {{ margin:0; padding:0; box-sizing:border-box; }}
  body {{ font-family:'Vazirmatn',Tahoma,sans-serif; background:#0a0f1e; color:#f8fafc; min-height:100vh; padding:24px; }}
  .container {{ max-width:1100px; margin:0 auto; }}
  nav {{ display:flex; gap:8px; margin-bottom:24px; flex-wrap:wrap; }}
  .nav-item {{ padding:10px 18px; background:#131a2e; border:1px solid rgba(148,163,184,.12); border-radius:12px; color:#94a3b8; text-decoration:none; font-weight:600; font-size:14px; transition:all .2s; }}
  .nav-item:hover {{ border-color:#6366f1; color:#f8fafc; }}
  .nav-item.active {{ background:linear-gradient(135deg,#6366f1,#a78bfa); color:#fff; border-color:transparent; }}
  h1 {{ margin-bottom:20px; font-size:22px; }}
  .flash {{ padding:12px 18px; border-radius:12px; margin-bottom:16px; font-weight:600; font-size:14px; }}
  .flash-success {{ background:rgba(52,211,153,.12); border:1px solid rgba(52,211,153,.3); color:#34d399; }}
  .flash-error {{ background:rgba(248,113,113,.12); border:1px solid rgba(248,113,113,.3); color:#f87171; }}
  .grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(180px,1fr)); gap:14px; margin-bottom:24px; }}
  .stat {{ background:#131a2e; border:1px solid rgba(148,163,184,.12); border-radius:16px; padding:18px; }}
  .stat-label {{ color:#94a3b8; font-size:12px; margin-bottom:6px; }}
  .stat-value {{ font-size:26px; font-weight:800; color:#a78bfa; }}
  .stat-value.green {{ color:#34d399; }}
  .stat-value.warn {{ color:#fbbf24; }}
  table {{ width:100%; border-collapse:collapse; background:#131a2e; border-radius:14px; overflow:hidden; font-size:13px; }}
  th {{ background:#1a2338; padding:12px 10px; text-align:right; font-size:12px; font-weight:700; color:#94a3b8; }}
  td {{ padding:11px 10px; border-top:1px solid rgba(148,163,184,.08); }}
  tr:hover {{ background:rgba(129,140,248,.05); }}
  .btn-sm {{ padding:6px 12px; border-radius:8px; border:none; font-family:inherit; font-size:11px; font-weight:700; cursor:pointer; }}
  .btn-basic {{ background:rgba(99,102,241,.2); color:#818cf8; border:1px solid rgba(99,102,241,.3); }}
  .btn-pro {{ background:rgba(167,139,250,.2); color:#a78bfa; border:1px solid rgba(167,139,250,.3); }}
  .btn-danger {{ background:rgba(248,113,113,.15); color:#f87171; border:1px solid rgba(248,113,113,.3); }}
  .badge {{ display:inline-block; padding:2px 8px; border-radius:6px; font-size:11px; font-weight:700; }}
  .badge-free {{ background:rgba(148,163,184,.15); color:#94a3b8; }}
  .badge-basic {{ background:rgba(99,102,241,.2); color:#818cf8; }}
  .badge-pro {{ background:rgba(167,139,250,.2); color:#a78bfa; }}
  .badge-paid {{ background:rgba(52,211,153,.15); color:#34d399; }}
  .badge-pending {{ background:rgba(251,191,36,.15); color:#fbbf24; }}
  .badge-failed {{ background:rgba(248,113,113,.15); color:#f87171; }}
  .form-box {{ background:#131a2e; border:1px solid rgba(148,163,184,.12); border-radius:14px; padding:18px; margin-bottom:20px; }}
  .form-box h3 {{ margin-bottom:12px; font-size:15px; font-weight:700; }}
  .form-row {{ display:flex; gap:10px; flex-wrap:wrap; }}
  .form-row input, .form-row select {{ padding:9px 12px; background:#1a2338; border:1px solid rgba(148,163,184,.12); border-radius:8px; color:#f8fafc; font-family:inherit; font-size:13px; outline:none; flex:1; min-width:140px; }}
  .form-row button {{ padding:9px 18px; background:linear-gradient(135deg,#6366f1,#a78bfa); border:none; border-radius:8px; color:#fff; font-family:inherit; font-size:13px; font-weight:700; cursor:pointer; }}
  .empty {{ text-align:center; padding:40px; color:#94a3b8; font-size:14px; background:#131a2e; border-radius:14px; }}
  .info {{ color:#94a3b8; font-size:13px; margin-bottom:14px; }}
  .footer {{ margin-top:30px; padding-top:16px; border-top:1px solid rgba(148,163,184,.12); color:#94a3b8; font-size:13px; text-align:center; }}
  .footer a {{ color:#818cf8; text-decoration:none; }}
</style>
</head>
<body>
<div class="container">
  <nav>{nav_html}</nav>
  {msg_html}
  <h1>{title}</h1>
  {body}
  <div class="footer"><a href="/">← بازگشت به سایت</a></div>
</div>
</body>
</html>"""


@router.get("/dashboard", response_class=HTMLResponse)
def dashboard(request: Request, msg: str = None):
    ok, err = _check_auth(request)
    if ok is not True:
        return _unauth_response(err)

    stats = get_dashboard_stats()
    body = f"""
    <div class="grid">
      <div class="stat"><div class="stat-label">کاربران</div><div class="stat-value">{stats['total_users']:,}</div></div>
      <div class="stat"><div class="stat-label">اشتراک‌های فعال</div><div class="stat-value green">{stats['active_subscriptions']:,}</div></div>
      <div class="stat"><div class="stat-label">پرداخت موفق</div><div class="stat-value green">{stats['paid_payments']:,}</div></div>
      <div class="stat"><div class="stat-label">پرداخت در انتظار</div><div class="stat-value warn">{stats['pending_payments']:,}</div></div>
      <div class="stat"><div class="stat-label">درآمد کل (تومان)</div><div class="stat-value green">{stats['total_revenue_toman']:,}</div></div>
      <div class="stat"><div class="stat-label">مصرف امروز (کاراکتر)</div><div class="stat-value">{stats['today_chars_used']:,}</div></div>
    </div>
    """
    return HTMLResponse(_layout("داشبورد", body, active="dashboard", msg=msg))


@router.get("/users", response_class=HTMLResponse)
def users_page(request: Request, msg: str = None):
    ok, err = _check_auth(request)
    if ok is not True:
        return _unauth_response(err)

    users = list_all_users()
    if not users:
        body = '<div class="empty">هنوز کاربری ثبت‌نام نکرده</div>'
    else:
        rows = ""
        for u in users:
            plan_badge = f'<span class="badge badge-{u["plan_name"]}">{u["plan_title"]}</span>'
            expires = u["expires_at"][:10] if u["expires_at"] else "-"
            chars_text = "نامحدود" if u["daily_chars"] == 0 else f'{u["daily_chars"]:,}'
            used_text = f'{u["used_today"]:,} / {chars_text}'

            actions = ""
            if u["plan_name"] != "basic":
                actions += f'<form method="post" action="/admin/users/{u["id"]}/activate" style="display:inline"><input type="hidden" name="plan_id" value="2"><button class="btn-sm btn-basic" type="submit">پایه</button></form> '
            if u["plan_name"] != "pro":
                actions += f'<form method="post" action="/admin/users/{u["id"]}/activate" style="display:inline"><input type="hidden" name="plan_id" value="3"><button class="btn-sm btn-pro" type="submit">حرفه‌ای</button></form> '
            if u["plan_name"] != "free":
                actions += f'<form method="post" action="/admin/users/{u["id"]}/cancel" style="display:inline"><button class="btn-sm btn-danger" type="submit">لغو</button></form>'

            rows += f"""
            <tr>
              <td style="max-width:180px; overflow:hidden; text-overflow:ellipsis;">{u['email']}</td>
              <td>{plan_badge}</td>
              <td>{expires}</td>
              <td>{used_text}</td>
              <td style="white-space:nowrap">{actions}</td>
            </tr>
            """
        body = f"""
        <p class="info">مجموع {len(users):,} کاربر — برای ارتقا یا لغو، دکمه‌های مربوطه را بزنید.</p>
        <table>
          <thead><tr><th>ایمیل</th><th>پلن</th><th>انقضا</th><th>مصرف امروز</th><th>عملیات</th></tr></thead>
          <tbody>{rows}</tbody>
        </table>
        """
    return HTMLResponse(_layout("کاربران", body, active="users", msg=msg))


@router.post("/users/{user_id}/activate")
async def activate_user(request: Request, user_id: str, plan_id: int = Form(...)):
    ok, err = _check_auth(request)
    if ok is not True:
        return _unauth_response(err)
    try:
        activate_subscription(user_id, plan_id)
        return RedirectResponse("/admin/users?msg=activated", status_code=303)
    except Exception:
        return RedirectResponse("/admin/users?msg=error", status_code=303)


@router.post("/users/{user_id}/cancel")
async def cancel_user(request: Request, user_id: str):
    ok, err = _check_auth(request)
    if ok is not True:
        return _unauth_response(err)
    try:
        cancel_all_user_subscriptions(user_id)
        return RedirectResponse("/admin/users?msg=cancelled", status_code=303)
    except Exception:
        return RedirectResponse("/admin/users?msg=error", status_code=303)


@router.get("/subscriptions", response_class=HTMLResponse)
def subs_page(request: Request, msg: str = None):
    ok, err = _check_auth(request)
    if ok is not True:
        return _unauth_response(err)

    subs = list_all_subscriptions()
    if not subs:
        body = '<div class="empty">هنوز اشتراکی ثبت نشده</div>'
    else:
        rows = ""
        for s in subs:
            status_badge = '<span class="badge badge-paid">فعال</span>' if s["is_currently_active"] else '<span class="badge badge-free">منقضی</span>'
            rows += f"""
            <tr>
              <td>#{s['id']}</td>
              <td style="max-width:180px; overflow:hidden; text-overflow:ellipsis;">{s['email'] or s['user_id']}</td>
              <td><span class="badge badge-{s['name']}">{s['title']}</span></td>
              <td>{s['started_at'][:10] if s['started_at'] else '-'}</td>
              <td>{s['expires_at'][:10] if s['expires_at'] else '-'}</td>
              <td>{status_badge}</td>
            </tr>
            """
        body = f"""
        <p class="info">مجموع {len(subs):,} اشتراک</p>
        <table>
          <thead><tr><th>#</th><th>کاربر</th><th>پلن</th><th>شروع</th><th>انقضا</th><th>وضعیت</th></tr></thead>
          <tbody>{rows}</tbody>
        </table>
        """
    return HTMLResponse(_layout("اشتراک‌ها", body, active="subscriptions", msg=msg))


@router.get("/payments", response_class=HTMLResponse)
def payments_page(request: Request, msg: str = None):
    ok, err = _check_auth(request)
    if ok is not True:
        return _unauth_response(err)

    pending = list_pending_payments()
    payments = list_all_payments()
    plans = list_plans()

    plan_opts = "".join(
        f'<option value="{p["id"]}">{p["title"]} ({p["price_toman"]:,} تومان)</option>'
        for p in plans if p["price_toman"] > 0
    )

    # بخش در انتظار تأیید
    if pending:
        pending_rows = ""
        for p in pending:
            date = (p["created_at"] or "")[:16].replace("T", " ")
            pending_rows += f"""
            <tr>
              <td>#{p['id']}</td>
              <td style="max-width:180px; overflow:hidden; text-overflow:ellipsis;">{p['email'] or p['user_id']}</td>
              <td><span class="badge badge-{p['plan_name']}">{p['plan_title']}</span></td>
              <td>{p['amount_toman']:,} تومان</td>
              <td>{date}</td>
              <td style="white-space:nowrap">
                <form method="post" action="/admin/payments/{p['id']}/approve" style="display:inline-flex; gap:4px">
                  <input name="ref_id" type="text" placeholder="شماره پیگیری" style="padding:6px 8px; border:1px solid rgba(148,163,184,.12); border-radius:6px; background:#1a2338; color:#f8fafc; font-family:inherit; font-size:11px; width:110px; outline:none;">
                  <button class="btn-sm btn-basic" type="submit">تأیید</button>
                </form>
                <form method="post" action="/admin/payments/{p['id']}/reject" style="display:inline">
                  <button class="btn-sm btn-danger" type="submit">رد</button>
                </form>
              </td>
            </tr>
            """
        pending_section = f"""
        <div class="form-box" style="border-color:rgba(251,191,36,.3)">
          <h3>⏳ در انتظار تأیید ({len(pending)})</h3>
          <p class="info" style="margin-bottom:12px">
            این درخواست‌ها از طرف کاربران ثبت شده. پس از بررسی واریز، «تأیید» را بزنید تا اشتراک فعال شود.
          </p>
          <table>
            <thead><tr><th>#</th><th>کاربر</th><th>پلن</th><th>مبلغ</th><th>تاریخ</th><th>عملیات</th></tr></thead>
            <tbody>{pending_rows}</tbody>
          </table>
        </div>
        """
    else:
        pending_section = ""

    # فرم پرداخت دستی
    manual_form = f"""
    <div class="form-box">
      <h3>💳 ثبت پرداخت دستی (برای کاربران خارج از درخواست)</h3>
      <p class="info" style="margin-bottom:12px">
        اگر کاربر مستقیم واریز کرد و درخواستی ثبت نکرده، این فرم را پر کنید.
      </p>
      <form method="post" action="/admin/payments/manual" class="form-row">
        <input name="email" type="email" placeholder="ایمیل کاربر" required>
        <select name="plan_id" required>{plan_opts}</select>
        <input name="ref_id" type="text" placeholder="شماره پیگیری (اختیاری)">
        <button type="submit">ثبت و فعال‌سازی</button>
      </form>
    </div>
    """

    # لیست همه پرداخت‌ها
    if not payments:
        list_html = '<div class="empty">هنوز پرداختی ثبت نشده</div>'
    else:
        rows = ""
        for p in payments:
            status_badge = f'<span class="badge badge-{p["status"]}">{p["status"]}</span>'
            rows += f"""
            <tr>
              <td>#{p['id']}</td>
              <td style="max-width:180px; overflow:hidden; text-overflow:ellipsis;">{p['email'] or p['user_id']}</td>
              <td><span class="badge badge-{p['plan_name']}">{p['plan_title']}</span></td>
              <td>{p['amount_toman']:,}</td>
              <td>{status_badge}</td>
              <td>{p['ref_id'] or '-'}</td>
              <td>{p['created_at'][:10] if p['created_at'] else '-'}</td>
            </tr>
            """
        list_html = f"""
        <h3 style="margin-top:24px; margin-bottom:12px; font-size:15px">📜 همه پرداخت‌ها</h3>
        <table>
          <thead><tr><th>#</th><th>کاربر</th><th>پلن</th><th>مبلغ</th><th>وضعیت</th><th>پیگیری</th><th>تاریخ</th></tr></thead>
          <tbody>{rows}</tbody>
        </table>
        """

    return HTMLResponse(_layout("پرداخت‌ها", pending_section + manual_form + list_html, active="payments", msg=msg))


@router.post("/payments/manual")
async def record_payment_endpoint(
    request: Request,
    email: str = Form(...),
    plan_id: int = Form(...),
    ref_id: str = Form(""),
):
    ok, err = _check_auth(request)
    if ok is not True:
        return _unauth_response(err)
    try:
        user = get_user_by_email(email.strip())
        if not user:
            return RedirectResponse("/admin/payments?msg=error", status_code=303)
        record_manual_payment(user["id"], plan_id, ref_id.strip() or None)
        return RedirectResponse("/admin/payments?msg=payment_recorded", status_code=303)
    except Exception:
        return RedirectResponse("/admin/payments?msg=error", status_code=303)



@router.post("/payments/{payment_id}/approve")
async def approve_payment_endpoint(
    request: Request,
    payment_id: int,
    ref_id: str = Form(""),
):
    ok, err = _check_auth(request)
    if ok is not True:
        return _unauth_response(err)
    try:
        approve_payment(payment_id, ref_id.strip() or None)
        return RedirectResponse("/admin/payments?msg=activated", status_code=303)
    except Exception:
        return RedirectResponse("/admin/payments?msg=error", status_code=303)


@router.post("/payments/{payment_id}/reject")
async def reject_payment_endpoint(request: Request, payment_id: int):
    ok, err = _check_auth(request)
    if ok is not True:
        return _unauth_response(err)
    try:
        reject_payment(payment_id)
        return RedirectResponse("/admin/payments?msg=cancelled", status_code=303)
    except Exception:
        return RedirectResponse("/admin/payments?msg=error", status_code=303)


@router.get("/stats/disk")
def disk_stats(request: Request):
    ok, err = _check_auth(request)
    if ok is not True:
        return _unauth_response(err)

    try:
        total, used, free = shutil.disk_usage("/")
    except Exception:
        return JSONResponse({"error": "cannot read disk stats"}, status_code=500)

    # آمار فایل‌های صوتی داخل container
    audio_dir = "/app/audio"
    audio_count = 0
    audio_size = 0
    if os.path.exists(audio_dir):
        try:
            for f in os.listdir(audio_dir):
                p = os.path.join(audio_dir, f)
                if os.path.isfile(p):
                    audio_size += os.path.getsize(p)
                    audio_count += 1
        except Exception:
            pass

    return {
        "disk_total_gb": round(total / (1024**3), 2),
        "disk_used_gb": round(used / (1024**3), 2),
        "disk_free_gb": round(free / (1024**3), 2),
        "disk_percent": round(used / total * 100, 1),
        "audio_files": audio_count,
        "audio_size_mb": round(audio_size / (1024**2), 2),
    }
