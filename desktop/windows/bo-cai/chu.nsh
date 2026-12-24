; SPDX-License-Identifier: MIT
; Copyright 2026 Ngô Thành Trung and Eve One contributors
; Every sentence of the setup in both languages. They are variables, not LangStrings, because the
; language changes while a page is open: Words fills them again and the page is written anew.

!macro W Name Vi En
  !ifndef Declared_${Name}
    !define Declared_${Name}
    Var W_${Name}
  !endif
!macroend
!macro WordList
  !insertmacro W Next "Tiếp tục" "Next"
  !insertmacro W Back "Quay lại" "Back"
  !insertmacro W Cancel "Huỷ" "Cancel"
  !insertmacro W Install "Cài đặt" "Install"
  !insertmacro W Update "Cập nhật" "Update"
  !insertmacro W Close "Hoàn tất" "Finish"
  !insertmacro W Browse "Chọn..." "Browse..."

  !insertmacro W Version "Phiên bản ${VERSION} cho Windows 10 và 11" "Version ${VERSION} for Windows 10 and 11"
  !insertmacro W Intro "Trợ lý AI chạy ngay trên máy này: trò chuyện, ghi nhớ, nhắc hẹn và làm việc theo lịch. Dữ liệu nằm trên máy này." "An AI assistant that runs on this computer: chat, memory, reminders and scheduled work. Your data stays on your computer."
  !insertmacro W NewTerms "Phiên bản này có điều khoản mới. Đọc và đánh dấu đồng ý để cập nhật. Bấm Huỷ thì bản đang dùng vẫn chạy bình thường." "This version has new terms. Read them and tick the box to update. If you cancel, the version you have works as before."
  !insertmacro W Agree "Tôi đã đọc và đồng ý với điều khoản sử dụng và miễn trừ trách nhiệm" "I have read and agree to the terms of use and the disclaimer"
  !insertmacro W By "Phát triển bởi ${AUTHOR}" "Developed by ${AUTHOR}"

  !insertmacro W Where "Chọn nơi lưu" "Choose where to keep files"
  !insertmacro W WhereSub "Giữ nguyên hai thư mục dưới đây nếu chưa cần đổi." "Keep the two folders below unless you need others."
  !insertmacro W Program "Thư mục phần mềm" "Program folder"
  !insertmacro W Data "Thư mục dữ liệu" "Data folder"
  !insertmacro W DataHelp "Chứa hội thoại, ghi chú, tệp và bản sao lưu. Được giữ lại khi cập nhật hoặc gỡ EveBrain." "Holds chats, notes, files and backups. It stays when EveBrain is updated or removed."
  !insertmacro W DataFixed "Dữ liệu đang có nằm ở đây nên được giữ nguyên. Muốn chuyển chỗ thì xem hướng dẫn trên trang tải về." "Your data is already here, so it stays. The guide on the download page explains how to move it."
  !insertmacro W Shortcut "Tạo biểu tượng ngoài màn hình nền" "Create a desktop shortcut"
  !insertmacro W Claude "Tải kèm Claude Code (cho tài khoản Claude Pro, Max), khoảng 160 MB. Eve tự tải khi mở lần đầu" "Include Claude Code (for Claude Pro and Max accounts), about 160 MB. Eve gets it at its first start"
  !insertmacro W PickProgram "Chọn nơi đặt phần mềm EveBrain" "Choose where to put the EveBrain program"
  !insertmacro W PickData "Chọn nơi lưu dữ liệu của EveBrain" "Choose where EveBrain keeps its data"
  !insertmacro W Needs "Cần khoảng $NeedText GB, ổ $3 còn trống $4 GB." "Needs about $NeedText GB, drive $3 has $4 GB free."

  !insertmacro W Working "Đang cài EveBrain" "Installing EveBrain"
  !insertmacro W WorkingSub "Việc này mất vài phút. Vẫn dùng máy bình thường trong lúc chờ." "This takes a few minutes. You can keep using the computer."
  !insertmacro W Unpacking "Đang chép phần mềm" "Copying the program"
  !insertmacro W Closing "Đang chờ EveBrain bản cũ đóng lại" "Waiting for the old EveBrain to close"
  !insertmacro W Finishing "Đang hoàn tất" "Finishing"

  !insertmacro W Done "Đã cài xong EveBrain" "EveBrain is installed"
  !insertmacro W Steps "Bắt đầu với ba bước:$\r$\n$\r$\n1. Mở EveBrain, đặt tên gọi và chọn múi giờ.$\r$\n2. Kết nối một Model: API key, Claude Code hoặc Ollama trên máy. Có thể để sau.$\r$\n3. Chọn EveBrain có chạy cùng Windows hay không." "Three steps to begin:$\r$\n$\r$\n1. Open EveBrain, enter your name and pick the time zone.$\r$\n2. Connect a Model: an API key, Claude Code or Ollama on this computer. This can wait.$\r$\n3. Choose whether EveBrain starts with Windows."
  !insertmacro W Later "Mở lại sau này: bấm Start rồi gõ EveBrain. Đóng cửa sổ thì EveBrain nằm ở khay cạnh đồng hồ." "To open it later, press Start and type EveBrain. When its window is closed, EveBrain sits next to the clock."
  !insertmacro W DataIs "Dữ liệu nằm ở:" "Your data is in:"
  !insertmacro W Run "Mở EveBrain ngay" "Open EveBrain now"

  !insertmacro W NoWindows "EveBrain cần Windows 10 bản 22H2 hoặc Windows 11, loại 64 bit (x64)." "EveBrain needs Windows 10 version 22H2 or Windows 11, 64-bit (x64)."
  !insertmacro W Twice "Một bộ cài EveBrain khác đang chạy." "Another EveBrain setup is running."
  !insertmacro W NotAbsolute "Nhập đường dẫn đầy đủ, ví dụ D:\EveBrain." "Enter a full path, for example D:\EveBrain."
  !insertmacro W NotDisk "Chọn thư mục trên ổ đĩa gắn trong máy và định dạng NTFS. EveBrain không giữ an toàn được tệp ở ổ mạng, USB hoặc ổ FAT." "Choose a folder on a disk inside this computer, formatted as NTFS. EveBrain cannot protect files on network, USB or FAT drives."
  !insertmacro W TooLong "Đường dẫn này quá dài. Chọn thư mục ngắn hơn." "This path is too long. Choose a shorter one."
  !insertmacro W NotOurs "Thư mục này đã có tệp khác. Chọn thư mục trống hoặc thư mục mới." "This folder already holds other files. Choose an empty or a new folder."
  !insertmacro W OtherUser "Thư mục này thuộc về một tài khoản Windows khác hoặc là một liên kết. Chọn thư mục khác." "This folder belongs to another Windows account or is a link. Choose another folder."
  !insertmacro W NoDrive "Không thấy ổ $3. Gắn lại ổ đó hoặc chọn thư mục trên ổ khác." "Drive $3 is not there. Connect it or choose a folder on another drive."
  !insertmacro W OpenAbove "Tài khoản Windows khác trên máy này có thể đổi tên hoặc thay thư mục chứa nơi vừa chọn. Nơi an toàn hơn là một thư mục mới ngay trong ổ đĩa, ví dụ $3\EveBrain.$\r$\n$\r$\nVẫn dùng nơi này?" "Other Windows accounts on this computer could rename or replace the folder that holds the place you chose. A new folder directly on the disk is safer, for example $3\EveBrain.$\r$\n$\r$\nUse this place anyway?"
  !insertmacro W NoRight "Windows không cho ghi vào thư mục này. Chọn thư mục khác." "Windows does not let this account write there. Choose another folder."
  !insertmacro W InOld "Thư mục này nằm trong EveBrain đang có. Giữ nguyên chỗ cũ hoặc chọn thư mục khác." "This folder is inside the EveBrain you already have. Keep the place of before or choose another folder."
  !insertmacro W Inside "Thư mục dữ liệu và thư mục phần mềm không được nằm trong nhau, vì mỗi lần cập nhật sẽ thay toàn bộ thư mục phần mềm." "The data folder and the program folder must not be inside each other, because every update replaces the whole program folder."
  !insertmacro W OneDrive "Không đặt dữ liệu trong OneDrive: tệp đang mở mà bị đồng bộ thì có thể hỏng. Chọn thư mục khác." "Do not keep the data in OneDrive: files that are synced while in use can be damaged. Choose another folder."
  !insertmacro W NoRoom "Ổ đĩa không đủ chỗ trống. Cần khoảng $NeedText GB." "There is not enough room on the disk. About $NeedText GB are needed."
  !insertmacro W NoRoomData "Ổ $3 chứa thư mục dữ liệu sắp đầy. EveBrain cần ít nhất 1,5 GB trống ở đó." "Drive $3 with the data folder is nearly full. EveBrain needs at least 1.5 GB there."
  !insertmacro W StillOpen "EveBrain hoặc một tệp của nó đang mở. Đóng EveBrain rồi thử lại." "EveBrain or one of its files is still open. Close EveBrain, then try again."
  !insertmacro W Failed "Chưa cài được. Bản đang có và dữ liệu vẫn còn nguyên." "The installation did not work. What was there before and the data are untouched."

  !insertmacro W UnNotHere "Thư mục này không phải nơi EveBrain đang được cài, nên không có gì bị xoá. Gỡ EveBrain từ Settings > Apps > Installed apps." "EveBrain is not installed in this folder, so nothing was removed. Remove EveBrain from Settings > Apps > Installed apps."
  !insertmacro W UnTitle "Gỡ EveBrain khỏi máy này" "Remove EveBrain from this computer"
  !insertmacro W UnText "Phần mềm và biểu tượng sẽ bị xoá. Dữ liệu được giữ lại để dùng khi cài lại. Muốn xoá hết thì tự xoá thư mục này sau khi gỡ:" "The program and its shortcuts are removed. The data stays for the next installation. To erase it too, delete this folder yourself afterwards:"
  !insertmacro W Remove "Gỡ" "Remove"
  !insertmacro W Removing "Đang gỡ EveBrain" "Removing EveBrain"
  !insertmacro W Removed "Đã gỡ EveBrain" "EveBrain was removed"
  !insertmacro W RemovedText "Dữ liệu vẫn còn ở:" "The data is still in:"
!macroend

!insertmacro WordList
!macroundef W
!macro W Name Vi En
  ${If} $Lang == "en"
    StrCpy $W_${Name} "${En}"
  ${Else}
    StrCpy $W_${Name} "${Vi}"
  ${EndIf}
!macroend
!macro WordsFunction Un
  Function ${Un}Words
    !insertmacro WordList
  FunctionEnd
!macroend
