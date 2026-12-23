import tkinter as tk
from tkinter import ttk, messagebox
import pandas as pd
import datetime
import os

# --- File Configurations ---
STAFF_FILE = "staff_registry.xlsx"
ATTENDANCE_FILE = "hospital_attendance.xlsx"
ATTENDANCE_COLS = ["Staff ID", "Full Name", "Role", "Date", "Arrival Time", "Departure Time"]

# --- Data Management Functions ---
def load_staff_registry():
    if os.path.exists(STAFF_FILE):
        df = pd.read_excel(STAFF_FILE)
        # Force all columns to string to avoid type mismatch issues
        df["Staff ID"] = df["Staff ID"].astype(str)
        df["Full Name"] = df["Full Name"].astype(str)
        df["Role"] = df["Role"].astype(str)
        return df
    return pd.DataFrame(columns=["Staff ID", "Full Name", "Role"])

def load_attendance():
    if os.path.exists(ATTENDANCE_FILE):
        df = pd.read_excel(ATTENDANCE_FILE)
        df["Staff ID"] = df["Staff ID"].astype(str)
        return df.fillna("") 
    return pd.DataFrame(columns=ATTENDANCE_COLS)

def save_attendance(df):
    df.to_excel(ATTENDANCE_FILE, index=False)

# --- Registration Logic with IMPROVED Duplicate Detection ---
def register_staff():
    staff_id = entry_id.get().strip()
    name = entry_name.get().strip()
    role = entry_role.get().strip()

    if not staff_id or not name or not role:
        messagebox.showwarning("Input Error", "All fields are required!")
        return

    df_staff = load_staff_registry()

    # Check Duplicate ID
    if staff_id in df_staff["Staff ID"].values:
        messagebox.showerror("Duplicate Entry", f"Staff ID '{staff_id}' is already registered!")
        return

    # IMPROVED: Check Duplicate Name with better string comparison
    # Clean up existing names: convert to lowercase, strip all whitespace
    existing_names = []
    for n in df_staff["Full Name"].values:
        # Convert to string, lowercase, and remove all extra spaces
        clean_name = str(n).lower().strip()
        # Replace multiple spaces with single space
        clean_name = ' '.join(clean_name.split())
        existing_names.append(clean_name)
    
    # Clean up the new name the same way
    new_name_clean = name.lower().strip()
    new_name_clean = ' '.join(new_name_clean.split())
    
    if new_name_clean in existing_names:
        messagebox.showerror("Duplicate Entry", 
            f"A staff member with the name '{name}' is already registered!\n\n"
            f"Existing entries: {', '.join(set(existing_names))}")
        return

    # Save new staff
    new_row = pd.DataFrame([[staff_id, name, role]], columns=["Staff ID", "Full Name", "Role"])
    df_staff = pd.concat([df_staff, new_row], ignore_index=True)
    df_staff.to_excel(STAFF_FILE, index=False)

    entry_id.delete(0, tk.END)
    entry_name.delete(0, tk.END)
    entry_role.delete(0, tk.END)
    refresh_attendance_dropdown()
    messagebox.showinfo("Success", f"Staff '{name}' registered successfully!")

# --- Attendance Logic ---
def refresh_attendance_dropdown():
    df_staff = load_staff_registry()
    if df_staff.empty:
        dropdown_staff['values'] = ["No staff registered yet"]
        dropdown_staff.set("No staff registered yet")
    else:
        options = [f"{row['Staff ID']} - {row['Full Name']} ({row['Role']})" for _, row in df_staff.iterrows()]
        dropdown_staff['values'] = options
        dropdown_staff.set("")
    update_button_states()

def search_staff():
    search_id = entry_search_id.get().strip()
    
    if not search_id:
        lbl_staff_info.config(text="⚠️ Please enter a Staff ID to search.", fg="orange")
        dropdown_staff.set("")
        update_button_states()
        return

    df_staff = load_staff_registry()
    match = df_staff[df_staff["Staff ID"] == search_id]

    if match.empty:
        lbl_staff_info.config(text=f"❌ Staff ID '{search_id}' not found in registry.", fg="red")
        dropdown_staff.set("")
    else:
        row = match.iloc[0]
        target_text = f"{row['Staff ID']} - {row['Full Name']} ({row['Role']})"
        dropdown_staff.set(target_text)
        lbl_staff_info.config(text=f"✅ Found: {row['Full Name']} | Role: {row['Role']}", fg="green")
    
    update_button_states()

def update_button_states():
    selected = dropdown_staff.get()
    
    btn_in.config(state=tk.DISABLED)
    btn_out.config(state=tk.DISABLED)

    if not selected or selected == "No staff registered yet":
        lbl_status.config(text="Status: Select or search for a staff member.", fg="black")
        return

    staff_id = selected.split(" - ")[0]
    today = datetime.datetime.now().strftime("%Y-%m-%d")
    now = datetime.datetime.now()

    df_att = load_attendance()
    today_records = df_att[(df_att["Staff ID"] == staff_id) & (df_att["Date"] == today)]

    if today_records.empty:
        btn_in.config(state=tk.NORMAL)
        lbl_status.config(text="Status: Ready to Clock IN.", fg="green")
    else:
        latest_record = today_records.iloc[-1]
        arrival_data = latest_record["Arrival Time"]
        departure_str = str(latest_record["Departure Time"])

        if departure_str == "" or departure_str == "nan":
            try:
                if isinstance(arrival_data, datetime.time):
                    arrival_dt = datetime.datetime.combine(datetime.date.today(), arrival_data)
                else:
                    arrival_dt = datetime.datetime.strptime(f"{today} {str(arrival_data)}", "%Y-%m-%d %H:%M:%S")
                
                diff = now - arrival_dt
                hours_worked = diff.total_seconds() / 3600

                if hours_worked >= 3.0:
                    btn_out.config(state=tk.NORMAL)
                    lbl_status.config(text=f"Status: Clocked IN. Ready to Clock OUT.", fg="blue")
                else:
                    remaining_mins = int((3.0 - hours_worked) * 60)
                    lbl_status.config(text=f"⏳ Wait {remaining_mins} mins to Clock OUT (Min 3 hrs shift).", fg="orange")
            except Exception:
                lbl_status.config(text="Error reading arrival time.", fg="red")
        else:
            lbl_status.config(text="✅ Shift already completed for today.", fg="gray")

def clock_in():
    selected = dropdown_staff.get()
    staff_id = selected.split(" - ")[0]
    name = selected.split(" - ")[1].split(" (")[0]
    role = selected.split("(")[1].replace(")", "")
    
    today = datetime.datetime.now().strftime("%Y-%m-%d")
    now = datetime.datetime.now().strftime("%H:%M:%S")
    
    df_att = load_attendance()
    new_row = pd.DataFrame([[staff_id, name, role, today, now, ""]], columns=ATTENDANCE_COLS)
    df_att = pd.concat([df_att, new_row], ignore_index=True)
    save_attendance(df_att)
    
    update_button_states()

def clock_out():
    selected = dropdown_staff.get()
    staff_id = selected.split(" - ")[0]
    name = selected.split(" - ")[1].split(" (")[0]
    
    today = datetime.datetime.now().strftime("%Y-%m-%d")
    now = datetime.datetime.now().strftime("%H:%M:%S")
    
    df_att = load_attendance()
    active_index = df_att[(df_att["Staff ID"] == staff_id) & (df_att["Date"] == today) & (df_att["Departure Time"].isin(["", "nan"]))].index
    
    if len(active_index) > 0:
        df_att.loc[active_index[0], "Departure Time"] = now
        save_attendance(df_att)
        
    update_button_states()

# --- Build the User Interface ---
root = tk.Tk()
root.title("Hospital Staff Attendance System")
root.geometry("550x450")
root.configure(padx=20, pady=10)

tab_control = ttk.Notebook(root)
tab_register = ttk.Frame(tab_control)
tab_attendance = ttk.Frame(tab_control)

tab_control.add(tab_register, text=' 1. Register Staff ')
tab_control.add(tab_attendance, text=' 2. Mark Attendance ')
tab_control.pack(expand=1, fill="both")

# ================= TAB 1: REGISTER STAFF =================
tk.Label(tab_register, text="New Staff Registration", font=("Arial", 14, "bold")).pack(pady=15)

frame_reg = tk.Frame(tab_register)
frame_reg.pack(pady=10)

tk.Label(frame_reg, text="Staff ID (Unique):", width=15, anchor="w").grid(row=0, column=0, pady=5)
entry_id = tk.Entry(frame_reg, width=25)
entry_id.grid(row=0, column=1, pady=5)

tk.Label(frame_reg, text="Full Name:", width=15, anchor="w").grid(row=1, column=0, pady=5)
entry_name = tk.Entry(frame_reg, width=25)
entry_name.grid(row=1, column=1, pady=5)

tk.Label(frame_reg, text="Role / Dept:", width=15, anchor="w").grid(row=2, column=0, pady=5)
entry_role = tk.Entry(frame_reg, width=25)
entry_role.grid(row=2, column=1, pady=5)

btn_register = tk.Button(tab_register, text="Register Staff", command=register_staff, bg="#4CAF50", fg="white", font=("Arial", 10, "bold"), width=15)
btn_register.pack(pady=20)

# ================= TAB 2: MARK ATTENDANCE =================
tk.Label(tab_attendance, text="Daily Attendance", font=("Arial", 14, "bold")).pack(pady=10)

frame_search = tk.Frame(tab_attendance)
frame_search.pack(pady=5)

tk.Label(frame_search, text="Search Staff ID:", font=("Arial", 10)).grid(row=0, column=0, padx=5)
entry_search_id = tk.Entry(frame_search, width=15, font=("Arial", 10))
entry_search_id.grid(row=0, column=1, padx=5)

btn_search = tk.Button(frame_search, text="Search", command=search_staff, bg="#FF9800", fg="white", font=("Arial", 9, "bold"))
btn_search.grid(row=0, column=2, padx=5)

lbl_staff_info = tk.Label(tab_attendance, text="Search or select a staff member below", font=("Arial", 10, "italic"), fg="gray")
lbl_staff_info.pack(pady=5)

tk.Label(tab_attendance, text="Or Select from List:", font=("Arial", 10)).pack()
dropdown_staff = ttk.Combobox(tab_attendance, state="readonly", width=45, font=("Arial", 10))
dropdown_staff.pack(pady=5)
dropdown_staff.bind("<<ComboboxSelected>>", lambda e: update_button_states())

frame_btns = tk.Frame(tab_attendance)
frame_btns.pack(pady=15)

btn_in = tk.Button(frame_btns, text="Clock IN", command=clock_in, bg="#2196F3", fg="white", font=("Arial", 10, "bold"), width=12, height=2, state=tk.DISABLED)
btn_in.grid(row=0, column=0, padx=15)

btn_out = tk.Button(frame_btns, text="Clock OUT", command=clock_out, bg="#f44336", fg="white", font=("Arial", 10, "bold"), width=12, height=2, state=tk.DISABLED)
btn_out.grid(row=0, column=1, padx=15)

lbl_status = tk.Label(tab_attendance, text="Status: Waiting for action...", font=("Arial", 10))
lbl_status.pack()

refresh_attendance_dropdown()

root.mainloop()