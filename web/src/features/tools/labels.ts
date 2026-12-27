// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// What the owner reads for Eve's own tools (QA2-10): the server's description is written for the
// Model, in English. A tool not listed here (MCP servers, plugins) shows its own name and description.
import type { ToolInfo } from '../mcp/api';

type Words = [name: string, line: string];

const LABELS: Record<string, { vi: Words; en: Words }> = {
  brain_read: {
    vi: ['Đọc ghi chú', 'Mở một ghi chú của bộ não để đọc.'],
    en: ['Read a note', 'Opens one note of the Brain to read it.'],
  },
  brain_search: {
    vi: ['Tìm trong ghi chú', 'Tìm ghi chú của bộ não đang mở theo tên, thẻ và nội dung.'],
    en: ['Search the notes', 'Searches the notes of the open Brain by title, tags and text.'],
  },
  document_create: {
    vi: ['Tạo Google Doc', 'Soạn văn bản rồi tạo Google Doc trong thư mục Eve của Google Drive. Mặc định ai có link chỉ xem được.'],
    en: ['Create a Google Doc', 'Writes a document and makes a Google Doc in the folder Eve of Google Drive. By default anyone with the link can only read it.'],
  },
  note_create: {
    vi: ['Tạo ghi chú', 'Tạo ghi chú mới, không ghi đè ghi chú đã có. Có Hoàn tác.'],
    en: ['Create a note', 'Adds a new note, never over an existing one. Can be undone.'],
  },
  note_update: {
    vi: ['Sửa ghi chú', 'Thay nội dung hoặc viết thêm vào cuối một ghi chú đã có.'],
    en: ['Change a note', 'Replaces the text of an existing note or adds to its end.'],
  },
  note_delete: {
    vi: ['Xoá ghi chú', 'Xoá một ghi chú, trừ các trang wiki và nguồn.'],
    en: ['Delete a note', 'Deletes one note, never a wiki page or a source.'],
  },
  task_create: {
    vi: ['Tạo việc', 'Thêm thẻ việc vào bảng Nhiệm vụ, kèm hạn và nhắc trước hạn.'],
    en: ['Create a task', 'Adds a card to the task board, with a due date and a reminder.'],
  },
  reminder_create: {
    vi: ['Đặt nhắc hẹn', 'Nhắc một lần vào giờ đã hẹn.'],
    en: ['Set a reminder', 'Reminds once at the time asked for.'],
  },
  skill_create: {
    vi: ['Tạo kỹ năng', 'Viết kỹ năng mới từ mô tả trong cuộc trò chuyện. Có Hoàn tác.'],
    en: ['Create a skill', 'Writes a new skill from what the chat describes. Can be undone.'],
  },
  eve_use_skill: {
    vi: ['Dùng kỹ năng', 'Nạp hướng dẫn của một kỹ năng đang bật rồi làm theo.'],
    en: ['Use a skill', 'Loads the instructions of a skill that is on and follows them.'],
  },
  eve_wiki: {
    vi: ['Tra wiki', 'Tìm và đọc các đoạn liên quan trong wiki và nguồn của bộ não.'],
    en: ['Look up the wiki', 'Finds and reads the matching parts of the wiki and sources.'],
  },
  wiki_write: {
    vi: ['Ghi trang wiki', 'Tạo hoặc cập nhật trang wiki và nguồn, không xoá trang nào. Có Hoàn tác.'],
    en: ['Write a wiki page', 'Creates or updates wiki pages and sources, deletes nothing. Can be undone.'],
  },
  eve_wiki_learn: {
    vi: ['Học từ web vào wiki', 'Đọc trang web rồi ghi điều học được vào wiki, kèm nguồn.'],
    en: ['Learn from the web', 'Reads web pages and writes what it learned to the wiki, with the source.'],
  },
  web_fetch: {
    vi: ['Đọc trang web', 'Lấy chữ của một trang web công khai. Địa chỉ nội bộ bị chặn.'],
    en: ['Read a web page', 'Gets the text of a public page. Internal addresses are blocked.'],
  },
  web_search: {
    vi: ['Tìm trên web', 'Tìm trên web, trả về tên trang, địa chỉ và đoạn trích.'],
    en: ['Search the web', 'Returns page titles, addresses and excerpts.'],
  },
  files_list: {
    vi: ['Xem thư mục trên máy chủ', 'Liệt kê tệp trong các thư mục được cho phép.'],
    en: ['List a server folder', 'Lists the files of the allowed folders.'],
  },
  files_read: {
    vi: ['Đọc tệp trên máy chủ', 'Đọc tệp văn bản trong các thư mục được cho phép.'],
    en: ['Read a server file', 'Reads text files of the allowed folders.'],
  },
  folder_list: {
    vi: ['Xem thư mục làm việc', 'Liệt kê tệp trong thư mục đã ghim của cuộc trò chuyện.'],
    en: ['List the working folder', "Lists the files of the chat's pinned folder."],
  },
  folder_read: {
    vi: ['Đọc tệp trong thư mục làm việc', 'Đọc tệp văn bản trong thư mục đã ghim của cuộc trò chuyện.'],
    en: ['Read a working file', "Reads a text file of the chat's pinned folder."],
  },
  folder_write: {
    vi: ['Ghi tệp trong thư mục làm việc', 'Tạo hoặc ghi đè tệp văn bản trong thư mục đã ghim, tối đa 1 MB. Có Hoàn tác.'],
    en: ['Write a working file', "Creates or replaces a text file of the chat's pinned folder, 1 MB at most. Can be undone."],
  },
  folder_edit: {
    vi: ['Sửa tệp trong thư mục làm việc', 'Thay một đoạn chữ trong tệp của thư mục đã ghim. Có Hoàn tác.'],
    en: ['Edit a working file', "Replaces one piece of text in a file of the chat's pinned folder. Can be undone."],
  },
  tool_result_get: {
    vi: ['Đọc tiếp kết quả dài', 'Đọc phần còn lại của một kết quả công cụ đã bị cắt vì quá dài.'],
    en: ['Read more of a long result', 'Reads the rest of a tool result that was cut for its length.'],
  },
  eve_agent_save: {
    vi: ['Tạo, sửa trợ lý', 'Tạo trợ lý mới hoặc đổi một trợ lý của bộ não. Có Hoàn tác.'],
    en: ['Create or change an assistant', 'Makes a new assistant of the Brain or changes one. Can be undone.'],
  },
  eve_workflow_save: {
    vi: ['Tạo, sửa quy trình', 'Tạo quy trình nhiều bước hoặc đổi một quy trình. Có Hoàn tác.'],
    en: ['Create or change a workflow', 'Makes a workflow of several steps or changes one. Can be undone.'],
  },
  eve_team: {
    vi: ['Quản lý Team', 'Lập nhóm trợ lý, đổi thành viên và giao việc cho nhóm khi được yêu cầu.'],
    en: ['Manage teams', 'Makes teams of assistants, changes members and gives them work when asked.'],
  },
  eve_loop_save: {
    vi: ['Tạo, sửa việc lặp', 'Lưu việc lặp lại sau mỗi khoảng thời gian. Việc mới ở trạng thái tắt.'],
    en: ['Create or change a loop', 'Saves work that repeats at an interval. A new loop is off.'],
  },
  eve_loop_list: {
    vi: ['Xem việc lặp', 'Liệt kê các việc lặp của bộ não và trạng thái của chúng.'],
    en: ['List the loops', 'Lists the recurring loops of the Brain and their state.'],
  },
  eve_loop_off: {
    vi: ['Tắt việc lặp', 'Tắt một việc lặp đang chạy.'],
    en: ['Turn a loop off', 'Switches one recurring loop off.'],
  },
  eve_goal: {
    vi: ['Đặt mục tiêu', 'Trợ lý nhận mục tiêu trong cuộc trò chuyện của mình rồi làm trong nền tới khi đạt tiêu chí.'],
    en: ['Set a goal', 'An assistant takes a goal in its own chat and works on it in the background until the criteria are met.'],
  },
  eve_checkback: {
    vi: ['Hẹn xem lại', 'Trợ lý tự hẹn giờ quay lại kiểm tra một việc.'],
    en: ['Check back later', 'An assistant sets a time to look at something again.'],
  },
  eve_submit_deliverable: {
    vi: ['Nộp sản phẩm', 'Trợ lý nộp sản phẩm đã viết cho mục tiêu để được kiểm theo tiêu chí.'],
    en: ['Hand in the result', 'An assistant hands its finished work to a goal, to be checked against the criteria.'],
  },
  eve_memory: {
    vi: ['Trí nhớ của Eve', 'Xem, ghi nhớ, sửa hoặc quên điều đã học khi được yêu cầu trong trò chuyện.'],
    en: ["Eve's memory", 'Shows, remembers, corrects or forgets what was learned when the chat asks for it.'],
  },
  eve_improve: {
    vi: ['Cải tiến Eve', 'Sửa trợ lý, kỹ năng, quy trình hoặc việc lặp khi được yêu cầu trong trò chuyện.'],
    en: ['Improve Eve', 'Changes an assistant, a skill, a workflow or a loop when the chat asks for it.'],
  },
  eve_notify: {
    vi: ['Chỉnh thông báo', 'Đổi loại tin nào được báo ở chuông, điện thoại và kênh nhắn tin.'],
    en: ['Adjust notifications', 'Changes which notices reach the bell, the phone and the messaging channels.'],
  },
  eve_plan: {
    vi: ['Lập danh sách bước', 'Ghi và cập nhật các bước của một việc dài ngay trong trò chuyện.'],
    en: ['Keep a step list', 'Writes and updates the steps of a long job in the chat.'],
  },
  eve_help: {
    vi: ['Hướng dẫn sử dụng Eve', 'Tra tài liệu hướng dẫn có sẵn để trả lời câu hỏi về Eve.'],
    en: ["Eve's user guide", 'Looks up the built-in guide to answer questions about Eve.'],
  },
  eve_generate_image: {
    vi: ['Vẽ ảnh', 'Tạo hoặc sửa ảnh bằng gói ChatGPT đã đăng nhập.'],
    en: ['Draw a picture', 'Makes or edits pictures with the signed-in ChatGPT plan.'],
  },
  eve_repo_read: {
    vi: ['Đọc mã trên GitHub', 'Đọc repository GitHub gắn vào cuộc trò chuyện, không sửa gì.'],
    en: ['Read GitHub code', 'Reads a GitHub repository attached to the chat, changes nothing.'],
  },
  eve_sandbox_run: {
    vi: ['Chạy lệnh trong hộp cát', 'Chạy tập lệnh ở nơi tách biệt, không có mạng và có giới hạn tài nguyên.'],
    en: ['Run in the sandbox', 'Runs scripts in an isolated place without network and with limited resources.'],
  },
  eve_audit_read: {
    vi: ['Đọc mã cần kiểm tra', 'Đọc bộ mã đã tải lên để kiểm tra bảo mật.'],
    en: ['Read the code to audit', 'Reads code uploaded for a security audit.'],
  },
  eve_audit_report: {
    vi: ['Báo cáo kiểm tra bảo mật', 'Tạo và ghi thư mục báo cáo của một lần kiểm tra bảo mật mã nguồn.'],
    en: ['Security audit report', 'Creates and fills the report folder of a code audit.'],
  },
  eve_audit_delegate: {
    vi: ['Chia việc kiểm tra bảo mật', 'Giao một phần việc kiểm tra mã cho tác nhân phụ chỉ đọc mã và dùng hộp cát.'],
    en: ['Share out the audit', 'Gives part of a code audit to a helper that can only read the code and use the sandbox.'],
  },
  eve_chatbot_judge: {
    vi: ['Xem Bộ phán xử của chatbot', 'Đọc quyết định trả lời hay im lặng trong nhóm chat và báo cáo tự rà soát.'],
    en: ["Read the chatbot's reply judge", 'Reads when the bot answered or stayed silent in groups, with the self-review report.'],
  },
  eve_chatbot_judge_tune: {
    vi: ['Chỉnh Bộ phán xử của chatbot', 'Đổi cách bot quyết định trả lời trong nhóm chat, sau khi bạn đồng ý.'],
    en: ["Tune the chatbot's reply judge", 'Changes how the bot decides to answer in groups, once you agree.'],
  },
};

/** The name and line shown for a tool; ``name`` is the server's own when there are no words for it. */
export function toolWords(tool: ToolInfo, language: string): { name: string; line: string; known: boolean } {
  const words = tool.source === 'builtin' && Object.hasOwn(LABELS, tool.name) ? LABELS[tool.name] : undefined;
  if (!words) return { name: tool.name, line: tool.description, known: false };
  const [name, line] = words[language.startsWith('en') ? 'en' : 'vi'];
  return { name, line, known: true };
}
