"""AFT-01 reference engine for offline parity tests only."""

from collections.abc import Awaitable, Callable

from agent_runtime.context.snapshot import Outcome
from agent_runtime.orchestration.runtime import GUIDE, Run
from agent_runtime.tools.registry import Tool
from langchain.agents import create_agent
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.tools import StructuredTool
from langsmith import tracing_context


class OfflineChat(BaseChatModel):
    """LangChain boundary for an injected, asynchronous synthetic decision function."""

    decide: Callable[..., Awaitable[AIMessage]]

    @property
    def _llm_type(self):
        return "aft01-synthetic-v1"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, *args, **kwargs):
        raise NotImplementedError("async only")

    async def _agenerate(self, messages, **kwargs):
        message = await self.decide(messages)
        return ChatResult(generations=[ChatGeneration(message=message)])


async def reference(run: Run) -> Outcome:
    def bind(tool: Tool) -> StructuredTool:
        async def dispatch(**kwargs):
            return await run.dispatch(run.ids[tool.name], tool.name, kwargs)

        return StructuredTool.from_function(
            coroutine=dispatch,
            name=tool.name,
            description=tool.contract.description,
            args_schema=tool.contract.inputs,
        )

    async def decide(messages):
        returned = {
            m.tool_call_id: (m.name, m.content) for m in messages if isinstance(m, ToolMessage)
        }
        action = await run.decide(returned)
        if isinstance(action, str):
            return AIMessage(content=action)
        return AIMessage(content="", tool_calls=action)

    with tracing_context(enabled=False):
        agent = create_agent(
            OfflineChat(decide=decide),
            [bind(t) for t in run.tools],
            system_prompt=GUIDE,
        )
        result = await agent.ainvoke(
            {"messages": [{"role": "user", "content": run.question}]},
            config={"recursion_limit": 4 * run.budget.limits.turns + 8},
        )
        return run.render(result["messages"][-1].content)
