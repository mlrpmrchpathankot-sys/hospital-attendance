import streamlit as st
import sqlite3
import pandas as pd
from datetime import datetime
from zoneinfo import ZoneInfo
import io
import base64
from pathlib import Path
from openpyxl.drawing.image import Image as XLImage
from openpyxl.utils import get_column_letter
from PIL import Image

# ============ PAGE SETUP ============
st.set_page_config(page_title="Hospital Attendance", page_icon="🏥", layout="centered", initial_sidebar_state="collapsed")

# ============ MOBILE APP STYLING ============
st.markdown("""
    <style>
    #MainMenu {visibility: hidden;} footer {visibility: hidden;} header {visibility: hidden;}
    .stDeployButton {display: none;}
    .stButton > button { width: 100%; padding: 14px; font-size: 16px; font-weight: bold; border-radius: 10px; margin-top: 5px; }
    .stTextInput > div > div > input, .stDateInput > div > div > input { font-size: 16px; padding: 12px; }
    h1 {text-align: center; font-size: 24px; margin-bottom: 10px;}
    div[data-testid="stRadio"] > label { font-size: 14px; font-weight: bold; }
    div[data-testid="stFileUploader"] { width: 100%; margin-top: 10px; }
    div[data-testid="stFileUploader"] > section { padding: 0; border: none; }
    div[data-testid="stFileUploader"] > section > button {
        width: 100%; padding: 16px; font-size: 18px; font-weight: bold; border-radius: 12px;
        color: white; border: none; cursor: pointer; margin-top: 5px;
        background-color: #28a745 !important; color: transparent !important; position: relative;
    }
    div[data-testid="stFileUploader"] > section > button::after {
        content: "📷 Click to Check In"; color: white; position: absolute; left: 0; top: 50%;
        transform: translateY(-50%); width: 100%; text-align: center; pointer-events: none;
    }
    div[data-testid="stFileUploader"] > section > p { display: none; }
    .access-instructions { background: #f0f8ff; padding: 15px; border-radius: 8px; border-left: 4px solid #2196F3; margin: 10px 0; }
    </style>
""", unsafe_allow_html=True)

# ============ TIMEZONE & HELPERS ============
IST = ZoneInfo("Asia/Kolkata")
def get_today_ist(): return datetime.now(IST).strftime("%Y-%m-%d")
def get_time_ist(): return datetime.now(IST).strftime("%H:%M:%S")

def compress_image_to_base64(uploaded_file, max_size=(640, 640)):
    if uploaded_file is None: return None
    img = Image.open(uploaded_file)
    img.thumbnail(max_size, Image.Resampling.LANCZOS)
    buffer = io.BytesIO()
    img.save(buffer, format="JPEG", quality=70)
    return base64.b64encode(buffer.getvalue()).decode('utf-8')

# ============ DATABASE ============
DB_FILE = "hospital.db"

def get_conn():
    conn = sqlite3.connect(DB_FILE, timeout=15)
    conn.execute("PRAGMA journal_mode=WAL;")
    return conn

def init_db():
    conn = get_conn(); c = conn.cursor()
    c.execute("""CREATE TABLE IF NOT EXISTS staff (
        staff_id TEXT PRIMARY KEY, full_name TEXT UNIQUE COLLATE NOCASE, role TEXT NOT NULL,
        employment_type TEXT NOT NULL, gender TEXT NOT NULL)""")
    c.execute("""CREATE TABLE IF NOT EXISTS attendance (
        id INTEGER PRIMARY KEY AUTOINCREMENT, staff_id TEXT NOT NULL, full_name TEXT NOT NULL, 
        role TEXT NOT NULL, date TEXT NOT NULL, arrival TEXT, departure TEXT,
        checkin_img TEXT, checkout_img TEXT)""")
    try:
        c.execute("ALTER TABLE staff ADD COLUMN employment_type TEXT DEFAULT 'Regular'")
        c.execute("ALTER TABLE staff ADD COLUMN gender TEXT DEFAULT 'Male'")
    except: pass
    conn.commit(); conn.close()

init_db()

# ============ DATA FUNCTIONS ============
def get_staff_rows():
    conn = get_conn(); c = conn.cursor()
    c.execute("SELECT staff_id, full_name, role, employment_type, gender FROM staff ORDER BY staff_id")
    rows = c.fetchall(); conn.close(); return rows

def register_staff(staff_id, name, role, emp_type, gender):
    conn = get_conn(); c = conn.cursor()
    if c.execute("SELECT 1 FROM staff WHERE staff_id=?", (staff_id,)).fetchone():
        conn.close(); return False, f"Staff ID '{staff_id}' already registered."
    if c.execute("SELECT 1 FROM staff WHERE full_name=? COLLATE NOCASE", (name,)).fetchone():
        conn.close(); return False, f"Name '{name}' already exists."
    try:
        c.execute("INSERT INTO staff(staff_id, full_name, role, employment_type, gender) VALUES (?,?,?,?,?)", 
                  (staff_id, name, role, emp_type, gender))
        conn.commit(); conn.close(); return True, f"'{name}' registered successfully!"
    except sqlite3.IntegrityError:
        conn.close(); return False, "Duplicate entry."

def get_today_status(staff_id, today):
    conn = get_conn(); c = conn.cursor()
    c.execute("SELECT id, arrival, departure, checkin_img, checkout_img FROM attendance WHERE staff_id=? AND date=?", (staff_id, today))
    rows = c.fetchall(); conn.close()
    if not rows: return {"state": "not_clocked"}
    open_row = [r for r in rows if not r[2]]
    if open_row: return {"state": "open", "id": open_row[0][0], "arrival": open_row[0][1], "checkin_img": open_row[0][3]}
    return {"state": "completed"}

def do_clock_in(staff_id, name, role, today, now, img_b64):
    if get_today_status(staff_id, today)["state"] != "not_clocked":
        return False, "Already clocked in today."
    conn = get_conn(); c = conn.cursor()
    c.execute("INSERT INTO attendance(staff_id, full_name, role, date, arrival, departure, checkin_img) VALUES (?,?,?,?,?,?,?)", 
              (staff_id, name, role, today, now, None, img_b64))
    conn.commit(); conn.close(); return True, "Clocked IN successfully!"

def do_clock_out(staff_id, today, now, img_b64):
    s = get_today_status(staff_id, today)
    if s["state"] != "open": return False, "No active shift."
    arrival_dt = datetime.strptime(f"{today} {s['arrival']}", "%Y-%m-%d %H:%M:%S").replace(tzinfo=IST)
    hours = (datetime.now(IST) - arrival_dt).total_seconds() / 3600
    if hours < 3: return False, f"Wait {int((3 - hours) * 60)} mins (Min 3h shift)."
    conn = get_conn(); c = conn.cursor()
    c.execute("UPDATE attendance SET departure=?, checkout_img=? WHERE id=?", (now, img_b64, s["id"]))
    conn.commit(); conn.close(); return True, "Clocked OUT successfully!"

# ============ EXCEL EXPORT WITH IMAGES (FIXED) ============
def create_excel_with_images(dataframe):
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        df_text = dataframe.drop(columns=['checkin_img', 'checkout_img'])
        df_text.to_excel(writer, index=False, sheet_name="Attendance")
        ws = writer.sheets["Attendance"]

        n = len(df_text.columns)          # number of text columns
        col_in  = get_column_letter(n + 1)
        col_out = get_column_letter(n + 2)

        # Header labels for the photo columns
        ws[f"{col_in}1"]  = "Check-In Photo"
        ws[f"{col_out}1"] = "Check-Out Photo"
        ws.column_dimensions[col_in].width  = 12
        ws.column_dimensions[col_out].width = 12
        for c in range(1, n + 1):
            ws.column_dimensions[get_column_letter(c)].width = 15

        for idx, row in dataframe.iterrows():
            excel_row = idx + 2
            ws.row_dimensions[excel_row].height = 60
            if pd.notna(row['checkin_img']) and isinstance(row['checkin_img'], str):
                img = XLImage(io.BytesIO(base64.b64decode(row['checkin_img'])))
                img.width = 60; img.height = 60
                ws.add_image(img, f"{col_in}{excel_row}")
            if pd.notna(row['checkout_img']) and isinstance(row['checkout_img'], str):
                img = XLImage(io.BytesIO(base64.b64decode(row['checkout_img'])))
                img.width = 60; img.height = 60
                ws.add_image(img, f"{col_out}{excel_row}")
    return buffer.getvalue()

# ============ UI ============
st.title("🏥 Hospital Attendance")
tab_reg, tab_att, tab_rep = st.tabs(["🧑‍⚕️ Register", "⏱️ Attendance", "📊 Report & Backup"])

# ---------- TAB 1: REGISTER ----------
with tab_reg:
    st.subheader("New Staff Registration")
    with st.form("reg_form", clear_on_submit=True):
        sid = st.text_input("Staff ID", placeholder="e.g., 101")
        name = st.text_input("Full Name", placeholder="e.g., John Doe")
        role = st.text_input("Role / Dept", placeholder="e.g., Nurse")
        st.markdown("**Employment Type (Required):**")
        emp_type = st.radio("Select Type", ["Regular", "Outsource", "Contract"], horizontal=True, index=0)
        st.markdown("**Gender (Required):**")
        gender = st.radio("Select Gender", ["Male", "Female"], horizontal=True, index=0)
        submitted = st.form_submit_button("Register Staff", type="primary")
    if submitted:
        if not sid.strip() or not name.strip() or not role.strip():
            st.error("Please fill in all text fields.")
        else:
            ok, msg = register_staff(sid.strip(), name.strip(), role.strip(), emp_type, gender)
            (st.success if ok else st.error)(msg)

# ---------- TAB 2: MARK ATTENDANCE ----------
with tab_att:
    st.subheader("Daily Attendance")
    staff_rows = get_staff_rows()
    options = [f"{r[0]} - {r[1]} ({r[2]}) [{r[3]}]" for r in staff_rows]

    if not options:
        st.warning("No staff registered yet.")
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
        sid = selected.split(" - ")[0]
        name = selected.split(" - ")[1].split(" (")[0]
        role = selected.split("(")[1].split(")")[0]

        today = get_today_ist()
        now = get_time_ist()
        status = get_today_status(sid, today)

        if status["state"] == "not_clocked":
            st.info("Tap the button below to open camera and Check In instantly.")
            clock_in_photo = st.camera_input("", key=f"cam_in_{sid}")
            if clock_in_photo is not None:
                img_b64 = compress_image_to_base64(clock_in_photo)
                ok, msg = do_clock_in(sid, name, role, today, now, img_b64)
                if ok: st.success(f"✅ {msg} Time: {now}"); st.rerun() 
                else: st.error(msg)

        elif status["state"] == "open":
            arr = datetime.strptime(f"{today} {status['arrival']}", "%Y-%m-%d %H:%M:%S").replace(tzinfo=IST)
            hrs = (datetime.now(IST) - arr).total_seconds() / 3600
            st.success(f"✅ Checked IN at {status['arrival']}")
            if status.get("checkin_img") and isinstance(status["checkin_img"], str):
                st.image(base64.b64decode(status["checkin_img"]), caption="Check-In Selfie", width=150)

            if hrs < 3:
                st.warning(f"⏳ Minimum 3 hours required. Wait **{int((3 - hrs) * 60)} mins** to Check Out.")
            else:
                st.info("3 hours completed. Tap below to take a selfie and Check Out.")
                clock_out_photo = st.camera_input("", key=f"cam_out_{sid}")
                if clock_out_photo is not None:
                    img_b64 = compress_image_to_base64(clock_out_photo)
                    ok, msg = do_clock_out(sid, today, now, img_b64)
                    if ok: st.success(f"🏁 {msg} Time: {now}"); st.rerun()
                    else: st.error(msg)

        elif status["state"] == "completed":
            st.success("✅ Shift completed for today.")
            conn = get_conn(); c = conn.cursor()
            c.execute("SELECT checkin_img, checkout_img FROM attendance WHERE staff_id=? AND date=?", (sid, today))
            imgs = c.fetchone(); conn.close()
            col1, col2 = st.columns(2)
            with col1:
                if imgs and imgs[0] and isinstance(imgs[0], str): st.image(base64.b64decode(imgs[0]), caption="Check-In", width=150)
            with col2:
                if imgs and imgs[1] and isinstance(imgs[1], str): st.image(base64.b64decode(imgs[1]), caption="Check-Out", width=150)

# ---------- TAB 3: REPORT & BACKUP ----------
with tab_rep:
    st.subheader("Attendance Report")
    today_ist_date = datetime.now(IST).date()
    date_range = st.date_input("Select Date Range", value=(today_ist_date, today_ist_date))
    
    if len(date_range) == 2:
        start_date = date_range[0].strftime("%Y-%m-%d")
        end_date = date_range[1].strftime("%Y-%m-%d")
        
        conn = get_conn()
        query = """SELECT a.date AS 'Date', s.staff_id AS 'StaffID', s.full_name AS 'FullName', 
                          s.role AS 'Role', s.employment_type AS 'EmploymentType', s.gender AS 'Gender',
                          a.arrival AS 'ArrivalTime', a.departure AS 'DepartureTime',
                          a.checkin_img AS 'checkin_img', a.checkout_img AS 'checkout_img',
                          CASE WHEN a.departure IS NULL THEN 'ON SHIFT' ELSE 'COMPLETED' END AS 'Status'
                   FROM attendance a JOIN staff s ON a.staff_id = s.staff_id
                   WHERE a.date BETWEEN ? AND ? ORDER BY a.date DESC, a.arrival DESC"""
        df = pd.read_sql_query(query, conn, params=(start_date, end_date))
        conn.close()

        if df.empty:
            st.info("No records found.")
        else:
            for _, row in df.iterrows():
                with st.container():
                    col1, col2 = st.columns([1, 2])
                    with col1:
                        if pd.notna(row['checkin_img']) and isinstance(row['checkin_img'], str):
                            st.image(base64.b64decode(row['checkin_img']), width=100)
                        else: st.write("No Photo")
                    with col2:
                        st.markdown(f"**{row['FullName']}** ({row['Role']})<br>ID: {row['StaffID']} | {row['Gender']} | {row['EmploymentType']}", unsafe_allow_html=True)
                        st.write(f"📅 {row['Date']} | 🟢 In: {row['ArrivalTime']} | 🔴 Out: {row['DepartureTime'] or '--'}")
                        st.caption(f"Status: {row['Status']}")
                st.divider()

            excel_data = create_excel_with_images(df)
            st.download_button(
                label=f"⬇️ Download Excel Report WITH Photos ({start_date} to {end_date})",
                data=excel_data,
                file_name=f"Attendance_{start_date}_to_{end_date}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                use_container_width=True
            )

    # ============ BACKUP & MS ACCESS EXPORT ============
    st.divider()
    st.subheader("💾 Data Backup & Export")
    
    st.markdown("### 📊 Export Full Database (with Photos) for MS Access")
    st.markdown("""
    <div class="access-instructions">
    <strong>How to import into MS Access:</strong><br>
    1. Click the button below to download the Excel file (includes staff photos)<br>
    2. Open Microsoft Access → <strong>External Data</strong> tab → <strong>New Data Source</strong> → <strong>From File</strong> → <strong>Excel</strong><br>
    3. Select the downloaded file → <strong>OK</strong> → <strong>"Import the source data into a new table"</strong> → <strong>Finish</strong><br>
    4. Your data + photos are now in Access! ✅
    </div>
    """, unsafe_allow_html=True)
    
    if Path(DB_FILE).exists():
        conn = get_conn()
        full_df = pd.read_sql_query("""
            SELECT a.date AS 'Date', s.staff_id AS 'StaffID', s.full_name AS 'FullName', 
                   s.role AS 'Role', s.employment_type AS 'EmploymentType', s.gender AS 'Gender',
                   a.arrival AS 'ArrivalTime', a.departure AS 'DepartureTime',
                   a.checkin_img AS 'checkin_img', a.checkout_img AS 'checkout_img',
                   CASE WHEN a.departure IS NULL THEN 'ON SHIFT' ELSE 'COMPLETED' END AS 'Status'
            FROM attendance a JOIN staff s ON a.staff_id = s.staff_id
            ORDER BY a.date DESC
        """, conn)
        conn.close()
        
        if not full_df.empty:
            excel_data = create_excel_with_images(full_df)   # <-- NOW INCLUDES PHOTOS
            st.download_button(
                label="⬇️ Download Full Database as Excel WITH Photos",
                data=excel_data,
                file_name=f"Hospital_Full_Database_{get_today_ist()}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                use_container_width=True,
                type="primary"
            )
            st.success("✅ This Excel file contains all records AND the staff photos!")
        else:
            st.info("No attendance records to export yet.")
    
    st.divider()
    st.markdown("### 🗄️ Raw Database Backup")
    if Path(DB_FILE).exists():
        with open(DB_FILE, "rb") as f:
            st.download_button(
                label="⬇️ Download .db Backup File",
                data=f,
                file_name=f"hospital_backup_{get_today_ist()}.db",
                mime="application/octet-stream",
                use_container_width=True
            )
    else:
        st.warning("No database file found.")
