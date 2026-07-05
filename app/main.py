from contextlib import asynccontextmanager
import logging
import sys
import asyncio

# Fix Playwright di Windows
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from fastapi import FastAPI

from app.config import get_settings
from app.scheduler import create_scheduler, job_scrape_and_notify

settings = get_settings()

logging.basicConfig(
    level=getattr(logging, settings.log_level),
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)

scheduler = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global scheduler

    logger.info("🚀 Job Hunter starting up...")

    # Start scheduler
    scheduler = create_scheduler(settings)
    scheduler.start()
    logger.info("✅ Scheduler started")

    yield

    # Shutdown
    if scheduler and scheduler.running:
        scheduler.shutdown(wait=False)
        logger.info("🛑 Scheduler stopped")

    logger.info("🛑 Job Hunter shutting down...")


app = FastAPI(
    title="Job Hunter",
    description="Sistem pencari lowongan otomatis",
    version="0.1.0",
    lifespan=lifespan,
)


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "env": settings.app_env,
        "scheduler": scheduler.running if scheduler else False,
    }


@app.get("/scheduler/status")
async def scheduler_status():
    if not scheduler:
        return {"status": "not_running"}

    jobs = []
    for job in scheduler.get_jobs():
        jobs.append({
            "id": job.id,
            "name": job.name,
            "next_run": str(job.next_run_time),
        })

    return {
        "status": "running" if scheduler.running else "stopped",
        "jobs": jobs,
    }


@app.post("/scheduler/trigger")
async def trigger_now():
    """Trigger scraping sekarang tanpa menunggu jadwal."""
    asyncio.create_task(job_scrape_and_notify())
    return {"status": "triggered", "message": "Job dimulai di background"}