# Visitor Entry System

A full-stack visitor management web application designed for reception desks, residential communities, and office security teams. It streamlines visitor check-ins, tracks active occupants in real time, logs check-out timestamps, and provides search, date-range filtering, and CSV report exports.

---

## Key Features

- **Visitor Check-In & Check-Out Workflow**
  - Record visitor details on arrival (Name, Contact Number, Purpose of Visit).
  - Dedicated 12-hour (AM/PM) time picker with a one-click "Current Time" preset, or leave blank to automatically timestamp arrival.
  - Active visitors table showing everyone currently inside the building.
  - One-click check-out button that automatically records departure time and closes the visit.

- **Authority Audit & Date/Time Range Filter**
  - Search and filter records between specific start and end dates.
  - Filter visitors by arrival time window (e.g., morning shift vs. evening shift).
  - Export filtered results directly to CSV with custom date-stamped filenames.

- **Live Search & Quick Navigation**
  - Instant client-side search across names, phone numbers, and visit purposes.
  - Tabbed views with live counters: **Active Visitors** vs. **All Records**.

- **Reliable Local Database (SQLite)**
  - Stores all records in a persistent SQLite database (`visitors.db`).
  - Eliminates file-locking conflicts and data corruption risks associated with plain CSV writes.
  - One-click **Export CSV** button in the navigation header to download complete historical archives.

- **Security & Multi-User Workspaces**
  - Session-based authentication guarding dashboard pages and APIs, plus self-service account registration (`/register`) with optional `INVITE_CODE` gating.
  - Strict per-user data isolation: each account operates inside its own private workspace and can only view, check out, and export its own visitor logs.
  - In-app **Change Password** dialog (`POST /api/change-password`) and hashed credentials (`generate_password_hash` / `check_password_hash`).
  - CSRF token verification across forms and POST APIs, brute-force login rate limiting, anti-spam quotas, security headers, and CSV formula injection sanitization.
  - SQL injection protection via parameterized database queries.

---

## Tech Stack

- **Backend**: Python 3, Flask
- **Database**: SQLite3 (via Python's standard library `sqlite3`)
- **Frontend**: HTML5, CSS3 (CSS Grid & Flexbox, responsive design), Vanilla JavaScript (Fetch API)

---

## Project Structure

```text
visitor_entry_web/
├── app.py                 # Flask server, API endpoints, and SQLite queries
├── visitors.db            # SQLite database file (auto-created on first run)
├── templates/
│   └── index.html         # Main dashboard interface
├── static/
│   ├── style.css          # Responsive dashboard styles
│   └── script.js          # Client-side validation, search, filter & async requests
└── README.md              # Project documentation
```

---

## Getting Started

### Prerequisites

- Python 3.8 or higher installed on your system.

### Installation & Setup

1. **Clone or navigate to the project directory**:
   ```bash
   cd visitor_entry_web
   ```

2. **(Optional) Create and activate a virtual environment**:
   - On Windows:
     ```bash
     python -m venv venv
     venv\Scripts\activate
     ```
   - On macOS/Linux:
     ```bash
     python3 -m venv venv
     source venv/bin/activate
     ```

3. **Install dependencies**:
   ```bash
   pip install Flask
   ```

4. **Run the server**:
   ```bash
   python app.py
   ```

5. **Access the application**:
   Open your browser and navigate to:
   ```text
   http://127.0.0.1:5000
   ```
   Log in with the default administrator credentials (or click **Create an account** to set up a separate private workspace):
   - **Username**: `admin`
   - **Password**: `admin123` *(change this immediately via the **🔑 Password** button after logging in)*

---

## API Reference

| Endpoint | Method | Description | Parameters / Payload |
| :--- | :---: | :--- | :--- |
| `/` | `GET` | Serves the main web dashboard | None |
| `/api/checkin` | `POST` | Registers a new visitor entry | JSON: `{ "name", "contact", "purpose", "timeIn" (optional) }` |
| `/api/visitors` | `GET` | Fetches visitor records | Query params: `filter` (`active`/`all`), `start_date`, `end_date`, `start_time`, `end_time` |
| `/api/checkout/<id>` | `POST` | Marks visitor as checked out with current timestamp | URL parameter: `visitor_id` |
| `/api/export` | `GET` | Downloads visitor records as a CSV file | Query params: `filter`, `start_date`, `end_date`, `start_time`, `end_time` |

---

## License

This project is open source and available under the [MIT License](LICENSE).
