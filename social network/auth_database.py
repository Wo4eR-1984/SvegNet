import sqlite3
import os

def init_auth_db():
    """Инициализация базы данных аутентификации"""
    db_path = 'auth.db'
    
    if not os.path.exists(db_path):
        print(f"Creating auth database: {db_path}")
    
    conn = None
    try:
        conn = sqlite3.connect(db_path)
        conn.execute('PRAGMA journal_mode=WAL')
        conn.execute('PRAGMA foreign_keys=ON')
        conn.execute('PRAGMA busy_timeout=5000')
        
        c = conn.cursor()
        
        # Таблица пользователей (только данные для аутентификации)
        c.execute('''CREATE TABLE IF NOT EXISTS users
                     (id INTEGER PRIMARY KEY AUTOINCREMENT,
                      username TEXT UNIQUE NOT NULL,
                      email TEXT UNIQUE NOT NULL,
                      password_hash TEXT NOT NULL,
                      created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)''')
        
        # Таблица сессий (для Flask-Login)
        c.execute('''CREATE TABLE IF NOT EXISTS sessions
                     (id INTEGER PRIMARY KEY AUTOINCREMENT,
                      user_id INTEGER NOT NULL,
                      session_token TEXT UNIQUE NOT NULL,
                      created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                      expires_at TIMESTAMP,
                      FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE)''')
        
        # Индексы
        c.execute('CREATE INDEX IF NOT EXISTS idx_auth_users_username ON users(username)')
        c.execute('CREATE INDEX IF NOT EXISTS idx_auth_users_email ON users(email)')
        c.execute('CREATE INDEX IF NOT EXISTS idx_auth_sessions_token ON sessions(session_token)')
        
        conn.commit()
        print("Auth database initialized successfully")
        
    except Exception as e:
        print(f"Error initializing auth database: {e}")
        if conn:
            conn.rollback()
    finally:
        if conn:
            conn.close()

def get_auth_db():
    """Получение соединения с базой аутентификации"""
    conn = sqlite3.connect('auth.db')
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA journal_mode=WAL')
    conn.execute('PRAGMA foreign_keys=ON')
    conn.execute('PRAGMA busy_timeout=5000')
    return conn