# Khoá chủ Fernet: tạo, sao lưu, xoay và khôi phục

Áp dụng: ISO/IEC 27001:2022 A.8.24 (mật mã), A.8.13 (sao lưu). Tài sản TS08, rủi ro R17.

## 1. Khoá chủ là gì

- Tệp `master.key` chứa khoá Fernet (AES-128-CBC + HMAC-SHA256) dùng để mã hoá mọi bí mật
  trong CSDL: khoá API AI, token kênh, bí mật TOTP.
- Mặc định ở `keys/master.key`, **tách khỏi** `data/` (nơi có `eve.db`). Với Docker Compose là
  `deploy/volumes/keys/master.key`.
- Có CSDL mà không có khoá thì **không đọc được** bí mật. Mất khoá thì **mất toàn bộ bí mật**
  (phải nhập lại khoá API, token và cấp lại TOTP).

## 2. Tạo khoá (một lần khi cài)

```bash
docker compose run --rm eve-server eve keys init
```

Eve từ chối ghi đè nếu tệp đã tồn tại. Quyền tệp phải là `600`; Eve không khởi động nếu
nhóm hoặc người khác đọc được tệp.

## 3. Sao lưu khoá (bắt buộc ngay sau khi tạo)

| Nơi lưu | Cách làm | Vì sao |
|---|---|---|
| Trình quản lý mật khẩu (Bitwarden, KeePass) | Mở `master.key`, dán nội dung vào một mục "Eve master key" | Có mã hoá, có lịch sử, dễ khôi phục |
| Bản giấy hoặc USB cất riêng | In/ghi nội dung tệp | Ngoại tuyến, chống ransomware |

**Không** để khoá chung thư mục sao lưu với `data/` trên Synology hay đám mây. Nếu buộc
phải sao lưu cùng, hãy dùng rclone crypt với mật khẩu khác (EVE-035).

## 4. Xoay khoá (khi nghi lộ, hoặc định kỳ 12 tháng)

```bash
# 1. Sao lưu data/ và keys/ trước
# 2. Xoay: thêm khoá mới, mã hoá lại mọi bí mật và TOTP, rồi bỏ khoá cũ
docker compose run --rm eve-server eve keys rotate
# 3. Sao lưu lại khoá mới theo mục 3
```

Nếu bước 2 lỗi giữa chừng, tệp khoá vẫn giữ cả khoá cũ và mới nên dữ liệu không mất; sửa lỗi
rồi chạy lại.

Có thể xoay khi Eve đang chạy: server tự đọc lại tệp khoá khi tệp thay đổi, nên bí mật mới
được mã hoá bằng khoá mới và bí mật đã mã hoá lại vẫn đọc được mà không cần khởi động lại.
Để chắc chắn tuyệt đối (không có thao tác ghi bí mật nào chen giữa), dừng trước bằng
`docker compose stop eve-server`, xoay, rồi `docker compose start eve-server`.

## 5. Khôi phục

1. Dừng Eve: `docker compose down`.
2. Chép lại `data/` từ bản sao lưu và `master.key` từ nơi cất khoá (cùng thời điểm hoặc mới hơn).
3. `chmod 600 master.key`, chủ sở hữu UID 10001 (`chown 10001:10001`).
4. `docker compose up -d`. Kiểm tra đăng nhập được (TOTP giải mã đúng là khoá khớp).
