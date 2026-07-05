import logging
from telegram import Bot, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.request import HTTPXRequest
from app.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()


def _make_bot() -> Bot:
    request = HTTPXRequest(
        connection_pool_size=4,
        read_timeout=60,
        write_timeout=60,
        connect_timeout=60,
    )
    return Bot(token=settings.telegram_bot_token, request=request)


def _format_salary(salary_min, salary_max, currency="IDR") -> str:
    if not salary_min and not salary_max:
        return "Tidak ditampilkan"
    if salary_min and salary_max:
        return f"Rp {salary_min:,.0f} - Rp {salary_max:,.0f}".replace(",", ".")
    if salary_min:
        return f"Rp {salary_min:,.0f}+".replace(",", ".")
    return "Negotiable"


def _format_score(score: float) -> str:
    score_10 = round(score * 10, 1)
    if score_10 >= 7:
        emoji = "🟢"
    elif score_10 >= 5:
        emoji = "🟡"
    else:
        emoji = "🔴"
    return f"{emoji} {score_10}/10"


def _build_message(job: dict, match: dict) -> str:
    """Format pesan notifikasi lowongan."""
    salary = _format_salary(
        job.get("salary_min"),
        job.get("salary_max"),
        job.get("salary_currency", "IDR"),
    )
    score_str = _format_score(match["score"])
    matched = ", ".join(match.get("matched_skills", [])[:5]) or "-"
    missing = ", ".join(match.get("missing_skills", [])[:3]) or "-"

    msg = (
        f"💼 *LOWONGAN BARU*\n"
        f"{'─' * 30}\n"
        f"📌 *{job['title']}*\n"
        f"🏢 {job['company']}\n"
        f"📍 {job.get('location') or 'Tidak diketahui'}\n"
        f"💰 {salary}\n"
        f"\n"
        f"🎯 *Match Score: {score_str}*\n"
        f"✅ Skill cocok: `{matched}`\n"
        f"⚠️ Skill kurang: `{missing}`\n"
        f"\n"
        f"📝 _{match.get('notes', '')}_\n"
        f"\n"
        f"🔗 [Lihat Lowongan]({job['url']})"
    )
    return msg


def _build_keyboard(job_id: int) -> InlineKeyboardMarkup:
    """Tombol keputusan di bawah pesan."""
    keyboard = [
        [
            InlineKeyboardButton("✅ Lamar", callback_data=f"apply_{job_id}"),
            InlineKeyboardButton("💾 Simpan", callback_data=f"save_{job_id}"),
            InlineKeyboardButton("❌ Skip", callback_data=f"skip_{job_id}"),
        ]
    ]
    return InlineKeyboardMarkup(keyboard)


class NotifierService:
    def __init__(self):
        self.bot = _make_bot()
        self.chat_id = settings.telegram_chat_id

    async def send_job(self, job: dict, match: dict) -> int | None:
        """
        Kirim notifikasi satu lowongan ke Telegram.
        Return: message_id kalau berhasil, None kalau gagal.
        """
        try:
            message = _build_message(job, match)
            keyboard = _build_keyboard(job["id"])

            sent = await self.bot.send_message(
                chat_id=self.chat_id,
                text=message,
                parse_mode="Markdown",
                reply_markup=keyboard,
                disable_web_page_preview=False,
            )

            logger.info(f"Notif terkirim: job_id={job['id']} msg_id={sent.message_id}")
            return sent.message_id

        except Exception as e:
            logger.error(f"Gagal kirim notif job_id={job['id']}: {e}")
            return None

    async def send_summary(self, total_scraped: int, total_matched: int, total_sent: int) -> None:
        """Kirim ringkasan hasil scraping."""
        try:
            msg = (
                f"📊 *RINGKASAN SCRAPING*\n"
                f"{'─' * 25}\n"
                f"🔍 Jobs ditemukan : {total_scraped}\n"
                f"🎯 Jobs cocok     : {total_matched}\n"
                f"📨 Notif terkirim : {total_sent}\n"
            )
            await self.bot.send_message(
                chat_id=self.chat_id,
                text=msg,
                parse_mode="Markdown",
            )
        except Exception as e:
            logger.error(f"Gagal kirim summary: {e}")

    async def send_text(self, text: str) -> None:
        """Kirim pesan teks biasa."""
        try:
            await self.bot.send_message(
                chat_id=self.chat_id,
                text=text,
                parse_mode="Markdown",
            )
        except Exception as e:
            logger.error(f"Gagal kirim text: {e}")