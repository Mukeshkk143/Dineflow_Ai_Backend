from enum import Enum


class UserRole(str, Enum):
    CUSTOMER = "customer"
    WAITER = "waiter"
    ADMIN = "admin"


class OrderStatus(str, Enum):
    ORDERED = "ORDERED"
    ACCEPTED = "ACCEPTED"
    PREPARING = "PREPARING"
    READY = "READY"
    SERVED = "SERVED"
    PAID = "PAID"
    CANCELLED = "CANCELLED"


VALID_ORDER_STATUSES = tuple(status.value for status in OrderStatus)

WELCOME_MESSAGES = {
    UserRole.CUSTOMER.value: (
        "Welcome to DineFlow AI! I can help you book a table, browse our menu, "
        "and place orders. What would you like to do?"
    ),
    UserRole.WAITER.value: (
        "DineFlow Waiter Portal active. I can assist with table status, "
        "active kitchen orders, and guest requests."
    ),
    UserRole.ADMIN.value: (
        "DineFlow Admin Console active. You can check restaurant inventory, "
        "review daily bookings, and analytics."
    ),
}

FALLBACK_DISH_IMAGE = (
    "https://thumb.wikimedia.org/wikipedia/commons/thumb/4/41/"
    "Butter_Chicken_%26_Butter_Naan_-_Home_-_Chandigarh_-_India_-_0006.jpg/"
    "960px-Butter_Chicken_%26_Butter_Naan_-_Home_-_Chandigarh_-_India_-_0006.jpg"
)
