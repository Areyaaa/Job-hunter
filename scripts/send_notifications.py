#!/usr/bin/env python3
"""
Script untuk kirim notifikasi jobs yang belum dikirim ke Telegram.
Usage: python scripts/send_notifications.py [--threshold 0.5]
"""
import asyncio
import sys
import os
import argparse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import select
from app.database import AsyncSessionLocal
from app.models.job import Job
from app.models.match import JobMatch, Notification
from app.services.notifier import NotifierService
from app.config import get_settings

settings = get_settings()


async def get_unnotified_jobs(session, threshold: float) -> list[tuple]:
    """Ambil jobs yang sudah di-match tapi belum dikirim notif."""
    # Jobs yang sudah di-match
    notified_job_ids = select(Notification.job_id)

    result = await session.execute(
        select(Job, JobMatch)
        .join(JobMatch, Job.id == JobMatch.job_id)
        .where(Job.is_active == True)
        .where(JobMatch.score >= threshold)
        .where(Job.id.not_in(notified_job_ids))
        .order_by(JobMatch.score.desc())
    )
    return result.all()


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--threshold",
        type=float,
        default=settings.match_score_threshold,
        help=f"Minimum score (default: {settings.match_score_threshold})",
    )
    args = parser.parse_args()

    print(f"\n📨 Mengirim notifikasi ke Telegram...")
    print(f"   Threshold: {round(args.threshold * 10, 1)}/10\n")

    notifier = NotifierService()
    sent_count = 0
    failed_count = 0

    async with AsyncSessionLocal() as session:
        rows = await get_unnotified_jobs(session, args.threshold)

        if not rows:
            print("⚠️  Tidak ada jobs baru untuk dikirim.")
            print("   Semua jobs sudah pernah dikirim atau belum ada yang cocok.")
            return

        print(f"📋 Jobs akan dikirim: {len(rows)}\n")

        for job, match in rows:
            job_dict = {
                "id": job.id,
                "title": job.title,
                "company": job.company,
                "location": job.location,
                "url": job.url,
                "salary_min": job.salary_min,
                "salary_max": job.salary_max,
                "salary_currency": job.salary_currency,
            }
            match_dict = {
                "score": match.score,
                "matched_skills": match.matched_skills,
                "missing_skills": match.missing_skills,
                "notes": match.notes,
            }

            print(f"📤 Mengirim: {job.title[:40]} (score: {round(match.score*10,1)}/10)")

            msg_id = await notifier.send_job(job_dict, match_dict)

            if msg_id:
                # Simpan ke tabel notifications
                notif = Notification(
                    job_id=job.id,
                    telegram_msg_id=msg_id,
                    status="sent",
                )
                session.add(notif)
                sent_count += 1
                print(f"   ✅ Terkirim (msg_id={msg_id})")
            else:
                failed_count += 1
                print(f"   ❌ Gagal")

            # Delay antar pesan agar tidak spam
            await asyncio.sleep(1)

        await session.commit()

    print(f"\n{'='*40}")
    print(f"📊 HASIL:")
    print(f"   ✅ Terkirim : {sent_count}")
    print(f"   ❌ Gagal    : {failed_count}")
    print(f"{'='*40}\n")


if __name__ == "__main__":
    asyncio.run(main())