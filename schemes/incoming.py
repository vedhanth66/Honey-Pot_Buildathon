from pydantic import BaseModel, Field
from .message import Message
from .metadata import Metadata

class IncomingRequest(BaseModel):
    sessionId: str
    message: Message
    conversationHistory: list[Message] = Field(default_factory=list)
    metadata: Metadata|None = None