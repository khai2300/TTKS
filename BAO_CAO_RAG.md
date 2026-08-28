# Nghiên cứu ứng dụng RAG trong chatbot tư vấn văn bản

## 1. Mục tiêu

Retrieval-Augmented Generation (RAG) giúp chatbot trả lời dựa trên kho văn bản riêng thay vì chỉ dựa vào kiến thức có sẵn của mô hình. Với bài toán tư vấn văn bản, RAG phù hợp cho các tài liệu như quy chế, hướng dẫn, chính sách, hợp đồng, quy trình nội bộ hoặc tài liệu pháp lý.

## 2. Quy trình RAG

1. Thu thập tài liệu: đưa các file `.txt` vào thư mục `docs`.
2. Tiền xử lý: đọc văn bản, tách từ, loại bỏ từ dừng phổ biến.
3. Chia đoạn: cắt tài liệu thành các đoạn nhỏ có chồng lặp để tránh mất ngữ cảnh.
4. Lập chỉ mục: biểu diễn mỗi đoạn bằng vector TF-IDF và lưu vào `storage/index.json`.
5. Truy xuất: khi người dùng hỏi, chương trình vector hóa câu hỏi và tìm các đoạn liên quan nhất.
6. Sinh câu trả lời: nếu có OpenAI API, mô hình sẽ tổng hợp câu trả lời từ ngữ cảnh; nếu không, chương trình trả lời bằng các đoạn trích liên quan nhất.

## 3. Ưu điểm

- Dễ cập nhật tri thức: chỉ cần thêm tài liệu và chạy lại lệnh build.
- Giảm bịa đặt: câu trả lời bị ràng buộc bởi nội dung truy xuất được.
- Có thể dẫn nguồn: mỗi đoạn trả lời kèm tên file tài liệu.
- Phù hợp với dữ liệu nội bộ mà mô hình ngôn ngữ không biết sẵn.

## 4. Hạn chế

- Chất lượng phụ thuộc vào tài liệu đầu vào và cách chia đoạn.
- TF-IDF là cách truy xuất đơn giản, chưa hiểu ngữ nghĩa sâu như embedding vector.
- Nếu tài liệu mâu thuẫn hoặc thiếu thông tin, chatbot cần nói rõ là chưa đủ dữ kiện.

## 5. Hướng phát triển

- Thay TF-IDF bằng embedding và cơ sở dữ liệu vector như FAISS, Chroma hoặc Qdrant.
- Hỗ trợ `.pdf` (kể cả bản scan ảnh) và `.docx` bên cạnh `.txt`.
- Thêm giao diện web bằng Streamlit hoặc FastAPI.
- Lưu lịch sử hội thoại và cho phép người dùng đánh giá câu trả lời.
- Bổ sung kiểm soát quyền truy cập nếu tài liệu có nội dung nhạy cảm.
