# Hướng dẫn sử dụng AceTrainer

Dành cho bản 0.24.0. AceTrainer tự bay A-gear tới điểm train, hạ cánh và bắn quái. Nếu gear chết, app tự hồi sinh và bay
lại. Khi hết giờ thẻ vào map, app tự dùng thẻ mới (hoặc mua thẻ) rồi quay lại map train.

> **Lưu ý:** chỉ farm ở map server cho phép auto, tức map "Cho Phép Auto" (9011), cần thẻ `Vé Vào Map Cho Phép Auto`.
> Nhiều server cấm bot. Nếu game báo lỗi hoặc cảnh báo, hãy dừng app và bỏ tick **Land and fire**.

## Phím tắt

| Phím | Tác dụng |
| --- | --- |
| **Home** | Bắt đầu |
| **End** | Dừng tất cả |
| **F7** | Đặt điểm train ở chỗ đang đứng (tạo đường mới) |
| **F8** | Bắt đầu ghi đường bay, bấm lần nữa để lưu |

Home, F7 và F8 chỉ có tác dụng khi cửa sổ game đang ở phía trước. End lúc nào cũng dùng được.

## 1. Mở app

1. Mở game và vào nhân vật. Chỉ mở **một** game. Để game ở chế độ cửa sổ hoặc không viền.
2. Mở `C:\Games\SkyFighter\RE\AceTrainer\dist\AceTrainer.exe`. Lần đầu mở có thể mất vài giây.

File exe chạy một mình, không cần cài Python, và chép sang máy khác được. File chưa có chữ ký số nên Windows có thể hiện
cảnh báo khi mở lần đầu. Nếu game chạy bằng quyền Administrator thì bấm chuột phải vào file, chọn **Run as administrator**.

Cách khác, nếu máy có Python: mở PowerShell rồi gõ `cd C:\Games\SkyFighter\RE\AceTrainer`, sau đó `python run.py`. Nếu thiếu PySide6
thì chạy `pip install PySide6` một lần trước đó.

## 2. Cài đặt lần đầu (tab Setup)

Mỗi bước chỉ làm một lần. Bước xong sẽ có dấu ✓.

### Bước 1: Character ID

Nhập mã nhân vật (dãy số, không phải tên) rồi bấm Enter. Đúng thì bên phải hiện **Connected, BCU** hoặc
**Connected, ANI**: app tự nhận ra phe của nhân vật, không cần chọn.

### Bước 2: Route to your spot (đường bay tới điểm train)

1. Vào map train, đứng ở chỗ gear hồi sinh.
2. Bấm **F8**, tự bay tới điểm train, rồi bấm **F8** lần nữa.

Cách chọn điểm train:

- Chọn chỗ trống, bằng phẳng, nhiều quái. Tránh vách đá vì đạn sẽ bị chặn.
- Bên dưới điểm cuối phải là mặt đất mà gear hạ cánh được.
- Khi ghi, đừng chạm rìa map, đừng đổi map và đừng để chết, vì bản ghi sẽ bị bỏ. Đường bay phải dài ít nhất 500 m.

**Đổi điểm train** (đường cũ luôn được giữ lại, đường mới được chọn sẵn):

- **Dời gần:** chọn đường cũ, hạ cánh ở chỗ mới rồi bấm **F7** (*Set here*). Đường mới tách khỏi đường cũ ở gần đó và bay
  thẳng tới chỗ mới. App báo đoạn thẳng dài bao nhiêu: nhìn xem giữa hai chỗ có núi không, vì app không biết né.
- **Dời xa, hoặc có núi ở giữa:** tới điểm train cũ, bấm **F8**, tự bay tới chỗ mới, bấm **F8** lần nữa.

**Đổi tên, xoá, chép sang máy khác:** bấm nút **More** cạnh tên đường. *Export* lưu đường đang chọn ra file, *Import* lấy đường từ file. File chỉ
có tên đường, phe, số map và các điểm bay, không có thông tin của bạn.

**BCU và ANI:** mỗi đường bay thuộc về phe của nhân vật đã ghi nó, và danh sách chỉ hiện đường của phe bạn đang chơi. Đường ghi
từ trước bản 0.23 được tính là BCU. Mỗi phe nhớ riêng đường đã chọn. Với nhân vật ANI, hãy ghi một đường mới. Phần ANI chưa
được thử trong game thật.

Đường đi trong hai thành phố BCU và ANI thì **không cần cài đặt gì**: app tự biết đường từ bất kỳ chỗ nào.

## 3. Chọn cách farm (tab Train)

| Mục | Ý nghĩa | Nên chọn |
| --- | --- | --- |
| **Route** | Đường bay tới điểm train | Đường vừa ghi |
| **Land and fire (A-gear)** | Tới nơi thì hạ cánh và tự bắn. **Mặc định tắt** | Tick |
| **Left button / Right button** | Vũ khí cho chuột trái và chuột phải. Chọn vũ khí trong túi thì app tự thay sau khi hạ cánh | Vũ khí đang đeo |
| **Use** | `Tấn Công Toàn Diện`, `Chống VK cao cấp`, `Hộp Đạn` | Tick cả ba |
| **Pet** | Tự bật hai ô của PET: Auto skills, Auto supplies | Tick cả hai |
| **Take mobs other players are shooting** | Giành quái người khác đang bắn | Tick nếu muốn nhiều đồ hơn |
| **Zoom out to** | Độ xa của camera khi farm | 1,000,000 m |
| **Use the next one when the time runs out** | Hết giờ thì tự dùng thẻ tiếp theo | Tick |
| **Buy one when the bag has none** | Túi hết thẻ thì tự mua. **Mặc định tắt** | Tick nếu muốn chạy lâu |
| **Take it to the warehouse when nearly full** | Túi gần đầy SPI thì tự về thành phố gửi kho. **Mặc định tắt** | Tick nếu treo lâu |
| **Stop after** | Dừng sau số lần chết liên tiếp này. Farm được 5 phút thì đếm lại từ đầu | 3 |
| **Status on the game** | Chỗ hiện trạng thái và cảnh báo tên lửa trên game. **Off** là tắt | Top centre |

Các mục từ **Left button** tới **Zoom out to** chỉ hiện ra khi đã tick **Land and fire**.

Khi đang train, chữ trên game có thêm một dòng về SPI và WP trong túi, ví dụ `SPI 1.9B (+12.3M)     WP 2.1M (+3.3K)`:

- WP là tổng của mọi hộp WP trong túi (`Hộp 3WP`, `Hộp 30WP`, `Hộp 300WP`).
- Trong ngoặc là số farm được từ lúc bấm Start. Trả phí hay gửi kho không làm số này giảm.
- Dòng dưới là giờ bấm Start (theo đồng hồ của máy tính) và đã chạy bao lâu, ví dụ `Started 10:47     2 h 05 min`.
- K là nghìn, M là triệu, B là tỷ. Phần lẻ bị cắt bớt, không làm tròn lên.

**Kỹ năng, hộp đạn và hai ô PET phải nằm trên thanh phím nhanh**, trang nào cũng được. Mục nào hiện
*not on a quick slot* thì kéo mục đó vào thanh phím nhanh trong game.

## 4. Bắt đầu và dừng

1. Vào map train. Nếu có thẻ (hoặc đã bật mua thẻ và đủ SP Point), bạn cũng có thể bắt đầu ngay trong thành phố.
2. Bấm **Home** hoặc nút **Start**.
3. App bay tới điểm train, hạ cánh, bật `Tấn Công Toàn Diện` và bắn.
4. Muốn dừng thì bấm **End**.

Mỗi lần mở lại app, bạn phải bấm Home để chạy.

**Khi app đang chạy:**

- Để cửa sổ game ở phía trước. Nếu app hiện *Click into the game*, hãy bấm vào game.
- Đừng thu nhỏ game và đừng dùng chương trình khác trên cùng máy đó. Nếu game chạy trên máy điều khiển từ xa hoặc máy ảo,
  bạn vẫn dùng máy của mình bình thường được.
- Đang farm thì chỉ **End** mới dừng, di chuột không dừng được.
- Đừng tắt app khi gear còn đang bay, vì gear dễ chết và tốn phí sửa.

## 5. App tự làm những gì

- **Giữ vũ khí không quá nhiệt:** app nhấp chuột rất nhanh, chỉ giữ nút đúng lúc viên đạn kế tiếp sắp ra. Vũ khí bắn nhanh như
  khi giữ chuột mà không nóng lên. Nếu vẫn nóng, app bắn từng loạt và nghỉ trước khi tới điểm quá nhiệt.
- **Bỏ qua quái bắn không tới:** quái quá xa hoặc bị vật cản che thì app bỏ sau khoảng nửa giây, xoay gear sang con khác
  có thể giết nhanh nhất. App đưa chuột sang bên một chút rồi bấm Shift để xoay, đó là bình thường.
- **Giành quái:** game cho đồ người gây **nhiều sát thương nhất**, không phải người bắn phát cuối. App bắn cả quái người
  khác đang bắn nếu còn thắng được, bỏ con đã thua, và bỏ con đã chắc thắng nếu có người khác đang bắn nốt (đồ vẫn về bạn).
  Không muốn giành quái thì bỏ tick **Take mobs other players are shooting**.
- **Nạp đạn:** dùng Hộp Đạn khi còn khoảng 15 % đạn.
- **Gear chết:** chờ 8 giây, bấm Esc để hồi sinh, rồi bay lại điểm train.
- **Hết giờ thẻ:** chờ 10 giây trong thành phố (bấm End để hủy), nhận tiếp tế, dùng thẻ, đi tới NPC dịch chuyển, vào lại
  map và farm tiếp. Phí tiếp tế và phí vào map trừ bằng SPI như khi bạn tự làm.
- **Lệnh triệu tập chiến tranh:** hộp thoại hiện ra giữa màn hình thì app bấm Esc để đóng rồi bắn tiếp. App không bao giờ bấm
  đồng ý. Khi bạn tự thoát game, app không đụng vào đồng hồ đếm ngược.
- **Cửa sổ game đang mở trong thành phố:** túi đồ, tùy chọn, bạn bè, nhân vật hoặc nhiệm vụ đang mở thì app bấm Esc để đóng
  trước khi đi, không bấm gì bên trong.

### Tự gửi SPI vào kho

Túi chứa tối đa 2 tỷ SPI, kho của mỗi nhân vật cũng vậy. Khi bật **Take it to the warehouse when nearly full**:

- Túi có từ **1,9 tỷ SPI**: app dùng một `Cổng Dịch Chuyển về Thành Phố`, đi tới nhà kho và gửi SPI, rồi quay lại farm.
- App gửi lần lượt vào kho của cả 4 nhân vật, kho nào đầy thì sang kho tiếp theo. Trong túi luôn giữ lại **50 triệu SPI**.
- Tất cả kho đều đầy: app kêu bíp một lần rồi farm tiếp để lấy đồ.
- Nếu không gửi được, app vẫn quay lại farm và thử lại sau 1 giờ.
- Cần có `Cổng Dịch Chuyển về Thành Phố` trong túi, và phải tick **Use the next one when the time runs out**.

### Tự mua thẻ

Khi bật **Buy one when the bag has none**, app bấm nút `Cửa Hàng` (góc dưới bên phải game), tìm "auto" rồi mua
thẻ. Nhân vật không cần đi tới shop nào.

- Chỉ mua khi túi không còn thẻ và cũng không có thẻ nào đang chạy.
- Mỗi lần mua **một** thẻ 3 giờ, giá **2 SP Point**. App không bao giờ dùng DP và không mua nếu giá cao hơn.
- Trước mỗi lần bấm, app đọc trong game đúng vật phẩm, đúng giá, đúng số lượng rồi mới bấm.
- Đã mua thật thành công một lần (2 SP Point), sau đó app tự đeo thẻ và quay lại map train.
- Dưới 2 SP Point thì app dừng và kêu bíp. Hãy chuẩn bị đủ SP Point hoặc thẻ trước khi treo lâu.

## 6. Khi có lỗi

| App báo | Cách xử lý |
| --- | --- |
| *Waiting for the game. Start SkyClient.* | Mở game |
| *2 games are running. Close all but one.* | Tắt bớt, chỉ để một game |
| *No ship for this character ID yet…* | Vào hẳn trong game, kiểm tra lại mã nhân vật |
| *Windows denied read access…* | Mở app bằng quyền Administrator |
| *This route is for map …, but you are on map …* | Sang đúng map, hoặc chọn đường bay khác |
| *Put Tấn Công Toàn Diện on a quick slot…* | Kéo kỹ năng vào thanh phím nhanh, bấm Home |
| *The weapon you chose … is not in your bag any more* | Chọn lại vũ khí ở tab Train |
| *C was pressed … times, but the gear did not land* | Ghi đường bay mới, kết thúc trên mặt đất bằng phẳng |
| *No mob is hurt here…* (một phút không có quái nào mất máu) | Điểm train không tốt, ghi đường bay mới tới chỗ trống hơn |
| *The bag window sticks out of the game window…* | Kéo cửa sổ túi đồ vào hẳn bên trong cửa sổ game |
| *The character is stuck at …* | Tự đi vài bước ra khỏi chỗ đó, rồi bấm Home |
| *A window of the game stays open…* | Đóng cửa sổ đang mở trong game, bấm Home |
| *The warp shop could not be used in 6 tries…* | Tự đi tới gần NPC dịch chuyển, rồi bấm Home |
| *The map is not in view in the warp shop…* | Cửa sổ game quá nhỏ hoặc ô "Tìm map" đang có chữ. Phóng to cửa sổ game, xoá chữ, rồi bấm Home |
| *The city cannot be read…* | Có thể game vừa cập nhật. Bấm **Copy report** và gửi đi |
| *Could not buy an access card in 3 tries.* | Đóng các cửa sổ đang mở trong game, thử lại; hoặc tự mua thẻ |
| *…none is in the bag. Look at it before you start again.* | App đã bấm mua nhưng chưa thấy thẻ. Xem túi và SP Point trước khi chạy lại |
| *…no access card in the bag…* | Mua thẻ, hoặc bật **Buy one when the bag has none** |

Nếu vẫn lỗi, bấm **Copy report** ngay sau khi lỗi xảy ra rồi gửi nội dung đó đi. Báo cáo không chứa tên hay mã nhân vật.

Đường bay và cài đặt được lưu ở `%APPDATA%\AceTrainer`. Cập nhật app không làm mất chúng.
