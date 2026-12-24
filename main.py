
import asyncio
import os
import sqlite3

from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart
from aiogram.types import (
    Message, CallbackQuery, ReplyKeyboardMarkup,
    KeyboardButton, InlineKeyboardMarkup, InlineKeyboardButton
)

TOKEN = os.getenv("BOT_TOKEN")
ADMIN_IDS = [
    int(x) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip()
]
ADMIN_CHAT_ID = os.getenv("ADMIN_CHAT_ID")

if not TOKEN:
    raise RuntimeError("Добавь BOT_TOKEN в Secrets")

bot = Bot(TOKEN)
dp = Dispatcher()

db = sqlite3.connect("registry.db")
db.execute("""
CREATE TABLE IF NOT EXISTS reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    username TEXT,
    profile TEXT,
    description TEXT,
    report_date TEXT,
    evidence_id TEXT,
    status TEXT DEFAULT 'На проверке'
)
""")
db.commit()

users = {}

def menu():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📝 Подать жалобу")],
            [KeyboardButton(text="🔎 Проверить юзернейм")],
            [KeyboardButton(text="📋 Мои заявки")],
            [KeyboardButton(text="ℹ️ О проекте")]
        ],
        resize_keyboard=True
    )

def admin_buttons(report_id):
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(
                text="✅ Одобрить",
                callback_data=f"approve:{report_id}"
            ),
            InlineKeyboardButton(
                text="❌ Отклонить",
                callback_data=f"reject:{report_id}"
            )
        ]
    ])

@dp.message(CommandStart())
async def start(message: Message):
    await message.answer(
        "🛡️ Добро пожаловать в Реестр скама!\n\n"
        "Здесь можно отправить жалобу на подозрительный аккаунт "
        "и проверить наличие опубликованных предупреждений.",
        reply_markup=menu()
    )

@dp.message(F.text == "📝 Подать жалобу")
async def new_report(message: Message):
    users[message.from_user.id] = {"step": "username"}
    await message.answer("Шаг 1/5. Введи Telegram username аккаунта:")

@dp.message(F.text == "🔎 Проверить юзернейм")
async def check_user(message: Message):
    users[message.from_user.id] = {"step": "check"}
    await message.answer("Введи username для проверки, например @example:")

@dp.message(F.text == "📋 Мои заявки")
async def my_reports(message: Message):
    rows = db.execute(
        "SELECT id, username, status FROM reports WHERE user_id=?",
        (message.from_user.id,)
    ).fetchall()

    if not rows:
        await message.answer("У тебя пока нет заявок.")
        return

    result = "📋 Твои заявки:\n\n"
    for row in rows:
        result += f"№{row[0]} — {row[1]} — {row[2]}\n"

    await message.answer(result)

@dp.message(F.text == "ℹ️ О проекте")
async def about(message: Message):
    await message.answer(
        "🛡️ Реестр скама\n\n"
        "Проект предназначен для приёма и проверки сообщений "
        "о возможном мошенничестве.\n"
        "Все обращения проходят ручную модерацию. "
        "Непроверенные обвинения не публикуются."
    )

@dp.message()
async def process_report(message: Message):
    uid = message.from_user.id
    data = users.get(uid)

    if not data:
        return

    step = data["step"]

    if step == "check":
        username = message.text.strip().lstrip("@").lower()
        rows = db.execute(
            "SELECT status FROM reports WHERE username=?",
            (username,)
        ).fetchall()

        if rows:
            await message.answer(
                "По этому username есть записи:\n" +
                "\n".join(row[0] for row in rows)
            )
        else:
            await message.answer(
                "В базе пока нет записей об этом username. "
                "Это не гарантирует безопасность аккаунта."
            )
        users.pop(uid, None)
        return

    if step == "username":
        if not message.text:
            await message.answer("Введи username текстом.")
            return
        data["username"] = message.text.strip().lstrip("@")
        data["step"] = "profile"
        await message.answer("Шаг 2/5. Пришли ссылку на профиль:")
        return

    if step == "profile":
        if not message.text:
            await message.answer("Пришли ссылку текстом.")
            return
        data["profile"] = message.text.strip()
        data["step"] = "description"
        await message.answer("Шаг 3/5. Опиши ситуацию:")
        return

    if step == "description":
        if not message.text or len(message.text) < 10:
            await message.answer("Напиши описание подробнее (минимум 10 символов).")
            return
        data["description"] = message.text
        data["step"] = "date"
        await message.answer("Шаг 4/5. Укажи дату происшествия:")
        return

    if step == "date":
        if not message.text:
            await message.answer("Укажи дату текстом.")
            return
        data["date"] = message.text
        data["step"] = "evidence"
        await message.answer(
            "Шаг 5/5. Пришли скриншот или документ с доказательствами."
        )
        return

    if step == "evidence":
        evidence_id = None

        if message.photo:
            evidence_id = message.photo[-1].file_id
        elif message.document:
            evidence_id = message.document.file_id
        elif message.text and message.text.lower() == "нет":
            evidence_id = None
        else:
            await message.answer(
                "Пришли фотографию, документ или напиши «нет»."
            )
            return

        cursor = db.execute(
            """INSERT INTO reports
            (user_id, username, profile, description,
             report_date, evidence_id)
            VALUES (?, ?, ?, ?, ?, ?)""",
            (
                uid, data["username"], data["profile"],
                data["description"], data["date"], evidence_id
            )
        )
        db.commit()
        report_id = cursor.lastrowid

        admin_text = (
            f"🛡️ НОВАЯ ЗАЯВКА №{report_id}\n\n"
            f"Username: @{data['username']}\n"
            f"Профиль: {data['profile']}\n"
            f"Дата: {data['date']}\n"
            f"Описание: {data['description']}\n\n"
            f"Статус: На проверке"
        )

        if ADMIN_CHAT_ID:
            chat_id = int(ADMIN_CHAT_ID)
            await bot.send_message(
                chat_id, admin_text,
                reply_markup=admin_buttons(report_id)
            )
            if evidence_id:
                if message.photo:
                    await bot.send_photo(chat_id, evidence_id)
                elif message.document:
                    await bot.send_document(chat_id, evidence_id)

        users.pop(uid, None)
        await message.answer(
            f"✅ Заявка №{report_id} отправлена администрации.\n"
            "Она будет проверена вручную.",
            reply_markup=menu()
        )

@dp.callback_query(F.data.startswith(("approve:", "reject:")))
async def moderate(callback: CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS:
        await callback.answer("Нет доступа.", show_alert=True)
        return

    action, report_id = callback.data.split(":")
    status = "Одобрено администрацией" if action == "approve" else "Отклонено"

    db.execute(
        "UPDATE reports SET status=? WHERE id=?",
        (status, int(report_id))
    )
    db.commit()

    row = db.execute(
        "SELECT user_id FROM reports WHERE id=?",
        (int(report_id),)
    ).fetchone()

    if row:
        try:
            await bot.send_message(
                row[0],
                f"Результат рассмотрения заявки №{report_id}: {status}."
            )
        except Exception:
            pass

    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.answer(status)

async def main():
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
