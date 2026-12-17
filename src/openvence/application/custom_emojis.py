"""Resolve the verdict custom emoji from the configured Telegram emoji set."""

from aiogram import Bot

STICKER_SET_NAME = "Logistika_P"
SUPPORTED_FALLBACK = "👍"
UNVERIFIED_FALLBACK = "👎"

_supported_id: str | None = None
_unverified_id: str | None = None


async def load_verdict_custom_emojis(bot: Bot) -> None:
    """Load exact custom emoji IDs from the public Telegram emoji set."""
    global _supported_id, _unverified_id
    sticker_set = await bot.get_sticker_set(name=STICKER_SET_NAME)
    for sticker in sticker_set.stickers:
        emoji = sticker.emoji or ""
        if sticker.type != "custom_emoji" or not sticker.custom_emoji_id:
            continue
        if "👍" in emoji:
            _supported_id = sticker.custom_emoji_id
        elif "👎" in emoji:
            _unverified_id = sticker.custom_emoji_id


def supported_marker() -> str:
    if _supported_id:
        return f'<tg-emoji emoji-id="{_supported_id}">👍</tg-emoji>'
    return SUPPORTED_FALLBACK


def unverified_marker() -> str:
    if _unverified_id:
        return f'<tg-emoji emoji-id="{_unverified_id}">👎</tg-emoji>'
    return UNVERIFIED_FALLBACK
