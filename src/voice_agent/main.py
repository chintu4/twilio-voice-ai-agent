"""Main FastAPI + Twilio Agent Connect server with ConversationRelay streaming."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from typing import Any

from agents import Agent, Runner, set_tracing_disabled
from dotenv import load_dotenv
from tac import TAC, TACConfig
from tac.adapters.prompt_builder import MemoryPromptBuilder
from tac.channels.sms import SMSChannel
from tac.channels.voice import ConversationRelayProviderConfig, VoiceChannel
from tac.core.logging import get_logger
from tac.models.session import ConversationSession
from tac.models.tac import TACMemoryResponse
from tac.server import TACFastAPIServer
from tac.tools.handoff import create_studio_handoff_tool

from voice_agent.prompts import SYSTEM_INSTRUCTIONS
from voice_agent.tools import DISPATCH_TOOLS

logger = get_logger(__name__)

HANDOFF_ATTRIBUTES = {
    "department": "dispatch",
    "priority": "normal",
}


def extract_text_delta(event: Any) -> str | None:
    """Return spoken text delta only, filtering out tool-call argument JSON deltas."""
    if getattr(event, "type", None) != "raw_response_event":
        return None
    data = getattr(event, "data", None)
    if getattr(data, "type", None) != "response.output_text.delta":
        return None
    delta = getattr(data, "delta", None)
    return delta if isinstance(delta, str) and delta else None


def build_turn_instructions(
    context: ConversationSession,
    memory_response: TACMemoryResponse | None,
) -> str:
    """Compose system prompt with TAC memory and caller phone number context."""
    base = SYSTEM_INSTRUCTIONS
    caller_address = context.author_info.address if context.author_info else None
    if caller_address:
        base = (
            f"{base}\nCaller phone number on file for this session: {caller_address}. "
            "Use this phone number automatically for booking or lookup tools unless the caller gives a different one."
        )
    return MemoryPromptBuilder.compose(base, memory_response, context)


def create_server() -> TACFastAPIServer:
    """Initialize TAC, channels, agent, and lifecycle hooks from environment."""
    load_dotenv()
    set_tracing_disabled(True)

    tac = TAC(config=TACConfig.from_env())
    voice_channel = VoiceChannel(
        tac,
        config=ConversationRelayProviderConfig(memory_mode="once"),
    )
    sms_channel = SMSChannel(tac)

    base_agent = Agent(
        name="Maya Voice Dispatch Agent",
        model="gpt-4o-mini",
        instructions=SYSTEM_INSTRUCTIONS,
        tools=DISPATCH_TOOLS,
    )

    conversation_history: dict[str, list[Any]] = {}

    async def handle_message_ready(
        user_message: str,
        context: ConversationSession,
        memory_response: TACMemoryResponse | None,
    ) -> str | None:
        conv_id = context.conversation_id
        history = conversation_history.get(conv_id, [])
        agent_input = history + [{"role": "user", "content": user_message}]

        turn_tools = list(DISPATCH_TOOLS)
        if tac.config.studio_handoff_flow_sid:
            handoff_tool = create_studio_handoff_tool(
                tac,
                context,
                attributes=HANDOFF_ATTRIBUTES,
            )
            turn_tools.append(handoff_tool.to_openai_agents_sdk_tool())

        turn_instructions = build_turn_instructions(context, memory_response)
        turn_agent = base_agent.clone(instructions=turn_instructions, tools=turn_tools)
        is_voice = context.channel.lower() == "voice"

        try:
            if is_voice:

                async def stream_tokens() -> AsyncGenerator[str, None]:
                    result = Runner.run_streamed(turn_agent, agent_input)
                    async for event in result.stream_events():
                        delta = extract_text_delta(event)
                        if delta:
                            yield delta
                    conversation_history[conv_id] = result.to_input_list()

                await voice_channel.send_response(conv_id, stream_tokens())
                return None

            result = await Runner.run(turn_agent, agent_input)
            conversation_history[conv_id] = result.to_input_list()
            return str(result.final_output)
        except Exception as exc:
            logger.error("Error processing message", conversation_id=conv_id, error=str(exc))
            fallback = "Sorry, I ran into a technical hiccup. Could you repeat that?"
            if is_voice:
                await voice_channel.send_response(conv_id, fallback)
                return None
            return fallback

    async def handle_interrupt(context: ConversationSession, *args: Any, **kwargs: Any) -> None:
        logger.info("Caller interrupted assistant", conversation_id=context.conversation_id)

    async def handle_conversation_ended(context: ConversationSession) -> None:
        conversation_history.pop(context.conversation_id, None)
        logger.info("Cleared conversation history", conversation_id=context.conversation_id)

    tac.on_message_ready(handle_message_ready)
    if hasattr(tac, "on_interrupt"):
        tac.on_interrupt(handle_interrupt)
    if hasattr(tac, "on_conversation_ended"):
        tac.on_conversation_ended(handle_conversation_ended)

    return TACFastAPIServer(
        tac=tac,
        voice_channel=voice_channel,
        messaging_channels=[sms_channel],
    )


def main() -> None:
    server = create_server()
    server.start()


if __name__ == "__main__":
    main()
