"""
Registration approvals: new sign-ups wait here until an administrator approves them.
"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app import auth, models

router = APIRouter(prefix="/api/approvals", tags=["Registration approvals"])


def require_admin(current_user=Depends(auth.get_current_user)):
    if not getattr(current_user, "is_admin", False):
        raise HTTPException(status_code=403, detail="Administrators only")
    return current_user


def pending_query(db: Session):
    return db.query(models.User).filter(
        models.User.is_approved.is_(False),
        models.User.is_active.is_(True),
    )


@router.get("/count")
def pending_count(db: Session = Depends(get_db), admin_user=Depends(require_admin)):
    return {"pending": pending_query(db).count()}


@router.get("/pending")
def list_pending(db: Session = Depends(get_db), admin_user=Depends(require_admin)):
    rows = pending_query(db).order_by(models.User.created_at.asc()).all()
    return [
        {
            "id": u.id,
            "username": u.username,
            "email": u.email,
            "created_at": (u.created_at.isoformat() + "Z") if u.created_at else None,
        }
        for u in rows
    ]


@router.post("/approve-all")
def approve_all(db: Session = Depends(get_db), admin_user=Depends(require_admin)):
    count = pending_query(db).update(
        {models.User.is_approved: True}, synchronize_session=False
    )
    db.commit()
    return {"ok": True, "approved": count}


@router.post("/{user_id}/approve")
def approve(user_id: int, db: Session = Depends(get_db), admin_user=Depends(require_admin)):
    user = db.get(models.User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    user.is_approved = True
    db.commit()
    return {"ok": True, "username": user.username}


@router.delete("/{user_id}")
def reject(user_id: int, db: Session = Depends(get_db), admin_user=Depends(require_admin)):
    user = db.get(models.User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if user.is_approved:
        raise HTTPException(status_code=400, detail="Only waiting requests can be rejected")

    try:
        db.delete(user)
        db.commit()
        return {"ok": True, "deleted": True}
    except Exception:
        # The account has linked records, so block it instead of deleting it
        db.rollback()
        user = db.get(models.User, user_id)
        user.is_active = False
        db.commit()
        return {"ok": True, "deleted": False}
