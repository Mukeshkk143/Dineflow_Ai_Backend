from fastapi import HTTPException
from db.queries import get_all_waiter_users, get_user_by_username_and_role
from utils.security import create_access_token, verify_password


def authenticate_user(username: str, password: str, role: str):
    """Verify user credentials and role against SQLite database using bcrypt."""
    user_row = get_user_by_username_and_role(username, role)
    if user_row and verify_password(password, user_row["password"]):
        return {
            "id": user_row["id"],
            "username": user_row["username"],
            "role": user_row["role"],
            "name": user_row["name"],
        }
    return None


def login_user(username: str, password: str, role: str) -> dict:
    user = authenticate_user(username, password, role)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid username, password, or role")

    token = create_access_token(user)
    return {
        "success": True,
        "message": "Login successful",
        "token": token,
        "user": user,
    }


def list_waiters():
    """Return all predefined waiters from SQLite database."""
    return get_all_waiter_users()
