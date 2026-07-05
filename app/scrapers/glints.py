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


class GlintsScraper(BaseScraper):
    source_name = "glints"
    base_url = "https://glints.com/id/opportunities/jobs/explore"

    async def scrape(
        self,
        keywords: list[str] | None = None,
        location: str = "Indonesia",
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
                Object.defineProperty(navigator, 'webdriver', {
                    get: () => undefined
                });
            """)

            for keyword in keywords:
                if len(all_jobs) >= max_jobs:
                    break

                self.logger.info(f"[Glints] Scraping keyword: '{keyword}'")

                try:
                    jobs = await self._scrape_keyword(
                        page, keyword, location, max_jobs - len(all_jobs)
                    )
                    all_jobs.extend(jobs)
                    self.logger.info(f"[Glints] '{keyword}': {len(jobs)} jobs")
                except Exception as e:
                    self.logger.error(f"[Glints] Error scraping '{keyword}': {e}")
                    continue

                await asyncio.sleep(2)

            await browser.close()

        seen = set()
        unique_jobs = []
        for job in all_jobs:
            if job.external_id not in seen:
                seen.add(job.external_id)
                unique_jobs.append(job)

        self.log_results(unique_jobs)
        return unique_jobs

    async def _scrape_keyword(
        self,
        page: Page,
        keyword: str,
        location: str,
        max_jobs: int,
    ) -> list[JobData]:
        jobs = []

        keyword_encoded = keyword.replace(" ", "%20")
        url = (
            f"{self.base_url}"
            f"?keyword={keyword_encoded}"
            f"&country=ID"
            f"&locationName={location.replace(' ', '%20')}"
        )

        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=30000)
            await asyncio.sleep(3)
        except PlaywrightTimeout:
            self.logger.warning(f"[Glints] Timeout loading: {url}")
            return jobs

        await self._scroll_page(page)

        try:
            job_cards = await page.query_selector_all(
                'div[class*="JobCardsc__JobcardContainer"], '
                'div[class*="compact-job-card"], '
                'div[data-testid="job-card"], '
                'li[class*="JobCard"]'
            )

            self.logger.info(f"[Glints] Ditemukan {len(job_cards)} job cards")

            for card in job_cards[:max_jobs]:
                try:
                    job = await self._parse_job_card(card, page)
                    if job:
                        jobs.append(job)
                except Exception as e:
                    self.logger.debug(f"[Glints] Error parse card: {e}")
                    continue

        except Exception as e:
            self.logger.error(f"[Glints] Error extract cards: {e}")

        if not jobs:
            jobs = await self._fallback_parse(page)

        # Fetch detail untuk setiap job
        for job in jobs:
            try:
                await self._fetch_job_detail(page, job)
                await asyncio.sleep(1)
            except Exception as e:
                self.logger.debug(f"[Glints] Skip detail for {job.title}: {e}")

        return jobs

    async def _fetch_job_detail(self, page: Page, job: JobData) -> None:
        """Buka halaman detail job dan ambil deskripsi."""
        try:
            await page.goto(job.url, wait_until="domcontentloaded", timeout=20000)
            await asyncio.sleep(2)

            desc_selectors = [
                '[class*="JobDescription"]',
                '[class*="job-description"]',
                '[data-testid="job-description"]',
                '[class*="description"]',
                'div[class*="Content"]',
            ]

            for selector in desc_selectors:
                el = await page.query_selector(selector)
                if el:
                    text = await el.inner_text()
                    if len(text) > 100:
                        job.description = self._clean_text(text[:3000])
                        break

            type_selectors = [
                '[class*="JobType"]',
                '[data-testid="job-type"]',
                '[class*="employment-type"]',
            ]
            for selector in type_selectors:
                el = await page.query_selector(selector)
                if el:
                    job.job_type = self._clean_text(await el.inner_text())
                    break

            date_selectors = [
                '[class*="LastActive"]',
                '[data-testid="posted-date"]',
                'time',
            ]
            for selector in date_selectors:
                el = await page.query_selector(selector)
                if el:
                    date_text = await el.inner_text()
                    job.posted_at = self._parse_date(date_text)
                    break

            self.logger.debug(
                f"[Glints] Detail: {job.title[:30]} ({len(job.description)} chars)"
            )

        except PlaywrightTimeout:
            self.logger.debug(f"[Glints] Timeout detail: {job.url}")
        except Exception as e:
            self.logger.debug(f"[Glints] Error detail: {e}")

    def _parse_date(self, date_text: str) -> datetime | None:
        """Parse tanggal dari berbagai format."""
        if not date_text:
            return None

        date_text = date_text.lower().strip()
        now = datetime.now()

        days_match = re.search(r'(\d+)\s*(hari|day)', date_text)
        if days_match:
            return now - timedelta(days=int(days_match.group(1)))

        hours_match = re.search(r'(\d+)\s*(jam|hour)', date_text)
        if hours_match:
            return now - timedelta(hours=int(hours_match.group(1)))

        if any(kw in date_text for kw in ["baru", "just", "detik"]):
            return now

        return None

    async def _parse_job_card(self, card, page: Page) -> JobData | None:
        try:
            title_el = await card.query_selector(
                'h2, h3, [class*="title"], [class*="Title"], '
                '[data-testid="job-title"]'
            )
            title = await title_el.inner_text() if title_el else ""
            title = self._clean_text(title)

            if not title:
                return None

            company_el = await card.query_selector(
                '[class*="company"], [class*="Company"], '
                '[data-testid="company-name"]'
            )
            company = await company_el.inner_text() if company_el else "Unknown"
            company = self._clean_text(company)

            location_el = await card.query_selector(
                '[class*="location"], [class*="Location"], '
                '[data-testid="job-location"]'
            )
            location = await location_el.inner_text() if location_el else ""
            location = self._clean_text(location)

            salary_el = await card.query_selector(
                '[class*="salary"], [class*="Salary"], '
                '[data-testid="salary"]'
            )
            salary_text = await salary_el.inner_text() if salary_el else ""
            salary_min, salary_max, currency = self._parse_salary(salary_text)

            link_el = await card.query_selector('a[href*="/opportunities/jobs/"]')
            if not link_el:
                link_el = await card.query_selector('a')

            job_url = ""
            external_id = ""

            if link_el:
                href = await link_el.get_attribute("href")
                if href:
                    job_url = f"https://glints.com{href}" if href.startswith("/") else href
                    id_match = re.search(r'/([a-f0-9-]{36})', href)
                    if id_match:
                        external_id = id_match.group(1)
                    else:
                        external_id = f"{title[:30]}-{company[:20]}".lower().replace(" ", "-")

            if not job_url:
                return None

            return JobData(
                title=title,
                company=company,
                location=location,
                url=job_url,
                external_id=external_id,
                salary_min=salary_min,
                salary_max=salary_max,
                salary_currency=currency,
            )

        except Exception as e:
            self.logger.debug(f"[Glints] Error parse card detail: {e}")
            return None

    async def _fallback_parse(self, page: Page) -> list[JobData]:
        jobs = []
        try:
            links = await page.query_selector_all('a[href*="/opportunities/jobs/"]')
            seen_hrefs = set()

            for link in links[:20]:
                href = await link.get_attribute("href")
                if not href or href in seen_hrefs:
                    continue
                seen_hrefs.add(href)

                if "/explore" in href or "/search" in href:
                    continue

                job_url = f"https://glints.com{href}" if href.startswith("/") else href
                title = self._clean_text(await link.inner_text())

                if not title or len(title) < 3:
                    continue

                id_match = re.search(r'/([a-f0-9-]{36})', href)
                external_id = id_match.group(1) if id_match else href[-20:]

                jobs.append(JobData(
                    title=title,
                    company="Unknown",
                    url=job_url,
                    external_id=external_id,
                ))

        except Exception as e:
            self.logger.error(f"[Glints] Fallback error: {e}")

        return jobs

    async def _scroll_page(self, page: Page) -> None:
        try:
            for _ in range(3):
                await page.evaluate("window.scrollBy(0, window.innerHeight)")
                await asyncio.sleep(1)
            await page.evaluate("window.scrollTo(0, 0)")
        except Exception:
            pass