import re
import logging
from pathlib import Path
from typing import Any

import fitz  # PyMuPDF

logger = logging.getLogger(__name__)

# ── Skill keywords yang akan dicari di CV ──────────────────────────────────
SKILL_KEYWORDS = [
    # Languages
    "python", "javascript", "typescript", "java", "kotlin", "swift",
    "go", "golang", "rust", "c++", "c#", "php", "ruby", "scala",
    # Frontend
    "react", "react.js", "vue", "vue.js", "angular", "next.js", "nuxt",
    "html", "css", "tailwind", "bootstrap", "sass", "webpack", "vite",
    # Backend
    "fastapi", "django", "flask", "express", "node.js", "nodejs",
    "spring", "laravel", "rails",
    # Database
    "postgresql", "mysql", "mongodb", "redis", "sqlite", "supabase",
    "elasticsearch", "dynamodb",
    # DevOps & Tools
    "docker", "kubernetes", "git", "github", "gitlab", "ci/cd",
    "linux", "nginx", "aws", "gcp", "azure", "vercel",
    # Web3
    "solidity", "web3", "blockchain", "ethereum", "sui", "move",
    "hardhat", "wagmi", "viem", "ethers.js",
    # Data & AI
    "machine learning", "deep learning", "nlp", "tensorflow", "pytorch",
    "pandas", "numpy", "scikit-learn", "openai",
    # Mobile
    "react native", "flutter", "android", "ios",
    # Others
    "rest api", "graphql", "microservices", "agile", "scrum",
    "figma", "postman", "jira",
]

# ── Pattern untuk ekstraksi ────────────────────────────────────────────────
EDUCATION_KEYWORDS = [
    "universitas", "university", "institut", "institute", "college",
    "sekolah tinggi", "stmik", "politeknik", "akademi",
    "s1", "s2", "s3", "d3", "d4", "bachelor", "master", "doctor",
    "sarjana", "magister", "diploma",
]

EXPERIENCE_KEYWORDS = [
    "experience", "pengalaman", "work", "kerja", "employment",
    "career", "karir", "position", "jabatan",
]

SECTION_HEADERS = [
    "education", "pendidikan", "experience", "pengalaman", "skills",
    "keahlian", "projects", "proyek", "certifications", "sertifikasi",
    "summary", "ringkasan", "objective", "profile", "profil",
    "achievements", "prestasi", "organizations", "organisasi",
]


class CVParser:
    def __init__(self, pdf_path: str | Path):
        self.pdf_path = Path(pdf_path)
        if not self.pdf_path.exists():
            raise FileNotFoundError(f"CV tidak ditemukan: {pdf_path}")

    def extract_text(self) -> str:
        """Ekstrak semua teks dari PDF."""
        text = ""
        try:
            with fitz.open(str(self.pdf_path)) as doc:
                for page in doc:
                    text += page.get_text("text") + "\n"
            logger.info(f"Berhasil ekstrak {len(text)} karakter dari {self.pdf_path.name}")
        except Exception as e:
            logger.error(f"Gagal membaca PDF: {e}")
            raise

        # Bersihkan karakter yang tidak bisa disimpan ke PostgreSQL WIN1252
        text = self._clean_text(text)
        return text

    def _clean_text(self, text: str) -> str:
        """Bersihkan karakter special dan non-printable."""
        # Ganti bullet points unicode dengan dash biasa
        replacements = {
            '\uf0b7': '-',   # bullet point PDF
            '\uf0a7': '-',   # bullet lain
            '\u2013': '-',   # en dash
            '\u2014': '--',  # em dash
            '\u2018': "'",   # left single quote
            '\u2019': "'",   # right single quote
            '\u201c': '"',   # left double quote
            '\u201d': '"',   # right double quote
            '\u00a0': ' ',   # non-breaking space
            '\u2022': '-',   # bullet •
        }
        for char, replacement in replacements.items():
            text = text.replace(char, replacement)

        # Filter karakter yang tidak bisa di-encode WIN1252
        cleaned = []
        for char in text:
            try:
                char.encode('cp1252')
                cleaned.append(char)
            except (UnicodeEncodeError, UnicodeDecodeError):
                cleaned.append(' ')

        return ''.join(cleaned)

    def extract_skills(self, text: str) -> list[str]:
        """Cari skill keywords di teks CV."""
        text_lower = text.lower()
        found_skills = []

        for skill in SKILL_KEYWORDS:
            # Word boundary check sederhana
            pattern = r'\b' + re.escape(skill.lower()) + r'\b'
            if re.search(pattern, text_lower):
                # Simpan dengan kapitalisasi yang proper
                found_skills.append(skill)

        # Deduplicate & sort
        found_skills = sorted(set(found_skills))
        logger.info(f"Ditemukan {len(found_skills)} skills: {found_skills}")
        return found_skills

    def extract_education(self, text: str) -> list[dict[str, Any]]:
        """Ekstrak informasi pendidikan."""
        education = []
        lines = text.split('\n')

        # Cari section pendidikan
        in_education_section = False
        education_lines = []

        for line in lines:
            line_lower = line.lower().strip()

            # Detect masuk section pendidikan
            if any(kw in line_lower for kw in ["education", "pendidikan", "riwayat pendidikan"]):
                in_education_section = True
                continue

            # Detect keluar section (masuk section lain)
            if in_education_section and line_lower and any(
                kw in line_lower for kw in SECTION_HEADERS
                if kw not in ["education", "pendidikan"]
            ):
                in_education_section = False

            if in_education_section and line.strip():
                education_lines.append(line.strip())

        # Parse education lines
        current_edu = {}
        for line in education_lines:
            line_lower = line.lower()

            # Detect nama institusi
            if any(kw in line_lower for kw in EDUCATION_KEYWORDS):
                if current_edu:
                    education.append(current_edu)
                current_edu = {"institution": line.strip(), "degree": "", "year": ""}

            # Detect tahun (4 digit)
            year_match = re.search(r'\b(19|20)\d{2}\b', line)
            if year_match and current_edu:
                current_edu["year"] = year_match.group()

            # Detect degree
            degree_patterns = ["s1", "s2", "s3", "d3", "d4", "bachelor", "master",
                              "sarjana", "magister", "diploma", "informatika",
                              "teknik", "komputer", "sistem informasi"]
            if any(dp in line_lower for dp in degree_patterns) and current_edu:
                if not current_edu.get("degree"):
                    current_edu["degree"] = line.strip()

        if current_edu:
            education.append(current_edu)

        # Fallback: kalau tidak ketemu section, cari langsung dari teks
        if not education:
            for line in lines:
                line_lower = line.lower()
                if any(kw in line_lower for kw in ["universitas", "university", "institut"]):
                    year_match = re.search(r'\b(19|20)\d{2}\b', line)
                    education.append({
                        "institution": line.strip(),
                        "degree": "",
                        "year": year_match.group() if year_match else "",
                    })

        logger.info(f"Ditemukan {len(education)} entri pendidikan")
        return education

    def extract_experience(self, text: str) -> list[dict[str, Any]]:
        """Ekstrak pengalaman kerja."""
        experience = []
        lines = text.split('\n')

        in_experience_section = False
        experience_lines = []

        for line in lines:
            line_lower = line.lower().strip()

            if any(kw in line_lower for kw in ["experience", "pengalaman kerja", "work experience", "riwayat kerja"]):
                in_experience_section = True
                continue

            if in_experience_section and line_lower and any(
                kw in line_lower for kw in SECTION_HEADERS
                if kw not in ["experience", "pengalaman"]
            ):
                in_experience_section = False

            if in_experience_section and line.strip():
                experience_lines.append(line.strip())

        # Parse experience entries
        current_exp = {}
        for line in experience_lines:
            # Detect tahun/periode (contoh: 2022 - 2024, Jan 2022 - Present)
            period_pattern = r'((?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec|januari|februari|maret|april|mei|juni|juli|agustus|september|oktober|november|desember)?\s*\d{4})\s*[-–]\s*((?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec|januari|februari|maret|april|mei|juni|juli|agustus|september|oktober|november|desember)?\s*(?:\d{4}|present|sekarang|now))'
            period_match = re.search(period_pattern, line.lower())

            if period_match:
                if current_exp:
                    experience.append(current_exp)
                current_exp = {
                    "title": "",
                    "company": "",
                    "period": line.strip(),
                    "description": "",
                }
            elif current_exp:
                # Baris pertama setelah periode biasanya title/company
                if not current_exp["title"]:
                    current_exp["title"] = line.strip()
                elif not current_exp["company"]:
                    current_exp["company"] = line.strip()
                else:
                    current_exp["description"] += line.strip() + " "

        if current_exp:
            experience.append(current_exp)

        logger.info(f"Ditemukan {len(experience)} entri pengalaman")
        return experience

    def extract_keywords(self, text: str, skills: list[str]) -> list[str]:
        """Ekstrak keyword tambahan yang relevan untuk job matching."""
        keywords = set()

        # Tambahkan skills yang sudah ada
        keywords.update([s.lower() for s in skills])

        # Cari keyword umum lainnya
        extra_patterns = [
            r'\b(full.?stack|frontend|back.?end|fullstack)\b',
            r'\b(remote|hybrid|on.?site)\b',
            r'\b(freelance|contract|permanent)\b',
            r'\b(junior|mid|senior|lead|principal)\b',
            r'\b(startup|enterprise|agency)\b',
            r'\b(\d+\+?\s*(?:tahun|years?)\s*(?:pengalaman|experience)?)\b',
        ]

        text_lower = text.lower()
        for pattern in extra_patterns:
            matches = re.findall(pattern, text_lower)
            keywords.update(matches)

        # Bersihkan
        keywords = {k.strip() for k in keywords if k.strip() and len(k.strip()) > 2}

        return sorted(keywords)

    def parse(self) -> dict[str, Any]:
        """Main method: parse CV dan return semua data terstruktur."""
        logger.info(f"Mulai parsing CV: {self.pdf_path.name}")

        try:
            raw_text = self.extract_text()
        except Exception as e:
            import traceback
            print(f"❌ extract_text error: {e}")
            traceback.print_exc()
            raise

        try:
            skills = self.extract_skills(raw_text)
            education = self.extract_education(raw_text)
            experience = self.extract_experience(raw_text)
            keywords = self.extract_keywords(raw_text, skills)
        except Exception as e:
            import traceback
            print(f"❌ extract error: {e}")
            traceback.print_exc()
            raise

        result = {
            "raw_text": raw_text,
            "skills": skills,
            "education": education,
            "experience": experience,
            "keywords": keywords,
        }

        logger.info(
            f"Parsing selesai — "
            f"skills: {len(skills)}, "
            f"education: {len(education)}, "
            f"experience: {len(experience)}, "
            f"keywords: {len(keywords)}"
        )

        return result