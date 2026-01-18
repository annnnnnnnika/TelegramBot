import asyncio
import logging
import os
from aiogram import Bot, Dispatcher, types, F
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.client.default import DefaultBotProperties
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    InlineKeyboardMarkup, 
    InlineKeyboardButton, 
    CallbackQuery,
    ReplyKeyboardMarkup,
    KeyboardButton
)
from aiogram.utils.keyboard import InlineKeyboardBuilder, ReplyKeyboardBuilder
from dotenv import load_dotenv

# Импортируем нашу базу данных
from database import db

# Загружаем переменные окружения
load_dotenv()

# Настройка логирования
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Токен бота из переменных окружения
TOKEN = os.getenv('BOT_TOKEN')
if not TOKEN:
    logger.error("Токен бота не найден! Проверьте файл .env")
    exit(1)

# Инициализация бота
bot = Bot(
    token=TOKEN,
    default=DefaultBotProperties(
        parse_mode=ParseMode.HTML,
        link_preview_is_disabled=True
    )
)

storage = MemoryStorage()
dp = Dispatcher(storage=storage)

# ========== СОСТОЯНИЯ (FSM) ==========

class AddTaskState(StatesGroup):
    """Состояния для добавления задачи"""
    waiting_for_task = State()

class EditTaskState(StatesGroup):
    """Состояния для редактирования задачи"""
    waiting_for_task_id = State()
    waiting_for_new_text = State()

class SearchState(StatesGroup):
    """Состояния для поиска задач"""
    waiting_for_query = State()

# ========== ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ ==========

def escape_html(text: str) -> str:
    """Экранирует HTML символы для безопасности"""
    return (text
            .replace('&', '&amp;')
            .replace('<', '&lt;')
            .replace('>', '&gt;')
            .replace('"', '&quot;')
            .replace("'", '&#039;'))

def format_task(task: tuple, show_date: bool = False) -> str:
    """Форматирует задачу для отображения"""
    if len(task) >= 3:
        task_id, task_text, completed = task[0], task[1], task[2]
        status = "✅" if completed else "⏳"
        date_info = f" ({task[3]})" if show_date and len(task) > 3 else ""
        safe_text = escape_html(str(task_text))
        return f"{status} {safe_text}{date_info}"
    return ""

def create_tasks_keyboard(tasks: list, action: str = "select") -> InlineKeyboardMarkup:
    """Создает inline-клавиатуру со списком задач"""
    builder = InlineKeyboardBuilder()
    
    if tasks:
        for task in tasks:
            if len(task) >= 3:
                task_id, task_text, completed = task[0], task[1], task[2]
                
                # Обрезаем текст для кнопки
                button_text = str(task_text)
                if len(button_text) > 25:
                    button_text = button_text[:22] + "..."
                
                # Определяем эмодзи в зависимости от действия
                if action == "complete":
                    if not completed:  # Только невыполненные
                        builder.button(
                            text=f"✅ {button_text}",
                            callback_data=f"complete_{task_id}"
                        )
                elif action == "delete":
                    builder.button(
                        text=f"🗑 {button_text}",
                        callback_data=f"delete_{task_id}"
                    )
                elif action == "view":
                    status = "✅" if completed else "⏳"
                    builder.button(
                        text=f"{status} {button_text}",
                        callback_data=f"view_{task_id}"
                    )
                elif action == "select":
                    builder.button(
                        text=f"{button_text}",
                        callback_data=f"select_{task_id}"
                    )
    
    # Добавляем управляющие кнопки
    
    builder.button(text="❌ Отмена", callback_data="cancel")
    
    # Настройка расположения кнопок
    if len(tasks) > 5:
        builder.adjust(1)  # По одной в строке для длинных списков
    else:
        builder.adjust(2)  # По две в строке
    
    return builder.as_markup()

def create_main_keyboard() -> ReplyKeyboardMarkup:
    """Создает основную клавиатуру с командами"""
    builder = ReplyKeyboardBuilder()
    
    builder.button(text="📝 Добавить задачу")
    builder.button(text="📋 Мои задачи")
    builder.button(text="✅ Выполнить")
    builder.button(text="🗑 Удалить")
    builder.button(text="📊 Статистика")
    
    builder.adjust(2, 2, 1)  # Распределение по строкам
    return builder.as_markup(resize_keyboard=True)

# ========== ОБРАБОТЧИКИ КОМАНД ==========

@dp.message(CommandStart())
async def cmd_start(message: types.Message):
    """Обработчик команды /start"""
    welcome_text = (
        "📝 <b>Добро пожаловать в Planner Бот!</b>\n\n"
        "Я помогу вам управлять вашими задачами.\n"
        "Используйте кнопки ниже или команды:\n"
        "• /add - добавить задачу\n"
        "• /list - список задач\n"
        "• /done - выполнить задачу\n"
        "• /delete - удалить задачу\n"
        "• /stats - статистика\n"
        "Для удобства используйте встроенную клавиатуру 👇"
    )
    
    await message.answer(
        welcome_text,
        reply_markup=create_main_keyboard()
    )

# ========== ДОБАВЛЕНИЕ ЗАДАЧ ==========

@dp.message(Command("add"))
@dp.message(F.text.lower() == "📝 добавить задачу")
async def cmd_add(message: types.Message, state: FSMContext):
    """Начало добавления задачи"""
    await state.set_state(AddTaskState.waiting_for_task)
    await message.answer(
        "✏️ <b>Введите текст задачи:</b>\n\n"
        "<i>Вы можете ввести одну или несколько задач через новую строку</i>",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[[
                InlineKeyboardButton(text="❌ Отмена", callback_data="cancel")
            ]]
        )
    )

@dp.message(AddTaskState.waiting_for_task)
async def process_add_task(message: types.Message, state: FSMContext):
    """Обработка введенной задачи"""
    user_id = message.from_user.id
    text = message.text.strip()
    
    # Разделяем на несколько задач по строкам
    tasks = [t.strip() for t in text.split('\n') if t.strip()]
    
    added_count = 0
    for task_text in tasks:
        if len(task_text) > 1000:
            await message.answer(f"❌ Задача слишком длинная (максимум 1000 символов):\n{task_text[:100]}...")
            continue
        
        task_id = db.add_task(user_id, task_text)
        added_count += 1
    
    if added_count > 0:
        stats = db.get_stats(user_id)
        
        keyboard = InlineKeyboardBuilder()
        keyboard.button(text="➕ Добавить ещё", callback_data="add_task")
        keyboard.adjust(2)
        
        await message.answer(
            f"✅ <b>Добавлено задач:</b> {added_count}\n"
            f"📊 <b>Всего задач:</b> {stats['total']}\n"
            f"⏳ <b>Активных:</b> {stats['active']}",
            reply_markup=keyboard.as_markup()
        )
    else:
        await message.answer("❌ Не удалось добавить ни одной задачи")
    
    await state.clear()

# ========== ПОКАЗ ЗАДАЧ ==========

@dp.message(Command("list"))
@dp.message(F.text.lower() == "📋 мои задачи")
async def cmd_list(message: types.Message):
    """Показ списка задач"""
    user_id = message.from_user.id
    tasks = db.get_tasks(user_id, show_completed=True)
    
    if not tasks:
        keyboard = InlineKeyboardMarkup(
            inline_keyboard=[[
                InlineKeyboardButton(text="➕ Добавить задачу", callback_data="add_task")
            ]]
        )
        await message.answer(
            "📭 <b>Список задач пуст</b>\n\n"
            "Добавьте свою первую задачу!",
            reply_markup=keyboard
        )
        return
    
    # Статистика
    stats = db.get_stats(user_id)
    
    # Формируем текст сообщения
    tasks_text = "📋 <b>Ваши задачи:</b>\n\n"
    
    # Группируем задачи по статусу
    active_tasks = [t for t in tasks if not t[2]]
    completed_tasks = [t for t in tasks if t[2]]
    
    if active_tasks:
        tasks_text += "<b>Активные задачи:</b>\n"
        for task in active_tasks:  # Ограничиваем показ
            tasks_text += f"{format_task(task, show_date=True)}\n"
        
        if len(active_tasks) > 10:
            tasks_text += f"\n... и ещё {len(active_tasks) - 10} активных задач\n"
    
    if completed_tasks:
        tasks_text += "\n<b>Выполненные задачи:</b>\n"
        for task in completed_tasks:  # Ограничиваем показ выполненных
            tasks_text += f"{format_task(task, show_date=True)}\n"
        
        if len(completed_tasks) > 5:
            tasks_text += f"\n... и ещё {len(completed_tasks) - 5} выполненных задач\n"
    
    tasks_text += f"\n <b>Статистика:</b>\n"
    tasks_text += f"• Всего задач: {stats['total']}\n"
    tasks_text += f"• Активных: {stats['active']}\n"
    tasks_text += f"• Выполнено: {stats['completed']}\n"
    tasks_text += f"• Последняя активность: {stats['last_activity']}"
    
    # Создаем клавиатуру с действиями
    keyboard = InlineKeyboardBuilder()
    
    keyboard.button(text="🧹 Очистить выполненные", callback_data="clear_completed")
    keyboard.button(text="🔍 Поиск задач", callback_data="search_tasks")
    
    keyboard.adjust(2)
    
    await message.answer(
        tasks_text,
        reply_markup=keyboard.as_markup(),
        disable_web_page_preview=True
    )

# ========== ВЫПОЛНЕНИЕ ЗАДАЧ ==========

@dp.message(Command("done"))
@dp.message(F.text.lower() == "✅ выполнить")
async def cmd_done(message: types.Message):
    """Меню для выполнения задач"""
    user_id = message.from_user.id
    tasks = db.get_tasks(user_id, show_completed=False)  # Только активные
    
    if not tasks:
        await message.answer(
            "🎉 <b>Нет активных задач для выполнения!</b>\n\n"
            "Все задачи уже выполнены или список пуст."
        )
        return
    
    keyboard = create_tasks_keyboard(tasks, action="complete")
    await message.answer(
        "✅ <b>Выберите задачу для отметки как выполненная:</b>",
        reply_markup=keyboard
    )

@dp.callback_query(F.data.startswith("complete_"))
async def callback_complete_task(callback: CallbackQuery):
    """Обработка нажатия на кнопку выполнения задачи"""
    try:
        task_id = int(callback.data.split("_")[1])
        user_id = callback.from_user.id
        
        # Проверяем существование задачи
        task = db.get_task_by_id(user_id, task_id)
        if not task:
            await callback.answer("❌ Задача не найдена!")
            return
        
        # Отмечаем как выполненную
        if db.complete_task(user_id, task_id):
            # Получаем обновленный список
            tasks = db.get_tasks(user_id, show_completed=False)
            
            
            
            await callback.message.edit_text(
                f"✅ <b>Задача выполнена!</b>\n\n"
                f"<code>{task[1]}</code>\n\n"
                f"Осталось активных задач: {len(tasks)}",
            )
            await callback.answer("✅ Задача отмечена как выполненная!")
        else:
            await callback.answer("❌ Ошибка при обновлении задачи")
    
    except Exception as e:
        logger.error(f"Ошибка в callback_complete_task: {e}")
        await callback.answer("❌ Произошла ошибка")

# ========== УДАЛЕНИЕ ЗАДАЧ ==========

@dp.message(Command("delete"))
@dp.message(F.text.lower() == "🗑 удалить")
async def cmd_delete(message: types.Message):
    """Меню для удаления задач"""
    user_id = message.from_user.id
    tasks = db.get_tasks(user_id, show_completed=True)  # Все задачи
    
    if not tasks:
        await message.answer(
            "📭 <b>Нет задач для удаления!</b>"
        )
        return
    
    keyboard = create_tasks_keyboard(tasks, action="delete")
    await message.answer(
        "🗑 <b>Выберите задачу для удаления:</b>",
        reply_markup=keyboard
    )

@dp.callback_query(F.data.startswith("delete_"))
async def callback_delete_task(callback: CallbackQuery):
    """Обработка нажатия на кнопку удаления задачи"""
    try:
        task_id = int(callback.data.split("_")[1])
        user_id = callback.from_user.id
        
        # Получаем задачу перед удалением (для информации)
        task = db.get_task_by_id(user_id, task_id)
        if not task:
            await callback.answer("❌ Задача не найдена!")
            return
        
        task_text = task[1]
        
        # Удаляем задачу
        if db.delete_task(user_id, task_id):
            # Получаем обновленный список
            tasks = db.get_tasks(user_id, show_completed=True)
            
            await callback.message.edit_text(
                f"🗑 <b>Задача удалена!</b>\n\n"
                f"<code>{task_text}</code>\n\n"
                f"Осталось задач: {len(tasks)}",
            )
            await callback.answer("🗑 Задача удалена!")
        else:
            await callback.answer("❌ Ошибка при удалении задачи")
    
    except Exception as e:
        logger.error(f"Ошибка в callback_delete_task: {e}")
        await callback.answer("❌ Произошла ошибка")

# ========== СТАТИСТИКА ==========

@dp.message(Command("stats"))
@dp.message(F.text.lower() == "📊 статистика")
async def cmd_stats(message: types.Message):
    """Показ статистики"""
    user_id = message.from_user.id
    stats = db.get_stats(user_id)
    
    # Получаем последние задачи
    recent_tasks = db.get_recent_tasks(user_id, limit=3)
    
    stats_text = (
        "📊 <b>Ваша статистика:</b>\n\n"
        f"• <b>Всего задач:</b> {stats['total']}\n"
        f"• <b>Активных:</b> {stats['active']}\n"
        f"• <b>Выполнено:</b> {stats['completed']}\n"
        f"• <b>Прогресс:</b> {stats['completed']}/{stats['total']}\n"
        f"• <b>Последняя активность:</b> {stats['last_activity']}\n\n"
    )
    
    if stats['total'] > 0:
        percentage = (stats['completed'] / stats['total']) * 100
        stats_text += f"📈 <b>Продуктивность:</b> {percentage:.1f}%\n\n"
        
        if recent_tasks:
            stats_text += "<b>Последние задачи:</b>\n"
            for task in recent_tasks:
                stats_text += f"{format_task(task)}\n"
    
    keyboard = InlineKeyboardBuilder()
    keyboard.button(text="🧹 Очистить выполненные", callback_data="clear_completed")
    keyboard.adjust(1)
    
    await message.answer(stats_text, reply_markup=keyboard.as_markup())

# ========== ПОИСК ЗАДАЧ ==========

@dp.message(Command("search"))
async def cmd_search(message: types.Message, state: FSMContext):
    """Начало поиска задач"""
    await state.set_state(SearchState.waiting_for_query)
    await message.answer(
        "🔍 <b>Введите текст для поиска:</b>\n\n"
        "<i>Бот найдет задачи, содержащие этот текст</i>",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[[
                InlineKeyboardButton(text="❌ Отмена", callback_data="cancel")
            ]]
        )
    )

@dp.message(SearchState.waiting_for_query)
async def process_search(message: types.Message, state: FSMContext):
    """Обработка поискового запроса"""
    user_id = message.from_user.id
    search_query = message.text.strip()
    
    if not search_query:
        await message.answer("❌ Поисковый запрос не может быть пустым!")
        return
    
    if len(search_query) < 2:
        await message.answer("❌ Введите минимум 2 символа для поиска!")
        return
    
    tasks = db.search_tasks(user_id, search_query)
    
    if not tasks:
        await message.answer(
            f"🔍 <b>По запросу \"{search_query}\" ничего не найдено</b>",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[[
                    InlineKeyboardButton(text="🔍 Новый поиск", callback_data="search_tasks")
                ]]
            )
        )
        await state.clear()
        return
    
    search_text = f"🔍 <b>Результаты поиска \"{search_query}\":</b>\n\n"
    
    for task in tasks[:10]:  # Ограничиваем показ
        search_text += f"{format_task(task)}\n"
    
    if len(tasks) > 10:
        search_text += f"\n... и ещё {len(tasks) - 10} задач"
    
    keyboard = InlineKeyboardBuilder()
    keyboard.button(text="🔍 Новый поиск", callback_data="search_tasks")
    
    await message.answer(search_text, reply_markup=keyboard.as_markup())
    await state.clear()

# ========== ОЧИСТКА ВЫПОЛНЕННЫХ ==========

@dp.message(Command("clear"))
async def cmd_clear(message: types.Message):
    """Очистка выполненных задач"""
    user_id = message.from_user.id
    
    # Подтверждение
    keyboard = InlineKeyboardBuilder()
    keyboard.button(text="✅ Да, очистить", callback_data="confirm_clear")
    keyboard.button(text="❌ Нет, отмена", callback_data="cancel")
    keyboard.adjust(2)
    
    await message.answer(
        "🧹 <b>Вы уверены, что хотите очистить все выполненные задачи?</b>\n\n"
        "<i>Это действие нельзя отменить!</i>",
        reply_markup=keyboard.as_markup()
    )

# ========== INLINE-КОЛБЭКИ ==========

@dp.callback_query(F.data == "show_tasks")
async def callback_show_tasks(callback: CallbackQuery):
    """Колбэк для показа задач"""
    await cmd_list(callback.message)
    await callback.answer()

@dp.callback_query(F.data == "add_task")
async def callback_add_task(callback: CallbackQuery, state: FSMContext):
    """Колбэк для добавления задачи"""
    await cmd_add(callback.message, state)
    await callback.answer()

@dp.callback_query(F.data == "complete_task_menu")
async def callback_complete_menu(callback: CallbackQuery):
    """Колбэк для меню выполнения"""
    await cmd_done(callback.message)
    await callback.answer()

@dp.callback_query(F.data == "delete_task_menu")
async def callback_delete_menu(callback: CallbackQuery):
    """Колбэк для меню удаления"""
    await cmd_delete(callback.message)
    await callback.answer()

@dp.callback_query(F.data == "search_tasks")
async def callback_search_tasks(callback: CallbackQuery, state: FSMContext):
    """Колбэк для поиска"""
    await cmd_search(callback.message, state)
    await callback.answer()

@dp.callback_query(F.data == "clear_completed")
async def callback_clear_completed(callback: CallbackQuery):
    """Колбэк для очистки выполненных"""
    await cmd_clear(callback.message)
    await callback.answer()

@dp.callback_query(F.data == "confirm_clear")
async def callback_confirm_clear(callback: CallbackQuery):
    """Подтверждение очистки выполненных задач"""
    user_id = callback.from_user.id
    deleted_count = db.clear_completed_tasks(user_id)
    
    if deleted_count > 0:
        await callback.message.edit_text(
            f"🧹 <b>Удалено выполненных задач:</b> {deleted_count}\n\n"
            f"Все выполненные задачи были очищены."
        )
    else:
        await callback.message.edit_text(
            "🤷 <b>Нет выполненных задач для очистки</b>"
        )
    
    await callback.answer()

@dp.callback_query(F.data == "cancel")
async def callback_cancel(callback: CallbackQuery, state: FSMContext):
    """Колбэк для отмены действий"""
    await state.clear()
    await callback.message.edit_text(
        "❌ <b>Действие отменено</b>"
    )
    await callback.answer()

@dp.callback_query(F.data == "menu")
async def callback_menu(callback: CallbackQuery):
    """Колбэк для возврата в меню"""
    await cmd_start(callback.message)
    await callback.answer()

# ========== ОБРАБОТКА ТЕКСТОВЫХ СООБЩЕНИЙ ==========

@dp.message(F.text)
async def handle_text_messages(message: types.Message):
    """Обработка текстовых сообщений (не команд)"""
    text = message.text.lower()

@dp.errors()
async def error_handler(exception: Exception):
    """Глобальный обработчик ошибок"""
    logger.error(f"Произошла ошибка: {exception}")
    return True

# ========== ЗАПУСК БОТА ==========

async def main():
    """Основная функция запуска бота"""
    logger.info("Запуск To-Do бота...")
    
    await bot.delete_webhook(drop_pending_updates=True)
    
    # Запускаем поллинг
    await dp.start_polling(bot)

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("Бот остановлен пользователем")
    except Exception as e:
        logger.error(f"Критическая ошибка: {e}")