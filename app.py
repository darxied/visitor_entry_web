from flask import Flask, request, jsonify, render_template, Response, session, redirect, url_for
import sqlite3
import csv
import io
from datetime import datetime
import os
import time
import hmac
import secrets
from functools import wraps
from werkzeug.security import generate_password_hash, check_password_hash

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, 'visitors.db')
LEGACY_CSV_PATH = os.path.join(BASE_DIR, 'visitor_data.csv')
SECRET_FILE_PATH = os.path.join(BASE_DIR, '.secret_key')

MAX_USERS = 200
MAX_VISITORS_PER_USER = 1000
LOGIN_MAX_ATTEMPTS = 5
LOGIN_WINDOW_SECONDS = 600
LOGIN_LOCKOUT_SECONDS = 300
REGISTER_MAX_ATTEMPTS = 5
REGISTER_WINDOW_SECONDS = 3600

def load_or_create_secret_key():
    env_key = os.environ.get('SECRET_KEY')
    if env_key:
        return env_key
    if os.path.exists(SECRET_FILE_PATH):
        try:
            with open(SECRET_FILE_PATH, 'r', encoding='utf-8') as f:
                key = f.read().strip()
                if key:
                    return key
        except OSError:
            pass
    new_key = secrets.token_hex(32)
    try:
        with open(SECRET_FILE_PATH, 'w', encoding='utf-8') as f:
            f.write(new_key)
        try:
            os.chmod(SECRET_FILE_PATH, 0o600)
        except OSError:
            pass
    except OSError:
        pass
    return new_key

app = Flask(__name__)
app.secret_key = load_or_create_secret_key()
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
if os.environ.get('PYTHONANYWHERE_DOMAIN') or os.environ.get('FORCE_HTTPS'):
    app.config['SESSION_COOKIE_SECURE'] = True

# ---------------------------------------------------------------------------
# SECURITY HELPERS (CSRF, RATE LIMITING, CSV SANITIZATION, HEADERS)
# ---------------------------------------------------------------------------
def get_csrf_token():
    if 'csrf_token' not in session:
        session['csrf_token'] = secrets.token_urlsafe(32)
    return session['csrf_token']

@app.context_processor
def inject_security_context():
    return {
        'csrf_token': get_csrf_token(),
        'invite_required': bool(os.environ.get('INVITE_CODE'))
    }

def is_valid_csrf(provided_token):
    expected = session.get('csrf_token')
    if not expected or not provided_token:
        return False
    return hmac.compare_digest(str(expected), str(provided_token))

def get_client_ip():
    forwarded = request.headers.get('X-Forwarded-For', '')
    if forwarded:
        return forwarded.split(',')[0].strip()
    return request.remote_addr or 'unknown'

def sanitize_csv_cell(value):
    if value is None:
        return ''
    text = str(value)
    if text and text[0] in ('=', '+', '-', '@', '\t', '\r'):
        return "'" + text
    return text

@app.after_request
def apply_security_headers(response):
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'DENY'
    response.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'
    return response

def check_rate_limit(key, max_attempts, window_seconds):
    """Return remaining lockout seconds if blocked, else 0."""
    now = time.time()
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT attempts, window_start, locked_until FROM rate_limits WHERE key = ?', (key,))
    row = cursor.fetchone()
    if row:
        if row['locked_until'] and row['locked_until'] > now:
            remaining = int(row['locked_until'] - now) + 1
            conn.close()
            return remaining
        if (now - row['window_start']) <= window_seconds and row['attempts'] >= max_attempts:
            remaining = int((row['window_start'] + window_seconds) - now) + 1
            conn.close()
            return remaining
    conn.close()
    return 0

def record_rate_limit_attempt(key, max_attempts, window_seconds, lockout_seconds):
    now = time.time()
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT attempts, window_start FROM rate_limits WHERE key = ?', (key,))
    row = cursor.fetchone()
    if not row or (now - row['window_start']) > window_seconds:
        attempts = 1
        window_start = now
    else:
        attempts = row['attempts'] + 1
        window_start = row['window_start']

    locked_until = (now + lockout_seconds) if attempts >= max_attempts else 0
    cursor.execute('''
        INSERT INTO rate_limits (key, attempts, window_start, locked_until)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(key) DO UPDATE SET
            attempts = excluded.attempts,
            window_start = excluded.window_start,
            locked_until = excluded.locked_until
    ''', (key, attempts, window_start, locked_until))
    conn.commit()
    conn.close()

def clear_rate_limit(key):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('DELETE FROM rate_limits WHERE key = ?', (key,))
    conn.commit()
    conn.close()

def api_csrf_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        token = request.headers.get('X-CSRF-Token') or (request.get_json(silent=True) or {}).get('csrf_token')
        if not is_valid_csrf(token):
            return jsonify({'status': 'error', 'message': 'Invalid or missing CSRF token. Please refresh the page.'}), 403
        return f(*args, **kwargs)
    return decorated

# ---------------------------------------------------------------------------
# LOGIN REQUIRED DECORATOR
# ---------------------------------------------------------------------------
# When a route has @login_required, Flask checks if 'user_id' is in session.
# - If logged in: allows user to proceed.
# - If not logged in:
#     - Web pages are redirected to /login
#     - API calls receive a 401 Unauthorized JSON error
# ---------------------------------------------------------------------------
def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            if request.path.startswith('/api/'):
                return jsonify({'status': 'error', 'message': 'Authentication required. Please log in.'}), 401
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function

def format_to_12hr(time_str):
    if not time_str:
        return None
    time_str = time_str.strip()
    for fmt in ('%I:%M %p', '%I:%M%p', '%I:%M:%S %p'):
        try:
            dt = datetime.strptime(time_str, fmt)
            return dt.strftime('%I:%M %p')
        except ValueError:
            pass
    for fmt in ('%H:%M', '%H:%M:%S'):
        try:
            dt = datetime.strptime(time_str, fmt)
            return dt.strftime('%I:%M %p')
        except ValueError:
            pass
    return time_str

def time_to_minutes(time_str):
    if not time_str:
        return None
    time_str = time_str.strip()
    for fmt in ('%I:%M %p', '%I:%M%p', '%I:%M:%S %p'):
        try:
            dt = datetime.strptime(time_str, fmt)
            return dt.hour * 60 + dt.minute
        except ValueError:
            pass
    for fmt in ('%H:%M', '%H:%M:%S'):
        try:
            dt = datetime.strptime(time_str, fmt)
            return dt.hour * 60 + dt.minute
        except ValueError:
            pass
    return None

def query_visitors(user_id, filter_type='all', start_date=None, end_date=None, start_time=None, end_time=None):
    conn = get_db()
    cursor = conn.cursor()

    conditions = ["user_id = ?"]
    params = [user_id]

    if filter_type == 'active':
        conditions.append("status = 'IN'")

    if start_date:
        conditions.append("date >= ?")
        params.append(start_date.strip())

    if end_date:
        conditions.append("date <= ?")
        params.append(end_date.strip())

    where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    cursor.execute(f"SELECT * FROM visitors {where_clause} ORDER BY id DESC", params)
    rows = cursor.fetchall()
    conn.close()

    start_min = time_to_minutes(start_time)
    end_min = time_to_minutes(end_time)

    visitors = []
    for row in rows:
        v = dict(row)
        v['time_in'] = format_to_12hr(v.get('time_in'))
        if v.get('time_out'):
            v['time_out'] = format_to_12hr(v.get('time_out'))

        if start_min is not None or end_min is not None:
            t_min = time_to_minutes(v.get('time_in'))
            if t_min is not None:
                if start_min is not None and t_min < start_min:
                    continue
                if end_min is not None and t_min > end_min:
                    continue

        visitors.append(v)

    return visitors

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS visitors (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL DEFAULT 1,
            name TEXT NOT NULL,
            contact TEXT NOT NULL,
            purpose TEXT NOT NULL,
            date TEXT NOT NULL,
            time_in TEXT NOT NULL,
            time_out TEXT,
            status TEXT DEFAULT 'IN'
        )
    ''')
    conn.commit()

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            workspace_name TEXT DEFAULT 'Main Office',
            role TEXT DEFAULT 'admin',
            created_at TEXT NOT NULL
        )
    ''')
    conn.commit()

    # Safely add workspace_name column if upgrading an existing users table
    cursor.execute("PRAGMA table_info(users)")
    user_cols = [col[1] for col in cursor.fetchall()]
    if 'workspace_name' not in user_cols:
        cursor.execute("ALTER TABLE users ADD COLUMN workspace_name TEXT DEFAULT 'Main Office'")
        conn.commit()

    # Safely add user_id column if upgrading an existing visitors table (assign existing rows to admin user 1)
    cursor.execute("PRAGMA table_info(visitors)")
    visitor_cols = [col[1] for col in cursor.fetchall()]
    if 'user_id' not in visitor_cols:
        cursor.execute("ALTER TABLE visitors ADD COLUMN user_id INTEGER NOT NULL DEFAULT 1")
        conn.commit()

    cursor.execute("CREATE INDEX IF NOT EXISTS idx_visitors_user_id ON visitors(user_id)")
    conn.commit()

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS rate_limits (
            key TEXT PRIMARY KEY,
            attempts INTEGER NOT NULL DEFAULT 0,
            window_start REAL NOT NULL,
            locked_until REAL NOT NULL DEFAULT 0
        )
    ''')
    conn.commit()

    # Create default admin account if no users exist
    cursor.execute('SELECT COUNT(*) FROM users')
    if cursor.fetchone()[0] == 0:
        default_pwd_hash = generate_password_hash('admin123')
        cursor.execute('''
            INSERT INTO users (username, password_hash, workspace_name, role, created_at)
            VALUES (?, ?, 'Main Office', 'admin', ?)
        ''', ('admin', default_pwd_hash, datetime.now().strftime('%Y-%m-%d %H:%M:%S')))
        conn.commit()

    # Migrate legacy visitor_data.csv rows if SQLite table is empty
    cursor.execute('SELECT COUNT(*) FROM visitors')
    count = cursor.fetchone()[0]
    if count == 0 and os.path.exists(LEGACY_CSV_PATH):
        try:
            with open(LEGACY_CSV_PATH, 'r', newline='', encoding='utf-8') as f:
                reader = csv.DictReader(f)
                for row in reader:
                    status = 'OUT' if row.get('Time Out') else 'IN'
                    cursor.execute('''
                        INSERT INTO visitors (user_id, name, contact, purpose, date, time_in, time_out, status)
                        VALUES (1, ?, ?, ?, ?, ?, ?, ?)
                    ''', (
                        row.get('Name', '').strip(),
                        row.get('Contact', '').strip(),
                        row.get('Purpose', '').strip(),
                        row.get('Date', datetime.now().strftime('%Y-%m-%d')).strip(),
                        row.get('Time In', '').strip(),
                        row.get('Time Out', '').strip() or None,
                        status
                    ))
            conn.commit()
        except Exception as e:
            print(f"Error migrating CSV: {e}")

    conn.close()

# Initialize DB on module load
init_db()

@app.route('/login', methods=['GET', 'POST'])
def login():
    # If already logged in, redirect directly to dashboard
    if 'user_id' in session:
        return redirect(url_for('index'))

    error_message = None

    if request.method == 'POST':
        if not is_valid_csrf(request.form.get('csrf_token')):
            return render_template('login.html', error='Session expired or invalid request. Please try again.'), 403

        username = (request.form.get('username') or '').strip()
        password = (request.form.get('password') or '').strip()
        limit_key = f"login:{get_client_ip()}:{username.lower()}"

        lock_remaining = check_rate_limit(limit_key, LOGIN_MAX_ATTEMPTS, LOGIN_WINDOW_SECONDS)
        if lock_remaining > 0:
            minutes = max(1, (lock_remaining + 59) // 60)
            error_message = f'Too many failed login attempts. Please wait ~{minutes} minute(s) and try again.'
            return render_template('login.html', error=error_message), 429

        if not username or not password:
            error_message = 'Please enter both username and password.'
        else:
            conn = get_db()
            cursor = conn.cursor()
            cursor.execute(
                'SELECT id, username, password_hash, workspace_name, role FROM users WHERE LOWER(username) = LOWER(?)',
                (username,)
            )
            user = cursor.fetchone()
            conn.close()

            # Verify username exists and password matches hashed password
            if user and check_password_hash(user['password_hash'], password):
                clear_rate_limit(limit_key)
                csrf_val = session.get('csrf_token')
                session.clear()
                session['csrf_token'] = csrf_val or secrets.token_urlsafe(32)
                session['user_id'] = user['id']
                session['username'] = user['username']
                session['workspace_name'] = user['workspace_name'] or f"{user['username']}'s Workspace"
                session['role'] = user['role']
                return redirect(url_for('index'))
            else:
                record_rate_limit_attempt(limit_key, LOGIN_MAX_ATTEMPTS, LOGIN_WINDOW_SECONDS, LOGIN_LOCKOUT_SECONDS)
                error_message = 'Invalid username or password. Please try again.'

    return render_template('login.html', error=error_message)

@app.route('/register', methods=['GET', 'POST'])
def register():
    if 'user_id' in session:
        return redirect(url_for('index'))

    error_message = None

    if request.method == 'POST':
        if not is_valid_csrf(request.form.get('csrf_token')):
            return render_template('register.html', error='Session expired or invalid request. Please try again.'), 403

        limit_key = f"register:{get_client_ip()}"
        lock_remaining = check_rate_limit(limit_key, REGISTER_MAX_ATTEMPTS, REGISTER_WINDOW_SECONDS)
        if lock_remaining > 0:
            minutes = max(1, (lock_remaining + 59) // 60)
            return render_template('register.html', error=f'Registration limit reached. Try again in ~{minutes} minute(s).'), 429

        required_invite = os.environ.get('INVITE_CODE')
        provided_invite = (request.form.get('invite_code') or '').strip()
        if required_invite and not hmac.compare_digest(provided_invite, required_invite):
            return render_template('register.html', error='Invalid invite code.')

        username = (request.form.get('username') or '').strip()
        workspace_name = (request.form.get('workspace_name') or '').strip()
        password = (request.form.get('password') or '').strip()
        confirm_password = (request.form.get('confirm_password') or '').strip()

        if not username or not password:
            error_message = 'Username and password are required.'
        elif len(username) < 3 or len(username) > 30:
            error_message = 'Username must be between 3 and 30 characters.'
        elif not username.replace('_', '').replace('-', '').isalnum():
            error_message = 'Username may only contain letters, numbers, underscores, or hyphens.'
        elif len(workspace_name) > 60:
            error_message = 'Organization / Workspace name cannot exceed 60 characters.'
        elif len(password) < 6 or len(password) > 128:
            error_message = 'Password must be between 6 and 128 characters.'
        elif password != confirm_password:
            error_message = 'Passwords do not match.'
        else:
            final_workspace = workspace_name or f"{username}'s Workspace"
            conn = get_db()
            cursor = conn.cursor()
            cursor.execute('SELECT COUNT(*) FROM users')
            total_users = cursor.fetchone()[0]
            if total_users >= MAX_USERS:
                conn.close()
                error_message = 'Maximum account capacity reached on this server.'
                return render_template('register.html', error=error_message), 403

            cursor.execute('SELECT id FROM users WHERE LOWER(username) = LOWER(?)', (username,))
            if cursor.fetchone():
                conn.close()
                error_message = 'That username is already taken. Please choose another.'
            else:
                pwd_hash = generate_password_hash(password)
                cursor.execute('''
                    INSERT INTO users (username, password_hash, workspace_name, role, created_at)
                    VALUES (?, ?, ?, 'user', ?)
                ''', (username, pwd_hash, final_workspace, datetime.now().strftime('%Y-%m-%d %H:%M:%S')))
                conn.commit()
                new_user_id = cursor.lastrowid
                conn.close()

                record_rate_limit_attempt(limit_key, REGISTER_MAX_ATTEMPTS, REGISTER_WINDOW_SECONDS, REGISTER_WINDOW_SECONDS)
                csrf_val = session.get('csrf_token')
                session.clear()
                session['csrf_token'] = csrf_val or secrets.token_urlsafe(32)
                session['user_id'] = new_user_id
                session['username'] = username
                session['workspace_name'] = final_workspace
                session['role'] = 'user'
                return redirect(url_for('index'))

    return render_template('register.html', error=error_message)

@app.route('/api/change-password', methods=['POST'])
@login_required
@api_csrf_required
def change_password():
    data = request.get_json(silent=True) or {}
    current_password = (data.get('currentPassword') or '').strip()
    new_password = (data.get('newPassword') or '').strip()
    confirm_password = (data.get('confirmPassword') or '').strip()

    if not current_password or not new_password or not confirm_password:
        return jsonify({'status': 'error', 'message': 'All password fields are required.'}), 400
    if len(new_password) < 6 or len(new_password) > 128:
        return jsonify({'status': 'error', 'message': 'New password must be between 6 and 128 characters.'}), 400
    if new_password != confirm_password:
        return jsonify({'status': 'error', 'message': 'New passwords do not match.'}), 400

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT password_hash FROM users WHERE id = ?', (session['user_id'],))
    user = cursor.fetchone()
    if not user or not check_password_hash(user['password_hash'], current_password):
        conn.close()
        return jsonify({'status': 'error', 'message': 'Current password is incorrect.'}), 400

    new_hash = generate_password_hash(new_password)
    cursor.execute('UPDATE users SET password_hash = ? WHERE id = ?', (new_hash, session['user_id']))
    conn.commit()
    conn.close()
    return jsonify({'status': 'success', 'message': 'Password updated successfully!'})

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))

@app.route('/')
@login_required
def index():
    return render_template(
        'index.html',
        username=session.get('username', 'Admin'),
        workspace_name=session.get('workspace_name', 'Main Office')
    )

@app.route('/api/checkin', methods=['POST'])
@app.route('/submit', methods=['POST'])
@login_required
@api_csrf_required
def checkin():
    data = request.get_json(silent=True) or {}
    name = (data.get('name') or '').strip()
    contact = (data.get('contact') or '').strip()
    purpose = (data.get('purpose') or '').strip()

    if not name or not contact or not purpose:
        return jsonify({'status': 'error', 'message': 'Name, Contact, and Purpose are required.'}), 400

    # Input length & payload security checks
    if len(name) > 100:
        return jsonify({'status': 'error', 'message': 'Name cannot exceed 100 characters.'}), 400
    if len(contact) > 25:
        return jsonify({'status': 'error', 'message': 'Contact number cannot exceed 25 characters.'}), 400
    if len(purpose) > 150:
        return jsonify({'status': 'error', 'message': 'Purpose cannot exceed 150 characters.'}), 400

    now = datetime.now()
    date_str = now.strftime('%Y-%m-%d')
    time_in = format_to_12hr(data.get('timeIn')) or now.strftime('%I:%M %p')

    user_id = session['user_id']
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT COUNT(*) FROM visitors WHERE user_id = ?', (user_id,))
    if cursor.fetchone()[0] >= MAX_VISITORS_PER_USER:
        conn.close()
        return jsonify({'status': 'error', 'message': f'Visitor storage quota ({MAX_VISITORS_PER_USER}) reached for this workspace.'}), 400

    cursor.execute('''
        INSERT INTO visitors (user_id, name, contact, purpose, date, time_in, time_out, status)
        VALUES (?, ?, ?, ?, ?, ?, NULL, 'IN')
    ''', (user_id, name, contact, purpose, date_str, time_in))
    conn.commit()
    visitor_id = cursor.lastrowid
    conn.close()

    return jsonify({
        'status': 'success',
        'message': f'Visitor "{name}" checked in successfully!',
        'visitor_id': visitor_id,
        'time_in': time_in
    })

@app.route('/api/visitors', methods=['GET'])
@login_required
def get_visitors():
    filter_type = request.args.get('filter', 'active')  # 'active' or 'all'
    start_date = request.args.get('start_date')
    end_date = request.args.get('end_date')
    start_time = request.args.get('start_time')
    end_time = request.args.get('end_time')

    visitors = query_visitors(
        user_id=session['user_id'],
        filter_type=filter_type,
        start_date=start_date,
        end_date=end_date,
        start_time=start_time,
        end_time=end_time
    )

    return jsonify({'status': 'success', 'visitors': visitors})

@app.route('/api/checkout/<int:visitor_id>', methods=['POST'])
@login_required
@api_csrf_required
def checkout(visitor_id):
    now = datetime.now()
    time_out = now.strftime('%I:%M %p')
    user_id = session['user_id']

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT id, name, status FROM visitors WHERE id = ? AND user_id = ?",
        (visitor_id, user_id)
    )
    visitor = cursor.fetchone()

    if not visitor:
        conn.close()
        return jsonify({'status': 'error', 'message': 'Visitor not found.'}), 404

    if visitor['status'] == 'OUT':
        conn.close()
        return jsonify({'status': 'error', 'message': f"{visitor['name']} is already checked out."}), 400

    cursor.execute('''
        UPDATE visitors
        SET time_out = ?, status = 'OUT'
        WHERE id = ? AND user_id = ?
    ''', (time_out, visitor_id, user_id))
    conn.commit()
    conn.close()

    return jsonify({
        'status': 'success',
        'message': f'Checked out "{visitor["name"]}" at {time_out}!',
        'time_out': time_out
    })

@app.route('/api/export', methods=['GET'])
@login_required
def export_csv():
    filter_type = request.args.get('filter', 'all')
    start_date = request.args.get('start_date')
    end_date = request.args.get('end_date')
    start_time = request.args.get('start_time')
    end_time = request.args.get('end_time')

    visitors = query_visitors(
        user_id=session['user_id'],
        filter_type=filter_type,
        start_date=start_date,
        end_date=end_date,
        start_time=start_time,
        end_time=end_time
    )

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['ID', 'Name', 'Contact', 'Purpose', 'Date', 'Time In', 'Time Out', 'Status'])
    for r in visitors:
        writer.writerow([
            r['id'],
            sanitize_csv_cell(r['name']),
            sanitize_csv_cell(r['contact']),
            sanitize_csv_cell(r['purpose']),
            sanitize_csv_cell(r['date']),
            sanitize_csv_cell(r['time_in']),
            sanitize_csv_cell(r['time_out'] or ''),
            sanitize_csv_cell(r['status'])
        ])

    filename = "visitors_export.csv"
    if start_date and end_date:
        filename = f"visitors_{start_date}_to_{end_date}.csv"
    elif start_date:
        filename = f"visitors_from_{start_date}.csv"

    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-disposition": f"attachment; filename={filename}"}
    )

if __name__ == '__main__':
    is_debug = os.environ.get('FLASK_DEBUG', 'True').lower() in ('true', '1')
    app.run(debug=is_debug)
