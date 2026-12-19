# ogk-tray — Tray UI của OpenGuard Kids (OGK-Agent)

Tray UI là phần giao diện **dành cho trẻ**, chạy trên máy Windows của trẻ. Nó hiện biểu tượng ở khay hệ thống, cho trẻ biết thời gian còn lại, giải thích lý do khi bị chặn, cho trẻ gửi yêu cầu tới bố mẹ và xem những gì phần mềm ghi lại.

Tray **không tự quyết định gì**: mọi trạng thái (còn bao nhiêu giờ, có khóa máy không, có thông báo gì) đều lấy từ **Agent Service** qua HTTP trên `127.0.0.1`. Hợp đồng giữa hai bên nằm trong **[`IPC_CONTRACT.md`](IPC_CONTRACT.md)**. Đây là tài liệu gốc, đọc file này trước.

| Thành phần | Người làm | Repo |
|---|---|---|
| Tray UI (repo này) | Nguyễn Ngọc Phương Vy | `ogk-tray` |
| Agent Service | Vinh | `ogk-agent-service` |
| Server + API | Sang | `ogk-server` |

## Sơ đồ

```
            MÁY CỦA TRẺ (Windows)
┌─────────────────────────────────────────────┐
│  Tray UI (tài khoản của trẻ)                │
│     │  HTTP POST, header X-OGK-Token        │
│     ▼                                       │
│  Agent Service (SYSTEM, Session 0)          │ ──HTTPS──▶ Server (Sang)
│     127.0.0.1:47811                         │
└─────────────────────────────────────────────┘
```

Tray **không bao giờ gọi server**. Chỉ Service giữ token thiết bị và nói chuyện với server.

## Các file

| File | Nội dung |
|---|---|
| `tray_app.py` | Toàn bộ Tray UI |
| `fake_service.py` | **Service giả** chạy đúng `IPC_CONTRACT.md`, dùng để test Tray khi chưa có Service thật. Có thêm các đường dẫn `/test/...` chỉ để test |
| `IPC_CONTRACT.md` | Đặc tả giao tiếp Tray ↔ Service (hiện là v0.6) |
| `requirements.txt` | Thư viện Tray cần: `pystray`, `pillow`, `httpx` |
| `requirements-test.txt` | Thư viện chỉ để chạy Service giả: `fastapi`, `uvicorn` |
| `requirements-build.txt` | Thư viện chỉ để đóng gói `.exe`: `pyinstaller` |

## Cài đặt (Windows 10/11, Python 3.11+)

```
cd C:\OGK\ogk-tray
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
pip install -r requirements-test.txt
```

Nếu PowerShell chặn lệnh `activate`, chạy một lần: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.

## Chạy thử với Service giả

Mở 2 Terminal, cả hai đều phải có `(.venv)`:

```
# Terminal 1: Service giả (hạn mức mặc định 610 giây; thêm số để đổi, ví dụ 70)
python fake_service.py
python fake_service.py 70

# Terminal 2: Tray
python tray_app.py
```

Thứ tự chạy không quan trọng: Tray chưa thấy Service thì hiện "Đang kết nối…" và tự kết nối khi Service lên.

Trang thử API tự sinh của Service giả: `http://127.0.0.1:47811/docs`

### Đường dẫn test của Service giả (mở bằng trình duyệt)

| Địa chỉ | Tác dụng |
|---|---|
| `/test/chan-ung-dung` | Tạo thông báo chặn ứng dụng `game.exe` |
| `/test/chan-trang-web` | Tạo thông báo chặn trang `example-game.com` |
| `/test/tra-loi` | Giả lập bố mẹ **đồng ý** yêu cầu mới nhất (xin thêm giờ thì được cộng đúng số phút đã xin) |
| `/test/tra-loi?dong_y=false` | Giả lập bố mẹ **từ chối** |
| `/test/tra-loi?het_han=true` | Giả lập yêu cầu **hết hạn** (bố mẹ chưa kịp trả lời) |
| `/test/yeu-cau` | Xem các yêu cầu Service đã nhận |
| `/test/chua-ghep` | Đưa máy về trạng thái chưa ghép đôi; nhập mã nhận 501 (giống Service thật hiện tại) |
| `/test/chua-ghep?ghep_duoc=true` | Giả lập server đã có ghép đôi; mã đúng là `7K3M-9QXR` |
| `/test/doi-nhat-ky` | Bật/tắt nhật ký thay đổi luật mẫu (để thử danh sách rỗng) |

Các đường dẫn `/test/...` **không kiểm tra token**. Không được chép sang Service thật.

## Hai công tắc ở đầu `tray_app.py`

| Công tắc | Khi làm và test | Khi demo và nộp |
|---|---|---|
| `CHE_DO_TEST` | `True`: menu có thêm các mục "Thử: …" và "Thoát" | `False`: ẩn hết, trẻ không tự thoát Tray được |
| `KHOA_MAY_THAT` | `False`: chỉ in `[TEST] Lẽ ra máy sẽ khóa ở đây` | `True`: gọi `LockWorkStation()` khóa máy thật |

Để `KHOA_MAY_THAT = True` khi test hết giờ thì máy sẽ bị khóa lại liên tục 5 giây một lần. Muốn xem màn hình khóa một lần, dùng mục menu "Thử: khóa máy 1 lần".

## Ráp với Service thật (dành cho Vinh)

Tray **không cần sửa code**. Service thật chỉ cần làm đúng `IPC_CONTRACT.md`:

1. Mở HTTP server tại đúng `127.0.0.1:47811` (không dùng `0.0.0.0`).
2. Mỗi lần khởi động, tạo token ngẫu nhiên và ghi vào `C:\ProgramData\OGK\Tray\ipc_token.txt`. Tài khoản thường phải **đọc** được file này. **Chỉ ghi file sau khi chắc mở được cổng**: cổng đang bị Service cũ giữ mà vẫn ghi token mới thì Tray sẽ bị 401 (`fake_service.py` có hàm `cong_con_trong` làm mẫu).
3. Kiểm tra header `X-OGK-Token` ở mọi đường dẫn `/v1/tray/...`.
4. Trả đúng tên trường và mã lỗi như đặc tả. Lỗi có dạng `{"error": {"code": "...", "message": "..."}}`.

Danh sách 9 việc phía Service nằm ở **mục 7** của đặc tả. Cách nhanh nhất để kiểm tra: tắt `fake_service.py`, chạy Service thật, rồi chạy `tray_app.py`. Đọc `fake_service.py` để xem một cách làm mẫu.

## Đáp ứng đề bài ở đâu trong code

| Yêu cầu | Chỗ trong `tray_app.py` |
|---|---|
| NT1 — icon luôn hiện, thông báo khi khởi động | `khi_khoi_dong`, mục 4 |
| NT2 — cho trẻ biết phần mềm thu thập gì, giữ 90 ngày | `hien_thu_thap_gi` (mục 3d) |
| NT3 — "Xin thêm giờ" (15 phút mỗi lần, kèm lời nhắn), "Con nghĩ trang web/ứng dụng này bị chặn nhầm" (popup chặn ứng dụng và chặn trang web), có phản hồi | mục 3c; `request_answered` trong `xu_ly_thong_bao` |
| NT4 — giải thích lý do chặn và ai đặt luật | `xu_ly_thong_bao` (`blocked_app`, `blocked_domain`), bảng `NGUOI_DAT_LUAT` |
| NT5 — trẻ xem số liệu và nhật ký thay đổi luật | `hien_hom_nay`, `hien_nhat_ky_luat` (mục 3d) |
| NT6 — khóa máy không chặn đường cầu cứu | `khoa_may_neu_can` dùng màn hình khóa chuẩn; `DONG_KHAN_CAP` |
| F1 — cảnh báo 10/5/1 phút, ân hạn 60 giây | `quota_warning` trong `xu_ly_thong_bao`; `cap_nhat_an_han` |
| F3 — màn hình "Hôm nay em đã dùng gì" | `hien_hom_nay` |
| Mục 2.3 — ghép đôi bằng mã 8 ký tự | mục 3e (`mo_form_ghep_doi`, `gui_ma_ghep`) |
| Chống lạm dụng — không có chế độ ẩn | không có nút thoát khi `CHE_DO_TEST = False`; Tray tắt thì Service tạm dừng (đặc tả mục 8.1) |

## Cấu trúc bên trong `tray_app.py`

Tray chạy **3 luồng**:

| Luồng | Làm gì |
|---|---|
| Chính | Cửa sổ tkinter, `root.mainloop()` |
| Icon | Biểu tượng khay pystray, `icon.run()` |
| Heartbeat | Gọi `POST /v1/tray/heartbeat` 5 giây một lần (`vong_heartbeat`) |

**Quy tắc quan trọng nhất:** chỉ luồng chính được đụng vào cửa sổ tkinter. Luồng icon và luồng heartbeat **bỏ việc vào hàng đợi** `viec_cho_cua_so`; luồng chính lấy ra làm trong `kiem_tra_hang_doi` mỗi 0,1 giây. Mọi lệnh gọi mạng đều chạy ở luồng phụ để cửa sổ không bị đứng.

Các mục trong file:

| Mục | Nội dung |
|---|---|
| Đầu file | Công tắc, địa chỉ Service, file token |
| 1 | `trang_thai` (cùng dạng kết quả heartbeat), bảng đổi mã sang chữ cho trẻ |
| 2 | Hàm tiện ích: định dạng giờ, chọn màu, vẽ icon |
| 3 | Cửa sổ đồng hồ, `moi_giay`, hàng đợi, thoát |
| 3a | Gọi Service: `goi_heartbeat`, `nhan_heartbeat`, `khoa_may_neu_can` |
| 3b | Popup và xử lý `notices` |
| 3c | Yêu cầu của trẻ (NT3) |
| 3d | 3 màn hình minh bạch |
| 3e | Nhập mã ghép đôi |
| 4 | Menu khay |
| 5 | Khởi động các luồng |

## Lưu ý cho người sửa code

- **Đọc `IPC_CONTRACT.md` trước.** Không đổi tên trường, đường dẫn hay mã lỗi nếu chưa cập nhật đặc tả và báo người làm Service.
- **Tray không tự quyết định.** Không tự trừ giờ để khóa, không tự cộng giờ. Mọi quyết định do Service gửi qua heartbeat. `moi_giay` chỉ đếm lùi cho đồng hồ chạy mượt giữa hai lần heartbeat.
- **Không đụng vào cửa sổ từ luồng phụ.** Muốn làm gì với giao diện từ luồng phụ thì `viec_cho_cua_so.put(ham)`.
- **Gặp dữ liệu lạ thì bỏ qua, không làm Tray lỗi.** Tray tắt thì Service tạm dừng, nên lỗi ở Tray làm hỏng cả hệ thống. Ví dụ: loại thông báo lạ chỉ `print` rồi bỏ qua; giá trị có thể `None` thì dùng `or 0`.
- **Tray không gọi server và không lưu dữ liệu xuống đĩa** (danh sách yêu cầu chỉ nằm trong bộ nhớ).
- **Lambda trong vòng lặp:** dùng `lambda x=x: ...` để chụp giá trị ngay lúc tạo, nếu không mọi lambda dùng chung giá trị cuối.
- Tên biến và hàm viết **tiếng Việt không dấu**. File lưu **UTF-8**, xuống dòng **CRLF**.

## Giới hạn đã biết

- Danh sách "Yêu cầu của con" mất khi tắt Tray. Yêu cầu vẫn nằm ở Service, bố mẹ vẫn nhận và trả lời được.
- Số lần vào trang web là con số **ước lượng** (đo qua DNS, trình duyệt có nhớ tạm). Màn hình đã ghi rõ.
- Màn hình của trẻ chỉ hiện số liệu **hôm nay** (đề F3 gọi màn hình này là "Hôm nay em đã dùng gì"). Biểu đồ theo tuần xem trên Dashboard phụ huynh.
- Trẻ tắt được Tray bằng Task Manager. Đây là chủ ý theo đề (không có chế độ ẩn); Service ghi nhận và báo phụ huynh (đặc tả mục 8.1).

## Đóng gói `OGKTray.exe` (bàn giao)

**1. Đặt 2 công tắc cho bản nộp** ở đầu `tray_app.py`:

```python
CHE_DO_TEST = False     # ẩn các mục "Thử: …" và nút "Thoát"
KHOA_MAY_THAT = True    # hết giờ thì khóa máy thật
```

Bản dùng để ráp thử và kiểm tra thì có thể giữ `True` / `False` cho dễ thoát, nhưng **bản quay video và bản nộp phải là `False` / `True`**.

**2. Đóng gói** (trong `.venv`, tại thư mục `ogk-tray`):

```
pip install -r requirements-build.txt
pyinstaller --noconsole --onefile --name OGKTray --hidden-import pystray._win32 tray_app.py
```

- `--noconsole`: không hiện cửa sổ đen khi chạy.
- `--onefile`: gói thành một file duy nhất `dist\OGKTray.exe`.
- `--hidden-import pystray._win32`: PyInstaller hay bỏ sót phần chạy trên Windows của pystray; thiếu thì `.exe` mở lên không có icon.
- `fake_service.py` **không** nằm trong `.exe` (chỉ dùng để test).
- Thư mục `build\`, `dist\` và file `OGKTray.spec` đã được `.gitignore` chặn, không đẩy lên GitHub.

Kiểm tra: chạy `fake_service.py`, rồi bấm đúp `dist\OGKTray.exe` → icon OG hiện ở khay, không có cửa sổ đen. Windows Defender có thể cảnh báo lần đầu vì file chưa ký số; chọn "Run anyway" khi thử.

**3. Tự chạy khi trẻ đăng nhập** (việc của **bộ cài**, chạy bằng quyền quản trị): chép `OGKTray.exe` vào thư mục chương trình rồi thêm khóa `HKLM` (áp cho mọi tài khoản, tài khoản trẻ không xóa được vì không có quyền quản trị):

```
reg add "HKLM\Software\Microsoft\Windows\CurrentVersion\Run" /v OGKTray /t REG_SZ /d "C:\Program Files\OGK\OGKTray.exe" /f
```

Tray tự chạy ở cả tài khoản của phụ huynh; khi đó Service trả `applies_to_this_user = false` và Tray hiện "Không áp dụng cho tài khoản này" (đặc tả mục 8.2).

**4. Thử trên tài khoản Windows không phải Administrator** (đề bắt buộc tài khoản trẻ không có quyền quản trị): Tray phải đọc được `ipc_token.txt` và hiện icon bình thường.

## Bàn giao cho Sang (integrate)

Tray đã xong phía mình. Phần dưới là những gì **server cần có thêm** để móc nối khớp với Tray, và cách kiểm tra khi ráp.

### Cần Sang làm thêm trên server

| # | Việc | Vì sao | Tray và Service khi chưa có |
|---|---|---|---|
| 1 | Thêm trường `minutes` (15 / 30 / 60) cho yêu cầu `ADDITIONAL_TIME` trong `POST /child-view/requests` và `ChildRequest`. Phụ huynh đồng ý thì lệnh `GRANT_EXTRA_TIME` cộng **đúng số phút trẻ xin** (hiện cố định 15) | NT3: trẻ chọn được mình cần thêm bao lâu (đặc tả v0.6, mục 4) | Service gửi như 15 phút; trẻ xin 30 hay 60 thì phụ huynh vẫn chỉ thấy và chỉ duyệt được 15 |
| 2 | Thêm trường `note` (không bắt buộc, tối đa 200 ký tự) vào `ChildRequestCreate` và `ChildRequest` | NT3 "trẻ có tiếng nói": phụ huynh biết con xin để làm gì thì quyết định công bằng hơn | Service bỏ lời nhắn khi gửi lên; phụ huynh không đọc được |
| 3 | Thêm loại yêu cầu `BLOCKED_APP` kèm trường tên ứng dụng (đề xuất `executable`, ví dụ `"roblox.exe"`) vào `POST /child-view/requests` và `ChildRequest`. Phụ huynh đồng ý thì cho phép ứng dụng đó, giống `BLOCKED_SITE` với tên miền | NT3: trẻ báo chặn nhầm được cả ứng dụng lẫn trang web | Service giữ yêu cầu lại, chưa gửi được; trẻ thấy "Đang chờ bố mẹ". Báo chặn nhầm trang web vẫn chạy bình thường |
| 4 | Cài các route `/child-view/reports/**` (screen-time, top-applications, top-domains, blocked-counts) | NT5: số liệu trẻ xem phải **cùng nguồn** với báo cáo phụ huynh xem | Service tạm tính từ dữ liệu cục bộ theo cùng cách đo (đặc tả 9.2) |
| 5 | (Không bắt buộc) Lịch sử thay đổi tài khoản và hồ sơ trẻ (US7) | Nhật ký cho trẻ đầy đủ hơn | Chỉ hiện thay đổi chính sách từ `GET /child-view/policy-history` |

Sang chốt tên trường của việc 1, 2, 3 thì báo Vy để sửa Dashboard (trang duyệt yêu cầu hiện số phút, lời nhắn và yêu cầu chặn nhầm ứng dụng) và cập nhật bảng đổi trong đặc tả mục 4. Vinh sửa Service theo bảng đổi đó.

### Những gì Tray cần từ server (đã có, chỉ cần kiểm tra)

Tray **không gọi server**. Mọi thứ đi qua Service của Vinh:

| Chức năng trên Tray | Route server Service dùng |
|---|---|
| Ghép đôi bằng mã | `POST /device/enrollments` |
| Gửi yêu cầu của trẻ | `POST /child-view/requests` |
| Nhận câu trả lời của phụ huynh | `GET /child-view/requests` |
| Cộng 15 phút khi được đồng ý, lệnh khẩn | Nhận qua `POST /device/heartbeats`, báo lại bằng `/device/commands/{id}/acknowledgements` và `/results` |
| Token để đọc các route `/child-view/**` | `POST /device/child-view-tokens` (token 15 phút, Service giữ, **không đưa cho Tray**) |
| Nhật ký thay đổi luật | `GET /child-view/policy-history` |
| Luật áp dụng, hạn mức | `GET /device/policy` |

Server: `https://api.openguardkids.com/api/v1`.

### Kiểm tra đầu cuối khi ráp

Chuẩn bị: Service thật đã chạy, `OGKTray.exe` (hoặc `python tray_app.py`), Dashboard đăng nhập bằng tài khoản phụ huynh có hồ sơ trẻ.

1. Bật Tray: icon OG hiện, có thông báo khởi động, đồng hồ hiện đúng thời gian còn lại (NT1).
2. Ghép đôi: tạo mã trên Dashboard, nhập vào Tray, Dashboard thấy máy mới.
3. Chặn ứng dụng và trang web: popup có lý do và người đặt luật (NT4).
4. Xin thêm 30 phút kèm lời nhắn: Dashboard thấy đúng số phút và lời nhắn, bấm Đồng ý, Tray báo "Bố mẹ đồng ý" và đồng hồ cộng đúng 30 phút (NT3, cần việc 1 và 2).
5. Báo chặn nhầm trang web và ứng dụng (nút trên cả hai popup): Dashboard thấy, trả lời, Tray nhận phản hồi. Phần ứng dụng cần việc 3.
6. Lệnh khẩn từ Dashboard (khóa, mở khóa, cộng 15 phút): máy làm trong vòng 5 giây.
7. "Hôm nay con đã dùng gì" và "Bố mẹ đã thay đổi gì": số liệu khớp với báo cáo trên Dashboard (NT5).
8. Hết giờ: cảnh báo 10/5/1 phút, ân hạn 60 giây, rồi khóa máy (F1).
9. Tắt Tray bằng Task Manager: Service tạm dừng và phụ huynh thấy sự kiện (đặc tả 8.1).
10. Chạy trên tài khoản Windows **không phải Administrator**.

## Việc còn lại

- Ráp với Service thật (chờ các việc ở mục 7 của đặc tả; người integrate: Sang).
- Bộ cài: chép `OGKTray.exe`, thêm khóa `HKLM\...\Run` (xem mục Đóng gói, bước 3).