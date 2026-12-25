<!-- SPDX-License-Identifier: MIT -->
# Code signing policy

*Bản tiếng Việt ở phần dưới.*

**Status:** EveBrain for Windows is not code signed yet. The project is applying to the SignPath
Foundation. Until that is approved, Windows warns about the setup or blocks it, and the release notes
say so.

Once approved: free code signing provided by [SignPath.io](https://signpath.io), certificate by
[SignPath Foundation](https://signpath.org).

## Team roles

| Role | Who |
|---|---|
| Authors and committers | [Ngô Thành Trung](https://github.com/trungnt-1987) |
| Reviewer | [Ngô Thành Trung](https://github.com/trungnt-1987) |
| Approver of every signing request | [Ngô Thành Trung](https://github.com/trungnt-1987) |

Parts of the code are written with the help of an AI assistant (Claude). It works on branches of its
own; nothing is merged, tagged or released without the owner's explicit order, and release tags are signed
with a key only the owner has. Contributions from others are reviewed before they are merged. Everyone with
one of these roles must use multi-factor authentication on GitHub and on SignPath.

## What is signed, and how it is built

- Only files built from this repository: the setup programs (`EveBrain-Setup.exe`,
  `EveBrain-Setup-Web.exe`), the uninstaller and the project's own programs inside them.
- They are built on GitHub Actions by `.github/workflows/windows-release.yml`, from a release tag
  signed with the owner's key. Nothing built on a personal computer is signed or released.
- Every release is approved by hand before it is signed.
- Programs of other projects inside the setup are unmodified, checked against a pinned SHA-256 and
  listed in [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md). They are not signed as if they were ours.

## Privacy

This program sends nothing to its author. It contacts other systems only when the person who installed
or operates it asks for that, except for the check for a new version on GitHub and the first download
of Claude Code from PyPI, which can be left out, and of the Microsoft Edge WebView2 Runtime from
Microsoft when Windows does not have it. Details: [PRIVACY.md](PRIVACY.md).

## Removing the program

**Settings > Apps > Installed apps > EveBrain > Uninstall.** The data folder stays, so nothing is lost by
mistake; it can be deleted by hand.

## Reporting a problem

Report a suspicious signed file or a vulnerability in private as described in [SECURITY.md](../SECURITY.md).

---

# Chính sách ký mã

**Trạng thái:** EveBrain cho Windows chưa được ký mã. Dự án đang chuẩn bị nộp đơn tới SignPath Foundation.
Trước khi được duyệt, Windows cảnh báo hoặc chặn bộ cài; ghi chú phát hành nêu rõ điều này.

Khi được duyệt: ký mã miễn phí do [SignPath.io](https://signpath.io) cung cấp, chứng chỉ của
[SignPath Foundation](https://signpath.org).

- **Vai trò:** Ngô Thành Trung là tác giả, người duyệt mã và người duyệt từng lần ký. Một phần mã được viết
  với sự hỗ trợ của trợ lý AI (Claude) trên nhánh riêng; không gộp mã, gắn tag hay phát hành khi chưa có lệnh
  của chủ dự án, tag phát hành ký bằng khoá chỉ chủ dự án có. Người giữ các vai trò này phải bật xác thực
  nhiều lớp trên GitHub và SignPath.
- **Chỉ ký tệp tạo từ kho mã này**, trên GitHub Actions, từ tag phát hành do chủ dự án ký. Phần mềm của dự án
  khác đi kèm được giữ nguyên, kiểm SHA-256, không ký như của mình.
- **Quyền riêng tư:** phần mềm không gửi gì cho tác giả. Xem [PRIVACY.md](PRIVACY.md).
- **Gỡ cài đặt:** **Settings > Apps > Installed apps > EveBrain > Uninstall**. Thư mục dữ liệu được giữ lại.
