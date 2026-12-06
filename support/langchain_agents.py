from django.conf import settings
from langchain.tools import tool
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain.agents import create_agent
from .langchain_tools import get_order_details,get_refund_history, check_delivery_status, search_knowledge_base, get_customer_risk_profile
from .agents import SUPPORT_SYSTEM_PROMPT, MANAGER_SYSTEM_PROMPT, RISK_SYSTEM_PROMPT
from langgraph.checkpoint.memory import InMemorySaver
from .models import Conversation, AgentLog
from langchain.agents.middleware import wrap_tool_call
from .event_queue import  publish, DONE

llm = ChatGoogleGenerativeAI(
    model = settings.GEMINI_MODEL,
    api_key = settings.GEMINI_API_KEY,
)

SUPPORT_TOOLS = [get_order_details, get_refund_history, check_delivery_status, search_knowledge_base,]

checkpointer = InMemorySaver()


def run_support_agent_langchain(user_message, conversation_id, order_id, user_id):
    conv=Conversation.objects.get(id=conversation_id)

    @tool
    def escalate_to_manager(case_summary: str) -> dict:
        """Escalate the case to manager for refund decision. Always include customer's user_id in the case summary so manager can assess fraud risk accurately."""
        return run_manager_agent_langchain(case_summary, conversation_id)


    config = {"configurable": {"thread_id": str(conversation_id)}}

    contextual_message = f"[Context: This conversation is about Order #{order_id}, user:{user_id}"

    @wrap_tool_call
    def log_tool_calls_middleware(request, handler):
        print("About to call tool")
        tool_name = request.tool_call["name"]
        tool_args = request.tool_call["args"]

        event = {"type": "tool_call", "message": f"calling tool {tool_name} with {tool_args}"}
        publish(conversation_id, event)
        AgentLog.objects.create(conversation=conv, event_type="tool_call",message=f"calling tool {tool_name} with {tool_args}")

        print('tool_name==>', tool_name)
        print('tool_args==>', tool_args)

        result = handler(request)

        #After Tool execution

        print("Tool call Finished")

        event = {"type": "tool_result", "message": f"calling tool {tool_name} with {tool_args}"}
        publish(conversation_id, event)

        AgentLog.objects.create(conversation=conv, event_type="tool_result",message=f"{tool_name} returned {str(result.content)[:200]}")
        return result

    support_agent = create_agent(
        model=llm,
        tools=SUPPORT_TOOLS + [escalate_to_manager],
        system_prompt=SUPPORT_SYSTEM_PROMPT,
        checkpointer=checkpointer,
        middleware=[log_tool_calls_middleware],
    )

    result = support_agent.invoke(
        {"messages": [{"role": "user", "content": contextual_message}]},
        config=config,
    )

    final_reply = result["messages"][-1].text

    event = {"type": "final", "message": final_reply}
    publish(conversation_id, event)

    #save final reply  to AgentLog
    AgentLog.objects.create(conversation=conv, event_type="final", message=f"{final_reply[:200]}")
    publish(conversation_id, DONE)
    return final_reply

def run_manager_agent_langchain(case_summary,conversation_id):
    conv = Conversation.objects.get(id=conversation_id)

    def assess_fraud_risk(user_id: int) -> dict:
        """Consult the risk agent to assess fraud risk for a customer. Use this when refund request looks suspicious or customer has multiple refund requests. Pass the user_id to get a risk verdict."""
        return run_risk_agent_langchain(user_id,conversation_id)


    event = {"type": "manager", "message": f"case received for review: {case_summary[:200]}"}
    publish(conversation_id, event)
    AgentLog.objects.create(conversation=conv, event_type="manager",message=f"case received for review: {case_summary[:200]}")

    # middleware
    @wrap_tool_call
    def log__manager_tool_calls_middleware(request, handler):
        event = {"type": "manager", "message": "calling risk agent for fraud assessment..."}
        publish(conversation_id, event)

        AgentLog.objects.create(conversation=conv, event_type="manager",message="calling risk agent for fraud assessment...")

        result = handler(request) #tool will be executed here
        #After executing the tool
        return result

    manager_agent = create_agent(
        model=llm,
        system_prompt=MANAGER_SYSTEM_PROMPT,
        tools=[assess_fraud_risk],
        middleware=[log__manager_tool_calls_middleware],
    )
    result = manager_agent.invoke({
        "messages": [{"role": "user", "content": case_summary}],
    })

    decision = result["messages"][-1].text
    event = {"type": "manager", "message": f"Decision: {decision[:200]}"}
    publish(conversation_id, event)

    AgentLog.objects.create(conversation=conv, event_type="manager", message=f"Decision: {decision[:200]}")

    return decision

def run_risk_agent_langchain(user_id, conversation_id):
    conv = Conversation.objects.get(id=conversation_id)

    event = {"type": "risk", "message": f"starting fraud assessment for user {user_id}"}
    publish(conversation_id, event)

    #Log assessment started
    AgentLog.objects.create(conversation=conv, event_type="risk",message=f"starting fraud assessment for user {user_id}")

    @wrap_tool_call
    def log_risk_tool_calls_middleware(request, handler):
        tool_name = request.tool_call["name"]

        event = {"type": "risk", "message": f"Calling {tool_name} to get customer risk profile"}
        publish(conversation_id, event)
        AgentLog.objects.create(conversation=conv, event_type="risk",message=f"Calling {tool_name} to get customer risk profile")
        result = handler(request)
        return result

    risk_agent = create_agent(
        model=llm,
        system_prompt=RISK_SYSTEM_PROMPT,
        tools=[get_customer_risk_profile],
        middleware=[log_risk_tool_calls_middleware],
    )
    result = risk_agent.invoke({
        "messages": [{"role": "user", "content": f"Please assess the fraud risk for user ID {user_id}.use your tool to get their profile and return a verdict."}],
    })
    verdict = result["messages"][-1].text

    event = {"type": "risk", "message": f"Verdict: {verdict[:200]}"}
    publish(conversation_id, event)

    AgentLog.objects.create(conversation=conv, event_type="risk", message=f"Verdict: {verdict[:200]}")

    print('verdict==>',verdict)
    return verdict