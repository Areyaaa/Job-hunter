#!/usr/bin/env python3
"""
Jalankan Telegram Bot (polling mode).
Usage: python scripts/run_bot.py
"""
import sys
import os
import logging

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.config import get_settings
from app.services.bot_handler import build_application

settings = get_settings()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)


def main():
    logger.info("🤖 Starting Job Hunter Telegram Bot...")
    logger.info(f"   Environment: {settings.app_env}")

    app = build_application()

    logger.info("✅ Bot running! Tekan Ctrl+C untuk stop.")
    app.run_polling(
        allowed_updates=["message", "callback_query"],
        drop_pending_updates=True,
    )


if __name__ == "__main__":
    main()