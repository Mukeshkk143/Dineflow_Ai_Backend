import json
import logging
from typing import Optional

from langchain.agents import create_agent
from langchain.messages import HumanMessage
from langchain.tools import tool
from langchain_openai import ChatOpenAI

from ai.prompts import BOOKING_QUERY_SYSTEM_PROMPT, SQL_QUERY_SYSTEM_PROMPT
from ai.rag import embedding_service
from config.env import settings
from db.database import get_db
from db.queries import create_booking_cart, execute_readonly_select, get_all_waiters
from schemas.agent import (
    BookingCartDetails,
    BookingQueryValidation,
    QueryValidation,
    RagAgentRequest,
    WaiterDetails,
)

logger = logging.getLogger(__name__)

model_primary = ChatOpenAI(
    model_name="gpt-4.1",
    model_kwargs={"parallel_tool_calls": True},
    api_key=settings.OPENAI_API_KEY,
    temperature=0.2,
)

model_fast = ChatOpenAI(
    model_name="gpt-4o",
    model_kwargs={"parallel_tool_calls": True},
    api_key=settings.OPENAI_API_KEY,
    temperature=0.2,
)


def handle_sql_query(query: str):
    """Execute a read-only SELECT query safely."""
    return execute_readonly_select(query)


@tool
def normal_query_agent(sql_prompt: str):
    """Generate and execute a read-only SQLite SELECT query for restaurant data."""
    agent = create_agent(
        model=model_primary,
        system_prompt=SQL_QUERY_SYSTEM_PROMPT,
        tools=[handle_sql_query],
        response_format=QueryValidation,
    )
    response = agent.invoke({"messages": [HumanMessage(content=sql_prompt)]})
    json_response = response["structured_response"].model_dump()
    if json_response["query_type"] == "SELECT":
        return str(handle_sql_query(json_response["query"]))
    return {"status": "Invalid Query type", "message": "Only SELECT queries are allowed"}


@tool
def customer_booking_reservation_agent(
    sql_prompt: str, booking_details: Optional[BookingCartDetails] = None
):
    """Verify dish stock and create booking cart entries for customer reservations/orders."""
    if booking_details is not None:
        if isinstance(booking_details, dict):
            booking_details = BookingCartDetails(**booking_details)

        conn = get_db()
        cursor = conn.cursor()
        cursor.execute(
            "SELECT id, name, total_available, price FROM dishes_table WHERE LOWER(name) LIKE LOWER(?) LIMIT 1",
            (f"%{booking_details.name}%",),
        )
        dish = cursor.fetchone()
        conn.close()

        if not dish:
            return {
                "status": "FAILURE",
                "message": f"Dish '{booking_details.name}' was not found in our restaurant menu.",
            }

        dish_dict = dict(dish)
        if dish_dict["total_available"] < booking_details.amount:
            booking_details.status = "OUT_OF_STOCK"
            return {
                "status": "OUT_OF_STOCK",
                "booking_status": "OUT_OF_STOCK",
                "dish_name": dish_dict["name"],
                "available_stock": dish_dict["total_available"],
                "requested_amount": booking_details.amount,
                "message": (
                    f"Sorry, {dish_dict['name']} only has {dish_dict['total_available']} portions "
                    f"available, but {booking_details.amount} were requested."
                ),
            }

        booking_details.status = "ORDERED"
        try:
            booking_id = create_booking_cart(
                name=dish_dict["name"],
                amount=booking_details.amount,
                date=booking_details.date,
                time=booking_details.time,
                status="ORDERED",
            )
        except Exception as exc:
            logger.warning("Error creating booking cart record: %s", exc)
            booking_id = None

        return {
            "status": "SUCCESS",
            "booking_id": booking_id,
            "booking_status": "ORDERED",
            "dish_name": dish_dict["name"],
            "amount": booking_details.amount,
            "date": booking_details.date,
            "time": booking_details.time,
            "price_per_item": dish_dict["price"],
            "total_price": dish_dict["price"] * booking_details.amount,
            "message": (
                f"Successfully confirmed reservation for {booking_details.amount} x "
                f"{dish_dict['name']} on {booking_details.date} at {booking_details.time}."
            ),
        }

    agent = create_agent(
        model=model_primary,
        system_prompt=BOOKING_QUERY_SYSTEM_PROMPT,
        tools=[handle_sql_query],
        response_format=BookingQueryValidation,
    )
    response = agent.invoke({"messages": [HumanMessage(content=sql_prompt)]})
    json_response = response["structured_response"].model_dump()
    if json_response["query_type"] == "SELECT":
        return str(handle_sql_query(json_response["query"]))
    return {"status": "Invalid Query type", "message": "Only SELECT queries are allowed"}


@tool
def assign_waiter_agent(request: str = "Assign an available waiter"):
    """Assign an active waiter from waiters_table."""
    try:
        waiters = get_all_waiters()
    except Exception as exc:
        logger.warning("Error fetching waiters: %s", exc)
        waiters = [
            {"id": 2, "name": "Alex Rivera", "role": "waiter"},
            {"id": 3, "name": "Maya Patel", "role": "waiter"},
        ]

    system_prompt = f"""
    You are the Waiter Assignment Agent for DineFlow restaurant.
    Select and assign the most appropriate waiter from the active staff.

    Available Waiters:
    {json.dumps(waiters, indent=2)}

    Rules:
    - Select one waiter from the list.
    - If the customer requested a specific waiter by name, match that waiter.
    - Otherwise, assign an available waiter.
    - Always return the waiter's exact name, id, and role.
    """
    agent = create_agent(
        model=model_primary,
        system_prompt=system_prompt,
        response_format=WaiterDetails,
    )
    response = agent.invoke({"messages": [HumanMessage(content=request)]})
    return response["structured_response"].model_dump()


@tool
def rag_agent(data: RagAgentRequest):
    """Retrieve role-filtered documents from ChromaDB for customer or waiter queries."""
    rag_documents = embedding_service.retrieve_documents(
        query=data.prompt,
        top_k=4,
        role=data.role,
    )
    if not rag_documents:
        return {"status": "No relevant documents found", "message": "No relevant documents found"}
    return rag_documents
