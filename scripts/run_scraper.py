#!/usr/bin/env python3
"""
Script untuk test scraper secara manual.
Usage: python scripts/run_scraper.py [source] [keyword]
"""
import asyncio
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.database import AsyncSessionLocal
from app.scrapers.manager import ScraperManager


async def main():
    source = sys.argv[1] if len(sys.argv) > 1 else "glints"
    keyword = sys.argv[2] if len(sys.argv) > 2 else None
    keywords = [keyword] if keyword else None

    print(f"\n🔍 Menjalankan scraper: {source}")
    if keywords:
        print(f"   Keywords: {keywords}")
    print()

    async with AsyncSessionLocal() as session:
        manager = ScraperManager(session)

        try:
            result = await manager.run_scraper(
                source_name=source,
                keywords=keywords,
                max_jobs=10,  # Batasi 10 untuk test
            )
        except ValueError as e:
            print(f"❌ Error: {e}")
            sys.exit(1)

    print("\n" + "=" * 50)
    print("📊 HASIL SCRAPING")
    print("=" * 50)
    print(f"  Source   : {result['source']}")
    print(f"  Scraped  : {result['scraped']} jobs")
    print(f"  Inserted : {result['inserted']} jobs baru")
    print(f"  Skipped  : {result['skipped']} duplikat")

    if result['error']:
        print(f"  Error    : {result['error']}")

    print()

    if result['inserted'] > 0:
        print("✅ Jobs berhasil disimpan ke database!")
    elif result['scraped'] > 0:
        print("⚠️  Semua jobs sudah ada di database (duplikat)")
    else:
        print("⚠️  Tidak ada jobs yang ditemukan")

    print()


if __name__ == "__main__":
    asyncio.run(main())