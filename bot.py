import logging
import sqlite3
from datetime import datetime, timedelta
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    CallbackQueryHandler, ContextTypes, filters
)
import speech_recognition as sr
import os
import re

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)
logger = logging.getLogger(__name__)

DB_FILE = "expenses.db"

SQL_CREATE_TABLE = """
    CREATE TABLE IF NOT EXISTS expenses (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        amount REAL,
        category TEXT,
        description TEXT,
        date TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
"""

def init_db():
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute(SQL_CREATE_TABLE)
    conn.commit()
    conn.close()

def add_expense(user_id, amount, category, description, date):
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    sql = "INSERT INTO expenses (user_id, amount, category, description, date) VALUES (?, ?, ?, ?, ?)"
    c.execute(sql, (user_id, amount, category, description, date))
    conn.commit()
    conn.close()

def get_daily_report(user_id, date):
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute(
        "SELECT category, amount, description FROM expenses WHERE user_id = ? AND date = ? ORDER BY created_at DESC",
        (user_id, date)
    )
    results = c.fetchall()
    c.execute("SELECT SUM(amount) FROM expenses WHERE user_id = ? AND date = ?", (user_id, date))
    total = c.fetchone()[0] or 0
    conn.close()
    return results, total

def get_weekly_report(user_id):
    today = datetime.now().date()
    week_start = today - timedelta(days=today.weekday())
    week_end = week_start + timedelta(days=6)
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute(
        "SELECT date, category, amount, description FROM expenses WHERE user_id = ? AND date >= ? AND date <= ? ORDER BY date DESC, created_at DESC",
        (user_id, week_start.isoformat(), week_end.isoformat())
    )
    results = c.fetchall()
    c.execute("SELECT SUM(amount) FROM expenses WHERE user_id = ? AND date >= ? AND date <= ?", (user_id, week_start.isoformat(), week_end.isoformat()))
    total = c.fetchone()[0] or 0
    conn.close()
    return results, total, week_start, week_end

def get_monthly_report(user_id, year=None, month=None):
    if year is None or month is None:
        now = datetime.now()
        year, month = now.year, now.month
    month_start = f"{year}-{month:02d}-01"
    next_month = f"{year+1}-01-01" if month == 12 else f"{year}-{month+1:02d}-01"
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute(
        "SELECT date, category, amount, description FROM expenses WHERE user_id = ? AND date >= ? AND date < ? ORDER BY date DESC, created_at DESC",
        (user_id, month_start, next_month)
    )
    results = c.fetchall()
    c.execute("SELECT SUM(amount) FROM expenses WHERE user_id = ? AND date >= ? AND date < ?", (user_id, month_start, next_month))
    total = c.fetchone()[0] or 0
    c.execute(
        "SELECT category, SUM(amount) FROM expenses WHERE user_id = ? AND date >= ? AND date < ? GROUP BY category ORDER BY SUM(amount) DESC",
        (user_id, month_start, next_month)
    )
    categories = c.fetchall()
    conn.close()
    return results, total, categories

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    welcome_text = (
        "Salom! Men sizning xarajatlar botingizman!\n\n"
        "MEN QILA OLAMAN:\n"
        "- Matn yuboring: \"50000 taom\"\n"
        "- Ovozli xabar yuboring\n"
        "- Kunlik hisobot\n"
        "- Haftalik hisobot\n"
        "- Oylik hisobot\n\n"
        "QANDAY ISHLATISH:\n"
        "Xarajatni shunday yozing:\n"
        "- \"50000 oziq-ovqat\"\n"
        "- \"15000 transport\"\n"
        "- \"100000 kiyim\"\n\n"
        "Hisobotlar uchun tugmalardan foydalaning!"
    )
    keyboard = [
        [InlineKeyboardButton("Kunlik hisobot", callback_data="report_daily")],
        [InlineKeyboardButton("Haftalik hisobot", callback_data="report_weekly")],
        [InlineKeyboardButton("Oylik hisobot", callback_data="report_monthly")],
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    await update.message.reply_text(welcome_text, reply_markup=reply_markup)

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    help_text = (
        "YORDAM:\n\n"
        "Xarajat qo'shish:\n"
        "- \"50000 taom\" - 50000 so'm taom uchun\n"
        "- \"15000 transport\" - 15000 so'm transport\n"
        "- \"100000 kiyim-kechak\" - 100000 so'm kiyim\n\n"
        "Ovozli xabar:\n"
        "Ovozda: \"Bugun 50000 so'm nonushta\"\n\n"
        "Hisobotlar:\n"
        "- /kunlik - Bugungi xarajatlar\n"
        "- /haftalik - Haftalik xarajatlar\n"
        "- /oylik - Oylik xarajatlar\n\n"
        "Statistika:\n"
        "- /start - Bosh menyu"
    )
    await update.message.reply_text(help_text)

async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    user_id = update.message.from_user.id
    try:
        parts = text.split()
        amount = None
        category = "Boshqa"
        for i, part in enumerate(parts):
            clean_part = part.replace(",", "").replace(".", "")
            if clean_part.isdigit():
                amount = float(part.replace(",", ""))
                if i + 1 < len(parts):
                    category = " ".join(parts[i+1:])
                break
        if amount is None:
            numbers = re.findall(r"\d+[.,]?\d*", text)
            if numbers:
                amount = float(numbers[0].replace(",", ""))
                category = re.sub(r"\d+[.,]?\d*", "", text).strip()
        if amount and amount > 0:
            today = datetime.now().date().isoformat()
            add_expense(user_id, amount, category, "", today)
            await update.message.reply_text(
                f"Saqlandi!\nSumma: {amount:,.0f} so'm\nKategoriya: {category}\nSana: {today}"
            )
        else:
            await update.message.reply_text(
                "Xarajatni tushunmadim.\nMisol: \"50000 taom\" yoki \"15000 transport\""
            )
    except Exception as e:
        logger.error(f"Error parsing expense: {e}")
        await update.message.reply_text(
            "Xatolik yuz berdi. Iltimos, shunday yozing:\n\"50000 taom\" yoki \"15000 transport\""
        )

async def handle_voice(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.message.from_user.id
    await update.message.reply_text("Ovozingizni qayta ishlayapman...")
    try:
        voice_file = await update.message.voice.get_file()
        voice_path = f"voice_{user_id}_{datetime.now().timestamp()}.ogg"
        await voice_file.download_to_drive(voice_path)
        wav_path = voice_path.replace(".ogg", ".wav")
        os.system(f"ffmpeg -i {voice_path} {wav_path} -y 2>/dev/null")
        recognizer = sr.Recognizer()
        with sr.AudioFile(wav_path) as source:
            audio = recognizer.record(source)
        text = recognizer.recognize_google(audio, language="uz-UZ")
        os.remove(voice_path)
        if os.path.exists(wav_path):
            os.remove(wav_path)
        await update.message.reply_text(f"Tushundim: \"{text}\"\nXarajatni saqlayapman...")
        parts = text.split()
        amount = None
        category = "Boshqa"
        for i, part in enumerate(parts):
            clean_part = part.replace(",", "").replace(".", "")
            if clean_part.isdigit():
                amount = float(part.replace(",", ""))
                if i + 1 < len(parts):
                    category = " ".join(parts[i+1:])
                break
        if amount and amount > 0:
            today = datetime.now().date().isoformat()
            add_expense(user_id, amount, category, "", today)
            await update.message.reply_text(
                f"Ovozdan saqlandi!\nSumma: {amount:,.0f} so'm\nKategoriya: {category}\nSana: {today}"
            )
        else:
            await update.message.reply_text(
                f"Ovozdan xarajatni tushunmadim.\nTushungan matn: \"{text}\"\nIltimos, aniqroq ayting: \"50000 taom\""
            )
    except Exception as e:
        logger.error(f"Voice processing error: {e}")
        await update.message.reply_text("Ovozni qayta ishlab bo'lmadi. Iltimos, matn orqali yuboring.")

async def daily_report(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.message.from_user.id
    today = datetime.now().date().isoformat()
    results, total = get_daily_report(user_id, today)
    if not results:
        await update.message.reply_text("Bugun xarajat yo'q!")
        return
    text = f"KUNLIK HISOBOT\n{today}\n{'='*30}\n\n"
    for category, amount, description in results:
        text += f"{amount:,.0f} so'm | {category}\n"
    text += f"\n{'='*30}\nJAMI: {total:,.0f} so'm"
    await update.message.reply_text(text)

async def weekly_report(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.message.from_user.id
    results, total, week_start, week_end = get_weekly_report(user_id)
    if not results:
        await update.message.reply_text("Haftalik xarajat yo'q!")
        return
    text = f"HAFTALIK HISOBOT\n{week_start} - {week_end}\n{'='*30}\n\n"
    current_date = None
    for date, category, amount, description in results:
        if date != current_date:
            text += f"\n{date}\n"
            current_date = date
        text += f"  {amount:,.0f} so'm | {category}\n"
    text += f"\n{'='*30}\nJAMI: {total:,.0f} so'm"
    await update.message.reply_text(text)

async def monthly_report(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.message.from_user.id
    results, total, categories = get_monthly_report(user_id)
    if not results:
        await update.message.reply_text("Oylik xarajat yo'q!")
        return
    now = datetime.now()
    text = f"OYLIK HISOBOT\n{now.year}-{now.month:02d}\n{'='*30}\n\n"
    text += "KATEGORIYALAR BO'YICHA:\n"
    for category, cat_total in categories:
        percentage = (cat_total / total * 100) if total > 0 else 0
        text += f"  {category}: {cat_total:,.0f} so'm ({percentage:.1f}%)\n"
    text += f"\n{'='*30}\n\nKUNLAR BO'YICHA:\n"
    current_date = None
    for date, category, amount, description in results:
        if date != current_date:
            text += f"\n{date}\n"
            current_date = date
        text += f"  {amount:,.0f} so'm | {category}\n"
    text += f"\n{'='*30}\nJAMI: {total:,.0f} so'm"
    await update.message.reply_text(text)

async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = query.from_user.id

    if query.data == "report_daily":
        today = datetime.now().date().isoformat()
        results, total = get_daily_report(user_id, today)
        if not results:
            await query.edit_message_text("Bugun xarajat yo'q!")
            return
        text = f"KUNLIK HISOBOT\n{today}\n{'='*30}\n\n"
        for category, amount, description in results:
            text += f"{amount:,.0f} so'm | {category}\n"
        text += f"\n{'='*30}\nJAMI: {total:,.0f} so'm"
        await query.edit_message_text(text)

    elif query.data == "report_weekly":
        results, total, week_start, week_end = get_weekly_report(user_id)
        if not results:
            await query.edit_message_text("Haftalik xarajat yo'q!")
            return
        text = f"HAFTALIK HISOBOT\n{week_start} - {week_end}\n{'='*30}\n\n"
        current_date = None
        for date, category, amount, description in results:
            if date != current_date:
                text += f"\n{date}\n"
                current_date = date
            text += f"  {amount:,.0f} so'm | {category}\n"
        text += f"\n{'='*30}\nJAMI: {total:,.0f} so'm"
        await query.edit_message_text(text)

    elif query.data == "report_monthly":
        results, total, categories = get_monthly_report(user_id)
        if not results:
            await query.edit_message_text("Oylik xarajat yo'q!")
            return
        now = datetime.now()
        text = f"OYLIK HISOBOT\n{now.year}-{now.month:02d}\n{'='*30}\n\n"
        text += "KATEGORIYALAR BO'YICHA:\n"
        for category, cat_total in categories:
            percentage = (cat_total / total * 100) if total > 0 else 0
            text += f"  {category}: {cat_total:,.0f} so'm ({percentage:.1f}%)\n"
        text += f"\n{'='*30}\n\nKUNLAR BO'YICHA:\n"
        current_date = None
        for date, category, amount, description in results:
            if date != current_date:
                text += f"\n{date}\n"
                current_date = date
            text += f"  {amount:,.0f} so'm | {category}\n"
        text += f"\n{'='*30}\nJAMI: {total:,.0f} so'm"
        await query.edit_message_text(text)

def main():
    init_db()
    TOKEN = "8262913505:AAFLZ0zBb5kX-0A1EdhbC3dR0AMaelnyqLM"
    application = Application.builder().token(TOKEN).build()
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("kunlik", daily_report))
    application.add_handler(CommandHandler("haftalik", weekly_report))
    application.add_handler(CommandHandler("oylik", monthly_report))
    application.add_handler(CallbackQueryHandler(button_handler))
    application.add_handler(MessageHandler(filters.VOICE, handle_voice))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
    print("Bot ishga tushdi!")
    application.run_polling()

if __name__ == "__main__":
    main()