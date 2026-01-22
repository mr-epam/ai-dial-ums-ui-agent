import json
import logging
from collections import defaultdict
from typing import Any, AsyncGenerator

from openai import AsyncAzureOpenAI

from agent.clients.stdio_mcp_client import StdioMCPClient
from agent.models.message import Message, Role
from agent.clients.http_mcp_client import HttpMCPClient

logger = logging.getLogger(__name__)


class DialClient:
    """Handles AI model interactions and integrates with MCP client"""

    def __init__(
            self,
            api_key: str,
            endpoint: str,
            model: str,
            tools: list[dict[str, Any]],
            tool_name_client_map: dict[str, HttpMCPClient | StdioMCPClient]
    ):
        # 1. set tools, tool_name_client_map and model
        self.tools = tools
        self.tool_name_client_map = tool_name_client_map
        self.model = model
        # 2. Create AsyncAzureOpenAI as `async_openai` with:
        #   - api_key=api_key
        #   - azure_endpoint=endpoint
        #   - api_version=""
        self.async_openai = AsyncAzureOpenAI(
            api_key=api_key,
            azure_endpoint=endpoint,
            api_version=""
        )

    async def response(self, messages: list[Message]) -> Message:
        """Non-streaming completion with tool calling support"""
        # 1. Create chat completions request (self.async_openai.chat.completions.create) and get it as `response`
        messages_dict = [msg.to_dict() for msg in messages]
        response = await self.async_openai.chat.completions.create(
            model=self.model,
            messages=messages_dict,
            tools=self.tools if self.tools else None
        )
        # 2. Create message `ai_message`
        choice = response.choices[0]
        ai_message = Message(
            role=Role.ASSISTANT,
            content=choice.message.content
        )
        # 3. Check if message contains tool_calls, if yes, then add them as tool_calls
        if choice.message.tool_calls:
            ai_message.tool_calls = [
                {
                    "id": tool_call.id,
                    "type": tool_call.type,
                    "function": {
                        "name": tool_call.function.name,
                        "arguments": tool_call.function.arguments
                    }
                }
                for tool_call in choice.message.tool_calls
            ]
        # 4. If `ai_message` contains tool calls then:
        #       - add `ai_message` to messages
        #       - call `_call_tools(ai_message, messages)`
        #       - make recursive call with messages to process further
        if ai_message.tool_calls:
            messages.append(ai_message)
            await self._call_tools(ai_message, messages)
            return await self.response(messages)
        # 5. return ai_message
        return ai_message

    async def stream_response(self, messages: list[Message]) -> AsyncGenerator[str, None]:
        """
        Streaming completion with tool calling support.
        Yields SSE-formatted chunks.
        """
        # 1. Create chat completions request (self.async_openai.chat.completions.create) and get it as `stream`
        messages_dict = [msg.to_dict() for msg in messages]
        stream = await self.async_openai.chat.completions.create(
            model=self.model,
            messages=messages_dict,
            tools=self.tools if self.tools else None,
            stream=True
        )
        # 2. Create empty sting and assign it to `content_buffer` variable (we will collect content while streaming)
        content_buffer = ""
        # 3. Create empty array with `tool_deltas` variable name
        tool_deltas = []
        # 4. Make async loop through `stream` (async for chunk in stream):
        async for chunk in stream:
            #       - get delta chunk
            delta = chunk.choices[0].delta
            #       - if delta contains content
            if delta.content:
                #           - create dict:{"choices": [{"delta": {"content": delta.content}, "index": 0, "finish_reason": None}]} as `chunk_data`
                chunk_data = {"choices": [{"delta": {"content": delta.content}, "index": 0, "finish_reason": None}]}
                #           - `yield f"data: {json.dumps(chunk_data)}\n\n"`
                yield f"data: {json.dumps(chunk_data)}\n\n"
                #           - concat `content_buffer` with delta content
                content_buffer += delta.content
            #       - if delta has tool calls then extend `tool_deltas` with `delta.tool_calls`
            if delta.tool_calls:
                tool_deltas.extend(delta.tool_calls)
        # 5. If `tool_deltas` are present:
        if tool_deltas:
            #       - collect tool calls with `_collect_tool_calls` method and assign to the `tool_calls` variable
            tool_calls = self._collect_tool_calls(tool_deltas)
            #       - create assistant message with collected content and tool calls
            ai_message = Message(
                role=Role.ASSISTANT,
                content=content_buffer if content_buffer else None,
                tool_calls=tool_calls
            )
            #       - add created assistant message to `messages`
            messages.append(ai_message)
            #       - call `_call_tools(ai_message, messages)` (its async, don't forget about await)
            await self._call_tools(ai_message, messages)
            #       - make recursive call with messages to process further:
            #           `async for chunk in self.stream_response(messages):
            #               yield chunk
            #            return`
            async for chunk in self.stream_response(messages):
                yield chunk
            return
        # 6. Add assistant message with collected content
        if content_buffer:
            messages.append(Message(role=Role.ASSISTANT, content=content_buffer))
        # 7. Create final chunk dict: {"choices": [{"delta": {}, "index": 0, "finish_reason": "stop"}]}
        final_chunk = {"choices": [{"delta": {}, "index": 0, "finish_reason": "stop"}]}
        # 8. yield f"data: {json.dumps(final_chunk)}\n\n"
        yield f"data: {json.dumps(final_chunk)}\n\n"
        # 9. yield "data: [DONE]\n\n"
        yield "data: [DONE]\n\n"

    def _collect_tool_calls(self, tool_deltas):
        """Convert streaming tool call deltas to complete tool calls"""
        # 1. Create `tool_dict` with `defaultdict(lambda: {"id": None, "function": {"arguments": "", "name": None}, "type": None})`
        tool_dict = defaultdict(lambda: {"id": None, "function": {"arguments": "", "name": None}, "type": None})
        # 2. Iterate through tool_deltas and:
        for delta in tool_deltas:
            #       - get delta index
            idx = delta.index
            #       - if delta has id then add it to `tool_dict[idx]["id"]`
            if delta.id:
                tool_dict[idx]["id"] = delta.id
            #       - if delta has name (function.name) the add to `tool_dict[idx]["function"]["name"]`
            if delta.function and delta.function.name:
                tool_dict[idx]["function"]["name"] = delta.function.name
            #       - if delta has arguments (function.arguments) the add to `tool_dict[idx]["function"]["arguments"]`
            if delta.function and delta.function.arguments:
                tool_dict[idx]["function"]["arguments"] += delta.function.arguments
            #       - if delta has type then add it to `tool_dict[idx]["type"]`
            if delta.type:
                tool_dict[idx]["type"] = delta.type
        # 3. Create list from `tool_dict` values and return it
        return list(tool_dict.values())

    async def _call_tools(self, ai_message: Message, messages: list[Message], silent: bool = False):
        """Execute tool calls using MCP client"""
        # Iterate through ai_message tool_calls:
        if not ai_message.tool_calls:
            return
        for tool_call in ai_message.tool_calls:
            # 1. Get tool name from tool call (function.name)
            tool_name = tool_call["function"]["name"]
            # 2. Load tool arguments from tool call (function.arguments) through `json.loads`
            tool_args = json.loads(tool_call["function"]["arguments"])
            # 3. Get MCP client from `tool_name_client_map` via tool name
            mcp_client = self.tool_name_client_map.get(tool_name)
            # 4. If no MCP Client found then create tool message with info in content that such tool is absent, add it to
            #    `messages`, and `continue`
            if mcp_client is None:
                tool_message = Message(
                    role=Role.TOOL,
                    content=f"Tool '{tool_name}' is not available",
                    tool_call_id=tool_call["id"],
                    name=tool_name
                )
                messages.append(tool_message)
                continue
            # 5. Make tool call with MCP client (its async!)
            try:
                tool_result = await mcp_client.call_tool(tool_name, tool_args)
                # Convert result to string if it's not already
                if not isinstance(tool_result, str):
                    tool_result = json.dumps(tool_result)
            except Exception as e:
                tool_result = f"Error calling tool '{tool_name}': {str(e)}"
                logger.error(f"Error calling tool {tool_name}", exc_info=True)
            # 6. Add tool message with content with tool execution result to `messages`
            tool_message = Message(
                role=Role.TOOL,
                content=tool_result,
                tool_call_id=tool_call["id"],
                name=tool_name
            )
            messages.append(tool_message)
