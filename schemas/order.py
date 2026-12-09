from typing import Optional
from pydantic import BaseModel


class UpdateOrderStatusRequest(BaseModel):
    status: str = "ACCEPTED"
    waiter_id: Optional[int] = None


class PayOrderRequest(BaseModel):
    payment_mode: str = "cash"


class PayAllOrdersRequest(BaseModel):
    session_id: Optional[str] = None
    user_id: Optional[int] = None
    payment_mode: str = "cash"
