import sqlite3
from datetime import datetime
import os

def init_db():
    """Инициализация основной базы данных социальной сети"""
    db_path = 'social.db'
    
    if not os.path.exists(db_path):
        print(f"Creating social database: {db_path}")
    
    conn = None
    try:
        conn = sqlite3.connect(db_path)
        conn.execute('PRAGMA journal_mode=WAL')
        conn.execute('PRAGMA foreign_keys=ON')
        conn.execute('PRAGMA busy_timeout=5000')
        
        c = conn.cursor()
        
        # Таблица профилей пользователей (публичные данные)
        c.execute('''CREATE TABLE IF NOT EXISTS profiles
                     (id INTEGER PRIMARY KEY AUTOINCREMENT,
                      user_id INTEGER UNIQUE NOT NULL,
                      bio TEXT DEFAULT '',
                      avatar TEXT DEFAULT 'default.png',
                      updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)''')
        
        # Таблица постов
        c.execute('''CREATE TABLE IF NOT EXISTS posts
                     (id INTEGER PRIMARY KEY AUTOINCREMENT,
                      user_id INTEGER NOT NULL,
                      content TEXT NOT NULL,
                      image TEXT,
                      created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)''')
        
        # Таблица лайков
        c.execute('''CREATE TABLE IF NOT EXISTS likes
                     (id INTEGER PRIMARY KEY AUTOINCREMENT,
                      user_id INTEGER NOT NULL,
                      post_id INTEGER NOT NULL,
                      created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                      UNIQUE(user_id, post_id))''')
        
        # Таблица подписок
        c.execute('''CREATE TABLE IF NOT EXISTS follows
                     (id INTEGER PRIMARY KEY AUTOINCREMENT,
                      follower_id INTEGER NOT NULL,
                      followed_id INTEGER NOT NULL,
                      created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                      UNIQUE(follower_id, followed_id))''')
        
        # Таблица комментариев
        c.execute('''CREATE TABLE IF NOT EXISTS comments
                     (id INTEGER PRIMARY KEY AUTOINCREMENT,
                      user_id INTEGER NOT NULL,
                      post_id INTEGER NOT NULL,
                      content TEXT NOT NULL,
                      created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)''')
        
        # Индексы для оптимизации
        c.execute('CREATE INDEX IF NOT EXISTS idx_profiles_user_id ON profiles(user_id)')
        c.execute('CREATE INDEX IF NOT EXISTS idx_posts_user_id ON posts(user_id)')
        c.execute('CREATE INDEX IF NOT EXISTS idx_posts_created_at ON posts(created_at)')
        c.execute('CREATE INDEX IF NOT EXISTS idx_likes_post_id ON likes(post_id)')
        c.execute('CREATE INDEX IF NOT EXISTS idx_likes_user_id ON likes(user_id)')
        c.execute('CREATE INDEX IF NOT EXISTS idx_follows_follower ON follows(follower_id)')
        c.execute('CREATE INDEX IF NOT EXISTS idx_follows_followed ON follows(followed_id)')
        c.execute('CREATE INDEX IF NOT EXISTS idx_comments_post_id ON comments(post_id)')
        c.execute('CREATE INDEX IF NOT EXISTS idx_comments_user_id ON comments(user_id)')
        
        # НОВАЯ ТАБЛИЦА: Чаты (диалоги)
        c.execute('''CREATE TABLE IF NOT EXISTS chats
                     (id INTEGER PRIMARY KEY AUTOINCREMENT,
                      user1_id INTEGER NOT NULL,
                      user2_id INTEGER NOT NULL,
                      created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                      updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                      UNIQUE(user1_id, user2_id))''')
        
        # НОВАЯ ТАБЛИЦА: Сообщения
        c.execute('''CREATE TABLE IF NOT EXISTS messages
                     (id INTEGER PRIMARY KEY AUTOINCREMENT,
                      chat_id INTEGER NOT NULL,
                      sender_id INTEGER NOT NULL,
                      receiver_id INTEGER NOT NULL,
                      content TEXT NOT NULL,
                      is_read INTEGER DEFAULT 0,
                      created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                      FOREIGN KEY (chat_id) REFERENCES chats (id) ON DELETE CASCADE)''')
        
        # Индексы для сообщений
        c.execute('CREATE INDEX IF NOT EXISTS idx_chats_user1 ON chats(user1_id)')
        c.execute('CREATE INDEX IF NOT EXISTS idx_chats_user2 ON chats(user2_id)')
        c.execute('CREATE INDEX IF NOT EXISTS idx_chats_updated ON chats(updated_at)')
        c.execute('CREATE INDEX IF NOT EXISTS idx_messages_chat ON messages(chat_id)')
        c.execute('CREATE INDEX IF NOT EXISTS idx_messages_sender ON messages(sender_id)')
        c.execute('CREATE INDEX IF NOT EXISTS idx_messages_receiver ON messages(receiver_id)')
        c.execute('CREATE INDEX IF NOT EXISTS idx_messages_created ON messages(created_at)')
        
        conn.commit()
        print("Social database initialized successfully")
        
    except Exception as e:
        print(f"Error initializing social database: {e}")
        if conn:
            conn.rollback()
    finally:
        if conn:
            conn.close()

def get_db():
    """Получение соединения с основной базой данных"""
    conn = sqlite3.connect('social.db')
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA journal_mode=WAL')
    conn.execute('PRAGMA foreign_keys=ON')
    conn.execute('PRAGMA busy_timeout=5000')
    return conn

def cleanup_connections():
    """Очистка старых WAL файлов"""
    try:
        for db_path in ['social.db', 'auth.db']:
            if os.path.exists(db_path):
                conn = sqlite3.connect(db_path)
                conn.execute('PRAGMA wal_checkpoint(TRUNCATE)')
                conn.close()
    except Exception as e:
        print(f"Error cleaning up connections: {e}")