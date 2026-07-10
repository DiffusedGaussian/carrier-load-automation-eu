"""
Config package — application settings via Pydantic Settings.

Usage::

    from config.settings import get_settings
    settings = get_settings()

All settings are read from environment variables or a ``.env`` file.
Nested settings use double-underscore as delimiter (e.g. ``API__PORT``).
"""
