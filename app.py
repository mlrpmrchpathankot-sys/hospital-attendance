import streamlit as st
import sqlite3
import pandas as pd
from datetime import datetime
import io

# ============ PAGE SETUP (must be first) ============
st.set_page_config(
    page_title="Hospital Staff Attendance",
    page_icon="🏥",
    layout="centered",
)

# ============ DATABASE (SQLite, safe for multi-user) ============
DB_FILE = "hospital.db"

def get_conn():
    conn = sqlite3.connect(DB_FILE, timeout=15)
    conn.execute("PRAGMA journal_mode=WAL;")   # allows concurrent reads/writes
    return conn

def init_db():
    conn = get_conn(); c = conn.cursor()
    c.execute("""CREATE TABLE IF NOT EXISTS staff (
        staff_id  TEXT PRIMARY KEY,
        full_name TEXT UNIQUE COLLATE NOCASE,   -- case-insensitive uniqueness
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
        conn.close(); return False, f"A staff member named '{name}' already exists."
    try:
        c.execute("INSERT INTO staff(staff_id, full_name, role) VALUES (?,?,?)",
                  (staff_id, name, role))
        conn.commit(); conn.close(); return True, f"'{name}' registered successfully!"
    except sqlite3.IntegrityError:
        conn.close(); return False, "Duplicate entry detected."

def get_today_status(staff_id, today):
    """Returns dict: {'state':'not_clocked'|'open'|'completed', ...}"""
    conn = get_conn(); c = conn.cursor()
    c.execute("SELECT id, arrival, departure FROM attendance WHERE staff_id=? AND date=?",
              (staff_id, today))
    rows = c.fetchall(); conn.close()
    if not rows:
        return {"state": "not_clocked"}
    open_row = [r for r in rows if not r[2]]          # departure empty = on shift
    if open_row:
        return {"state": "open", "id": open_row[0][0], "arrival": open_row[0][1]}
    return {"state": "completed"}

def do_clock_in(staff_id, name, role, today, now):
    if get_today_status(staff_id, today)["state"] != "not_clocked":
        return False, "Already clocked in / completed today."
    conn = get_conn(); c = conn.cursor()
    c.execute("INSERT INTO attendance(staff_id, full_name, role, date, arrival, departure) "
              "VALUES (?,?,?,?,?,?)", (staff_id, name, role, today, now, None))
    conn.commit(); conn.close(); return True, "Clocked IN."

def do_clock_out(staff_id, today, now):
    s = get_today_status(staff_id, today)
    if s["state"] != "open":
        return False, "No active shift to close."
    # 3-hour rule
    arrival_dt = datetime.strptime(f"{today} {s['arrival']}", "%Y-%m-%d %H:%M:%S")
    hours = (datetime.now() - arrival_dt).total_seconds() / 3600
    if hours < 3:
        return False, f"Cannot clock out yet — only {hours:.1f}h worked (min 3h)."
    conn = get_conn(); c = conn.cursor()
    c.execute("UPDATE attendance SET departure=? WHERE id=?", (now, s["id"]))
    conn.commit(); conn.close(); return True, "Clocked OUT."

# ============ UI ============
st.title("🏥 Hospital Staff Attendance System")
st.caption("Works on desktop and mobile browsers.")

tab_reg, tab_att, tab_rep = st.tabs(["🧑‍⚕️ Register Staff", "⏱️ Mark Attendance", "📊 Daily Report"])

# ---------- TAB 1: REGISTER ----------
with tab_reg:
    st.subheader("New Staff Registration")
    with st.form("reg_form", clear_on_submit=True):
        sid  = st.text_input("Staff ID (unique)")
        name = st.text_input("Full Name")
        role = st.text_input("Role / Department")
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
        st.warning("No staff registered yet. Use the **Register Staff** tab first.")
    else:
        col1, col2 = st.columns([3, 1])
        with col1:
            search_id = st.text_input("Search Staff ID", key="search_id")
        with col2:
            st.write("")  # spacer to align button
            do_search = st.button("🔍 Search", use_container_width=True)

        # Auto-select in the dropdown when search finds a match
        if do_search:
            conn = get_conn(); c = conn.cursor()
            c.execute("SELECT staff_id, full_name, role FROM staff WHERE staff_id=?", (search_id.strip(),))
            m = c.fetchone(); conn.close()
            if m:
                st.session_state["staff_select"] = f"{m[0]} - {m[1]} ({m[2]})"
                st.success(f"✅ Found: {m[1]} | Role: {m[2]}")
            else:
                st.error(f"❌ Staff ID '{search_id}' not found.")

        selected = st.selectbox("Or select from list", options, key="staff_select")

        # Parse selection
        sid  = selected.split(" - ")[0]
        name = selected.split(" - ")[1].split(" (")[0]
        role = selected.split("(")[1].replace(")", "")

        today = datetime.now().strftime("%Y-%m-%d")
        now   = datetime.now().strftime("%H:%M:%S")
        status = get_today_status(sid, today)

        # Compute button states + 3-hour countdown
        can_in = status["state"] == "not_clocked"
        can_out = False
        if status["state"] == "open":
            arr = datetime.strptime(f"{today} {status['arrival']}", "%Y-%m-%d %H:%M:%S")
            hrs = (datetime.now() - arr).total_seconds() / 3600
            can_out = hrs >= 3
            if not can_out:
                st.info(f"⏳ Clocked in at {status['arrival']}. "
                        f"Wait **{int((3 - hrs) * 60)} min** before Clock Out (min 3h shift).")
        elif status["state"] == "completed":
            st.success("✅ Shift already completed for today.")

        b1, b2 = st.columns(2)
        with b1:
            if st.button("🟢 Clock IN", use_container_width=True, disabled=not can_in):
                ok, msg = do_clock_in(sid, name, role, today, now)
                (st.success if ok else st.error)(msg); st.rerun()
        with b2:
            if st.button("🔴 Clock OUT", use_container_width=True, disabled=not can_out):
                ok, msg = do_clock_out(sid, today, now)
                (st.success if ok else st.error)(msg); st.rerun()

# ---------- TAB 3: DAILY REPORT + EXCEL EXPORT ----------
with tab_rep:
    st.subheader("Daily Report")
    report_date = st.date_input("Select date", value=datetime.today())
    rd = report_date.strftime("%Y-%m-%d")

    conn = get_conn()
    df = pd.read_sql_query("""
        SELECT s.staff_id AS 'Staff ID', s.full_name AS 'Full Name', s.role AS 'Role',
               COALESCE(a.arrival,'--')   AS 'Arrival Time',
               COALESCE(a.departure,'--') AS 'Departure Time',
               CASE WHEN a.id IS NULL THEN 'ABSENT'
                    WHEN a.departure IS NULL THEN 'PRESENT (on shift)'
                    ELSE 'PRESENT' END AS 'Status'
        FROM staff s
        LEFT JOIN attendance a ON s.staff_id = a.staff_id AND a.date = ?
        ORDER BY s.staff_id""", conn, params=(rd,))
    conn.close()

    st.dataframe(df, use_container_width=True)
    st.write(f"Present: {len(df[df['Status'].str.startswith('PRESENT')])} | "
             f"Absent: {len(df[df['Status']=='ABSENT'])}")

    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Attendance")
    st.download_button(
        label="⬇️ Download Excel Report",
        data=buffer.getvalue(),
        file_name=f"Attendance_{rd}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )