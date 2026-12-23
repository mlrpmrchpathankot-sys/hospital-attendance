import streamlit as st
import sqlite3
import pandas as pd
from datetime import datetime
from zoneinfo import ZoneInfo
import io
import base64
from openpyxl.drawing.image import Image as XLImage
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
    .report-card { background: #f9f9f9; padding: 15px; border-radius: 10px; margin-bottom: 15px; border: 1px solid #ddd; }
    </style>
""", unsafe_allow_html=True)

# ============ TIMEZONE & HELPERS ============
IST = ZoneInfo("Asia/Kolkata")
def get_today_ist(): return datetime.now(IST).strftime("%Y-%m-%d")
def get_time_ist(): return datetime.now(IST).strftime("%H:%M:%S")

def compress_image_to_base64(uploaded_file, max_size=(640, 640)):
    """Compresses image to save database space and returns Base64 string."""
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
        staff_id TEXT PRIMARY KEY, full_name TEXT UNIQUE COLLATE NOCASE, role TEXT NOT NULL)""")
    # Added checkin_img and checkout_img columns
    c.execute("""CREATE TABLE IF NOT EXISTS attendance (
        id INTEGER PRIMARY KEY AUTOINCREMENT, staff_id TEXT NOT NULL, full_name TEXT NOT NULL, 
        role TEXT NOT NULL, date TEXT NOT NULL, arrival TEXT, departure TEXT,
        checkin_img TEXT, checkout_img TEXT)""")
    conn.commit(); conn.close()
init_db()

# ============ DATA FUNCTIONS ============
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
    conn.commit(); conn.close(); return True, "Clocked IN with photo!"

def do_clock_out(staff_id, today, now, img_b64):
    s = get_today_status(staff_id, today)
    if s["state"] != "open": return False, "No active shift."
    arrival_dt = datetime.strptime(f"{today} {s['arrival']}", "%Y-%m-%d %H:%M:%S").replace(tzinfo=IST)
    hours = (datetime.now(IST) - arrival_dt).total_seconds() / 3600
    if hours < 3: return False, f"Wait {int((3 - hours) * 60)} mins (Min 3h shift)."
    conn = get_conn(); c = conn.cursor()
    c.execute("UPDATE attendance SET departure=?, checkout_img=? WHERE id=?", (now, img_b64, s["id"]))
    conn.commit(); conn.close(); return True, "Clocked OUT with photo!"

# ============ UI ============
st.title("🏥 Hospital Attendance")
tab_reg, tab_att, tab_rep = st.tabs(["🧑‍⚕️ Register", "⏱️ Attendance", "📊 Report"])

# ---------- TAB 1: REGISTER ----------
with tab_reg:
    st.subheader("New Staff Registration")
    with st.form("reg_form", clear_on_submit=True):
        sid = st.text_input("Staff ID", placeholder="e.g., 101")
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
        role = selected.split("(")[1].replace(")", "")

        today = get_today_ist()
        now = get_time_ist()
        status = get_today_status(sid, today)

        # Camera Inputs
        checkin_photo = st.camera_input("📸 Take Check-In Photo", key=f"cam_in_{sid}")
        
        can_in = status["state"] == "not_clocked"
        can_out = False
        checkout_photo = None
        
        if status["state"] == "open":
            arr = datetime.strptime(f"{today} {status['arrival']}", "%Y-%m-%d %H:%M:%S").replace(tzinfo=IST)
            hrs = (datetime.now(IST) - arr).total_seconds() / 3600
            can_out = hrs >= 3
            
            # Show existing checkin photo
            if status.get("checkin_img"):
                st.image(base64.b64decode(status["checkin_img"]), caption="Your Check-In Photo", width=150)
                
            if not can_out:
                st.info(f"⏳ Wait **{int((3 - hrs) * 60)} min** to Clock Out.")
            else:
                checkout_photo = st.camera_input("📸 Take Check-Out Photo", key=f"cam_out_{sid}")
                
        elif status["state"] == "completed":
            st.success("✅ Shift completed for today.")

        # Action Buttons
        if st.button("🟢 CLOCK IN", use_container_width=True, disabled=not can_in, type="primary"):
            if not checkin_photo:
                st.error("Please take a photo before Clocking In!")
            else:
                img_b64 = compress_image_to_base64(checkin_photo)
                ok, msg = do_clock_in(sid, name, role, today, now, img_b64)
                (st.success if ok else st.error)(msg); st.rerun()
                
        if st.button("🔴 CLOCK OUT", use_container_width=True, disabled=not can_out, type="secondary"):
            if not checkout_photo:
                st.error("Please take a photo before Clocking Out!")
            else:
                img_b64 = compress_image_to_base64(checkout_photo)
                ok, msg = do_clock_out(sid, today, now, img_b64)
                (st.success if ok else st.error)(msg); st.rerun()

# ---------- TAB 3: REPORT ----------
with tab_rep:
    st.subheader("Attendance Report")
    today_ist_date = datetime.now(IST).date()
    date_range = st.date_input("Select Date Range", value=(today_ist_date, today_ist_date))
    
    if len(date_range) == 2:
        start_date = date_range[0].strftime("%Y-%m-%d")
        end_date = date_range[1].strftime("%Y-%m-%d")
        
        conn = get_conn()
        query = """SELECT a.date, s.staff_id, s.full_name, s.role, a.arrival, a.departure, a.checkin_img, a.checkout_img,
                          CASE WHEN a.departure IS NULL THEN 'ON SHIFT' ELSE 'DONE' END AS status
                   FROM attendance a JOIN staff s ON a.staff_id = s.staff_id
                   WHERE a.date BETWEEN ? AND ? ORDER BY a.date DESC, a.arrival DESC"""
        df = pd.read_sql_query(query, conn, params=(start_date, end_date))
        conn.close()

        if df.empty:
            st.info(f"No records found.")
        else:
            # Display as Cards for Mobile (with images)
            for _, row in df.iterrows():
                with st.container():
                    col1, col2 = st.columns([1, 2])
                    with col1:
                        if row['checkin_img']:
                            st.image(base64.b64decode(row['checkin_img']), width=100)
                        else:
                            st.write("No Photo")
                    with col2:
                        st.markdown(f"**{row['full_name']}** ({row['role']})<br>ID: {row['staff_id']}", unsafe_allow_html=True)
                        st.write(f"📅 {row['date']} | 🟢 In: {row['arrival']} | 🔴 Out: {row['departure'] or '--'}")
                        st.caption(f"Status: {row['status']}")
                st.divider()

            # Excel Export with Images
            def create_excel_with_images(dataframe):
                buffer = io.BytesIO()
                with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
                    # Drop image columns for the text sheet
                    df_text = dataframe.drop(columns=['checkin_img', 'checkout_img'])
                    df_text.to_excel(writer, index=False, sheet_name="Attendance")
                    
                    ws = writer.sheets["Attendance"]
                    # Adjust column widths
                    ws.column_dimensions['A'].width = 12
                    ws.column_dimensions['B'].width = 15
                    ws.column_dimensions['C'].width = 20
                    
                    # Insert images into column D and E
                    for idx, row in dataframe.iterrows():
                        excel_row = idx + 2 # +2 because of header and 1-based index
                        ws.row_dimensions[excel_row].height = 60
                        
                        if row['checkin_img']:
                            img_data = base64.b64decode(row['checkin_img'])
                            img = XLImage(io.BytesIO(img_data))
                            img.width = 50; img.height = 50
                            ws.add_image(img, f"D{excel_row}")
                            
                        if row['checkout_img']:
                            img_data = base64.b64decode(row['checkout_img'])
                            img = XLImage(io.BytesIO(img_data))
                            img.width = 50; img.height = 50
                            ws.add_image(img, f"E{excel_row}")
                return buffer.getvalue()

            excel_data = create_excel_with_images(df)
            st.download_button(
                label=f"⬇️ Download Excel with Photos",
                data=excel_data,
                file_name=f"Attendance_{start_date}_to_{end_date}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                use_container_width=True
            )
