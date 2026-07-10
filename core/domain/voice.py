"""Voice widget config — tells the browser which ElevenLabs agent to embed."""

from pydantic import BaseModel


class VoiceWidgetConfig(BaseModel):
    """Public agent ID for the `<elevenlabs-convai>` browser widget."""

    agent_id: str
