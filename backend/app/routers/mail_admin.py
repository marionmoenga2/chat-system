"""
Admin-only helpers to check that email alerts are set up.
"""
import os

from fastapi import APIRouter, Depends, HTTPException

from app import auth, mailer

router = APIRouter(prefix="/api/mail", tags=["Email"])


def require_admin(current_user=Depends(auth.get_current_user)):
    if not getattr(current_user, "is_admin", False):
        raise HTTPException(status_code=403, detail="Administrators only")
    return current_user


@router.get("/status")
def mail_status(admin_user=Depends(require_admin)):
    """Which settings the server can see (yes/no only, never the values)."""
    names = ("BREVO_API_KEY", "MAIL_SENDER_EMAIL", "ADMIN_NOTIFY_EMAIL", "ADMIN_APPROVALS_URL")
    status = {name: bool(os.getenv(name, "").strip()) for name in names}
    status["configured"] = mailer.mail_configured()
    return status


@router.post("/test")
def send_test_email(admin_user=Depends(require_admin)):
    ok, detail = mailer.send_test()
    return {"sent": ok, "detail": detail}
