import asyncio
import logging
import random
import sqlite3
import os
from datetime import datetime, timedelta
from dotenv import load_dotenv
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import CommandStart
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

# ================= НАСТРОЙКИ =================
load_dotenv()
TOKEN = os.getenv('BOT_TOKEN')
bot = Bot(token=TOKEN)

if not TOKEN:
    raise ValueError("⚠️ Токен бота не найден! Проверьте файл .env")

DB_NAME = 'predictions.db'
COOLDOWN_HOURS = 12
ORPHEUS_CHANNEL = 'https://t.me/orphean_testament'
TINKOFF_LINK = 'https://www.tbank.ru/cf/AgH1mYBgnGB'
CHECK_INTERVAL_MINUTES = 5

# ================= БАЗА ДАННЫХ =================
def init_db():
    """🗄️ Инициализация базы данных"""
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            last_prediction_time TEXT,
            notified INTEGER DEFAULT 0
        )
    ''')
    conn.commit()
    conn.close()

def get_user(user_id):
    """🔍 Получение данных пользователя"""
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute('SELECT last_prediction_time, notified FROM users WHERE user_id = ?', (user_id,))
    result = cursor.fetchone()
    conn.close()
    return result

def save_prediction(user_id):
    """🔥 Запись времени предсказания + сброс флага уведомления"""
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    now = datetime.now().isoformat()
    cursor.execute('''
        INSERT OR REPLACE INTO users (user_id, last_prediction_time, notified)
        VALUES (?, ?, 0)
    ''', (user_id, now))
    conn.commit()
    conn.close()

def set_notified(user_id):
    """✅ Отметка: уведомление отправлено"""
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute('UPDATE users SET notified = 1 WHERE user_id = ?', (user_id,))
    conn.commit()
    conn.close()

def check_timer(user_id):
    """⏱️ Проверка кулдауна: (on_cooldown: bool, time_left: str|None)"""
    user = get_user(user_id)
    if user and user[0]:
        last_time = datetime.fromisoformat(user[0])
        next_time = last_time + timedelta(hours=COOLDOWN_HOURS)
        if datetime.now() < next_time:
            remaining = next_time - datetime.now()
            h = int(remaining.total_seconds() // 3600)
            m = int((remaining.total_seconds() % 3600) // 60)
            return True, f"{h} ч. {m} мин."
    return False, None

def get_users_to_notify():
    """🔔 Поиск пользователей с истёкшим таймером"""
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute('SELECT user_id, last_prediction_time FROM users WHERE notified = 0')
    results = cursor.fetchall()
    conn.close()
    
    to_notify = []
    now = datetime.now()
    for user_id, last_time_str in results:
        if last_time_str:
            last_time = datetime.fromisoformat(last_time_str)
            if now >= last_time + timedelta(hours=COOLDOWN_HOURS):
                to_notify.append(user_id)
    return to_notify

# ================= ПРЕДСКАЗАНИЯ =================
PREDICTIONS = [
    "ты будешь в этом сне, до блеска обнажённая,\nдо ненависти, до бессилия — права.",
    "солнце самозванное постучится в дверь.\nно не открывай ему! видит бог, там — смерть.",
    "и быть опять: как баоцзы, как хлопок,\nсчастливый пар и лёгкий летний дождь.",
    "ты уронила нимб\nты статуя гуаньинь",
    "и обещаю бросить после третьей \"свечки\";\nтак пахнет переспевшей яблоней рассвет...",
    "голос любой\nстанет листком, отклеясь",
    "струнно заплакала нитка —\nозеро сшило песню",
    "и вдали от берегов всех\nлодка белая пропала",
    "береги тепло молитвы алой.\nв темноте от солнца только губы.",
    "...если он когда-нибудь будет.\nтаково было завещание орфея."
]

# ================= КЛАВИАТУРЫ =================
def main_menu_kb():
    """🔹 ГЛАВНОЕ МЕНЮ: 2 кнопки"""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✨ Воззвать к поэзии", callback_data="invoke")],
        [InlineKeyboardButton(text="📜 Прочесть завещание Орфея", url=ORPHEUS_CHANNEL)],
    ])

def instruction_kb():
    """🔹 Инструкция: 2 кнопки"""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🌙 Послание от музы", callback_data="prediction")],
        [InlineKeyboardButton(text="🔙 Назад", callback_data="back")],
    ])

def cooldown_kb():
    """🔹 Таймер активен: 3 кнопки"""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✨ Ждать музу", callback_data="wait")],
        [InlineKeyboardButton(text="🪙 Кинуть монетку в колодец", callback_data="tinkoff")],
        [InlineKeyboardButton(text="🔙 Назад", callback_data="back")],
    ])

def prediction_back_kb():
    """🔹 После предсказания: 1 кнопка"""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔙 Назад", callback_data="back")],
    ])

def notification_kb():
    """🔹 Уведомление: 1 кнопка"""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✨ Воззвать к поэзии", callback_data="invoke")],
    ])

# ================= ХЕНДЛЕРЫ =================
async def start_cmd(message: types.Message):
    """📍 /start — ГЛАВНОЕ МЕНЮ (2 кнопки)"""
    await message.answer(
        "<b>Орфей приветствует тебя. куда в этот раз зовёт тебя сердце?</b>",
        reply_markup=main_menu_kb(),
        parse_mode="HTML"
    )

async def handle_any_message(message: types.Message):
    """📩 Любое текстовое сообщение → возврат в главное меню"""
    await start_cmd(message)

async def invoke_cb(callback: types.CallbackQuery):
    """✨ Воззвать к поэзии — ПРОВЕРКА ТАЙМЕРА"""
    user_id = callback.from_user.id
    on_cooldown, time_left = check_timer(user_id)
    
    if on_cooldown:
        # ⏳ ТАЙМЕР АКТИВЕН → cooldown_kb (3 кнопки)
        await callback.message.answer(
            "🎭 <b>голос музы стих, струны её лиры не столь звонки.</b>\n\n"
            "поэзия звучит в сердце каждого, но она мимолётна, как ветер. "
            "быть может, она откроется вам позже?\n\n"
            f"⏳ <i>осталось: {time_left}</i>",
            reply_markup=cooldown_kb(),
            parse_mode="HTML"
        )
    else:
        # ✅ ТАЙМЕР НЕ АКТИВЕН → инструкция + instruction_kb (2 кнопки)
        await callback.message.answer(
            "🌙 <b>созерцатель!</b>\n\n"
            "в сумраке млечного пути опасно блуждать одному. "
            "стоя на перепутье, мудрецы порой обращались к звёздам; "
            "легендарный Орфей же всегда внимал голосу музы.\n\n"
            "поэзия — это всегда хождение через туман, бесконечный поиск. "
            "чего сейчас ищет ваше сердце? задайте музе вопрос, и пусть её речь откроется вам, "
            "как книга оракула. или же ваша душа ищет пристанища от вечных вопросов? "
            "тогда пусть метафоры говорят на вашем языке. ваш путь подобен циклу бабочки: "
            "вы сами вольны выбирать, кем обратиться.\n\n"
            "но помните! нельзя взывать к поэзии слишком часто. "
            "как луна сменяет солнце, так и музы сменяют друг друга в вечном танце красоты. "
            "и лишь раз в 12 часов путник волен войти в этот круг.",
            reply_markup=instruction_kb(),
            parse_mode="HTML"
        )
    await callback.answer()

async def prediction_cb(callback: types.CallbackQuery):
    """🌙 Послание от музы — ВЫДАЧА ПРЕДСКАЗАНИЯ + ЗАПУСК ТАЙМЕРА"""
    user_id = callback.from_user.id
    on_cooldown, time_left = check_timer(user_id)
    
    # Двойная защита: если таймер вдруг активен
    if on_cooldown:
        await callback.message.answer(
            "🎭 <b>голос музы стих, струны её лиры не столь звонки.</b>\n\n"
            f"⏳ <i>осталось: {time_left}</i>",
            reply_markup=cooldown_kb(),
            parse_mode="HTML"
        )
        await callback.answer()
        return
    
    # 🔥 ЗАПУСКАЕМ ТАЙМЕР 12 ЧАСОВ
    save_prediction(user_id)
    
    # 🎲 ВЫДАЁМ ПРЕДСКАЗАНИЕ
    prediction = random.choice(PREDICTIONS)
    await callback.message.answer(
        "🌙 <b>муза шепчет:</b>\n\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"<i>{prediction}</i>\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        "✨ <i>сохрани эти строки в сердце.</i>",
        reply_markup=prediction_back_kb(),
        parse_mode="HTML"
    )
    await callback.answer()

async def tinkoff_cb(callback: types.CallbackQuery):
    """🪙 Кинуть монетку в колодец — логика монетки"""
    await callback.message.answer(
        "🪙 <i>монета звенит, падая в глубь колодца...\nпусть судьба шепнет тебе ответ.</i>\n\n"
        f"✨ <a href='{TINKOFF_LINK}'>открыть поддержку проекта</a>",
        reply_markup=cooldown_kb(),
        parse_mode="HTML",
        disable_web_page_preview=True
    )
    await callback.answer()

async def wait_cb(callback: types.CallbackQuery):
    """✨ Ждать музу — подтверждение ожидания + главное меню"""
    await callback.message.answer(
        "🕊️ <i>Эвтерпа спустится к вам, когда пробьёт час.</i>",
        reply_markup=main_menu_kb(),
        parse_mode="HTML"
    )
    await callback.answer()

async def back_cb(callback: types.CallbackQuery):
    """🔙 Назад — ИЗ ЛЮБОЙ ТОЧКИ в ГЛАВНОЕ МЕНЮ (2 кнопки)"""
    await callback.message.answer(
        "<b>Орфей приветствует тебя. куда в этот раз зовёт тебя сердце?</b>",
        reply_markup=main_menu_kb(),
        parse_mode="HTML"
    )
    await callback.answer()

# ================= ФОНОВАЯ ЗАДАЧА (УВЕДОМЛЕНИЯ) =================
async def check_notifications(bot: Bot):
    """🔔 Проверка и отправка уведомлений после истечения 12 часов"""
    try:
        users = get_users_to_notify()
        for user_id in users:
            try:
                await bot.send_message(
                    user_id,
                    "🌟 <b>созерцатель! в хороводе светил взошла твоя звезда.</b>\n\n"
                    "<i>муза внемлет вопросам — послушай, что она хочет тебе сказать...</i>",
                    reply_markup=notification_kb(),
                    parse_mode="HTML"
                )
                set_notified(user_id)
                logging.info(f"🔔 Уведомление: {user_id}")
            except Exception as e:
                logging.error(f"❌ Ошибка уведомления {user_id}: {e}")
    except Exception as e:
        logging.error(f"❌ Ошибка проверки: {e}")

async def notification_scheduler(bot: Bot):
    """🕐 Планировщик: проверка каждые CHECK_INTERVAL_MINUTES"""
    while True:
        await asyncio.sleep(CHECK_INTERVAL_MINUTES * 60)
        await check_notifications(bot)

# ================= ЗАПУСК =================
async def main():
    init_db()
    
    dp = Dispatcher()
    
    # Регистрация хендлеров сообщений
    dp.message.register(start_cmd, CommandStart())
    dp.message.register(handle_any_message)
    
    # Регистрация колбэков кнопок
    dp.callback_query.register(invoke_cb, F.data == "invoke")
    dp.callback_query.register(prediction_cb, F.data == "prediction")
    dp.callback_query.register(tinkoff_cb, F.data == "tinkoff")
    dp.callback_query.register(wait_cb, F.data == "wait")
    dp.callback_query.register(back_cb, F.data == "back")
    
    # Запуск фоновой задачи уведомлений
    asyncio.create_task(notification_scheduler(bot))
    
    print("🌙 Бот Орфея запущен!")
    await dp.start_polling(bot)

if __name__ == '__main__':
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(levelname)s - %(message)s',
        handlers=[logging.FileHandler('bot.log', encoding='utf-8'), logging.StreamHandler()]
    )
    asyncio.run(main())