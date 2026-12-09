from fastapi import APIRouter, Depends
from schemas.auth import LoginRequest
from services import auth_service
from utils.security import verify_token

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/login")
def login(payload: LoginRequest):
    return auth_service.login_user(payload.username, payload.password, payload.role)


@router.get("/me")
def me(current_user: dict = Depends(verify_token)):
    return current_user


@router.get("/waiters")
def list_waiters():
    return auth_service.list_waiters()
