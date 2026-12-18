from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import create_access_token, verify_password
from app.db.session import get_db_session
from app.schemas.auth import LoginRequest, TokenResponse

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=TokenResponse)
async def login(
    body: LoginRequest,
    session: AsyncSession = Depends(get_db_session),
) -> TokenResponse:
    """Authenticate a user by tenant slug, email, and password."""
    row = (
        await session.execute(
            text("SELECT * FROM auth_lookup_user(:slug, :email)"),
            {"slug": body.tenant_slug, "email": body.email},
        )
    ).first()

    if row is None or not verify_password(body.password, row.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials",
        )

    if row.tenant_status != "active":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Tenant is suspended or inactive",
        )

    if not row.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is inactive",
        )

    token = create_access_token(
        user_id=row.user_id,
        tenant_id=row.tenant_id,
        role=row.role,
    )
    return TokenResponse(
        access_token=token,
        user_id=row.user_id,
        tenant_id=row.tenant_id,
        role=row.role,
    )
