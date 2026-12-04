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

from voice_agent.prompts import SYSTEM_INSTRUCTIONS
from voice_agent.tools import ALL_TOOLS

load_dotenv()
set_tracing_disabled(True)

logger = get_logger(__name__)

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
    tools=ALL_TOOLS,
)

conversation_history: dict[str, list[Any]] = {}


async def handle_message_ready(
    user_message: str,
    context: ConversationSession,
    memory_response: TACMemoryResponse | None,
) -> str | None:
    """Handle incoming Voice or SMS messages with TAC memory and OpenAI Agents SDK."""
    conv_id = context.conversation_id
    history = conversation_history.get(conv_id, [])
    agent_input = history + [{"role": "user", "content": user_message}]

    turn_instructions = MemoryPromptBuilder.compose(
        SYSTEM_INSTRUCTIONS,
        memory_response,
        context,
    )
    turn_agent = base_agent.clone(instructions=turn_instructions)

    try:
        if context.channel == "voice":

            async def stream_tokens() -> AsyncGenerator[str, None]:
                result = Runner.run_streamed(turn_agent, agent_input)
                async for event in result.stream_events():
                    if event.type == "raw_response_event" and hasattr(event.data, "delta"):
                        yield event.data.delta
                conversation_history[conv_id] = result.to_input_list()

            await voice_channel.send_response(conv_id, stream_tokens())
            return None

        result = await Runner.run(turn_agent, agent_input)
        conversation_history[conv_id] = result.to_input_list()
        return str(result.final_output)
    except Exception as exc:
        logger.error("Error processing message", conversation_id=conv_id, error=str(exc))
        fallback = "Sorry, I ran into a technical hiccup. Could you repeat that?"
        if context.channel == "voice":
            await voice_channel.send_response(conv_id, fallback)
            return None
        return fallback


tac.on_message_ready(handle_message_ready)


def main() -> None:
    server = TACFastAPIServer(
        tac=tac,
        voice_channel=voice_channel,
        messaging_channels=[sms_channel],
    )
    server.start()


if __name__ == "__main__":
    main()
