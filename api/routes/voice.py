"""Voice widget config endpoint for browser-based calls."""

import logging

from fastapi import APIRouter, Depends, HTTPException

from config.settings import AppSettings
from api.dependencies import get_app_settings
from core.domain.voice import VoiceWidgetConfig

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/voice", tags=["Voice"])


@router.get("/config", response_model=VoiceWidgetConfig)
async def get_voice_widget_config(
    settings: AppSettings = Depends(get_app_settings),
):
    """
    Return the public ElevenLabs agent ID for the browser widget to embed.

    Unlike a token-exchange flow, this requires no call to ElevenLabs and no
    secret: the `<elevenlabs-convai agent-id="...">` widget connects directly
    to ElevenLabs over WebRTC once the agent is public (auth disabled). This
    endpoint just lets the frontend avoid hardcoding the agent ID per deploy.

    Deliberately not behind `verify_api_key` — the widget page is static and
    has no way to hold a secret, and the agent ID is meant to be public.
    """
    if not settings.elevenlabs.agent_id:
        raise HTTPException(
            status_code=503,
            detail="Voice widget not configured. Set ELEVENLABS__AGENT_ID.",
        )
    return VoiceWidgetConfig(agent_id=settings.elevenlabs.agent_id)
