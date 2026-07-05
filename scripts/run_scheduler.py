#!/usr/bin/env python3
"""
Jalankan scheduler standalone (tanpa FastAPI).
Cocok untuk development di Windows.
Usage: python scripts/run_scheduler.py
"""
import asyncio
import sys
import os
import logging

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)


async def main():
    from apscheduler.triggers.cron import CronTrigger
    from apscheduler.schedulers.asyncio import AsyncIOScheduler
    from apscheduler.triggers.interval import IntervalTrigger
    from app.config import get_settings
    from app.scheduler import job_scrape_and_notify

    settings = get_settings()

    scheduler = AsyncIOScheduler(timezone="Asia/Jakarta")
    scheduler.add_job(
        job_scrape_and_notify,
        trigger=CronTrigger(hour="7,15,23", minute=0, timezone="Asia/Jakarta"),
        id="scrape_and_notify",
        name="Scrape & Notify",
        replace_existing=True,
        max_instances=1,
    )

    scheduler.start()
    logger.info(f"✅ Scheduler started — interval={settings.scrape_interval_hours}h")
    logger.info("Tekan Ctrl+C untuk stop")

    # Trigger sekali langsung saat start
    logger.info("🔄 Trigger pertama...")
    await job_scrape_and_notify()

    # Loop selamanya
    try:
        while True:
            await asyncio.sleep(60)
    except (KeyboardInterrupt, SystemExit):
        scheduler.shutdown()
        logger.info("🛑 Scheduler stopped")


if __name__ == "__main__":
    asyncio.run(main())