import asyncio
import logging
from concurrent.futures import ThreadPoolExecutor
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.models.job import Job, JobSource
from app.scrapers.base import JobData
from app.scrapers.glints import GlintsScraper
from app.scrapers.jobstreet import JobstreetScraper
from app.scrapers.kalibrr import KalibrrScraper

logger = logging.getLogger(__name__)


class ScraperManager:
    """Koordinasi semua scraper dan simpan hasilnya ke DB."""

    def __init__(self, session: AsyncSession):
        self.session = session
        self.scrapers = {
            "glints": GlintsScraper(),
            "jobstreet": JobstreetScraper(),
            "kalibrr": KalibrrScraper(),
        }

    async def get_source_id(self, source_name: str) -> int | None:
        result = await self.session.execute(
            select(JobSource).where(
                JobSource.name == source_name,
                JobSource.is_active == True,
            )
        )
        source = result.scalar_one_or_none()
        return source.id if source else None

    async def save_jobs(
        self,
        jobs: list[JobData],
        source_id: int,
    ) -> tuple[int, int]:
        inserted = 0
        skipped = 0

        for job_data in jobs:
            try:
                stmt = pg_insert(Job).values(
                    source_id=source_id,
                    external_id=job_data.external_id,
                    title=job_data.title,
                    company=job_data.company,
                    location=job_data.location,
                    job_type=job_data.job_type,
                    salary_min=job_data.salary_min,
                    salary_max=job_data.salary_max,
                    salary_currency=job_data.salary_currency,
                    description=job_data.description,
                    requirements=job_data.requirements,
                    url=job_data.url,
                    posted_at=job_data.posted_at,
                ).on_conflict_do_nothing(
                    index_elements=["source_id", "external_id"]
                )

                result = await self.session.execute(stmt)

                if result.rowcount > 0:
                    inserted += 1
                else:
                    skipped += 1

            except Exception as e:
                logger.error(f"Error saving job '{job_data.title}': {e}")
                skipped += 1
                continue

        await self.session.commit()
        return inserted, skipped

    async def run_scraper(
        self,
        source_name: str,
        keywords: list[str] | None = None,
        max_jobs: int = 20,
    ) -> dict:
        """Jalankan scraper langsung (untuk script manual)."""
        if source_name not in self.scrapers:
            raise ValueError(f"Scraper '{source_name}' tidak ditemukan")

        source_id = await self.get_source_id(source_name)
        if not source_id:
            raise ValueError(f"Source '{source_name}' tidak aktif di database")

        logger.info(f"Menjalankan scraper: {source_name}")
        scraper = self.scrapers[source_name]

        try:
            jobs = await scraper.scrape(keywords=keywords, max_jobs=max_jobs)
        except Exception as e:
            logger.error(f"Scraper {source_name} gagal: {e}")
            return {"source": source_name, "scraped": 0, "inserted": 0, "skipped": 0, "error": str(e)}

        inserted, skipped = await self.save_jobs(jobs, source_id)

        result = {
            "source": source_name,
            "scraped": len(jobs),
            "inserted": inserted,
            "skipped": skipped,
            "error": None,
        }

        logger.info(
            f"[{source_name}] scraped={len(jobs)} inserted={inserted} skipped={skipped}"
        )
        return result

    async def run_scraper_in_thread(
        self,
        source_name: str,
        keywords: list[str] | None = None,
        max_jobs: int = 20,
    ) -> dict:
        """
        Jalankan scraper di thread terpisah.
        Wajib dipakai saat dipanggil dari FastAPI/scheduler di Windows
        karena Playwright tidak support ProactorEventLoop.
        """
        if source_name not in self.scrapers:
            raise ValueError(f"Scraper '{source_name}' tidak ditemukan")

        source_id = await self.get_source_id(source_name)
        if not source_id:
            raise ValueError(f"Source '{source_name}' tidak aktif di database")

        scraper = self.scrapers[source_name]

        def _run_sync() -> list[JobData]:
            """Jalankan scraper di event loop baru dalam thread."""
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                return loop.run_until_complete(
                    scraper.scrape(keywords=keywords, max_jobs=max_jobs)
                )
            finally:
                loop.close()

        logger.info(f"Menjalankan scraper di thread: {source_name}")

        loop = asyncio.get_event_loop()
        with ThreadPoolExecutor(max_workers=1) as executor:
            jobs = await loop.run_in_executor(executor, _run_sync)

        inserted, skipped = await self.save_jobs(jobs, source_id)

        result = {
            "source": source_name,
            "scraped": len(jobs),
            "inserted": inserted,
            "skipped": skipped,
            "error": None,
        }

        logger.info(
            f"[{source_name}] scraped={len(jobs)} inserted={inserted} skipped={skipped}"
        )
        return result

    async def run_all(
        self,
        keywords: list[str] | None = None,
        max_jobs_per_source: int = 20,
    ) -> list[dict]:
        """Jalankan semua scraper aktif."""
        results = []
        for source_name in self.scrapers:
            result = await self.run_scraper(
                source_name,
                keywords=keywords,
                max_jobs=max_jobs_per_source,
            )
            results.append(result)
        return results