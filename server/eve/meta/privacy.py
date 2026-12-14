# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The public page a Meta app has to name as its privacy policy (v0.1.3).

The same fixed text on every install: it names no owner, no Page and no version, because
anybody can open it.
"""

from __future__ import annotations

PRIVACY_HTML = """<!doctype html>
<html lang="vi">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<title>Quyền riêng tư / Privacy</title>
<style>
:root { color-scheme: light dark; }
body { max-width: 44rem; margin: 0 auto; padding: 2rem 1rem; font: 1rem/1.6 system-ui, sans-serif; }
h1 { font-size: 1.5rem; } h2 { font-size: 1.1rem; margin-top: 1.5rem; }
</style>
</head>
<body>
<main>
<h1>Quyền riêng tư</h1>
<p>Trang này dành cho người nhắn tin hoặc bình luận tới một Trang Facebook, tài khoản Instagram
hoặc Threads có dùng trợ lý Eve. Eve chạy trên máy chủ riêng của chủ Trang.</p>
<h2>Thông tin được nhận</h2>
<p>Tên hiển thị, nội dung tin nhắn hoặc bình luận, loại tệp đính kèm và thời điểm gửi, do Facebook,
Instagram hoặc Threads chuyển tới khi có người liên hệ với Trang.</p>
<h2>Dùng để làm gì</h2>
<p>Chỉ để trả lời và để người phụ trách Trang xem lại cuộc trò chuyện. Nội dung có thể được gửi tới
dịch vụ AI do chủ Trang chọn để soạn câu trả lời. Thông tin không được bán và không dùng cho quảng
cáo.</p>
<h2>Lưu ở đâu</h2>
<p>Trên máy chủ của chủ Trang. Nội dung cuộc trò chuyện được mã hoá khi lưu.</p>
<h2>Yêu cầu xoá</h2>
<p>Nhắn cho Trang: "Xoá dữ liệu của tôi". Người phụ trách Trang sẽ xoá cuộc trò chuyện khỏi Eve.
Nội dung trên Messenger, Instagram và Threads do Meta quản lý và được xoá trong ứng dụng đó.</p>
<hr>
<div lang="en">
<h1>Privacy</h1>
<p>This page is for people who message or comment on a Facebook Page, an Instagram account or a
Threads account that uses the Eve assistant. Eve runs on the Page owner's own server.</p>
<h2>What is received</h2>
<p>The display name, the words of the message or comment, the kind of any attachment and the time,
as sent by Facebook, Instagram or Threads when somebody contacts the Page.</p>
<h2>What it is used for</h2>
<p>Only to answer, and to let the people who run the Page read the conversation again. The words may
be sent to the AI service the Page owner chose, to write the answer. Nothing is sold or used for
advertising.</p>
<h2>Where it is kept</h2>
<p>On the Page owner's server. Conversations are encrypted at rest.</p>
<h2>Asking for deletion</h2>
<p>Send the Page the message "Delete my data". The people who run the Page will delete the
conversation from Eve. What is inside Messenger, Instagram and Threads is managed by Meta and
deleted in those apps.</p>
</div>
</main>
</body>
</html>
"""
