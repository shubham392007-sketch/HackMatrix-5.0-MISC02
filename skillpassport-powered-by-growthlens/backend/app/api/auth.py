import uuid
from datetime import datetime, timezone
import bcrypt
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from backend.app.db.session import get_db
from backend.app.core.logging import get_logger

logger = get_logger("api.auth")
router = APIRouter(prefix="/auth", tags=["Authentication"])


class SignupRequest(BaseModel):
    email: str
    password: str
    full_name: str | None = None
    role: str = "employee"


class SignupResponse(BaseModel):
    success: bool
    user_id: str
    email: str
    message: str


class PasswordResetRequest(BaseModel):
    email: str
    new_password: str


@router.post("/signup", response_model=SignupResponse)
def direct_signup(req: SignupRequest, db: Session = Depends(get_db)):
    """
    Direct signup bypassing Supabase Auth email confirmation is strictly disabled for security.
    All user registrations must proceed through the official Supabase Auth flow with email verification.
    """
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Direct database registration is disabled for security. Please sign up using the official authentication flow with email verification.",
    )


@router.post("/reset-password")
def direct_reset_password(req: PasswordResetRequest, db: Session = Depends(get_db)):
    """
    Unauthenticated password reset is strictly disabled to prevent account takeover.
    Password resets must be initiated via Supabase Auth recovery emails and confirmed using
    a verified recovery session.
    """
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Direct unauthenticated password resets are disabled for security. Please use the password recovery flow via email.",
    )
