# Chatbot RAG tư vấn văn bản bằng Python

Chương trình này minh họa Retrieval-Augmented Generation (RAG): nạp tài liệu `.txt`, `.pdf` (kể cả PDF scan ảnh) và `.docx`, chia nhỏ văn bản, lập chỉ mục TF-IDF, truy xuất các đoạn liên quan và trả lời câu hỏi dựa trên tài liệu.

## Chạy nhanh

Chạy giao diện web trên Windows bằng cách mở `CHAY_RAG_WEB.bat`. Script sẽ tự tạo `.venv`, cài thư viện và mở server tại `http://127.0.0.1:8002`.

Tài khoản Admin mặc định là `admin` / `admin123`. Có thể đổi mật khẩu khởi tạo bằng biến môi trường `RAG_ADMIN_PASSWORD` trước lần chạy đầu tiên. Người dùng mới có thể đăng ký ngay trên màn hình đăng nhập.

Admin có quyền tải lên, lập chỉ mục và xóa tài liệu; người dùng thường chỉ có quyền hỏi đáp.

```powershell
python rag_chatbot.py build
python rag_chatbot.py ask "Điều kiện xét tốt nghiệp là gì?"
python rag_chatbot.py chat
```

Nếu Windows mở Microsoft Store hoặc báo không truy cập được `python.exe`, hãy cài Python từ https://www.python.org/downloads/ rồi tắt alias trong:

```text
Settings > Apps > Advanced app settings > App execution aliases > python.exe
```

## Thêm tài liệu

Đặt các file `.txt`, `.pdf` hoặc `.docx` vào thư mục `docs`, sau đó chạy lại:

```powershell
python rag_chatbot.py build
```

PDF có lớp văn bản sẽ được đọc trực tiếp. PDF scan không có lớp văn bản sẽ được chuyển thành ảnh và nhận dạng bằng RapidOCR. File Word `.docx` được đọc cả phần văn bản và nội dung bảng.

## Dùng mô hình sinh câu trả lời

Nếu muốn câu trả lời tự nhiên hơn, cài thư viện OpenAI và đặt khóa API:

```powershell
pip install openai
$env:OPENAI_API_KEY="your_api_key"
python rag_chatbot.py chat
```

Nếu không có khóa API, chương trình vẫn chạy ở chế độ trả lời trích xuất dựa trên các đoạn văn liên quan nhất.
