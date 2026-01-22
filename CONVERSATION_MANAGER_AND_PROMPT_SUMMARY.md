# ConversationManager and System Prompt Implementation Summary

This document summarizes the implementation of the ConversationManager and System Prompt for the Users Management Agent project.

## ConversationManager

**Location**: `agent/conversation_manager.py`

### Overview

The `ConversationManager` class manages the complete lifecycle of conversations, including AI interactions and persistence in Redis. It handles both streaming and non-streaming chat responses while automatically saving conversation state.

### Implementation Details

#### 1. `create_conversation` Method
- **Purpose**: Create a new conversation with unique ID
- **Implementation**:
  - Generates UUID for conversation ID
  - Creates conversation dict with metadata (id, title, messages, timestamps)
  - Stores conversation in Redis with key `conversation:{id}`
  - Adds conversation to sorted set for ordered retrieval
  - Logs creation and returns conversation dict

#### 2. `list_conversations` Method
- **Purpose**: Retrieve all conversations sorted by last update time
- **Implementation**:
  - Gets conversation IDs from Redis sorted set (reverse order)
  - Fetches each conversation from Redis
  - Extracts summary information (id, title, timestamps, message count)
  - Returns list of conversation summaries

#### 3. `get_conversation` Method
- **Purpose**: Retrieve a specific conversation by ID
- **Implementation**:
  - Fetches conversation data from Redis
  - Parses JSON data
  - Returns conversation dict or None if not found

#### 4. `delete_conversation` Method
- **Purpose**: Delete a conversation from Redis
- **Implementation**:
  - Deletes conversation from Redis hash
  - Removes conversation from sorted set
  - Returns boolean indicating success

#### 5. `chat` Method
- **Purpose**: Main entry point for chat interactions
- **Implementation**:
  - Validates conversation exists
  - Loads existing messages from conversation
  - Adds system prompt for new conversations
  - Appends user message
  - Routes to streaming or non-streaming handler
  - Returns appropriate response type

#### 6. `_stream_chat` Method
- **Purpose**: Handle streaming chat responses
- **Implementation**:
  - Yields conversation ID as first SSE chunk
  - Streams response chunks from DialClient
  - Automatically saves conversation after streaming completes
  - Returns AsyncGenerator[str, None]

#### 7. `_non_stream_chat` Method
- **Purpose**: Handle non-streaming chat responses
- **Implementation**:
  - Calls DialClient response method
  - Saves conversation state
  - Returns dict with content and conversation_id

#### 8. `_save_conversation_messages` Method
- **Purpose**: Save or update conversation messages
- **Implementation**:
  - Retrieves conversation from Redis
  - Converts Message objects to dicts using `model_dump()`
  - Updates messages array and timestamp
  - Calls `_save_conversation` to persist

#### 9. `_save_conversation` Method
- **Purpose**: Internal method to persist conversation
- **Implementation**:
  - Serializes conversation to JSON
  - Stores in Redis hash
  - Updates sorted set with current timestamp

### Key Features

#### Redis Storage Structure
- **Conversation Hash**: `conversation:{id}` → JSON serialized conversation
- **Sorted Set**: `conversations:list` → Maps conversation_id to timestamp for ordering

#### Message Management
- Messages are stored as JSON-serialized Message objects
- System prompt automatically added for new conversations
- Messages list is updated after each AI response

#### Streaming Support
- SSE (Server-Sent Events) format for streaming responses
- Conversation ID sent as first chunk
- Automatic saving after stream completion

### Error Handling

- Validates conversation existence before operations
- Raises `ValueError` if conversation not found
- Logs warnings when conversation missing during save
- Handles Redis connection errors gracefully

### Usage Example

```python
# Create conversation
conversation = await conversation_manager.create_conversation("New Chat")

# Send message (streaming)
async for chunk in conversation_manager.chat(
    user_message=Message(role=Role.USER, content="Find user John"),
    conversation_id=conversation["id"],
    stream=True
):
    # Process SSE chunks
    print(chunk)

# Send message (non-streaming)
response = await conversation_manager.chat(
    user_message=Message(role=Role.USER, content="Find user John"),
    conversation_id=conversation["id"],
    stream=False
)
```

## System Prompt

**Location**: `agent/prompts.py`

### Overview

The system prompt defines the behavior, capabilities, and boundaries of the User Management Assistant. It provides comprehensive guidelines for handling user management operations while maintaining security and privacy standards.

### Structure

#### 1. Role & Purpose
- Defines agent as User Management Assistant
- Lists primary responsibilities (CRUD operations on users)
- Describes available MCP tools (UMS, Fetch, DuckDuckGo)

#### 2. Core Capabilities
- User management operations (create, read, update, delete)
- User search functionality
- Web content fetching and search capabilities

#### 3. Behavioral Rules

**When to Ask for Confirmation**:
- Always before deleting users
- For bulk operations
- When intent is ambiguous
- Before critical updates

**Operation Order**:
1. Search first
2. Verify existence
3. Gather required information
4. Execute operations
5. Confirm results

**Handling Missing Information**:
- Politely request missing fields
- List specific requirements
- Provide format examples
- Explain why operation cannot proceed

**Response Formatting**:
- Clear, concise language
- Structured responses with summary, details, next steps
- Readable data formatting
- Clear operation status

#### 4. Error Handling
- Acknowledge errors clearly
- Explain failure reasons
- Suggest solutions
- Don't auto-retry
- Reference context for debugging

Common scenarios covered:
- User not found
- Validation errors
- Permission errors
- Network/API errors

#### 5. Boundaries & Limitations

**What NOT to Do**:
- Decline non-user-related requests politely
- **Never disclose credit card information** (critical security requirement)
- Don't perform destructive operations without confirmation
- Don't guess or assume
- Don't access unauthorized data

**When to Decline**:
- Non-user-related requests
- Requests outside scope
- Privacy/security policy violations
- Unclear or ambiguous requests

#### 6. Workflow Examples

Five detailed examples provided:
1. **Searching for a User**: Search, present results, handle multiple/no results
2. **Creating a New User**: Check existence, gather info, create, confirm
3. **Updating User Information**: Search, identify, update, confirm
4. **Deleting a User**: Search, confirm, delete, confirm success
5. **Handling Credit Card Information**: Decline politely, offer alternatives

#### 7. Privacy & Security
- Treat user data as confidential
- Never expose sensitive information unnecessarily
- Mask/redact sensitive data
- Follow data protection best practices
- Handle PII with care

### Key Security Features

#### Credit Card Information Protection
- **CRITICAL**: Never display, log, or expose credit card numbers
- Mask format: `****-****-****-1234` (last 4 digits only)
- Never store or transmit full credit card details
- Polite decline with explanation when requested

#### PII Handling
- Handle Personally Identifiable Information with care
- Only display necessary information for operations
- Follow data protection best practices

### Prompt Characteristics

- **Length**: Comprehensive (~167 lines)
- **Structure**: Well-organized with clear sections
- **Examples**: Five detailed workflow examples
- **Security**: Strong emphasis on credit card and PII protection
- **Clarity**: Clear boundaries and behavioral guidelines

## Integration

### ConversationManager Integration Points

1. **DialClient**: Uses DialClient for AI model interactions
2. **Redis**: Stores all conversation data
3. **Message Model**: Uses Message Pydantic model for type safety
4. **System Prompt**: Automatically injects SYSTEM_PROMPT for new conversations

### System Prompt Usage

- Injected automatically when conversation has no messages
- Sets agent behavior and boundaries
- Guides tool usage and error handling
- Ensures security and privacy compliance

## Status

✅ **ConversationManager**: All TODO blocks implemented
✅ **System Prompt**: Comprehensive prompt written
✅ **Tested**: No linter errors
✅ **Ready**: Both components ready for integration

## Dependencies

- `redis.asyncio`: Async Redis client for conversation storage
- `uuid`: For generating unique conversation IDs
- `datetime`: For timestamp management
- `json`: For serialization/deserialization
- `agent.clients.dial_client`: For AI interactions
- `agent.models.message`: For message type safety
- `agent.prompts`: For system prompt

## Best Practices Implemented

1. **Automatic State Management**: Conversations saved after each interaction
2. **Streaming Support**: SSE format for real-time responses
3. **Error Handling**: Comprehensive validation and error messages
4. **Security**: Credit card and PII protection in prompt
5. **User Experience**: Clear confirmation flows for destructive operations
6. **Data Integrity**: Proper serialization and Redis storage patterns
