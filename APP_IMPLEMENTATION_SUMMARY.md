# FastAPI Application Implementation Summary

This document summarizes the implementation of the FastAPI application (`agent/app.py`) for the Users Management Agent project.

## Overview

The FastAPI application serves as the main entry point for the Users Management Agent, providing REST API endpoints for conversation management and chat interactions. It integrates MCP clients, Redis storage, and the DIAL AI service.

## Application Structure

### 1. Lifespan Management

**Location**: `@asynccontextmanager async def lifespan(app: FastAPI)`

The lifespan function handles application startup and shutdown, initializing all required components:

#### MCP Client Initialization

**Three MCP Servers Connected**:

1. **UMS MCP** (HttpMCPClient)
   - URL: `http://localhost:8005/mcp`
   - Purpose: User Management System operations
   - Tools: User CRUD operations

2. **Fetch MCP** (HttpMCPClient)
   - URL: `https://remote.mcpservers.org/fetch/mcp`
   - Purpose: Web content fetching
   - Tools: Fetch web pages and content

3. **DuckDuckGo MCP** (StdioMCPClient)
   - Docker Image: `mcp/duckduckgo:latest`
   - Purpose: Web search capabilities
   - Tools: Search the web using DuckDuckGo

#### Tool Collection Process

For each MCP client:
1. Create and connect to the MCP server
2. Retrieve available tools
3. Add tools to the unified `tools` list
4. Map tool names to their respective MCP clients in `tool_name_client_map`

#### DialClient Initialization

- **API Key**: From `DIAL_API_KEY` environment variable
- **Model**: From `DIAL_MODEL` environment variable (defaults to "gpt-4o")
- **Endpoint**: `https://ai-proxy.lab.epam.com`
- **Tools**: All collected tools from MCP servers
- **Tool Mapping**: Maps tool names to MCP clients for execution

#### Redis Client Initialization

- **Host**: `localhost`
- **Port**: `6379`
- **Configuration**: `decode_responses=True` for automatic string decoding
- **Verification**: Pings Redis to ensure connection is alive

#### ConversationManager Creation

- Initialized with DialClient and Redis client
- Stored as global variable for endpoint access

### 2. FastAPI Application Configuration

```python
app = FastAPI(lifespan=lifespan)
```

- Uses lifespan context manager for startup/shutdown
- Configured with CORS middleware for local development

### 3. CORS Middleware

Configured for local development:
- **allow_origins**: `["*"]` - Allows all origins
- **allow_credentials**: `True`
- **allow_methods**: `["*"]` - Allows all HTTP methods
- **allow_headers**: `["*"]` - Allows all headers

**Note**: This configuration is permissive for local development. In production, restrict origins appropriately.

### 4. Request/Response Models

#### ChatRequest
```python
class ChatRequest(BaseModel):
    message: Message
    stream: bool = True
```
- Contains user message and streaming preference

#### ChatResponse
```python
class ChatResponse(BaseModel):
    content: str
    conversation_id: str
```
- Non-streaming chat response format

#### ConversationSummary
```python
class ConversationSummary(BaseModel):
    id: str
    title: str
    created_at: str
    updated_at: str
    message_count: int
```
- Summary information for conversation listing

#### CreateConversationRequest
```python
class CreateConversationRequest(BaseModel):
    title: Optional[str] = None
```
- Request model for creating new conversations

## API Endpoints

### 1. Health Check

**Endpoint**: `GET /health`

**Purpose**: Check application health and initialization status

**Response**:
```json
{
    "status": "healthy",
    "conversation_manager_initialized": true/false
}
```

### 2. Create Conversation

**Endpoint**: `POST /conversations`

**Request Body**: `CreateConversationRequest`
```json
{
    "title": "Optional conversation title"
}
```

**Response**: Full conversation object with:
- `id`: UUID
- `title`: Conversation title
- `messages`: Empty array
- `created_at`: ISO timestamp
- `updated_at`: ISO timestamp

**Error Handling**: Returns 503 if conversation manager not initialized

### 3. List Conversations

**Endpoint**: `GET /conversations`

**Response**: List of `ConversationSummary` objects

**Features**:
- Sorted by last update time (newest first)
- Includes message count
- Returns summary information only

**Error Handling**: Returns 503 if conversation manager not initialized

### 4. Get Conversation

**Endpoint**: `GET /conversations/{conversation_id}`

**Path Parameters**:
- `conversation_id`: UUID string

**Response**: Full conversation object including all messages

**Error Handling**:
- 503: Conversation manager not initialized
- 404: Conversation not found

### 5. Delete Conversation

**Endpoint**: `DELETE /conversations/{conversation_id}`

**Path Parameters**:
- `conversation_id`: UUID string

**Response**:
```json
{
    "message": "Conversation {conversation_id} has been deleted"
}
```

**Error Handling**:
- 503: Conversation manager not initialized
- 404: Conversation not found

### 6. Chat Endpoint

**Endpoint**: `POST /conversations/{conversation_id}/chat`

**Path Parameters**:
- `conversation_id`: UUID string

**Request Body**: `ChatRequest`
```json
{
    "message": {
        "role": "user",
        "content": "User message text"
    },
    "stream": true/false
}
```

**Response Modes**:

1. **Streaming Mode** (`stream: true`):
   - Returns `StreamingResponse` with `text/event-stream` media type
   - Server-Sent Events (SSE) format
   - Yields chunks as they're generated
   - First chunk contains conversation_id

2. **Non-Streaming Mode** (`stream: false`):
   - Returns `ChatResponse` object
   - Complete response after generation
   - Format:
     ```json
     {
         "content": "Assistant response text",
         "conversation_id": "uuid"
     }
     ```

**Error Handling**:
- 503: Conversation manager not initialized
- 404: Conversation not found (ValueError)
- 500: Internal server error (with logging)

## Server Configuration

### Uvicorn Settings

When running directly (`python agent/app.py`):
- **Host**: `0.0.0.0` (listens on all interfaces)
- **Port**: `8011`
- **Log Level**: `debug`

### Environment Variables

Required:
- `DIAL_API_KEY`: API key for DIAL service (required for AI interactions)

Optional:
- `DIAL_MODEL`: Model to use (defaults to "gpt-4o")
  - Options: `gpt-4o` or `claude-3-7-sonnet@20250219`

## Logging Configuration

- **Level**: `DEBUG`
- **Format**: `%(asctime)s - %(name)s - %(levelname)s - %(message)s`
- **Output**: Standard output (stdout)
- **Handlers**: StreamHandler

Logging covers:
- Application startup/shutdown
- MCP client connections
- Redis connection status
- API endpoint requests
- Errors and exceptions

## Error Handling Strategy

### Initialization Errors
- Logged with appropriate level
- Application may start but endpoints return 503 if components not initialized

### Endpoint Errors
- **503 Service Unavailable**: Component not initialized
- **404 Not Found**: Resource doesn't exist
- **500 Internal Server Error**: Unexpected errors (logged with full traceback)

### Error Logging
- All exceptions logged with `exc_info=True` for full stack traces
- Context information included in log messages

## Integration Points

### External Services

1. **DIAL AI Service**
   - Endpoint: `https://ai-proxy.lab.epam.com`
   - Authentication: API key via environment variable
   - Models: GPT-4o or Claude 3.7 Sonnet

2. **Redis**
   - Local instance on port 6379
   - Used for conversation persistence
   - Automatic string decoding enabled

3. **MCP Servers**
   - UMS MCP: Local HTTP server
   - Fetch MCP: Remote HTTP server
   - DuckDuckGo: Docker container via stdio

### Internal Components

1. **ConversationManager**: Handles conversation lifecycle
2. **DialClient**: Manages AI interactions and tool calling
3. **HttpMCPClient**: HTTP-based MCP connections
4. **StdioMCPClient**: Docker-based MCP connections

## Security Considerations

### Current Implementation (Local Development)

- CORS: Permissive (allows all origins)
- Authentication: Not implemented (as per requirements)
- API Key: Stored in environment variable

### Production Recommendations

- Restrict CORS origins to specific domains
- Implement authentication/authorization
- Use secure API key management
- Enable HTTPS
- Add rate limiting
- Implement request validation

## Usage Example

### Starting the Server

```bash
# Set environment variable
export DIAL_API_KEY="your-api-key-here"
export DIAL_MODEL="gpt-4o"  # Optional

# Run the application
python agent/app.py
```

### API Usage

```bash
# Health check
curl http://localhost:8011/health

# Create conversation
curl -X POST http://localhost:8011/conversations \
  -H "Content-Type: application/json" \
  -d '{"title": "My Chat"}'

# List conversations
curl http://localhost:8011/conversations

# Send chat message (streaming)
curl -X POST http://localhost:8011/conversations/{id}/chat \
  -H "Content-Type: application/json" \
  -d '{"message": {"role": "user", "content": "Hello"}, "stream": true}'
```

## Status

✅ **Complete**: All TODO blocks implemented
✅ **Tested**: No linter errors
✅ **Ready**: Application ready to run

## Dependencies

- `fastapi`: Web framework
- `uvicorn`: ASGI server
- `redis.asyncio`: Async Redis client
- `pydantic`: Data validation
- `starlette`: Middleware support
- `agent.clients.*`: MCP and DIAL clients
- `agent.conversation_manager`: Conversation management
- `agent.models.message`: Message models

## Key Features

1. **Async/Await**: Full async support for all operations
2. **Streaming Support**: SSE-based streaming responses
3. **Error Handling**: Comprehensive error handling and logging
4. **Type Safety**: Pydantic models for request/response validation
5. **Modular Design**: Clean separation of concerns
6. **Environment Configuration**: Flexible configuration via environment variables
7. **Health Monitoring**: Health check endpoint for monitoring
