# OGK Tray UI - Bước 2: cửa sổ đồng hồ thời gian còn lại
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


def moi_giay():
    """Chạy mỗi giây trên luồng chính."""
    # GIẢ LẬP: tự trừ 1 giây. Sau này (Bước 4 - nối Service giả) thay bằng gọi heartbeat.
    if (trang_thai["remaining_sec"] or 0) > 0:  # "or 0": remaining_sec có thể là None
        trang_thai["remaining_sec"] -= 1
        if trang_thai["remaining_sec"] == 0:
            trang_thai["should_lock"] = True
            trang_thai["lock_reason"] = "daily_quota_exhausted"

    cap_nhat_giao_dien()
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


def bam_thoat(icon, item):
    # CHỈ ĐỂ TEST. Bản chính thức bỏ nút này.
    icon.stop()
    viec_cho_cua_so.put(root.destroy)


menu = pystray.Menu(
    pystray.MenuItem("Xem thời gian còn lại", bam_xem_gio, default=True),  # default = bấm chuột trái
    pystray.MenuItem("Giới thiệu", xem_gioi_thieu),
    pystray.MenuItem("Thoát (chỉ để test)", bam_thoat),
)
icon = pystray.Icon("ogk_tray", tao_hinh_icon("green"), "OpenGuard Kids", menu)


# ============ 5. Chạy ============
if __name__ == "__main__":
    threading.Thread(target=icon.run, kwargs={"setup": khi_khoi_dong}, daemon=True).start()
    root.after(100, kiem_tra_hang_doi)
    root.after(1000, moi_giay)
    root.mainloop()  # luồng chính đứng ở đây tới khi root.destroy()
