"""Authentication, session and websocket-ticket endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, client_ip, get_current_auth
from app.core.config import settings
from app.core.rate_limit import limiter
from app.core.utils import now_utc
from app.database.session import get_session
from app.models import CustomerAddress
from app.schemas.auth import (
    CustomerOut,
    CustomerProfileOut,
    LoginRequest,
    LoginResponse,
    LogoutResponse,
    MeResponse,
    ProfileAddressOut,
    TokenResponse,
    VerifyOtpRequest,
)
from app.schemas.realtime import WsTicketResponse
from app.services import auth_service

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _set_session_cookies(response: Response, token: str, csrf_token: str) -> None:
    max_age = settings.access_token_ttl_minutes * 60
    response.set_cookie(
        key=settings.session_cookie_name,
        value=token,
        max_age=max_age,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        path="/",
    )
    response.set_cookie(
        key=settings.csrf_cookie_name,
        value=csrf_token,
        max_age=max_age,
        httponly=False,
        samesite="lax",
        secure=settings.cookie_secure,
        path="/",
    )


@router.post("/login", response_model=LoginResponse)
async def login(
    payload: LoginRequest,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> LoginResponse:
    ip = client_ip(request) or "unknown"
    await limiter.check(f"login:{ip}", limit=10, window_seconds=300)
    result = await auth_service.login(
        session,
        email=payload.email,
        password=payload.password,
        user_agent=request.headers.get("user-agent"),
        ip_address=ip,
    )
    return LoginResponse(**result)


@router.post("/verify-otp", response_model=TokenResponse)
async def verify_otp(
    payload: VerifyOtpRequest,
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_session),
) -> TokenResponse:
    ip = client_ip(request) or "unknown"
    await limiter.check(f"verify:{ip}", limit=20, window_seconds=300)
    result = await auth_service.verify_otp(
        session,
        challenge_id=payload.challenge_id,
        code=payload.code,
        user_agent=request.headers.get("user-agent"),
        ip_address=ip,
    )
    _set_session_cookies(response, result["access_token"], result["csrf_token"])
    return TokenResponse(
        access_token=result["access_token"],
        expires_at=result["expires_at"],
        csrf_token=result["csrf_token"],
        customer=CustomerOut.model_validate(result["customer"]),
    )


@router.post("/logout", response_model=LogoutResponse)
async def logout(
    request: Request,
    response: Response,
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_session),
) -> LogoutResponse:
    session_id = await auth_service.logout(
        session,
        session_id=auth.session.id,
        customer_id=auth.customer.id,
        role=auth.customer.role,
        ip_address=client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    session_cookie = request.cookies.get(settings.session_cookie_name)
    bearer = request.headers.get("authorization", "")
    bearer_token = bearer[7:].strip() if bearer.lower().startswith("bearer ") else None
    # A tab may sign out its bearer session after another tab has replaced the
    # shared cookie. Only clear cookies that belong to the session being ended.
    if auth.auth_method == "cookie" or session_cookie == bearer_token:
        response.delete_cookie(settings.session_cookie_name, path="/")
        response.delete_cookie(settings.csrf_cookie_name, path="/")
    return LogoutResponse(message="Signed out", revoked_session_id=session_id)


@router.get("/me", response_model=MeResponse)
async def me(auth: AuthContext = Depends(get_current_auth)) -> MeResponse:
    return MeResponse(
        customer=CustomerOut.model_validate(auth.customer),
        session_expires_at=auth.expires_at,
        auth_method=auth.auth_method,
    )


@router.get("/profile", response_model=CustomerProfileOut)
async def profile(
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_session),
) -> CustomerProfileOut:
    result = await session.execute(
        select(CustomerAddress)
        .where(CustomerAddress.customer_id == auth.customer.id)
        .order_by(CustomerAddress.is_default.desc(), CustomerAddress.created_at)
    )
    customer = auth.customer
    return CustomerProfileOut(
        email=customer.email,
        full_name=customer.full_name,
        phone=customer.phone,
        role=customer.role,
        is_active=customer.is_active,
        created_at=customer.created_at,
        last_login_at=customer.last_login_at,
        addresses=[ProfileAddressOut.model_validate(row) for row in result.scalars()],
    )


@router.post("/realtime/ticket", response_model=WsTicketResponse)
async def realtime_ticket(
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_session),
) -> WsTicketResponse:
    ticket, ttl = await auth_service.issue_ws_ticket(
        session, customer_id=auth.customer.id, session_id=auth.session.id
    )
    base = settings.app_origin.replace("https://", "wss://").replace("http://", "ws://")
    return WsTicketResponse(
        ticket=ticket, expires_in_seconds=ttl, websocket_url=f"{base}/ws/customer"
    )
