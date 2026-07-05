import asyncio
import logging
import re
from datetime import datetime, timedelta
from playwright.async_api import async_playwright, Page, TimeoutError as PlaywrightTimeout

from app.scrapers.base import BaseScraper, JobData

logger = logging.getLogger(__name__)

DEFAULT_KEYWORDS = [
    "fullstack engineer",
    "frontend engineer",
    "backend engineer",
    "software engineer",
    "it developer",
    "web developer",
    "junior fullstack",
    "it programmer",
    "frontend developer",
    "backend developer",
    "fullstack developer",
    "staff it",
]


class JobstreetScraper(BaseScraper):
    source_name = "jobstreet"
    base_url = "https://id.jobstreet.com"

    async def scrape(
        self,
        keywords: list[str] | None = None,
        location: str = "",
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
                    "--disable-features=IsolateOrigins,site-per-process",
                    "--disable-web-security",
                    "--disable-infobars",
                    "--window-size=1280,800",
                    "--ignore-certificate-errors",
                ],
            )

            context = await browser.new_context(
                viewport={"width": 1280, "height": 800},
                user_agent=(
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/125.0.0.0 Safari/537.36"
                ),
                locale="id-ID",
                timezone_id="Asia/Jakarta",
                extra_http_headers={
                    "Accept-Language": "id-ID,id;q=0.9,en-US;q=0.8,en;q=0.7",
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
                    "sec-ch-ua": '"Google Chrome";v="125", "Chromium";v="125", "Not.A/Brand";v="24"',
                    "sec-ch-ua-mobile": "?0",
                    "sec-ch-ua-platform": '"Windows"',
                },
            )

            page = await context.new_page()
            await page.add_init_script("""
                Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
            """)

            for keyword in keywords:
                if len(all_jobs) >= max_jobs:
                    break

                self.logger.info(f"[Jobstreet] Scraping: '{keyword}'")

                try:
                    jobs = await self._scrape_keyword(
                        page, keyword, max_jobs - len(all_jobs)
                    )
                    all_jobs.extend(jobs)
                    self.logger.info(f"[Jobstreet] '{keyword}': {len(jobs)} jobs")
                except Exception as e:
                    self.logger.error(f"[Jobstreet] Error '{keyword}': {e}")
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
        self, page: Page, keyword: str, max_jobs: int
    ) -> list[JobData]:
        jobs = []

        # Format URL: "frontend developer" -> "frontend-developer-jobs"
        keyword_slug = keyword.strip().replace(" ", "-")
        url = f"{self.base_url}/{keyword_slug}-jobs"

        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=30000)
            await asyncio.sleep(3)
        except PlaywrightTimeout:
            self.logger.warning(f"[Jobstreet] Timeout: {url}")
            return jobs

        await self._scroll_page(page)

        # Parse job cards dari article
        try:
            articles = await page.query_selector_all('article')
            self.logger.info(f"[Jobstreet] {len(articles)} articles ditemukan")

            seen_ids = set()
            for article in articles:
                if len(jobs) >= max_jobs:
                    break
                try:
                    job = await self._parse_article(article)
                    if job and job.external_id not in seen_ids:
                        seen_ids.add(job.external_id)
                        jobs.append(job)
                except Exception as e:
                    self.logger.debug(f"[Jobstreet] Parse error: {e}")

        except Exception as e:
            self.logger.error(f"[Jobstreet] Extract error: {e}")

        # Fetch detail untuk deskripsi
        for job in jobs:
            try:
                await self._fetch_detail(page, job)
                await asyncio.sleep(1)
            except Exception as e:
                self.logger.debug(f"[Jobstreet] Skip detail: {e}")

        return jobs

    async def _parse_article(self, article) -> JobData | None:
        """Parse satu article job card."""
        try:
            text = await article.inner_text()
            lines = [l.strip() for l in text.split('\n') if l.strip()]

            if len(lines) < 2:
                return None

            # Ambil link job
            links = await article.query_selector_all('a[href*="/job/"]')
            if not links:
                return None

            href = await links[0].get_attribute('href')
            if not href:
                return None

            # External ID dari URL
            id_match = re.search(r'/job/(\d+)', href)
            if not id_match:
                return None

            external_id = id_match.group(1)
            # Bersihkan URL dari params tracking
            job_url = f"{self.base_url}/job/{external_id}"

            # Parse info dari text
            title = ""
            company = ""
            location = ""
            job_type = ""
            salary_text = ""

            for i, line in enumerate(lines):
                line_lower = line.lower()

                # Skip "Listed X days ago"
                if 'listed' in line_lower:
                    continue

                # Title biasanya baris pertama yang bukan "Listed"
                if not title and len(line) > 3 and 'listed' not in line_lower:
                    title = line
                    continue

                # Company setelah "at"
                if line == 'at' and i + 1 < len(lines):
                    company = lines[i + 1]
                    continue

                # Job type
                if 'this is a' in line_lower and 'job' in line_lower:
                    job_type = line.replace('This is a', '').replace('job', '').strip()
                    continue

                # Salary
                if 'rp' in line_lower or 'per month' in line_lower:
                    salary_text = line
                    continue

                # Location — baris pendek yang bukan salary/type
                if (not location and company and
                    len(line) < 50 and
                    'this is' not in line_lower and
                    'rp' not in line_lower and
                    line != company):
                    location = line

            if not title:
                return None

            if not company:
                company = "Unknown"

            salary_min, salary_max, currency = self._parse_salary(salary_text)

            return JobData(
                title=self._clean_text(title),
                company=self._clean_text(company),
                location=self._clean_text(location),
                job_type=self._clean_text(job_type),
                url=job_url,
                external_id=external_id,
                salary_min=salary_min,
                salary_max=salary_max,
                salary_currency=currency,
            )

        except Exception as e:
            self.logger.debug(f"[Jobstreet] Article parse error: {e}")
            return None

    async def _fetch_detail(self, page: Page, job: JobData) -> None:
        """Ambil deskripsi dari halaman detail."""
        try:
            await page.goto(job.url, wait_until="domcontentloaded", timeout=20000)
            await asyncio.sleep(2)

            desc_selectors = [
                '[data-automation="jobAdDetails"]',
                '[class*="job-detail"]',
                '[class*="JobDetail"]',
                'div[class*="description"]',
                'section[class*="detail"]',
                'article',
            ]

            for selector in desc_selectors:
                el = await page.query_selector(selector)
                if el:
                    text = await el.inner_text()
                    if len(text) > 100:
                        job.description = self._clean_text(text[:3000])
                        break

            self.logger.debug(
                f"[Jobstreet] Detail: {job.title[:30]} ({len(job.description)} chars)"
            )

        except PlaywrightTimeout:
            self.logger.debug(f"[Jobstreet] Timeout detail: {job.url}")
        except Exception as e:
            self.logger.debug(f"[Jobstreet] Detail error: {e}")

    async def _scroll_page(self, page: Page) -> None:
        try:
            for _ in range(3):
                await page.evaluate("window.scrollBy(0, window.innerHeight)")
                await asyncio.sleep(1)
            await page.evaluate("window.scrollTo(0, 0)")
        except Exception:
            pass