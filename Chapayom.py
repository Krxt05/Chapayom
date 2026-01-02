import streamlit as st
import pandas as pd
from datetime import datetime
import pytz
import qrcode
from PIL import Image
import os
import gspread
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials

# ==========================================
# 1. SETUP & CONFIGURATION
# ==========================================
st.set_page_config(
    page_title="Chapayom POS",
    layout="wide",
    page_icon="🧋",
    initial_sidebar_state="collapsed"
)

# Constants
SHEET_NAME = "Chapayom Sales"
CREDENTIALS_FILE = "credentials.json"
TOKEN_FILE = "token.json"
SCOPES = ['https://www.googleapis.com/auth/spreadsheets', 'https://www.googleapis.com/auth/drive']
PROMPTPAY_ID = "0820409263"

# Menu Database
MENU_CATEGORIES = {
    "🍃 ชา (Tea)": {
        "ชาพะยอมต้นตำรับ": 25, "ชาเขียวนม": 25, "ชาดำเย็น": 25,
        "ชามะนาว": 25, "ชาไทย": 25, "ชาไต้หวัน": 25, "ชาแอปเปิ้ล": 25
    },
    "☕ กาแฟ (Coffee)": {
        "กาแฟเย็น": 25, "โอเลี้ยง": 25, "ยกล้อ": 25, "มอคค่า": 30,
        "คาปูชิโน่": 30, "ลาเต้": 30, "เอสเพรสโซ่": 30, "โกโก้": 25
    },
    "🥤 โซดา/นม": {
        "นมเย็นชมพู": 25, "นมสด": 25, "นมสดคาราเมล": 30,
        "แดงโซดา": 25, "เขียวโซดา": 25, "บลูฮาวาย": 25,
        "ลิ้นจี่โซดา": 30, "กีวี่โซดา": 30
    },
    "✨ ท็อปปิ้ง": {
        "เพิ่มไข่มุก": 5, "เพิ่มวิปครีม": 10, "เพิ่มหวาน": 0, "ลดหวาน": 0
    }
}


# ==========================================
# 2. SYSTEM FUNCTIONS
# ==========================================
def connect_google_sheet():
    creds = None
    if os.path.exists(TOKEN_FILE):
        creds = Credentials.from_authorized_user_file(TOKEN_FILE, SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not os.path.exists(CREDENTIALS_FILE):
                st.error("⚠️ ไม่พบไฟล์ credentials.json")
                return None
            flow = InstalledAppFlow.from_client_secrets_file(CREDENTIALS_FILE, SCOPES)
            creds = flow.run_local_server(port=0)
        with open(TOKEN_FILE, 'w') as token:
            token.write(creds.to_json())
    try:
        client = gspread.authorize(creds)
        return client.open(SHEET_NAME).sheet1
    except Exception as e:
        st.error(f"Connection Error: {e}")
        return None


def generate_promptpay_qr(amount):
    target = PROMPTPAY_ID.replace('-', '').replace(' ', '')
    if len(target) == 10: target = '0066' + target[1:]
    payload = ["000201", "010212", "2937", "0016A000000677010111", f"0113{target}", "5802TH", "5303764"]
    amount_str = f"{amount:.2f}"
    payload.append(f"54{len(amount_str):02}{amount_str}")
    data_to_crc = "".join(payload) + "6304"
    crc = 0xFFFF
    for i in range(len(data_to_crc)):
        x = ((crc >> 8) ^ ord(data_to_crc[i])) & 0xFF
        x ^= x >> 4
        crc = ((crc << 8) ^ (x << 12) ^ (x << 5) ^ x) & 0xFFFF
    return data_to_crc + f"{crc:04X}"


def add_to_cart(name, price):
    for item in st.session_state.cart:
        if item['name'] == name:
            item['quantity'] += 1
            st.session_state.total += price
            return
    st.session_state.cart.append({"name": name, "price": price, "quantity": 1})
    st.session_state.total += price


def update_qty(index, change):
    item = st.session_state.cart[index]
    if change == -1 and item['quantity'] == 1:
        st.session_state.total -= item['price']
        st.session_state.cart.pop(index)
    else:
        item['quantity'] += change
        st.session_state.total += (item['price'] * change)


def finish_order(method):
    tz = pytz.timezone('Asia/Bangkok')
    timestamp = datetime.now(tz).strftime("%Y-%m-%d %H:%M:%S")
    items_str = ", ".join([f"{i['name']}x{i['quantity']}" for i in st.session_state.cart])

    sheet = connect_google_sheet()
    if sheet:
        try:
            sheet.append_row([timestamp, items_str, st.session_state.total, method])
            st.toast(f"✅ บันทึกยอด {st.session_state.total} บาท เรียบร้อย!", icon="🎉")
            st.session_state.cart = []
            st.session_state.total = 0
            st.session_state.payment_mode = None
            st.rerun()
        except Exception as e:
            st.error(f"Error: {e}")


# ==========================================
# 3. STATE & STYLING
# ==========================================
if 'cart' not in st.session_state: st.session_state.cart = []
if 'total' not in st.session_state: st.session_state.total = 0
# Payment Mode: None, 'cash', 'qr'
if 'payment_mode' not in st.session_state: st.session_state.payment_mode = None

st.markdown("""
<style>
    /* 1. เมนูฝั่งซ้าย (ปุ่มใหญ่) */
    div.stButton > button {
        width: 100%;
        height: 70px;
        border-radius: 12px;
        font-size: 16px;
        font-weight: 600;
        border: 1px solid #e0e0e0;
        background-color: white;
        box-shadow: 0 2px 4px rgba(0,0,0,0.02);
        transition: all 0.2s ease;
    }
    div.stButton > button:hover {
        border-color: #008000;
        color: #008000;
        background-color: #f0fff4;
        transform: translateY(-2px);
    }

    /* 2. ปุ่มเพิ่ม/ลด ในบิล (มีกรอบ ชัดเจน) */
    div[data-testid="stVerticalBlockBorderWrapper"] button[kind="secondary"] {
        width: 40px !important;
        height: 40px !important;
        border-radius: 8px !important;
        padding: 0 !important;
        font-size: 18px !important;
        font-weight: bold !important;
        background-color: white;
        border: 1px solid #ccc;
    }
    div[data-testid="stVerticalBlockBorderWrapper"] button[kind="secondary"]:hover {
        border-color: #008000;
        background-color: #f9f9f9;
    }

    /* 3. ปุ่มเลือกจ่ายเงิน (ด้านล่างขวา) */
    /* ปุ่มเงินสด (สีเขียว) */
    button[kind="primary"] {
        background-color: #008000 !important;
        border-color: #008000 !important;
        color: white !important;
        height: 80px !important; /* สูงเป็นพิเศษ */
        font-size: 22px !important;
    }
    /* ปุ่ม QR (สีฟ้า/น้ำเงิน) - เราจะใช้ type="secondary" แล้วแก้สีเอา */
    /* แต่ใน Streamlit แก้สียาก งั้นใช้ Default แล้วปรับ CSS เอา */

    /* 4. Total Bar */
    .total-section {
        background-color: #f8f9fa;
        color: #333;
        padding: 15px;
        border-radius: 10px;
        margin-top: 15px;
        border: 2px solid #e0e0e0;
    }

    #MainMenu {visibility: hidden;}
    footer {visibility: hidden;}
</style>
""", unsafe_allow_html=True)

# ==========================================
# 4. MAIN LAYOUT
# ==========================================
col_menu, col_bill = st.columns([6.5, 3.5], gap="medium")

# --- LEFT: MENU ---
with col_menu:
    st.title("🧋 Chapayom POS")
    st.write("")

    tabs = st.tabs(list(MENU_CATEGORIES.keys()))

    for i, (category, items) in enumerate(MENU_CATEGORIES.items()):
        with tabs[i]:
            cols = st.columns(3)
            for idx, (name, price) in enumerate(items.items()):
                if cols[idx % 3].button(f"{name}\n{price}.-", key=f"btn_{category}_{name}", use_container_width=True):
                    add_to_cart(name, price)
                    st.rerun()

# --- RIGHT: BILL PANEL ---
with col_bill:
    # ใช้ Container มีขอบ ให้ความรู้สึกเหมือนกระดาษบิล
    with st.container(border=True):

        # Header: แสดงหัวข้อ หรือ ปุ่มย้อนกลับ
        c_h1, c_h2 = st.columns([1, 4], vertical_alignment="center")
        if st.session_state.payment_mode:
            if c_h1.button("❌", key="close_pay"):
                st.session_state.payment_mode = None
                st.rerun()
            c_h2.markdown(f"### ชำระ: {st.session_state.payment_mode.upper()}")
        else:
            c_h1.markdown("### 🧾")
            c_h2.markdown("### รายการสินค้า")

        st.divider()

        # ==================================================
        #  ZONE A: แสดงรายการสินค้า (ปกติ)
        # ==================================================
        if st.session_state.payment_mode is None:
            with st.container(height=450):
                if not st.session_state.cart:
                    st.markdown("""
                        <div style='text-align:center; padding-top:100px; color:#ccc;'>
                            <h3>เลือกเมนูฝั่งซ้าย</h3>
                        </div>
                    """, unsafe_allow_html=True)
                else:
                    for idx, item in enumerate(st.session_state.cart):
                        c1, c2, c3 = st.columns([4, 2.2, 1.5], vertical_alignment="center")
                        with c1:
                            st.markdown(f"**{item['name']}**")
                            st.caption(f"@{item['price']}.-")
                        with c2:
                            b_dec, b_val, b_inc = st.columns([1, 1, 1], vertical_alignment="center")
                            with b_dec:
                                if st.button("➖", key=f"d_{idx}"):
                                    update_qty(idx, -1)
                                    st.rerun()
                            with b_val:
                                st.markdown(
                                    f"<div style='text-align:center; font-weight:bold; font-size:18px;'>{item['quantity']}</div>",
                                    unsafe_allow_html=True)
                            with b_inc:
                                if st.button("➕", key=f"i_{idx}"):
                                    update_qty(idx, 1)
                                    st.rerun()
                        with c3:
                            st.markdown(
                                f"<div style='text-align:right; font-weight:bold;'>{item['price'] * item['quantity']}.-</div>",
                                unsafe_allow_html=True)
                        st.markdown("<hr style='margin:5px 0; border-top:1px solid #f0f0f0;'>", unsafe_allow_html=True)

            # Footer: Total
            st.markdown(f"""
            <div class="total-section">
                <div style="display:flex; justify-content:space-between; align-items:center;">
                    <span style="font-size:18px;">ยอดรวมสุทธิ</span>
                    <span style="font-size:30px; font-weight:800; color:#008000;">฿ {st.session_state.total:,.2f}</span>
                </div>
            </div>
            """, unsafe_allow_html=True)

            st.write("")  # Spacer

            # ปุ่มเลือกวิธีชำระเงิน (แยก 2 ปุ่มชัดเจน)
            if st.session_state.total > 0:
                col_pay_cash, col_pay_qr = st.columns(2, gap="small")

                with col_pay_cash:
                    # ปุ่มเงินสด (สีเขียว - Primary)
                    if st.button("💵 เงินสด", type="primary", use_container_width=True):
                        st.session_state.payment_mode = 'cash'
                        st.rerun()

                with col_pay_qr:
                    # ปุ่ม QR (สีขาว - Secondary แต่เราจะแก้ CSS ให้ดูเด่น)
                    if st.button("📱 QR Code", use_container_width=True):
                        st.session_state.payment_mode = 'qr'
                        st.rerun()

                # ปุ่มล้าง
                if st.button("❌ ล้างรายการทั้งหมด", use_container_width=True):
                    st.session_state.cart = []
                    st.session_state.total = 0
                    st.rerun()

        # ==================================================
        #  ZONE B: หน้าจ่ายเงิน (CASH)
        # ==================================================
        elif st.session_state.payment_mode == 'cash':
            st.markdown(f"""
                <div style='text-align:center; padding: 40px 0;'>
                    <div style='font-size:20px; color:gray;'>ยอดที่ต้องรับ (เงินสด)</div>
                    <div style='font-size:60px; font-weight:800; color:#008000;'>฿ {st.session_state.total:,.2f}</div>
                </div>
            """, unsafe_allow_html=True)

            if st.button("✅ ยืนยันการรับเงิน", type="primary", use_container_width=True, key="confirm_cash_btn"):
                finish_order("Cash")

            st.write("")
            if st.button("⬅️ กลับ", use_container_width=True):
                st.session_state.payment_mode = None
                st.rerun()

        # ==================================================
        #  ZONE C: หน้าจ่ายเงิน (QR CODE)
        # ==================================================
        elif st.session_state.payment_mode == 'qr':
            st.info("สแกน QR PromptPay ด้านล่าง")

            # QR Code Image
            payload = generate_promptpay_qr(st.session_state.total)
            img = qrcode.make(payload)
            st.image(img.get_image(), use_container_width=True)

            st.markdown(f"<h3 style='text-align:center;'>฿ {st.session_state.total:,.2f}</h3>", unsafe_allow_html=True)

            if st.button("✅ ยืนยัน (ลูกค้าโอนแล้ว)", type="primary", use_container_width=True, key="confirm_qr_btn"):
                finish_order("QR Code")

            st.write("")
            if st.button("⬅️ กลับ", use_container_width=True):
                st.session_state.payment_mode = None
                st.rerun()