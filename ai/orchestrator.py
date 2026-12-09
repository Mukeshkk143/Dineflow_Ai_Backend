import datetime
import json
import logging

from langchain.agents import create_agent
from langchain.messages import AIMessage, HumanMessage
from langgraph.graph import END, START, StateGraph

from ai.prompts import (
    CUSTOMER_FLOW_SYSTEM_PROMPT,
    GUARDRAIL_SYSTEM_PROMPT,
    WAITER_FLOW_SYSTEM_PROMPT,
)
from ai.tools import (
    assign_waiter_agent,
    customer_booking_reservation_agent,
    model_fast,
    model_primary,
    normal_query_agent,
    rag_agent,
)
from schemas.agent import (
    ChatRequest,
    CustomerAgentSchema,
    FinalResponse,
    MainAgentRequest,
    MainAgentSchema,
    PromptGuardrailResponse,
)
from services.chat_service import get_session_messages
from utils.constants import UserRole

logger = logging.getLogger(__name__)


class Orchestrator:
    """Main LangGraph Orchestrator routing requests through guardrail -> role flow."""

    def prompt_guardrail_agent(self, data: MainAgentSchema):
        user_prompt = f'role: {data.role}\nuser_id: "{data.user_id}"\nuser_prompt: "{data.prompt}"'
        agent = create_agent(
            model=model_fast,
            system_prompt=GUARDRAIL_SYSTEM_PROMPT,
            response_format=PromptGuardrailResponse,
        )
        response = agent.invoke({"messages": [HumanMessage(content=user_prompt)]})
        validated = json.loads(response["structured_response"].model_dump_json())

        updates = {"prompt_validated_data": validated}
        if validated.get("updated_prompt"):
            updates["prompt"] = validated["updated_prompt"]
        if not validated.get("is_valid", True):
            updates["final_response"] = (
                validated.get("response")
                or validated.get("reason")
                or "Sorry, I cannot process this request."
            )
        return updates

    def waiter_flow(self, data: MainAgentSchema):
        agent = create_agent(
            model=model_primary,
            system_prompt=WAITER_FLOW_SYSTEM_PROMPT,
            response_format=FinalResponse,
            tools=[normal_query_agent, rag_agent],
        )
        waiter_response = agent.invoke(
            {"messages": [*data.message_history, HumanMessage(content=data.prompt)]}
        )
        json_response = waiter_response["structured_response"].model_dump()
        return {"final_response": json_response.get("message", "Request processed successfully.")}

    def customer_flow(self, data: MainAgentSchema):
        agent = create_agent(
            model=model_primary,
            system_prompt=CUSTOMER_FLOW_SYSTEM_PROMPT,
            response_format=CustomerAgentSchema,
            tools=[
                normal_query_agent,
                rag_agent,
                customer_booking_reservation_agent,
                assign_waiter_agent,
            ],
        )
        customer_response = agent.invoke(
            {"messages": [*data.message_history, HumanMessage(content=data.prompt)]}
        )
        return customer_response["structured_response"].model_dump()

    def role_router(self, state: MainAgentSchema):
        if state.prompt_validated_data and not state.prompt_validated_data.is_valid:
            return END

        role = (state.role or "").lower()
        if role == UserRole.WAITER.value:
            return "waiter_flow"
        if role == UserRole.CUSTOMER.value:
            return "customer_flow"
        if role == UserRole.ADMIN.value:
            return "waiter_flow"
        raise ValueError(f"Invalid role: {state.role}")

    def orchestrator_agent(self, data: MainAgentRequest):
        builder = StateGraph(MainAgentSchema)
        builder.add_node("prompt_guardrail_agent", self.prompt_guardrail_agent)
        builder.add_node("waiter_flow", self.waiter_flow)
        builder.add_node("customer_flow", self.customer_flow)

        builder.add_edge(START, "prompt_guardrail_agent")
        builder.add_conditional_edges(
            "prompt_guardrail_agent",
            self.role_router,
            {
                "waiter_flow": "waiter_flow",
                "customer_flow": "customer_flow",
                END: END,
            },
        )
        builder.add_edge("waiter_flow", END)
        builder.add_edge("customer_flow", END)

        workflow = builder.compile()
        return workflow.invoke(data.model_dump())

    def invoke_orchestrator(self, data: ChatRequest):
        session_history = get_session_messages(data.session_id)
        history_messages = []
        for msg in session_history:
            if msg.get("sender") == "user":
                history_messages.append(HumanMessage(content=msg["text"]))
            elif msg.get("sender") == "bot":
                history_messages.append(AIMessage(content=msg["text"]))

        request = MainAgentRequest(
            message_history=history_messages,
            user_id=data.user_id,
            session_id=data.session_id,
            role=data.role,
            prompt=data.prompt,
            date_time=datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        )
        return self.orchestrator_agent(request)
