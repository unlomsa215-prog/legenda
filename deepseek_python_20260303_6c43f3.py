import logging
import random
import sqlite3
import asyncio
import os
import hashlib
import secrets
from datetime import datetime, timedelta
from typing import Optional, Tuple, List
from contextlib import closing

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    filters,
    ContextTypes,
    CallbackQueryHandler,
)
from telegram.constants import ParseMode

# Настройка логирования
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO
)
logger = logging.getLogger(__name__)

# Токен бота (лучше брать из переменных окружения)
TOKEN = os.getenv("BOT_TOKEN", "8729574095:AAEXM4b_k7XZ9PhqlQEqZyGIwjZT8yjr0j0")
if TOKEN == "8729574095:AAEXM4b_k7XZ9PhqlQEqZyGIwjZT8yjr0j0":
    logger.warning("Токен не задан в переменных окружения, используется стандартный (небезопасно)")

# ID администраторов (постоянные)
ADMIN_IDS = [123456789]  # Замените на реальный ID

# Пароль для вызова панели /Admin
ADMIN_PANEL_PASSWORD = "ownerok14882288admingosuslugioffixialpocox3noviymagamed"

# База данных SQLite
DB_NAME = "game_bot.db"

# Параметры игр
PYRAMID_FLOORS = 10
PYRAMID_CELLS_PER_FLOOR = 4  # теперь 4 ячейки
PYRAMID_MULTIPLIERS = [1.2, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0, 7.0, 10.0, 15.0]

TOWER_FLOORS = 10
TOWER_CELLS_PER_FLOOR = 5

MINES_FIELD_SIZE = 5
MINES_TOTAL_CELLS = 25
MINES_COUNT = 3

# Множители для рулетки
ROULETTE_PAYOUTS = {
    "число": 36,
    "цвет": 2,
    "чет": 2,
    "нечет": 2,
    "1-12": 3,
    "13-24": 3,
    "25-36": 3
}

# Инициализация БД
def init_db():
    with closing(sqlite3.connect(DB_NAME)) as conn:
        c = conn.cursor()
        # Таблица пользователей
        c.execute('''CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            first_name TEXT,
            balance INTEGER DEFAULT 0,
            total_won INTEGER DEFAULT 0,
            total_lost INTEGER DEFAULT 0,
            total_games INTEGER DEFAULT 0,
            last_hourly_bonus TIMESTAMP,
            last_daily_bonus TIMESTAMP,
            last_work TIMESTAMP,
            last_taxi TIMESTAMP,
            is_banned INTEGER DEFAULT 0,
            referrer_id INTEGER,
            car_id INTEGER DEFAULT 0,
            FOREIGN KEY(referrer_id) REFERENCES users(user_id)
        )''')
        # Таблица рефералов
        c.execute('''CREATE TABLE IF NOT EXISTS referrals (
            referrer_id INTEGER,
            referral_id INTEGER,
            bonus_claimed INTEGER DEFAULT 0,
            PRIMARY KEY (referrer_id, referral_id)
        )''')
        # Таблица промокодов
        c.execute('''CREATE TABLE IF NOT EXISTS promocodes (
            code TEXT PRIMARY KEY,
            amount INTEGER,
            max_uses INTEGER,
            used INTEGER DEFAULT 0,
            message TEXT
        )''')
        # Таблица активаций промокодов
        c.execute('''CREATE TABLE IF NOT EXISTS promo_activations (
            user_id INTEGER,
            code TEXT,
            activated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (user_id, code)
        )''')
        # Таблица машин
        c.execute('''CREATE TABLE IF NOT EXISTS cars (
            car_id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT,
            price INTEGER,
            rent_price INTEGER,
            taxi_min_earn INTEGER,
            taxi_max_earn INTEGER,
            is_available INTEGER DEFAULT 1
        )''')
        # Таблица аренды
        c.execute('''CREATE TABLE IF NOT EXISTS rentals (
            user_id INTEGER,
            car_id INTEGER,
            expires TIMESTAMP,
            PRIMARY KEY (user_id)
        )''')
        # Добавим несколько машин, если их нет
        c.execute("SELECT COUNT(*) FROM cars")
        if c.fetchone()[0] == 0:
            cars_data = [
                ("Жигули", 1000000, 10000, 10000, 30000),
                ("Лада", 2000000, 20000, 20000, 50000),
                ("Хендай", 4000000, 50000, 30000, 80000),
                ("Тойота", 8000000, 100000, 40000, 120000),
                ("Мерседес", 12000000, 200000, 50000, 150000),
                ("Бентли", 15250000, 300000, 60000, 200000),
            ]
            for car in cars_data:
                c.execute('''INSERT INTO cars (name, price, rent_price, taxi_min_earn, taxi_max_earn)
                            VALUES (?,?,?,?,?)''', car)
        conn.commit()

# Вспомогательные функции для работы с БД
def get_user(user_id: int) -> Optional[Tuple]:
    with closing(sqlite3.connect(DB_NAME)) as conn:
        c = conn.cursor()
        c.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
        return c.fetchone()

def create_user(user_id: int, username: str = "", first_name: str = "", referrer_id: int = None):
    with closing(sqlite3.connect(DB_NAME)) as conn:
        c = conn.cursor()
        c.execute('''INSERT OR IGNORE INTO users 
                    (user_id, username, first_name, balance, last_hourly_bonus, last_daily_bonus, last_work, last_taxi)
                    VALUES (?,?,?,1500,?,?,?,?)''',  # начальный баланс 1500
                  (user_id, username, first_name, None, None, None, None))
        if referrer_id:
            c.execute("SELECT user_id FROM users WHERE user_id = ?", (referrer_id,))
            if c.fetchone():
                c.execute('''UPDATE users SET balance = balance + 20000, referrer_id = ? 
                            WHERE user_id = ?''', (referrer_id, user_id))
                c.execute('''INSERT INTO referrals (referrer_id, referral_id) VALUES (?,?)''',
                          (referrer_id, user_id))
                c.execute('''UPDATE users SET balance = balance + 20000 WHERE user_id = ?''',
                          (referrer_id,))
        conn.commit()

def ensure_user_exists(user_id: int, username: str = "", first_name: str = ""):
    with closing(sqlite3.connect(DB_NAME)) as conn:
        c = conn.cursor()
        c.execute("SELECT user_id FROM users WHERE user_id = ?", (user_id,))
        if not c.fetchone():
            c.execute('''INSERT INTO users 
                        (user_id, username, first_name, balance, last_hourly_bonus, last_daily_bonus, last_work, last_taxi)
                        VALUES (?,?,?,1500,?,?,?,?)''',
                      (user_id, username, first_name, None, None, None, None))
            conn.commit()

def update_balance(user_id: int, delta: int):
    with closing(sqlite3.connect(DB_NAME)) as conn:
        c = conn.cursor()
        c.execute("UPDATE users SET balance = balance + ? WHERE user_id = ?", (delta, user_id))
        conn.commit()

def get_balance(user_id: int) -> int:
    with closing(sqlite3.connect(DB_NAME)) as conn:
        c = conn.cursor()
        c.execute("SELECT balance FROM users WHERE user_id = ?", (user_id,))
        res = c.fetchone()
        return res[0] if res else 0

def add_game_stat(user_id: int, won: int, lost: int):
    with closing(sqlite3.connect(DB_NAME)) as conn:
        c = conn.cursor()
        c.execute('''UPDATE users SET total_won = total_won + ?, total_lost = total_lost + ?, 
                    total_games = total_games + 1 WHERE user_id = ?''', (won, lost, user_id))
        conn.commit()

def is_banned(user_id: int) -> bool:
    with closing(sqlite3.connect(DB_NAME)) as conn:
        c = conn.cursor()
        c.execute("SELECT is_banned FROM users WHERE user_id = ?", (user_id,))
        res = c.fetchone()
        return res and res[0] == 1

# Проверка кулдауна между играми (5 секунд)
def check_game_cooldown(user_id: int, context: ContextTypes.DEFAULT_TYPE) -> Optional[float]:
    last_time = context.user_data.get('last_game_time')
    if last_time:
        elapsed = (datetime.now() - last_time).total_seconds()
        if elapsed < 5:
            return 5 - elapsed
    return None

def set_game_cooldown(context: ContextTypes.DEFAULT_TYPE):
    context.user_data['last_game_time'] = datetime.now()

# Генерация хэша честности
def generate_fair_hash() -> Tuple[str, str]:
    seed = secrets.token_hex(16)
    h = hashlib.sha256(seed.encode()).hexdigest()
    return seed, h

# Профиль (баланс)
async def profile(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if is_banned(user_id):
        await update.message.reply_text("❌ Вы забанены.")
        return
    user = update.effective_user
    ensure_user_exists(user_id, user.username or "", user.first_name or "")
    
    with closing(sqlite3.connect(DB_NAME)) as conn:
        c = conn.cursor()
        c.execute('''SELECT username, first_name, balance, total_won, total_lost, total_games 
                    FROM users WHERE user_id = ?''', (user_id,))
        row = c.fetchone()
        if not row:
            await update.message.reply_text("Сначала введите /start")
            return
        username, first_name, balance, won, lost, games = row
    text = f"<b>Привет, {first_name}</b>\n🐍 Твой баланс: <b>{balance}</b> кредиксов\n" \
           f"-----------------------------------\n" \
           f"👾 Выиграно: <b>{won}</b>\n" \
           f"😕 Проиграно: <b>{lost}</b>\n" \
           f"👌 Сыграно игр: <b>{games}</b>"
    await update.message.reply_text(text, parse_mode=ParseMode.HTML)

# Старт
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    user_id = user.id
    username = user.username or ""
    first_name = user.first_name or ""
    args = context.args
    referrer_id = None
    if args and args[0].startswith('ref'):
        try:
            referrer_id = int(args[0][3:])
        except:
            pass
    create_user(user_id, username, first_name, referrer_id)

    welcome_text = (
        f"<b>Добро пожаловать, {first_name}!</b>\n\n"
        "🎮 Наш бот предлагает множество игр: Футбол, Баскетбол, Рулетка, Мины, Кубик, Краш, 21, Слоты, Башня, Фишки, Пирамида, Кубы.\n"
        "💰 Экономика: работа, бонусы, такси, магазин машин, рефералы.\n\n"
        "📢 Новости и обновления: https://t.me/werdoxz_wiinere\n"
        "💬 Официальный чат: https://t.me/+B7u5OmPsako4MTAy\n"
        "🆘 Поддержка 24/7: @what_lova\n\n"
        "Напиши <b>помощь</b> для получения списка всех команд и правил."
    )
    await update.message.reply_text(welcome_text, parse_mode=ParseMode.HTML)

# Админ-панель по команде /Admin с паролем
async def admin_panel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if len(context.args) != 1 or context.args[0] != ADMIN_PANEL_PASSWORD:
        await update.message.reply_text("❌ Неверный пароль.")
        return
    await update.message.reply_text(
        "<b>🔐 Админ-панель</b>\n\n"
        "Доступные команды (только для админов):\n"
        "• забанить (user_id или @username)\n"
        "• разбанить (user_id или @username)\n"
        "• выдать (user_id или @username) (сумма)\n"
        "• забрать (user_id или @username) (сумма)\n"
        "• уведомление (текст)\n"
        "• создатьпромо (сумма) (кол-во) (текст)",
        parse_mode=ParseMode.HTML
    )

# Топ-10 по балансу
async def top(update: Update, context: ContextTypes.DEFAULT_TYPE):
    with closing(sqlite3.connect(DB_NAME)) as conn:
        c = conn.cursor()
        c.execute('''SELECT first_name, username, balance FROM users 
                     WHERE is_banned = 0 ORDER BY balance DESC LIMIT 10''')
        top_users = c.fetchall()
    if not top_users:
        await update.message.reply_text("Топ пока пуст.")
        return
    text = "<b>🏆 Топ-10 богачей</b>\n"
    for i, (name, username, bal) in enumerate(top_users, 1):
        un = f"@{username}" if username else "—"
        text += f"{i}. <b>{name}</b> {un} — {bal} кредиксов\n"
    await update.message.reply_text(text, parse_mode=ParseMode.HTML)

# Единый обработчик текстовых сообщений (только команды)
async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if is_banned(user_id):
        await update.message.reply_text("❌ Вы забанены.")
        return

    # Если есть активная игра, передаём управление step_handler
    if context.user_data.get('current_game'):
        await step_handler(update, context)
        return

    text = update.message.text.strip()
    if not text:
        return
    lower_text = text.lower()
    parts = lower_text.split()
    if not parts:
        return
    cmd = parts[0]

    # Команды, на которые бот реагирует
    commands = {
        "футбол": football,
        "баскетбол": basketball,
        "бс": basketball,
        "рулетка": roulette,
        "мины": mines_start,
        "кубик": dice,
        "краш": crash,
        "21": blackjack_start,
        "слоты": slots,
        "башня": tower_start,
        "фишки": chips,
        "пирамида": pyramid_start,
        "кубы": cubes,
        "работа": work,
        "бонус": hourly_bonus,
        "ежедневный": daily_bonus,  # будет обработано как "ежедневный бонус"
        "профиль": profile,
        "б": profile,
        "баланс": profile,
        "дать": give,
        "помощь": help_command,
        "промо": activate_promo,
        "такси": taxi,
        "автосалон": car_shop,
        "купить": buy_car,           # "купить машину"
        "арендовать": rent_car,      # "арендовать машину"
        "моя": my_car,               # "моя машина"
        "топ": top,
    }

    # Обработка составных команд (например, "ежедневный бонус")
    if cmd == "ежедневный" and len(parts) > 1 and parts[1] == "бонус":
        await daily_bonus(update, context)
        return
    if cmd == "купить" and len(parts) > 1 and parts[1] == "машину":
        await buy_car(update, context)
        return
    if cmd == "арендовать" and len(parts) > 1 and parts[1] == "машину":
        await rent_car(update, context)
        return
    if cmd == "моя" and len(parts) > 1 and parts[1] == "машина":
        await my_car(update, context)
        return

    # Обычные команды
    if cmd in commands:
        await commands[cmd](update, context)
        return

    # Админские команды
    if user_id in ADMIN_IDS:
        admin_commands = {
            "забанить": ban,
            "разбанить": unban,
            "выдать": give_admin,
            "забрать": take_admin,
            "уведомление": notify,
            "создатьпромо": create_promo,
        }
        if cmd in admin_commands:
            await admin_commands[cmd](update, context)
            return

    # Если команда не распознана и нет активной игры — просто игнорируем
    # (ничего не отвечаем)

# ---------- ИГРЫ ----------
# Футбол
async def football(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    user = update.effective_user
    ensure_user_exists(user_id, user.username or "", user.first_name or "")
    
    text = update.message.text
    parts = text.split()
    if len(parts) != 3:
        await update.message.reply_text("❌ Формат: <b>Футбол (сумма) (гол/мимо)</b>", parse_mode=ParseMode.HTML)
        return
    try:
        bet = int(parts[1])
        choice = parts[2].lower()
    except:
        await update.message.reply_text("❌ Неверная сумма или выбор. Используйте гол/мимо.")
        return
    if choice not in ("гол", "мимо"):
        await update.message.reply_text("❌ Выбор должен быть 'гол' или 'мимо'.")
        return
    
    cooldown = check_game_cooldown(user_id, context)
    if cooldown:
        await update.message.reply_text(f"⏳ Подождите ещё {cooldown:.1f} сек перед следующей игрой.")
        return

    balance = get_balance(user_id)
    if bet <= 0 or bet > balance:
        await update.message.reply_text("❌ Недостаточно средств или неверная ставка.")
        return

    seed, fair_hash = generate_fair_hash()
    context.user_data['fair_seed'] = seed
    context.user_data['fair_hash'] = fair_hash

    # Отправляем эмодзи
    msg = await update.message.reply_dice(emoji="⚽")
    await asyncio.sleep(2)
    dice_value = msg.dice.value
    result = "гол" if dice_value >= 3 else "мимо"

    if result == choice:
        win = bet * 2
        update_balance(user_id, win - bet)
        add_game_stat(user_id, win, 0)
        text = f"⚽ <b>Мяч попал в ворота!</b> Вы выиграли <b>{win}</b> кредиксов.\n"
    else:
        update_balance(user_id, -bet)
        add_game_stat(user_id, 0, bet)
        text = f"⚽ <b>Мяч пролетел мимо!</b> Вы проиграли <b>{bet}</b> кредиксов.\n"

    text += f"<code>Хэш раунда: {fair_hash}</code>"
    await update.message.reply_text(text, parse_mode=ParseMode.HTML)
    set_game_cooldown(context)
    context.user_data.pop('fair_seed', None)
    context.user_data.pop('fair_hash', None)

# Баскетбол
async def basketball(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    user = update.effective_user
    ensure_user_exists(user_id, user.username or "", user.first_name or "")
    
    text = update.message.text
    parts = text.split()
    if len(parts) != 3:
        await update.message.reply_text("❌ Формат: <b>Баскетбол (сумма) (гол/мимо)</b>", parse_mode=ParseMode.HTML)
        return
    try:
        bet = int(parts[1])
        choice = parts[2].lower()
    except:
        await update.message.reply_text("❌ Неверная сумма или выбор. Используйте гол/мимо.")
        return
    if choice not in ("гол", "мимо"):
        await update.message.reply_text("❌ Выбор должен быть 'гол' или 'мимо'.")
        return

    cooldown = check_game_cooldown(user_id, context)
    if cooldown:
        await update.message.reply_text(f"⏳ Подождите ещё {cooldown:.1f} сек перед следующей игрой.")
        return

    balance = get_balance(user_id)
    if bet <= 0 or bet > balance:
        await update.message.reply_text("❌ Недостаточно средств или неверная ставка.")
        return

    seed, fair_hash = generate_fair_hash()
    context.user_data['fair_seed'] = seed
    context.user_data['fair_hash'] = fair_hash

    msg = await update.message.reply_dice(emoji="🏀")
    await asyncio.sleep(2)
    dice_value = msg.dice.value
    result = "гол" if dice_value >= 3 else "мимо"

    if result == choice:
        win = bet * 2
        update_balance(user_id, win - bet)
        add_game_stat(user_id, win, 0)
        text = f"🏀 <b>Попадание!</b> Вы выиграли <b>{win}</b> кредиксов.\n"
    else:
        update_balance(user_id, -bet)
        add_game_stat(user_id, 0, bet)
        text = f"🏀 <b>Промах!</b> Вы проиграли <b>{bet}</b> кредиксов.\n"

    text += f"<code>Хэш раунда: {fair_hash}</code>"
    await update.message.reply_text(text, parse_mode=ParseMode.HTML)
    set_game_cooldown(context)
    context.user_data.pop('fair_seed', None)
    context.user_data.pop('fair_hash', None)

# Рулетка (полная как в харде)
async def roulette(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    user = update.effective_user
    ensure_user_exists(user_id, user.username or "", user.first_name or "")
    
    text = update.message.text
    parts = text.split(maxsplit=2)
    if len(parts) < 3:
        await update.message.reply_text("❌ Формат: <b>Рулетка (сумма) (ставка)</b>\n"
                                       "Примеры: 7, красное, чёрное, чёт, нечет, 1-12, 13-24, 25-36, 20-30",
                                       parse_mode=ParseMode.HTML)
        return
    try:
        bet = int(parts[1])
        bet_type = parts[2].lower()
    except:
        await update.message.reply_text("❌ Неверная сумма.")
        return

    cooldown = check_game_cooldown(user_id, context)
    if cooldown:
        await update.message.reply_text(f"⏳ Подождите ещё {cooldown:.1f} сек перед следующей игрой.")
        return

    balance = get_balance(user_id)
    if bet <= 0 or bet > balance:
        await update.message.reply_text("❌ Недостаточно средств или неверная ставка.")
        return

    seed, fair_hash = generate_fair_hash()
    context.user_data['fair_seed'] = seed
    context.user_data['fair_hash'] = fair_hash

    number = random.randint(0, 36)
    red_numbers = [1,3,5,7,9,12,14,16,18,19,21,23,25,27,30,32,34,36]
    color = "зеленое" if number == 0 else ("красное" if number in red_numbers else "черное")

    # Определяем выигрыш
    win_multiplier = 0
    win = 0

    # Ставка на число
    if bet_type.isdigit() and 0 <= int(bet_type) <= 36:
        if int(bet_type) == number:
            win_multiplier = ROULETTE_PAYOUTS["число"]
    # Цвет
    elif bet_type in ("красное", "черное"):
        if bet_type == color:
            win_multiplier = ROULETTE_PAYOUTS["цвет"]
    # Чёт/нечет
    elif bet_type in ("чет", "нечет"):
        if number != 0:
            if (bet_type == "чет" and number % 2 == 0) or (bet_type == "нечет" and number % 2 == 1):
                win_multiplier = ROULETTE_PAYOUTS["чет"]
    # Дюжины
    elif bet_type in ("1-12", "13-24", "25-36"):
        low, high = map(int, bet_type.split('-'))
        if low <= number <= high:
            win_multiplier = ROULETTE_PAYOUTS[bet_type]
    # Диапазон (например, 20-30)
    elif '-' in bet_type:
        try:
            low, high = map(int, bet_type.split('-'))
            if 0 <= low <= high <= 36:
                count = high - low + 1
                if low <= number <= high:
                    win_multiplier = 36 / count  # дробный множитель
        except:
            pass

    result_str = f"Выпало число <b>{number}</b> ({color})"
    if win_multiplier > 0:
        win = int(bet * win_multiplier)
        update_balance(user_id, win - bet)
        add_game_stat(user_id, win, 0)
        text = f"{result_str}\n✅ <b>Вы выиграли {win} кредиксов!</b>\n"
    else:
        update_balance(user_id, -bet)
        add_game_stat(user_id, 0, bet)
        text = f"{result_str}\n❌ <b>Вы проиграли {bet} кредиксов.</b>\n"

    text += f"<code>Хэш раунда: {fair_hash}</code>"
    await update.message.reply_text(text, parse_mode=ParseMode.HTML)
    set_game_cooldown(context)
    context.user_data.pop('fair_seed', None)
    context.user_data.pop('fair_hash', None)

# Кубик (с поддержкой "равно 3")
async def dice(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    user = update.effective_user
    ensure_user_exists(user_id, user.username or "", user.first_name or "")
    
    text = update.message.text
    parts = text.split(maxsplit=2)
    if len(parts) < 3:
        await update.message.reply_text("❌ Формат: <b>Кубик (сумма) (меньше 3/больше 3/чёт/нечёт/равно 3)</b>", parse_mode=ParseMode.HTML)
        return
    try:
        bet = int(parts[1])
        bet_type = parts[2].lower()
    except:
        await update.message.reply_text("❌ Неверная сумма.")
        return
    if bet_type not in ("меньше 3", "больше 3", "чёт", "нечёт", "равно 3"):
        await update.message.reply_text("❌ Выбор: меньше 3, больше 3, чёт, нечёт, равно 3")
        return

    cooldown = check_game_cooldown(user_id, context)
    if cooldown:
        await update.message.reply_text(f"⏳ Подождите ещё {cooldown:.1f} сек перед следующей игрой.")
        return

    balance = get_balance(user_id)
    if bet <= 0 or bet > balance:
        await update.message.reply_text("❌ Недостаточно средств или неверная ставка.")
        return

    seed, fair_hash = generate_fair_hash()
    context.user_data['fair_seed'] = seed
    context.user_data['fair_hash'] = fair_hash

    msg = await update.message.reply_dice(emoji="🎲")
    await asyncio.sleep(2)
    dice_value = msg.dice.value
    win = False
    multiplier = 2
    if bet_type == "равно 3":
        if dice_value == 3:
            win = True
            multiplier = 5
    elif bet_type == "меньше 3":
        win = dice_value < 3
    elif bet_type == "больше 3":
        win = dice_value > 3
    elif bet_type == "чёт":
        win = dice_value % 2 == 0
    elif bet_type == "нечёт":
        win = dice_value % 2 == 1

    if win:
        win_amount = bet * multiplier
        update_balance(user_id, win_amount - bet)
        add_game_stat(user_id, win_amount, 0)
        text = f"🎲 Выпало <b>{dice_value}</b>. <b>Вы выиграли {win_amount} кредиксов!</b>\n"
    else:
        update_balance(user_id, -bet)
        add_game_stat(user_id, 0, bet)
        text = f"🎲 Выпало <b>{dice_value}</b>. <b>Вы проиграли {bet} кредиксов.</b>\n"

    text += f"<code>Хэш раунда: {fair_hash}</code>"
    await update.message.reply_text(text, parse_mode=ParseMode.HTML)
    set_game_cooldown(context)
    context.user_data.pop('fair_seed', None)
    context.user_data.pop('fair_hash', None)

# Краш
async def crash(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    user = update.effective_user
    ensure_user_exists(user_id, user.username or "", user.first_name or "")
    
    text = update.message.text
    parts = text.split()
    if len(parts) != 3:
        await update.message.reply_text("❌ Формат: <b>Краш (сумма) (множитель)</b>", parse_mode=ParseMode.HTML)
        return
    try:
        bet = int(parts[1])
        target_mult = float(parts[2])
    except:
        await update.message.reply_text("❌ Неверная сумма или множитель.")
        return
    if target_mult < 1 or target_mult > 10000:
        await update.message.reply_text("❌ Множитель от 1 до 10000.")
        return

    cooldown = check_game_cooldown(user_id, context)
    if cooldown:
        await update.message.reply_text(f"⏳ Подождите ещё {cooldown:.1f} сек перед следующей игрой.")
        return

    balance = get_balance(user_id)
    if bet <= 0 or bet > balance:
        await update.message.reply_text("❌ Недостаточно средств или неверная ставка.")
        return

    seed, fair_hash = generate_fair_hash()
    context.user_data['fair_seed'] = seed
    context.user_data['fair_hash'] = fair_hash

    # Генерация краш-множителя с распределением
    r = random.random()
    if r < 0.05:  # 5% мгновенный краш
        crash_mult = 1.0
    elif r < 0.95:  # 90% значения от 1.01 до 10
        crash_mult = random.uniform(1.01, 10.0)
    else:  # 5% значения от 10 до 10000 (редкие большие)
        crash_mult = random.uniform(10.0, 10000.0)

    if crash_mult >= target_mult and crash_mult > 1.0:
        win = int(bet * target_mult)
        update_balance(user_id, win - bet)
        add_game_stat(user_id, win, 0)
        text = f"🚀 <b>Ракета улетела на {crash_mult:.2f}x!</b> Вы выиграли <b>{win}</b> кредиксов!\n"
    else:
        update_balance(user_id, -bet)
        add_game_stat(user_id, 0, bet)
        text = f"💥 <b>Ракета упала на {crash_mult:.2f}x.</b> Вы проиграли <b>{bet}</b> кредиксов.\n"

    text += f"<code>Хэш раунда: {fair_hash}</code>"
    await update.message.reply_text(text, parse_mode=ParseMode.HTML)
    set_game_cooldown(context)
    context.user_data.pop('fair_seed', None)
    context.user_data.pop('fair_hash', None)

# Слоты (с использованием встроенного эмодзи)
async def slots(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    user = update.effective_user
    ensure_user_exists(user_id, user.username or "", user.first_name or "")
    
    text = update.message.text
    parts = text.split()
    if len(parts) != 2:
        await update.message.reply_text("❌ Формат: <b>Слоты (сумма)</b>", parse_mode=ParseMode.HTML)
        return
    try:
        bet = int(parts[1])
    except:
        await update.message.reply_text("❌ Неверная сумма.")
        return

    cooldown = check_game_cooldown(user_id, context)
    if cooldown:
        await update.message.reply_text(f"⏳ Подождите ещё {cooldown:.1f} сек перед следующей игрой.")
        return

    balance = get_balance(user_id)
    if bet <= 0 or bet > balance:
        await update.message.reply_text("❌ Недостаточно средств или неверная ставка.")
        return

    seed, fair_hash = generate_fair_hash()
    context.user_data['fair_seed'] = seed
    context.user_data['fair_hash'] = fair_hash

    msg = await update.message.reply_dice(emoji="🎰")
    await asyncio.sleep(2)
    slot_value = msg.dice.value  # от 1 до 64

    # Упрощённая таблица выплат (можно уточнить)
    # Значения, соответствующие трём одинаковым символам (условно)
    triple_values = {1, 22, 43, 64}
    # Значения с двумя одинаковыми (условно)
    double_values = set(range(2, 7)) | set(range(23, 28)) | set(range(44, 49))

    if slot_value in triple_values:
        win_mult = 3
        win = int(bet * win_mult)
        update_balance(user_id, win - bet)
        add_game_stat(user_id, win, 0)
        text = f"🎰 <b>Джекпот!</b> Вы выиграли <b>{win}</b> кредиксов (x3)!\n"
    elif slot_value in double_values:
        win_mult = 1.3
        win = int(bet * win_mult)
        update_balance(user_id, win - bet)
        add_game_stat(user_id, win, 0)
        text = f"🎰 <b>Повезло!</b> Вы выиграли <b>{win}</b> кредиксов (x1.3)!\n"
    else:
        update_balance(user_id, -bet)
        add_game_stat(user_id, 0, bet)
        text = f"🎰 <b>Неудача.</b> Вы проиграли <b>{bet}</b> кредиксов.\n"

    text += f"<code>Хэш раунда: {fair_hash}</code>"
    await update.message.reply_text(text, parse_mode=ParseMode.HTML)
    set_game_cooldown(context)
    context.user_data.pop('fair_seed', None)
    context.user_data.pop('fair_hash', None)

# Кубы (игрок против бота)
async def cubes(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    user = update.effective_user
    ensure_user_exists(user_id, user.username or "", user.first_name or "")
    
    text = update.message.text
    parts = text.split()
    if len(parts) != 2:
        await update.message.reply_text("❌ Формат: <b>Кубы (сумма)</b>", parse_mode=ParseMode.HTML)
        return
    try:
        bet = int(parts[1])
    except:
        await update.message.reply_text("❌ Неверная сумма.")
        return

    cooldown = check_game_cooldown(user_id, context)
    if cooldown:
        await update.message.reply_text(f"⏳ Подождите ещё {cooldown:.1f} сек перед следующей игрой.")
        return

    balance = get_balance(user_id)
    if bet <= 0 or bet > balance:
        await update.message.reply_text("❌ Недостаточно средств или неверная ставка.")
        return

    seed, fair_hash = generate_fair_hash()
    context.user_data['fair_seed'] = seed
    context.user_data['fair_hash'] = fair_hash

    update_balance(user_id, -bet)  # списываем ставку

    player_msg = await update.message.reply_dice(emoji="🎲")
    await asyncio.sleep(2)
    player_value = player_msg.dice.value

    bot_msg = await update.message.reply_dice(emoji="🎲")
    await asyncio.sleep(2)
    bot_value = bot_msg.dice.value

    if player_value > bot_value:
        win = bet * 2
        update_balance(user_id, win)
        add_game_stat(user_id, win, 0)
        text = f"🎲 Ваш кубик: <b>{player_value}</b>\n🎲 Кубик бота: <b>{bot_value}</b>\n✅ <b>Вы выиграли {win} кредиксов!</b>\n"
    elif player_value < bot_value:
        add_game_stat(user_id, 0, bet)
        text = f"🎲 Ваш кубик: <b>{player_value}</b>\n🎲 Кубик бота: <b>{bot_value}</b>\n❌ <b>Вы проиграли {bet} кредиксов.</b>\n"
    else:
        update_balance(user_id, bet)  # возврат
        add_game_stat(user_id, 0, 0)
        text = f"🎲 Ваш кубик: <b>{player_value}</b>\n🎲 Кубик бота: <b>{bot_value}</b>\n🤝 <b>Ничья, ставка возвращена.</b>\n"

    text += f"<code>Хэш раунда: {fair_hash}</code>"
    await update.message.reply_text(text, parse_mode=ParseMode.HTML)
    set_game_cooldown(context)
    context.user_data.pop('fair_seed', None)
    context.user_data.pop('fair_hash', None)

# Фишки
async def chips(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    user = update.effective_user
    ensure_user_exists(user_id, user.username or "", user.first_name or "")
    
    text = update.message.text
    parts = text.split()
    if len(parts) != 3:
        await update.message.reply_text("❌ Формат: <b>Фишки (сумма) (черное/белое)</b>", parse_mode=ParseMode.HTML)
        return
    try:
        bet = int(parts[1])
        color = parts[2].lower()
    except:
        await update.message.reply_text("❌ Неверная сумма или цвет.")
        return
    if color not in ("черное", "белое"):
        await update.message.reply_text("❌ Цвет: черное или белое.")
        return

    cooldown = check_game_cooldown(user_id, context)
    if cooldown:
        await update.message.reply_text(f"⏳ Подождите ещё {cooldown:.1f} сек перед следующей игрой.")
        return

    balance = get_balance(user_id)
    if bet <= 0 or bet > balance:
        await update.message.reply_text("❌ Недостаточно средств или неверная ставка.")
        return

    seed, fair_hash = generate_fair_hash()
    context.user_data['fair_seed'] = seed
    context.user_data['fair_hash'] = fair_hash

    result = random.choice(["черное", "белое"])
    if result == color:
        win = bet * 2
        update_balance(user_id, win - bet)
        add_game_stat(user_id, win, 0)
        text = f"🎴 Выпало <b>{result}</b>. ✅ <b>Вы выиграли {win} кредиксов!</b>\n"
    else:
        update_balance(user_id, -bet)
        add_game_stat(user_id, 0, bet)
        text = f"🎴 Выпало <b>{result}</b>. ❌ <b>Вы проиграли {bet} кредиксов.</b>\n"

    text += f"<code>Хэш раунда: {fair_hash}</code>"
    await update.message.reply_text(text, parse_mode=ParseMode.HTML)
    set_game_cooldown(context)
    context.user_data.pop('fair_seed', None)
    context.user_data.pop('fair_hash', None)

# ---------- ПОШАГОВЫЕ ИГРЫ С КНОПКАМИ ----------
# Мины (с инлайн-кнопками)
async def mines_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    user = update.effective_user
    ensure_user_exists(user_id, user.username or "", user.first_name or "")
    
    text = update.message.text
    parts = text.split()
    if len(parts) != 2:
        await update.message.reply_text("❌ Формат: <b>Мины (сумма)</b>", parse_mode=ParseMode.HTML)
        return
    try:
        bet = int(parts[1])
    except:
        await update.message.reply_text("❌ Неверная сумма.")
        return

    cooldown = check_game_cooldown(user_id, context)
    if cooldown:
        await update.message.reply_text(f"⏳ Подождите ещё {cooldown:.1f} сек перед следующей игрой.")
        return

    balance = get_balance(user_id)
    if bet <= 0 or bet > balance:
        await update.message.reply_text("❌ Недостаточно средств или неверная ставка.")
        return

    # Снимаем ставку
    update_balance(user_id, -bet)

    # Генерируем поле
    cells = [0] * MINES_TOTAL_CELLS
    mines_positions = random.sample(range(MINES_TOTAL_CELLS), MINES_COUNT)
    for pos in mines_positions:
        cells[pos] = 1

    seed, fair_hash = generate_fair_hash()
    context.user_data['fair_seed'] = seed
    context.user_data['fair_hash'] = fair_hash

    context.user_data['mines'] = {
        'cells': cells,
        'revealed': [False] * MINES_TOTAL_CELLS,
        'bet': bet,
        'step': 0,
        'max_step': 10,
        'hash': fair_hash,
        'seed': seed
    }
    context.user_data['current_game'] = 'mines'

    await update.message.reply_text(
        f"<b>Игра Мины начата!</b>\nОткройте 10 безопасных ячеек для выигрыша x1.6.\n"
        f"<code>Хэш раунда: {fair_hash}</code>",
        parse_mode=ParseMode.HTML
    )
    await show_mines_field(update, context)

async def show_mines_field(update: Update, context: ContextTypes.DEFAULT_TYPE):
    mines = context.user_data.get('mines')
    if not mines:
        return
    revealed = mines['revealed']
    cells = mines['cells']
    keyboard = []
    for i in range(0, MINES_TOTAL_CELLS, 5):
        row = []
        for j in range(5):
            idx = i + j
            if revealed[idx]:
                if cells[idx] == 1:
                    text = "💥"
                else:
                    text = "✅"
            else:
                text = "⬛"
            row.append(InlineKeyboardButton(text, callback_data=f"mine_{idx}"))
        keyboard.append(row)
    reply_markup = InlineKeyboardMarkup(keyboard)
    await update.message.reply_text("Выберите ячейку:", reply_markup=reply_markup)

async def mines_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = query.from_user.id
    data = query.data
    if not data.startswith("mine_"):
        return
    cell = int(data.split("_")[1])
    mines = context.user_data.get('mines')
    if not mines:
        await query.edit_message_text("Игра не найдена.")
        return
    if mines['revealed'][cell]:
        await query.edit_message_text("Эта ячейка уже открыта.")
        return
    mines['revealed'][cell] = True
    mines['step'] += 1
    if mines['cells'][cell] == 1:
        await query.edit_message_text("💥 <b>БАХ! Вы наступили на мину!</b>", parse_mode=ParseMode.HTML)
        await show_mines_field(update, context)
        add_game_stat(user_id, 0, mines['bet'])
        context.user_data.pop('mines', None)
        context.user_data.pop('current_game', None)
        return
    if mines['step'] >= mines['max_step']:
        win = int(mines['bet'] * 1.6)
        update_balance(user_id, win)
        add_game_stat(user_id, win, 0)
        text = f"🎉 <b>Вы открыли 10 безопасных ячеек! Выигрыш: {win} кредиксов (x1.6).</b>\n"
        text += f"<code>Seed раунда: {mines['seed']}</code>"
        await query.edit_message_text(text, parse_mode=ParseMode.HTML)
        await show_mines_field(update, context)
        context.user_data.pop('mines', None)
        context.user_data.pop('current_game', None)
        return
    await show_mines_field(update, context)

# Башня с кнопками
async def tower_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    user = update.effective_user
    ensure_user_exists(user_id, user.username or "", user.first_name or "")
    
    text = update.message.text
    parts = text.split()
    if len(parts) != 2:
        await update.message.reply_text("❌ Формат: <b>Башня (сумма)</b>", parse_mode=ParseMode.HTML)
        return
    try:
        bet = int(parts[1])
    except:
        await update.message.reply_text("❌ Неверная сумма.")
        return

    cooldown = check_game_cooldown(user_id, context)
    if cooldown:
        await update.message.reply_text(f"⏳ Подождите ещё {cooldown:.1f} сек перед следующей игрой.")
        return

    balance = get_balance(user_id)
    if bet <= 0 or bet > balance:
        await update.message.reply_text("❌ Недостаточно средств или неверная ставка.")
        return

    update_balance(user_id, -bet)
    tower = []
    for floor in range(TOWER_FLOORS):
        mine_pos = random.randint(0, TOWER_CELLS_PER_FLOOR - 1)
        tower.append(mine_pos)

    seed, fair_hash = generate_fair_hash()
    context.user_data['fair_seed'] = seed
    context.user_data['fair_hash'] = fair_hash

    context.user_data['tower'] = {
        'tower': tower,
        'floor': 0,
        'bet': bet,
        'hash': fair_hash,
        'seed': seed
    }
    context.user_data['current_game'] = 'tower'

    await update.message.reply_text(
        f"<b>Игра Башня!</b> Пройдите все 10 этажей, избегая мин. Выигрыш x3.\n"
        f"<code>Хэш раунда: {fair_hash}</code>",
        parse_mode=ParseMode.HTML
    )
    await show_tower_floor(update, context)

async def show_tower_floor(update: Update, context: ContextTypes.DEFAULT_TYPE):
    tower_data = context.user_data.get('tower')
    if not tower_data:
        return
    floor = tower_data['floor'] + 1
    keyboard = []
    row = []
    for i in range(1, TOWER_CELLS_PER_FLOOR + 1):
        row.append(InlineKeyboardButton(str(i), callback_data=f"tower_{i-1}"))
    keyboard.append(row)
    reply_markup = InlineKeyboardMarkup(keyboard)
    await update.message.reply_text(f"Этаж {floor}. Выберите ячейку:", reply_markup=reply_markup)

async def tower_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = query.from_user.id
    data = query.data
    if not data.startswith("tower_"):
        return
    cell = int(data.split("_")[1])
    tower_data = context.user_data.get('tower')
    if not tower_data:
        await query.edit_message_text("Игра не найдена.")
        return
    floor = tower_data['floor']
    mine_pos = tower_data['tower'][floor]
    if cell == mine_pos:
        await query.edit_message_text("💥 <b>БАХ! Вы подорвались на мине!</b>", parse_mode=ParseMode.HTML)
        add_game_stat(user_id, 0, tower_data['bet'])
        context.user_data.pop('tower', None)
        context.user_data.pop('current_game', None)
        return
    tower_data['floor'] += 1
    if tower_data['floor'] >= TOWER_FLOORS:
        win = int(tower_data['bet'] * 3)
        update_balance(user_id, win)
        add_game_stat(user_id, win, 0)
        text = f"🎉 <b>Вы прошли все 10 этажей! Выигрыш: {win} кредиксов (x3)!</b>\n"
        text += f"<code>Seed раунда: {tower_data['seed']}</code>"
        await query.edit_message_text(text, parse_mode=ParseMode.HTML)
        context.user_data.pop('tower', None)
        context.user_data.pop('current_game', None)
        return
    await show_tower_floor(update, context)

# Пирамида с кнопками
async def pyramid_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    user = update.effective_user
    ensure_user_exists(user_id, user.username or "", user.first_name or "")
    
    text = update.message.text
    parts = text.split()
    if len(parts) != 2:
        await update.message.reply_text("❌ Формат: <b>Пирамида (сумма)</b>", parse_mode=ParseMode.HTML)
        return
    try:
        bet = int(parts[1])
    except:
        await update.message.reply_text("❌ Неверная сумма.")
        return

    cooldown = check_game_cooldown(user_id, context)
    if cooldown:
        await update.message.reply_text(f"⏳ Подождите ещё {cooldown:.1f} сек перед следующей игрой.")
        return

    balance = get_balance(user_id)
    if bet <= 0 or bet > balance:
        await update.message.reply_text("❌ Недостаточно средств или неверная ставка.")
        return

    update_balance(user_id, -bet)
    pyramid = []
    for floor in range(PYRAMID_FLOORS):
        mine_pos = random.randint(0, PYRAMID_CELLS_PER_FLOOR - 1)
        pyramid.append(mine_pos)

    seed, fair_hash = generate_fair_hash()
    context.user_data['fair_seed'] = seed
    context.user_data['fair_hash'] = fair_hash

    context.user_data['pyramid'] = {
        'pyramid': pyramid,
        'floor': 0,
        'bet': bet,
        'multiplier': 1.0,
        'hash': fair_hash,
        'seed': seed
    }
    context.user_data['current_game'] = 'pyramid'

    await update.message.reply_text(
        f"<b>🏛 Игра Пирамида!</b>\nНа каждом этаже {PYRAMID_CELLS_PER_FLOOR} ячейки, одна мина.\n"
        f"Множители: {', '.join([f'{m}x' for m in PYRAMID_MULTIPLIERS])}\n"
        f"<code>Хэш раунда: {fair_hash}</code>",
        parse_mode=ParseMode.HTML
    )
    await show_pyramid_floor(update, context)

async def show_pyramid_floor(update: Update, context: ContextTypes.DEFAULT_TYPE):
    pyramid_data = context.user_data.get('pyramid')
    if not pyramid_data:
        return
    floor = pyramid_data['floor'] + 1
    current_mult = PYRAMID_MULTIPLIERS[pyramid_data['floor']] if pyramid_data['floor'] < PYRAMID_FLOORS else 1.0
    keyboard = []
    row = []
    for i in range(1, PYRAMID_CELLS_PER_FLOOR + 1):
        row.append(InlineKeyboardButton(str(i), callback_data=f"pyramid_{i-1}"))
    keyboard.append(row)
    # Кнопка "Забрать"
    keyboard.append([InlineKeyboardButton("💰 Забрать", callback_data="pyramid_take")])
    reply_markup = InlineKeyboardMarkup(keyboard)
    await update.message.reply_text(
        f"Этаж {floor}. Текущий множитель: {current_mult}x. Выберите ячейку:",
        reply_markup=reply_markup
    )

async def pyramid_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = query.from_user.id
    data = query.data
    pyramid_data = context.user_data.get('pyramid')
    if not pyramid_data:
        await query.edit_message_text("Игра не найдена.")
        return

    if data == "pyramid_take":
        floor = pyramid_data['floor']
        if floor == 0:
            await query.edit_message_text("Вы ещё не открыли ни одного этажа.")
            return
        win = int(pyramid_data['bet'] * pyramid_data['multiplier'])
        update_balance(user_id, win)
        add_game_stat(user_id, win, 0)
        text = f"✅ <b>Вы забрали выигрыш: {win} кредиксов (x{pyramid_data['multiplier']}).</b>\n"
        text += f"<code>Seed раунда: {pyramid_data['seed']}</code>"
        await query.edit_message_text(text, parse_mode=ParseMode.HTML)
        context.user_data.pop('pyramid', None)
        context.user_data.pop('current_game', None)
        return

    if data.startswith("pyramid_"):
        cell = int(data.split("_")[1])
        floor = pyramid_data['floor']
        if floor >= PYRAMID_FLOORS:
            return
        mine_pos = pyramid_data['pyramid'][floor]
        if cell == mine_pos:
            await query.edit_message_text("💥 <b>БАХ! Вы подорвались на мине!</b>", parse_mode=ParseMode.HTML)
            add_game_stat(user_id, 0, pyramid_data['bet'])
            context.user_data.pop('pyramid', None)
            context.user_data.pop('current_game', None)
            return
        pyramid_data['floor'] += 1
        pyramid_data['multiplier'] = PYRAMID_MULTIPLIERS[pyramid_data['floor'] - 1]
        if pyramid_data['floor'] >= PYRAMID_FLOORS:
            win = int(pyramid_data['bet'] * pyramid_data['multiplier'])
            update_balance(user_id, win)
            add_game_stat(user_id, win, 0)
            text = f"🎉 <b>Поздравляем! Вы прошли все {PYRAMID_FLOORS} этажей!</b>\n"
            text += f"<b>Выигрыш: {win} кредиксов (x{pyramid_data['multiplier']}).</b>\n"
            text += f"<code>Seed раунда: {pyramid_data['seed']}</code>"
            await query.edit_message_text(text, parse_mode=ParseMode.HTML)
            context.user_data.pop('pyramid', None)
            context.user_data.pop('current_game', None)
            return
        await show_pyramid_floor(update, context)

# 21 очко (пошаговое, без кнопок, текстом)
async def blackjack_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    user = update.effective_user
    ensure_user_exists(user_id, user.username or "", user.first_name or "")
    
    text = update.message.text
    parts = text.split()
    if len(parts) != 2:
        await update.message.reply_text("❌ Формат: <b>21 (сумма)</b>", parse_mode=ParseMode.HTML)
        return
    try:
        bet = int(parts[1])
    except:
        await update.message.reply_text("❌ Неверная сумма.")
        return

    cooldown = check_game_cooldown(user_id, context)
    if cooldown:
        await update.message.reply_text(f"⏳ Подождите ещё {cooldown:.1f} сек перед следующей игрой.")
        return

    balance = get_balance(user_id)
    if bet <= 0 or bet > balance:
        await update.message.reply_text("❌ Недостаточно средств или неверная ставка.")
        return

    seed, fair_hash = generate_fair_hash()
    context.user_data['fair_seed'] = seed
    context.user_data['fair_hash'] = fair_hash

    update_balance(user_id, -bet)
    deck = list(range(2, 12)) * 4
    random.shuffle(deck)
    player_cards = [deck.pop(), deck.pop()]
    dealer_cards = [deck.pop(), deck.pop()]
    player_sum = sum(player_cards)
    dealer_sum = sum(dealer_cards)
    context.user_data['blackjack'] = {
        'bet': bet,
        'deck': deck,
        'player': player_cards,
        'dealer': dealer_cards,
        'player_sum': player_sum,
        'dealer_sum': dealer_sum,
        'hash': fair_hash,
        'seed': seed
    }
    context.user_data['current_game'] = 'blackjack'

    await update.message.reply_text(
        f"<b>21 очко</b>\n"
        f"Ваши карты: {player_cards} сумма {player_sum}\n"
        f"Карта дилера: {dealer_cards[0]} и ?\n"
        f"<code>Хэш раунда: {fair_hash}</code>\n"
        f"Напишите <b>ещё</b> или <b>хватит</b>.",
        parse_mode=ParseMode.HTML
    )

# Обработчик пошаговых игр (текстовые команды)
async def step_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    game = context.user_data.get('current_game')
    if not game:
        return
    text = update.message.text.strip().lower()
    if text == "отмена":
        await cancel_game(update, context)
        return

    if game == 'blackjack':
        if text == 'ещё':
            await blackjack_hit(update, context)
        elif text == 'хватит':
            await blackjack_stand(update, context)

async def blackjack_hit(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    bj = context.user_data.get('blackjack')
    if not bj:
        return
    deck = bj['deck']
    if not deck:
        deck = list(range(2, 12)) * 4
        random.shuffle(deck)
    card = deck.pop()
    bj['player'].append(card)
    bj['player_sum'] += card
    bj['deck'] = deck
    if bj['player_sum'] > 21:
        text = f"Вы взяли карту {card}. Сумма {bj['player_sum']} — <b>перебор!</b>\n"
        text += f"<code>Seed раунда: {bj['seed']}</code>"
        await update.message.reply_text(text, parse_mode=ParseMode.HTML)
        add_game_stat(user_id, 0, bj['bet'])
        context.user_data.pop('blackjack', None)
        context.user_data.pop('current_game', None)
        return
    await update.message.reply_text(
        f"Вы взяли карту {card}. Ваша сумма {bj['player_sum']}\n"
        f"Напишите <b>ещё</b> или <b>хватит</b>.",
        parse_mode=ParseMode.HTML
    )

async def blackjack_stand(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    bj = context.user_data.get('blackjack')
    if not bj:
        return
    dealer_sum = bj['dealer_sum']
    deck = bj['deck']
    while dealer_sum < 17:
        if not deck:
            deck = list(range(2, 12)) * 4
            random.shuffle(deck)
        card = deck.pop()
        dealer_sum += card
        bj['dealer'].append(card)
        bj['deck'] = deck
    bj['dealer_sum'] = dealer_sum
    result = ""
    if dealer_sum > 21 or bj['player_sum'] > dealer_sum:
        win = bj['bet'] * 2
        update_balance(user_id, win)
        add_game_stat(user_id, win, 0)
        result = f"<b>Вы выиграли {win} кредиксов!</b>"
    elif dealer_sum == bj['player_sum']:
        update_balance(user_id, bj['bet'])
        add_game_stat(user_id, 0, 0)
        result = "<b>Ничья, ставка возвращена.</b>"
    else:
        add_game_stat(user_id, 0, bj['bet'])
        result = f"<b>Вы проиграли {bj['bet']} кредиксов.</b>"
    text = f"Карты дилера: {bj['dealer']} сумма {dealer_sum}\n" \
           f"Ваши карты: {bj['player']} сумма {bj['player_sum']}\n{result}\n" \
           f"<code>Seed раунда: {bj['seed']}</code>"
    await update.message.reply_text(text, parse_mode=ParseMode.HTML)
    context.user_data.pop('blackjack', None)
    context.user_data.pop('current_game', None)

# Отмена игры (возврат ставки)
async def cancel_game(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    game = context.user_data.get('current_game')
    if not game:
        await update.message.reply_text("Нет активной игры.")
        return
    bet = None
    if game == 'mines' and 'mines' in context.user_data:
        bet = context.user_data['mines'].get('bet')
    elif game == 'tower' and 'tower' in context.user_data:
        bet = context.user_data['tower'].get('bet')
    elif game == 'blackjack' and 'blackjack' in context.user_data:
        bet = context.user_data['blackjack'].get('bet')
    elif game == 'pyramid' and 'pyramid' in context.user_data:
        bet = context.user_data['pyramid'].get('bet')
    if bet:
        update_balance(user_id, bet)
        await update.message.reply_text(f"Ставка {bet} возвращена.")
    context.user_data.clear()
    await update.message.reply_text("Игра отменена.")

# ---------- ЭКОНОМИКА ----------
# Работа
async def work(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    user = update.effective_user
    ensure_user_exists(user_id, user.username or "", user.first_name or "")
    
    now = datetime.now()
    with closing(sqlite3.connect(DB_NAME)) as conn:
        c = conn.cursor()
        c.execute("SELECT last_work FROM users WHERE user_id = ?", (user_id,))
        row = c.fetchone()
        last_work = row[0] if row else None
        if last_work:
            last = datetime.fromisoformat(last_work)
            if (now - last).total_seconds() < 5:
                await update.message.reply_text("❌ Подождите немного перед следующей работой.")
                return
        update_balance(user_id, 20)
        c.execute("UPDATE users SET last_work = ? WHERE user_id = ?", (now.isoformat(), user_id))
        conn.commit()
    await update.message.reply_text("💼 Вы получили <b>20 кредиксов</b> за работу.", parse_mode=ParseMode.HTML)

# Бонусы
async def hourly_bonus(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    user = update.effective_user
    ensure_user_exists(user_id, user.username or "", user.first_name or "")
    
    now = datetime.now()
    with closing(sqlite3.connect(DB_NAME)) as conn:
        c = conn.cursor()
        c.execute("SELECT last_hourly_bonus FROM users WHERE user_id = ?", (user_id,))
        row = c.fetchone()
        last = row[0] if row else None
        if last:
            last_time = datetime.fromisoformat(last)
            if (now - last_time).total_seconds() < 3600:
                remaining = 3600 - (now - last_time).total_seconds()
                minutes = int(remaining // 60)
                seconds = int(remaining % 60)
                await update.message.reply_text(f"❌ Бонус можно получить раз в час. Осталось {minutes} мин {seconds} сек.")
                return
        update_balance(user_id, 2000)
        c.execute("UPDATE users SET last_hourly_bonus = ? WHERE user_id = ?", (now.isoformat(), user_id))
        conn.commit()
    await update.message.reply_text("🎁 Вы получили <b>2000 кредиксов</b> (часовой бонус).", parse_mode=ParseMode.HTML)

async def daily_bonus(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    user = update.effective_user
    ensure_user_exists(user_id, user.username or "", user.first_name or "")
    
    now = datetime.now()
    with closing(sqlite3.connect(DB_NAME)) as conn:
        c = conn.cursor()
        c.execute("SELECT last_daily_bonus FROM users WHERE user_id = ?", (user_id,))
        row = c.fetchone()
        last = row[0] if row else None
        if last:
            last_time = datetime.fromisoformat(last)
            if (now - last_time).total_seconds() < 86400:
                remaining = 86400 - (now - last_time).total_seconds()
                hours = int(remaining // 3600)
                minutes = int((remaining % 3600) // 60)
                await update.message.reply_text(f"❌ Ежедневный бонус можно получить раз в день. Осталось {hours} ч {minutes} мин.")
                return
        update_balance(user_id, 10000)
        c.execute("UPDATE users SET last_daily_bonus = ? WHERE user_id = ?", (now.isoformat(), user_id))
        conn.commit()
    await update.message.reply_text("🎁 Вы получили <b>10000 кредиксов</b> (ежедневный бонус).", parse_mode=ParseMode.HTML)

# Перевод средств
async def give(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    user = update.effective_user
    ensure_user_exists(user_id, user.username or "", user.first_name or "")
    
    text = update.message.text
    if update.message.reply_to_message:
        to_user = update.message.reply_to_message.from_user.id
        if to_user == user_id:
            await update.message.reply_text("❌ Нельзя перевести средства самому себе.")
            return
        parts = text.split()
        if len(parts) != 2:
            await update.message.reply_text("❌ Формат: Дать (сумма) в ответ на сообщение")
            return
        try:
            amount = int(parts[1])
        except:
            await update.message.reply_text("❌ Неверная сумма.")
            return
        with closing(sqlite3.connect(DB_NAME)) as conn:
            c = conn.cursor()
            c.execute("SELECT user_id FROM users WHERE user_id = ?", (to_user,))
            if not c.fetchone():
                await update.message.reply_text("❌ Получатель не зарегистрирован в боте. Пусть он введёт /start.")
                return
    else:
        parts = text.split(maxsplit=2)
        if len(parts) != 3:
            await update.message.reply_text("❌ Формат: Дать (сумма) (юзернейм) или ответом на сообщение")
            return
        try:
            amount = int(parts[1])
            username = parts[2].lstrip('@')
        except:
            await update.message.reply_text("❌ Неверная сумма или юзернейм.")
            return
        with closing(sqlite3.connect(DB_NAME)) as conn:
            c = conn.cursor()
            c.execute("SELECT user_id FROM users WHERE username = ?", (username,))
            row = c.fetchone()
            if not row:
                await update.message.reply_text("❌ Пользователь не найден в базе.")
                return
            to_user = row[0]
            if to_user == user_id:
                await update.message.reply_text("❌ Нельзя перевести средства самому себе.")
                return
    if amount <= 0:
        await update.message.reply_text("❌ Сумма должна быть положительной.")
        return
    balance = get_balance(user_id)
    if balance < amount:
        await update.message.reply_text("❌ Недостаточно средств.")
        return
    update_balance(user_id, -amount)
    update_balance(to_user, amount)
    await update.message.reply_text(f"✅ Вы перевели <b>{amount}</b> кредиксов пользователю.", parse_mode=ParseMode.HTML)

# Помощь
async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    help_text = """
<b>🎮 Доступные игры (без /):</b>
• Футбол (сумма) (гол/мимо)
• Баскетбол/Бс (сумма) (гол/мимо)
• Рулетка (сумма) (ставка) — число, цвет, чет/нечет, диапазон
• Мины (сумма) (пошагово)
• Кубик (сумма) (меньше 3/больше 3/чёт/нечёт/равно 3)
• Краш (сумма) (множитель)
• 21 (сумма) (пошагово)
• Слоты (сумма)
• Башня (сумма) (пошагово)
• Фишки (сумма) (черное/белое)
• Пирамида (сумма) (пошагово)
• Кубы (сумма) (игрок против бота)

<b>💰 Экономика:</b>
• работа — 20 кредиксов
• бонус — 2000 раз в час
• ежедневный бонус — 10000 раз в день
• профиль / б / баланс — статистика
• дать (сумма) @юзернейм — перевод
• такси — работа на машине
• автосалон — покупка/аренда машин
• моя машина — информация

<b>📦 Рефералы:</b> приглашайте друзей, получайте 20000 за каждого
<b>Промокоды:</b> промо (код)

<b>📢 Новости:</b> https://t.me/werdoxz_wiinere
<b>💬 Чат:</b> https://t.me/+B7u5OmPsako4MTAy
<b>🆘 Поддержка:</b> @what_lova

<b>Админ-команды</b> (для админов): забанить, разбанить, выдать, забрать, уведомление, создатьпромо
"""
    await update.message.reply_text(help_text, parse_mode=ParseMode.HTML)

# Промокоды
async def create_promo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS:
        return
    text = update.message.text
    parts = text.split(maxsplit=3)
    if len(parts) < 4:
        await update.message.reply_text("❌ Формат: создатьпромо (сумма) (кол-во активаций) (текст)")
        return
    try:
        amount = int(parts[1])
        max_uses = int(parts[2])
        promo_text = parts[3]
    except:
        await update.message.reply_text("❌ Неверные параметры.")
        return
    code = ''.join(random.choices('ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789', k=8))
    with closing(sqlite3.connect(DB_NAME)) as conn:
        c = conn.cursor()
        c.execute('''INSERT INTO promocodes (code, amount, max_uses, message) VALUES (?,?,?,?)''',
                  (code, amount, max_uses, promo_text))
        conn.commit()
    await update.message.reply_text(f"✅ Промокод создан: <b>{code}</b>\nСумма: {amount}, активаций: {max_uses}\nСообщение: {promo_text}", parse_mode=ParseMode.HTML)

async def activate_promo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    user = update.effective_user
    ensure_user_exists(user_id, user.username or "", user.first_name or "")
    
    text = update.message.text
    parts = text.split()
    if len(parts) != 2:
        await update.message.reply_text("❌ Формат: промо (код)")
        return
    code = parts[1].upper()
    with closing(sqlite3.connect(DB_NAME)) as conn:
        c = conn.cursor()
        c.execute("SELECT 1 FROM promo_activations WHERE user_id = ? AND code = ?", (user_id, code))
        if c.fetchone():
            await update.message.reply_text("❌ Вы уже активировали этот промокод.")
            return
        c.execute("SELECT amount, max_uses, used, message FROM promocodes WHERE code = ?", (code,))
        row = c.fetchone()
        if not row:
            await update.message.reply_text("❌ Промокод не найден.")
            return
        amount, max_uses, used, promo_message = row
        if used >= max_uses:
            await update.message.reply_text("❌ Промокод уже использован максимальное количество раз.")
            return
        update_balance(user_id, amount)
        c.execute("INSERT INTO promo_activations (user_id, code) VALUES (?,?)", (user_id, code))
        c.execute("UPDATE promocodes SET used = used + 1 WHERE code = ?", (code,))
        conn.commit()
    await update.message.reply_text(f"✅ Промокод активирован! Вы получили <b>{amount}</b> кредиксов.\n{promo_message}", parse_mode=ParseMode.HTML)

# Система машин и такси (сокращённо, без изменений)
async def car_shop(update: Update, context: ContextTypes.DEFAULT_TYPE):
    with closing(sqlite3.connect(DB_NAME)) as conn:
        c = conn.cursor()
        c.execute("SELECT car_id, name, price, rent_price, taxi_min_earn, taxi_max_earn FROM cars WHERE is_available=1")
        cars = c.fetchall()
    text = "<b>🚗 Автосалон:</b>\n"
    for car in cars:
        text += f"{car[0]}. {car[1]} | Цена: {car[2]} | Аренда: {car[3]}/24ч | Доход в такси: {car[4]}-{car[5]}\n"
    text += "\nКоманды:\nкупить машину (id)\nарендовать машину (id)"
    await update.message.reply_text(text, parse_mode=ParseMode.HTML)

async def buy_car(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    user = update.effective_user
    ensure_user_exists(user_id, user.username or "", user.first_name or "")
    
    text = update.message.text
    parts = text.split()
    if len(parts) != 3:
        await update.message.reply_text("❌ Формат: купить машину (id)")
        return
    try:
        car_id = int(parts[2])
    except:
        await update.message.reply_text("❌ Неверный ID.")
        return
    with closing(sqlite3.connect(DB_NAME)) as conn:
        c = conn.cursor()
        c.execute("SELECT price FROM cars WHERE car_id = ? AND is_available=1", (car_id,))
        row = c.fetchone()
        if not row:
            await update.message.reply_text("❌ Машина не найдена.")
            return
        price = row[0]
        balance = get_balance(user_id)
        if balance < price:
            await update.message.reply_text("❌ Недостаточно средств.")
            return
        c.execute("SELECT car_id FROM users WHERE user_id = ?", (user_id,))
        current_car = c.fetchone()
        if current_car and current_car[0] != 0:
            await update.message.reply_text("❌ У вас уже есть машина. Продажа пока не реализована.")
            return
        update_balance(user_id, -price)
        c.execute("UPDATE users SET car_id = ? WHERE user_id = ?", (car_id, user_id))
        conn.commit()
    await update.message.reply_text(f"✅ Вы купили машину! ID {car_id}")

async def rent_car(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    user = update.effective_user
    ensure_user_exists(user_id, user.username or "", user.first_name or "")
    
    text = update.message.text
    parts = text.split()
    if len(parts) != 3:
        await update.message.reply_text("❌ Формат: арендовать машину (id)")
        return
    try:
        car_id = int(parts[2])
    except:
        await update.message.reply_text("❌ Неверный ID.")
        return
    with closing(sqlite3.connect(DB_NAME)) as conn:
        c = conn.cursor()
        c.execute("SELECT rent_price FROM cars WHERE car_id = ? AND is_available=1", (car_id,))
        row = c.fetchone()
        if not row:
            await update.message.reply_text("❌ Машина не найдена.")
            return
        rent_price = row[0]
        balance = get_balance(user_id)
        if balance < rent_price:
            await update.message.reply_text("❌ Недостаточно средств.")
            return
        c.execute("SELECT car_id FROM users WHERE user_id = ?", (user_id,))
        current_car = c.fetchone()
        if current_car and current_car[0] != 0:
            await update.message.reply_text("❌ У вас уже есть машина (купленная или арендованная).")
            return
        c.execute("SELECT expires FROM rentals WHERE user_id = ?", (user_id,))
        rental = c.fetchone()
        now = datetime.now()
        if rental:
            expires = datetime.fromisoformat(rental[0])
            if expires > now:
                await update.message.reply_text("❌ У вас уже есть арендованная машина.")
                return
            else:
                c.execute("DELETE FROM rentals WHERE user_id = ?", (user_id,))
        expires = now + timedelta(hours=24)
        update_balance(user_id, -rent_price)
        c.execute("INSERT INTO rentals (user_id, car_id, expires) VALUES (?,?,?)",
                  (user_id, car_id, expires.isoformat()))
        c.execute("UPDATE users SET car_id = ? WHERE user_id = ?", (car_id, user_id))
        conn.commit()
    await update.message.reply_text(f"✅ Вы арендовали машину на 24 часа. ID {car_id}")

async def my_car(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    user = update.effective_user
    ensure_user_exists(user_id, user.username or "", user.first_name or "")
    
    with closing(sqlite3.connect(DB_NAME)) as conn:
        c = conn.cursor()
        c.execute("SELECT car_id FROM users WHERE user_id = ?", (user_id,))
        row = c.fetchone()
        if not row or row[0] == 0:
            await update.message.reply_text("У вас нет машины. Купите или арендуйте в автосалоне.")
            return
        car_id = row[0]
        c.execute("SELECT name, taxi_min_earn, taxi_max_earn FROM cars WHERE car_id = ?", (car_id,))
        car = c.fetchone()
        if not car:
            await update.message.reply_text("Ошибка: машина не найдена.")
            return
        name, min_earn, max_earn = car
        c.execute("SELECT expires FROM rentals WHERE user_id = ?", (user_id,))
        rental = c.fetchone()
        if rental:
            expires = datetime.fromisoformat(rental[0])
            if expires < datetime.now():
                c.execute("UPDATE users SET car_id = 0 WHERE user_id = ?", (user_id,))
                c.execute("DELETE FROM rentals WHERE user_id = ?", (user_id,))
                conn.commit()
                await update.message.reply_text("Срок аренды истек, машина изъята.")
                return
            else:
                time_left = expires - datetime.now()
                hours = time_left.seconds // 3600
                minutes = (time_left.seconds % 3600) // 60
                rent_info = f" (аренда, осталось {hours} ч {minutes} мин)"
        else:
            rent_info = ""
        await update.message.reply_text(f"Ваша машина: <b>{name}</b>{rent_info}\nДоход в такси: {min_earn}-{max_earn}", parse_mode=ParseMode.HTML)

async def taxi(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    user = update.effective_user
    ensure_user_exists(user_id, user.username or "", user.first_name or "")
    
    with closing(sqlite3.connect(DB_NAME)) as conn:
        c = conn.cursor()
        c.execute("SELECT car_id FROM users WHERE user_id = ?", (user_id,))
        row = c.fetchone()
        if not row or row[0] == 0:
            await update.message.reply_text("У вас нет машины. Купите или арендуйте.")
            return
        car_id = row[0]
        c.execute("SELECT expires FROM rentals WHERE user_id = ?", (user_id,))
        rental = c.fetchone()
        if rental:
            expires = datetime.fromisoformat(rental[0])
            if expires < datetime.now():
                c.execute("UPDATE users SET car_id = 0 WHERE user_id = ?", (user_id,))
                c.execute("DELETE FROM rentals WHERE user_id = ?", (user_id,))
                conn.commit()
                await update.message.reply_text("Срок аренды истек, машина изъята.")
                return
        c.execute("SELECT taxi_min_earn, taxi_max_earn FROM cars WHERE car_id = ?", (car_id,))
        row2 = c.fetchone()
        if not row2:
            await update.message.reply_text("Ошибка: данные машины не найдены.")
            return
        min_earn, max_earn = row2
        c.execute("SELECT last_taxi FROM users WHERE user_id = ?", (user_id,))
        row3 = c.fetchone()
        last_taxi = row3[0] if row3 else None
        now = datetime.now()
        if last_taxi:
            last = datetime.fromisoformat(last_taxi)
            if (now - last).total_seconds() < 3600:
                remaining = 3600 - (now - last).total_seconds()
                minutes = int(remaining // 60)
                await update.message.reply_text(f"❌ Такси можно вызывать раз в час. Осталось {minutes} мин.")
                return
        earn = random.randint(min_earn, max_earn)
        update_balance(user_id, earn)
        c.execute("UPDATE users SET last_taxi = ? WHERE user_id = ?", (now.isoformat(), user_id))
        conn.commit()
    await update.message.reply_text(f"🚕 Вы поработали в такси и заработали <b>{earn}</b> кредиксов.", parse_mode=ParseMode.HTML)

# ---------- АДМИН-КОМАНДЫ ----------
async def ban(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS:
        return
    text = update.message.text
    parts = text.split()
    if len(parts) != 2:
        await update.message.reply_text("❌ Формат: забанить (user_id или @username)")
        return
    target = parts[1]
    target_id = None
    if target.startswith('@'):
        username = target[1:]
        with closing(sqlite3.connect(DB_NAME)) as conn:
            c = conn.cursor()
            c.execute("SELECT user_id FROM users WHERE username = ?", (username,))
            row = c.fetchone()
            if row:
                target_id = row[0]
    else:
        try:
            target_id = int(target)
        except:
            await update.message.reply_text("❌ Неверный ID или юзернейм.")
            return
    if not target_id:
        await update.message.reply_text("❌ Пользователь не найден.")
        return
    with closing(sqlite3.connect(DB_NAME)) as conn:
        c = conn.cursor()
        c.execute("UPDATE users SET is_banned = 1 WHERE user_id = ?", (target_id,))
        conn.commit()
    await update.message.reply_text(f"✅ Пользователь {target_id} забанен.")

async def unban(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS:
        return
    text = update.message.text
    parts = text.split()
    if len(parts) != 2:
        await update.message.reply_text("❌ Формат: разбанить (user_id или @username)")
        return
    target = parts[1]
    target_id = None
    if target.startswith('@'):
        username = target[1:]
        with closing(sqlite3.connect(DB_NAME)) as conn:
            c = conn.cursor()
            c.execute("SELECT user_id FROM users WHERE username = ?", (username,))
            row = c.fetchone()
            if row:
                target_id = row[0]
    else:
        try:
            target_id = int(target)
        except:
            await update.message.reply_text("❌ Неверный ID или юзернейм.")
            return
    if not target_id:
        await update.message.reply_text("❌ Пользователь не найден.")
        return
    with closing(sqlite3.connect(DB_NAME)) as conn:
        c = conn.cursor()
        c.execute("UPDATE users SET is_banned = 0 WHERE user_id = ?", (target_id,))
        conn.commit()
    await update.message.reply_text(f"✅ Пользователь {target_id} разбанен.")

async def give_admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS:
        return
    text = update.message.text
    parts = text.split()
    if len(parts) != 3:
        await update.message.reply_text("❌ Формат: выдать (user_id или @username) (сумма)")
        return
    target = parts[1]
    try:
        amount = int(parts[2])
    except:
        await update.message.reply_text("❌ Неверная сумма.")
        return
    target_id = None
    if target.startswith('@'):
        username = target[1:]
        with closing(sqlite3.connect(DB_NAME)) as conn:
            c = conn.cursor()
            c.execute("SELECT user_id FROM users WHERE username = ?", (username,))
            row = c.fetchone()
            if row:
                target_id = row[0]
    else:
        try:
            target_id = int(target)
        except:
            await update.message.reply_text("❌ Неверный ID или юзернейм.")
            return
    if not target_id:
        await update.message.reply_text("❌ Пользователь не найден.")
        return
    update_balance(target_id, amount)
    await update.message.reply_text(f"✅ Выдано {amount} кредиксов пользователю {target_id}.")

async def take_admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS:
        return
    text = update.message.text
    parts = text.split()
    if len(parts) != 3:
        await update.message.reply_text("❌ Формат: забрать (user_id или @username) (сумма)")
        return
    target = parts[1]
    try:
        amount = int(parts[2])
    except:
        await update.message.reply_text("❌ Неверная сумма.")
        return
    target_id = None
    if target.startswith('@'):
        username = target[1:]
        with closing(sqlite3.connect(DB_NAME)) as conn:
            c = conn.cursor()
            c.execute("SELECT user_id FROM users WHERE username = ?", (username,))
            row = c.fetchone()
            if row:
                target_id = row[0]
    else:
        try:
            target_id = int(target)
        except:
            await update.message.reply_text("❌ Неверный ID или юзернейм.")
            return
    if not target_id:
        await update.message.reply_text("❌ Пользователь не найден.")
        return
    balance = get_balance(target_id)
    if balance < amount:
        await update.message.reply_text("❌ У пользователя недостаточно средств.")
        return
    update_balance(target_id, -amount)
    await update.message.reply_text(f"✅ Списано {amount} кредиксов у пользователя {target_id}.")

async def notify(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS:
        return
    text = update.message.text
    parts = text.split(maxsplit=1)
    if len(parts) < 2:
        await update.message.reply_text("❌ Формат: уведомление (текст)")
        return
    message = parts[1]
    # Заглушка рассылки
    await update.message.reply_text(f"✅ Уведомление будет разослано (заглушка): {message}")

def main():
    init_db()
    app = Application.builder().token(TOKEN).build()

    # Команды (со слешем)
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("Admin", admin_panel))

    # Callback-обработчики для кнопок
    app.add_handler(CallbackQueryHandler(mines_callback, pattern="^mine_"))
    app.add_handler(CallbackQueryHandler(tower_callback, pattern="^tower_"))
    app.add_handler(CallbackQueryHandler(pyramid_callback, pattern="^(pyramid_|pyramid_take)"))

    # Единый обработчик текстовых сообщений (только команды)
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    app.run_polling()

if __name__ == "__main__":
    main()