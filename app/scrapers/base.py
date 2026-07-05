import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class JobData:
    """Struktur data standar untuk semua scraper."""
    title: str
    company: str
    url: str
    external_id: str
    location: str = ""
    job_type: str = ""
    salary_min: int | None = None
    salary_max: int | None = None
    salary_currency: str = "IDR"
    description: str = ""
    requirements: str = ""
    posted_at: datetime | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "company": self.company,
            "url": self.url,
            "external_id": self.external_id,
            "location": self.location,
            "job_type": self.job_type,
            "salary_min": self.salary_min,
            "salary_max": self.salary_max,
            "salary_currency": self.salary_currency,
            "description": self.description,
            "requirements": self.requirements,
            "posted_at": self.posted_at,
        }


class BaseScraper(ABC):
    """Abstract base class untuk semua scraper."""

    source_name: str = ""  # Harus diisi di subclass

    def __init__(self):
        self.logger = logging.getLogger(
            f"{__name__}.{self.__class__.__name__}"
        )

    @abstractmethod
    async def scrape(self, keywords: list[str], location: str = "") -> list[JobData]:
        """
        Scrape lowongan berdasarkan keywords.
        Harus diimplementasikan di setiap scraper.
        """
        pass

    def _clean_text(self, text: str) -> str:
        """Bersihkan teks dari karakter aneh."""
        if not text:
            return ""
        # Hapus whitespace berlebih
        import re
        text = re.sub(r'\s+', ' ', text).strip()
        # Bersihkan karakter non-cp1252
        cleaned = []
        for char in text:
            try:
                char.encode('cp1252')
                cleaned.append(char)
            except (UnicodeEncodeError, UnicodeDecodeError):
                cleaned.append(' ')
        return ''.join(cleaned).strip()

    def _parse_salary(self, salary_text: str) -> tuple[int | None, int | None, str]:
        """
        Parse teks salary jadi min, max, currency.
        Contoh: 'Rp 5.000.000 - Rp 10.000.000' -> (5000000, 10000000, 'IDR')
        """
        import re

        if not salary_text:
            return None, None, "IDR"

        salary_text = salary_text.replace('.', '').replace(',', '')
        currency = "IDR"

        if "usd" in salary_text.lower() or "$" in salary_text:
            currency = "USD"

        numbers = re.findall(r'\d+', salary_text)
        numbers = [int(n) for n in numbers if len(n) >= 4]  # minimal 4 digit

        if len(numbers) >= 2:
            return min(numbers), max(numbers), currency
        elif len(numbers) == 1:
            return numbers[0], None, currency

        return None, None, currency

    def log_results(self, jobs: list[JobData]) -> None:
        self.logger.info(
            f"[{self.source_name}] Berhasil scrape {len(jobs)} lowongan"
        )