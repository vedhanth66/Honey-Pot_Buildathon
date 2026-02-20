from pydantic import BaseModel

class Metadata(BaseModel):
    channel: str|None = "SMS"
    language: str|None = "English"
    locale: str|None = "IN"