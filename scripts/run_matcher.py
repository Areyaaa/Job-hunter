#!/usr/bin/env python3
"""
Script untuk menjalankan matching engine secara manual.
Usage: python scripts/run_matcher.py [--threshold 0.5]
"""
import asyncio
import sys
import os
import argparse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import select
from app.database import AsyncSessionLocal
from app.models.profile import CandidateProfile
from app.models.job import Job
from app.models.match import JobMatch
from app.services.matcher import MatcherEngine
from app.config import get_settings

settings = get_settings()


async def load_profile(session) -> CandidateProfile | None:
    result = await session.execute(
        select(CandidateProfile).order_by(CandidateProfile.id.desc()).limit(1)
    )
    return result.scalar_one_or_none()


async def load_unmatched_jobs(session) -> list[Job]:
    """Load jobs yang belum di-match."""
    # Jobs yang belum ada di job_matches
    matched_job_ids = select(JobMatch.job_id)

    result = await session.execute(
        select(Job)
        .where(Job.is_active == True)
        .where(Job.id.not_in(matched_job_ids))
        .order_by(Job.scraped_at.desc())
    )
    return list(result.scalars().all())


async def load_all_jobs(session) -> list[Job]:
    """Load semua jobs aktif."""
    result = await session.execute(
        select(Job)
        .where(Job.is_active == True)
        .order_by(Job.scraped_at.desc())
    )
    return list(result.scalars().all())


async def save_matches(session, matches: list[dict], profile_id: int) -> int:
    """Simpan hasil matching ke database."""
    saved = 0

    for match in matches:
        job_id = match["id"]

        # Cek apakah sudah ada match untuk job ini
        existing = await session.execute(
            select(JobMatch).where(JobMatch.job_id == job_id)
        )
        existing_match = existing.scalar_one_or_none()

        if existing_match:
            # Update existing
            existing_match.score = match["score"]
            existing_match.matched_skills = match["matched_skills"]
            existing_match.missing_skills = match["missing_skills"]
            existing_match.notes = match["notes"]
        else:
            # Buat baru
            job_match = JobMatch(
                job_id=job_id,
                profile_id=profile_id,
                score=match["score"],
                matched_skills=match["matched_skills"],
                missing_skills=match["missing_skills"],
                notes=match["notes"],
            )
            session.add(job_match)
            saved += 1

    await session.commit()
    return saved


async def main():
    parser = argparse.ArgumentParser(description="Run matching engine")
    parser.add_argument(
        "--threshold",
        type=float,
        default=0.0,
        help="Minimum score threshold (default: 0.0 = semua job)",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Re-match semua jobs (termasuk yang sudah di-match)",
    )
    args = parser.parse_args()

    print("\n🎯 Menjalankan Matching Engine...\n")

    async with AsyncSessionLocal() as session:
        # Load profil
        profile = await load_profile(session)
        if not profile:
            print("❌ Profil tidak ditemukan. Jalankan dulu: python scripts/parse_cv.py")
            sys.exit(1)

        print(f"✅ Profil dimuat — {len(profile.skills)} skills")

        # Load jobs
        if args.all:
            jobs = await load_all_jobs(session)
            print(f"📋 Total jobs: {len(jobs)} (re-match semua)")
        else:
            jobs = await load_unmatched_jobs(session)
            print(f"📋 Jobs belum di-match: {len(jobs)}")

        if not jobs:
            print("\n⚠️  Tidak ada jobs untuk di-match.")
            print("   Jalankan dulu: python scripts/run_scraper.py glints")
            return

        # Init matcher
        profile_dict = {
            "skills": profile.skills,
            "keywords": profile.keywords,
            "experience": profile.experience,
            "education": profile.education,
        }
        matcher = MatcherEngine(profile_dict)

        # Convert jobs ke dict
        jobs_dict = []
        for job in jobs:
            jobs_dict.append({
                "id": job.id,
                "title": job.title,
                "company": job.company,
                "location": job.location or "",
                "description": job.description or "",
                "requirements": job.requirements or "",
                "url": job.url,
                "salary_min": job.salary_min,
                "salary_max": job.salary_max,
            })

        # Jalankan matching
        print(f"\n🔄 Matching {len(jobs_dict)} jobs...\n")
        results = matcher.match_many(jobs_dict, threshold=args.threshold)

        # Simpan ke DB
        saved = await save_matches(session, results, profile.id)

        # Tampilkan hasil
        print("=" * 65)
        print(f"{'#':<4} {'SCORE':<8} {'TITLE':<30} {'COMPANY':<20}")
        print("=" * 65)

        for i, result in enumerate(results, 1):
            score = result["score"]
            title = result["title"][:28]
            company = result["company"][:18]

            # Color indicator
            score_10 = round(score * 10, 1)
            if score_10 >= 7:
                indicator = "🟢"
            elif score_10 >= 5:
                indicator = "🟡"
            else:
                indicator = "🔴"

            print(f"{i:<4} {indicator} {score_10:<5}/10  {title:<30} {company}")

        print("=" * 65)
        print(f"\n📊 SUMMARY:")
        print(f"   Total diproses : {len(results)}")
        print(f"   Tersimpan baru : {saved}")

        # Hitung distribusi score
        high = sum(1 for r in results if r["score"] >= 0.7)
        mid = sum(1 for r in results if 0.5 <= r["score"] < 0.7)
        low = sum(1 for r in results if r["score"] < 0.5)

        print(f"\n   🟢 Score >= 7/10 : {high} jobs (sangat cocok)")
        print(f"   🟡 Score >= 5/10 : {mid} jobs (cukup cocok)")
        print(f"   🔴 Score < 5/10  : {low} jobs (kurang cocok)")

        threshold = args.threshold or settings.match_score_threshold
        qualified = [r for r in results if r["score"] >= threshold]
        print(f"\n   ✅ Qualified (>= {threshold}) : {len(qualified)} jobs")

        if results:
            print(f"\n🏆 TOP 3 JOBS:")
            for r in results[:3]:
                print(f"\n   📌 {r['title']}")
                print(f"      Company : {r['company']}")
                print(f"      Score   : {round(r['score'] * 10, 1)}/10")
                print(f"      Notes   : {r['notes']}")
                print(f"      URL     : {r['url'][:60]}...")

        print()


if __name__ == "__main__":
    asyncio.run(main())