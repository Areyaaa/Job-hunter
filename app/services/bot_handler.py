import logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    ContextTypes,
)
from telegram.request import HTTPXRequest
from sqlalchemy import select, func
from app.config import get_settings
from app.database import AsyncSessionLocal
from app.models.job import Job
from app.models.match import JobDecision, JobMatch

logger = logging.getLogger(__name__)
settings = get_settings()


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "👋 *Job Hunter Bot aktif!*\n\n"
        "Commands:\n"
        "/status — Statistik database\n"
        "/top — Top 5 jobs terbaik\n"
        "/scan — Trigger scraping manual\n"
        "/applied — Lowongan yang akan dilamar\n"
        "/saved — Lowongan yang disimpan\n"
        "/help — Bantuan\n",
        parse_mode="Markdown",
    )


async def cmd_status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    async with AsyncSessionLocal() as session:
        total_jobs = await session.execute(
            select(func.count(Job.id)).where(Job.is_active == True)
        )
        total = total_jobs.scalar()

        total_matches = await session.execute(select(func.count(JobMatch.id)))
        matches = total_matches.scalar()

        total_decisions = await session.execute(select(func.count(JobDecision.id)))
        decisions = total_decisions.scalar()

        applied = await session.execute(
            select(func.count(JobDecision.id)).where(JobDecision.decision == "apply")
        )
        applied_count = applied.scalar()

        saved = await session.execute(
            select(func.count(JobDecision.id)).where(JobDecision.decision == "saved")
        )
        saved_count = saved.scalar()

        skipped = await session.execute(
            select(func.count(JobDecision.id)).where(JobDecision.decision == "skip")
        )
        skipped_count = skipped.scalar()

    await update.message.reply_text(
        f"📊 *STATUS JOB HUNTER*\n"
        f"{'─' * 25}\n"
        f"💼 Total lowongan : {total}\n"
        f"🎯 Total matched  : {matches}\n"
        f"📋 Total keputusan: {decisions}\n"
        f"✅ Akan dilamar   : {applied_count}\n"
        f"💾 Disimpan       : {saved_count}\n"
        f"❌ Dilewati       : {skipped_count}\n",
        parse_mode="Markdown",
    )


async def cmd_top(update: Update, context: ContextTypes.DEFAULT_TYPE):
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(Job, JobMatch)
            .join(JobMatch, Job.id == JobMatch.job_id)
            .where(Job.is_active == True)
            .order_by(JobMatch.score.desc())
            .limit(5)
        )
        rows = result.all()

    if not rows:
        await update.message.reply_text("❌ Belum ada data match. Jalankan scraper dulu.")
        return

    msg = "🏆 *TOP 5 LOWONGAN TERBAIK*\n\n"
    for i, (job, match) in enumerate(rows, 1):
        score_10 = round(match.score * 10, 1)
        msg += (
            f"{i}. *{job.title}*\n"
            f"   🏢 {job.company[:30]}\n"
            f"   🎯 Score: {score_10}/10\n"
            f"   🔗 [Link]({job.url})\n\n"
        )

    await update.message.reply_text(msg, parse_mode="Markdown", disable_web_page_preview=True)


async def cmd_scan(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🔄 Memulai scraping manual...\n"
        "Proses ini butuh 2-5 menit. Kamu akan dapat notif hasilnya."
    )
    from app.scheduler import job_scrape_and_notify
    import asyncio
    asyncio.create_task(job_scrape_and_notify())


async def cmd_applied(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Lihat semua lowongan yang ditandai untuk dilamar."""
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(Job, JobDecision)
            .join(JobDecision, Job.id == JobDecision.job_id)
            .where(JobDecision.decision == "apply")
            .order_by(JobDecision.decided_at.desc())
            .limit(10)
        )
        rows = result.all()

    if not rows:
        await update.message.reply_text("📭 Belum ada lowongan yang ditandai untuk dilamar.")
        return

    msg = f"✅ *LOWONGAN YANG AKAN DILAMAR ({len(rows)})*\n\n"
    for i, (job, decision) in enumerate(rows, 1):
        msg += (
            f"{i}. *{job.title}*\n"
            f"   🏢 {job.company[:30]}\n"
            f"   🔗 [Link]({job.url})\n\n"
        )

    await update.message.reply_text(msg, parse_mode="Markdown", disable_web_page_preview=True)


async def cmd_saved(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Lihat semua lowongan yang disimpan."""
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(Job, JobDecision)
            .join(JobDecision, Job.id == JobDecision.job_id)
            .where(JobDecision.decision == "saved")
            .order_by(JobDecision.decided_at.desc())
            .limit(10)
        )
        rows = result.all()

    if not rows:
        await update.message.reply_text("📭 Belum ada lowongan yang disimpan.")
        return

    msg = f"💾 *LOWONGAN TERSIMPAN ({len(rows)})*\n\n"
    for i, (job, decision) in enumerate(rows, 1):
        msg += (
            f"{i}. *{job.title}*\n"
            f"   🏢 {job.company[:30]}\n"
            f"   🔗 [Link]({job.url})\n\n"
        )

    await update.message.reply_text(msg, parse_mode="Markdown", disable_web_page_preview=True)


async def handle_decision(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle tombol Lamar/Simpan/Skip."""
    query = update.callback_query
    await query.answer()

    data = query.data
    if data == "done":
        return

    action, job_id_str = data.split("_", 1)
    job_id = int(job_id_str)

    decision_map = {
        "apply": ("apply", "✅ Ditandai untuk dilamar!"),
        "save": ("saved", "💾 Disimpan untuk nanti."),
        "skip": ("skip", "❌ Dilewati."),
    }

    if action not in decision_map:
        return

    decision_value, response_text = decision_map[action]

    async with AsyncSessionLocal() as session:
        existing = await session.execute(
            select(JobDecision).where(JobDecision.job_id == job_id)
        )
        existing_decision = existing.scalar_one_or_none()

        if existing_decision:
            existing_decision.decision = decision_value
        else:
            new_decision = JobDecision(
                job_id=job_id,
                decision=decision_value,
            )
            session.add(new_decision)

        await session.commit()

    await query.edit_message_reply_markup(
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton(f"{response_text}", callback_data="done")]
        ])
    )

    logger.info(f"Decision saved: job_id={job_id} action={decision_value}")


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "📖 *BANTUAN JOB HUNTER BOT*\n\n"
        "Bot ini akan mengirim notifikasi lowongan yang cocok dengan CV kamu.\n\n"
        "*Commands:*\n"
        "/start — Mulai bot\n"
        "/status — Lihat statistik\n"
        "/top — Top 5 lowongan terbaik\n"
        "/scan — Trigger scraping manual\n"
        "/applied — Lowongan yang akan dilamar\n"
        "/saved — Lowongan yang disimpan\n\n"
        "*Tombol di setiap lowongan:*\n"
        "✅ Lamar — Tandai untuk dilamar\n"
        "💾 Simpan — Simpan untuk nanti\n"
        "❌ Skip — Lewati lowongan ini\n",
        parse_mode="Markdown",
    )


def build_application() -> Application:
    """Buat dan konfigurasi Telegram Application."""
    request = HTTPXRequest(
        connection_pool_size=4,
        read_timeout=60,
        write_timeout=60,
        connect_timeout=60,
    )

    app = (
        Application.builder()
        .token(settings.telegram_bot_token)
        .request(request)
        .build()
    )

    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("status", cmd_status))
    app.add_handler(CommandHandler("top", cmd_top))
    app.add_handler(CommandHandler("scan", cmd_scan))
    app.add_handler(CommandHandler("applied", cmd_applied))
    app.add_handler(CommandHandler("saved", cmd_saved))
    app.add_handler(CommandHandler("help", cmd_help))
    app.add_handler(CallbackQueryHandler(handle_decision))

    return app