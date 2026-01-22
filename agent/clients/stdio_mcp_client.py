import logging
from typing import Optional, Any

from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client
from mcp.types import CallToolResult, TextContent

logger = logging.getLogger(__name__)


class StdioMCPClient:
    """Handles MCP server connection and tool execution via stdio"""

    def __init__(self, docker_image: str) -> None:
        self.docker_image = docker_image
        self.session: Optional[ClientSession] = None
        self._stdio_context = None
        self._session_context = None
        logger.debug("StdioMCPClient instance created", extra={"docker_image": docker_image})

    @classmethod
    async def create(cls, docker_image: str) -> 'StdioMCPClient':
        """Async factory method to create and connect MCPClient"""
        # 1. Create instance `cls(docker_image)`
        instance = cls(docker_image)
        # 2. Connect to MCP Server (method `connect`)
        await instance.connect()
        # 3. Return created instance
        return instance

    async def connect(self):
        """Connect to MCP server via Docker"""
        # 1. Create StdioServerParameters obj with:
        #       - command="docker"
        #       - args=["run", "--rm", "-i", self.docker_image]
        server_params = StdioServerParameters(
            command="docker",
            args=["run", "--rm", "-i", self.docker_image]
        )
        # 2. Set `self._stdio_context` as `stdio_client(server_params)`
        self._stdio_context = stdio_client(server_params)
        # 3. Create `read_stream, write_stream, _` variables from result if execution of `await self._stdio_context.__aenter__()`
        read_stream, write_stream, _ = await self._stdio_context.__aenter__()
        # 4. Set `self._session_context` as `ClientSession(read_stream, write_stream)`
        self._session_context = ClientSession(read_stream, write_stream)
        # 5. Set `self.session: ClientSession` as `await self._session_context.__aenter__()`
        self.session = await self._session_context.__aenter__()
        # 6. Call session initialization (initialize method) and assign results to `init_result` variable (initialize is async)
        init_result = await self.session.initialize()
        # 7. Log the `init_result` to see in logs MCP server capabilities
        logger.info("MCP server initialized", extra={"init_result": init_result})

    async def get_tools(self) -> list[dict[str, Any]]:
        """Get available tools from MCP server"""
        # 1. Check if session is present, if not then raise an error with message that MCP client is not connected to MCP server
        if self.session is None:
            raise RuntimeError("MCP client is not connected to MCP server")
        # 2. Through the session get list tools (it is async method, await it)
        tools_response = await self.session.list_tools()
        # 3. Retrieved tools are returned according MCP (Anthropic) spec. You need to covert it to the DIAL (OpenAI compatible)
        #    tool format https://dialx.ai/dial_api#operation/sendChatCompletionRequest (see tools param)
        dial_tools = []
        for mcp_tool in tools_response.tools:
            dial_tool = {
                "type": "function",
                "function": {
                    "name": mcp_tool.name,
                    "description": mcp_tool.description or "",
                    "parameters": mcp_tool.inputSchema if mcp_tool.inputSchema else {}
                }
            }
            dial_tools.append(dial_tool)
        # 4. Log retrieved tools
        logger.info("Retrieved tools from MCP server", extra={"tool_count": len(dial_tools), "tools": [tool["function"]["name"] for tool in dial_tools]})
        # 5. Return tools dicts list
        return dial_tools

    async def call_tool(self, tool_name: str, tool_args: dict[str, Any]) -> Any:
        """Call a specific tool on the MCP server"""
        # 1. Check if session is present, if not then raise an error with message that MCP client is not connected to MCP server
        if self.session is None:
            raise RuntimeError("MCP client is not connected to MCP server")
        # 2. Log the call to MCP Server (tool name, tool args, url)
        logger.info("Calling tool on MCP server", extra={"tool_name": tool_name, "tool_args": tool_args, "docker_image": self.docker_image})
        # 3. Make tool call through session (it is async, don't forget to await)
        result: CallToolResult = await self.session.call_tool(tool_name, arguments=tool_args)
        # 4. Get tool execution content
        content = result.content
        # 5. Get first element from content (it is array with `ContentBlock`)
        if content and len(content) > 0:
            first_element = content[0]
            # 6. Check if element is instance of TextContent, if yes then return its text, otherwise return retrieved content
            if isinstance(first_element, TextContent):
                return first_element.text
            else:
                return content
        return content
