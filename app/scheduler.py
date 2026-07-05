import logging
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
from apscheduler.triggers.cron import CronTrigger
logger = logging.getLogger(__name__)


async def job_scrape_and_notify():
    """
    Job utama yang dijalankan scheduler:
    1. Scrape semua sumber
    2. Match dengan profil
    3. Kirim notif ke Telegram
    """
    from sqlalchemy import select
    from app.database import AsyncSessionLocal
    from app.models.profile import CandidateProfile
    from app.models.job import Job
    from app.models.match import JobMatch, Notification
    from app.scrapers.manager import ScraperManager
    from app.services.matcher import MatcherEngine
    from app.services.notifier import NotifierService
    from app.config import get_settings

    settings = get_settings()
    logger.info("🔄 Scheduler: Memulai scrape & notify cycle...")

    notifier = NotifierService()

    try:
        async with AsyncSessionLocal() as session:
            # 1. Load profil
            result = await session.execute(
                select(CandidateProfile)
                .order_by(CandidateProfile.id.desc())
                .limit(1)
            )
            profile = result.scalar_one_or_none()

            if not profile:
                logger.warning("❌ Profil tidak ditemukan, skip cycle")
                return

            # 2. Scrape semua sumber
            manager = ScraperManager(session)
            total_inserted = 0

            for source_name in manager.scrapers:
                try:
                    result = await manager.run_scraper_in_thread(
                        source_name=source_name,
                        max_jobs=20,
                    )
                    total_inserted += result["inserted"]
                    logger.info(
                        f"[{source_name}] inserted={result['inserted']} "
                        f"skipped={result['skipped']}"
                    )
                except Exception as e:
                    logger.error(f"Scraper {source_name} error: {e}")
                    continue

            logger.info(f"✅ Total jobs baru: {total_inserted}")

            if total_inserted == 0:
                logger.info("Tidak ada jobs baru, skip matching & notif")
                return

        # 3. Match jobs baru
        async with AsyncSessionLocal() as session:
            profile_result = await session.execute(
                select(CandidateProfile)
                .order_by(CandidateProfile.id.desc())
                .limit(1)
            )
            profile = profile_result.scalar_one_or_none()

            # Load unmatched jobs
            matched_job_ids = select(JobMatch.job_id)
            unmatched = await session.execute(
                select(Job)
                .where(Job.is_active == True)
                .where(Job.id.not_in(matched_job_ids))
                .order_by(Job.scraped_at.desc())
            )
            unmatched_jobs = list(unmatched.scalars().all())

            if not unmatched_jobs:
                logger.info("Tidak ada jobs untuk di-match")
                return

            logger.info(f"🎯 Matching {len(unmatched_jobs)} jobs baru...")

            matcher = MatcherEngine({
                "skills": profile.skills,
                "keywords": profile.keywords,
                "experience": profile.experience,
                "education": profile.education,
            })

            jobs_dict = [
                {
                    "id": job.id,
                    "title": job.title,
                    "company": job.company,
                    "location": job.location or "",
                    "description": job.description or "",
                    "requirements": job.requirements or "",
                    "url": job.url,
                    "salary_min": job.salary_min,
                    "salary_max": job.salary_max,
                }
                for job in unmatched_jobs
            ]

            results = matcher.match_many(
                jobs_dict,
                threshold=settings.match_score_threshold,
            )

            # Simpan matches
            for match in results:
                job_match = JobMatch(
                    job_id=match["id"],
                    profile_id=profile.id,
                    score=match["score"],
                    matched_skills=match["matched_skills"],
                    missing_skills=match["missing_skills"],
                    notes=match["notes"],
                )
                session.add(job_match)

            await session.commit()
            logger.info(f"✅ {len(results)} matches tersimpan")

        # 4. Kirim notifikasi
        async with AsyncSessionLocal() as session:
            notified_ids = select(Notification.job_id)

            qualified = await session.execute(
                select(Job, JobMatch)
                .join(JobMatch, Job.id == JobMatch.job_id)
                .where(Job.is_active == True)
                .where(JobMatch.score >= settings.match_score_threshold)
                .where(Job.id.not_in(notified_ids))
                .order_by(JobMatch.score.desc())
                .limit(10)  # Max 10 notif per cycle
            )
            rows = qualified.all()

            sent = 0
            for job, match in rows:
                msg_id = await notifier.send_job(
                    {
                        "id": job.id,
                        "title": job.title,
                        "company": job.company,
                        "location": job.location,
                        "url": job.url,
                        "salary_min": job.salary_min,
                        "salary_max": job.salary_max,
                        "salary_currency": job.salary_currency,
                    },
                    {
                        "score": match.score,
                        "matched_skills": match.matched_skills,
                        "missing_skills": match.missing_skills,
                        "notes": match.notes,
                    },
                )

                if msg_id:
                    session.add(Notification(
                        job_id=job.id,
                        telegram_msg_id=msg_id,
                        status="sent",
                    ))
                    sent += 1

                import asyncio
                await asyncio.sleep(1)

            await session.commit()
            logger.info(f"📨 {sent} notifikasi terkirim")

        await notifier.send_text(
            f"✅ *Cycle selesai*\n"
            f"Jobs baru: {total_inserted}\n"
            f"Notif dikirim: {sent}"
        )

    except Exception as e:
        logger.error(f"❌ Scheduler cycle error: {e}", exc_info=True)
        await notifier.send_text(f"❌ *Error scheduler*: {str(e)[:100]}")


def create_scheduler(settings) -> AsyncIOScheduler:
    """Buat dan konfigurasi scheduler."""
    scheduler = AsyncIOScheduler(timezone="Asia/Jakarta")

    # Job utama: scrape + match + notify tiap X jam
    scheduler.add_job(
        job_scrape_and_notify,
        trigger=CronTrigger(hour="7,15,23", minute=0, timezone="Asia/Jakarta"),
        id="scrape_and_notify",
        name="Scrape & Notify",
        replace_existing=True,
        max_instances=1,
    )

    logger.info(
        f"✅ Scheduler configured: "
        f"interval={settings.scrape_interval_hours}h"
    )

    return scheduler