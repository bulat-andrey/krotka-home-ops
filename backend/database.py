import os
import sqlite3
from datetime import datetime

DB_PATH = os.environ.get("DB_PATH", "/data/krotka.db")


def get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, definition: str):
    columns = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in columns:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def _rebuild_zones_without_name_unique(conn: sqlite3.Connection):
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'zones'"
    ).fetchone()
    if not row or "name TEXT NOT NULL UNIQUE" not in row["sql"]:
        return
    conn.executescript("""
        PRAGMA foreign_keys=OFF;
        CREATE TABLE zones_rebuild (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT,
            name TEXT NOT NULL,
            type TEXT,
            sun_exposure TEXT,
            notes TEXT,
            active INTEGER NOT NULL DEFAULT 1
        );
        INSERT INTO zones_rebuild (id, code, name, type, sun_exposure, notes, active)
        SELECT id, code, name, type, sun_exposure, notes, active FROM zones;
        DROP TABLE zones;
        ALTER TABLE zones_rebuild RENAME TO zones;
        PRAGMA foreign_keys=ON;
    """)


def init_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = get_db()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS zones (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT,
            name TEXT NOT NULL,
            type TEXT,
            sun_exposure TEXT,
            notes TEXT,
            active INTEGER NOT NULL DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS watering_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            zone_id INTEGER NOT NULL REFERENCES zones(id),
            date TEXT NOT NULL,
            duration_min INTEGER,
            method TEXT,
            notes TEXT
        );

        CREATE TABLE IF NOT EXISTS weather_daily (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date TEXT NOT NULL UNIQUE,
            temp_max REAL,
            temp_min REAL,
            rain_mm REAL,
            forecast_rain_mm REAL,
            raw_json TEXT
        );

        CREATE TABLE IF NOT EXISTS wind_hourly (
            ts TEXT PRIMARY KEY,
            date TEXT NOT NULL,
            wind_speed_kt REAL,
            raw_json TEXT
        );

        CREATE TABLE IF NOT EXISTS recommendations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            zone_id INTEGER NOT NULL REFERENCES zones(id),
            date TEXT NOT NULL,
            status TEXT NOT NULL,
            reason TEXT
        );

        CREATE TABLE IF NOT EXISTS contractors (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE
        );

        CREATE TABLE IF NOT EXISTS mowing_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date TEXT NOT NULL,
            contractor_id INTEGER REFERENCES contractors(id),
            quality INTEGER,
            notes TEXT,
            photos TEXT
        );

        CREATE TABLE IF NOT EXISTS assets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            location TEXT,
            manufacturer TEXT,
            model TEXT,
            serial_number TEXT,
            installation_year INTEGER,
            service_contact TEXT,
            last_service_at TEXT,
            last_repair_at TEXT,
            notes TEXT
        );

        CREATE TABLE IF NOT EXISTS requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            case_code TEXT UNIQUE,
            contractor_id INTEGER REFERENCES contractors(id),
            work_item_id INTEGER REFERENCES work_items(id),
            status TEXT NOT NULL DEFAULT 'draft',
            sent_at TEXT,
            due_at TEXT,
            last_response_at TEXT,
            summary TEXT,
            next_action TEXT,
            created_at TEXT
        );

        CREATE TABLE IF NOT EXISTS emails (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            request_id INTEGER REFERENCES requests(id),
            direction TEXT NOT NULL,
            sender TEXT,
            recipient TEXT,
            subject TEXT,
            body TEXT,
            sent_at TEXT,
            attachments TEXT,
            provider TEXT,
            external_id TEXT,
            internet_message_id TEXT,
            conversation_id TEXT,
            web_link TEXT
        );

        CREATE TABLE IF NOT EXISTS outlook_connections (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL UNIQUE REFERENCES users(id),
            email TEXT NOT NULL,
            folder_name TEXT NOT NULL,
            access_token TEXT,
            refresh_token TEXT,
            expires_at INTEGER,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS outlook_auth_states (
            state TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id),
            folder_name TEXT NOT NULL,
            created_at INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date TEXT NOT NULL,
            type TEXT,
            title TEXT,
            description TEXT,
            zone_id INTEGER REFERENCES zones(id),
            contractor_id INTEGER REFERENCES contractors(id)
        );

        CREATE TABLE IF NOT EXISTS expenses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date TEXT NOT NULL,
            title TEXT NOT NULL,
            vendor TEXT,
            amount REAL NOT NULL,
            currency TEXT NOT NULL DEFAULT 'PLN',
            category TEXT,
            kind TEXT NOT NULL DEFAULT 'reimbursable',
            reimbursement_status TEXT NOT NULL DEFAULT 'pending',
            work_item_id INTEGER REFERENCES work_items(id),
            request_id INTEGER REFERENCES requests(id),
            notes TEXT,
            attachments TEXT,
            deleted_at TEXT
        );

        CREATE TABLE IF NOT EXISTS work_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            category TEXT,
            status TEXT NOT NULL DEFAULT 'idea',
            priority TEXT NOT NULL DEFAULT 'medium',
            target_date TEXT,
            estimated_cost REAL,
            notes TEXT,
            deleted_at TEXT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL UNIQUE,
            display_name TEXT,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'member',
            active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
    """)
    _ensure_column(conn, "zones", "code", "TEXT")
    _ensure_column(conn, "zones", "notes", "TEXT")
    _ensure_column(conn, "zones", "active", "INTEGER NOT NULL DEFAULT 1")
    _rebuild_zones_without_name_unique(conn)
    _ensure_column(conn, "requests", "deleted_at", "TEXT")
    _ensure_column(conn, "requests", "case_code", "TEXT")
    _ensure_column(conn, "requests", "work_item_id", "INTEGER REFERENCES work_items(id)")
    _ensure_column(conn, "requests", "asset_id", "INTEGER REFERENCES assets(id)")
    _ensure_column(conn, "requests", "date_for_date", "TEXT")
    _ensure_column(conn, "requests", "estimated_completion_date", "TEXT")
    _ensure_column(conn, "requests", "created_at", "TEXT")
    _ensure_column(conn, "emails", "provider", "TEXT")
    _ensure_column(conn, "emails", "external_id", "TEXT")
    _ensure_column(conn, "emails", "internet_message_id", "TEXT")
    _ensure_column(conn, "emails", "conversation_id", "TEXT")
    _ensure_column(conn, "emails", "web_link", "TEXT")
    for column, definition in (
        ("email","TEXT"),("phone","TEXT"),("website","TEXT"),("specialty","TEXT"),
        ("relationship_status","TEXT"),("notes","TEXT")
    ):
        _ensure_column(conn, "contractors", column, definition)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS outlook_sync_cursors (
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            folder_id TEXT NOT NULL,
            folder_name TEXT NOT NULL,
            source_kind TEXT NOT NULL,
            last_checked_at TEXT NOT NULL,
            high_water_received_at TEXT,
            high_water_message_id TEXT,
            last_imported INTEGER NOT NULL DEFAULT 0,
            last_linked INTEGER NOT NULL DEFAULT 0,
            last_unlinked INTEGER NOT NULL DEFAULT 0,
            last_skipped INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (user_id, folder_id)
        )
    """)
    _ensure_column(conn, "expenses", "vendor", "TEXT")
    _ensure_column(conn, "expenses", "currency", "TEXT NOT NULL DEFAULT 'PLN'")
    _ensure_column(conn, "expenses", "category", "TEXT")
    _ensure_column(conn, "expenses", "kind", "TEXT NOT NULL DEFAULT 'reimbursable'")
    _ensure_column(conn, "expenses", "reimbursement_status", "TEXT NOT NULL DEFAULT 'pending'")
    _ensure_column(conn, "expenses", "work_item_id", "INTEGER REFERENCES work_items(id)")
    _ensure_column(conn, "expenses", "request_id", "INTEGER REFERENCES requests(id)")
    _ensure_column(conn, "expenses", "notes", "TEXT")
    _ensure_column(conn, "expenses", "attachments", "TEXT")
    _ensure_column(conn, "expenses", "deleted_at", "TEXT")
    _ensure_column(conn, "work_items", "category", "TEXT")
    _ensure_column(conn, "work_items", "status", "TEXT NOT NULL DEFAULT 'idea'")
    _ensure_column(conn, "work_items", "priority", "TEXT NOT NULL DEFAULT 'medium'")
    _ensure_column(conn, "work_items", "target_date", "TEXT")
    _ensure_column(conn, "work_items", "estimated_cost", "REAL")
    _ensure_column(conn, "work_items", "notes", "TEXT")
    _ensure_column(conn, "work_items", "deleted_at", "TEXT")
    _ensure_column(conn, "work_items", "created_at", "TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP")
    _ensure_column(conn, "work_items", "updated_at", "TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP")
    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_zones_code ON zones(code) WHERE code IS NOT NULL AND code != ''"
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_wind_hourly_date ON wind_hourly(date)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_expenses_date ON expenses(date)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_expenses_deleted ON expenses(deleted_at)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_requests_work_item_id ON requests(work_item_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_requests_asset_id ON requests(asset_id)")
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_requests_case_code ON requests(case_code) WHERE case_code IS NOT NULL AND case_code != ''")
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_emails_provider_external_id ON emails(provider, external_id) WHERE provider IS NOT NULL AND external_id IS NOT NULL")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_emails_conversation_id ON emails(conversation_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_expenses_work_item_id ON expenses(work_item_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_work_items_deleted ON work_items(deleted_at)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_work_items_target_date ON work_items(target_date)")

    # Give pre-existing requests a stable human-facing code as well.
    current_year = datetime.now().year
    missing_codes = conn.execute(
        "SELECT id FROM requests WHERE case_code IS NULL OR case_code = '' ORDER BY id"
    ).fetchall()
    for row in missing_codes:
        conn.execute(
            "UPDATE requests SET case_code = ? WHERE id = ?",
            (f"KRT-{current_year}-{row['id']:04d}", row["id"]),
        )

    # Seed zones
    zones = [
        ("газон", "lawn", "sun"),
        ("самшиты", "bushes", "partial"),
        ("новые посадки", "new_plants", "mixed"),
        ("тень", "shade_area", "shade"),
        ("солнце", "sun_area", "sun"),
    ]
    for name, type_, sun in zones:
        existing = conn.execute(
            "SELECT id FROM zones WHERE name = ? AND type = ? LIMIT 1",
            (name, type_),
        ).fetchone()
        if not existing:
            conn.execute(
                "INSERT INTO zones (name, type, sun_exposure) VALUES (?, ?, ?)",
                (name, type_, sun),
            )

    # Seed contractors
    for name in ("Andrei", "Dawid", "Mateusz", "Bartek", "Gestia"):
        conn.execute("INSERT OR IGNORE INTO contractors (name) VALUES (?)", (name,))

    contractor_records = [
        ("Gestia","patrycja.gruszka@gestia.pl","511 828 700",None,"Administracja nieruchomości","administrator","Patrycja Gruszka; koordynuje zgłoszenia i kontaktuje wykonawców."),
        ("GDE Polska","serwis@gde.pl","12 256 50 35 wew. 3","https://www.gde.pl","Diagnostyka i serwis systemów COMMAX","serwis do rozważenia","Kontakt: Andrzej Smagowicz. Do diagnozy GDE wskazało stację bramową, dystrybutory na drodze do lokatora i jego monitor."),
        ("CentralGaz / K&M Szymaniak","centralgaz@wp.pl",None,None,"Serwis kotłowni i kotła","obsługa potwierdzona","Wizyta 30.11.2026: usterka czujnika temperatury zewnętrznej; wymiana pozostaje do potwierdzenia."),
        ("Strażpol","strazpol@gmail.com",None,None,"Ochrona przeciwpożarowa, oznakowanie i konsultacja komórek","zlecenie / odpowiedź oczekiwana","Patrycja zleciła oględziny i montaż oznaczeń; wcześniej pytała o komórki. Kontakt widoczny w korespondencji: Andrzej Bartosiński."),
        ("BPS Construction","b.jesionowski@bpsconstruction.pl",None,None,"Ocena zawilgocenia","zapytanie wysłane","Zapytanie o oględziny i rekomendację; stała obsługa niepotwierdzona."),
        ("BZP Obiekt","bzpobiekt@gmail.com",None,None,"Ogrzewanie zjazdu do garażu","zapytanie wysłane","Zapytanie Patrycji o czujnik i możliwość naprawy. Wykonawca stały niepotwierdzony."),
        ("4tunato","4tunato@wp.pl",None,None,"Serwis domofonów","zapytanie wysłane","Zapytanie o oględziny domofonów; status stałego wykonawcy do potwierdzenia."),
        ("Brammar",None,None,None,"Brama garażowa; historycznie także domofon","umowa historyczna do potwierdzenia","Widziana umowa z 12.08.2014 r.; aneks zapowiedziany na 7.12.2026. Potwierdzić aktualność i zakres. Brammar nie chce podejmować kolejnej naprawy domofonu."),
    ]
    for name,email,phone,website,specialty,status,notes in contractor_records:
        conn.execute("INSERT OR IGNORE INTO contractors(name) VALUES (?)",(name,))
        conn.execute("""UPDATE contractors SET email=COALESCE(email,?), phone=COALESCE(phone,?),
            website=COALESCE(website,?), specialty=COALESCE(specialty,?),
            relationship_status=COALESCE(relationship_status,?), notes=COALESCE(notes,?) WHERE name=?""",
            (email,phone,website,specialty,status,notes,name))

    # Seed the current Krotka 12 topics as editable work items. The title is the
    # natural idempotency key, so restarting the app never duplicates them.
    current_topics = [
        ("Parking – przegląd i konserwacja bramy wjazdowej", "parking", "high", "Profilaktyka bramy wjazdowej i elementów automatyki.") ,
        ("Ogrzewanie zjazdu do parkingu – test przed mrozami", "heating", "high", "Sprawdzić czujnik, sterowanie, harmonogram i zużycie energii.") ,
        ("Domofon – analiza i modernizacja systemu", "access", "medium", "Zebrać warianty wymiany starego domofonu i porównać koszty.") ,
        ("Wilgoć i odspojony tynk przy wejściu do parkingu", "moisture", "high", "Dwa miejsca przy drzwiach: przyczyna wilgoci, hydroizolacja, naprawa tynku i malowanie.") ,
        ("Komórki lokatorskie przy długich miejscach parkingowych – 7 lokali", "storage", "medium", "Rozważyć metalowe profile, zamykanie i zgodność z przepisami przeciwpożarowymi.") ,
        ("Dach – naprawa uszkodzonych wyciągów", "roof", "high", "Spisać uszkodzone wyciągi i zlecić naprawę.") ,
        ("Poddasze i budynek – kontrola izolacji termicznej oraz termowizja", "energy", "medium", "Przed mrozami sprawdzić izolację, mostki cieplne, przecieki i zasadność wymiany okien.") ,
        ("Oznakowanie przeciwpożarowe – naklejki", "fire_safety", "medium", "Uzupełnić brakujące oznaczenia przeciwpożarowe.") ,
    ]
    for title, category, priority, notes in current_topics:
        conn.execute(
            """INSERT INTO work_items (title, category, status, priority, notes)
               SELECT ?, ?, 'idea', ?, ?
               WHERE NOT EXISTS (SELECT 1 FROM work_items WHERE title = ?)""",
            (title, category, priority, notes, title),
        )

    conn.commit()
    conn.close()
