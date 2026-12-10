# OGK Tray UI - Bước 3: popup cảnh báo giờ, ân hạn 60 giây, giải thích khi bị chặn (F1, F2, NT4)
# Người viết: Nguyễn Ngọc Phương Vy
# Cài thư viện:  pip install pystray pillow
# Chạy:          python tray_app.py
#
# Cấu trúc 2 luồng:
#   - Luồng chính : tkinter (cửa sổ) chạy root.mainloop()
#   - Luồng phụ   : pystray (icon khay) chạy icon.run()
#   Hai luồng nói chuyện với nhau qua một hàng đợi (queue).

import queue
import threading
import tkinter as tk

import pystray
from PIL import Image, ImageDraw, ImageFont

# Công tắc chế độ test: True khi đang làm, đổi thành False khi nộp.
# False sẽ ẩn các mục "Thử: ..." và nút "Thoát" trong menu.
CHE_DO_TEST = True

# ======== 1. Dữ liệu giả lập ========
# Cùng dạng kết quả heartbeat.
# Bước 4: lấy từ fake_service.py, sau là Service thật.
trang_thai = {
    "enrolled": True,
    "applies_to_this_user": True,
    "remaining_sec": 610,       # 10 phút 10 giây. Đổi thành 70 để test nhanh màu đỏ
    "should_lock": False,
    "lock_reason": None,
    "grace_remaining_sec": None,
    "notices": [],
}

# Đổi mã lý do khóa ra câu cho trẻ đọc
LY_DO_KHOA = {
    "daily_quota_exhausted": "Con đã dùng hết thời gian của hôm nay.",
    "outside_allowed_schedule": "Bây giờ ngoài khung giờ bố mẹ cho phép.",
    "grace_period_60s": "Hết giờ rồi, con lưu bài ngay nhé.",
}
LY_DO_MAC_DINH = "Máy đang tạm khóa theo cài đặt của bố mẹ."

# Đổi set_by (ai đặt luật) ra chữ cho trẻ đọc (NT4: nói rõ ai đặt luật)
NGUOI_DAT_LUAT = {
    "parent": "Bố mẹ",
    "system_safety": "Quy tắc an toàn của hệ thống",
    "default": "Cài đặt mặc định",
}

viec_cho_cua_so = queue.Queue()


# ============ 2. Hàm tiện ích ============
def dinh_dang_gio(so_giay):
    """610 -> '10:10'; 3725 -> '1:02:05'."""
    gio, du = divmod(max(0, so_giay), 3600)
    phut, giay = divmod(du, 60)
    if gio > 0:
        return f"{gio}:{phut:02d}:{giay:02d}"
    return f"{phut:02d}:{giay:02d}"


def chon_mau(tt):
    """Chọn màu icon theo trạng thái."""
    if not tt["enrolled"] or not tt["applies_to_this_user"]:
        return "#B0B0B0"  # xám sáng, dễ thấy trên taskbar tối
    if tt["should_lock"] or tt["lock_reason"]:
        return "red"
    con_lai = tt["remaining_sec"] or 0
    if con_lai <= 60:
        return "red"
    if con_lai <= 600:
        return "orange"
    return "green"


def tao_hinh_icon(mau="green"):
    """Vẽ chữ OG to, kín bề ngang khung 64x64 làm icon."""
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    ve = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("arialbd.ttf", 42)
    except OSError:
        font = ImageFont.load_default(size=42)  # dự phòng khi máy thiếu font Arial
    ve.text((32, 32), "OG", font=font, fill=mau, anchor="mm")
    return img


# ============ 3. Cửa sổ (luồng chính) ============
root = tk.Tk()
root.title("OpenGuard Kids")
root.geometry("340x190")
root.resizable(False, False)

tk.Label(root, text="Thời gian còn lại hôm nay", font=("Segoe UI", 12)).pack(pady=(15, 0))
nhan_dong_ho = tk.Label(root, text="--:--", font=("Segoe UI", 36, "bold"))
nhan_dong_ho.pack()
nhan_trang_thai = tk.Label(root, text="", font=("Segoe UI", 10), wraplength=300)
nhan_trang_thai.pack(pady=5)

# Bấm X: chỉ ẩn cửa sổ, chương trình vẫn chạy (icon vẫn ở khay)
root.protocol("WM_DELETE_WINDOW", root.withdraw)
root.withdraw()  # lúc khởi động chỉ hiện icon, chưa hiện cửa sổ

mau_hien_tai = None  # nhớ màu đang dùng để không vẽ lại icon mỗi giây


def cap_nhat_giao_dien():
    """Đọc trang_thai rồi cập nhật cửa sổ + icon."""
    global mau_hien_tai
    tt = trang_thai

    if not tt["enrolled"]:
        dong_ho, loi = "--:--", "Máy chưa được ghép với bố mẹ."
    elif not tt["applies_to_this_user"]:
        dong_ho, loi = "--:--", "Không áp dụng cho tài khoản này."
    elif tt["lock_reason"]:
        dong_ho = dinh_dang_gio(tt["remaining_sec"] or 0)
        loi = LY_DO_KHOA.get(tt["lock_reason"], LY_DO_MAC_DINH)
    else:
        dong_ho, loi = dinh_dang_gio(tt["remaining_sec"]), "Con đang được dùng máy."

    mau = chon_mau(tt)
    nhan_dong_ho.config(text=dong_ho, fg=mau)
    nhan_trang_thai.config(text=loi)

    # Cập nhật icon ở khay
    if mau != mau_hien_tai:
        icon.icon = tao_hinh_icon(mau)
        mau_hien_tai = mau
    icon.title = f"OpenGuard Kids - còn {dong_ho}"


def gia_lap_service():
    """Bắt chước những gì Service sẽ gửi qua heartbeat: trừ giờ, cảnh báo 10/5/1, ân hạn, khóa."""
    tt = trang_thai
    if (tt["remaining_sec"] or 0) > 0:  # "or 0": remaining_sec có thể là None
        tt["remaining_sec"] -= 1
        if tt["remaining_sec"] in (600, 300, 60):
            tt["notices"].append({"type": "quota_warning", "remaining_sec": tt["remaining_sec"]})
        if tt["remaining_sec"] == 0:
            tt["lock_reason"] = "grace_period_60s"   # bắt đầu 60 giây ân hạn
            tt["grace_remaining_sec"] = 60
    elif tt["lock_reason"] == "grace_period_60s":
        tt["grace_remaining_sec"] -= 1
        if tt["grace_remaining_sec"] <= 0:
            tt["lock_reason"] = "daily_quota_exhausted"
            tt["grace_remaining_sec"] = None
            tt["should_lock"] = True
            tt["notices"].append({"type": "locked", "reason": "daily_quota_exhausted"})


def moi_giay():
    """Chạy mỗi giây trên luồng chính."""
    # GIẢ LẬP: bắt chước Service. Sau này (Bước 4 - nối Service giả) thay cả khối này bằng gọi heartbeat.
    gia_lap_service()

    cap_nhat_giao_dien()
    cap_nhat_an_han()
    xu_ly_thong_bao()
    root.after(1000, moi_giay)  # hẹn 1 giây nữa chạy lại


def kiem_tra_hang_doi():
    """Mỗi 0.1 giây, lấy việc mà luồng icon gửi sang rồi làm."""
    while True:
        try:
            viec = viec_cho_cua_so.get_nowait()
        except queue.Empty:
            break
        viec()
    root.after(100, kiem_tra_hang_doi)


def hien_cua_so():
    root.deiconify()   # hiện lại cửa sổ đã ẩn
    root.lift()        # đưa lên trên cùng
    root.focus_force()


# ============ 3b. Popup (Bước 3) ============
def hien_popup(tieu_de, noi_dung, mau="black", nut_phu=None, tu_dong_dong_giay=None):
    """Hiện một cửa sổ nhỏ luôn nằm trên cùng, ở góc phải dưới màn hình.
    nut_phu: (chữ trên nút, hàm khi bấm) - nút thêm bên cạnh nút "Con đã hiểu".
    tu_dong_dong_giay: tự đóng sau bao nhiêu giây (None = không tự đóng)."""
    pop = tk.Toplevel(root)
    pop.title("OpenGuard Kids")
    pop.attributes("-topmost", True)   # luôn nằm trên các cửa sổ khác
    pop.resizable(False, False)

    tk.Label(pop, text=tieu_de, font=("Segoe UI", 13, "bold"), fg=mau).pack(padx=20, pady=(15, 5))
    tk.Label(pop, text=noi_dung, font=("Segoe UI", 10), wraplength=320, justify="left").pack(padx=20)

    khung_nut = tk.Frame(pop)
    khung_nut.pack(pady=15)
    tk.Button(khung_nut, text="Con đã hiểu", width=12, command=pop.destroy).pack(side="left", padx=5)
    if nut_phu:
        chu, ham = nut_phu

        def bam_nut_phu():
            pop.destroy()
            ham()
        tk.Button(khung_nut, text=chu, command=bam_nut_phu).pack(side="left", padx=5)

    # Đặt ở góc phải dưới, phía trên thanh taskbar
    pop.update_idletasks()
    x = pop.winfo_screenwidth() - pop.winfo_width() - 20
    y = pop.winfo_screenheight() - pop.winfo_height() - 80
    pop.geometry(f"+{x}+{y}")

    if tu_dong_dong_giay:
        pop.after(tu_dong_dong_giay * 1000, lambda: pop.winfo_exists() and pop.destroy())


def bao_chan_nham(ten):
    # Bước 5 sẽ gửi yêu cầu thật sang Service (POST /v1/tray/requests)
    hien_popup("Chưa làm xong", f"Chức năng báo \"{ten}\" bị chặn nhầm sẽ có ở Bước 5.")


def xu_ly_thong_bao():
    """Lấy hết notices trong trang_thai ra và hiện cho trẻ (NT4: không chặn im lặng).
    Theo đặc tả v0.1 mục 3, mỗi notice chỉ được gửi một lần, nên Tray xử lý xong là bỏ."""
    while trang_thai["notices"]:
        tb = trang_thai["notices"].pop(0)
        loai = tb.get("type")
        nguoi = NGUOI_DAT_LUAT.get(tb.get("set_by"), "Bố mẹ")

        if loai == "quota_warning":
            phut = round((tb.get("remaining_sec") or 0) / 60)
            hien_popup(f"Còn khoảng {phut} phút",
                       "Con chuẩn bị lưu bài và kết thúc việc đang làm nhé.",
                       mau="darkorange", tu_dong_dong_giay=15)

        elif loai == "blocked_app":
            ten = tb.get("subject") or "ứng dụng"
            hien_popup("Ứng dụng này đang bị chặn",
                       f"Ứng dụng: {ten}\nLý do: {tb.get('reason')}\nNgười đặt luật: {nguoi}",
                       mau="red", nut_phu=("Con nghĩ bị chặn nhầm", lambda ten=ten: bao_chan_nham(ten)))

        elif loai == "blocked_domain":
            ten = tb.get("subject") or "trang web"
            hien_popup("Trang web này đang bị chặn",
                       f"Trang: {ten}\nLý do: {tb.get('reason')}\nNgười đặt luật: {nguoi}\n\n"
                       "Đây không phải lỗi mạng.",
                       mau="red", nut_phu=("Con nghĩ bị chặn nhầm", lambda ten=ten: bao_chan_nham(ten)))

        elif loai == "locked":
            hien_popup("Máy đã khóa", LY_DO_KHOA.get(tb.get("reason"), LY_DO_MAC_DINH), mau="red")

        else:
            # Loại lạ (ví dụ request_answered, time_added - làm ở bước sau): bỏ qua, không làm Tray lỗi
            print("Bỏ qua thông báo chưa hỗ trợ:", tb)


cua_so_an_han = None   # cửa sổ đếm ngược 60 giây ân hạn
nhan_an_han = None


def cap_nhat_an_han():
    """Hiện / cập nhật / đóng cửa sổ đếm ngược ân hạn (F1)."""
    global cua_so_an_han, nhan_an_han
    dang_an_han = trang_thai["lock_reason"] == "grace_period_60s"

    if dang_an_han:
        # Dựa vào lock_reason, KHÔNG dựa vào should_lock (trong lúc ân hạn should_lock = False)
        con = max(0, trang_thai["grace_remaining_sec"] or 0)
        if cua_so_an_han is None:
            cua_so_an_han = tk.Toplevel(root)
            cua_so_an_han.title("OpenGuard Kids")
            cua_so_an_han.attributes("-topmost", True)
            cua_so_an_han.resizable(False, False)
            cua_so_an_han.protocol("WM_DELETE_WINDOW", lambda: None)  # không cho tắt
            tk.Label(cua_so_an_han, text="Hết giờ rồi! Con lưu bài ngay nhé.",
                     font=("Segoe UI", 13, "bold"), fg="red").pack(padx=20, pady=(15, 5))
            nhan_an_han = tk.Label(cua_so_an_han, font=("Segoe UI", 28, "bold"), fg="red")
            nhan_an_han.pack(pady=(0, 15))
        nhan_an_han.config(text=f"Máy khóa sau {con} giây")
    elif cua_so_an_han is not None:
        cua_so_an_han.destroy()
        cua_so_an_han = None



# ============ 4. Icon khay (luồng phụ) ============
# Các hàm dưới đây do pystray gọi, tức là chạy ở LUỒNG PHỤ.
# Không được đụng trực tiếp vào cửa sổ tkinter ở đây -> bỏ việc vào hàng đợi.
def khi_khoi_dong(icon):
    icon.visible = True
    icon.notify("OpenGuard Kids đang chạy để giúp con dùng máy tính hợp lý.", "Xin chào!")


def xem_gioi_thieu(icon, item):
    icon.notify("Bố mẹ đã cài OpenGuard Kids. Con có thể xem thời gian còn lại ở đây.", "Giới thiệu")


def bam_xem_gio(icon, item):
    viec_cho_cua_so.put(hien_cua_so)


# --- Hai mục CHỈ ĐỂ TEST: giả lập Service vừa chặn một ứng dụng / trang web ---
def thu_chan_ung_dung(icon, item):
    viec_cho_cua_so.put(lambda: trang_thai["notices"].append({
        "type": "blocked_app", "subject": "game.exe",
        "reason": "Ứng dụng nằm trong danh sách chặn theo mã tệp", "set_by": "parent"}))


def thu_chan_trang_web(icon, item):
    viec_cho_cua_so.put(lambda: trang_thai["notices"].append({
        "type": "blocked_domain", "subject": "example-game.com",
        "reason": "Chặn nhóm trò chơi theo cấu hình của phụ huynh", "set_by": "parent"}))


def bam_thoat(icon, item):
    # CHỈ ĐỂ TEST. Bản chính thức bỏ nút này.
    icon.stop()
    viec_cho_cua_so.put(root.destroy)


menu = pystray.Menu(
    pystray.MenuItem("Xem thời gian còn lại", bam_xem_gio, default=True),  # default = bấm chuột trái
    pystray.MenuItem("Giới thiệu", xem_gioi_thieu),
    pystray.MenuItem("Thử: chặn ứng dụng", thu_chan_ung_dung, visible=CHE_DO_TEST),
    pystray.MenuItem("Thử: chặn trang web", thu_chan_trang_web, visible=CHE_DO_TEST),
    pystray.MenuItem("Thoát (chỉ để test)", bam_thoat, visible=CHE_DO_TEST),
)
icon = pystray.Icon("ogk_tray", tao_hinh_icon("green"), "OpenGuard Kids", menu)


# ============ 5. Chạy ============
if __name__ == "__main__":
    threading.Thread(target=icon.run, kwargs={"setup": khi_khoi_dong}, daemon=True).start()
    root.after(100, kiem_tra_hang_doi)
    root.after(1000, moi_giay)
    root.mainloop()  # luồng chính đứng ở đây tới khi root.destroy()