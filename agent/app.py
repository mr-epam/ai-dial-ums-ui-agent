import logging
import os
import sys
from contextlib import asynccontextmanager
from typing import Optional

import redis.asyncio as redis
from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from starlette.middleware.cors import CORSMiddleware

from agent.clients.dial_client import DialClient
from agent.clients.http_mcp_client import HttpMCPClient
from agent.clients.stdio_mcp_client import StdioMCPClient
from agent.conversation_manager import ConversationManager
from agent.models.message import Message

# Configure logging
logging.basicConfig(
    level=logging.DEBUG,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(sys.stdout)
    ]
)

logger = logging.getLogger(__name__)

conversation_manager: Optional[ConversationManager] = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize MCP clients, Redis, and ConversationManager on startup"""
    global conversation_manager

    logger.info("Application startup initiated")

    # 1. Create empty list with dicts with name `tools`
    tools = []
    # 2. Create empty dict with name `tool_name_client_map` that applies as key `str` and sa value `HttpMCPClient | StdioMCPClient`
    tool_name_client_map: dict[str, HttpMCPClient | StdioMCPClient] = {}
    # 3. Create HttpMCPClient for UMS MCP, url is "http://localhost:8005/mcp" (HttpMCPClient has static method create,
    #    don't forget that it is async and you need to await)
    ums_mcp_client = await HttpMCPClient.create("http://localhost:8005/mcp")
    # 4. Get tools for UMS MCP, iterate through them and add it to `tools` and and to the `tool_name_client_map`, key
    #    is tool name, value the UMS MCP Client
    ums_tools = await ums_mcp_client.get_tools()
    for tool in ums_tools:
        tools.append(tool)
        tool_name = tool["function"]["name"]
        tool_name_client_map[tool_name] = ums_mcp_client
    # 5. Do the same as in 3 and 4 steps for Fetch MCP, url is "https://remote.mcpservers.org/fetch/mcp"
    fetch_mcp_client = await HttpMCPClient.create("https://remote.mcpservers.org/fetch/mcp")
    fetch_tools = await fetch_mcp_client.get_tools()
    for tool in fetch_tools:
        tools.append(tool)
        tool_name = tool["function"]["name"]
        tool_name_client_map[tool_name] = fetch_mcp_client
    # 6. Create StdioMCPClient for DuckDuckGo, docker image name is "mcp/duckduckgo:latest", and do the same as in 4th step
    duckduckgo_mcp_client = await StdioMCPClient.create("mcp/duckduckgo:latest")
    duckduckgo_tools = await duckduckgo_mcp_client.get_tools()
    for tool in duckduckgo_tools:
        tools.append(tool)
        tool_name = tool["function"]["name"]
        tool_name_client_map[tool_name] = duckduckgo_mcp_client
    # 7. Initialize DialClient with. Models: gpt-4o or claude-3-7-sonnet@20250219, endpoint is https://ai-proxy.lab.epam.com
    api_key = os.getenv("DIAL_API_KEY", "")
    if not api_key:
        logger.warning("DIAL_API_KEY environment variable not set")
    model = os.getenv("DIAL_MODEL", "gpt-4o")
    dial_client = DialClient(
        api_key=api_key,
        endpoint="https://ai-proxy.lab.epam.com",
        model=model,
        tools=tools,
        tool_name_client_map=tool_name_client_map
    )
    # 8. Create Redis client (redis.Redis). Host is localhost, port is 6379, and decode response
    redis_client = redis.Redis(host="localhost", port=6379, decode_responses=True)
    # 9. ping to redis to check if `its alive (ping method in redis client)
    await redis_client.ping()
    logger.info("Redis connection established")
    # 10. Create ConversationManager with DIAL clien and Redis client and assign to `conversation_manager` (global variable)
    conversation_manager = ConversationManager(dial_client, redis_client)
    logger.info("Application startup completed")
    yield


app = FastAPI(
    lifespan=lifespan
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"]
)


# Request/Response Models
class ChatRequest(BaseModel):
    message: Message
    stream: bool = True


class ChatResponse(BaseModel):
    content: str
    conversation_id: str


class ConversationSummary(BaseModel):
    id: str
    title: str
    created_at: str
    updated_at: str
    message_count: int


class CreateConversationRequest(BaseModel):
    title: Optional[str] = None


# Endpoints
@app.get("/health")
async def health():
    """Health check endpoint"""
    logger.debug("Health check requested")
    return {
        "status": "healthy",
        "conversation_manager_initialized": conversation_manager is not None
    }


@app.post("/conversations")
async def create_conversation(request: CreateConversationRequest):
    """Create a new conversation"""
    if conversation_manager is None:
        raise HTTPException(status_code=503, detail="Conversation manager not initialized")
    title = request.title or "New Conversation"
    conversation = await conversation_manager.create_conversation(title)
    return conversation


@app.get("/conversations", response_model=list[ConversationSummary])
async def list_conversations():
    """Get all conversations"""
    if conversation_manager is None:
        raise HTTPException(status_code=503, detail="Conversation manager not initialized")
    conversations = await conversation_manager.list_conversations()
    return conversations


@app.get("/conversations/{conversation_id}")
async def get_conversation(conversation_id: str):
    """Get a specific conversation"""
    if conversation_manager is None:
        raise HTTPException(status_code=503, detail="Conversation manager not initialized")
    conversation = await conversation_manager.get_conversation(conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail=f"Conversation {conversation_id} not found")
    return conversation


@app.delete("/conversations/{conversation_id}")
async def delete_conversation(conversation_id: str):
    """Delete a conversation"""
    if conversation_manager is None:
        raise HTTPException(status_code=503, detail="Conversation manager not initialized")
    deleted = await conversation_manager.delete_conversation(conversation_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Conversation {conversation_id} not found")
    return {"message": f"Conversation {conversation_id} has been deleted"}


@app.post("/conversations/{conversation_id}/chat")
async def chat(conversation_id: str, request: ChatRequest):
    """Chat endpoint that processes messages and returns assistant response"""
    if conversation_manager is None:
        raise HTTPException(status_code=503, detail="Conversation manager not initialized")
    try:
        result = await conversation_manager.chat(
            user_message=request.message,
            conversation_id=conversation_id,
            stream=request.stream
        )
        if request.stream:
            return StreamingResponse(result, media_type="text/event-stream")
        else:
            return ChatResponse(**result)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.error(f"Error in chat endpoint: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


if __name__ == "__main__":
    import uvicorn
    logger.info("Starting UMS Agent server")
    uvicorn.run(
        app,
        host="0.0.0.0",
        port=8011,
        log_level="debug"
    )