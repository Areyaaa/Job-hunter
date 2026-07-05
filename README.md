# Job Hunter

Aplikasi backend untuk **scraping lowongan kerja**, **matching kandidat berbasis CV**, dan **mengirim notifikasi** (scheduler + Telegram).

> Dibangun dengan **FastAPI**, **Playwright** (scraping), **SQLAlchemy** (DB), dan **APScheduler** (jadwal scraping & match).

## Fitur
- Scraping lowongan dari beberapa sumber (mis. Glints, Jobstreet, Kalibrr)
- Penyimpanan job ke database
- Matching kandidat terhadap lowongan (berdasarkan skor)
- Notifikasi otomatis via Telegram
- API untuk cek health & status scheduler

## Struktur Proyek
- `app/` : aplikasi FastAPI + logika DB, scraper, matcher, notifier, scheduler
- `scripts/` : script helper untuk menjalankan proses (scraper/matcher/bot)
- `alembic/` : migrasi database
- `cv/` : folder tempat menaruh CV (contoh file).
- `logs/` : log runtime (di-ignore)

## Prasyarat
- PostgreSQL
- Python 3.10+
- (Untuk scraping/browser automation) Playwright

## Setup Lokal (Docker Compose)
1. Jalankan PostgreSQL:
   ```bash
   docker compose up -d
   ```

2. Buat file environment:
   - salin `.env.example` menjadi `.env`
   - isi nilai sesuai kebutuhan 

3. Jalankan migrasi database:
   ```bash
   alembic upgrade head
   ```

4. Install dependency & jalankan server:
   ```bash
   pip install -r requirements.txt
   uvicorn app.main:app --host 0.0.0.0 --port 8000
   ```

## Environment Variables
Aplikasi memakai file `.env` (lihat `app/config.py`). Variabel yang dibutuhkan:
- `database_url`: URL koneksi PostgreSQL
- `telegram_bot_token`: token Telegram bot
- `telegram_chat_id`: chat id tujuan notifikasi
- `app_env` (opsional, default: `development`)
- `log_level` (opsional, default: `INFO`)
- `scrape_interval_hours` (opsional, default: `6`)
- `match_score_threshold` (opsional, default: `0.5`)
- `openai_api_key` (opsional, default: kosong)

## Menjalankan Scraper / Matcher Manual
Contoh (scraper):
```bash
python scripts/run_scraper.py glints
```
Atau dengan keyword:
```bash
python scripts/run_scraper.py glints "python"
```

Server menyediakan endpoint:
- `GET /health`
- `GET /scheduler/status`
- `POST /scheduler/trigger` (trigger scraping sekarang)

## Catatan Git (PENTING)
File yang **jangan** dipush ke GitHub:
- `.env` (credential)
- `cv/*.pdf` (CV pribadi)
- `logs/*.log`
- `venv/`, `__pycache__/`, dll.

Sudah ada aturan di `.gitignore` untuk menghindari itu.

## License
MIT (atau sesuaikan sesuai preferensi Anda)

