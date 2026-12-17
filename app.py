import os
import re
import sqlite3
from datetime import datetime
from zoneinfo import ZoneInfo
from uuid import uuid4

try:
    import google.generativeai as genai
except ImportError:
    genai = None

try:
    import psycopg2
    from psycopg2.extras import RealDictCursor
except ImportError:
    psycopg2 = None
    RealDictCursor = None
from flask import Flask, render_template, request, jsonify

app = Flask(__name__)
app.config["JSON_SORT_KEYS"] = False

DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
SQLITE_PATH = os.getenv("SQLITE_PATH", "commands.db")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
if GEMINI_API_KEY and genai is not None:
    genai.configure(api_key=GEMINI_API_KEY)
    model = genai.GenerativeModel("models/gemini-2.5-flash")
else:
    model = None

IST = ZoneInfo("Asia/Kolkata")


def get_db():
    """Use Neon PostgreSQL when DATABASE_URL is configured; SQLite locally otherwise."""
    if DATABASE_URL:
        if psycopg2 is None:
            raise RuntimeError("PostgreSQL driver missing. Install requirements.txt first.")
        return psycopg2.connect(DATABASE_URL, cursor_factory=RealDictCursor, sslmode="require")
    conn = sqlite3.connect(SQLITE_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def db_is_postgres():
    return bool(DATABASE_URL)


def init_db():
    conn = get_db()
    cur = conn.cursor()
    if db_is_postgres():
        cur.execute("""
            CREATE TABLE IF NOT EXISTS conversations (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL DEFAULT 'New Chat',
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id BIGSERIAL PRIMARY KEY,
                conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
                role TEXT NOT NULL CHECK (role IN ('user','assistant')),
                content TEXT NOT NULL,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
        """)
        cur.execute("CREATE INDEX IF NOT EXISTS idx_messages_conversation ON messages(conversation_id, id)")
    else:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS conversations (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL DEFAULT 'New Chat',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id TEXT NOT NULL,
                role TEXT NOT NULL CHECK (role IN ('user','assistant')),
                content TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
            )
        """)
        cur.execute("CREATE INDEX IF NOT EXISTS idx_messages_conversation ON messages(conversation_id, id)")
    conn.commit()
    cur.close()
    conn.close()


def now_ist_string():
    return datetime.now(IST).strftime("%d-%m-%Y %I:%M:%S %p")


def create_conversation(title="New Chat"):
    chat_id = str(uuid4())
    conn = get_db()
    cur = conn.cursor()
    if db_is_postgres():
        cur.execute("INSERT INTO conversations (id,title) VALUES (%s,%s)", (chat_id, title))
    else:
        now = now_ist_string()
        cur.execute("INSERT INTO conversations (id,title,created_at,updated_at) VALUES (?,?,?,?)", (chat_id, title, now, now))
    conn.commit()
    cur.close()
    conn.close()
    return chat_id


def add_message(chat_id, role, content):
    conn = get_db()
    cur = conn.cursor()
    if db_is_postgres():
        cur.execute("INSERT INTO messages (conversation_id,role,content) VALUES (%s,%s,%s)", (chat_id, role, content))
        cur.execute("UPDATE conversations SET updated_at=NOW() WHERE id=%s", (chat_id,))
    else:
        cur.execute("INSERT INTO messages (conversation_id,role,content,created_at) VALUES (?,?,?,?)", (chat_id, role, content, now_ist_string()))
        cur.execute("UPDATE conversations SET updated_at=? WHERE id=?", (now_ist_string(), chat_id))
    conn.commit()
    cur.close()
    conn.close()


def get_conversation_messages(chat_id, limit=None):
    conn = get_db()
    cur = conn.cursor()
    if limit:
        if db_is_postgres():
            cur.execute("SELECT role,content,created_at FROM messages WHERE conversation_id=%s ORDER BY id DESC LIMIT %s", (chat_id, limit))
        else:
            cur.execute("SELECT role,content,created_at FROM messages WHERE conversation_id=? ORDER BY id DESC LIMIT ?", (chat_id, limit))
        rows = list(cur.fetchall())[::-1]
    else:
        if db_is_postgres():
            cur.execute("SELECT role,content,created_at FROM messages WHERE conversation_id=%s ORDER BY id", (chat_id,))
        else:
            cur.execute("SELECT role,content,created_at FROM messages WHERE conversation_id=? ORDER BY id", (chat_id,))
        rows = cur.fetchall()
    cur.close()
    conn.close()
    return [dict(r) for r in rows]


def predefined_response(text):
    if "time" in text:
        return "Current time is " + datetime.now(IST).strftime("%I:%M %p")
    if "date" in text:
        return "Today's date is " + datetime.now(IST).strftime("%d %B %Y")
    fixed = [
        (("google",), "Opening Google"), (("youtube",), "Opening YouTube"),
        (("hey syra",), "Hi! How can I help you?"),
        (("who are you",), "I am Syra, your personal voice assistant."),
        (("what is your name",), "My name is Syra."),
        (("how are you",), "I am fine. Thank you for asking."),
        (("good morning",), "Good Morning! Have a great day."),
        (("good afternoon",), "Good Afternoon! How can I help you?"),
        (("good evening",), "Good Evening! Hope you are doing well."),
        (("thank you",), "You are welcome. Anything else?"),
        (("bye",), "Goodbye. Have a nice day."),
        (("i love you",), "Thank you. That's very kind of you."),
        (("who made you",), "I was created by Tanya."),
        (("tell me a joke",), "Why do programmers prefer dark mode? Because light attracts bugs."),
        (("what can you do",), "I can answer questions, tell time and date, and respond to voice commands."),
        (("hello",), "Hello! How can I help you today?"),
        (("gmail",), "Opening Gmail"), (("chatgpt",), "Opening ChatGPT"),
        (("linkedin",), "Opening LinkedIn"), (("weather",), "Opening Weather"),
    ]
    for keys, answer in fixed:
        if any(k in text for k in keys):
            return answer
    return None


@app.route('/')
def home():
    return render_template('index.html')


@app.route('/api/chats', methods=['GET', 'POST', 'DELETE'])
def chats():
    if request.method == 'POST':
        title = (request.get_json(silent=True) or {}).get('title', 'New Chat')[:80]
        return jsonify({"conversation_id": create_conversation(title), "title": title}), 201
    conn = get_db()
    cur = conn.cursor()
    if request.method == 'DELETE':
        cur.execute("DELETE FROM conversations")
        conn.commit()
        cur.close(); conn.close()
        return jsonify({"success": True})
    if db_is_postgres():
        cur.execute("""SELECT c.id,c.title,c.updated_at,
                    (SELECT content FROM messages m WHERE m.conversation_id=c.id ORDER BY m.id DESC LIMIT 1) AS last_message
                    FROM conversations c ORDER BY c.updated_at DESC""")
    else:
        cur.execute("""SELECT c.id,c.title,c.updated_at,
                    (SELECT content FROM messages m WHERE m.conversation_id=c.id ORDER BY m.id DESC LIMIT 1) AS last_message
                    FROM conversations c ORDER BY c.rowid DESC""")
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    for row in rows:
        if row.get('updated_at'):
            row['updated_at'] = str(row['updated_at'])
    return jsonify(rows)


@app.route('/api/chats/<chat_id>', methods=['GET', 'DELETE'])
def chat_detail(chat_id):
    conn = get_db()
    cur = conn.cursor()
    if request.method == 'DELETE':
        if db_is_postgres():
            cur.execute("DELETE FROM conversations WHERE id=%s", (chat_id,))
        else:
            cur.execute("DELETE FROM messages WHERE conversation_id=?", (chat_id,))
            cur.execute("DELETE FROM conversations WHERE id=?", (chat_id,))
        conn.commit(); cur.close(); conn.close()
        return jsonify({"success": True})
    if db_is_postgres():
        cur.execute("SELECT id,title FROM conversations WHERE id=%s", (chat_id,))
    else:
        cur.execute("SELECT id,title FROM conversations WHERE id=?", (chat_id,))
    conversation = cur.fetchone()
    cur.close(); conn.close()
    if not conversation:
        return jsonify({"error": "Chat not found"}), 404
    return jsonify({"conversation": dict(conversation), "messages": get_conversation_messages(chat_id)})


@app.route('/command', methods=['POST'])
def command():
    data = request.get_json(silent=True) or {}
    text = (data.get('command') or '').strip()
    chat_id = data.get('conversation_id')
    if not text:
        return jsonify({"error": "Please enter a message."}), 400
    if not chat_id:
        chat_id = create_conversation(text[:60])
    # Ensure supplied conversation exists.
    conn = get_db(); cur = conn.cursor()
    if db_is_postgres():
        cur.execute("SELECT id FROM conversations WHERE id=%s", (chat_id,))
    else:
        cur.execute("SELECT id FROM conversations WHERE id=?", (chat_id,))
    exists = cur.fetchone(); cur.close(); conn.close()
    if not exists:
        return jsonify({"error": "This chat no longer exists. Please start a new chat."}), 404

    add_message(chat_id, 'user', text)
    reply = predefined_response(text.lower())
    if reply is None:
        if model is None:
            reply = "Gemini API key is not configured. Please add GEMINI_API_KEY in environment variables."
        else:
            try:
                history = get_conversation_messages(chat_id, limit=20)
                # Include previous turns, but do not duplicate the current user message.
                history = history[:-1]
                contents = []
                for item in history:
                    contents.append({"role": "user" if item['role'] == 'user' else "model", "parts": [item['content']]})
                contents.append({"role": "user", "parts": [text]})
                response = model.generate_content(contents)
                reply = re.sub(r'[*#`]', '', response.text or "I couldn't generate a response. Please try again.")
            except Exception as exc:
                reply = "I couldn't connect to the AI service right now. Please try again."
                app.logger.exception("Gemini request failed: %s", exc)
    add_message(chat_id, 'assistant', reply)

    # Set chat title from first user message only.
    title = text[:55] + ("…" if len(text) > 55 else "")
    conn = get_db(); cur = conn.cursor()
    if db_is_postgres():
        cur.execute("UPDATE conversations SET title=%s WHERE id=%s AND title='New Chat'", (title, chat_id))
    else:
        cur.execute("UPDATE conversations SET title=? WHERE id=? AND title='New Chat'", (title, chat_id))
    conn.commit(); cur.close(); conn.close()
    return jsonify({"response": reply, "conversation_id": chat_id, "title": title})


@app.route('/history')
def history():
    # Backward-compatible endpoint: returns chat list rather than the old flat command list.
    return chats()


init_db()

if __name__ == "__main__":
    app.run(debug=True)
