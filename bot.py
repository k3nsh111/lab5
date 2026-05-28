import asyncio
import os
import re
import sqlite3
from datetime import datetime

import aiohttp
from aiogram import Bot, Dispatcher, F
from aiogram.types import (
    Message, ReplyKeyboardMarkup, KeyboardButton, ReplyKeyboardRemove,
    InlineKeyboardMarkup, InlineKeyboardButton, CallbackQuery, FSInputFile,
)
from aiogram.fsm.state import StatesGroup, State
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.memory import MemoryStorage


TOKEN = "8685309622:AAFAx_igzjlT59BodOb-lXd0gELDsSLEN_U"
ADMIN_ID = -1003782186281

DADATA_TOKEN = "03c9b9d3120612aaa7b95eb3576a6db95b5d2e64"
WELCOME_IMAGE = "welcome.png"

bot = Bot(token=TOKEN)
dp = Dispatcher(storage=MemoryStorage())


conn = sqlite3.connect("orders.db")
cursor = conn.cursor()

cursor.execute("""
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_message_id INTEGER UNIQUE,
    client_id INTEGER NOT NULL,
    client_name TEXT NOT NULL,
    client_contact TEXT NOT NULL,
    cake_text TEXT NOT NULL,
    size TEXT NOT NULL,
    filling TEXT NOT NULL,
    order_date TEXT NOT NULL,
    address TEXT NOT NULL,
    price INTEGER NOT NULL,
    photo_file_id TEXT,
    status TEXT NOT NULL DEFAULT 'new',
    taken_by_user_id INTEGER,
    taken_by_username TEXT,
    created_at TEXT NOT NULL
)
""")
conn.commit()


class Order(StatesGroup):
    name = State()
    contact = State()
    cake = State()
    size = State()
    filling = State()
    date = State()
    address_input = State()
    address_select = State()
    confirm = State()


SIZE_10 = "10 см (1-2 чел)"
SIZE_12 = "12 см (4-5 чел)"
SIZE_14 = "14 см (6-7 чел)"
SIZE_16 = "16 см (10 чел)"

ALLOWED_SIZES = {SIZE_10, SIZE_12, SIZE_14, SIZE_16}

FILLING_SNICKERS = "Сникерс"
FILLING_RED = "Красный бархат"
FILLING_RED_CHERRY = "Красный бархат с вишней"
FILLING_RED_RASPBERRY = "Красный бархат с малиной"
FILLING_RED_STRAWBERRY = "Красный бархат с клубникой"
FILLING_CHOCOLATE_CHERRY = "Шоколад-вишня"
FILLING_CHOCOLATE = "Шоколадный торт"
FILLING_CARAMEL = "Торт с соленой карамелью"
FILLING_VANILLA_STRAWBERRY = "Ванильный торт с клубникой"
FILLING_VANILLA_RASPBERRY = "Ванильный торт с малиной"
FILLING_VANILLA_CHERRY = "Ванильный торт с вишней"

ALLOWED_FILLINGS = {
    FILLING_SNICKERS,
    FILLING_RED,
    FILLING_RED_CHERRY,
    FILLING_RED_RASPBERRY,
    FILLING_RED_STRAWBERRY,
    FILLING_CHOCOLATE_CHERRY,
    FILLING_CHOCOLATE,
    FILLING_CARAMEL,
    FILLING_VANILLA_STRAWBERRY,
    FILLING_VANILLA_RASPBERRY,
    FILLING_VANILLA_CHERRY,
}

VANILLA_FILLINGS = {
    FILLING_VANILLA_STRAWBERRY,
    FILLING_VANILLA_RASPBERRY,
    FILLING_VANILLA_CHERRY,
}


def nav_kb(rows):
    return ReplyKeyboardMarkup(
        keyboard=rows + [[KeyboardButton(text="Назад"), KeyboardButton(text="Отмена")]],
        resize_keyboard=True
    )


start_kb = ReplyKeyboardMarkup(
    keyboard=[[KeyboardButton(text="Новый заказ")]],
    resize_keyboard=True
)

contact_kb = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="Отправить номер", request_contact=True)],
        [KeyboardButton(text="Ввести вручную")],
        [KeyboardButton(text="Назад"), KeyboardButton(text="Отмена")],
    ],
    resize_keyboard=True
)

manual_contact_kb = ReplyKeyboardMarkup(
    keyboard=[[KeyboardButton(text="Назад"), KeyboardButton(text="Отмена")]],
    resize_keyboard=True
)

cake_kb = ReplyKeyboardMarkup(
    keyboard=[[KeyboardButton(text="Назад"), KeyboardButton(text="Отмена")]],
    resize_keyboard=True
)

size_kb = nav_kb([
    [KeyboardButton(text=SIZE_10), KeyboardButton(text=SIZE_12)],
    [KeyboardButton(text=SIZE_14), KeyboardButton(text=SIZE_16)],
])

filling_kb = nav_kb([
    [KeyboardButton(text=FILLING_SNICKERS), KeyboardButton(text=FILLING_RED)],
    [KeyboardButton(text=FILLING_RED_CHERRY), KeyboardButton(text=FILLING_RED_RASPBERRY)],
    [KeyboardButton(text=FILLING_RED_STRAWBERRY), KeyboardButton(text=FILLING_CHOCOLATE_CHERRY)],
    [KeyboardButton(text=FILLING_CHOCOLATE), KeyboardButton(text=FILLING_CARAMEL)],
    [KeyboardButton(text=FILLING_VANILLA_STRAWBERRY), KeyboardButton(text=FILLING_VANILLA_RASPBERRY)],
    [KeyboardButton(text=FILLING_VANILLA_CHERRY)],
])

date_kb = ReplyKeyboardMarkup(
    keyboard=[[KeyboardButton(text="Назад"), KeyboardButton(text="Отмена")]],
    resize_keyboard=True
)

address_kb = ReplyKeyboardMarkup(
    keyboard=[[KeyboardButton(text="Назад"), KeyboardButton(text="Отмена")]],
    resize_keyboard=True
)

confirm_kb = nav_kb([
    [KeyboardButton(text="Подтвердить")]
])


def calculate_price(size: str, filling: str) -> int:
    if size == SIZE_10:
        return 1800
    if size == SIZE_12:
        return 2600

    special = filling == FILLING_CHOCOLATE_CHERRY or filling in VANILLA_FILLINGS

    if size == SIZE_14:
        return 3500 if special else 3300
    if size == SIZE_16:
        return 4200 if special else 4000

    return 0


def format_order_number(order_id: int) -> str:
    return f"#{order_id:05d}"


def parse_date(text: str):
    try:
        return datetime.strptime(text, "%d.%m.%Y")
    except ValueError:
        return None


def order_inline_kb(order_id: int, status: str) -> InlineKeyboardMarkup:
    if status == "new":
        return InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="Взять заказ", callback_data=f"take:{order_id}")]
            ]
        )

    if status == "taken":
        return InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="Завершить заказ", callback_data=f"done:{order_id}")]
            ]
        )

    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="✅ Заказ завершён", callback_data=f"done_final:{order_id}")]
        ]
    )


def build_group_order_text(data: dict, order_number: str, taken_by: str | None = None, done: bool = False) -> str:
    text = (
        f"🍰 Заказ {order_number}\n\n"
        f"Имя: {data['name']}\n"
        f"Контакт: {data['contact']}\n"
        f"Адрес доставки: {data['address']}\n\n"
        f"Торт: {data['cake']}\n"
        f"Размер: {data['size']}\n"
        f"Начинка: {data['filling']}\n"
        f"Дата: {data['date']}\n"
        f"💰 Цена: {data['price']} руб"
    )

    if taken_by:
        text += f"\n\n👨‍🍳 Взял: {taken_by}"

    if done:
        text += "\n\n🎉 ЗАКАЗ ГОТОВ"

    return text


async def get_address_suggestions(address: str) -> list[str]:
    url = "https://suggestions.dadata.ru/suggestions/api/4_1/rs/suggest/address"

    headers = {
        "Authorization": f"Token {DADATA_TOKEN}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }

    payload = {
        "query": address,
        "count": 5,
    }

    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(url, headers=headers, json=payload, timeout=10) as response:
                if response.status != 200:
                    return []

                data = await response.json()
                suggestions = data.get("suggestions", [])

                result = []
                for item in suggestions:
                    value = item.get("value")
                    if value:
                        result.append(value)

                return result

    except Exception:
        return []


def address_suggestions_kb(addresses: list[str]) -> ReplyKeyboardMarkup:
    rows = [[KeyboardButton(text=addr)] for addr in addresses]
    rows.append([KeyboardButton(text="Ввести другой адрес")])
    rows.append([KeyboardButton(text="Назад"), KeyboardButton(text="Отмена")])

    return ReplyKeyboardMarkup(
        keyboard=rows,
        resize_keyboard=True
    )


async def send_welcome(message: Message, state: FSMContext):
    await state.clear()

    caption = (
        "🍰 Добро пожаловать в Hochu Tort!\n\n"
        "Здесь вы можете создать свой идеальный торт всего за несколько шагов.\n\n"
        "Выберите размер, начинку, оформление и доставку — я сразу покажу стоимость и помогу оформить заказ ✨\n\n"
        "Поддержка — @kate_01_55\n\n"
        "Нажмите ниже, чтобы начать 👇"
    )

    if os.path.exists(WELCOME_IMAGE):
        try:
            photo = FSInputFile(WELCOME_IMAGE)
            await message.answer_photo(photo, caption=caption, reply_markup=start_kb)
            return
        except Exception:
            pass

    await message.answer(caption, reply_markup=start_kb)


async def go_to_name_step(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("Как тебя зовут?", reply_markup=ReplyKeyboardRemove())
    await state.set_state(Order.name)


@dp.message(F.text == "/start")
async def start_cmd(message: Message, state: FSMContext):
    await send_welcome(message, state)


@dp.message(F.text == "/help")
async def help_cmd(message: Message):
    await message.answer(
        "Команды бота:\n\n"
        "/start — открыть приветствие\n"
        "/help — показать помощь\n\n"
        "Возможности:\n"
        "• оформление заказа торта\n"
        "• автоматический расчёт стоимости\n"
        "• подсказки адресов доставки через API DaData\n"
        "• отправка заказа мастеру\n"
        "• статусы заказа: принят и готов"
    )


@dp.message(F.text == "Новый заказ")
async def new_order(message: Message, state: FSMContext):
    await go_to_name_step(message, state)


@dp.message(F.text == "Отмена")
async def cancel_order(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("❌ Заказ отменён", reply_markup=start_kb)


@dp.message(Order.name)
async def get_name(message: Message, state: FSMContext):
    text = (message.text or "").strip()

    if not text:
        await message.answer("Напиши имя текстом")
        return

    await state.update_data(name=text)
    await message.answer(
        "Отправь номер через кнопку или введи вручную.\n"
        "Пример ручного ввода: +79991234567",
        reply_markup=contact_kb
    )
    await state.set_state(Order.contact)


@dp.message(Order.contact, F.contact)
async def get_contact_auto(message: Message, state: FSMContext):
    await state.update_data(contact=message.contact.phone_number)

    await message.answer(
        "Опиши торт или отправь фото.\n"
        "Если отправляешь фото, можешь сразу добавить подпись с описанием.",
        reply_markup=ReplyKeyboardRemove()
    )
    await message.answer("Можно также использовать кнопки ниже:", reply_markup=cake_kb)

    await state.set_state(Order.cake)


@dp.message(Order.contact)
async def get_contact_manual(message: Message, state: FSMContext):
    text = (message.text or "").strip()

    if text == "Назад":
        await send_welcome(message, state)
        return

    if text == "Ввести вручную":
        await message.answer(
            "Введи номер вручную.\n"
            "Пример: +79991234567",
            reply_markup=manual_contact_kb
        )
        return

    if text == "Отправить номер":
        await message.answer("Нажми кнопку отправки контакта ниже")
        return

    if not re.fullmatch(r"\+?\d{10,15}", text):
        await message.answer(
            "Неверный формат номера.\n"
            "Используй только цифры, можно с + в начале.\n"
            "Пример: +79991234567"
        )
        return

    await state.update_data(contact=text)

    await message.answer(
        "Опиши торт или отправь фото.\n"
        "Если отправляешь фото, можешь сразу добавить подпись с описанием.",
        reply_markup=ReplyKeyboardRemove()
    )
    await message.answer("Можно также использовать кнопки ниже:", reply_markup=cake_kb)

    await state.set_state(Order.cake)


@dp.message(Order.cake)
async def get_cake(message: Message, state: FSMContext):
    text = (message.text or "").strip()

    if text == "Назад":
        await state.set_state(Order.contact)
        await message.answer(
            "Вернулись к контакту.\n"
            "Отправь номер через кнопку или введи вручную.",
            reply_markup=contact_kb
        )
        return

    if message.photo:
        photo_id = message.photo[-1].file_id
        caption = message.caption.strip() if message.caption else "Без описания"
        await state.update_data(photo=photo_id, cake=caption)
    else:
        if not text:
            await message.answer("Опиши торт текстом или отправь фото")
            return

        await state.update_data(cake=text)

    await message.answer(
        "Какой размер тортика?\n\n"
        "• 10 см — 400-450 гр, 1-2 человека (бенто)\n"
        "• 12 см — 900-1000 гр, 4-5 человек\n"
        "• 14 см — 1300-1400 гр, 6-7 человек\n"
        "• 16 см — 2000 гр, 10 человек",
        reply_markup=size_kb
    )
    await state.set_state(Order.size)


@dp.message(Order.size)
async def get_size(message: Message, state: FSMContext):
    text = (message.text or "").strip()

    if text == "Назад":
        await state.set_state(Order.cake)
        await message.answer(
            "Вернулись к описанию торта.\n"
            "Напиши описание или отправь фото.",
            reply_markup=cake_kb
        )
        return

    if text not in ALLOWED_SIZES:
        await message.answer("Выбери размер кнопками")
        return

    await state.update_data(size=text)
    await message.answer("Какая начинка торта?", reply_markup=filling_kb)
    await state.set_state(Order.filling)


@dp.message(Order.filling)
async def get_filling(message: Message, state: FSMContext):
    text = (message.text or "").strip()

    if text == "Назад":
        await state.set_state(Order.size)
        await message.answer("Вернулись к выбору размера", reply_markup=size_kb)
        return

    if text not in ALLOWED_FILLINGS:
        await message.answer("Выбери начинку кнопками")
        return

    data = await state.get_data()
    price = calculate_price(data["size"], text)

    await state.update_data(filling=text, price=price)

    await message.answer(
        f"💰 Стоимость: {price} руб\n\n"
        f"Теперь напиши дату в формате ДД.ММ.ГГГГ\n"
        f"Пример: 25.03.2026",
        reply_markup=date_kb
    )
    await state.set_state(Order.date)


@dp.message(Order.date)
async def get_date(message: Message, state: FSMContext):
    text = (message.text or "").strip()

    if text == "Назад":
        await state.set_state(Order.filling)
        await message.answer("Вернулись к выбору начинки", reply_markup=filling_kb)
        return

    date_obj = parse_date(text)

    if not date_obj:
        await message.answer("❌ Неверный формат. Пример: 25.03.2026")
        return

    if date_obj.date() < datetime.now().date():
        await message.answer("❌ Эта дата уже прошла. Введи будущую дату")
        return

    await state.update_data(date=text)

    await message.answer(
        "📍 Введите адрес доставки.\n"
        "Пример: Москва, Арбат 12\n\n"
        "Я найду подходящие варианты через DaData.",
        reply_markup=address_kb
    )
    await state.set_state(Order.address_input)


@dp.message(Order.address_input)
async def get_address_input(message: Message, state: FSMContext):
    text = (message.text or "").strip()

    if text == "Назад":
        await state.set_state(Order.date)
        await message.answer(
            "Вернулись к дате.\n"
            "Формат: ДД.ММ.ГГГГ\n"
            "Пример: 25.03.2026",
            reply_markup=date_kb
        )
        return

    if len(text) < 5:
        await message.answer("Адрес слишком короткий. Пример: Москва, Арбат 12")
        return

    await message.answer("🔎 Ищу адрес через DaData...")

    suggestions = await get_address_suggestions(text)

    if not suggestions:
        await message.answer(
            "❌ Не удалось найти адрес.\n"
            "Попробуй написать подробнее.\n"
            "Пример: Москва, улица Арбат, дом 12"
        )
        return

    await state.update_data(address_suggestions=suggestions)

    await message.answer(
        "Выбери подходящий адрес:",
        reply_markup=address_suggestions_kb(suggestions)
    )
    await state.set_state(Order.address_select)


@dp.message(Order.address_select)
async def select_address(message: Message, state: FSMContext):
    text = (message.text or "").strip()

    if text == "Назад":
        await state.set_state(Order.address_input)
        await message.answer(
            "Вернулись к вводу адреса.\n"
            "Пример: Москва, Арбат 12",
            reply_markup=address_kb
        )
        return

    if text == "Ввести другой адрес":
        await state.set_state(Order.address_input)
        await message.answer(
            "Введите адрес заново.\n"
            "Пример: Москва, улица Арбат, дом 12",
            reply_markup=address_kb
        )
        return

    data = await state.get_data()
    suggestions = data.get("address_suggestions", [])

    if text not in suggestions:
        await message.answer("Выбери адрес из предложенных вариантов")
        return

    await state.update_data(address=text)
    data = await state.get_data()

    preview = (
        f"Проверь заказ:\n\n"
        f"Имя: {data['name']}\n"
        f"Контакт: {data['contact']}\n"
        f"Адрес доставки: {data['address']}\n\n"
        f"Торт: {data['cake']}\n"
        f"Размер: {data['size']}\n"
        f"Начинка: {data['filling']}\n"
        f"Дата: {data['date']}\n"
        f"💰 Цена: {data['price']} руб"
    )

    await message.answer(preview, reply_markup=confirm_kb)
    await state.set_state(Order.confirm)


@dp.message(Order.confirm)
async def confirm_order(message: Message, state: FSMContext):
    text = (message.text or "").strip()

    if text == "Назад":
        await state.set_state(Order.address_select)
        data = await state.get_data()
        suggestions = data.get("address_suggestions", [])
        await message.answer(
            "Вернулись к выбору адреса:",
            reply_markup=address_suggestions_kb(suggestions)
        )
        return

    if text != "Подтвердить":
        await message.answer("Нажми «Подтвердить», «Назад» или «Отмена»")
        return

    data = await state.get_data()

    cursor.execute("""
        INSERT INTO orders (
            group_message_id, client_id, client_name, client_contact,
            cake_text, size, filling, order_date, address, price, photo_file_id,
            status, taken_by_user_id, taken_by_username, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        0,
        message.from_user.id,
        data["name"],
        data["contact"],
        data["cake"],
        data["size"],
        data["filling"],
        data["date"],
        data["address"],
        data["price"],
        data.get("photo"),
        "new",
        None,
        None,
        datetime.now().strftime("%d.%m.%Y %H:%M:%S")
    ))
    conn.commit()

    order_id = cursor.lastrowid
    order_number = format_order_number(order_id)
    group_text = build_group_order_text(data, order_number)

    if "photo" in data:
        sent = await bot.send_photo(ADMIN_ID, data["photo"], caption=group_text)
    else:
        sent = await bot.send_message(ADMIN_ID, group_text)

    group_message_id = sent.message_id

    cursor.execute(
        "UPDATE orders SET group_message_id = ? WHERE id = ?",
        (group_message_id, order_id)
    )
    conn.commit()

    if "photo" in data:
        await bot.edit_message_caption(
            chat_id=ADMIN_ID,
            message_id=group_message_id,
            caption=group_text,
            reply_markup=order_inline_kb(order_id, "new")
        )
    else:
        await bot.edit_message_text(
            chat_id=ADMIN_ID,
            message_id=group_message_id,
            text=group_text,
            reply_markup=order_inline_kb(order_id, "new")
        )

    await state.clear()

    await message.answer(
        f"✅ Заказ {order_number} отправлен!\n\n"
        f"⏳ Ожидаем подтверждения мастера.",
        reply_markup=start_kb
    )


@dp.callback_query(F.data.startswith("take:"))
async def take_order(callback: CallbackQuery):
    order_id = int(callback.data.split(":")[1])

    cursor.execute("""
        SELECT group_message_id, client_id, client_name, client_contact, cake_text,
               size, filling, order_date, address, price, photo_file_id, status
        FROM orders
        WHERE id = ?
    """, (order_id,))
    row = cursor.fetchone()

    if not row:
        await callback.answer("Заказ не найден", show_alert=True)
        return

    (
        group_message_id, client_id, client_name, client_contact, cake_text,
        size, filling, order_date, address, price, photo_file_id, status
    ) = row

    if status != "new":
        await callback.answer("Заказ уже взят", show_alert=True)
        return

    username = f"@{callback.from_user.username}" if callback.from_user.username else callback.from_user.full_name
    user_id = callback.from_user.id
    order_number = format_order_number(order_id)

    cursor.execute("""
        UPDATE orders
        SET status = ?, taken_by_user_id = ?, taken_by_username = ?
        WHERE id = ?
    """, ("taken", user_id, username, order_id))
    conn.commit()

    data = {
        "name": client_name,
        "contact": client_contact,
        "cake": cake_text,
        "size": size,
        "filling": filling,
        "date": order_date,
        "address": address,
        "price": price,
    }

    new_text = build_group_order_text(data, order_number, taken_by=username, done=False)

    if photo_file_id:
        await bot.edit_message_caption(
            chat_id=callback.message.chat.id,
            message_id=group_message_id,
            caption=new_text,
            reply_markup=order_inline_kb(order_id, "taken")
        )
    else:
        await bot.edit_message_text(
            chat_id=callback.message.chat.id,
            message_id=group_message_id,
            text=new_text,
            reply_markup=order_inline_kb(order_id, "taken")
        )

    try:
        await bot.send_message(
            client_id,
            f"✅ Ваш заказ {order_number} принят!\n"
            f"С вами свяжется: {username}"
        )
    except Exception:
        pass

    await callback.answer("Заказ взят 👍")


@dp.callback_query(F.data.startswith("done:"))
async def done_order(callback: CallbackQuery):
    order_id = int(callback.data.split(":")[1])

    cursor.execute("""
        SELECT group_message_id, client_id, client_name, client_contact, cake_text,
               size, filling, order_date, address, price, photo_file_id, status,
               taken_by_user_id, taken_by_username
        FROM orders
        WHERE id = ?
    """, (order_id,))
    row = cursor.fetchone()

    if not row:
        await callback.answer("Заказ не найден", show_alert=True)
        return

    (
        group_message_id, client_id, client_name, client_contact, cake_text,
        size, filling, order_date, address, price, photo_file_id, status,
        taken_by_user_id, taken_by_username
    ) = row

    if status == "done":
        await callback.answer("Заказ уже завершён", show_alert=True)
        return

    if taken_by_user_id != callback.from_user.id:
        await callback.answer("Завершить может только тот, кто взял заказ", show_alert=True)
        return

    cursor.execute("UPDATE orders SET status = ? WHERE id = ?", ("done", order_id))
    conn.commit()

    order_number = format_order_number(order_id)

    data = {
        "name": client_name,
        "contact": client_contact,
        "cake": cake_text,
        "size": size,
        "filling": filling,
        "date": order_date,
        "address": address,
        "price": price,
    }

    new_text = build_group_order_text(data, order_number, taken_by=taken_by_username, done=True)

    if photo_file_id:
        await bot.edit_message_caption(
            chat_id=callback.message.chat.id,
            message_id=group_message_id,
            caption=new_text,
            reply_markup=order_inline_kb(order_id, "done")
        )
    else:
        await bot.edit_message_text(
            chat_id=callback.message.chat.id,
            message_id=group_message_id,
            text=new_text,
            reply_markup=order_inline_kb(order_id, "done")
        )

    try:
        await bot.send_message(client_id, f"🎉 Ваш заказ {order_number} готов!")
    except Exception:
        pass

    await callback.answer("Заказ завершён ✅")


@dp.callback_query(F.data.startswith("done_final:"))
async def done_final(callback: CallbackQuery):
    await callback.answer("Этот заказ уже завершён", show_alert=True)


async def main():
    print("БОТ ЗАПУЩЕН")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())