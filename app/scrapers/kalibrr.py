import asyncio
import logging
import re
from datetime import datetime, timedelta
from playwright.async_api import async_playwright, Page, TimeoutError as PlaywrightTimeout

from app.scrapers.base import BaseScraper, JobData

logger = logging.getLogger(__name__)

DEFAULT_KEYWORDS = [
    "fullstack-engineer",
    "frontend-engineer",
    "backend-engineer",
    "software-engineer",
    "it-developer",
    "web-developer",
    "junior-fullstack",
    "it-programmer",
    "frontend-developer",
    "backend-developer",
    "fullstack-developer",
    "staff-it",
]


class KalibrrScraper(BaseScraper):
    source_name = "kalibrr"
    base_url = "https://www.kalibrr.com"

    async def scrape(
        self,
        keywords: list[str] | None = None,
        location: str = "indonesia",
        max_jobs: int = 20,
    ) -> list[JobData]:
        if keywords is None:
            keywords = DEFAULT_KEYWORDS

        all_jobs = []

        async with async_playwright() as p:
            browser = await p.chromium.launch(
                headless=True,
                args=[
                    "--no-sandbox",
                    "--disable-setuid-sandbox",
                    "--disable-dev-shm-usage",
                    "--disable-blink-features=AutomationControlled",
                ],
            )

            context = await browser.new_context(
                viewport={"width": 1280, "height": 800},
                user_agent=(
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/120.0.0.0 Safari/537.36"
                ),
            )

            page = await context.new_page()
            await page.add_init_script("""
                Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
            """)

            for keyword in keywords:
                if len(all_jobs) >= max_jobs:
                    break

                self.logger.info(f"[Kalibrr] Scraping: '{keyword}'")

                try:
                    jobs = await self._scrape_keyword(
                        page, keyword, location, max_jobs - len(all_jobs)
                    )
                    all_jobs.extend(jobs)
                    self.logger.info(f"[Kalibrr] '{keyword}': {len(jobs)} jobs")
                except Exception as e:
                    self.logger.error(f"[Kalibrr] Error '{keyword}': {e}")
                    continue

                await asyncio.sleep(2)

            await browser.close()

        # Deduplicate
        seen = set()
        unique_jobs = []
        for job in all_jobs:
            if job.external_id not in seen:
                seen.add(job.external_id)
                unique_jobs.append(job)

        self.log_results(unique_jobs)
        return unique_jobs

    async def _scrape_keyword(
        self, page: Page, keyword: str, location: str, max_jobs: int
    ) -> list[JobData]:
        jobs = []

        url = f"{self.base_url}/id-ID/home/te/{keyword}/id/{location}"

        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=30000)
            await asyncio.sleep(3)
        except PlaywrightTimeout:
            self.logger.warning(f"[Kalibrr] Timeout: {url}")
            return jobs

        await self._scroll_page(page)

        try:
            # Ambil semua job links
            links = await page.query_selector_all('a[href*="/jobs/"]')
            self.logger.info(f"[Kalibrr] {len(links)} links ditemukan")

            seen_ids = set()
            for link in links:
                if len(jobs) >= max_jobs:
                    break

                try:
                    href = await link.get_attribute('href')
                    if not href or '/jobs/' not in href:
                        continue

                    # Skip "View Post" duplikat
                    link_text = self._clean_text(await link.inner_text())
                    if not link_text or link_text.lower() in ['view post', 'lihat', '']:
                        continue

                    # External ID dari URL
                    id_match = re.search(r'/jobs/(\d+)', href)
                    if not id_match:
                        continue

                    external_id = id_match.group(1)
                    if external_id in seen_ids:
                        continue
                    seen_ids.add(external_id)

                    job_url = f"{self.base_url}{href}" if href.startswith('/') else href

                    # Ambil info dari parent element
                    parent = await link.evaluate_handle('el => el.closest("div[class]") || el.parentElement')
                    parent_text = ""
                    try:
                        parent_text = await page.evaluate('el => el ? el.innerText : ""', parent)
                    except Exception:
                        parent_text = link_text

                    job = self._parse_job_text(
                        title=link_text,
                        text=parent_text,
                        url=job_url,
                        external_id=external_id,
                    )
                    jobs.append(job)

                except Exception as e:
                    self.logger.debug(f"[Kalibrr] Link parse error: {e}")
                    continue

        except Exception as e:
            self.logger.error(f"[Kalibrr] Extract error: {e}")

        # Fetch detail untuk deskripsi
        for job in jobs[:max_jobs]:
            try:
                await self._fetch_detail(page, job)
                await asyncio.sleep(1)
            except Exception as e:
                self.logger.debug(f"[Kalibrr] Skip detail: {e}")

        return jobs

    def _parse_job_text(
        self, title: str, text: str, url: str, external_id: str
    ) -> JobData:
        """Parse info dari teks card."""
        lines = [l.strip() for l in text.split('\n') if l.strip()]

        company = ""
        location = ""
        job_type = ""
        salary_text = ""

        for line in lines:
            line_lower = line.lower()

            if line == title:
                continue

            # Salary
            if 'rp' in line_lower or 'juta' in line_lower or 'jt' in line_lower:
                salary_text = line
                continue

            # Job type
            if any(t in line_lower for t in ['full time', 'part time', 'contract', 'remote', 'freelance', 'internship']):
                job_type = line
                continue

            # Location — biasanya ada kota Indonesia
            indonesian_cities = ['jakarta', 'surabaya', 'bandung', 'yogyakarta', 'bali',
                                'medan', 'semarang', 'malang', 'indonesia', 'remote']
            if any(city in line_lower for city in indonesian_cities):
                location = line
                continue

            # Company — baris yang belum terisi
            if not company and len(line) > 2 and len(line) < 100:
                company = line

        salary_min, salary_max, currency = self._parse_salary(salary_text)

        return JobData(
            title=self._clean_text(title),
            company=self._clean_text(company) or "Unknown",
            location=self._clean_text(location),
            job_type=self._clean_text(job_type),
            url=url,
            external_id=external_id,
            salary_min=salary_min,
            salary_max=salary_max,
            salary_currency=currency,
        )

    async def _fetch_detail(self, page: Page, job: JobData) -> None:
        """Ambil deskripsi dari halaman detail."""
        try:
            await page.goto(job.url, wait_until="domcontentloaded", timeout=20000)
            await asyncio.sleep(2)

            desc_selectors = [
                'div[class*="job-description"]',
                'div[class*="description"]',
                'div[class*="content"]',
                'section[class*="detail"]',
                'div[data-testid="job-description"]',
            ]

            for selector in desc_selectors:
                el = await page.query_selector(selector)
                if el:
                    text = await el.inner_text()
                    if len(text) > 100:
                        job.description = self._clean_text(text[:3000])
                        break

            # Fallback — ambil semua teks dari main content
            if not job.description:
                main = await page.query_selector('main') or await page.query_selector('article')
                if main:
                    text = await main.inner_text()
                    if len(text) > 100:
                        job.description = self._clean_text(text[:3000])

            self.logger.debug(
                f"[Kalibrr] Detail: {job.title[:30]} ({len(job.description)} chars)"
            )

        except PlaywrightTimeout:
            self.logger.debug(f"[Kalibrr] Timeout detail: {job.url}")
        except Exception as e:
            self.logger.debug(f"[Kalibrr] Detail error: {e}")

    async def _scroll_page(self, page: Page) -> None:
        try:
            for _ in range(3):
                await page.evaluate("window.scrollBy(0, window.innerHeight)")
                await asyncio.sleep(1)
            await page.evaluate("window.scrollTo(0, 0)")
        except Exception:
            pass