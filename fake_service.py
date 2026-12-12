# OGK - Service GIẢ dùng để test Tray (Bước 4a)
# Người viết: Nguyễn Ngọc Phương Vy
# Làm đúng đặc tả giao tiếp Tray UI và Service v0.2 (IPC_CONTRACT.md). Service thật do bạn Vinh làm.
#
# Cài thư viện:  pip install -r requirements-test.txt   (fastapi, uvicorn - chỉ để test, Tray không cần)
# Chạy:          python fake_service.py          (hạn mức 610 giây)
#                python fake_service.py 70       (hạn mức 70 giây, test nhanh)
# Thử bằng trình duyệt: http://127.0.0.1:47811/docs

import math
import secrets
import socket
import sys
import time
import uuid
from pathlib import Path
from typing import Literal, Optional

import uvicorn
from fastapi import Depends, FastAPI, Header, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

# ============ 1. Cấu hình (đặc tả mục 1) ============
DIA_CHI = "127.0.0.1"   # CHỈ trong máy. Không dùng "0.0.0.0" (máy khác trong LAN sẽ gọi vào được)
CONG = 47811
FILE_TOKEN = Path(r"C:\ProgramData\OGK\Tray\ipc_token.txt")
HAN_MUC_GIAY = int(sys.argv[1]) if len(sys.argv) > 1 else 610


# Mỗi lần khởi động tạo một token ngẫu nhiên mới (32 ký tự, khó đoán).
# Token chỉ được GHI RA FILE sau khi chắc cổng còn trống (xem mục 6): nếu ghi trước mà cổng
# đang bị một Service khác giữ, file sẽ chứa token mới còn cổng vẫn là Service cũ -> Tray bị 401.
TOKEN = secrets.token_hex(16)


def ghi_token():
    FILE_TOKEN.parent.mkdir(parents=True, exist_ok=True)
    FILE_TOKEN.write_text(TOKEN, encoding="utf-8")
    print(f"[Service giả] Đã ghi token vào {FILE_TOKEN}")


def cong_con_trong():
    """Thử chiếm cổng một chút rồi nhả ra. Chiếm được tức là chưa có Service nào chạy."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind((DIA_CHI, CONG))
            return True
        except OSError:
            return False


# ============ 2. Trạng thái giả lập ============
# Đếm giờ bằng time.monotonic() giống Service thật của Vinh:
# đồng hồ này chỉ chạy tới, không bị ảnh hưởng khi ai đó chỉnh giờ hệ thống.
dem = {
    "con_lai": float(HAN_MUC_GIAY),  # số giây còn lại
    "an_han": None,                  # số giây ân hạn còn lại; None = chưa vào ân hạn
    "da_khoa": False,
    "lan_cuoi": time.monotonic(),
}
thong_bao_cho_gui = []   # notices chờ gửi cho Tray ở heartbeat kế tiếp
yeu_cau_da_nhan = []     # các yêu cầu của trẻ (sau này Service thật gửi lên server)
so_lan_chan_hom_nay = 2  # Bước 6: đếm số lần chặn (bắt đầu bằng 2 cho có dữ liệu mẫu)
da_ghep_doi = True       # A6b: máy đã ghép đôi chưa (đổi bằng /test/chua-ghep)
gia_lap_ghep_duoc = False  # A6b: False = trả 501 như Service thật trước mắt; True = giả lập server đã có ghép đôi
MA_GHEP_THU = "7K3M9QXR"   # A6b: mã hợp lệ duy nhất khi giả lập ghép được
co_nhat_ky_luat = True   # Bước 6: True = trả nhật ký mẫu, False = trả danh sách rỗng (đổi bằng /test/doi-nhat-ky)


def cap_nhat_dong_ho():
    """Trừ đúng khoảng thời gian thật đã trôi qua kể từ lần cập nhật trước."""
    bay_gio = time.monotonic()
    troi_qua = bay_gio - dem["lan_cuoi"]
    dem["lan_cuoi"] = bay_gio

    if dem["con_lai"] > 0:
        truoc = dem["con_lai"]
        dem["con_lai"] = max(0.0, truoc - troi_qua)
        for moc in (600, 300, 60):              # cảnh báo 10, 5, 1 phút (F1)
            if dem["con_lai"] <= moc < truoc:   # vừa vượt qua mốc này
                thong_bao_cho_gui.append({"type": "quota_warning",
                                          "remaining_sec": math.ceil(dem["con_lai"])})
        if dem["con_lai"] > 0:
            return
        dem["an_han"] = 60.0                    # bắt đầu 60 giây ân hạn
        troi_qua -= truoc                       # phần thời gian còn dư sau mốc 0 -> trừ tiếp vào ân hạn

    if dem["an_han"] is not None:
        dem["an_han"] -= troi_qua
        if dem["an_han"] <= 0:
            dem["an_han"] = None
            dem["da_khoa"] = True
            thong_bao_cho_gui.append({"type": "locked", "reason": "daily_quota_exhausted"})


# ============ 3. Lỗi cùng dạng với server (đặc tả mục 6) ============
class LoiOGK(Exception):
    def __init__(self, ma_http, code, message):
        self.ma_http, self.code, self.message = ma_http, code, message


def tra_loi(ma_http, code, message):
    return JSONResponse(status_code=ma_http, content={"error": {"code": code, "message": message}})


# LƯU Ý CHO SERVICE THẬT: trang /docs ở đây KHÔNG cần token, chỉ giữ ở Service giả để test.
# Nếu Service thật dùng FastAPI, hãy tắt nó: FastAPI(docs_url=None, redoc_url=None)
app = FastAPI(title="OGK Service GIẢ (test Tray)")


@app.exception_handler(LoiOGK)
async def xu_ly_loi_ogk(request: Request, loi: LoiOGK):
    return tra_loi(loi.ma_http, loi.code, loi.message)


@app.exception_handler(RequestValidationError)      # dữ liệu gửi lên sai kiểu -> 400
async def xu_ly_du_lieu_sai(request: Request, loi: RequestValidationError):
    return tra_loi(400, "VALIDATION_FAILED", "Dữ liệu gửi lên không hợp lệ")


@app.exception_handler(StarletteHTTPException)      # sai đường dẫn -> 404
async def xu_ly_http(request: Request, loi: StarletteHTTPException):
    return tra_loi(loi.status_code, "NOT_FOUND" if loi.status_code == 404 else "ERROR", str(loi.detail))


def kiem_tra_token(x_ogk_token: Optional[str] = Header(default=None)):
    """Chạy trước mọi đường dẫn /v1/tray/... Thiếu hoặc sai token -> 401."""
    # compare_digest: so sánh mất cùng một khoảng thời gian dù sai ở ký tự nào,
    # để kẻ gian không đoán dần token bằng cách đo thời gian phản hồi.
    if x_ogk_token is None or not secrets.compare_digest(x_ogk_token, TOKEN):
        raise LoiOGK(401, "UNAUTHORIZED", "Token không hợp lệ")


# ============ 4. Các đường dẫn theo đặc tả (IPC_CONTRACT.md) ============
class DuLieuHeartbeat(BaseModel):
    windows_user: str


@app.post("/v1/tray/heartbeat", dependencies=[Depends(kiem_tra_token)])
def heartbeat(du_lieu: DuLieuHeartbeat):
    """Mục 2: Tray gọi 5 giây một lần. Trả trạng thái mới nhất + các thông báo đang chờ."""
    cap_nhat_dong_ho()
    # (Service thật sẽ gọi runner.mark_tray_alive() ở đây)

    if dem["da_khoa"]:
        should_lock, lock_reason, an_han = True, "daily_quota_exhausted", None
    elif dem["an_han"] is not None:
        should_lock, lock_reason, an_han = False, "grace_period_60s", max(0, math.ceil(dem["an_han"]))
    else:
        should_lock, lock_reason, an_han = False, None, None

    notices = list(thong_bao_cho_gui)
    thong_bao_cho_gui.clear()   # mỗi thông báo chỉ gửi một lần (mục 3)

    return {
        "enrolled": da_ghep_doi,
        "applies_to_this_user": True,
        "remaining_sec": math.ceil(dem["con_lai"]),
        "should_lock": should_lock,
        "lock_reason": lock_reason,
        "grace_remaining_sec": an_han,
        "notices": notices,
    }


class YeuCau(BaseModel):
    # Đặc tả v0.6 mục 4: đúng 4 trường. Gửi thêm trường lạ là lỗi 400.
    model_config = ConfigDict(extra="forbid")
    type: Literal["more_time", "wrong_block"]
    subject: Optional[str] = None
    minutes: Optional[Literal[15, 30, 60]] = None
    note: Optional[str] = Field(default=None, max_length=200)


@app.post("/v1/tray/requests", status_code=202, dependencies=[Depends(kiem_tra_token)])
def nhan_yeu_cau(yc: YeuCau):
    """Mục 4: trẻ xin thêm giờ hoặc báo chặn nhầm (ứng dụng hoặc trang web). Trả 202 = đã nhận, xử lý sau."""
    if yc.type == "more_time" and (yc.minutes is None or yc.subject is not None):
        raise LoiOGK(400, "VALIDATION_FAILED", "more_time cần minutes, không có subject")
    if yc.type == "wrong_block":
        s = yc.subject or ""
        la_app = s.endswith(".exe") and len(s) > 4
        la_web = "." in s and " " not in s and not s.endswith(".exe")
        if yc.minutes is not None or not (la_app or la_web):
            raise LoiOGK(400, "VALIDATION_FAILED", "wrong_block cần subject là tên miền hoặc tên .exe, không có minutes")
    # Server giữ tối đa 3 yêu cầu đang chờ cho mỗi loại
    dang_cho = [x for x in yeu_cau_da_nhan if x["type"] == yc.type and "decision" not in x]
    if len(dang_cho) >= 3:
        raise LoiOGK(409, "TOO_MANY_PENDING", "Đã có 3 yêu cầu loại này đang chờ")

    request_id = str(uuid.uuid4())
    yeu_cau_da_nhan.append({"request_id": request_id, **yc.model_dump()})
    print(f"[Service giả] Nhận yêu cầu {yc.type}: {yc.model_dump()}")
    return {"request_id": request_id, "status": "queued"}


class DuLieuGhep(BaseModel):
    code: str
    windows_user: str


@app.post("/v1/tray/enroll", dependencies=[Depends(kiem_tra_token)])
def ghep_doi(du_lieu: DuLieuGhep):
    """Mục 5. Mặc định trả 501 (server chưa có route ghép đôi), giống Service thật trước mắt.
    Bật giả lập bằng /test/chua-ghep?ghep_duoc=true để thử đủ các trường hợp 200 / 409 / 422."""
    global da_ghep_doi
    if not gia_lap_ghep_duoc:
        raise LoiOGK(501, "NOT_IMPLEMENTED", "Server chưa có chức năng ghép đôi")
    if da_ghep_doi:
        raise LoiOGK(409, "ALREADY_ENROLLED", "Máy đã được ghép đôi")
    if du_lieu.code != MA_GHEP_THU:
        raise LoiOGK(422, "INVALID_ENROLLMENT_CODE", "Mã sai hoặc đã hết hạn")
    da_ghep_doi = True
    print(f"[Service giả] Ghép đôi thành công, windows_user={du_lieu.windows_user}")
    return {"enrolled": True}


@app.post("/v1/tray/transparency", dependencies=[Depends(kiem_tra_token)])
def minh_bach():
    """Đặc tả v0.2 mục 9.1 - Bước 6: dữ liệu cho màn hình minh bạch của trẻ (F3, NT5)."""
    cap_nhat_dong_ho()
    # Giả sử trước khi Service giả chạy, trẻ đã dùng 45 phút; cộng thêm phần dùng từ lúc chạy tới giờ.
    da_dung = 45 * 60 + HAN_MUC_GIAY - math.ceil(dem["con_lai"])
    return {
        "date": time.strftime("%Y-%m-%d"),
        "used_sec": da_dung,
        # Thời gian từng ứng dụng chia theo tỉ lệ của tổng đã dùng, để cộng lại không vượt tổng
        "top_apps": [
            {"name": "Minecraft", "used_sec": da_dung * 5 // 10},
            {"name": "Microsoft Word", "used_sec": da_dung * 3 // 10},
            {"name": "Google Chrome", "used_sec": da_dung * 2 // 10},
        ],
        # Trang web: SỐ LẦN VÀO (DNS chỉ biết máy hỏi tên miền bao nhiêu lần, không biết ở lại bao lâu)
        "top_domains": [
            {"domain": "youtube.com", "count": 42},
            {"domain": "wikipedia.org", "count": 17},
            {"domain": "olm.vn", "count": 9},
        ],
        "blocked_count": so_lan_chan_hom_nay,
        "rule_changes": [
            {"at": "2026-12-10T20:15:00+07:00", "set_by": "parent",
             "what": "Hạn mức ngày thường", "old": "120 phút", "new": "90 phút"},
            {"at": "2026-12-09T19:02:00+07:00", "set_by": "parent",
             "what": "Chặn nhóm trò chơi", "old": "Tắt", "new": "Bật"},
        ] if co_nhat_ky_luat else [],
    }


# ============ 5. Đường dẫn CHỈ CÓ Ở SERVICE GIẢ (để test, không có trong đặc tả) ============
# KHÔNG CHÉP SANG SERVICE THẬT: các đường dẫn /test/... không kiểm tra token,
# ai trên máy cũng gọi được để tạo thông báo giả.
@app.get("/test/chan-ung-dung")
def test_chan_ung_dung():
    global so_lan_chan_hom_nay
    so_lan_chan_hom_nay += 1
    thong_bao_cho_gui.append({"type": "blocked_app", "subject": "game.exe",
                              "reason": "Ứng dụng nằm trong danh sách chặn theo mã tệp", "set_by": "parent"})
    return {"ok": True, "ghi_chu": "Tray sẽ hiện popup ở heartbeat kế tiếp (tối đa 5 giây)"}


@app.get("/test/chan-trang-web")
def test_chan_trang_web():
    global so_lan_chan_hom_nay
    so_lan_chan_hom_nay += 1
    thong_bao_cho_gui.append({"type": "blocked_domain", "subject": "example-game.com",
                              "reason": "Chặn nhóm trò chơi theo cấu hình của phụ huynh", "set_by": "parent"})
    return {"ok": True, "ghi_chu": "Tray sẽ hiện popup ở heartbeat kế tiếp (tối đa 5 giây)"}


@app.get("/test/tra-loi")
def test_tra_loi(dong_y: bool = True, het_han: bool = False):
    """Giả lập phụ huynh trả lời yêu cầu MỚI NHẤT đang chờ (Bước 5).
    Đồng ý:     /test/tra-loi             Từ chối:  /test/tra-loi?dong_y=false
    Hết hạn:    /test/tra-loi?het_han=true"""
    dang_cho = [yc for yc in yeu_cau_da_nhan if "decision" not in yc]
    if not dang_cho:
        return {"ok": False, "ghi_chu": "Không có yêu cầu nào đang chờ"}
    yc = dang_cho[-1]
    if het_han:
        yc["decision"] = "expired"
        thong_bao_cho_gui.append({"type": "request_answered", "request_id": yc["request_id"],
                                  "decision": "expired", "reason": None, "set_by": "parent"})
        return {"ok": True, "da_tra_loi": yc}
    yc["decision"] = "approved" if dong_y else "denied"
    thong_bao_cho_gui.append({
        "type": "request_answered", "request_id": yc["request_id"], "decision": yc["decision"],
        "reason": "Bố mẹ đồng ý, con nhớ nghỉ mắt nhé" if dong_y else "Hôm nay con dùng đủ rồi, mai nhé",
        "set_by": "parent"})

    if dong_y and yc["type"] == "more_time":     # đồng ý xin thêm giờ -> cộng đúng số phút trẻ xin
        cap_nhat_dong_ho()
        dem["con_lai"] += yc["minutes"] * 60
        dem["an_han"] = None                    # đang ân hạn hoặc đã khóa thì mở lại
        dem["da_khoa"] = False
        thong_bao_cho_gui.append({"type": "time_added",
                                  "remaining_sec": math.ceil(dem["con_lai"]), "set_by": "parent"})
    return {"ok": True, "da_tra_loi": yc}


@app.get("/test/chua-ghep")
def test_chua_ghep(ghep_duoc: bool = False):
    """Đưa máy về trạng thái CHƯA ghép đôi (A6b).
    /test/chua-ghep                  -> nhập mã sẽ nhận 501 (giống Service thật hiện tại)
    /test/chua-ghep?ghep_duoc=true   -> giả lập server đã có ghép đôi; mã đúng là 7K3M-9QXR"""
    global da_ghep_doi, gia_lap_ghep_duoc
    da_ghep_doi = False
    gia_lap_ghep_duoc = ghep_duoc
    return {"enrolled": False, "gia_lap_ghep_duoc": ghep_duoc, "ma_dung": MA_GHEP_THU if ghep_duoc else None}


@app.get("/test/doi-nhat-ky")
def test_doi_nhat_ky():
    """Bật/tắt nhật ký thay đổi luật mẫu, để thử trường hợp danh sách rỗng."""
    global co_nhat_ky_luat
    co_nhat_ky_luat = not co_nhat_ky_luat
    return {"co_nhat_ky_luat": co_nhat_ky_luat}


@app.get("/test/yeu-cau")
def test_xem_yeu_cau():
    return {"yeu_cau_da_nhan": yeu_cau_da_nhan}


# ============ 6. Chạy ============
if __name__ == "__main__":
    if not cong_con_trong():
        print(f"[Service giả] Cổng {CONG} đang bận: có một Service khác đang chạy. "
              "Tắt nó trước (netstat -ano | findstr 47811 rồi taskkill /PID <số> /F). Không ghi token.")
        sys.exit(1)
    ghi_token()
    print(f"[Service giả] Hạn mức: {HAN_MUC_GIAY} giây. Lắng nghe tại http://{DIA_CHI}:{CONG}")
    uvicorn.run(app, host=DIA_CHI, port=CONG)
