# Сохраните как check_db.py и запустите
import sqlite3

print("=" * 50)
print("Проверка auth.db")
print("=" * 50)

try:
    conn = sqlite3.connect('auth.db')
    cursor = conn.cursor()
    
    # Проверяем таблицу users
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='users'")
    if cursor.fetchone():
        print("✅ Таблица users существует")
        cursor.execute("PRAGMA table_info(users)")
        columns = cursor.fetchall()
        print("   Колонки:", [col[1] for col in columns])
        
        cursor.execute("SELECT COUNT(*) FROM users")
        count = cursor.fetchone()[0]
        print(f"   Записей: {count}")
    else:
        print("❌ Таблица users не существует!")
    
    conn.close()
except Exception as e:
    print(f"❌ Ошибка: {e}")

print("\n" + "=" * 50)
print("Проверка social.db")
print("=" * 50)

try:
    conn = sqlite3.connect('social.db')
    cursor = conn.cursor()
    
    # Проверяем таблицы
    tables = ['profiles', 'posts', 'likes', 'comments', 'follows']
    for table in tables:
        cursor.execute(f"SELECT name FROM sqlite_master WHERE type='table' AND name='{table}'")
        if cursor.fetchone():
            print(f"✅ Таблица {table} существует")
            cursor.execute(f"SELECT COUNT(*) FROM {table}")
            count = cursor.fetchone()[0]
            print(f"   Записей: {count}")
        else:
            print(f"❌ Таблица {table} не существует!")
    
    conn.close()
except Exception as e:
    print(f"❌ Ошибка: {e}")