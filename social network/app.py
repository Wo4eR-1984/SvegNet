from flask import Flask, render_template, request, redirect, url_for, flash, jsonify, send_from_directory, make_response
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from database import init_db, get_db, cleanup_connections
from auth_database import init_auth_db, get_auth_db
from datetime import datetime
import os
import time
import sqlite3
import sys
from urllib.parse import unquote

# Настройка кодировки для вывода
if sys.stdout.encoding != 'utf-8':
    sys.stdout.reconfigure(encoding='utf-8')

app = Flask(__name__)
app.config['SECRET_KEY'] = 'your-secret-key-here-change-in-production'
app.config['UPLOAD_FOLDER'] = 'static/uploads'
app.config['AVATARS_FOLDER'] = 'static/avatars'
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16MB
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp'}

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

# Создаем необходимые папки
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
os.makedirs(app.config['AVATARS_FOLDER'], exist_ok=True)

# Создаем дефолтный аватар если его нет
default_avatar_path = os.path.join(app.config['AVATARS_FOLDER'], 'default.png')
if not os.path.exists(default_avatar_path):
    try:
        from PIL import Image
        img = Image.new('RGB', (200, 200), color='#e0e0e0')
        img.save(default_avatar_path)
    except ImportError:
        # Создаем пустой файл если PIL не установлен
        with open(default_avatar_path, 'w') as f:
            pass

# Инициализация Flask-Login
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'
login_manager.login_message = 'Пожалуйста, войдите для доступа к этой странице.'

# Класс пользователя
class User(UserMixin):
    def __init__(self, user_data, profile_data=None):
        self.id = user_data['id']
        self.username = user_data['username']
        self.email = user_data['email']
        self.bio = profile_data['bio'] if profile_data else ''
        self.avatar = profile_data['avatar'] if profile_data else 'default.png'

@login_manager.user_loader
def load_user(user_id):
    auth_db = None
    social_db = None
    try:
        auth_db = sqlite3.connect('auth.db')
        auth_db.row_factory = sqlite3.Row
        
        user_data = auth_db.execute(
            'SELECT * FROM users WHERE id = ?', (user_id,)
        ).fetchone()
        
        if not user_data:
            return None
        
        social_db = sqlite3.connect('social.db')
        social_db.row_factory = sqlite3.Row
        
        profile_data = social_db.execute(
            'SELECT * FROM profiles WHERE user_id = ?', (user_id,)
        ).fetchone()
        
        return User(user_data, profile_data)
        
    except Exception as e:
        print(f"Error loading user: {e}")
        return None
    finally:
        if auth_db:
            auth_db.close()
        if social_db:
            social_db.close()

# Инициализация баз данных
try:
    init_db()
    init_auth_db()
    print("Databases initialized successfully")
except Exception as e:
    print(f"Error initializing databases: {e}")

# Вспомогательные функции для работы с БД
def execute_db_query(query, params=None, fetch_one=False, fetch_all=False, commit=False):
    """Выполнение запроса к основной базе данных"""
    db = None
    try:
        db = get_db()
        
        if params:
            cursor = db.execute(query, params)
        else:
            cursor = db.execute(query)
        
        if commit:
            db.commit()
            return cursor.lastrowid if cursor else None
        
        if fetch_one:
            result = cursor.fetchone()
            return result
        
        if fetch_all:
            results = cursor.fetchall()
            return results
        
        return None
        
    except Exception as e:
        print(f"Database error: {e}")
        if db and commit:
            db.rollback()
        raise e
    finally:
        if db:
            db.close()

def execute_auth_query(query, params=None, fetch_one=False, fetch_all=False, commit=False):
    """Выполнение запроса к базе аутентификации"""
    db = None
    try:
        db = get_auth_db()
        
        if params:
            cursor = db.execute(query, params)
        else:
            cursor = db.execute(query)
        
        if commit:
            db.commit()
            return cursor.lastrowid if cursor else None
        
        if fetch_one:
            result = cursor.fetchone()
            return result
        
        if fetch_all:
            results = cursor.fetchall()
            return results
        
        return None
        
    except Exception as e:
        print(f"Auth database error: {e}")
        if db and commit:
            db.rollback()
        raise e
    finally:
        if db:
            db.close()

# ============================================
# МАРШРУТЫ
# ============================================

@app.route('/')
def index():
    posts = []
    error = None
    
    try:
        # Получаем посты из social.db
        social_db = sqlite3.connect('social.db')
        social_db.row_factory = sqlite3.Row
        
        if current_user.is_authenticated:
            query = '''
                SELECT 
                    posts.*,
                    profiles.avatar,
                    (SELECT COUNT(*) FROM likes WHERE likes.post_id = posts.id) as likes_count,
                    (SELECT COUNT(*) FROM likes WHERE likes.post_id = posts.id AND likes.user_id = ?) as is_liked
                FROM posts 
                LEFT JOIN profiles ON posts.user_id = profiles.user_id
                ORDER BY posts.created_at DESC
            '''
            posts_data = social_db.execute(query, (current_user.id,)).fetchall()
        else:
            query = '''
                SELECT 
                    posts.*,
                    profiles.avatar,
                    (SELECT COUNT(*) FROM likes WHERE likes.post_id = posts.id) as likes_count,
                    0 as is_liked
                FROM posts 
                LEFT JOIN profiles ON posts.user_id = profiles.user_id
                ORDER BY posts.created_at DESC
            '''
            posts_data = social_db.execute(query).fetchall()
        
        social_db.close()
        
        # Получаем имена пользователей из auth.db
        if posts_data:
            auth_db = sqlite3.connect('auth.db')
            auth_db.row_factory = sqlite3.Row
            
            # Собираем все user_id
            user_ids = list(set([post['user_id'] for post in posts_data]))
            
            # Получаем имена пользователей
            users = {}
            for user_id in user_ids:
                user = auth_db.execute(
                    'SELECT id, username FROM users WHERE id = ?', 
                    (user_id,)
                ).fetchone()
                if user:
                    users[user['id']] = user['username']
            
            auth_db.close()
            
            # Формируем список постов
            for post in posts_data:
                posts.append({
                    'id': post['id'],
                    'user_id': post['user_id'],
                    'username': users.get(post['user_id'], 'Unknown'),
                    'content': post['content'],
                    'image': post['image'],
                    'avatar': post['avatar'] or 'default.png',
                    'likes_count': post['likes_count'],
                    'is_liked': post['is_liked'],
                    'created_at': post['created_at']
                })
        
    except Exception as e:
        print(f"ERROR in index: {e}")
        import traceback
        traceback.print_exc()
        error = str(e)
        flash(f'Произошла ошибка при загрузке ленты: {error}')
    
    return render_template('index.html', posts=posts)

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        email = request.form.get('email', '').strip()
        password = request.form.get('password', '')
        
        # Валидация
        if not username or not email or not password:
            flash('Все поля обязательны для заполнения')
            return redirect(url_for('register'))
        
        if len(username) < 3:
            flash('Имя пользователя должно содержать минимум 3 символа')
            return redirect(url_for('register'))
        
        if len(password) < 6:
            flash('Пароль должен содержать минимум 6 символов')
            return redirect(url_for('register'))
        
        auth_db = None
        social_db = None
        
        try:
            auth_db = sqlite3.connect('auth.db')
            auth_db.row_factory = sqlite3.Row
            
            # Проверка существующего пользователя
            existing_user = auth_db.execute(
                'SELECT id FROM users WHERE email = ?', 
                (email,)
            ).fetchone()
            
            if existing_user:
                flash('Пользователь с таким email уже существует')
                return redirect(url_for('register'))
            
            # Создаем пользователя
            password_hash = generate_password_hash(password)
            cursor = auth_db.execute(
                'INSERT INTO users (username, email, password_hash) VALUES (?, ?, ?)',
                (username, email, password_hash)
            )
            user_id = cursor.lastrowid
            auth_db.commit()
            
            # Создаем профиль
            social_db = sqlite3.connect('social.db')
            social_db.execute(
                'INSERT INTO profiles (user_id) VALUES (?)',
                (user_id,)
            )
            social_db.commit()
            
            flash('Регистрация успешна! Теперь вы можете войти.')
            return redirect(url_for('login'))
            
        except Exception as e:
            print(f"Error in register: {e}")
            if auth_db:
                auth_db.rollback()
            if social_db:
                social_db.rollback()
            flash('Произошла ошибка при регистрации')
        finally:
            if auth_db:
                auth_db.close()
            if social_db:
                social_db.close()
    
    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        
        if not username or not password:
            flash('Введите имя пользователя и пароль')
            return redirect(url_for('login'))
        
        auth_db = None
        social_db = None
        
        try:
            auth_db = sqlite3.connect('auth.db')
            auth_db.row_factory = sqlite3.Row
            
            user_data = auth_db.execute(
                'SELECT * FROM users WHERE username = ?', 
                (username,)
            ).fetchone()
            
            if user_data and check_password_hash(user_data['password_hash'], password):
                social_db = sqlite3.connect('social.db')
                social_db.row_factory = sqlite3.Row
                
                profile_data = social_db.execute(
                    'SELECT * FROM profiles WHERE user_id = ?', 
                    (user_data['id'],)
                ).fetchone()
                
                user_obj = User(user_data, profile_data)
                login_user(user_obj, remember=True)
                
                next_page = request.args.get('next')
                flash(f'Добро пожаловать, {username}!')
                return redirect(next_page or url_for('index'))
            
            flash('Неверное имя пользователя или пароль')
            
        except Exception as e:
            print(f"Error in login: {e}")
            flash('Произошла ошибка при входе')
        finally:
            if auth_db:
                auth_db.close()
            if social_db:
                social_db.close()
    
    return render_template('login.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    flash('Вы вышли из системы')
    return redirect(url_for('index'))

@app.route('/profile/<username>')
def profile(username):
    try:
        # Получаем пользователя из auth.db
        auth_db = sqlite3.connect('auth.db')
        auth_db.row_factory = sqlite3.Row
        
        user_data = auth_db.execute(
            'SELECT * FROM users WHERE username = ?', 
            (username,)
        ).fetchone()
        auth_db.close()
        
        if not user_data:
            flash('Пользователь не найден')
            return redirect(url_for('index'))
        
        # Получаем профиль из social.db
        profile_data = execute_db_query(
            'SELECT * FROM profiles WHERE user_id = ?', 
            (user_data['id'],), 
            fetch_one=True
        )
        
        user = {
            'id': user_data['id'],
            'username': user_data['username'],
            'email': user_data['email'],
            'bio': profile_data['bio'] if profile_data else '',
            'avatar': profile_data['avatar'] if profile_data else 'default.png',
            'created_at': user_data['created_at']
        }
        
        # Получаем посты
        posts = execute_db_query('''
            SELECT posts.*, 
                   (SELECT COUNT(*) FROM likes WHERE likes.post_id = posts.id) as likes_count,
                   (SELECT COUNT(*) FROM likes WHERE likes.post_id = posts.id AND likes.user_id = ?) as is_liked
            FROM posts 
            WHERE user_id = ?
            ORDER BY created_at DESC
        ''', (current_user.id if current_user.is_authenticated else 0, user['id']), 
        fetch_all=True)
        
        # Счетчики подписок
        followers_count = execute_db_query(
            'SELECT COUNT(*) as count FROM follows WHERE followed_id = ?', 
            (user['id'],), 
            fetch_one=True
        )
        
        following_count = execute_db_query(
            'SELECT COUNT(*) as count FROM follows WHERE follower_id = ?', 
            (user['id'],), 
            fetch_one=True
        )
        
        # Проверка подписки
        is_following = False
        if current_user.is_authenticated:
            follow = execute_db_query(
                'SELECT id FROM follows WHERE follower_id = ? AND followed_id = ?',
                (current_user.id, user['id']),
                fetch_one=True
            )
            is_following = follow is not None
        
        return render_template('profile.html', 
                             user=user, 
                             posts=posts or [], 
                             is_following=is_following,
                             followers_count=followers_count['count'] if followers_count else 0,
                             following_count=following_count['count'] if following_count else 0)
                             
    except Exception as e:
        print(f"Error in profile: {e}")
        flash('Произошла ошибка при загрузке профиля')
        return redirect(url_for('index'))

@app.route('/edit_profile', methods=['GET', 'POST'])
@login_required
def edit_profile():
    if request.method == 'POST':
        bio = request.form.get('bio', '').strip()
        avatar_file = request.files.get('avatar')
        
        try:
            # Обновляем био
            execute_db_query(
                'UPDATE profiles SET bio = ?, updated_at = CURRENT_TIMESTAMP WHERE user_id = ?', 
                (bio, current_user.id),
                commit=True
            )
            
            # Загружаем аватар
            if avatar_file and avatar_file.filename and allowed_file(avatar_file.filename):
                # Удаляем старый аватар
                current_profile = execute_db_query(
                    'SELECT avatar FROM profiles WHERE user_id = ?', 
                    (current_user.id,), 
                    fetch_one=True
                )
                
                if current_profile and current_profile['avatar'] != 'default.png':
                    old_path = os.path.join(app.config['AVATARS_FOLDER'], current_profile['avatar'])
                    if os.path.exists(old_path):
                        os.remove(old_path)
                
                # Сохраняем новый
                filename = secure_filename(avatar_file.filename)
                avatar_filename = f"avatar_{current_user.id}_{int(time.time())}_{filename}"
                avatar_file.save(os.path.join(app.config['AVATARS_FOLDER'], avatar_filename))
                
                execute_db_query(
                    'UPDATE profiles SET avatar = ? WHERE user_id = ?', 
                    (avatar_filename, current_user.id),
                    commit=True
                )
            
            flash('Профиль успешно обновлен!')
            return redirect(url_for('profile', username=current_user.username))
            
        except Exception as e:
            print(f"Error in edit_profile: {e}")
            flash('Произошла ошибка при обновлении профиля')
    
    return render_template('edit_profile.html')

@app.route('/create_post', methods=['POST'])
@login_required
def create_post():
    content = request.form.get('content', '').strip()
    image_file = request.files.get('image')
    
    if not content and not image_file:
        flash('Пост не может быть пустым')
        return redirect(url_for('index'))
    
    image_filename = None
    
    try:
        if image_file and image_file.filename and allowed_file(image_file.filename):
            filename = secure_filename(image_file.filename)
            image_filename = f"post_{current_user.id}_{int(time.time())}_{filename}"
            image_file.save(os.path.join(app.config['UPLOAD_FOLDER'], image_filename))
        
        execute_db_query(
            'INSERT INTO posts (user_id, content, image) VALUES (?, ?, ?)',
            (current_user.id, content, image_filename),
            commit=True
        )
        flash('Пост успешно опубликован!')
            
    except Exception as e:
        print(f"Error in create_post: {e}")
        flash('Произошла ошибка при создании поста')
    
    return redirect(url_for('index'))

@app.route('/like/<int:post_id>', methods=['POST'])
@login_required
def like_post(post_id):
    try:
        existing_like = execute_db_query(
            'SELECT id FROM likes WHERE user_id = ? AND post_id = ?',
            (current_user.id, post_id),
            fetch_one=True
        )
        
        if existing_like:
            execute_db_query(
                'DELETE FROM likes WHERE user_id = ? AND post_id = ?',
                (current_user.id, post_id),
                commit=True
            )
            action = 'unliked'
        else:
            execute_db_query(
                'INSERT INTO likes (user_id, post_id) VALUES (?, ?)',
                (current_user.id, post_id),
                commit=True
            )
            action = 'liked'
        
        # Получаем новое количество лайков
        likes_result = execute_db_query(
            'SELECT COUNT(*) as count FROM likes WHERE post_id = ?',
            (post_id,),
            fetch_one=True
        )
        
        likes_count = likes_result['count'] if likes_result else 0
        
        return jsonify({
            'status': 'success', 
            'action': action, 
            'likes_count': likes_count
        })
        
    except Exception as e:
        print(f"Error in like_post: {e}")
        return jsonify({'status': 'error', 'message': 'Произошла ошибка'}), 500

@app.route('/delete_post/<int:post_id>', methods=['POST'])
@login_required
def delete_post(post_id):
    try:
        post = execute_db_query(
            'SELECT * FROM posts WHERE id = ? AND user_id = ?', 
            (post_id, current_user.id),
            fetch_one=True
        )
        
        if not post:
            flash('Пост не найден или вы не можете его удалить')
            return redirect(url_for('index'))
        
        # Удаляем изображение если есть
        if post['image']:
            image_path = os.path.join(app.config['UPLOAD_FOLDER'], post['image'])
            if os.path.exists(image_path):
                os.remove(image_path)
        
        # Удаляем связанные данные
        execute_db_query('DELETE FROM likes WHERE post_id = ?', (post_id,), commit=True)
        execute_db_query('DELETE FROM comments WHERE post_id = ?', (post_id,), commit=True)
        execute_db_query('DELETE FROM posts WHERE id = ?', (post_id,), commit=True)
        
        flash('Пост успешно удален')
            
    except Exception as e:
        print(f"Error in delete_post: {e}")
        flash('Произошла ошибка при удалении поста')
    
    return redirect(url_for('index'))

@app.route('/follow/<username>', methods=['POST'])
@login_required
def follow(username):
    try:
        # Находим пользователя в auth.db
        auth_db = sqlite3.connect('auth.db')
        auth_db.row_factory = sqlite3.Row
        
        user_to_follow = auth_db.execute(
            'SELECT id FROM users WHERE username = ?', 
            (username,)
        ).fetchone()
        auth_db.close()
        
        if not user_to_follow or user_to_follow['id'] == current_user.id:
            flash('Невозможно выполнить подписку')
            return redirect(url_for('profile', username=username))
        
        # Проверяем существующую подписку
        existing_follow = execute_db_query(
            'SELECT id FROM follows WHERE follower_id = ? AND followed_id = ?',
            (current_user.id, user_to_follow['id']),
            fetch_one=True
        )
        
        if existing_follow:
            execute_db_query(
                'DELETE FROM follows WHERE follower_id = ? AND followed_id = ?',
                (current_user.id, user_to_follow['id']),
                commit=True
            )
            flash(f'Вы отписались от {username}')
        else:
            execute_db_query(
                'INSERT INTO follows (follower_id, followed_id) VALUES (?, ?)',
                (current_user.id, user_to_follow['id']),
                commit=True
            )
            flash(f'Вы подписались на {username}')
                
    except Exception as e:
        print(f"Error in follow: {e}")
        flash('Произошла ошибка при выполнении операции')
    
    return redirect(url_for('profile', username=username))

@app.route('/post/<int:post_id>')
def view_post(post_id):
    """Просмотр отдельного поста"""
    try:
        print(f"Viewing post: {post_id}")
        
        # Получаем пост из social.db
        social_db = sqlite3.connect('social.db')
        social_db.row_factory = sqlite3.Row
        
        post = social_db.execute('''
            SELECT posts.*
            FROM posts 
            WHERE posts.id = ?
        ''', (post_id,)).fetchone()
        
        if not post:
            social_db.close()
            flash('Пост не найден')
            return render_template('post_not_found.html', post_id=post_id), 404
        
        # Получаем username из auth.db
        auth_db = sqlite3.connect('auth.db')
        auth_db.row_factory = sqlite3.Row
        
        user = auth_db.execute(
            'SELECT username FROM users WHERE id = ?', 
            (post['user_id'],)
        ).fetchone()
        auth_db.close()
        
        # Получаем avatar из profiles
        profile = social_db.execute(
            'SELECT avatar FROM profiles WHERE user_id = ?',
            (post['user_id'],)
        ).fetchone()
        
        # Собираем данные поста
        post_data = {
            'id': post['id'],
            'user_id': post['user_id'],
            'username': user['username'] if user else 'Unknown',
            'content': post['content'],
            'image': post['image'],
            'avatar': profile['avatar'] if profile else 'default.png',
            'created_at': post['created_at'],
        }
        
        # Счетчики
        likes_count = social_db.execute(
            'SELECT COUNT(*) as count FROM likes WHERE post_id = ?',
            (post_id,)
        ).fetchone()
        post_data['likes_count'] = likes_count['count'] if likes_count else 0
        
        comments_count = social_db.execute(
            'SELECT COUNT(*) as count FROM comments WHERE post_id = ?',
            (post_id,)
        ).fetchone()
        post_data['comments_count'] = comments_count['count'] if comments_count else 0
        
        # Проверяем лайк текущего пользователя
        is_liked = False
        if current_user.is_authenticated:
            like = social_db.execute(
                'SELECT id FROM likes WHERE user_id = ? AND post_id = ?',
                (current_user.id, post_id)
            ).fetchone()
            is_liked = like is not None
        
        # Получаем комментарии
        comments_raw = social_db.execute('''
            SELECT comments.*
            FROM comments 
            WHERE comments.post_id = ?
            ORDER BY comments.created_at ASC
        ''', (post_id,)).fetchall()
        
        social_db.close()
        
        # Формируем список комментариев
        comments = []
        if comments_raw:
            auth_db = sqlite3.connect('auth.db')
            auth_db.row_factory = sqlite3.Row
            social_db = sqlite3.connect('social.db')
            social_db.row_factory = sqlite3.Row
            
            for c in comments_raw:
                c_user = auth_db.execute(
                    'SELECT username FROM users WHERE id = ?',
                    (c['user_id'],)
                ).fetchone()
                
                c_profile = social_db.execute(
                    'SELECT avatar FROM profiles WHERE user_id = ?',
                    (c['user_id'],)
                ).fetchone()
                
                comments.append({
                    'id': c['id'],
                    'content': c['content'],
                    'username': c_user['username'] if c_user else 'Unknown',
                    'avatar': c_profile['avatar'] if c_profile else 'default.png',
                    'created_at': c['created_at']
                })
            
            auth_db.close()
            social_db.close()
        
        return render_template('view_post.html', 
                             post=post_data, 
                             is_liked=is_liked,
                             comments=comments)
                             
    except Exception as e:
        print(f"Error viewing post: {e}")
        import traceback
        traceback.print_exc()
        flash('Произошла ошибка при загрузке поста')
        return render_template('500.html'), 500

@app.route('/post/<int:post_id>/comments', methods=['GET'])
def get_comments(post_id):
    """Получение комментариев к посту"""
    try:
        # Получаем комментарии из social.db
        social_db = sqlite3.connect('social.db')
        social_db.row_factory = sqlite3.Row
        
        comments = social_db.execute('''
            SELECT comments.*
            FROM comments 
            WHERE comments.post_id = ?
            ORDER BY comments.created_at ASC
        ''', (post_id,)).fetchall()
        
        comments_list = []
        if comments:
            # Получаем имена пользователей из auth.db
            auth_db = sqlite3.connect('auth.db')
            auth_db.row_factory = sqlite3.Row
            
            for comment in comments:
                # Получаем username
                user = auth_db.execute(
                    'SELECT username FROM users WHERE id = ?',
                    (comment['user_id'],)
                ).fetchone()
                
                # Получаем avatar из profiles
                profile = social_db.execute(
                    'SELECT avatar FROM profiles WHERE user_id = ?',
                    (comment['user_id'],)
                ).fetchone()
                
                comments_list.append({
                    'id': comment['id'],
                    'content': comment['content'],
                    'username': user['username'] if user else 'Unknown',
                    'avatar': profile['avatar'] if profile else 'default.png',
                    'created_at': comment['created_at'],
                    'is_owner': current_user.is_authenticated and current_user.id == comment['user_id']
                })
            
            auth_db.close()
        
        social_db.close()
        
        return jsonify({'status': 'success', 'comments': comments_list})
        
    except Exception as e:
        print(f"Error getting comments: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({'status': 'error', 'message': str(e)}), 500

@app.route('/post/<int:post_id>/comment', methods=['POST'])
@login_required
def add_comment(post_id):
    """Добавление комментария"""
    try:
        data = request.get_json()
        if not data:
            return jsonify({'status': 'error', 'message': 'Нет данных'}), 400
            
        content = data.get('content', '').strip()
        
        if not content:
            return jsonify({'status': 'error', 'message': 'Комментарий не может быть пустым'}), 400
        
        if len(content) > 500:
            return jsonify({'status': 'error', 'message': 'Слишком длинный комментарий'}), 400
        
        # Добавляем комментарий в базу
        db = get_db()
        cursor = db.execute(
            'INSERT INTO comments (user_id, post_id, content) VALUES (?, ?, ?)',
            (current_user.id, post_id, content)
        )
        comment_id = cursor.lastrowid
        db.commit()
        
        # Получаем количество комментариев
        count_result = db.execute(
            'SELECT COUNT(*) as count FROM comments WHERE post_id = ?',
            (post_id,)
        ).fetchone()
        comments_count = count_result['count'] if count_result else 0
        
        db.close()
        
        print(f"Comment added: id={comment_id}, post_id={post_id}, user_id={current_user.id}, content={content[:50]}...")
        
        return jsonify({
            'status': 'success',
            'message': 'Комментарий добавлен',
            'comment_id': comment_id,
            'comments_count': comments_count
        })
        
    except Exception as e:
        print(f"Error adding comment: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({'status': 'error', 'message': str(e)}), 500

@app.route('/comment/<int:comment_id>', methods=['DELETE'])
@login_required
def delete_comment(comment_id):
    """Удаление комментария"""
    try:
        db = get_db()
        
        # Проверяем, что комментарий принадлежит пользователю
        comment = db.execute(
            'SELECT * FROM comments WHERE id = ? AND user_id = ?',
            (comment_id, current_user.id)
        ).fetchone()
        
        if not comment:
            db.close()
            return jsonify({'status': 'error', 'message': 'Нельзя удалить чужой комментарий'}), 403
        
        post_id = comment['post_id']
        
        # Удаляем комментарий
        db.execute('DELETE FROM comments WHERE id = ?', (comment_id,))
        db.commit()
        
        # Получаем количество комментариев
        count_result = db.execute(
            'SELECT COUNT(*) as count FROM comments WHERE post_id = ?',
            (post_id,)
        ).fetchone()
        comments_count = count_result['count'] if count_result else 0
        
        db.close()
        
        return jsonify({
            'status': 'success',
            'message': 'Комментарий удален',
            'comments_count': comments_count
        })
        
    except Exception as e:
        print(f"Error deleting comment: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({'status': 'error', 'message': str(e)}), 500

@app.route('/users')
def users_list():
    """Страница пользователей с поиском"""
    try:
        search_query = request.args.get('q', '').strip()
        
        # Получаем всех пользователей из auth.db
        auth_db = sqlite3.connect('auth.db')
        auth_db.row_factory = sqlite3.Row
        
        if search_query:
            # Поиск по имени пользователя
            users_auth = auth_db.execute(
                'SELECT id, username, created_at FROM users WHERE username LIKE ? ORDER BY username',
                (f'%{search_query}%',)
            ).fetchall()
        else:
            users_auth = auth_db.execute(
                'SELECT id, username, created_at FROM users ORDER BY username'
            ).fetchall()
        
        auth_db.close()
        
        users = []
        for ua in users_auth:
            # Получаем профиль из social.db
            profile = execute_db_query(
                'SELECT bio, avatar FROM profiles WHERE user_id = ?', 
                (ua['id'],), 
                fetch_one=True
            )
            
            # Счетчик подписчиков
            followers_count = execute_db_query(
                'SELECT COUNT(*) as count FROM follows WHERE followed_id = ?', 
                (ua['id'],), 
                fetch_one=True
            )
            
            # Проверяем, подписан ли текущий пользователь
            is_following = False
            if current_user.is_authenticated:
                follow = execute_db_query(
                    'SELECT id FROM follows WHERE follower_id = ? AND followed_id = ?',
                    (current_user.id, ua['id']),
                    fetch_one=True
                )
                is_following = follow is not None
            
            users.append({
                'id': ua['id'],
                'username': ua['username'],
                'bio': profile['bio'] if profile else '',
                'avatar': profile['avatar'] if profile else 'default.png',
                'created_at': ua['created_at'],
                'followers_count': followers_count['count'] if followers_count else 0,
                'is_following': is_following
            })
        
        return render_template('users.html', 
                             users=users, 
                             search_query=search_query)
        
    except Exception as e:
        print(f"Error in users_list: {e}")
        import traceback
        traceback.print_exc()
        flash('Произошла ошибка при загрузке списка пользователей')
        return render_template('users.html', users=[], search_query='')

@app.route('/api/users/search')
def api_search_users():
    """API для поиска пользователей (для автодополнения)"""
    try:
        query = request.args.get('q', '').strip()
        
        if len(query) < 1:
            return jsonify({'users': []})
        
        auth_db = sqlite3.connect('auth.db')
        auth_db.row_factory = sqlite3.Row
        
        users = auth_db.execute(
            'SELECT id, username FROM users WHERE username LIKE ? ORDER BY username LIMIT 10',
            (f'%{query}%',)
        ).fetchall()
        
        auth_db.close()
        
        users_list = []
        for user in users:
            users_list.append({
                'id': user['id'],
                'username': user['username']
            })
        
        return jsonify({'users': users_list})
        
    except Exception as e:
        print(f"Error in api_search_users: {e}")
        return jsonify({'users': [], 'error': str(e)}), 500

@app.route('/post/<int:post_id>/likes')
def post_likes(post_id):
    """Показать пользователей, которые лайкнули пост"""
    try:
        # Проверяем существование поста
        social_db = sqlite3.connect('social.db')
        social_db.row_factory = sqlite3.Row
        
        post = social_db.execute(
            'SELECT posts.*, profiles.avatar FROM posts LEFT JOIN profiles ON posts.user_id = profiles.user_id WHERE posts.id = ?',
            (post_id,)
        ).fetchone()
        
        if not post:
            social_db.close()
            flash('Пост не найден')
            return redirect(url_for('index'))
        
        # Получаем username автора
        auth_db = sqlite3.connect('auth.db')
        auth_db.row_factory = sqlite3.Row
        
        author = auth_db.execute(
            'SELECT username FROM users WHERE id = ?',
            (post['user_id'],)
        ).fetchone()
        auth_db.close()
        
        # Получаем список лайкнувших
        likes = social_db.execute('''
            SELECT likes.user_id, likes.created_at
            FROM likes 
            WHERE likes.post_id = ?
            ORDER BY likes.created_at DESC
        ''', (post_id,)).fetchall()
        
        # Получаем информацию о пользователях
        liked_users = []
        if likes:
            auth_db = sqlite3.connect('auth.db')
            auth_db.row_factory = sqlite3.Row
            
            for like in likes:
                user = auth_db.execute(
                    'SELECT id, username FROM users WHERE id = ?',
                    (like['user_id'],)
                ).fetchone()
                
                profile = social_db.execute(
                    'SELECT avatar FROM profiles WHERE user_id = ?',
                    (like['user_id'],)
                ).fetchone()
                
                if user:
                    liked_users.append({
                        'id': user['id'],
                        'username': user['username'],
                        'avatar': profile['avatar'] if profile else 'default.png',
                        'created_at': like['created_at']
                    })
            
            auth_db.close()
        
        social_db.close()
        
        # Данные поста для отображения
        post_data = {
            'id': post['id'],
            'content': post['content'][:100] + '...' if len(post['content']) > 100 else post['content'],
            'username': author['username'] if author else 'Unknown',
            'avatar': post['avatar'] if post['avatar'] else 'default.png',
            'likes_count': len(liked_users)
        }
        
        return render_template('likes.html', 
                             post=post_data, 
                             liked_users=liked_users,
                             title=f'Лайки поста')
                             
    except Exception as e:
        print(f"Error in post_likes: {e}")
        import traceback
        traceback.print_exc()
        flash('Произошла ошибка при загрузке лайков')
        return redirect(url_for('index'))

@app.route('/my_likes')
@login_required
def my_likes():
    """Показать посты, которые лайкнул текущий пользователь"""
    try:
        social_db = sqlite3.connect('social.db')
        social_db.row_factory = sqlite3.Row
        
        # Получаем посты, которые лайкнул пользователь
        liked_posts = social_db.execute('''
            SELECT posts.*, likes.created_at as like_date,
                   (SELECT COUNT(*) FROM likes WHERE likes.post_id = posts.id) as total_likes
            FROM likes 
            JOIN posts ON likes.post_id = posts.id
            WHERE likes.user_id = ?
            ORDER BY likes.created_at DESC
        ''', (current_user.id,)).fetchall()
        
        posts_data = []
        if liked_posts:
            auth_db = sqlite3.connect('auth.db')
            auth_db.row_factory = sqlite3.Row
            
            for post in liked_posts:
                # Автор поста
                author = auth_db.execute(
                    'SELECT username FROM users WHERE id = ?',
                    (post['user_id'],)
                ).fetchone()
                
                # Аватар автора
                profile = social_db.execute(
                    'SELECT avatar FROM profiles WHERE user_id = ?',
                    (post['user_id'],)
                ).fetchone()
                
                posts_data.append({
                    'id': post['id'],
                    'content': post['content'][:150] + '...' if len(post['content']) > 150 else post['content'],
                    'username': author['username'] if author else 'Unknown',
                    'avatar': profile['avatar'] if profile else 'default.png',
                    'image': post['image'],
                    'total_likes': post['total_likes'],
                    'like_date': post['like_date'],
                    'created_at': post['created_at']
                })
            
            auth_db.close()
        
        social_db.close()
        
        return render_template('my_likes.html', 
                             liked_posts=posts_data,
                             title='Мои лайки')
                             
    except Exception as e:
        print(f"Error in my_likes: {e}")
        import traceback
        traceback.print_exc()
        flash('Произошла ошибка при загрузке лайков')
        return redirect(url_for('index'))

@app.route('/profile/<username>/followers')
def user_followers(username):
    """Показать подписчиков пользователя"""
    try:
        # Находим пользователя
        auth_db = sqlite3.connect('auth.db')
        auth_db.row_factory = sqlite3.Row
        
        user = auth_db.execute(
            'SELECT id, username FROM users WHERE username = ?',
            (username,)
        ).fetchone()
        
        if not user:
            auth_db.close()
            flash('Пользователь не найден')
            return redirect(url_for('index'))
        
        auth_db.close()
        
        # Получаем подписчиков
        social_db = sqlite3.connect('social.db')
        social_db.row_factory = sqlite3.Row
        
        followers = social_db.execute('''
            SELECT follows.follower_id, follows.created_at as follow_date
            FROM follows 
            WHERE follows.followed_id = ?
            ORDER BY follows.created_at DESC
        ''', (user['id'],)).fetchall()
        
        followers_data = []
        if followers:
            auth_db = sqlite3.connect('auth.db')
            auth_db.row_factory = sqlite3.Row
            
            for follower in followers:
                follower_user = auth_db.execute(
                    'SELECT id, username FROM users WHERE id = ?',
                    (follower['follower_id'],)
                ).fetchone()
                
                if follower_user:
                    profile = social_db.execute(
                        'SELECT bio, avatar FROM profiles WHERE user_id = ?',
                        (follower['follower_id'],)
                    ).fetchone()
                    
                    # Проверяем, подписан ли текущий пользователь на этого человека
                    is_following = False
                    if current_user.is_authenticated:
                        follow_check = social_db.execute(
                            'SELECT id FROM follows WHERE follower_id = ? AND followed_id = ?',
                            (current_user.id, follower['follower_id'])
                        ).fetchone()
                        is_following = follow_check is not None
                    
                    followers_data.append({
                        'id': follower_user['id'],
                        'username': follower_user['username'],
                        'bio': profile['bio'] if profile else '',
                        'avatar': profile['avatar'] if profile else 'default.png',
                        'follow_date': follower['follow_date'],
                        'is_following': is_following,
                        'is_me': current_user.is_authenticated and current_user.id == follower['follower_id']
                    })
            
            auth_db.close()
        
        social_db.close()
        
        # Количество подписчиков
        followers_count = len(followers_data)
        
        return render_template('followers.html',
                             user=user,
                             followers=followers_data,
                             followers_count=followers_count,
                             title=f'Подписчики {username}')
                             
    except Exception as e:
        print(f"Error in user_followers: {e}")
        import traceback
        traceback.print_exc()
        flash('Произошла ошибка при загрузке подписчиков')
        return redirect(url_for('profile', username=username))

@app.route('/profile/<username>/following')
def user_following(username):
    """Показать подписки пользователя"""
    try:
        # Находим пользователя
        auth_db = sqlite3.connect('auth.db')
        auth_db.row_factory = sqlite3.Row
        
        user = auth_db.execute(
            'SELECT id, username FROM users WHERE username = ?',
            (username,)
        ).fetchone()
        
        if not user:
            auth_db.close()
            flash('Пользователь не найден')
            return redirect(url_for('index'))
        
        auth_db.close()
        
        # Получаем подписки
        social_db = sqlite3.connect('social.db')
        social_db.row_factory = sqlite3.Row
        
        following = social_db.execute('''
            SELECT follows.followed_id, follows.created_at as follow_date
            FROM follows 
            WHERE follows.follower_id = ?
            ORDER BY follows.created_at DESC
        ''', (user['id'],)).fetchall()
        
        following_data = []
        if following:
            auth_db = sqlite3.connect('auth.db')
            auth_db.row_factory = sqlite3.Row
            
            for follow in following:
                followed_user = auth_db.execute(
                    'SELECT id, username FROM users WHERE id = ?',
                    (follow['followed_id'],)
                ).fetchone()
                
                if followed_user:
                    profile = social_db.execute(
                        'SELECT bio, avatar FROM profiles WHERE user_id = ?',
                        (follow['followed_id'],)
                    ).fetchone()
                    
                    # Проверяем, подписан ли текущий пользователь на этого человека
                    is_following = False
                    if current_user.is_authenticated:
                        follow_check = social_db.execute(
                            'SELECT id FROM follows WHERE follower_id = ? AND followed_id = ?',
                            (current_user.id, follow['followed_id'])
                        ).fetchone()
                        is_following = follow_check is not None
                    
                    following_data.append({
                        'id': followed_user['id'],
                        'username': followed_user['username'],
                        'bio': profile['bio'] if profile else '',
                        'avatar': profile['avatar'] if profile else 'default.png',
                        'follow_date': follow['follow_date'],
                        'is_following': is_following,
                        'is_me': current_user.is_authenticated and current_user.id == follow['followed_id']
                    })
            
            auth_db.close()
        
        social_db.close()
        
        # Количество подписок
        following_count = len(following_data)
        
        return render_template('following.html',
                             user=user,
                             following=following_data,
                             following_count=following_count,
                             title=f'Подписки {username}')
                             
    except Exception as e:
        print(f"Error in user_following: {e}")
        import traceback
        traceback.print_exc()
        flash('Произошла ошибка при загрузке подписок')
        return redirect(url_for('profile', username=username))

@app.route('/delete_account', methods=['GET', 'POST'])
@login_required
def delete_account():
    """Удаление учетной записи и всех данных пользователя"""
    if request.method == 'POST':
        # Проверяем пароль для подтверждения
        password = request.form.get('password', '')
        confirm_text = request.form.get('confirm_text', '')
        
        # Проверяем, что введен правильный текст подтверждения
        if confirm_text != 'УДАЛИТЬ ' + current_user.username.upper():
            flash('❌ Неверный текст подтверждения')
            return redirect(url_for('delete_account'))
        
        auth_db = None
        social_db = None
        
        try:
            # Проверяем пароль
            auth_db = sqlite3.connect('auth.db')
            auth_db.row_factory = sqlite3.Row
            
            user = auth_db.execute(
                'SELECT password_hash FROM users WHERE id = ?',
                (current_user.id,)
            ).fetchone()
            
            if not user or not check_password_hash(user['password_hash'], password):
                flash('❌ Неверный пароль')
                return redirect(url_for('delete_account'))
            
            # Получаем данные пользователя для удаления файлов
            social_db = sqlite3.connect('social.db')
            social_db.row_factory = sqlite3.Row
            
            # Получаем аватар
            profile = social_db.execute(
                'SELECT avatar FROM profiles WHERE user_id = ?',
                (current_user.id,)
            ).fetchone()
            
            # Получаем все изображения из постов
            posts = social_db.execute(
                'SELECT image FROM posts WHERE user_id = ? AND image IS NOT NULL',
                (current_user.id,)
            ).fetchall()
            
            # Удаляем файлы
            # Удаляем аватар
            if profile and profile['avatar'] and profile['avatar'] != 'default.png':
                avatar_path = os.path.join(app.config['AVATARS_FOLDER'], profile['avatar'])
                if os.path.exists(avatar_path):
                    os.remove(avatar_path)
                    print(f"Deleted avatar: {avatar_path}")
            
            # Удаляем изображения из постов
            for post in posts:
                if post['image']:
                    image_path = os.path.join(app.config['UPLOAD_FOLDER'], post['image'])
                    if os.path.exists(image_path):
                        os.remove(image_path)
                        print(f"Deleted post image: {image_path}")
            
            # Удаляем данные из social.db
            # Удаляем лайки пользователя
            social_db.execute('DELETE FROM likes WHERE user_id = ?', (current_user.id,))
            # Удаляем лайки с постов пользователя
            social_db.execute('''
                DELETE FROM likes WHERE post_id IN 
                (SELECT id FROM posts WHERE user_id = ?)
            ''', (current_user.id,))
            
            # Удаляем комментарии пользователя
            social_db.execute('DELETE FROM comments WHERE user_id = ?', (current_user.id,))
            # Удаляем комментарии с постов пользователя
            social_db.execute('''
                DELETE FROM comments WHERE post_id IN 
                (SELECT id FROM posts WHERE user_id = ?)
            ''', (current_user.id,))
            
            # Удаляем подписки
            social_db.execute('DELETE FROM follows WHERE follower_id = ? OR followed_id = ?', 
                            (current_user.id, current_user.id))
            
            # Удаляем посты
            social_db.execute('DELETE FROM posts WHERE user_id = ?', (current_user.id,))
            
            # Удаляем профиль
            social_db.execute('DELETE FROM profiles WHERE user_id = ?', (current_user.id,))
            
            social_db.commit()
            social_db.close()
            
            # Удаляем пользователя из auth.db
            auth_db.execute('DELETE FROM users WHERE id = ?', (current_user.id,))
            auth_db.commit()
            auth_db.close()
            
            # Выходим из системы
            logout_user()
            
            flash('✅ Ваша учетная запись успешно удалена. Все данные очищены.')
            return redirect(url_for('index'))
            
        except Exception as e:
            print(f"Error deleting account: {e}")
            import traceback
            traceback.print_exc()
            
            if auth_db:
                try:
                    auth_db.rollback()
                except:
                    pass
            if social_db:
                try:
                    social_db.rollback()
                except:
                    pass
            
            flash('❌ Произошла ошибка при удалении учетной записи')
            return redirect(url_for('edit_profile'))
        finally:
            if auth_db:
                try:
                    auth_db.close()
                except:
                    pass
            if social_db:
                try:
                    social_db.close()
                except:
                    pass
    
    return render_template('delete_account.html')

@app.route('/messages')
@login_required
def messages_list():
    """Список чатов пользователя"""
    try:
        social_db = sqlite3.connect('social.db')
        social_db.row_factory = sqlite3.Row
        
        # Получаем все чаты пользователя
        chats = social_db.execute('''
            SELECT chats.*,
                   (SELECT content FROM messages WHERE messages.chat_id = chats.id ORDER BY created_at DESC LIMIT 1) as last_message,
                   (SELECT created_at FROM messages WHERE messages.chat_id = chats.id ORDER BY created_at DESC LIMIT 1) as last_message_time,
                   (SELECT COUNT(*) FROM messages WHERE messages.chat_id = chats.id AND messages.receiver_id = ? AND messages.is_read = 0) as unread_count
            FROM chats 
            WHERE chats.user1_id = ? OR chats.user2_id = ?
            ORDER BY chats.updated_at DESC
        ''', (current_user.id, current_user.id, current_user.id)).fetchall()
        
        chats_data = []
        if chats:
            auth_db = sqlite3.connect('auth.db')
            auth_db.row_factory = sqlite3.Row
            
            for chat in chats:
                # Определяем собеседника
                other_user_id = chat['user2_id'] if chat['user1_id'] == current_user.id else chat['user1_id']
                
                other_user = auth_db.execute(
                    'SELECT id, username FROM users WHERE id = ?',
                    (other_user_id,)
                ).fetchone()
                
                if other_user:
                    profile = social_db.execute(
                        'SELECT avatar FROM profiles WHERE user_id = ?',
                        (other_user_id,)
                    ).fetchone()
                    
                    chats_data.append({
                        'chat_id': chat['id'],
                        'user_id': other_user['id'],
                        'username': other_user['username'],
                        'avatar': profile['avatar'] if profile else 'default.png',
                        'last_message': chat['last_message'][:50] if chat['last_message'] else 'Нет сообщений',
                        'last_message_time': chat['last_message_time'],
                        'unread_count': chat['unread_count']
                    })
            
            auth_db.close()
        
        social_db.close()
        
        return render_template('messages.html', chats=chats_data)
        
    except Exception as e:
        print(f"Error in messages_list: {e}")
        import traceback
        traceback.print_exc()
        flash('Произошла ошибка при загрузке сообщений')
        return render_template('messages.html', chats=[])

@app.route('/messages/<username>')
@login_required
def chat_with_user(username):
    """Чат с конкретным пользователем"""
    if username == current_user.username:
        flash('Нельзя написать самому себе')
        return redirect(url_for('messages_list'))
    
    try:
        # Находим пользователя
        auth_db = sqlite3.connect('auth.db')
        auth_db.row_factory = sqlite3.Row
        
        other_user = auth_db.execute(
            'SELECT id, username FROM users WHERE username = ?',
            (username,)
        ).fetchone()
        
        if not other_user:
            auth_db.close()
            flash('Пользователь не найден')
            return redirect(url_for('messages_list'))
        
        auth_db.close()
        
        # Находим или создаем чат
        social_db = sqlite3.connect('social.db')
        social_db.row_factory = sqlite3.Row
        
        # Ищем существующий чат
        chat = social_db.execute('''
            SELECT id FROM chats 
            WHERE (user1_id = ? AND user2_id = ?) OR (user1_id = ? AND user2_id = ?)
        ''', (current_user.id, other_user['id'], other_user['id'], current_user.id)).fetchone()
        
        if not chat:
            # Создаем новый чат
            cursor = social_db.execute(
                'INSERT INTO chats (user1_id, user2_id) VALUES (?, ?)',
                (current_user.id, other_user['id'])
            )
            chat_id = cursor.lastrowid
            social_db.commit()
        else:
            chat_id = chat['id']
        
        # Получаем сообщения
        messages = social_db.execute('''
            SELECT messages.*
            FROM messages 
            WHERE messages.chat_id = ?
            ORDER BY messages.created_at ASC
        ''', (chat_id,)).fetchall()
        
        # Отмечаем сообщения как прочитанные
        social_db.execute('''
            UPDATE messages SET is_read = 1 
            WHERE chat_id = ? AND receiver_id = ? AND is_read = 0
        ''', (chat_id, current_user.id))
        social_db.commit()
        
        # Получаем данные собеседника
        profile = social_db.execute(
            'SELECT avatar FROM profiles WHERE user_id = ?',
            (other_user['id'],)
        ).fetchone()
        
        social_db.close()
        
        messages_data = []
        for msg in messages:
            messages_data.append({
                'id': msg['id'],
                'content': msg['content'],
                'sender_id': msg['sender_id'],
                'receiver_id': msg['receiver_id'],
                'is_read': msg['is_read'],
                'created_at': msg['created_at'],
                'is_mine': msg['sender_id'] == current_user.id
            })
        
        other_user_data = {
            'id': other_user['id'],
            'username': other_user['username'],
            'avatar': profile['avatar'] if profile else 'default.png'
        }
        
        return render_template('chat.html', 
                             other_user=other_user_data,
                             messages=messages_data,
                             chat_id=chat_id)
                             
    except Exception as e:
        print(f"Error in chat_with_user: {e}")
        import traceback
        traceback.print_exc()
        flash('Произошла ошибка при загрузке чата')
        return redirect(url_for('messages_list'))

@app.route('/messages/<username>/send', methods=['POST'])
@login_required
def send_message(username):
    """Отправка сообщения"""
    try:
        data = request.get_json()
        content = data.get('content', '').strip()
        
        if not content:
            return jsonify({'status': 'error', 'message': 'Пустое сообщение'}), 400
        
        if len(content) > 1000:
            return jsonify({'status': 'error', 'message': 'Слишком длинное сообщение'}), 400
        
        # Находим получателя
        auth_db = sqlite3.connect('auth.db')
        auth_db.row_factory = sqlite3.Row
        
        receiver = auth_db.execute(
            'SELECT id FROM users WHERE username = ?',
            (username,)
        ).fetchone()
        auth_db.close()
        
        if not receiver:
            return jsonify({'status': 'error', 'message': 'Пользователь не найден'}), 404
        
        if receiver['id'] == current_user.id:
            return jsonify({'status': 'error', 'message': 'Нельзя отправить себе'}), 400
        
        # Находим или создаем чат
        social_db = sqlite3.connect('social.db')
        social_db.row_factory = sqlite3.Row
        
        chat = social_db.execute('''
            SELECT id FROM chats 
            WHERE (user1_id = ? AND user2_id = ?) OR (user1_id = ? AND user2_id = ?)
        ''', (current_user.id, receiver['id'], receiver['id'], current_user.id)).fetchone()
        
        if not chat:
            cursor = social_db.execute(
                'INSERT INTO chats (user1_id, user2_id) VALUES (?, ?)',
                (current_user.id, receiver['id'])
            )
            chat_id = cursor.lastrowid
            social_db.commit()
        else:
            chat_id = chat['id']
        
        # Добавляем сообщение
        cursor = social_db.execute(
            'INSERT INTO messages (chat_id, sender_id, receiver_id, content) VALUES (?, ?, ?, ?)',
            (chat_id, current_user.id, receiver['id'], content)
        )
        message_id = cursor.lastrowid
        
        # Обновляем время чата
        social_db.execute(
            'UPDATE chats SET updated_at = CURRENT_TIMESTAMP WHERE id = ?',
            (chat_id,)
        )
        
        social_db.commit()
        social_db.close()
        
        return jsonify({
            'status': 'success',
            'message': 'Сообщение отправлено',
            'message_id': message_id
        })
        
    except Exception as e:
        print(f"Error sending message: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({'status': 'error', 'message': str(e)}), 500

@app.route('/messages/<username>/new', methods=['GET'])
@login_required
def get_new_messages(username):
    """Получение новых сообщений"""
    try:
        # Декодируем username (на случай если пришел в URL-кодировке)
        from urllib.parse import unquote
        username = unquote(username)
        
        print(f"Getting new messages for user: {username}")
        
        last_message_id = request.args.get('after', 0, type=int)
        print(f"Last message ID: {last_message_id}")
        
        # Находим собеседника
        auth_db = sqlite3.connect('auth.db')
        auth_db.row_factory = sqlite3.Row
        
        other_user = auth_db.execute(
            'SELECT id FROM users WHERE username = ?',
            (username,)
        ).fetchone()
        auth_db.close()
        
        if not other_user:
            print(f"User {username} not found")
            return jsonify({'status': 'error', 'message': 'Пользователь не найден'}), 404
        
        # Находим чат
        social_db = sqlite3.connect('social.db')
        social_db.row_factory = sqlite3.Row
        
        chat = social_db.execute('''
            SELECT id FROM chats 
            WHERE (user1_id = ? AND user2_id = ?) OR (user1_id = ? AND user2_id = ?)
        ''', (current_user.id, other_user['id'], other_user['id'], current_user.id)).fetchone()
        
        if not chat:
            print(f"Chat not found")
            social_db.close()
            return jsonify({'status': 'success', 'messages': [], 'chat_id': None})
        
        # Получаем новые сообщения
        messages = social_db.execute('''
            SELECT messages.*
            FROM messages 
            WHERE messages.chat_id = ? AND messages.id > ?
            ORDER BY messages.created_at ASC
        ''', (chat['id'], last_message_id)).fetchall()
        
        print(f"Found {len(messages)} new messages")
        
        # Отмечаем как прочитанные
        social_db.execute('''
            UPDATE messages SET is_read = 1 
            WHERE chat_id = ? AND receiver_id = ? AND is_read = 0
        ''', (chat['id'], current_user.id))
        social_db.commit()
        
        social_db.close()
        
        messages_data = []
        for msg in messages:
            messages_data.append({
                'id': msg['id'],
                'content': msg['content'],
                'sender_id': msg['sender_id'],
                'receiver_id': msg['receiver_id'],
                'is_read': msg['is_read'],
                'created_at': msg['created_at'],
                'is_mine': msg['sender_id'] == current_user.id
            })
        
        return jsonify({
            'status': 'success',
            'messages': messages_data,
            'chat_id': chat['id']
        })
        
    except Exception as e:
        print(f"Error getting new messages: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({'status': 'error', 'message': str(e)}), 500

@app.route('/messages/unread_count')
@login_required
def unread_messages_count():
    """Количество непрочитанных сообщений"""
    try:
        social_db = sqlite3.connect('social.db')
        social_db.row_factory = sqlite3.Row
        
        count = social_db.execute('''
            SELECT COUNT(*) as count FROM messages 
            WHERE receiver_id = ? AND is_read = 0
        ''', (current_user.id,)).fetchone()
        
        social_db.close()
        
        return jsonify({'count': count['count'] if count else 0})
        
    except Exception as e:
        print(f"Error getting unread count: {e}")
        return jsonify({'count': 0})

@app.route('/offline.html')
def offline():
    """Офлайн страница для PWA"""
    return render_template('offline.html')

@app.route('/manifest.json')
def manifest():
    """PWA Manifest файл"""
    return send_from_directory('static', 'manifest.json', mimetype='application/manifest+json')

@app.route('/service-worker.js')
def service_worker():
    """Service Worker JavaScript файл"""
    response = make_response(
        send_from_directory('static', 'service-worker.js')
    )
    response.headers['Content-Type'] = 'application/javascript'
    response.headers['Service-Worker-Allowed'] = '/'
    response.headers['Cache-Control'] = 'no-cache'
    return response

@app.route('/static/icons/<path:filename>')
def serve_icons(filename):
    """Раздача иконок PWA"""
    return send_from_directory('static/icons', filename)

# Обработка ошибок
@app.errorhandler(404)
def not_found_error(error):
    """Страница не найдена"""
    print(f"404 Error: {request.url}")
    return render_template('404.html'), 404

@app.errorhandler(500)
def internal_error(error):
    """Внутренняя ошибка сервера"""
    print(f"500 Error: {error}")
    import traceback
    traceback.print_exc()
    try:
        db = get_db()
        db.rollback()
        db.close()
    except:
        pass
    return render_template('500.html'), 500

@app.errorhandler(403)
def forbidden_error(error):
    """Доступ запрещен"""
    print(f"403 Error: {request.url}")
    return render_template('403.html'), 403

@app.errorhandler(401)
def unauthorized_error(error):
    """Не авторизован"""
    print(f"401 Error: {request.url}")
    flash('Пожалуйста, войдите в систему для доступа к этой странице.')
    return redirect(url_for('login', next=request.url))

@app.errorhandler(400)
def bad_request_error(error):
    """Неверный запрос"""
    print(f"400 Error: {error}")
    return render_template('404.html'), 400

# Общий обработчик для всех остальных ошибок
@app.errorhandler(Exception)
def handle_exception(error):
    """Общий обработчик ошибок"""
    print(f"Unhandled error: {error}")
    import traceback
    traceback.print_exc()
    
    # Если это HTTP ошибка, возвращаем соответствующий код
    if hasattr(error, 'code'):
        if error.code == 404:
            return render_template('404.html'), 404
        elif error.code == 403:
            return render_template('403.html'), 403
        elif error.code == 401:
            flash('Пожалуйста, войдите в систему.')
            return redirect(url_for('login'))
    
    # Для остальных ошибок - 500
    return render_template('500.html'), 500

if __name__ == '__main__':
    app.run(debug=True, threaded=True, host='192.168.10.198', port=80)