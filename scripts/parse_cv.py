import asyncio
import sys
import os
import json

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import select
from app.database import AsyncSessionLocal
from app.models.profile import CandidateProfile
from app.services.cv_parser import CVParser


async def save_profile(parsed: dict) -> CandidateProfile:
    """Simpan atau update profil di database."""
    async with AsyncSessionLocal() as session:
        # Cek apakah sudah ada profil
        result = await session.execute(
            select(CandidateProfile).order_by(CandidateProfile.id.desc()).limit(1)
        )
        profile = result.scalar_one_or_none()

        if profile:
            # Update existing
            profile.raw_text = parsed["raw_text"]
            profile.skills = parsed["skills"]
            profile.education = parsed["education"]
            profile.experience = parsed["experience"]
            profile.keywords = parsed["keywords"]
            print(f"✅ Update profil existing (id={profile.id})")
        else:
            # Buat baru
            profile = CandidateProfile(
                raw_text=parsed["raw_text"],
                skills=parsed["skills"],
                education=parsed["education"],
                experience=parsed["experience"],
                keywords=parsed["keywords"],
            )
            session.add(profile)
            print("✅ Membuat profil baru")

        await session.commit()
        await session.refresh(profile)
        return profile


async def main():
    if len(sys.argv) < 2:
        print("Usage: python scripts/parse_cv.py <path_ke_cv.pdf>")
        print("Contoh: python scripts/parse_cv.py cv/mycv.pdf")
        sys.exit(1)

    pdf_path = sys.argv[1]
    print(f"\n📄 Parsing CV: {pdf_path}\n")

    # Parse CV
    try:
        parser = CVParser(pdf_path)
        parsed = parser.parse()
        if parsed is None:
            print("❌ Error: parse() mengembalikan None")
            sys.exit(1)
    except FileNotFoundError as e:
        print(f"❌ FileNotFoundError: {e}")
        sys.exit(1)
    except Exception as e:
        import traceback
        print(f"❌ Error saat parsing: {e}")
        traceback.print_exc()
        sys.exit(1)

    # Tampilkan hasil
    print("=" * 60)
    print("📊 HASIL PARSING")
    print("=" * 60)

    print(f"\n🛠️  SKILLS ({len(parsed['skills'])}):")
    for skill in parsed["skills"]:
        print(f"   • {skill}")

    print(f"\n🎓 PENDIDIKAN ({len(parsed['education'])}):")
    for edu in parsed["education"]:
        print(f"   • {edu.get('institution', '-')}")
        if edu.get('degree'):
            print(f"     Degree: {edu['degree']}")
        if edu.get('year'):
            print(f"     Tahun: {edu['year']}")

    print(f"\n💼 PENGALAMAN ({len(parsed['experience'])}):")
    for exp in parsed["experience"]:
        print(f"   • {exp.get('title', '-')} @ {exp.get('company', '-')}")
        if exp.get('period'):
            print(f"     Periode: {exp['period']}")

    print(f"\n🔑 KEYWORDS ({len(parsed['keywords'])}):")
    print(f"   {', '.join(parsed['keywords'][:20])}")
    if len(parsed['keywords']) > 20:
        print(f"   ... dan {len(parsed['keywords']) - 20} lainnya")

    print("\n" + "=" * 60)

    # Simpan ke database
    print("\n💾 Menyimpan ke database...")
    profile = await save_profile(parsed)

    print(f"\n✅ Profil tersimpan! (id={profile.id})")
    print(f"   Skills: {len(profile.skills)}")
    print(f"   Keywords: {len(profile.keywords)}")
    print("\n🎉 CV parsing selesai!")


if __name__ == "__main__":
    asyncio.run(main())