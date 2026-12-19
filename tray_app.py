# OGK Tray UI - giao diện dành cho trẻ của OpenGuard Kids (xem README.md và IPC_CONTRACT.md)
# Người viết: Nguyễn Ngọc Phương Vy
# Cài thư viện:  pip install -r requirements.txt
# Chạy:          python tray_app.py   (chạy fake_service.py trước, ở một Terminal khác)
#
# Cấu trúc 3 luồng:
#   - Luồng chính     : tkinter (cửa sổ) chạy root.mainloop()
#   - Luồng icon      : pystray (icon khay) chạy icon.run()
#   - Luồng heartbeat : 1 giây gọi Service một lần
#   Các luồng phụ KHÔNG đụng vào cửa sổ, chỉ bỏ việc vào hàng đợi (queue) cho luồng chính làm.

import ctypes
import getpass
import math
import queue
import re
import threading
import time
import tkinter as tk
from datetime import datetime
from pathlib import Path

import httpx
import pystray
from PIL import Image, ImageDraw, ImageFont

# Công tắc chế độ test: True khi đang làm, đổi thành False khi nộp.
# False sẽ ẩn các mục "Thử: ..." và nút "Thoát" trong menu.
CHE_DO_TEST = False

# Công tắc khóa máy thật. False khi làm và test: chỉ in ra Terminal, không khóa
# (nếu không, lúc test hết giờ máy sẽ bị khóa lại liên tục 5 giây một lần).
# Khi demo / nộp: CHE_DO_TEST = False và KHOA_MAY_THAT = True.
KHOA_MAY_THAT = True

# Kết nối tới Service (đặc tả mục 1)
DIA_CHI_SERVICE = "http://127.0.0.1:47811"
FILE_TOKEN = Path(r"C:\ProgramData\OGK\Tray\ipc_token.txt")
SO_PHUT_XIN_THEM = 15   # mỗi lần xin thêm giờ được 15 phút (server luôn cộng 15 phút khi bố mẹ đồng ý)
DO_TRE_CHO_PHEP = 5    # giây: số của Service lớn hơn số đang hiện tối đa bấy nhiêu thì coi là độ trễ, không nhảy ngược
CHU_KY_HEARTBEAT = 1   # giây (lệnh khẩn "Khóa ngay" của phụ huynh phải tới trẻ trong < 5 giây)

# ======== 1. Trạng thái ========
# Cùng dạng kết quả heartbeat (đặc tả mục 2). Được cập nhật mỗi lần heartbeat thành công.
trang_thai = {
    "enrolled": True,
    "applies_to_this_user": True,
    "remaining_sec": None,      # chưa biết cho tới lần heartbeat đầu tiên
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
    "parent_lock": "Bố mẹ vừa tạm khóa máy.",
    "device_revoked": "Bố mẹ đã gỡ máy này khỏi OpenGuard Kids.",
}
LY_DO_MAC_DINH = "Máy đang tạm khóa theo cài đặt của bố mẹ."

# NT6: khi máy bị khóa vẫn chỉ cho trẻ đường cầu cứu (Windows không có nút gọi khẩn cấp như điện thoại)
DONG_KHAN_CAP = ("Nếu con cần giúp đỡ khẩn cấp, hãy dùng điện thoại gọi:\n"
                 "111 - Tổng đài bảo vệ trẻ em      112 - Cứu nạn\n"
                 "113 - Công an      114 - Cứu hỏa      115 - Cấp cứu")

# Đổi set_by (ai đặt luật) ra chữ cho trẻ đọc (NT4: nói rõ ai đặt luật)
NGUOI_DAT_LUAT = {
    "parent": "Bố mẹ",
    "system_safety": "Quy tắc an toàn của hệ thống",
    "default": "Cài đặt mặc định",
}

mat_ket_noi = True   # True khi chưa gọi được Service (lúc mới chạy, hoặc Service tắt)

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
root.geometry("380x330")
root.resizable(False, False)

tk.Label(root, text="Thời gian còn lại hôm nay", font=("Segoe UI", 12)).pack(pady=(15, 0))
nhan_dong_ho = tk.Label(root, text="--:--", font=("Segoe UI", 36, "bold"))
nhan_dong_ho.pack()
nhan_trang_thai = tk.Label(root, text="", font=("Segoe UI", 10), wraplength=300)
nhan_trang_thai.pack(pady=5)

# Bước 5: hai nút gửi yêu cầu cho bố mẹ (NT3: trẻ có tiếng nói)
khung_nut_chinh = tk.Frame(root)
khung_nut_chinh.pack(pady=5)
nut_xin_gio = tk.Button(khung_nut_chinh, text="Xin thêm giờ", width=14,
                        command=lambda: mo_form_yeu_cau("more_time"))
nut_xin_gio.pack(side="left", padx=5)
nut_chan_nham = tk.Button(khung_nut_chinh, text="Con nghĩ bị chặn nhầm",
                          command=lambda: mo_form_yeu_cau("wrong_block"))
nut_chan_nham.pack(side="left", padx=5)

tk.Label(root, text="Yêu cầu của con:", font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=15, pady=(8, 0))
nhan_yeu_cau = tk.Label(root, text="(chưa có)", font=("Segoe UI", 9), justify="left", anchor="w")
nhan_yeu_cau.pack(anchor="w", padx=15)

# Bấm X: chỉ ẩn cửa sổ, chương trình vẫn chạy (icon vẫn ở khay)
root.protocol("WM_DELETE_WINDOW", root.withdraw)
root.withdraw()  # lúc khởi động chỉ hiện icon, chưa hiện cửa sổ

mau_hien_tai = None  # nhớ màu đang dùng để không vẽ lại icon mỗi giây


def cap_nhat_giao_dien():
    """Đọc trang_thai rồi cập nhật cửa sổ + icon."""
    global mau_hien_tai
    tt = trang_thai

    if mat_ket_noi:
        dong_ho, loi = "--:--", "Đang kết nối với OpenGuard Kids..."
    elif not tt["enrolled"]:
        dong_ho, loi = "--:--", "Máy chưa được ghép với bố mẹ. Bố mẹ chọn \"Nhập mã ghép\" ở biểu tượng khay."
    elif not tt["applies_to_this_user"]:
        dong_ho, loi = "--:--", "Không áp dụng cho tài khoản này."
    elif tt["lock_reason"]:
        dong_ho = dinh_dang_gio(tt["remaining_sec"] or 0)
        loi = LY_DO_KHOA.get(tt["lock_reason"], LY_DO_MAC_DINH)
    else:
        dong_ho, loi = dinh_dang_gio(tt["remaining_sec"] or 0), "Con đang được dùng máy."

    mau = "#B0B0B0" if mat_ket_noi else chon_mau(tt)
    nhan_dong_ho.config(text=dong_ho, fg=mau)
    nhan_trang_thai.config(text=loi)

    # Cập nhật icon ở khay
    if mau != mau_hien_tai:
        icon.icon = tao_hinh_icon(mau)
        mau_hien_tai = mau
    icon.title = "OpenGuard Kids - đang kết nối..." if mat_ket_noi else f"OpenGuard Kids - còn {dong_ho}"


def moi_giay():
    """Mỗi giây: tự đếm lùi để đồng hồ chạy mượt giữa hai lần heartbeat.
    Số chính xác vẫn do Service gửi về 1 giây một lần. Tray KHÔNG tự quyết định khóa."""
    tt = trang_thai
    if not mat_ket_noi and not tt["should_lock"]:   # đang khóa thì Service không trừ giờ, Tray cũng không
        if (tt["remaining_sec"] or 0) > 0:
            tt["remaining_sec"] -= 1
        elif (tt["grace_remaining_sec"] or 0) > 0:
            tt["grace_remaining_sec"] -= 1

    cap_nhat_giao_dien()
    cap_nhat_an_han()
    root.after(1000, moi_giay)  # hẹn 1 giây nữa chạy lại


dang_thoat = False   # True khi cửa sổ đã bị hủy để thoát -> không làm thêm việc nào nữa


def kiem_tra_hang_doi():
    """Mỗi 0.1 giây, lấy việc mà các luồng phụ gửi sang rồi làm."""
    while True:
        try:
            viec = viec_cho_cua_so.get_nowait()
        except queue.Empty:
            break
        viec()
        if dang_thoat:
            # Cửa sổ đã bị hủy: dừng hẳn. Nếu làm tiếp (ví dụ một heartbeat vừa về)
            # sẽ đụng vào nhãn đã bị hủy và báo lỗi "invalid command name".
            return
    root.after(100, kiem_tra_hang_doi)


def thoat_han():
    """Chạy ở LUỒNG CHÍNH: đánh dấu đang thoát rồi hủy cửa sổ."""
    global dang_thoat
    dang_thoat = True
    root.destroy()


def hien_cua_so():
    root.deiconify()   # hiện lại cửa sổ đã ẩn
    root.lift()        # đưa lên trên cùng
    root.focus_force()


# ============ 3a. Gọi Service qua HTTP (Bước 4) ============
# Một Client dùng chung: giữ kết nối TCP để dùng lại (HTTP keep-alive), không phải bắt tay lại mỗi 5 giây.
http = httpx.Client(base_url=DIA_CHI_SERVICE, timeout=2.0)


def doc_token():
    """Đọc token Service ghi ra file. Đọc lại mỗi lần gọi, vì Service khởi động lại sẽ tạo token mới."""
    try:
        return FILE_TOKEN.read_text(encoding="utf-8").strip()
    except OSError:
        return None


def so_giay_khong_thao_tac():
    """Số giây kể từ lần cuối trẻ bấm phím hoặc di chuột (GetLastInputInfo, chỉ đọc được trong phiên của trẻ).
    Service ở Session 0 không đọc được nên Tray gửi kèm heartbeat để không đếm giờ khi trẻ rời máy quá 5 phút (F1).
    Chỉ là một con số, không ghi lại phím nào được bấm (NT2)."""
    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]
    try:
        info = LASTINPUTINFO()
        info.cbSize = ctypes.sizeof(info)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
            return None
        bay_gio = ctypes.windll.kernel32.GetTickCount() & 0xFFFFFFFF
        return max(0, ((bay_gio - info.dwTime) & 0xFFFFFFFF) / 1000.0)
    except (AttributeError, OSError):
        return None   # không phải Windows (chạy thử): Service coi như đang dùng


def goi_heartbeat():
    """Chạy ở LUỒNG HEARTBEAT. Trả về trạng thái (dict), hoặc None nếu không gọi được."""
    token = doc_token()
    if not token:
        print("Chưa có file token - Service chưa chạy?")
        return None
    try:
        r = http.post("/v1/tray/heartbeat",
                      headers={"X-OGK-Token": token},
                      json={"windows_user": getpass.getuser(), "idle_sec": so_giay_khong_thao_tac()})
    except httpx.HTTPError as loi:
        print("Không gọi được Service:", loi)
        return None
    if r.status_code != 200:
        print("Service trả lỗi", r.status_code, r.text)
        return None
    return r.json()


def vong_heartbeat():
    """Chạy mãi ở LUỒNG HEARTBEAT: gọi Service, gửi kết quả sang luồng chính, chờ 5 giây."""
    while True:
        ket_qua = goi_heartbeat()
        # Khóa màn hình ngay ở luồng này, không chờ luồng giao diện: bộ hẹn giờ của tkinter dựa trên giờ
        # hệ thống nên đứng lại khi giờ máy bị chỉnh lùi, còn time.sleep ở đây thì không. Nhờ vậy hết giờ
        # là máy vẫn khóa, kể cả khi giao diện tạm đứng.
        if ket_qua and ket_qua.get("should_lock"):
            khoa_man_hinh()
        # kq=ket_qua: "chụp" giá trị ngay lúc này (giống ten=ten ở Bước 3)
        viec_cho_cua_so.put(lambda kq=ket_qua: nhan_heartbeat(kq))
        time.sleep(CHU_KY_HEARTBEAT)


def nhan_heartbeat(kq):
    """Chạy ở LUỒNG CHÍNH (lấy từ hàng đợi). Cập nhật trạng thái rồi vẽ lại giao diện."""
    global mat_ket_noi
    da_ghep_truoc = trang_thai["enrolled"]
    if kq is None:
        mat_ket_noi = True
    else:
        mat_ket_noi = False
        cu = trang_thai["remaining_sec"]
        cu_an_han = trang_thai["grace_remaining_sec"]
        for khoa in ("enrolled", "applies_to_this_user", "remaining_sec",
                     "should_lock", "lock_reason", "grace_remaining_sec"):
            trang_thai[khoa] = kq.get(khoa)
        # Service tính lại 2 giây một lần, Tray tự đếm lùi từng giây: số mới lớn hơn số đang hiện vài giây
        # chỉ là độ trễ đó, giữ số đang hiện để đồng hồ không nhảy ngược. Lớn hơn nhiều (được cộng giờ) thì nhận.
        # Áp dụng cho cả đồng hồ còn lại và đồng hồ 60 giây ân hạn.
        for khoa, so_cu in (("remaining_sec", cu), ("grace_remaining_sec", cu_an_han)):
            moi = trang_thai[khoa]
            if so_cu is not None and moi is not None and so_cu < moi <= so_cu + DO_TRE_CHO_PHEP:
                trang_thai[khoa] = so_cu
        trang_thai["notices"].extend(kq.get("notices") or [])
    if trang_thai["enrolled"] != da_ghep_truoc:
        icon.update_menu()   # hiện / ẩn mục "Nhập mã ghép" theo trạng thái mới

    cap_nhat_giao_dien()
    cap_nhat_an_han()
    xu_ly_thong_bao()
    khoa_may_neu_can()


def khoa_may_neu_can():
    """Chạy ở LUỒNG CHÍNH sau mỗi heartbeat. Service bảo khóa (should_lock) thì Tray khóa màn hình.
    Service chạy ở Session 0 nên không tự khóa được màn hình của trẻ; Tray chạy trong phiên của trẻ nên làm được.
    Trẻ mở khóa mà Service vẫn bảo khóa -> heartbeat kế tiếp (tối đa 1 giây) khóa lại.
    Mất kết nối thì KHÔNG khóa: Tray không tự quyết định, chỉ làm theo Service."""
    # Từ v0.8 việc khóa làm ở luồng heartbeat (vong_heartbeat -> khoa_man_hinh), hàm này giữ lại để đọc code dễ.
    return


def khoa_man_hinh():
    """Gọi từ LUỒNG HEARTBEAT khi Service báo should_lock. LockWorkStation gọi được từ bất kỳ luồng nào."""
    if KHOA_MAY_THAT:
        # Màn hình khóa chuẩn của Windows: không che thêm gì, không chặn chức năng hệ thống (NT6)
        ctypes.windll.user32.LockWorkStation()
    else:
        print("[TEST] Lẽ ra máy sẽ khóa ở đây (KHOA_MAY_THAT = False)")


# ============ 3b. Popup (Bước 3) ============
vi_tri_popup_dang_dung = set()   # các "ô" vị trí đang có popup: 0, 1, 2...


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

    # Đặt ở góc phải dưới, phía trên thanh taskbar.
    # Nhiều popup cùng lúc thì mỗi cái lệch lên trên và sang trái 40px, để không đè đúng lên nhau.
    o = 0
    while o in vi_tri_popup_dang_dung:   # tìm ô trống đầu tiên
        o += 1
    vi_tri_popup_dang_dung.add(o)

    def khi_popup_dong(su_kien):
        if su_kien.widget is pop:        # <Destroy> chạy cho cả nút con, chỉ xử lý khi chính popup đóng
            vi_tri_popup_dang_dung.discard(o)
    pop.bind("<Destroy>", khi_popup_dong)

    pop.update_idletasks()
    x = pop.winfo_screenwidth() - pop.winfo_width() - 20 - o * 40
    y = pop.winfo_screenheight() - pop.winfo_height() - 80 - o * 40
    pop.geometry(f"+{x}+{y}")

    if tu_dong_dong_giay:
        pop.after(tu_dong_dong_giay * 1000, lambda: pop.winfo_exists() and pop.destroy())


def bao_chan_nham(ten):
    mo_form_yeu_cau("wrong_block", ten)


def xu_ly_thong_bao():
    """Lấy hết notices trong trang_thai ra và hiện cho trẻ (NT4: không chặn im lặng).
    Theo đặc tả mục 3, mỗi notice chỉ được gửi một lần, nên Tray xử lý xong là bỏ."""
    global chan_gan_nhat
    while trang_thai["notices"]:
        tb = trang_thai["notices"].pop(0)
        loai = tb.get("type")
        nguoi = NGUOI_DAT_LUAT.get(tb.get("set_by"), "Bố mẹ")

        if loai == "quota_warning":
            phut = max(1, math.ceil((tb.get("remaining_sec") or 0) / 60))  # làm tròn lên, không bao giờ "0 phút"
            hien_popup(f"Còn khoảng {phut} phút",
                       "Con chuẩn bị lưu bài và kết thúc việc đang làm nhé.",
                       mau="darkorange", tu_dong_dong_giay=15)

        elif loai == "blocked_app":
            ten = tb.get("subject") or "ứng dụng"
            chan_gan_nhat = ten
            hien_popup("Ứng dụng này đang bị chặn",
                       f"Ứng dụng: {ten}\nLý do: {tb.get('reason')}\nNgười đặt luật: {nguoi}",
                       mau="red", nut_phu=("Con nghĩ trang web/ứng dụng này bị chặn nhầm", lambda ten=ten: bao_chan_nham(ten)))

        elif loai == "blocked_domain":
            ten = tb.get("subject") or "trang web"
            chan_gan_nhat = ten
            hien_popup("Trang web này đang bị chặn",
                       f"Trang: {ten}\nLý do: {tb.get('reason')}\nNgười đặt luật: {nguoi}\n\n"
                       "Đây không phải lỗi mạng.",
                       mau="red", nut_phu=("Con nghĩ trang web/ứng dụng này bị chặn nhầm", lambda ten=ten: bao_chan_nham(ten)))

        elif loai == "locked":
            hien_popup("Máy đã khóa",
                       LY_DO_KHOA.get(tb.get("reason"), LY_DO_MAC_DINH) + "\n\n" + DONG_KHAN_CAP,
                       mau="red")

        elif loai == "request_answered":            # Bước 5: bố mẹ trả lời yêu cầu (NT3)
            dong_y = tb.get("decision") == "approved"
            if tb.get("decision") == "expired":       # bố mẹ chưa kịp trả lời, yêu cầu hết hạn
                ket_qua = "Đã hết hạn, bố mẹ chưa kịp trả lời"
            else:
                ket_qua = "Bố mẹ đồng ý" if dong_y else "Bố mẹ chưa đồng ý"
            mo_ta = "Yêu cầu của con"
            for yc in yeu_cau_cua_con:               # tìm đúng yêu cầu theo request_id
                if yc["request_id"] == tb.get("request_id"):
                    yc["trang_thai"] = ket_qua
                    mo_ta = yc["mo_ta"]
            ve_lai_danh_sach_yeu_cau()
            noi_dung = f"{mo_ta}: {ket_qua}."
            if tb.get("reason"):
                noi_dung += f"\nLời nhắn: {tb['reason']}"
            hien_popup("Bố mẹ đã trả lời", noi_dung, mau="green" if dong_y else "darkorange")

        elif loai == "time_added":                  # Bước 5: được cộng thêm giờ
            phut = max(1, math.ceil((tb.get("remaining_sec") or 0) / 60))
            hien_popup("Con được thêm giờ", f"{nguoi} đã cộng thêm giờ. Con còn khoảng {phut} phút.",
                       mau="green", tu_dong_dong_giay=15)

        else:
            # Loại lạ: bỏ qua, không làm Tray lỗi
            print("Bỏ qua thông báo chưa hỗ trợ:", tb)


# ============ 3c. Yêu cầu của trẻ (Bước 5, NT3) ============
yeu_cau_cua_con = []   # mỗi phần tử: {"request_id", "mo_ta", "trang_thai"}
chan_gan_nhat = None   # tên ứng dụng / trang web vừa bị chặn, để điền sẵn khi báo chặn nhầm


def ve_lai_danh_sach_yeu_cau():
    """Hiện 5 yêu cầu gần nhất trong cửa sổ chính."""
    if not yeu_cau_cua_con:
        nhan_yeu_cau.config(text="(chưa có)")
        return
    dong = [f"• {yc['mo_ta']}: {yc['trang_thai']}" for yc in yeu_cau_cua_con[-5:]]
    nhan_yeu_cau.config(text="\n".join(dong))


def chuan_hoa_ten_bi_chan(chuoi):
    """Chuẩn hóa tên trẻ gõ vào form báo chặn nhầm. Không hợp lệ thì trả None.
    - Ứng dụng: 'C:\\Games\\Roblox.EXE' -> 'roblox.exe' (chỉ giữ tên file, chữ thường; NT2: không gửi đường dẫn)
    - Trang web: 'https://WWW.Wikipedia.org/wiki/abc' -> 'www.wikipedia.org'"""
    ten = chuoi.strip().strip('"').lower()
    if ten.endswith(".exe"):
        ten = re.split(r"[\\/]", ten)[-1]          # bỏ đường dẫn thư mục nếu có
        if len(ten) <= 4 or len(ten) > 255:       # ".exe" trơn hoặc quá dài
            return None
        return ten
    ten = re.sub(r"^[a-z]+://", "", ten)
    ten = re.split(r"[/?#:]", ten)[0].rstrip(".")
    if "." not in ten or " " in ten or len(ten) > 253:
        return None
    return ten


def mo_form_yeu_cau(loai, ten_bi_chan=None):
    """Mở cửa sổ để trẻ gửi yêu cầu. loai = "more_time" hoặc "wrong_block".
    Xin thêm giờ: mỗi lần 15 phút, khớp server (lệnh GRANT_EXTRA_TIME luôn cộng 15 phút). Đề NT3 chỉ yêu cầu
    nút "Xin thêm giờ", không yêu cầu chọn số phút. Không có ô lời nhắn: server không có chỗ lưu, bố mẹ sẽ không đọc được.
    báo chặn nhầm cho cả ứng dụng (.exe) và trang web (phần ứng dụng chờ server thêm)."""
    form = tk.Toplevel(root)
    form.title("Gửi yêu cầu cho bố mẹ")
    form.attributes("-topmost", True)
    form.resizable(False, False)

    o_ten = None     # chỉ dùng với wrong_block
    so_phut = None   # chỉ dùng với more_time

    if loai == "more_time":
        so_phut = SO_PHUT_XIN_THEM
        tk.Label(form, text=f"Con xin bố mẹ thêm {so_phut} phút nhé?",
                 font=("Segoe UI", 11, "bold")).pack(padx=20, pady=(15, 5))
        tk.Label(form, text="Cần thêm nữa thì con xin tiếp sau.", fg="gray").pack(padx=20)
    else:
        tk.Label(form, text="Trang web hoặc ứng dụng nào bị chặn nhầm?",
                 font=("Segoe UI", 11, "bold")).pack(padx=20, pady=(15, 5))
        o_ten = tk.Entry(form, width=40)
        o_ten.insert(0, ten_bi_chan or chan_gan_nhat or "")
        o_ten.pack(padx=20)
        tk.Label(form, text="Ví dụ: vi.wikipedia.org hoặc scratch.exe", fg="gray").pack(padx=20)


    nhan_loi = tk.Label(form, text="", fg="red")
    nhan_loi.pack()

    def bam_gui():
        if loai == "more_time":
            du_lieu = {"type": "more_time", "subject": None,
                       "minutes": so_phut, "note": None}
            mo_ta = f"Xin thêm {so_phut} phút"
        else:
            ten = chuan_hoa_ten_bi_chan(o_ten.get())
            if ten is None:
                nhan_loi.config(text="Con ghi tên trang web (vi.wikipedia.org)\n"
                                     "hoặc tên ứng dụng (scratch.exe) nhé.")
                return
            du_lieu = {"type": "wrong_block", "subject": ten, "minutes": None, "note": None}
            mo_ta = f"Báo chặn nhầm {ten}"
        form.destroy()
        tam_khoa_nut_yeu_cau()
        # Gọi mạng ở luồng riêng để cửa sổ không bị đứng
        threading.Thread(target=gui_yeu_cau, args=(du_lieu, mo_ta), daemon=True).start()

    khung_nut = tk.Frame(form)
    khung_nut.pack(pady=15)
    tk.Button(khung_nut, text="Gửi cho bố mẹ", width=14, command=bam_gui).pack(side="left", padx=5)
    tk.Button(khung_nut, text="Thôi", width=8, command=form.destroy).pack(side="left", padx=5)


def tam_khoa_nut_yeu_cau(so_giay=10):
    """Khóa 2 nút vài giây sau khi gửi, tránh trẻ bấm liên tục tạo nhiều yêu cầu trùng."""
    nut_xin_gio.config(state="disabled")
    nut_chan_nham.config(state="disabled")

    def mo_lai():
        nut_xin_gio.config(state="normal")
        nut_chan_nham.config(state="normal")
    root.after(so_giay * 1000, mo_lai)


def gui_yeu_cau(du_lieu, mo_ta):
    """Chạy ở LUỒNG PHỤ: POST /v1/tray/requests (đặc tả mục 4)."""
    ket_qua, ma_loi = None, None
    try:
        r = httpx.post(DIA_CHI_SERVICE + "/v1/tray/requests",
                       headers={"X-OGK-Token": doc_token() or ""},
                       json=du_lieu, timeout=2.0)
        if r.status_code == 202:                     # 202 = Service đã nhận, chờ bố mẹ xử lý
            ket_qua = r.json()
        else:
            print("Service từ chối yêu cầu:", r.status_code, r.text)
            try:
                ma_loi = r.json()["error"]["code"]
            except (ValueError, KeyError, TypeError):
                pass
    except (httpx.HTTPError, ValueError) as loi:
        print("Không gửi được yêu cầu:", loi)
    viec_cho_cua_so.put(lambda: nhan_ket_qua_gui(ket_qua, mo_ta, ma_loi))


def nhan_ket_qua_gui(ket_qua, mo_ta, ma_loi=None):
    """Chạy ở LUỒNG CHÍNH: báo cho trẻ biết đã gửi được hay chưa."""
    if ma_loi == "TOO_MANY_PENDING":                # server giữ tối đa 3 yêu cầu đang chờ mỗi loại
        hien_popup("Con đã gửi nhiều yêu cầu rồi",
                   "Con đang có 3 yêu cầu loại này chờ bố mẹ trả lời. Con đợi bố mẹ trả lời nhé.",
                   mau="darkorange", tu_dong_dong_giay=10)
        return
    if ket_qua is None:
        hien_popup("Chưa gửi được", "Con thử lại sau một chút nhé.", mau="red", tu_dong_dong_giay=10)
        return
    yeu_cau_cua_con.append({"request_id": ket_qua["request_id"], "mo_ta": mo_ta,
                            "trang_thai": "Đang chờ bố mẹ"})
    ve_lai_danh_sach_yeu_cau()
    hien_popup("Đã gửi cho bố mẹ", f"{mo_ta}.\nBố mẹ sẽ trả lời con sớm.",
               mau="green", tu_dong_dong_giay=10)


# ============ 3d. Màn hình minh bạch cho trẻ (Bước 6: F3, NT2, NT5) ============
# Lấy dữ liệu qua POST /v1/tray/transparency (đặc tả mục 9.1).
cua_so_minh_bach = {}   # tên màn hình -> cửa sổ đang mở (để không mở trùng 2 cái)


def dinh_dang_thoi_luong(so_giay):
    """5400 -> '1 giờ 30 phút'; 1500 -> '25 phút'; 30 -> 'dưới 1 phút'."""
    phut = (so_giay or 0) // 60
    if phut < 1:
        return "dưới 1 phút"
    gio, phut = divmod(phut, 60)
    if gio == 0:
        return f"{phut} phút"
    return f"{gio} giờ {phut} phút" if phut else f"{gio} giờ"


def dinh_dang_luc(chuoi_iso):
    """'2026-12-10T20:15:00+07:00' -> '20:15 ngày 10/12'. Lỗi thì trả nguyên chuỗi."""
    try:
        t = datetime.fromisoformat(chuoi_iso)
        if t.tzinfo is not None:
            t = t.astimezone()      # phòng khi nhận giờ UTC ('...Z'): đổi sang giờ của máy
        return f"{t:%H:%M} ngày {t:%d/%m}"
    except (TypeError, ValueError):
        return str(chuoi_iso) if chuoi_iso else "(không rõ lúc nào)"


def mo_lai_neu_dang_mo(ten):
    """Nếu màn hình này đang mở thì đưa lên trên và trả True (khỏi mở cái mới)."""
    cs = cua_so_minh_bach.get(ten)
    if cs is not None and cs.winfo_exists():
        cs.deiconify()
        cs.lift()
        return True
    return False


def tao_cua_so(ten, tieu_de):
    cs = tk.Toplevel(root)
    cs.title(tieu_de)
    cs.resizable(False, False)
    cua_so_minh_bach[ten] = cs
    tk.Label(cs, text=tieu_de, font=("Segoe UI", 14, "bold")).pack(padx=20, pady=(15, 5))
    return cs


def ve_thanh(cha, danh_sach, khoa_ten, khoa_so, cach_ghi, mau):
    """Vẽ biểu đồ thanh ngang: tên | thanh màu | con số. Thanh dài nhất = mục lớn nhất."""
    danh_sach = danh_sach[:10]                            # đề: top 10 - cắt ngay từ đầu
    if not danh_sach:
        tk.Label(cha, text="(chưa có)", fg="gray").pack(anchor="w", padx=25)
        return
    lon_nhat = max(m.get(khoa_so) or 0 for m in danh_sach) or 1
    cao_moi_dong = 24
    ve = tk.Canvas(cha, width=420, height=cao_moi_dong * len(danh_sach), highlightthickness=0)
    for i, m in enumerate(danh_sach):
        y = i * cao_moi_dong + 4
        ten = str(m.get(khoa_ten, ""))[:18]
        so = m.get(khoa_so) or 0
        dai = max(2, int(170 * so / lon_nhat))
        ve.create_text(5, y + 8, text=ten, anchor="w", font=("Segoe UI", 10))
        ve.create_rectangle(150, y, 150 + dai, y + 16, fill=mau, outline="")
        ve.create_text(150 + dai + 6, y + 8, text=cach_ghi(so), anchor="w", font=("Segoe UI", 9))
    ve.pack(padx=20, anchor="w")


def lay_du_lieu_minh_bach(ten_man_hinh):
    """Chạy ở LUỒNG PHỤ: gọi Service, rồi nhờ luồng chính mở màn hình."""
    du_lieu = None
    try:
        r = httpx.post(DIA_CHI_SERVICE + "/v1/tray/transparency",
                       headers={"X-OGK-Token": doc_token() or ""}, json={}, timeout=2.0)
        if r.status_code == 200:
            du_lieu = r.json()
        else:
            print("Service trả lỗi khi lấy dữ liệu minh bạch:", r.status_code, r.text)
    except (httpx.HTTPError, ValueError) as loi:
        print("Không lấy được dữ liệu minh bạch:", loi)

    if ten_man_hinh == "hom_nay":
        viec_cho_cua_so.put(lambda: hien_hom_nay(du_lieu))
    else:
        viec_cho_cua_so.put(lambda: hien_nhat_ky_luat(du_lieu))


def mo_man_hinh(ten_man_hinh):
    """Chạy ở LUỒNG CHÍNH: đang mở thì đưa lên, chưa mở thì đi lấy dữ liệu."""
    if not mo_lai_neu_dang_mo(ten_man_hinh):
        threading.Thread(target=lay_du_lieu_minh_bach, args=(ten_man_hinh,), daemon=True).start()


def hien_hom_nay(du_lieu):
    """Màn hình 1: Hôm nay em đã dùng gì (F3, NT5)."""
    if du_lieu is None:
        hien_popup("Chưa xem được", "Con thử lại sau một chút nhé.", mau="red", tu_dong_dong_giay=10)
        return
    cs = tao_cua_so("hom_nay", "Hôm nay con đã dùng gì")

    tk.Label(cs, text=f"Con đã dùng máy: {dinh_dang_thoi_luong(du_lieu.get('used_sec'))}",
             font=("Segoe UI", 12)).pack(pady=(0, 10))

    tk.Label(cs, text="Ứng dụng con dùng nhiều nhất", font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=20)
    ve_thanh(cs, du_lieu.get("top_apps") or [], "name", "used_sec", dinh_dang_thoi_luong, "#4A90D9")

    tk.Label(cs, text="Trang web con vào nhiều nhất", font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=20, pady=(10, 0))
    ve_thanh(cs, du_lieu.get("top_domains") or [], "domain", "count", lambda n: f"{n} lần", "#7BC67B")

    tk.Label(cs, text=f"Số lần bị chặn hôm nay: {du_lieu.get('blocked_count') or 0}",
             font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=20, pady=(10, 0))

    tk.Label(cs, text="Bố mẹ cũng xem đúng những số liệu này.\n"
                      "Số lần vào trang web là con số ước lượng.",
             font=("Segoe UI", 9), fg="gray", justify="left").pack(anchor="w", padx=20, pady=(10, 0))
    tk.Button(cs, text="Đóng", width=10, command=cs.destroy).pack(pady=15)


def hien_nhat_ky_luat(du_lieu):
    """Màn hình 2: Bố mẹ đã thay đổi gì (NT5: nhật ký thay đổi luật)."""
    if du_lieu is None:
        hien_popup("Chưa xem được", "Con thử lại sau một chút nhé.", mau="red", tu_dong_dong_giay=10)
        return
    cs = tao_cua_so("nhat_ky", "Bố mẹ đã thay đổi gì")
    thay_doi = du_lieu.get("rule_changes") or []
    if not thay_doi:
        tk.Label(cs, text="Bố mẹ chưa thay đổi luật nào.", font=("Segoe UI", 10)).pack(padx=20, pady=10)
    for td in thay_doi:
        nguoi = NGUOI_DAT_LUAT.get(td.get("set_by"), "Bố mẹ")
        # Phòng khi Service gửi null (đặc tả 9.2 quy định luôn là chuỗi)
        cu = td.get("old") or "Chưa có"
        moi = td.get("new") or "Dùng lại luật chung"
        dong = (f"{dinh_dang_luc(td.get('at'))}: {nguoi} đổi \"{td.get('what')}\"\n"
                f"      từ {cu}  →  {moi}")
        tk.Label(cs, text=dong, font=("Segoe UI", 10), justify="left").pack(anchor="w", padx=20, pady=4)
    tk.Button(cs, text="Đóng", width=10, command=cs.destroy).pack(pady=15)


def hien_thu_thap_gi():
    """Màn hình 3: Ứng dụng này thu thập gì (NT2). Chữ viết sẵn, không cần gọi Service."""
    if mo_lai_neu_dang_mo("thu_thap"):
        return
    cs = tao_cua_so("thu_thap", "OpenGuard Kids thu thập gì?")
    tk.Label(cs, text="Có ghi lại:", font=("Segoe UI", 11, "bold"), fg="green").pack(anchor="w", padx=20)
    tk.Label(cs, justify="left", font=("Segoe UI", 10), text=(
        "• Tên ứng dụng con mở và con dùng bao lâu\n"
        "• Tên trang web (chỉ tên chính, ví dụ youtube.com) và số lần vào\n"
        "• Thời điểm xảy ra mỗi việc\n"
        "• Số lần bị chặn và lý do\n"
        "• Các yêu cầu con gửi cho bố mẹ")).pack(anchor="w", padx=30)
    tk.Label(cs, text="KHÔNG bao giờ:", font=("Segoe UI", 11, "bold"), fg="red").pack(anchor="w", padx=20, pady=(10, 0))
    tk.Label(cs, justify="left", font=("Segoe UI", 10), text=(
        "• Ghi địa chỉ đầy đủ của trang web con xem\n"
        "• Ghi tiêu đề cửa sổ con đang mở\n"
        "• Ghi lại những phím con gõ\n"
        "• Chụp màn hình")).pack(anchor="w", padx=30)
    tk.Label(cs, justify="left", font=("Segoe UI", 10), text=(
        "Thông tin được giữ tối đa 90 ngày, sau đó tự xóa.\n"
        "Bố mẹ có thể xóa hết bất cứ lúc nào.\n"
        "Chỉ bố mẹ con và con xem được những thông tin này.")).pack(anchor="w", padx=20, pady=(10, 0))
    tk.Button(cs, text="Đóng", width=10, command=cs.destroy).pack(pady=15)


# ============ 3e. Nhập mã ghép đôi (A6b: đề mục 2.3, đặc tả mục 5) ============
# Phụ huynh tạo mã 8 ký tự trên Dashboard (hạn 10 phút) rồi nhập vào đây.
# Tray chỉ chuyển mã cho Service; Service mới gửi lên server và giữ token thiết bị.
KET_QUA_GHEP = {
    200: ("Đã ghép xong", "Máy đã được kết nối với tài khoản của bố mẹ.", "green"),
    409: ("Máy đã được ghép", "Máy này đã được ghép rồi. Muốn ghép lại, bố mẹ cần gỡ thiết bị cũ trên Dashboard trước.", "darkorange"),
    422: ("Mã không đúng", "Mã không đúng hoặc đã quá 10 phút. Bố mẹ tạo mã mới trên Dashboard rồi nhập lại nhé.", "red"),
    501: ("Chưa sẵn sàng", "Chức năng ghép đôi phía máy chủ chưa sẵn sàng. Bố mẹ thử lại sau nhé.", "darkorange"),
}


def chuan_hoa_ma(ma):
    """'7k3m-9qxr ' -> '7K3M9QXR' (đặc tả mục 5: bỏ dấu -, khoảng trắng, đổi sang chữ hoa)."""
    return ma.replace("-", "").replace(" ", "").strip().upper()


def mo_form_ghep_doi():
    """Chạy ở LUỒNG CHÍNH: form nhập mã. Đang mở thì đưa lên trên."""
    if mo_lai_neu_dang_mo("ghep_doi"):
        return
    form = tao_cua_so("ghep_doi", "Ghép máy với tài khoản bố mẹ")
    form.attributes("-topmost", True)
    tk.Label(form, justify="left", font=("Segoe UI", 10), text=(
        "Bố mẹ tạo mã ghép trên Dashboard (mã gồm 8 chữ hoặc số, dùng được 10 phút)\n"
        "rồi nhập vào ô dưới đây. Ví dụ: 7K3M-9QXR")).pack(padx=20)
    o_ma = tk.Entry(form, width=20, font=("Consolas", 16), justify="center")
    o_ma.pack(pady=10)
    o_ma.focus_set()
    nhan_loi = tk.Label(form, text="", fg="red")
    nhan_loi.pack()

    def bam_gui():
        ma = chuan_hoa_ma(o_ma.get())
        if len(ma) != 8 or not ma.isalnum():
            nhan_loi.config(text="Mã phải gồm đúng 8 chữ hoặc số.")
            return
        form.destroy()
        threading.Thread(target=gui_ma_ghep, args=(ma,), daemon=True).start()

    khung_nut = tk.Frame(form)
    khung_nut.pack(pady=15)
    tk.Button(khung_nut, text="Ghép máy", width=12, command=bam_gui).pack(side="left", padx=5)
    tk.Button(khung_nut, text="Thôi", width=8, command=form.destroy).pack(side="left", padx=5)


def gui_ma_ghep(ma):
    """Chạy ở LUỒNG PHỤ: POST /v1/tray/enroll (đặc tả mục 5)."""
    ma_http = None
    try:
        r = httpx.post(DIA_CHI_SERVICE + "/v1/tray/enroll",
                       headers={"X-OGK-Token": doc_token() or ""},
                       json={"code": ma, "windows_user": getpass.getuser()}, timeout=10.0)
        ma_http = r.status_code
        if ma_http not in KET_QUA_GHEP:
            print("Service trả lỗi khi ghép đôi:", r.status_code, r.text)
    except httpx.HTTPError as loi:
        print("Không gửi được mã ghép:", loi)
    viec_cho_cua_so.put(lambda: nhan_ket_qua_ghep(ma_http))


def nhan_ket_qua_ghep(ma_http):
    """Chạy ở LUỒNG CHÍNH: báo kết quả. Trạng thái enrolled mới sẽ tới ở heartbeat kế tiếp."""
    tieu_de, noi_dung, mau = KET_QUA_GHEP.get(
        ma_http, ("Chưa gửi được", "Không liên lạc được với OpenGuard Kids. Thử lại sau nhé.", "red"))
    hien_popup(tieu_de, noi_dung, mau=mau, tu_dong_dong_giay=15)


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


# --- Hai mục CHỈ ĐỂ TEST: nhờ Service giả tạo thông báo chặn (đường dẫn /test/... chỉ có ở Service giả) ---
def goi_duong_dan_test(duong_dan):
    try:
        httpx.get(DIA_CHI_SERVICE + duong_dan, timeout=2.0)
    except httpx.HTTPError as loi:
        print("Không gọi được Service giả:", loi)


def thu_chan_ung_dung(icon, item):
    goi_duong_dan_test("/test/chan-ung-dung")    # popup hiện ở heartbeat kế tiếp (tối đa 1 giây)


def thu_chan_trang_web(icon, item):
    goi_duong_dan_test("/test/chan-trang-web")


def bam_xin_gio(icon, item):
    viec_cho_cua_so.put(lambda: mo_form_yeu_cau("more_time"))


def bam_bao_chan_nham(icon, item):
    viec_cho_cua_so.put(lambda: mo_form_yeu_cau("wrong_block"))


def bam_hom_nay(icon, item):
    viec_cho_cua_so.put(lambda: mo_man_hinh("hom_nay"))


def bam_nhat_ky_luat(icon, item):
    viec_cho_cua_so.put(lambda: mo_man_hinh("nhat_ky"))


def bam_thu_thap_gi(icon, item):
    viec_cho_cua_so.put(hien_thu_thap_gi)


def thu_khoa_may(icon, item):
    # Khóa thật ĐÚNG 1 LẦN, để xem màn hình khóa chuẩn của Windows (kiểm tra NT6) mà không bị khóa lặp lại
    ctypes.windll.user32.LockWorkStation()


def bam_nhap_ma_ghep(icon, item):
    viec_cho_cua_so.put(mo_form_ghep_doi)


def bam_thoat(icon, item):
    # CHỈ ĐỂ TEST. Nút này ẩn khi CHE_DO_TEST = False.
    icon.stop()
    viec_cho_cua_so.put(thoat_han)


muc_menu = [
    pystray.MenuItem("Xem thời gian còn lại", bam_xem_gio, default=True),  # default = bấm chuột trái
    # Chỉ hiện khi máy chưa ghép đôi (đặc tả mục 2). Hàm visible được gọi lại khi icon.update_menu()
    pystray.MenuItem("Nhập mã ghép", bam_nhap_ma_ghep,
                     visible=lambda item: not trang_thai["enrolled"]),
    pystray.MenuItem("Xin thêm giờ", bam_xin_gio),
    pystray.MenuItem("Con nghĩ bị chặn nhầm", bam_bao_chan_nham),
    pystray.MenuItem("Hôm nay con đã dùng gì", bam_hom_nay),
    pystray.MenuItem("Bố mẹ đã thay đổi gì", bam_nhat_ky_luat),
    pystray.MenuItem("OpenGuard Kids thu thập gì?", bam_thu_thap_gi),
    pystray.MenuItem("Giới thiệu", xem_gioi_thieu),
]
if CHE_DO_TEST:   # nhóm mục chỉ để test: có đường kẻ ngăn cách, và biến mất hẳn khi nộp
    muc_menu += [
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Thử: chặn ứng dụng", thu_chan_ung_dung),
        pystray.MenuItem("Thử: chặn trang web", thu_chan_trang_web),
        pystray.MenuItem("Thử: khóa máy 1 lần", thu_khoa_may),
        pystray.MenuItem("Thoát (chỉ để test)", bam_thoat),
    ]
menu = pystray.Menu(*muc_menu)
icon = pystray.Icon("ogk_tray", tao_hinh_icon("green"), "OpenGuard Kids", menu)


# ============ 5. Chạy ============
if __name__ == "__main__":
    threading.Thread(target=icon.run, kwargs={"setup": khi_khoi_dong}, daemon=True).start()
    threading.Thread(target=vong_heartbeat, daemon=True).start()
    root.after(100, kiem_tra_hang_doi)
    root.after(1000, moi_giay)
    root.mainloop()  # luồng chính đứng ở đây tới khi root.destroy()