# Đặc tả giao tiếp Tray UI và Service (OGK-Agent) v0.7

| | |
|---|---|
| Phiên bản | v0.7 (v0.6 + Tray gọi heartbeat 1 giây một lần; heartbeat có thêm `idle_sec`; lý do khóa `parent_lock`, `device_revoked`; xin thêm giờ chỉ còn 15 phút mỗi lần). v0.6 (v0.5 + mục 4: giữ 15/30/60 phút, lời nhắn, báo chặn nhầm cả ứng dụng và trang web, kèm bảng đề nghị server thêm cho đồng bộ; lỗi `TOO_MANY_PENDING`, kết quả `expired`; Service chỉ ghi token sau khi mở được cổng) |
| Tray UI | Nguyễn Ngọc Phương Vy (ogk-tray) |
| Service | Vinh (ogk-agent-service) |

Tài liệu này liệt kê những gì Tray UI cần Service cung cấp để làm đủ các yêu cầu NT1, NT3, NT4, NT5, cảnh báo giờ của F1 và màn hình "Hôm nay em đã dùng gì" của F3. Service và Tray nói chuyện qua HTTP trên máy của trẻ (127.0.0.1). Cách Service làm bên trong (đếm giờ, chặn) do người làm Service tự quyết, trừ các điểm ở mục 8 và mục 10.

## 1. Kết nối

| Mục | Quy định |
|---|---|
| Giao thức | HTTP, dữ liệu JSON |
| Địa chỉ | `http://127.0.0.1:47811` (chỉ trong máy, máy khác không gọi được) |
| Ai mở cổng | Service. Tray là bên gọi tới |
| Token | Mỗi lần khởi động, Service tạo một chuỗi ngẫu nhiên và ghi vào `C:\ProgramData\OGK\Tray\ipc_token.txt`. Tài khoản thường phải đọc được file này. **Chỉ ghi file khi đã chắc mở được cổng** (cổng bận thì không ghi), nếu không Tray sẽ đọc token mới trong khi đang nói chuyện với Service cũ và bị 401 |
| Gửi token | Tray gửi kèm mỗi request trong header `X-OGK-Token`. Sai hoặc thiếu thì Service trả 401 |

Tất cả đường gọi đều là `POST`, bắt đầu bằng `/v1/tray/`.

## 2. Heartbeat: `POST /v1/tray/heartbeat`

Tray gọi 1 giây một lần (v0.7; trước là 5 giây, đổi để lệnh khẩn "Khóa ngay" tới trẻ dưới 5 giây). Một lần gọi làm hai việc: báo cho Service biết Tray còn sống, và nhận về trạng thái mới nhất. Service hiện chờ tối đa 15 giây, nên Tray lỡ 1–2 lần vẫn an toàn.

**Tray gửi**

```json
{ "windows_user": "BeAn" }
```

`windows_user` là tên tài khoản Windows đang chạy Tray, để Service biết ai đang dùng máy.

Từ v0.7 Tray gửi thêm `idle_sec`: số giây kể từ lần cuối trẻ bấm phím hoặc di chuột (Tray đọc bằng `GetLastInputInfo`). Service chạy ở Session 0 nên không tự đọc được con số này; quá 300 giây thì Service không đếm giờ (F1). Chỉ là một con số, không có nội dung phím (NT2). Thiếu trường này thì Service coi như trẻ đang dùng máy.

```json
{ "windows_user": "BeAn", "idle_sec": 12.5 }
```

**Service trả 200**

```json
{
  "enrolled": true,
  "applies_to_this_user": true,
  "remaining_sec": 1500,
  "should_lock": false,
  "lock_reason": null,
  "grace_remaining_sec": null,
  "notices": []
}
```

| Trường | Ý nghĩa | Tray dùng để |
|---|---|---|
| `enrolled` | Máy đã ghép đôi với phụ huynh chưa | `false`: icon xám, hiện mục "Nhập mã ghép" |
| `applies_to_this_user` | Luật có áp cho tài khoản này không. Cách tính: mục 8.2 | `false`: icon xám, ghi "Không áp dụng cho tài khoản này" |
| `remaining_sec` | Số giây còn lại trong ngày (`null` nếu không áp dụng) | Hiện giờ còn lại ở tooltip |
| `should_lock` | Service đang/sắp khóa máy | Hiện lý do khóa và khóa màn hình (mục 10) |
| `lock_reason` | Lý do khóa, dùng đúng tên trong code: `daily_quota_exhausted`, `outside_allowed_schedule`, `grace_period_60s`, `parent_lock` (lệnh khẩn "Khóa ngay"), `device_revoked` (chỉ trong notice `locked`) | Đổi sang câu tiếng Việt cho trẻ đọc |
| `grace_remaining_sec` | Số giây ân hạn còn lại trước khi khóa, khi đang trong 60 giây ân hạn (F1). Các lúc khác là `null` | Hiện đồng hồ đếm ngược "Lưu bài ngay, còn 45 giây" |
| `notices` | Các thông báo mới cho trẻ (mục 3) | Hiện thông báo hoặc cửa sổ giải thích |

Mỗi heartbeat hợp lệ, Service gọi `runner.mark_tray_alive()` (hàm đã có trong `service_runner.py`).

## 3. Thông báo cho trẻ (`notices`)

Khi có việc trẻ cần biết, Service cất một thông báo vào danh sách. Heartbeat kế tiếp trả về cho Tray một lần, rồi Service xóa khỏi danh sách. Trẻ thấy trong khoảng 1 giây. Đây là cách đáp ứng NT4: không chặn im lặng.

```json
{
  "type": "blocked_app",
  "subject": "game.exe",
  "reason": "Ứng dụng nằm trong danh sách chặn theo mã tệp",
  "set_by": "parent",
  "remaining_sec": null
}
```

| `type` | Khi nào | Trường cần có |
|---|---|---|
| `quota_warning` | Còn 10, 5, 1 phút (F1) | `remaining_sec` |
| `blocked_app` | Vừa chặn một ứng dụng | `subject` = tên tiến trình, `reason`, `set_by` |
| `blocked_domain` | Vừa chặn một trang web | `subject` = tên miền cấp hai, `reason`, `set_by` |
| `locked` | Vừa khóa máy | `reason` = `lock_reason` |
| `request_answered` | Phụ huynh đã trả lời yêu cầu của trẻ (NT3: mọi yêu cầu có phản hồi) | `request_id` (từ mục 4), `decision` = `approved` / `denied` / `expired` (yêu cầu hết hạn, phụ huynh chưa trả lời), `reason` (lời nhắn của phụ huynh, có thể `null`), `set_by` |
| `time_added` | Phụ huynh cộng thêm giờ (duyệt yêu cầu hoặc lệnh khẩn "+15 phút") | `remaining_sec` = số giây còn lại mới, `set_by` |

Hai loại `request_answered` và `time_added` cần dữ liệu từ server. Service để sẵn hai loại này nhưng chỉ gửi khi server đã có route tương ứng.

`reason` và `set_by` lấy đúng từ kết quả mà `app_blocker.py` và `domain_filter.py` đang trả về (`set_by` là `parent`, `system_safety` hoặc `default`). Tray tự đổi sang chữ cho trẻ đọc, ví dụ `parent` → "Bố mẹ".

## 4. Yêu cầu của trẻ: `POST /v1/tray/requests`

Trẻ bấm "Xin thêm giờ" hoặc "Con nghĩ trang web/ứng dụng này bị chặn nhầm" trên Tray (NT3). Service nhận, gửi lên server cho phụ huynh duyệt, và báo kết quả lại bằng notice `request_answered` (mục 3).

Thay đổi ở v0.6 so với v0.5:

- Giữ như v0.5: **xin 15 / 30 / 60 phút**, **lời nhắn của trẻ**, **báo chặn nhầm cho cả ứng dụng và trang web** (nút "Con nghĩ trang web/ứng dụng này bị chặn nhầm" có ở cả popup chặn ứng dụng và popup chặn trang web). Bị chặn ứng dụng hay trang web thì trẻ đều có quyền phản hồi như nhau (NT3).
- Server hiện chỉ có 15 phút, chưa có lời nhắn và chỉ nhận báo chặn nhầm trang web. **Nhóm đề nghị Sang thêm để đồng bộ** (xem bảng đổi sang server bên dưới).
- `subject` được quy định rõ dạng: tên miền hoặc tên file `.exe`, Tray tự chuẩn hóa.
- Thêm lỗi `TOO_MANY_PENDING` và kết quả `expired` cho khớp server.

**Tray gửi**

```json
{ "type": "more_time", "subject": null, "minutes": 15, "note": "Con cần làm nốt bài tập nhóm" }
{ "type": "wrong_block", "subject": "vi.wikipedia.org", "minutes": null, "note": "Trang này để tra bài" }
{ "type": "wrong_block", "subject": "scratch.exe", "minutes": null, "note": "Con dùng để làm bài Tin học" }
```

| Trường | Quy định |
|---|---|
| `type` | `more_time` (xin thêm giờ) hoặc `wrong_block` (báo chặn nhầm một ứng dụng hoặc trang web) |
| `subject` | `wrong_block`: **tên file `.exe`** (chỉ tên file, viết thường, ví dụ `scratch.exe`; không gửi đường dẫn thư mục, NT2) hoặc **tên miền** (viết thường, không có `http://`, đường dẫn hay cổng). Kết thúc bằng `.exe` là ứng dụng, còn lại là trang web. Tray tự chuẩn hóa. `more_time`: `null` |
| `minutes` | `more_time`: Tray luôn gửi 15 (từ v0.7, khớp server: mỗi lần duyệt cộng 15 phút). Service vẫn nhận 15, 30, 60 để sau này mở rộng. `wrong_block`: `null` |
| `note` | Lời nhắn của trẻ, không bắt buộc (`null`), tối đa 200 ký tự |

Không có trường nào khác. Sai dạng hoặc thừa trường thì Service trả 400 `VALIDATION_FAILED`.

**Service trả 202** (đã nhận, sẽ xử lý sau)

```json
{ "request_id": "c1d2e3f4-…", "status": "queued" }
```

**Lỗi riêng của mục này**

| Mã | Khi nào | Tray hiện |
|---|---|---|
| 409 `TOO_MANY_PENDING` | Đã có 3 yêu cầu cùng loại đang chờ (giới hạn của server) | "Con đang có 3 yêu cầu loại này chờ bố mẹ trả lời" |
| 400 `VALIDATION_FAILED` | Sai dạng (thiếu tên, số phút lạ, lời nhắn quá 200 ký tự…) | "Chưa gửi được" |

**Service đổi sang server** (`POST /child-view/requests`, kèm `Idempotency-Key`):

| Tray | Server hiện tại | Đề nghị Sang thêm |
|---|---|---|
| `more_time` | `{"type": "ADDITIONAL_TIME"}` (luôn 15 phút) | Trường `minutes` (15 / 30 / 60); phụ huynh đồng ý thì lệnh cộng đúng số phút đó |
| `wrong_block` + tên miền | `{"type": "BLOCKED_SITE", "domain": subject}` | Không đổi |
| `wrong_block` + tên `.exe` | Chưa có | Loại `BLOCKED_APP` kèm trường tên ứng dụng (đề xuất `executable`); phụ huynh đồng ý thì cho phép ứng dụng đó, giống `BLOCKED_SITE` với tên miền |
| `note` | Chưa có chỗ lưu | Trường `note` (tối đa 200 ký tự) trong `ChildRequestCreate` và `ChildRequest`, để Dashboard hiện cho phụ huynh đọc |

**Khi server chưa thêm:** Service gửi `ADDITIONAL_TIME` (15 phút) và bỏ `note`; báo chặn nhầm ứng dụng thì Service giữ lại, chưa gửi được lên server. Tray vẫn chạy bình thường nhưng phụ huynh chỉ thấy "xin 15 phút", không đọc được lời nhắn và không thấy báo chặn nhầm ứng dụng. Sang chốt tên trường thì cập nhật bảng này.

Server trả trạng thái `APPROVED` / `REJECTED` / `EXPIRED` và `decision_note` (lời nhắn của phụ huynh). Service gửi lại cho Tray qua notice `request_answered` với `decision` = `approved` / `denied` / `expired`, `reason` = `decision_note`. Đồng ý xin thêm giờ thì server tạo lệnh cộng giờ; khi máy làm xong, Service gửi thêm notice `time_added`.

Service ghi sự kiện `unlock_request` (kiểu đã có trong danh sách F3) vào `events_queue`.

## 5. Nhập mã ghép đôi: `POST /v1/tray/enroll`

Phụ huynh tạo mã trên Dashboard rồi nhập vào Tray trên máy của trẻ. Tray chỉ chuyển mã cho Service; Service mới là bên gửi lên server và giữ token thiết bị.

**Tray gửi** (Tray đã bỏ dấu `-` và đổi sang chữ hoa)

```json
{ "code": "7K3M9QXR", "windows_user": "BeAn" }
```

| Kết quả | Trả về |
|---|---|
| Ghép thành công | 200 `{ "enrolled": true }` |
| Máy đã ghép rồi | 409 |
| Mã sai hoặc hết hạn | 422 |
| Server chưa có chức năng ghép đôi | 501 |

Hiện server chưa có route ghép đôi cho agent, nên trước mắt Service chỉ cần trả 501.

## 6. Mã lỗi

Khi lỗi, Service trả cùng dạng với lỗi của server để cả nhóm dùng một kiểu:

```json
{ "error": { "code": "UNAUTHORIZED", "message": "Token không hợp lệ" } }
```

| Mã HTTP | Khi nào |
|---|---|
| 200, 202 | Thành công (202 = đã nhận, xử lý sau) |
| 400 | Dữ liệu gửi lên sai |
| 401 | Thiếu hoặc sai token |
| 404 | Sai đường dẫn |
| 409, 422 | Ghép đôi không được (mục 5) |
| 500 | Lỗi bên trong Service |
| 501 | Chức năng chưa làm |

## 7. Việc Service cần làm

Theo thứ tự ưu tiên. Việc 1–2 gấp nhất vì thiếu chúng thì Service tự tắt sau 15 giây (do chưa ai gọi `mark_tray_alive`).

- [ ] 1. Mở HTTP server tại `127.0.0.1:47811`, tạo token và ghi ra file (mục 1).
- [ ] 2. Làm `/v1/tray/heartbeat`: gọi `mark_tray_alive()`, trả trạng thái từ kết quả `run_once()` gần nhất (mục 2). Riêng `grace_remaining_sec` tính bằng 60 trừ `grace_used_sec` của `ScreenTimeTracker` khi `lock_reason` là `grace_period_60s`. Bỏ dòng `mark_tray_alive()` giả lập trong `win_service.py`.
- [ ] 3. Thêm thông báo vào `notices` khi cảnh báo giờ, chặn ứng dụng, chặn trang web, khóa máy (mục 3).
- [ ] 4. Làm `/v1/tray/requests` (mục 4, **đã đổi ở v0.6**): nhận `type`, `subject`, `minutes`, `note`; `subject` là tên miền hoặc tên `.exe`; giới hạn 3 yêu cầu đang chờ mỗi loại; gửi lên `POST /child-view/requests` theo bảng đổi.
- [ ] 5. Làm `/v1/tray/enroll` (mục 5): server đã có route ghép đôi `POST /device/enrollments` (US2), nên gọi route này và trả 200 / 409 / 422 theo kết quả. Chưa làm kịp thì tạm trả 501.
- [ ] 6. Làm `/v1/tray/transparency` (mục 9.1, 9.2). Nhật ký thay đổi luật lấy từ `GET /child-view/policy-history` của server (US3 đã có).
- [ ] 7. Nhận sự kiện khóa/mở khóa phiên của Windows để truyền `is_screen_locked` vào `run_once()` (mục 10).
- [ ] 8. Không có Tray quá 15 giây: tạm dừng thực thi thay vì tắt hẳn, ghi sự kiện `tray_ui_unavailable` (mục 8.1).
- [ ] 9. Tính `applies_to_this_user` theo tên tài khoản trẻ đã cấu hình và người đang đăng nhập (mục 8.2).

Người làm Tray sẽ thử bằng một Service giả chạy đúng đặc tả này (`fake_service.py`), nên hai bên làm song song được, không phải chờ nhau.

## 8. Quyết định thêm và phụ thuộc (v0.4)

### 8.1 Khi không có Tray

Đề (chống lạm dụng): *"Nếu không thể hiển thị biểu tượng, agent phải tự dừng."*

Quá 15 giây không có heartbeat, Service **tạm dừng thực thi**: không chặn, không đếm giờ, không yêu cầu khóa. Service ghi sự kiện `tray_ui_unavailable` và gửi lên server để phụ huynh thấy. Khi Tray báo sống lại thì Service áp luật tiếp.

Service **không tắt hẳn tiến trình**: lúc vừa bật máy chưa ai đăng nhập thì chưa có Tray, nếu tắt hẳn thì Service Recovery của SCM sẽ khởi động lại liên tục.

Tray chạy bằng tài khoản của trẻ nên trẻ tắt được (ví dụ bằng Task Manager). Đây là chủ ý theo đề: không có chế độ ẩn. Bù lại, mỗi lần Tray bị tắt đều được ghi nhận và báo cho phụ huynh.

### 8.2 Nhiều tài khoản Windows trên một máy

Lúc cài đặt, ghi tên tài khoản Windows của trẻ vào cấu hình Service. Service tự lấy người đang đăng nhập bằng `win32ts.WTSQuerySessionInformation`; trùng tên trẻ thì `applies_to_this_user = true`, khác thì `false` (ví dụ tài khoản quản trị của phụ huynh).

Service **không dựa vào** `windows_user` do Tray gửi để quyết định áp luật, vì trẻ có thể tự gửi tên giả. Trường đó chỉ dùng để đối chiếu và ghi nhận.

### 8.3 Phụ thuộc server

Các việc dưới đây là giữa Service (Vinh) và server (Sang), qua các API `/device/**`. Tray đã xử lý sẵn trường hợp chưa có.

| Mục trong đặc tả | Cần từ server | Tray khi chưa có |
|---|---|---|
| Mục 3: `request_answered`, `time_added` | Câu trả lời của phụ huynh, lệnh "+15 phút" | Yêu cầu hiện "Đang chờ bố mẹ" |
| Mục 5: `/v1/tray/enroll` | Route ghép đôi cho agent: **đã có** (`POST /device/enrollments`, US2) | Service trả 501, Tray báo chưa sẵn sàng |
| Mục 9.1: `rule_changes` | Lịch sử chính sách của trẻ: **đã có** (`GET /child-view/policy-history`, US3). Lịch sử tài khoản, hồ sơ trẻ (US7) chưa có | Hiện "Bố mẹ chưa thay đổi luật nào." |

## 9. Bổ sung trong v0.2

Mục này quy định màn hình "Hôm nay em đã dùng gì" (F3, NT5) lấy dữ liệu từ đâu.

### 9.1 Dữ liệu minh bạch cho trẻ: `POST /v1/tray/transparency`

Tray gọi khi trẻ mở màn hình "Hôm nay con đã dùng gì" hoặc "Bố mẹ đã thay đổi gì" (F3, NT5). Cùng token `X-OGK-Token` như các đường khác. Tray gửi body rỗng `{}`.

**Service trả 200**

```json
{
  "date": "2026-12-11",
  "used_sec": 5400,
  "top_apps":    [ { "name": "Minecraft", "used_sec": 2400 } ],
  "top_domains": [ { "domain": "youtube.com", "count": 42 } ],
  "blocked_count": 3,
  "rule_changes": [
    { "at": "2026-12-10T20:15:00+07:00", "set_by": "parent",
      "what": "Hạn mức ngày thường", "old": "120 phút", "new": "90 phút" }
  ]
}
```

| Trường | Ý nghĩa |
|---|---|
| `date` | Ngày của số liệu (giờ địa phương) |
| `used_sec` | Tổng số giây đã dùng máy hôm nay |
| `top_apps` | Tối đa 10 ứng dụng dùng nhiều nhất, giảm dần theo `used_sec`. Đây là **thời gian ứng dụng chạy**, các ứng dụng có thể chạy cùng lúc, nên tổng của chúng **có thể lớn hơn** `used_sec` tổng (xem 9.2) |
| `top_domains` | Tối đa 10 tên miền cấp hai vào nhiều nhất, giảm dần theo `count` |
| `blocked_count` | Số lần bị chặn hôm nay (ứng dụng + trang web) |
| `rule_changes` | Nhật ký thay đổi luật, mới nhất trước. Cách đổi từ dữ liệu server xem 9.2. Không lấy được thì trả `[]` |

**Vì sao tên miền tính bằng `count`:** Service chặn web bằng DNS nên chỉ biết máy hỏi tên miền bao nhiêu lần, không biết trẻ ở lại trang bao lâu. Trình duyệt còn nhớ tạm kết quả DNS, nên `count` là số **ước lượng**. Tray ghi rõ điều này trên màn hình.

**Yêu cầu NT5:** số liệu phải cùng nguồn với báo cáo phụ huynh xem, tức là lấy từ chính các sự kiện Service gửi lên server.

### 9.2 Đổi dữ liệu server sang 9.1 (bổ sung v0.5)

Theo Tài liệu tích hợp API v2 và `openapi.yaml` (Contract Pack v1.3.8) của server. Server ở `https://api.openguardkids.com/api/v1` (địa chỉ sslip.io cũ đã ngừng từ 10/12/2026).

**Số liệu sử dụng.** Giữ đúng cách server đo, không tự chỉnh để khớp nhau:

| Trường 9.1 | Ý nghĩa theo server | Lưu ý |
|---|---|---|
| `top_apps[].used_sec` | Thời gian ứng dụng chạy (`running_time_sec`), **không phải** thời gian dùng màn hình | Tổng các ứng dụng có thể lớn hơn `used_sec`. **Không** cắt bớt cho bằng, vì như vậy sẽ khác báo cáo phụ huynh xem (NT5) |
| `top_domains[].count` | Số lần tra cứu DNS (`lookups`), không bao giờ là thời lượng | Như 9.1 |
| `blocked_count` | Tổng số lần chặn ứng dụng và chặn trang web trong ngày | Cộng hai số `blocked_app_events` và `blocked_domain_events` |

Các route báo cáo `/child-view/reports/**` của server **chưa được cài đặt**. Trước mắt Service tính các số trên từ kho dữ liệu cục bộ, theo cùng cách đo ở bảng trên.

**Nhật ký thay đổi luật.** Nguồn: `GET /child-view/policy-history` (có phân trang, mới nhất trước). Mỗi bản ghi server có `action`, `actor_role`, `occurred_at`, `previous_value`, `new_value`; hai trường cuối là **cả chính sách** (PolicyContent), không phải một con số. Service đổi sang `rule_changes` như sau:

| Trường 9.1 | Cách lấy |
|---|---|
| `at` | Từ `occurred_at` (giờ UTC, đuôi `Z`), **đổi sang giờ địa phương kèm độ lệch**, ví dụ `2026-12-10T20:15:00+07:00` |
| `set_by` | Từ `actor_role`: `PARENT` → `parent`; `SYSTEM` → `default` (chính sách mặc định); `ADMIN` → `system_safety` (admin chỉ đổi dữ liệu phân loại an toàn) |
| `what`, `old`, `new` | So `previous_value` với `new_value`, **mỗi mục thay đổi là một dòng**: "Hạn mức ngày thường", "Hạn mức cuối tuần" (ghi `"120 phút"`); "Lịch dùng máy", "Luật ứng dụng", "Luật trang web" (khó tóm tắt thì ghi `"Lịch cũ"` / `"Lịch mới"`) |

Quy tắc chung:

- `old` và `new` **luôn là chuỗi, không bao giờ `null`**. Bản ghi tạo mới (`previous_value` là `null`) thì `old` ghi `"Chưa có"`.
- `action = OVERRIDE_REMOVED` có `new_value = null`. Điều này **không** có nghĩa là luật bị xóa: máy quay về luật chung của trẻ. Ghi `what` là `"Luật riêng của máy này"`, `new` là `"Dùng lại luật chung của con"`.
- `source_ip` server luôn để trống ở route này; Tray không hiện IP.

## 10. Khóa màn hình (v0.3)

Đề, tài liệu API và code ban đầu chưa ghi rõ ai khóa màn hình.

| Việc | Ai làm | Cách làm |
|---|---|---|
| Khóa màn hình | **Tray** | Mỗi heartbeat có `should_lock: true` thì Tray gọi `LockWorkStation()` (màn hình khóa chuẩn của Windows). Trẻ mở khóa mà Service vẫn trả `true` thì heartbeat kế tiếp (khoảng 1 giây) khóa lại. Mất kết nối với Service thì Tray không khóa |
| Biết máy đang khóa để không đếm giờ (F1) | **Service** | Nhận sự kiện `SERVICE_CONTROL_SESSIONCHANGE` của Windows (`WTS_SESSION_LOCK = 7`, `WTS_SESSION_UNLOCK = 8`) qua pywin32, truyền vào `run_once(is_screen_locked=...)` |

**Vì sao Service không tự khóa:** Windows Service chạy ở Session 0, tách khỏi màn hình của người dùng, nên `LockWorkStation()` gọi từ Service không khóa được màn hình của trẻ. Tray chạy trong phiên của trẻ nên làm được.

**NT6:** Tray dùng màn hình khóa chuẩn của Windows, không tự vẽ cửa sổ che kín màn hình, nên không chặn chức năng hệ thống. Popup "Máy đã khóa" ghi kèm số điện thoại khẩn cấp 111, 112, 113, 114, 115.

Không thêm trường mới: `should_lock` đã có ở mục 2.