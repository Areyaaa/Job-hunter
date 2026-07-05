#!/usr/bin/env python3
"""
Setup database pertama kali:
1. Buat semua tabel via Alembic
2. Seed data sumber lowongan
"""
import asyncio
import subprocess
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import select
from app.database import AsyncSessionLocal
from app.models.job import JobSource


INITIAL_SOURCES = [
    {"name": "glints", "base_url": "https://glints.com"},
    {"name": "jobstreet", "base_url": "https://www.jobstreet.co.id"},
    {"name": "linkedin", "base_url": "https://www.linkedin.com/jobs"},
    {"name": "kalibrr", "base_url": "https://www.kalibrr.com"},
]


async def seed_sources():
    async with AsyncSessionLocal() as session:
        for source_data in INITIAL_SOURCES:
            # Cek apakah sudah ada
            result = await session.execute(
                select(JobSource).where(JobSource.name == source_data["name"])
            )
            existing = result.scalar_one_or_none()

            if not existing:
                source = JobSource(**source_data)
                session.add(source)
                print(f"✅ Added source: {source_data['name']}")
            else:
                print(f"⏭️  Source already exists: {source_data['name']}")

        await session.commit()


def run_migrations():
    print("🔄 Running Alembic migrations...")
    result = subprocess.run(
        ["alembic", "upgrade", "head"],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        print("❌ Migration failed:")
        print(result.stderr)
        sys.exit(1)
    print("✅ Migrations complete")
    print(result.stdout)


async def main():
    print("🚀 Setting up Job Hunter database...\n")
    run_migrations()
    print("\n🌱 Seeding initial data...")
    await seed_sources()
    print("\n✅ Database setup complete!")


if __name__ == "__main__":
    asyncio.run(main())