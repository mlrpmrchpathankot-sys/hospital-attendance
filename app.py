import streamlit as st
import sqlite3
import pandas as pd
from datetime import datetime, date
from zoneinfo import ZoneInfo
import io

# ============ PAGE SETUP ============
st.set_page_config(
    page_title="Hospital Attendance", 
    page_icon="🏥", 
    layout="centered",
    initial_sidebar_state="collapsed" # Hides sidebar for a cleaner mobile look
)

# ============ MOBILE APP STYLING (The Magic Part) ============
st.markdown("""
    <style>
    /* Hide the default Streamlit header, menu, and footer to make it look like a real app */
    #MainMenu {visibility: hidden;}
    footer {visibility: hidden;}
    header {visibility: hidden;}
    .stDeployButton {display: none;}
    
    /* Make buttons full-width, bigger, and easier to tap on mobile */
    .stButton > button {
        width: 100%;
        padding: 14px;
        font-size: 16px;
        font-weight: bold;
        border-radius: 10px;
        margin-top: 5px;
    }
    
    /* Make text inputs larger for mobile typing */
    .stTextInput > div > div > input, .stDateInput > div > div > input {
        font-size: 16px;
        padding: 12px;
    }
    
    /* Make the tabs look like a bottom navigation bar */
    .stTabs [data-baseweb="tab-list"] {
        gap: 4px;
        background-color: #f0f2f6;
        border-radius: 10px;
        padding: 4px;
    }
    .stTabs [data-baseweb="tab"] {
        padding: 10px 16px;
        border-radius: 8px;
        font-size: 14px;
    }
    
    /* Center the main title */
    h1 {text-align: center; font-size: 24px; margin-bottom: 10px;}
    </style>
""", unsafe_allow_html=True)

# ============ TIMEZONE FIX ============
IST = ZoneInfo("Asia/Kolkata")

def get_today_ist(): return datetime.now(IST).strftime("%Y-%m-%d")
def get_time_ist(): return datetime.now(IST).strftime("%H:%M:%S")

# ============ DATABASE ============
DB_FILE = "hospital.db"

def get_conn():
    conn = sqlite3.connect(DB_FILE, timeout=15)
    conn.execute("PRAGMA journal_mode=WAL;")
    return conn

def init_db():
    conn = get_conn(); c = conn.cursor()
    c.execute("""CREATE TABLE IF NOT EXISTS staff (
        staff_id  TEXT PRIMARY KEY,
        full_name TEXT UNIQUE COLLATE NOCASE,
        role      TEXT NOT NULL)""")
    c.execute("""CREATE TABLE IF NOT EXISTS attendance (
        id        INTEGER PRIMARY KEY AUTOINCREMENT,
        staff_id  TEXT NOT NULL,
        full_name TEXT NOT NULL,
        role      TEXT NOT NULL,
        date      TEXT NOT NULL,
        arrival   TEXT,
        departure TEXT)""")
    conn.commit(); conn.close()

init_db()

# ============ DATA HELPERS ============
def get_staff_rows():
    conn = get_conn(); c = conn.cursor()
    c.execute("SELECT staff_id, full_name, role FROM staff ORDER BY staff_id")
    rows = c.fetchall(); conn.close(); return rows

def register_staff(staff_id, name, role):
    conn = get_conn(); c = conn.cursor()
    if c.execute("SELECT 1 FROM staff WHERE staff_id=?", (staff_id,)).fetchone():
        conn.close(); return False, f"Staff ID '{staff_id}' already registered."
    if c.execute("SELECT 1 FROM staff WHERE full_name=? COLLATE NOCASE", (name,)).fetchone():
        conn.close(); return False, f"Name '{name}' already exists."
    try:
        c.execute("INSERT INTO staff(staff_id, full_name, role) VALUES (?,?,?)", (staff_id, name, role))
        conn.commit(); conn.close(); return True, f"'{name}' registered!"
    except sqlite3.IntegrityError:
        conn.close(); return False, "Duplicate entry."

def get_today_status(staff_id, today):
    conn = get_conn(); c = conn.cursor()
    c.execute("SELECT id, arrival, departure FROM attendance WHERE staff_id=? AND date=?", (staff_id, today))
    rows = c.fetchall(); conn.close()
    if not rows: return {"state": "not_clocked"}
    open_row = [r for r in rows if not r[2]]
    if open_row: return {"state": "open", "id": open_row[0][0], "arrival": open_row[0][1]}
    return {"state": "completed"}

def do_clock_in(staff_id, name, role, today, now):
    if get_today_status(staff_id, today)["state"] != "not_clocked":
        return False, "Already clocked in today."
    conn = get_conn(); c = conn.cursor()
    c.execute("INSERT INTO attendance(staff_id, full_name, role, date, arrival, departure) VALUES (?,?,?,?,?,?)", 
              (staff_id, name, role, today, now, None))
    conn.commit(); conn.close(); return True, "Clocked IN successfully!"

def do_clock_out(staff_id, today, now):
    s = get_today_status(staff_id, today)
    if s["state"] != "open": return False, "No active shift to close."
    arrival_dt = datetime.strptime(f"{today} {s['arrival']}", "%Y-%m-%d %H:%M:%S").replace(tzinfo=IST)
    hours = (datetime.now(IST) - arrival_dt).total_seconds() / 3600
    if hours < 3: return False, f"Wait {int((3 - hours) * 60)} mins (Min 3h shift)."
    conn = get_conn(); c = conn.cursor()
    c.execute("UPDATE attendance SET departure=? WHERE id=?", (now, s["id"]))
    conn.commit(); conn.close(); return True, "Clocked OUT successfully!"

# ============ UI ============
st.title("🏥 Hospital Attendance")

tab_reg, tab_att, tab_rep = st.tabs(["🧑‍⚕️ Register", "⏱️ Attendance", "📊 Report"])

# ---------- TAB 1: REGISTER ----------
with tab_reg:
    st.subheader("New Staff Registration")
    with st.form("reg_form", clear_on_submit=True):
        sid  = st.text_input("Staff ID", placeholder="e.g., 101")
        name = st.text_input("Full Name", placeholder="e.g., John Doe")
        role = st.text_input("Role / Dept", placeholder="e.g., Nurse")
        submitted = st.form_submit_button("Register Staff", type="primary")
    if submitted:
        ok, msg = register_staff(sid.strip(), name.strip(), role.strip())
        (st.success if ok else st.error)(msg)

# ---------- TAB 2: MARK ATTENDANCE ----------
with tab_att:
    st.subheader("Daily Attendance")
    staff_rows = get_staff_rows()
    options = [f"{r[0]} - {r[1]} ({r[2]})" for r in staff_rows]

    if not options:
        st.warning("No staff registered yet. Go to the **Register** tab first.")
    else:
        search_id = st.text_input("🔍 Search Staff ID", key="search_id")
        if search_id:
            conn = get_conn(); c = conn.cursor()
            c.execute("SELECT staff_id, full_name, role FROM staff WHERE staff_id=?", (search_id.strip(),))
            m = c.fetchone(); conn.close()
            if m:
                st.session_state["staff_select"] = f"{m[0]} - {m[1]} ({m[2]})"
                st.success(f"✅ Found: {m[1]}")
            else: st.error(f"❌ ID '{search_id}' not found.")

        selected = st.selectbox("Select Staff Member", options, key="staff_select")
        sid  = selected.split(" - ")[0]
        name = selected.split(" - ")[1].split(" (")[0]
        role = selected.split("(")[1].replace(")", "")

        today = get_today_ist()
        now   = get_time_ist()
        status = get_today_status(sid, today)

        can_in = status["state"] == "not_clocked"
        can_out = False
        if status["state"] == "open":
            arr = datetime.strptime(f"{today} {status['arrival']}", "%Y-%m-%d %H:%M:%S").replace(tzinfo=IST)
            hrs = (datetime.now(IST) - arr).total_seconds() / 3600
            can_out = hrs >= 3
            if not can_out:
                st.info(f"⏳ Clocked in at {status['arrival']}. Wait **{int((3 - hrs) * 60)} min** to Clock Out.")
        elif status["state"] == "completed":
            st.success("✅ Shift completed for today.")

        # Full width buttons for mobile tapping
        if st.button("🟢 CLOCK IN", use_container_width=True, disabled=not can_in, type="primary"):
            ok, msg = do_clock_in(sid, name, role, today, now)
            (st.success if ok else st.error)(msg); st.rerun()
            
        if st.button("🔴 CLOCK OUT", use_container_width=True, disabled=not can_out, type="secondary"):
            ok, msg = do_clock_out(sid, today, now)
            (st.success if ok else st.error)(msg); st.rerun()

# ---------- TAB 3: DAILY REPORT ----------
with tab_rep:
    st.subheader("Attendance Report")
    today_ist_date = datetime.now(IST).date()
    date_range = st.date_input("Select Date Range", value=(today_ist_date, today_ist_date))
    
    if len(date_range) == 2:
        start_date = date_range[0].strftime("%Y-%m-%d")
        end_date = date_range[1].strftime("%Y-%m-%d")
        
        conn = get_conn()
        query = """
            SELECT a.date AS 'Date', s.staff_id AS 'ID', s.full_name AS 'Name', 
                   s.role AS 'Role', a.arrival AS 'In', a.departure AS 'Out',
                   CASE WHEN a.departure IS NULL THEN 'ON SHIFT' ELSE 'DONE' END AS 'Status'
            FROM attendance a JOIN staff s ON a.staff_id = s.staff_id
            WHERE a.date BETWEEN ? AND ? ORDER BY a.date DESC
        """
        df = pd.read_sql_query(query, conn, params=(start_date, end_date))
        conn.close()

        if df.empty:
            st.info(f"No records between {start_date} and {end_date}.")
        else:
            st.dataframe(df, use_container_width=True, hide_index=True)
            
            buffer = io.BytesIO()
            with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
                df.to_excel(writer, index=False, sheet_name="Report")
            
            st.download_button(
                label=f"⬇️ Download Excel ({start_date} to {end_date})",
                data=buffer.getvalue(),
                file_name=f"Attendance_{start_date}_to_{end_date}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                use_container_width=True
            )
