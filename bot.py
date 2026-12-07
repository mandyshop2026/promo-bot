import telebot
from telebot import types
import psycopg2
import os
import datetime
from flask import Flask
from threading import Thread

# ================== НАСТРОЙКИ ==================
TOKEN = "9194810470:AAHaGQnOZu5wRrNgZxH5HFaOfvLwdBM1YeU"
ADMIN_IDS = [8518719686, 8007044050] # Твой ID и менеджера
# 👇 СЮДА ВСТАВЬ ССЫЛКУ ИЗ SUPABASE
DATABASE_URL = "//postgres:maxon2709_2012@db.iauvsqospmlwsbqmuqxr.supabase.co:5432/postgres"
# ===============================================

bot = telebot.TeleBot(TOKEN)

# --- Веб-сервер для Render ---
app = Flask('')
@app.route('/')
def home(): return "Бот работает 24/7!"
def run(): app.run(host='0.0.0.0', port=8080)
def keep_alive():
    t = Thread(target=run)
    t.start()

# --- База данных Supabase ---
conn = psycopg2.connect(DATABASE_URL, sslmode='require')
cur = conn.cursor()

cur.execute("""
CREATE TABLE IF NOT EXISTS routes (
    id SERIAL PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT,
    image_id TEXT,
    target_flyers INTEGER DEFAULT 0,
    status TEXT DEFAULT 'available'
)
""")

cur.execute("""
CREATE TABLE IF NOT EXISTS user_routes (
    id SERIAL PRIMARY KEY,
    user_id BIGINT,
    user_name TEXT,
    user_username TEXT,
    route_id INTEGER REFERENCES routes(id),
    current_flyers INTEGER DEFAULT 0,
    status TEXT DEFAULT 'active',
    taken_at TEXT
)
""")
conn.commit()

admin_state = {}
report_state = {}

def is_admin(uid): return uid in ADMIN_IDS

def get_main_keyboard():
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
    markup.row(types.KeyboardButton("🗺 Доступные маршруты"))
    markup.row(types.KeyboardButton("🚚 Мой маршрут"), types.KeyboardButton("📜 История"))
    markup.row(types.KeyboardButton("📸 Отправить фотоотчет"))
    markup.row(types.KeyboardButton("📊 Статистика"), types.KeyboardButton("🏆 Топ промоутеров"))
    return markup

def admin_menu():
    kb = types.InlineKeyboardMarkup(row_width=1)
    kb.add(
        types.InlineKeyboardButton("👥 Кто на маршрутах", callback_data="admin_active"),
        types.InlineKeyboardButton("📜 История всех", callback_data="admin_history"),
        types.InlineKeyboardButton("➕ Добавить маршрут", callback_data="admin_add"),
        types.InlineKeyboardButton("🗑 Удалить по ID", callback_data="admin_del")
    )
    return kb

@bot.message_handler(commands=["start"])
def start(message):
    bot.send_message(message.chat.id, "Привет! Выбери действие 👇", reply_markup=get_main_keyboard())
    if is_admin(message.from_user.id):
        bot.send_message(message.chat.id, "Ты админ. Панель: /admin")

@bot.message_handler(commands=["admin"])
def admin_cmd(message):
    if not is_admin(message.from_user.id): return
    bot.send_message(message.chat.id, "🛠 Админ-панель:", reply_markup=admin_menu())

@bot.message_handler(func=lambda message: message.text in ["🗺 Доступные маршруты", "🚚 Мой маршрут", "📜 История", "📸 Отправить фотоотчет", "📊 Статистика", "🏆 Топ промоутеров"] and message.from_user.id not in admin_state)
def handle_menu(message):
    uid = message.from_user.id

    if message.text == "🗺 Доступные маршруты":
        cur.execute("SELECT id, name FROM routes WHERE status='available'")
        rows = cur.fetchall()
        if not rows: return bot.send_message(uid, "Нет маршрутов 😔")
        kb = types.InlineKeyboardMarkup(row_width=1)
        for r_id, r_name in rows:
            kb.add(types.InlineKeyboardButton(r_name, callback_data=f"view_{r_id}"))
        bot.send_message(uid, "Выбери маршрут:", reply_markup=kb)

    elif message.text == "🚚 Мой маршрут":
        cur.execute("SELECT r.id, r.name, r.description, r.image_id, ur.taken_at, r.target_flyers, ur.current_flyers FROM user_routes ur JOIN routes r ON ur.route_id = r.id WHERE ur.user_id = %s AND ur.status = 'active'", (uid,))
        row = cur.fetchone()
        if not row: return bot.send_message(uid, "Нет активного маршрута.")
        r_id, name, desc, img, taken_at, target, current = row
        kb = types.InlineKeyboardMarkup(row_width=1)
        kb.add(types.InlineKeyboardButton("📸 Фотоотчет", callback_data=f"report_{r_id}"))
        kb.add(types.InlineKeyboardButton("✅ Завершить", callback_data=f"complete_{r_id}"))
        kb.add(types.InlineKeyboardButton("❌ Отменить", callback_data=f"cancel_{r_id}"))
        text = f"🚚 **{name}**\n\n📝 {desc}\n🕒 Взят: {taken_at}\n📊 План: {current}/{target}"
        if img: bot.send_photo(uid, img, caption=text, parse_mode="Markdown", reply_markup=kb)
        else: bot.send_message(uid, text, parse_mode="Markdown", reply_markup=kb)

    elif message.text == "📸 Отправить фотоотчет":
        cur.execute("SELECT route_id FROM user_routes WHERE user_id=%s AND status='active'", (uid,))
        row = cur.fetchone()
        if row:
            report_state[uid] = row[0]
            bot.send_message(uid, "📸 Отправь фото и **напиши число в подписи**.")
        else: bot.send_message(uid, "Нет активного маршрута.")

    elif message.text == "📜 История":
        cur.execute("SELECT r.name, ur.taken_at FROM user_routes ur JOIN routes r ON ur.route_id = r.id WHERE ur.user_id = %s AND ur.status = 'history' ORDER BY ur.id DESC", (uid,))
        rows = cur.fetchall()
        if not rows: return bot.send_message(uid, "История пуста.")
        bot.send_message(uid, "📜 **История:**\n\n" + "\n".join(f"✅ {r[0]} ({r[1]})" for r in rows), parse_mode="Markdown")

    elif message.text == "📊 Статистика":
        cur.execute("SELECT COUNT(id), SUM(current_flyers) FROM user_routes WHERE user_id = %s AND status = 'history'", (uid,))
        row = cur.fetchone()
        bot.send_message(uid, f"📊 **Статистика:**\n✅ Маршрутов: **{row[0] or 0}**\n📄 Листовок: **{row[1] or 0}**", parse_mode="Markdown")

    elif message.text == "🏆 Топ промоутеров":
        cur.execute("SELECT user_name, SUM(current_flyers) FROM user_routes WHERE status = 'history' GROUP BY user_id, user_name ORDER BY 2 DESC LIMIT 10")
        rows = cur.fetchall()
        if not rows: return bot.send_message(uid, "Топ пуст.")
        text = "🏆 **Топ-10:**\n\n"
        for i, (name, flyers) in enumerate(rows):
            medal = "🥇" if i==0 else "🥈" if i==1 else "🥉" if i==2 else f"{i+1}."
            text += f"{medal} **{name}** — {flyers}\n"
        bot.send_message(uid, text, parse_mode="Markdown")
      # ================== ИНЛАЙН КНОПКИ ==================
@bot.callback_query_handler(func=lambda c: True)
def callback(call):
    data = call.data
    uid = call.from_user.id

    if data.startswith("view_"):
        r_id = int(data.split("_")[1])
        cur.execute("SELECT name, description, image_id, target_flyers FROM routes WHERE id=%s AND status='available'", (r_id,))
        row = cur.fetchone()
        if not row: return bot.answer_callback_query(call.id, "Уже забрали.")
        name, desc, img, target = row
        kb = types.InlineKeyboardMarkup()
        kb.add(types.InlineKeyboardButton("🤝 Взять", callback_data=f"take_{r_id}"))
        text = f"🗺 **{name}**\n\n📝 {desc}\n🎯 План: {target}"
        if img: bot.send_photo(uid, img, caption=text, parse_mode="Markdown", reply_markup=kb)
        else: bot.send_message(uid, text, parse_mode="Markdown", reply_markup=kb)
        bot.answer_callback_query(call.id)

    elif data.startswith("take_"):
        r_id = int(data.split("_")[1])
        cur.execute("SELECT id FROM user_routes WHERE user_id=%s AND status='active'", (uid,))
        if cur.fetchone(): return bot.answer_callback_query(call.id, "У тебя уже есть маршрут!", show_alert=True)
        now_time = datetime.datetime.now().strftime("%d.%m.%Y %H:%M")
        cur.execute("UPDATE routes SET status='in_progress' WHERE id=%s", (r_id,))
        cur.execute("INSERT INTO user_routes (user_id, user_name, user_username, route_id, taken_at) VALUES (%s, %s, %s, %s, %s)", (uid, call.from_user.first_name, call.from_user.username, r_id, now_time))
        conn.commit()
        bot.send_message(uid, "✅ Взял маршрут!")
        for admin_id in ADMIN_IDS:
            try: bot.send_message(admin_id, f"🔔 {call.from_user.first_name} взял #{r_id}. Время: {now_time}")
            except: pass

    elif data.startswith("report_"):
        report_state[uid] = int(data.split("_")[1])
        bot.send_message(uid, "📸 Отправь фото и **напиши число в подписи**.")

    elif data.startswith("complete_"):
        r_id = int(data.split("_")[1])
        cur.execute("SELECT r.target_flyers, ur.current_flyers FROM user_routes ur JOIN routes r ON ur.route_id = r.id WHERE ur.user_id = %s AND ur.route_id = %s AND ur.status = 'active'", (uid, r_id))
        row = cur.fetchone()
        if row and row[1] < row[0]: return bot.answer_callback_query(call.id, f"❌ Мало листовок: {row[1]}/{row[0]}", show_alert=True)
        cur.execute("UPDATE user_routes SET status='history' WHERE user_id=%s AND route_id=%s AND status='active'", (uid, r_id))
        cur.execute("UPDATE routes SET status='completed' WHERE id=%s", (r_id,))
        conn.commit()
        bot.send_message(uid, "🎉 Маршрут завершен!")
        for admin_id in ADMIN_IDS:
            try: bot.send_message(admin_id, f"✅ {call.from_user.first_name} завершил #{r_id} ({row[1]}/{row[0]}).")
            except: pass

    elif data.startswith("cancel_"):
        r_id = int(data.split("_")[1])
        cur.execute("UPDATE user_routes SET status='history' WHERE user_id=%s AND route_id=%s AND status='active'", (uid, r_id))
        cur.execute("UPDATE routes SET status='available' WHERE id=%s", (r_id,))
        conn.commit()
        bot.send_message(uid, "❌ Отменил маршрут.")

    # --- АДМИНКА ---
    elif data == "admin_active":
        if not is_admin(uid): return
        cur.execute("SELECT ur.user_name, r.id, r.name, ur.taken_at, r.target_flyers, ur.current_flyers FROM user_routes ur JOIN routes r ON ur.route_id = r.id WHERE ur.status = 'active'")
        rows = cur.fetchall()
        if not rows: return bot.send_message(uid, "Никого нет на маршрутах.")
        text = "👥 **На маршрутах:**\n\n"
        for u_name, r_id, r_name, t_at, target, current in rows:
            text += f"👤 {u_name} — #{r_id} ({r_name})\n📊 {current}/{target} | {t_at}\n\n"
        bot.send_message(uid, text, parse_mode="Markdown")

    elif data == "admin_history":
        if not is_admin(uid): return
        cur.execute("SELECT ur.user_name, r.id, r.name, ur.taken_at, ur.current_flyers, r.target_flyers FROM user_routes ur JOIN routes r ON ur.route_id = r.id WHERE ur.status = 'history' ORDER BY ur.id DESC LIMIT 20")
        rows = cur.fetchall()
        if not rows: return bot.send_message(uid, "История пуста.")
        text = "📜 **История:**\n\n"
        for u_name, r_id, r_name, t_at, current, target in rows:
            status = "✅" if current >= target else "❌"
            text += f"👤 {u_name} — #{r_id} | {current}/{target} {status} | {t_at}\n"
        bot.send_message(uid, text, parse_mode="Markdown")

    elif data == "admin_add":
        if not is_admin(uid): return
        admin_state[uid] = {"step": "name", "data": {}}
        bot.send_message(uid, "Шаг 1/4. Название маршрута:")

    elif data == "admin_del":
        if not is_admin(uid): return
        admin_state[uid] = {"step": "del", "data": {}}
        bot.send_message(uid, "Введи ID маршрута для удаления:")

# ================== ФОТО И АДМИН ВВОД ==================
@bot.message_handler(func=lambda m: m.from_user.id in report_state, content_types=['photo'])
def handle_photo(message):
    uid = message.from_user.id
    r_id = report_state[uid]
    if not message.caption or not message.caption.isdigit(): return bot.send_message(uid, "❌ Напиши число в подписи!")
    count = int(message.caption)
    cur.execute("UPDATE user_routes SET current_flyers = current_flyers + %s WHERE user_id=%s AND route_id=%s AND status='active'", (count, uid, r_id))
    conn.commit()
    cur.execute("SELECT r.target_flyers, ur.current_flyers FROM user_routes ur JOIN routes r ON ur.route_id = r.id WHERE ur.user_id = %s AND ur.route_id = %s", (uid, r_id))
    target, current = cur.fetchone()
    bot.send_message(uid, f"✅ +{count} листовок. Прогресс: {current}/{target}")
    del report_state[uid]
    for admin_id in ADMIN_IDS:
        try: bot.send_photo(admin_id, message.photo[-1].file_id, caption=f"📸 {message.from_user.first_name}: +{count} ({current}/{target})")
        except: pass

@bot.message_handler(func=lambda m: m.from_user.id in admin_state, content_types=["text", "photo"])
def admin_step(message):
    uid = message.from_user.id
    state = admin_state[uid]
    step = state["step"]
    if message.content_type == "text" and message.text.startswith("/"):
        del admin_state[uid]
        return bot.send_message(uid, "Отменено.")
    if step == "name":
        state["data"]["name"] = message.text.strip()
        state["step"] = "desc"
        bot.send_message(uid, "Шаг 2/4. Описание:")
    elif step == "desc":
        state["data"]["desc"] = message.text.strip()
        state["step"] = "target"
        bot.send_message(uid, "Шаг 3/4. Сколько листовок? (число):")
    elif step == "target":
        try:
            state["data"]["target"] = int(message.text.strip())
            state["step"] = "img"
            bot.send_message(uid, "Шаг 4/4. Отправь картинку (фото):")
        except: bot.send_message(uid, "❌ Нужно число!")
    elif step == "img":
        if message.content_type != "photo": return bot.send_message(uid, "❌ Отправь ФОТО.")
        d = state["data"]
        cur.execute("INSERT INTO routes (name, description, image_id, target_flyers) VALUES (%s, %s, %s, %s)", (d["name"], d["desc"], message.photo[-1].file_id, d["target"]))
        conn.commit()
        del admin_state[uid]
        bot.send_message(uid, f"✅ Маршрут добавлен!")
    elif step == "del":
        try:
            r_id = int(message.text.strip())
            cur.execute("DELETE FROM routes WHERE id=%s", (r_id,))
            conn.commit()
            del admin_state[uid]
            bot.send_message(uid, f"Маршрут #{r_id} удален.")
        except: bot.send_message(uid, "❌ ID должен быть числом.")

if __name__ == "__main__":
    keep_alive()
    print("Бот запущен на сервере!")
    bot.infinity_polling()
