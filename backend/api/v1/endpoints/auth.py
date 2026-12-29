from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.config import get_settings
from backend.core.security import (
    create_access_token,
    ensure_utc,
    generate_opaque_token,
    get_current_user,
    hash_password,
    hash_token,
    needs_rehash,
    rate_limit,
    record_audit_event,
    utcnow,
    verify_password,
)
from backend.db.models import (
    EmailVerification,
    PasswordReset,
    Subscription,
    User,
    UserProfile,
    UserSession,
)
from backend.db.session import get_db
from backend.schemas.auth import (
    AuthResponse,
    ForgotPasswordRequest,
    LoginRequest,
    LogoutRequest,
    MessageResponse,
    RefreshTokenRequest,
    RegisterRequest,
    ResetPasswordRequest,
    UpdateProfileRequest,
    UserSummary,
    VerifyEmailRequest,
)

router = APIRouter()


def _serialize_user(user: User, db: Session) -> UserSummary:
    profile = db.scalar(select(UserProfile).where(UserProfile.user_id == user.id))
    sub = db.scalar(
        select(Subscription)
        .where(Subscription.user_id == user.id)
        .order_by(Subscription.created_at.desc())
    )
    return UserSummary(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        is_verified=user.is_verified,
        institution=profile.institution if profile else None,
        research_field=profile.research_field if profile else None,
        bio=profile.bio if profile else None,
        plan=sub.plan if sub else "free",
        preferences=profile.preferences_json if profile else {},
        created_at=user.created_at,
    )


def _create_session(
    db: Session,
    user: User,
    remember_me: bool,
    request: Request | None,
) -> str:
    settings = get_settings()
    raw_refresh = generate_opaque_token(40)
    days = settings.refresh_token_remember_days if remember_me else settings.refresh_token_expire_days
    session = UserSession(
        user_id=user.id,
        refresh_token_hash=hash_token(raw_refresh),
        remember_me=remember_me,
        user_agent=request.headers.get("user-agent", "")[:300] if request else None,
        ip_address=request.client.host if request and request.client else None,
        expires_at=utcnow() + timedelta(days=days),
    )
    db.add(session)
    return raw_refresh


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def register(
    payload: RegisterRequest,
    request: Request,
    _: None = Depends(rate_limit("auth_register", limit=20)),
    db: Session = Depends(get_db),
) -> AuthResponse:
    settings = get_settings()
    email_normalized = payload.email.strip().lower()
    existing = db.scalar(select(User).where(User.email == email_normalized))
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    user = User(
        email=email_normalized,
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        role="researcher",
        is_verified=False,
    )
    db.add(user)
    db.flush()

    profile = UserProfile(
        user_id=user.id,
        institution=payload.institution.strip() if payload.institution else None,
        research_field=payload.research_field.strip() if payload.research_field else None,
        preferences_json={"theme": "dark"},
    )
    subscription = Subscription(user_id=user.id, plan="free", status="active", provider="internal")
    raw_verify_token = generate_opaque_token(32)
    verification = EmailVerification(
        user_id=user.id,
        token_hash=hash_token(raw_verify_token),
        expires_at=utcnow() + timedelta(hours=24),
    )
    db.add_all([profile, subscription, verification])

    raw_refresh = _create_session(db, user, remember_me=False, request=request)
    record_audit_event(db, "auth.register", user_id=user.id, request=request)
    db.commit()
    db.refresh(user)

    access_token, expires_in = create_access_token(user)
    return AuthResponse(
        access_token=access_token,
        refresh_token=raw_refresh,
        expires_in=expires_in,
        user=_serialize_user(user, db),
        dev_verification_token=raw_verify_token if settings.app_env != "production" else None,
    )


@router.post("/login", response_model=AuthResponse)
def login(
    payload: LoginRequest,
    request: Request,
    _: None = Depends(rate_limit("auth_login", limit=30)),
    db: Session = Depends(get_db),
) -> AuthResponse:
    settings = get_settings()
    email_normalized = payload.email.strip().lower()
    user = db.scalar(select(User).where(User.email == email_normalized))

    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    now = utcnow()
    locked_until = ensure_utc(user.locked_until)
    if locked_until and locked_until > now:
        raise HTTPException(
            status_code=status.HTTP_423_LOCKED,
            detail="Account temporarily locked due to repeated failed login attempts. Try again later.",
        )

    if not verify_password(payload.password, user.password_hash):
        user.failed_login_attempts += 1
        if user.failed_login_attempts >= settings.max_failed_login_attempts:
            user.locked_until = now + timedelta(minutes=settings.lockout_minutes)
        record_audit_event(db, "auth.login_failed", user_id=user.id, request=request)
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    user.failed_login_attempts = 0
    user.locked_until = None
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(payload.password)

    raw_refresh = _create_session(db, user, remember_me=payload.remember_me, request=request)
    record_audit_event(db, "auth.login_success", user_id=user.id, request=request)
    db.commit()
    db.refresh(user)

    access_token, expires_in = create_access_token(user)
    return AuthResponse(
        access_token=access_token,
        refresh_token=raw_refresh,
        expires_in=expires_in,
        user=_serialize_user(user, db),
    )


@router.post("/refresh", response_model=AuthResponse)
def refresh_tokens(
    payload: RefreshTokenRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> AuthResponse:
    token_hash = hash_token(payload.refresh_token)
    session = db.scalar(select(UserSession).where(UserSession.refresh_token_hash == token_hash))
    now = utcnow()

    if not session or session.revoked_at is not None or ensure_utc(session.expires_at) <= now:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token is invalid or expired.",
        )

    user = db.get(User, session.user_id)
    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Account is inactive.",
        )

    # Rotate refresh token
    session.revoked_at = now
    new_refresh = _create_session(db, user, remember_me=session.remember_me, request=request)
    record_audit_event(db, "auth.refresh", user_id=user.id, request=request)
    db.commit()

    access_token, expires_in = create_access_token(user)
    return AuthResponse(
        access_token=access_token,
        refresh_token=new_refresh,
        expires_in=expires_in,
        user=_serialize_user(user, db),
    )


@router.post("/logout", response_model=MessageResponse)
def logout(
    payload: LogoutRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    now = utcnow()
    if payload.refresh_token:
        session = db.scalar(
            select(UserSession).where(
                UserSession.refresh_token_hash == hash_token(payload.refresh_token),
                UserSession.user_id == user.id,
            )
        )
        if session and session.revoked_at is None:
            session.revoked_at = now
    else:
        active_sessions = db.scalars(
            select(UserSession).where(
                UserSession.user_id == user.id,
                UserSession.revoked_at.is_(None),
            )
        ).all()
        for sess in active_sessions:
            sess.revoked_at = now

    record_audit_event(db, "auth.logout", user_id=user.id, request=request)
    db.commit()
    return MessageResponse(message="Signed out successfully.")


@router.post("/verify-email", response_model=MessageResponse)
def verify_email(
    payload: VerifyEmailRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> MessageResponse:
    record = db.scalar(
        select(EmailVerification).where(EmailVerification.token_hash == hash_token(payload.token))
    )
    now = utcnow()
    if not record or record.used_at is not None or ensure_utc(record.expires_at) <= now:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Verification token is invalid or has expired.",
        )

    user = db.get(User, record.user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    user.is_verified = True
    record.used_at = now
    record_audit_event(db, "auth.verify_email", user_id=user.id, request=request)
    db.commit()
    return MessageResponse(message="Email address verified.")


@router.post("/forgot-password", response_model=MessageResponse)
def forgot_password(
    payload: ForgotPasswordRequest,
    request: Request,
    _: None = Depends(rate_limit("auth_forgot", limit=10)),
    db: Session = Depends(get_db),
) -> MessageResponse:
    settings = get_settings()
    email_normalized = payload.email.strip().lower()
    user = db.scalar(select(User).where(User.email == email_normalized))
    dev_token = None

    if user and user.is_active:
        raw_token = generate_opaque_token(32)
        reset = PasswordReset(
            user_id=user.id,
            token_hash=hash_token(raw_token),
            expires_at=utcnow() + timedelta(hours=1),
        )
        db.add(reset)
        record_audit_event(db, "auth.forgot_password", user_id=user.id, request=request)
        db.commit()
        if settings.app_env != "production":
            dev_token = raw_token

    return MessageResponse(
        message="If an account exists for that email, a password reset link has been issued.",
        dev_token=dev_token,
    )


@router.post("/reset-password", response_model=MessageResponse)
def reset_password(
    payload: ResetPasswordRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> MessageResponse:
    record = db.scalar(
        select(PasswordReset).where(PasswordReset.token_hash == hash_token(payload.token))
    )
    now = utcnow()
    if not record or record.used_at is not None or ensure_utc(record.expires_at) <= now:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Reset token is invalid or has expired.",
        )

    user = db.get(User, record.user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    user.password_hash = hash_password(payload.new_password)
    user.failed_login_attempts = 0
    user.locked_until = None
    record.used_at = now

    # Revoke all existing refresh sessions on password reset
    sessions = db.scalars(
        select(UserSession).where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
    ).all()
    for sess in sessions:
        sess.revoked_at = now

    record_audit_event(db, "auth.reset_password", user_id=user.id, request=request)
    db.commit()
    return MessageResponse(message="Password updated successfully.")


@router.get("/me", response_model=UserSummary)
def get_me(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserSummary:
    return _serialize_user(user, db)


@router.patch("/me", response_model=UserSummary)
def update_me(
    payload: UpdateProfileRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserSummary:
    if payload.full_name is not None:
        user.full_name = payload.full_name.strip()

    profile = db.scalar(select(UserProfile).where(UserProfile.user_id == user.id))
    if not profile:
        profile = UserProfile(user_id=user.id)
        db.add(profile)

    if payload.institution is not None:
        profile.institution = payload.institution.strip() or None
    if payload.research_field is not None:
        profile.research_field = payload.research_field.strip() or None
    if payload.bio is not None:
        profile.bio = payload.bio.strip() or None
    if payload.preferences is not None:
        merged = dict(profile.preferences_json or {})
        merged.update(payload.preferences)
        profile.preferences_json = merged

    db.commit()
    db.refresh(user)
    return _serialize_user(user, db)


@router.get("/sessions")
def list_sessions(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    sessions = db.scalars(
        select(UserSession)
        .where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
        .order_by(UserSession.created_at.desc())
    ).all()
    return {
        "sessions": [
            {
                "id": s.id,
                "user_agent": s.user_agent,
                "ip_address": s.ip_address,
                "remember_me": s.remember_me,
                "created_at": s.created_at,
                "expires_at": s.expires_at,
            }
            for s in sessions
        ]
    }


@router.delete("/sessions/{session_id}", response_model=MessageResponse)
def revoke_session(
    session_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    sess = db.scalar(
        select(UserSession).where(UserSession.id == session_id, UserSession.user_id == user.id)
    )
    if not sess:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found.")
    sess.revoked_at = utcnow()
    db.commit()
    return MessageResponse(message="Session revoked.")
