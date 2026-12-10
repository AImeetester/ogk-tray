# OGK Tray UI - Bước 1: icon khay + thông báo khởi động (NT1)
# Người viết: Nguyễn Ngọc Phương Vy
# Cài thư viện:  pip install pystray pillow
# Chạy:          python tray_app.py

import pystray
from PIL import Image, ImageDraw, ImageFont

def tao_hinh_icon(mau="green"):
    """Vẽ chữ OG to, kín bề ngang khung 64x64 làm icon."""
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    ve = ImageDraw.Draw(img)
    font = ImageFont.truetype("arialbd.ttf", 42)
    ve.text((32, 32), "OG", font=font, fill=mau, anchor="mm")
    return img

def khi_khoi_dong(icon):
    """pystray gọi hàm này một lần khi icon bắt đầu chạy."""
    icon.visible = True  # bắt buộc phải tự bật khi dùng setup=
    icon.notify(
        "OpenGuard Kids đang chạy để giúp con dùng máy tính hợp lý.",
        "Xin chào!",
    )

def xem_gioi_thieu(icon, item):
    icon.notify(
        "Bố mẹ đã cài OpenGuard Kids. Con có thể xem thời gian còn lại ở đây.",
        "Giới thiệu",
    )

def thoat(icon, item):
    # CHỈ ĐỂ TEST. Bản chính thức sẽ bỏ nút này,
    # vì Tray tắt thì Service sẽ tự dừng 
    icon.stop()

menu = pystray.Menu(
    pystray.MenuItem("Giới thiệu", xem_gioi_thieu, default=True),
    pystray.MenuItem("Thoát (chỉ để test)", thoat),
)

icon = pystray.Icon("ogk_tray", tao_hinh_icon(), "OpenGuard Kids", menu)

if __name__ == "__main__":
    icon.run(setup=khi_khoi_dong)