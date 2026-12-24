import streamlit as st
import pandas as pd
from datetime import datetime
from zoneinfo import ZoneInfo
import io
import base64
from openpyxl.drawing.image import Image as XLImage
from PIL import Image
from supabase import create_client, Client
from openpyxl.utils import get_column_letter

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

# ============ CLOUD DATABASE CONNECTION ============
@st.cache_resource
def init_supabase():
    url = st.secrets["SUPABASE_URL"]
    key = st.secrets["SUPABASE_KEY"]
    return create_client(url, key)

supabase = init_supabase()

# ============ AUTO-CREATE TABLES IF THEY DON'T EXIST ============
def ensure_tables_exist():
    """Creates tables if they don't exist using Supabase REST API"""
    try:
        # Try to query the staff table
        supabase.table("staff").select("staff_id").limit(1).execute()
    except Exception as e:
        if "PGRST125" in str(e) or "Invalid path" in str(e):
            # Table doesn't exist, create it via SQL
            st.warning("⚠️ Tables not found. Creating them automatically...")
            try:
                supabase.rpc('create_tables_if_not_exist').execute()
            except:
                # RPC doesn't exist, use direct SQL via REST
                st.error("""
                    ⚠️ **Tables need to be created manually in Supabase.**
                    
                    Please go to your Supabase Dashboard → SQL Editor and run this:
                    
                    ```sql
                    CREATE TABLE IF NOT EXISTS staff (
                        staff_id TEXT PRIMARY KEY,
                        full_name TEXT UNIQUE NOT NULL,
                        role TEXT NOT NULL,
                        employment_type TEXT NOT NULL,
                        gender TEXT NOT NULL
                    );
                    
                    CREATE TABLE IF NOT EXISTS attendance (
                        id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                        staff_id TEXT NOT NULL,
                        full_name TEXT NOT NULL,
                        role TEXT NOT NULL,
                        date TEXT NOT NULL,
                        arrival TEXT,
                        departure TEXT,
                        checkin_img TEXT,
                        checkout_img TEXT
                    );
                    
                    ALTER TABLE staff ENABLE ROW LEVEL SECURITY;
                    ALTER TABLE attendance ENABLE ROW LEVEL SECURITY;
                    
                    CREATE POLICY "Allow all staff" ON staff FOR ALL USING (true) WITH CHECK (true);
                    CREATE POLICY "Allow all attendance" ON attendance FOR ALL USING (true) WITH CHECK (true);
                    ```
                    
                    Then restart your Supabase project (Settings → General → Restart project).
                """)
                st.stop()

# Call this at startup
ensure_tables_exist()

# ============ DATA FUNCTIONS ============
def get_staff_rows():
    try:
        response = supabase.table("staff").select("*").order("staff_id").execute()
        return response.data
    except Exception as e:
        st.error(f"Error fetching staff: {e}")
        return []

def register_staff(staff_id, name, role, emp_type, gender):
    # Check ID
    if supabase.table("staff").select("staff_id").eq("staff_id", staff_id).execute().data:
        return False, f"Staff ID '{staff_id}' already registered."
    # Check Name
    if supabase.table("staff").select("full_name").ilike("full_name", name).execute().data:
        return False, f"Name '{name}' already exists."
    
    try:
        supabase.table("staff").insert({
            "staff_id": staff_id, "full_name": name, "role": role, 
            "employment_type": emp_type, "gender": gender
        }).execute()
        return True, f"'{name}' registered successfully!"
    except Exception as e:
        return False, f"Error: {str(e)}"

def get_today_status(staff_id, today):
    response = supabase.table("attendance").select("id, arrival, departure, checkin_img, checkout_img").eq("staff_id", staff_id).eq("date", today).execute()
    rows = response.data
    if not rows: return {"state": "not_clocked"}
    open_row = [r for r in rows if not r.get("departure")]
    if open_row: 
        r = open_row[0]
        return {"state": "open", "id": r["id"], "arrival": r["arrival"], "checkin_img": r.get("checkin_img")}
    return {"state": "completed"}

def do_clock_in(staff_id, name, role, today, now, img_b64):
    if get_today_status(staff_id, today)["state"] != "not_clocked":
        return False, "Already clocked in today."
    try:
        supabase.table("attendance").insert({
            "staff_id": staff_id, "full_name": name, "role": role, 
            "date": today, "arrival": now, "departure": None, "checkin_img": img_b64
        }).execute()
        return True, "Clocked IN successfully!"
    except Exception as e:
        return False, f"Error: {str(e)}"

def do_clock_out(staff_id, today, now, img_b64):
    s = get_today_status(staff_id, today)
    if s["state"] != "open": return False, "No active shift."
    arrival_dt = datetime.strptime(f"{today} {s['arrival']}", "%Y-%m-%d %H:%M:%S").replace(tzinfo=IST)
    hours = (datetime.now(IST) - arrival_dt).total_seconds() / 3600
    if hours < 3: return False, f"Wait {int((3 - hours) * 60)} mins (Min 3h shift)."
    
    try:
        supabase.table("attendance").update({"departure": now, "checkout_img": img_b64}).eq("id", s["id"]).execute()
        return True, "Clocked OUT successfully!"
    except Exception as e:
        return False, f"Error: {str(e)}"

# ============ UI ============
st.title("🏥 Hospital Attendance")
st.caption("☁️ Data is permanently saved in the Cloud!")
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
    options = [f"{r['staff_id']} - {r['full_name']} ({r['role']}) [{r['employment_type']}]" for r in staff_rows]

    if not options:
        st.warning("No staff registered yet.")
    else:
        search_id = st.text_input("🔍 Search Staff ID", key="search_id")
        if search_id:
            match = supabase.table("staff").select("*").eq("staff_id", search_id.strip()).execute().data
            if match:
                m = match[0]
                st.session_state["staff_select"] = f"{m['staff_id']} - {m['full_name']} ({m['role']})"
                st.success(f"✅ Found: {m['full_name']}")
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
            imgs = supabase.table("attendance").select("checkin_img, checkout_img").eq("staff_id", sid).eq("date", today).execute().data
            if imgs:
                imgs = imgs[0]
                col1, col2 = st.columns(2)
                with col1:
                    if imgs.get("checkin_img"): st.image(base64.b64decode(imgs["checkin_img"]), caption="Check-In", width=150)
                with col2:
                    if imgs.get("checkout_img"): st.image(base64.b64decode(imgs["checkout_img"]), caption="Check-Out", width=150)

# ---------- TAB 3: REPORT & BACKUP ----------
with tab_rep:
    st.subheader("Attendance Report")
    today_ist_date = datetime.now(IST).date()
    date_range = st.date_input("Select Date Range", value=(today_ist_date, today_ist_date))
    
    if len(date_range) == 2:
        start_date = date_range[0].strftime("%Y-%m-%d")
        end_date = date_range[1].strftime("%Y-%m-%d")
        
        response = supabase.table("attendance").select("*, staff:staff_id(employment_type, gender)").gte("date", start_date).lte("date", end_date).order("date", desc=True).execute()
        raw_data = response.data
        
        if not raw_data:
            st.info("No records found.")
        else:
            df = pd.DataFrame([{
                "Date": r["date"], "StaffID": r["staff_id"], "FullName": r["full_name"], 
                "Role": r["role"], "EmploymentType": r["staff"]["employment_type"], 
                "Gender": r["staff"]["gender"], "ArrivalTime": r["arrival"], 
                "DepartureTime": r.get("departure"), "checkin_img": r.get("checkin_img"), 
                "checkout_img": r.get("checkout_img"),
                "Status": "COMPLETED" if r.get("departure") else "ON SHIFT"
            } for r in raw_data])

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

            def create_excel_with_images(dataframe):
                buffer = io.BytesIO()
                with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
                    df_text = dataframe.drop(columns=['checkin_img', 'checkout_img'])
                    df_text.to_excel(writer, index=False, sheet_name="Attendance")
                    ws = writer.sheets["Attendance"]
                    n = len(df_text.columns)
                    col_in = get_column_letter(n + 1)
                    col_out = get_column_letter(n + 2)
                    ws[f"{col_in}1"] = "Check-In Photo"
                    ws[f"{col_out}1"] = "Check-Out Photo"
                    ws.column_dimensions[col_in].width = 12
                    ws.column_dimensions[col_out].width = 12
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

            excel_data = create_excel_with_images(df)
            st.download_button(
                label=f"⬇️ Download Excel Report WITH Photos ({start_date} to {end_date})",
                data=excel_data,
                file_name=f"Attendance_{start_date}_to_{end_date}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                use_container_width=True
            )

    st.divider()
    st.subheader("💾 Data Backup & Export")
    st.success("☁️ Your data is permanently safe in the Supabase Cloud!")
