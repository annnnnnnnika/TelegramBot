import sqlite3
import logging
from typing import List, Tuple, Optional, Any

logger = logging.getLogger(__name__)

class Database:
    def __init__(self, db_file: str = 'tasks.db'):
        """Инициализация базы данных"""
        self.db_file = db_file
        self.init_db()
    
    def get_connection(self):
        """Создает соединение с базой данных"""
        conn = sqlite3.connect(self.db_file)
        conn.row_factory = sqlite3.Row  # Для доступа к колонкам по имени
        return conn
    
    def init_db(self):
        """Инициализирует базу данных и создает таблицы"""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            
            # Создаем таблицу задач
            cursor.execute('''
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                task TEXT NOT NULL,
                completed BOOLEAN DEFAULT FALSE,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            ''')
            
            # Создаем индекс для быстрого поиска по user_id
            cursor.execute('''
            CREATE INDEX IF NOT EXISTS idx_user_id ON tasks(user_id)
            ''')
            
            # Создаем индекс для сортировки
            cursor.execute('''
            CREATE INDEX IF NOT EXISTS idx_created_at ON tasks(created_at DESC)
            ''')
            
            conn.commit()
            logger.info("База данных инициализирована успешно")
    
    # ========== ОСНОВНЫЕ МЕТОДЫ ДЛЯ ЗАДАЧ ==========
    
    def add_task(self, user_id: int, task_text: str) -> int:
        """Добавляет новую задачу и возвращает её ID"""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO tasks (user_id, task) VALUES (?, ?)",
                (user_id, task_text)
            )
            conn.commit()
            return cursor.lastrowid
    
    def get_tasks(self, user_id: int, show_completed: bool = False) -> List[Tuple]:
        """Получает задачи пользователя"""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            
            if show_completed:
                # Все задачи
                cursor.execute(
                    """
                    SELECT id, task, completed, 
                           strftime('%d.%m.%Y %H:%M', created_at) as created_at
                    FROM tasks 
                    WHERE user_id = ? 
                    ORDER BY completed, created_at DESC
                    """,
                    (user_id,)
                )
            else:
                # Только активные задачи
                cursor.execute(
                    """
                    SELECT id, task, completed, 
                           strftime('%d.%m.%Y %H:%M', created_at) as created_at
                    FROM tasks 
                    WHERE user_id = ? AND completed = FALSE 
                    ORDER BY created_at DESC
                    """,
                    (user_id,)
                )
            
            return cursor.fetchall()
    
    def get_task_by_id(self, user_id: int, task_id: int) -> Optional[Tuple]:
        """Получает конкретную задачу по ID"""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT id, task, completed FROM tasks WHERE id = ? AND user_id = ?",
                (task_id, user_id)
            )
            return cursor.fetchone()
    
    def complete_task(self, user_id: int, task_id: int) -> bool:
        """Отмечает задачу как выполненную"""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE tasks SET completed = TRUE WHERE id = ? AND user_id = ?",
                (task_id, user_id)
            )
            conn.commit()
            return cursor.rowcount > 0
    
    def delete_task(self, user_id: int, task_id: int) -> bool:
        """Удаляет задачу"""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "DELETE FROM tasks WHERE id = ? AND user_id = ?",
                (task_id, user_id)
            )
            conn.commit()
            return cursor.rowcount > 0
    
    def clear_completed_tasks(self, user_id: int) -> int:
        """Удаляет все выполненные задачи и возвращает количество удаленных"""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "DELETE FROM tasks WHERE user_id = ? AND completed = TRUE",
                (user_id,)
            )
            conn.commit()
            return cursor.rowcount
    
    # ========== СТАТИСТИКА ==========
    
    def get_stats(self, user_id: int) -> dict:
        """Получает статистику по задачам пользователя"""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            
            # Общее количество задач
            cursor.execute(
                "SELECT COUNT(*) FROM tasks WHERE user_id = ?",
                (user_id,)
            )
            total = cursor.fetchone()[0]
            
            # Количество выполненных задач
            cursor.execute(
                "SELECT COUNT(*) FROM tasks WHERE user_id = ? AND completed = TRUE",
                (user_id,)
            )
            completed = cursor.fetchone()[0]
            
            # Последняя активность
            cursor.execute(
                """
                SELECT strftime('%d.%m.%Y %H:%M', MAX(created_at)) 
                FROM tasks WHERE user_id = ?
                """,
                (user_id,)
            )
            last_activity = cursor.fetchone()[0]
            
            return {
                'total': total,
                'completed': completed,
                'active': total - completed,
                'last_activity': last_activity or 'Нет активностей'
            }
    
    # ========== ПОИСК И ФИЛЬТРАЦИЯ ==========
    
    def search_tasks(self, user_id: int, search_query: str) -> List[Tuple]:
        """Ищет задачи по тексту"""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            search_lower = f'%{search_query.lower()}%'

            cursor.execute(
                """
                SELECT id, task, completed 
                FROM tasks 
                WHERE user_id = ? AND task LIKE ? 
                ORDER BY created_at DESC
                """,
                (user_id, search_lower)

            )
            return cursor.fetchall()
    
    def get_recent_tasks(self, user_id: int, limit: int = 5) -> List[Tuple]:
        """Получает последние задачи"""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT id, task, completed 
                FROM tasks 
                WHERE user_id = ? 
                ORDER BY created_at DESC 
                LIMIT ?
                """,
                (user_id, limit)
            )
            return cursor.fetchall()
    
    # ========== АДМИНИСТРАТИВНЫЕ ФУНКЦИИ ==========
    
    def backup_database(self, backup_file: str = 'tasks_backup.db'):
        """Создает резервную копию базы данных"""
        import shutil
        shutil.copy2(self.db_file, backup_file)
        logger.info(f"Создана резервная копия: {backup_file}")
        return backup_file
    
    def get_all_users(self) -> List[int]:
        """Получает список всех пользователей """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT DISTINCT user_id FROM tasks")
            return [row[0] for row in cursor.fetchall()]


# Создаем глобальный экземпляр базы данных
db = Database()