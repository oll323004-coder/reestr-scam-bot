
import asyncio
import os
import sqlite3

from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart
from aiogram.types import (
    Message,
    CallbackQuery,
    ReplyKeyboardMarkup,
    KeyboardButton,
    InlineKeyboardMarkup,
    InlineKeyboardButton
)

# =========================
# НАСТРОЙКИ
# =========================

TOKEN = os.getenv("BOT_TOKEN")

ADMIN_IDS = [
    int(x.strip())
    for x in os.getenv("ADMIN_IDS", "").split(",")
    if x.strip()
]

ADMIN_CHAT_ID = os.getenv("ADMIN_CHAT_ID")

if not TOKEN:
    raise RuntimeError("Добавь BOT_TOKEN в Secrets")

if not ADMIN_IDS:
    raise RuntimeError("Добавь ADMIN_IDS в Secrets")

bot = Bot(TOKEN)
dp = Dispatcher()

# =========================
# БАЗА ДАННЫХ
# =========================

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

# =========================
# МЕНЮ
# =========================

def menu(is_admin=False):
    keyboard = [
        [KeyboardButton(text="📝 Подать жалобу")],
        [KeyboardButton(text="🔎 Проверить юзернейм")],
        [KeyboardButton(text="📋 Мои заявки")],
        [KeyboardButton(text="ℹ️ О проекте")]
    ]

    if is_admin:
        keyboard.append([
            KeyboardButton(text="🛠 Админ-панель")
        ])

    return ReplyKeyboardMarkup(
        keyboard=keyboard,
        resize_keyboard=True
    )


# =========================
# КНОПКИ МОДЕРАЦИИ
# =========================

def admin_buttons(report_id):
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✅ Принять",
                    callback_data=f"approve:{report_id}"
                )
            ],
            [
                InlineKeyboardButton(
                    text="❌ Отклонить",
                    callback_data=f"reject:{report_id}"
                )
            ],
            [
                InlineKeyboardButton(
                    text="🔄 На рассмотрении",
                    callback_data=f"review:{report_id}"
                )
            ]
        ]
    )


# =========================
# СТАРТ
# =========================

@dp.message(CommandStart())
async def start(message: Message):
    is_admin = message.from_user.id in ADMIN_IDS

    await message.answer(
        "🛡️ Добро пожаловать в Реестр скама!\n\n"
        "Здесь можно отправить жалобу на подозрительный аккаунт "
        "и проверить наличие проверенных предупреждений.\n\n"
        "Все обращения проходят ручную модерацию.",
        reply_markup=menu(is_admin)
    )


# =========================
# ПОДАЧА ЖАЛОБЫ
# =========================

@dp.message(F.text == "📝 Подать жалобу")
async def new_report(message: Message):
    users[message.from_user.id] = {
        "step": "username"
    }

    await message.answer(
        "Шаг 1/5. Введи Telegram username аккаунта:"
    )


# =========================
# ПРОВЕРКА USERNAME
# =========================

@dp.message(F.text == "🔎 Проверить юзернейм")
async def check_user_start(message: Message):
    users[message.from_user.id] = {
        "step": "check"
    }

    await message.answer(
        "Введи username для проверки, например @example:"
    )


# =========================
# МОИ ЗАЯВКИ
# =========================

@dp.message(F.text == "📋 Мои заявки")
async def my_reports(message: Message):
    rows = db.execute(
        """
        SELECT id, username, status
        FROM reports
        WHERE user_id=?
        ORDER BY id DESC
        """,
        (message.from_user.id,)
    ).fetchall()

    if not rows:
        await message.answer("У тебя пока нет заявок.")
        return

    result = "📋 Твои заявки:\n\n"

    for row in rows:
        result += (
            f"№{row[0]} — @{row[1]}\n"
            f"Статус: {row[2]}\n\n"
        )

    await message.answer(result)


# =========================
# О ПРОЕКТЕ
# =========================

@dp.message(F.text == "ℹ️ О проекте")
async def about(message: Message):
    await message.answer(
        "🛡️ Реестр скама\n\n"
        "Проект предназначен для приёма сообщений "
        "о возможном мошенничестве.\n\n"
        "Каждая заявка проверяется администрацией вручную. "
        "Само поступление жалобы не означает, что аккаунт "
        "является мошенническим."
    )


# =========================
# АДМИН-ПАНЕЛЬ
# =========================

@dp.message(F.text == "🛠 Админ-панель")
async def admin_panel(message: Message):
    if message.from_user.id not in ADMIN_IDS:
        await message.answer("⛔ Нет доступа.")
        return

    rows = db.execute(
        """
        SELECT id, username, description, status
        FROM reports
        WHERE status IN ('На проверке', 'На рассмотрении')
        ORDER BY id DESC
        """
    ).fetchall()

    if not rows:
        await message.answer(
            "📭 Новых жалоб на проверке нет."
        )
        return

    await message.answer(
        f"🛠 Заявок на проверке: {len(rows)}"
    )

    for row in rows:
        report_id, username, description, status = row

        await message.answer(
            f"🛡️ Заявка №{report_id}\n\n"
            f"Username: @{username}\n"
            f"Описание: {description}\n\n"
            f"Статус: {status}",
            reply_markup=admin_buttons(report_id)
        )


# =========================
# ОБРАБОТКА ЖАЛОБ
# =========================

@dp.message()
async def process_report(message: Message):
    uid = message.from_user.id
    data = users.get(uid)

    if not data:
        return

    step = data["step"]

    # Проверка username

    if step == "check":
        if not message.text:
            await message.answer("Введи username текстом.")
            return

        username = (
            message.text.strip()
            .lstrip("@")
            .lower()
        )

        rows = db.execute(
            """
            SELECT status
            FROM reports
            WHERE LOWER(username)=?
            AND status='Принята'
            """,
            (username,)
        ).fetchall()

        if rows:
            await message.answer(
                "⚠️ По этому username есть проверенное "
                "предупреждение в реестре."
            )
        else:
            await message.answer(
                "Записей с подтверждённым предупреждением "
                "пока нет.\n\n"
                "Это не гарантирует безопасность аккаунта."
            )

        users.pop(uid, None)
        return

    # Шаг 1

    if step == "username":
        if not message.text:
            await message.answer(
                "Введи username текстом."
            )
            return

        data["username"] = (
            message.text.strip().lstrip("@")
        )

        data["step"] = "profile"

        await message.answer(
            "Шаг 2/5. Пришли ссылку на профиль:"
        )
        return

    # Шаг 2

    if step == "profile":
        if not message.text:
            await message.answer(
                "Пришли ссылку текстом."
            )
            return

        data["profile"] = message.text.strip()
        data["step"] = "description"

        await message.answer(
            "Шаг 3/5. Опиши ситуацию:"
        )
        return

    # Шаг 3

    if step == "description":
        if not message.text or len(message.text) < 10:
            await message.answer(
                "Напиши описание подробнее "
                "(минимум 10 символов)."
            )
            return

        data["description"] = message.text
        data["step"] = "date"

        await message.answer(
            "Шаг 4/5. Укажи дату происшествия:"
        )
        return

    # Шаг 4

    if step == "date":
        if not message.text:
            await message.answer(
                "Укажи дату текстом."
            )
            return

        data["date"] = message.text
        data["step"] = "evidence"

        await message.answer(
            "Шаг 5/5. Пришли скриншот или документ "
            "с доказательствами. Если доказательств нет, "
            "напиши «нет»."
        )
        return

    # Шаг 5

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
                "Пришли фотографию, документ "
                "или напиши «нет»."
            )
            return

        cursor = db.execute(
            """
            INSERT INTO reports
            (
                user_id,
                username,
                profile,
                description,
                report_date,
                evidence_id
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                uid,
                data["username"],
                data["profile"],
                data["description"],
                data["date"],
                evidence_id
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

        # Отправка администрации

        try:
            if ADMIN_CHAT_ID:
                chat_id = int(ADMIN_CHAT_ID)

                await bot.send_message(
                    chat_id,
                    admin_text,
                    reply_markup=admin_buttons(report_id)
                )

                if evidence_id:
                    if message.photo:
                        await bot.send_photo(
                            chat_id,
                            evidence_id
                        )
                    elif message.document:
                        await bot.send_document(
                            chat_id,
                            evidence_id
                        )

            else:
                for admin_id in ADMIN_IDS:
                    await bot.send_message(
                        admin_id,
                        admin_text,
                        reply_markup=admin_buttons(report_id)
                    )

                    if evidence_id:
                        if message.photo:
                            await bot.send_photo(
                                admin_id,
                                evidence_id
                            )
                        elif message.document:
                            await bot.send_document(
                                admin_id,
                                evidence_id
                            )

        except Exception as error:
            print("Ошибка отправки администрации:", error)

            await message.answer(
                f"Заявка №{report_id} сохранена, "
                "но уведомление администрации не отправилось. "
                "Сообщи администратору."
            )

            users.pop(uid, None)
            return

        users.pop(uid, None)

        await message.answer(
            f"✅ Заявка №{report_id} отправлена администрации.\n\n"
            "Она будет проверена вручную.",
            reply_markup=menu(uid in ADMIN_IDS)
        )


# =========================
# ПРИНЯТЬ / ОТКЛОНИТЬ / РАССМОТРЕНИЕ
# =========================

@dp.callback_query(
    F.data.startswith(("approve:", "reject:", "review:"))
)
async def moderate(callback: CallbackQuery):

    if callback.from_user.id not in ADMIN_IDS:
        await callback.answer(
            "⛔ Нет доступа.",
            show_alert=True
        )
        return

    action, report_id = callback.data.split(":")
    report_id = int(report_id)

    statuses = {
        "approve": "Принята",
        "reject": "Отклонена",
        "review": "На рассмотрении"
    }

    status = statuses[action]

    row = db.execute(
        """
        SELECT user_id
        FROM reports
        WHERE id=?
        """,
        (report_id,)
    ).fetchone()

    if not row:
        await callback.answer(
            "Заявка не найдена.",
            show_alert=True
        )
        return

    db.execute(
        """
        UPDATE reports
        SET status=?
        WHERE id=?
        """,
        (status, report_id)
    )

    db.commit()

    messages = {
        "approve": (
            f"✅ Твоя заявка №{report_id} принята "
            "администрацией."
        ),
        "reject": (
            f"❌ Твоя заявка №{report_id} отклонена "
            "администрацией."
        ),
        "review": (
            f"🔄 Твоя заявка №{report_id} "
            "находится на рассмотрении."
        )
    }

    try:
        await bot.send_message(
            row[0],
            messages[action]
        )

        await callback.answer(
            f"Статус изменён: {status}"
        )

    except Exception as error:
        print("Ошибка уведомления пользователя:", error)

        await callback.answer(
            "Статус изменён, но уведомление не отправилось.",
            show_alert=True
        )

    # При принятии или отклонении кнопки убираются.
    # При рассмотрении остаются, чтобы позже можно было
    # принять или отклонить заявку.

    if action in ("approve", "reject"):
        await callback.message.edit_reply_markup(
            reply_markup=None
        )


# =========================
# ЗАПУСК
# =========================

async def main():
    print("Реестр скама запущен!")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())

