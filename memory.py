"""
Модуль для работы с историей разговоров (memchat)
"""
import sqlite3
import os
from typing import List, Dict
from datetime import datetime


class ChatMemory:
    """Класс для сохранения и управления историей разговоров"""
    
    def __init__(self, db_path: str = "data/chat_memory.db"):
        self.db_path = db_path
        self._init_database()
    
    def _init_database(self):
        """Инициализирует базу данных для хранения истории"""
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS chat_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        """)
        
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_user_id ON chat_history(user_id)
        """)
        
        conn.commit()
        conn.close()
    
    def add_message(self, user_id: int, role: str, content: str):
        """
        Добавляет сообщение в историю
        
        Args:
            user_id: ID пользователя Telegram
            role: Роль отправителя ('user' или 'assistant')
            content: Текст сообщения
        """
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            cursor.execute("""
                INSERT INTO chat_history (user_id, role, content)
                VALUES (?, ?, ?)
            """, (user_id, role, content))
            
            conn.commit()
            conn.close()
        except sqlite3.Error as e:
            print(f"Ошибка при сохранении сообщения: {e}")
    
    def get_history(self, user_id: int, limit: int = 20) -> List[Dict[str, str]]:
        """
        Получает историю разговора пользователя
        
        Args:
            user_id: ID пользователя Telegram
            limit: Максимальное количество сообщений
            
        Returns:
            Список словарей с ключами 'role' и 'content'
        """
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            cursor.execute("""
                SELECT role, content FROM chat_history
                WHERE user_id = ?
                ORDER BY timestamp ASC
                LIMIT ?
            """, (user_id, limit))
            
            history = []
            for row in cursor.fetchall():
                history.append({
                    'role': row[0],
                    'content': row[1]
                })
            
            conn.close()
            return history
        except sqlite3.Error as e:
            print(f"Ошибка при получении истории: {e}")
            return []
    
    def clear_history(self, user_id: int):
        """
        Очищает историю разговора пользователя
        
        Args:
            user_id: ID пользователя Telegram
        """
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            cursor.execute("""
                DELETE FROM chat_history WHERE user_id = ?
            """, (user_id,))
            
            conn.commit()
            conn.close()
        except sqlite3.Error as e:
            print(f"Ошибка при очистке истории: {e}")




