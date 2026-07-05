import re
import logging
from typing import Any

logger = logging.getLogger(__name__)

# Bobot untuk setiap komponen score
WEIGHTS = {
    "skill_match": 0.60,      # 60% — skill adalah faktor terpenting
    "title_match": 0.25,      # 25% — kesesuaian judul posisi
    "location_match": 0.15,   # 15% — lokasi (remote lebih disukai)
}

# Alias skill — "js" sama dengan "javascript"
SKILL_ALIASES = {
    "js": "javascript",
    "ts": "typescript",
    "node": "node.js",
    "nodejs": "node.js",
    "react": "react.js",
    "vue": "vue.js",
    "postgres": "postgresql",
    "postgre": "postgresql",
    "mongo": "mongodb",
    "k8s": "kubernetes",
    "tf": "tensorflow",
    "py": "python",
}

# Skill yang sering muncul di job desc tapi tidak selalu di CV
COMMON_SKILLS = {
    "git", "github", "gitlab", "linux", "rest api", "json", "html", "css",
}

# Title keywords mapping ke kategori
TITLE_CATEGORIES = {
    "frontend": [
        "frontend", "front-end", "front end", "ui developer",
        "react developer", "vue developer", "angular developer",
        "web developer", "ui engineer",
    ],
    "fullstack": [
        "fullstack", "full-stack", "full stack", "software engineer",
        "software developer", "web engineer",
    ],
    "backend": [
        "backend", "back-end", "back end", "python developer",
        "api developer", "server side", "flask developer", "django developer",
    ],
    "mobile": [
        "mobile developer", "android developer", "ios developer",
        "react native", "flutter developer",
    ],
    "web3": [
        "web3", "blockchain", "solidity", "smart contract",
        "defi developer", "crypto developer",
    ],
    "data": [
        "data engineer", "data scientist", "machine learning",
        "nlp engineer", "ai engineer", "data analyst",
    ],
}


class MatcherEngine:
    """
    Rule-based matching engine.
    Membandingkan profil kandidat dengan lowongan kerja.
    Tidak butuh API AI — deterministik dan gratis.
    """

    def __init__(self, profile: dict[str, Any]):
        """
        profile: dict dari CandidateProfile
        {
            skills: [...],
            keywords: [...],
            experience: [...],
            education: [...],
        }
        """
        self.profile_skills = self._normalize_skills(profile.get("skills", []))
        self.profile_keywords = set(k.lower() for k in profile.get("keywords", []))
        self.experience = profile.get("experience", [])
        self.education = profile.get("education", [])

        # Gabungkan semua skill + keywords untuk matching
        self.all_profile_terms = self.profile_skills | self.profile_keywords | COMMON_SKILLS

        # Deteksi kategori kandidat dari skills
        self.candidate_categories = self._detect_candidate_categories()

        logger.info(
            f"MatcherEngine initialized — "
            f"skills: {len(self.profile_skills)}, "
            f"categories: {self.candidate_categories}"
        )

    def _normalize_skills(self, skills: list[str]) -> set[str]:
        """Normalisasi skills — lowercase + resolve alias."""
        normalized = set()
        for skill in skills:
            skill_lower = skill.lower().strip()
            # Resolve alias
            resolved = SKILL_ALIASES.get(skill_lower, skill_lower)
            normalized.add(resolved)
            # Tambahkan versi tanpa titik (react.js -> reactjs)
            normalized.add(resolved.replace(".", ""))
            normalized.add(resolved.replace(".js", ""))
        return normalized

    def _detect_candidate_categories(self) -> set[str]:
        """Deteksi kategori kandidat berdasarkan skills."""
        categories = set()
        for category, keywords in TITLE_CATEGORIES.items():
            for kw in keywords:
                if any(kw in skill for skill in self.all_profile_terms):
                    categories.add(category)
                    break
        # Default: jika ada react/vue/html/css -> frontend
        if {"react", "vue", "html", "css"} & self.profile_skills:
            categories.add("frontend")
        if {"python", "flask", "django"} & self.profile_skills:
            categories.add("backend")
        return categories or {"fullstack"}

    def _extract_skills_from_text(self, text: str) -> set[str]:
        """Ekstrak skill mentions dari teks job description."""
        if not text:
            return set()

        text_lower = text.lower()
        found = set()

        # List skill yang perlu dicari
        all_skills = list(self.profile_skills) + list(SKILL_ALIASES.values())

        for skill in all_skills:
            pattern = r'\b' + re.escape(skill) + r'\b'
            if re.search(pattern, text_lower):
                found.add(skill)

        return found

    def _score_skill_match(self, job_text: str) -> tuple[float, list[str], list[str]]:
        """
        Hitung score kecocokan skill.
        Return: (score, matched_skills, missing_skills)
        """
        if not job_text:
            return 0.5, [], []

        job_skills = self._extract_skills_from_text(job_text)

        if not job_skills:
            # Tidak ada skill spesifik di job desc -> score moderat
            return 0.4, [], []

        # Skills yang cocok
        matched = job_skills & self.all_profile_terms
        # Skills di job desc yang tidak ada di profil
        missing = job_skills - self.all_profile_terms

        if not job_skills:
            return 0.4, [], []

        score = len(matched) / len(job_skills)

        # Bonus: jika banyak skill yang cocok
        if score >= 0.8:
            score = min(1.0, score + 0.1)

        return (
            round(score, 3),
            sorted(matched),
            sorted(missing),
        )

    def _score_title_match(self, job_title: str) -> float:
        """Hitung kecocokan judul posisi dengan kategori kandidat."""
        if not job_title:
            return 0.3

        title_lower = job_title.lower()
        best_score = 0.0

        for category, keywords in TITLE_CATEGORIES.items():
            for kw in keywords:
                if kw in title_lower:
                    # Apakah kategori ini relevan untuk kandidat?
                    if category in self.candidate_categories:
                        best_score = max(best_score, 1.0)
                    else:
                        best_score = max(best_score, 0.3)
                    break

        # Cek keyword langsung di title
        for term in self.all_profile_terms:
            if len(term) > 2 and term in title_lower:
                best_score = max(best_score, 0.7)

        return round(best_score, 3)

    def _score_location_match(self, location: str) -> float:
        """
        Hitung kecocokan lokasi.
        Remote = perfect, Indonesia = good, luar negeri = rendah.
        """
        if not location:
            return 0.5

        location_lower = location.lower()

        # Remote adalah yang terbaik
        if any(kw in location_lower for kw in ["remote", "wfh", "work from home", "hybrid"]):
            return 1.0

        # Indonesia tapi bukan kota tertentu
        if "indonesia" in location_lower:
            return 0.8

        # Kota-kota besar Indonesia
        indonesian_cities = [
            "jakarta", "surabaya", "bandung", "medan", "semarang",
            "yogyakarta", "bali", "denpasar", "makassar", "palembang",
            "ponorogo", "malang", "solo", "bekasi", "tangerang",
        ]
        if any(city in location_lower for city in indonesian_cities):
            return 0.7

        # Jawa Timur / Jawa Tengah dll
        if any(kw in location_lower for kw in ["jawa", "kalimantan", "sulawesi"]):
            return 0.7

        return 0.5

    def _generate_notes(
        self,
        score: float,
        matched_skills: list[str],
        missing_skills: list[str],
        title_score: float,
    ) -> str:
        """Generate ringkasan human-readable kenapa job ini cocok/tidak."""
        notes = []

        # Overall assessment
        if score >= 0.8:
            notes.append("Sangat cocok dengan profil kamu.")
        elif score >= 0.6:
            notes.append("Cukup cocok, layak dipertimbangkan.")
        elif score >= 0.4:
            notes.append("Kurang cocok, tapi masih bisa dicoba.")
        else:
            notes.append("Kurang sesuai dengan profil kamu.")

        # Skills
        if matched_skills:
            skills_str = ", ".join(matched_skills[:5])
            if len(matched_skills) > 5:
                skills_str += f" +{len(matched_skills)-5} lainnya"
            notes.append(f"Skill cocok: {skills_str}.")

        if missing_skills:
            missing_str = ", ".join(missing_skills[:3])
            notes.append(f"Skill kurang: {missing_str}.")

        if title_score >= 0.8:
            notes.append("Posisi sesuai kategori kamu.")

        return " ".join(notes)

    def match(self, job: dict[str, Any]) -> dict[str, Any]:
        """
        Match satu job dengan profil kandidat.

        job: dict dari model Job
        {
            id, title, company, location,
            description, requirements, ...
        }

        Return: {
            score, matched_skills, missing_skills, notes
        }
        """
        # Gabungkan semua teks dari job
        job_text = " ".join(filter(None, [
            job.get("title", ""),
            job.get("description", ""),
            job.get("requirements", ""),
        ]))

        # Hitung komponen score
        skill_score, matched_skills, missing_skills = self._score_skill_match(job_text)
        title_score = self._score_title_match(job.get("title", ""))
        location_score = self._score_location_match(job.get("location", ""))

        # Weighted total score
        total_score = (
            skill_score * WEIGHTS["skill_match"] +
            title_score * WEIGHTS["title_match"] +
            location_score * WEIGHTS["location_match"]
        )
        total_score = round(min(1.0, total_score), 3)

        notes = self._generate_notes(
            total_score, matched_skills, missing_skills, title_score
        )

        return {
            "score": total_score,
            "matched_skills": matched_skills,
            "missing_skills": missing_skills,
            "notes": notes,
            "breakdown": {
                "skill_score": skill_score,
                "title_score": title_score,
                "location_score": location_score,
            }
        }

    def match_many(
        self,
        jobs: list[dict[str, Any]],
        threshold: float = 0.0,
    ) -> list[dict[str, Any]]:
        """
        Match banyak jobs sekaligus.
        Return list jobs yang sudah ada score-nya, sorted by score DESC.
        """
        results = []
        for job in jobs:
            match_result = self.match(job)
            if match_result["score"] >= threshold:
                results.append({**job, **match_result})

        # Sort by score tertinggi
        results.sort(key=lambda x: x["score"], reverse=True)
        return results