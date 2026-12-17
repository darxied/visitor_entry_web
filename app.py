from flask import Flask, request, jsonify, render_template, Response, session, redirect, url_for
import sqlite3
import csv
import io
from datetime import datetime
import os
from functools import wraps
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
# Secret key used to securely sign session cookies
app.secret_key = os.environ.get('SECRET_KEY', 'visitor-entry-system-secret-key-2026')
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, 'visitors.db')
LEGACY_CSV_PATH = os.path.join(BASE_DIR, 'visitor_data.csv')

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

def query_visitors(filter_type='all', start_date=None, end_date=None, start_time=None, end_time=None):
    conn = get_db()
    cursor = conn.cursor()

    conditions = []
    params = []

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

    # Create users table for authentication
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            role TEXT DEFAULT 'admin',
            created_at TEXT NOT NULL
        )
    ''')
    conn.commit()

    # Create default admin account if no users exist
    cursor.execute('SELECT COUNT(*) FROM users')
    if cursor.fetchone()[0] == 0:
        default_pwd_hash = generate_password_hash('admin123')
        cursor.execute('''
            INSERT INTO users (username, password_hash, role, created_at)
            VALUES (?, ?, 'admin', ?)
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
                        INSERT INTO visitors (name, contact, purpose, date, time_in, time_out, status)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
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
        username = (request.form.get('username') or '').strip()
        password = (request.form.get('password') or '').strip()

        if not username or not password:
            error_message = 'Please enter both username and password.'
        else:
            conn = get_db()
            cursor = conn.cursor()
            cursor.execute('SELECT id, username, password_hash, role FROM users WHERE username = ?', (username,))
            user = cursor.fetchone()
            conn.close()

            # Verify username exists and password matches hashed password
            if user and check_password_hash(user['password_hash'], password):
                session['user_id'] = user['id']
                session['username'] = user['username']
                session['role'] = user['role']
                return redirect(url_for('index'))
            else:
                error_message = 'Invalid username or password. Please try again.'

    return render_template('login.html', error=error_message)

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))

@app.route('/')
@login_required
def index():
    return render_template('index.html', username=session.get('username', 'Admin'))

@app.route('/api/checkin', methods=['POST'])
@app.route('/submit', methods=['POST'])
@login_required
def checkin():
    data = request.json or {}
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

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        INSERT INTO visitors (name, contact, purpose, date, time_in, time_out, status)
        VALUES (?, ?, ?, ?, ?, NULL, 'IN')
    ''', (name, contact, purpose, date_str, time_in))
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
        filter_type=filter_type,
        start_date=start_date,
        end_date=end_date,
        start_time=start_time,
        end_time=end_time
    )

    return jsonify({'status': 'success', 'visitors': visitors})

@app.route('/api/checkout/<int:visitor_id>', methods=['POST'])
@login_required
def checkout(visitor_id):
    now = datetime.now()
    time_out = now.strftime('%I:%M %p')

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT id, name, status FROM visitors WHERE id = ?", (visitor_id,))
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
        WHERE id = ?
    ''', (time_out, visitor_id))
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
            r['name'],
            r['contact'],
            r['purpose'],
            r['date'],
            r['time_in'],
            r['time_out'] or '',
            r['status']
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
