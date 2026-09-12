"""Giao diện web cho chatbot RAG tư vấn văn bản.

Chay: python web_app.py
Mo trinh duyet tai: http://127.0.0.1:8000
"""

from __future__ import annotations

import json
import hashlib
import mimetypes
import os
import re
import secrets
import sqlite3
import threading
import time
import argparse
from io import BytesIO
from email import policy
from email.parser import BytesParser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, unquote, urlparse

from rag_chatbot import SUPPORTED_EXTENSIONS, build_index, extract_docx_text, load_index, openai_answer, retrieve


ROOT_DIR = Path(__file__).resolve().parent
DOCS_DIR = ROOT_DIR / "docs"
INDEX_PATH = ROOT_DIR / "storage" / "index.json"
STATIC_DIR = ROOT_DIR / "static"
DATABASE_PATH = ROOT_DIR / "storage" / "users.db"
SESSION_COOKIE = "rag_session"
INDEX_CHUNK_SIZE = 180
INDEX_OVERLAP = 35
INDEX_LOCK = threading.Lock()

def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 120_000)
    return f"{salt.hex()}${digest.hex()}"

def verify_password(password: str, stored: str) -> bool:
    try:
        salt_hex, digest_hex = stored.split("$", 1)
        expected = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt_hex), 120_000)
        return secrets.compare_digest(expected.hex(), digest_hex)
    except (ValueError, TypeError):
        return False

def database() -> sqlite3.Connection:
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DATABASE_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, password TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'user', created_at TEXT DEFAULT CURRENT_TIMESTAMP)")
    connection.execute("CREATE TABLE IF NOT EXISTS sessions (token TEXT PRIMARY KEY, user_id INTEGER NOT NULL, expires_at INTEGER NOT NULL, FOREIGN KEY(user_id) REFERENCES users(id))")
    connection.commit()
    if connection.execute("SELECT 1 FROM users WHERE username = ?", ("admin",)).fetchone() is None:
        connection.execute("INSERT INTO users (username, password, role) VALUES (?, ?, 'admin')", ("admin", hash_password(os.getenv("RAG_ADMIN_PASSWORD", "admin123"))))
        connection.commit()
    return connection

class RAGWebHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/":
            return self.serve_file(STATIC_DIR / "index.html")
        if path == "/api/status":
            return self.send_json({**self.status_payload(), "user": self.current_user()})
        if path == "/api/documents":
            try:
                self.require_admin()
                return self.send_json({"documents": self.document_list()})
            except PermissionError as error:
                return self.send_json({"error": str(error)}, HTTPStatus.UNAUTHORIZED)
        document_view_prefix = "/api/documents/"
        if path.startswith(document_view_prefix) and path.endswith("/view"):
            try:
                self.require_admin()
                filename = unquote(path[len(document_view_prefix):-len("/view")])
                return self.view_document(filename)
            except PermissionError as error:
                return self.send_json({"error": str(error)}, HTTPStatus.UNAUTHORIZED)
            except ValueError as error:
                return self.send_json({"error": str(error)}, HTTPStatus.BAD_REQUEST)
        if path.startswith(document_view_prefix) and path.endswith("/preview"):
            try:
                self.require_admin()
                filename = unquote(path[len(document_view_prefix):-len("/preview")])
                return self.preview_document(filename)
            except PermissionError as error:
                return self.send_json({"error": str(error)}, HTTPStatus.UNAUTHORIZED)
            except ValueError as error:
                return self.send_json({"error": str(error)}, HTTPStatus.BAD_REQUEST)
        if path.startswith("/static/"):
            requested = (STATIC_DIR / path.removeprefix("/static/")).resolve()
            if STATIC_DIR.resolve() in requested.parents and requested.is_file():
                return self.serve_file(requested)
        self.send_error(HTTPStatus.NOT_FOUND, "Không tìm thấy trang")

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        try:
            if path == "/api/login":
                self.login()
            elif path == "/api/register":
                self.register()
            elif path == "/api/logout":
                self.logout()
            elif path == "/api/change-password":
                self.change_password()
            elif path == "/api/reset-password":
                self.reset_password()
            elif path == "/api/ask":
                self.answer_question(self.read_json())
            elif path == "/api/rebuild":
                self.require_admin()
                self.rebuild_index()
            elif path == "/api/upload":
                self.require_admin()
                self.upload_document()
            elif path == "/api/convert/pdf-to-word":
                self.require_admin()
                self.convert_pdf_to_word()
            else:
                self.send_error(HTTPStatus.NOT_FOUND, "Không tìm thấy API")
        except PermissionError as error:
            self.send_json({"error": str(error)}, HTTPStatus.UNAUTHORIZED)
        except ValueError as error:
            self.send_json({"error": str(error)}, HTTPStatus.BAD_REQUEST)
        except SystemExit as error:
            self.send_json({"error": str(error)}, HTTPStatus.BAD_REQUEST)
        except Exception as error:  # noqa: BLE001
            self.send_json({"error": f"Da xay ra loi: {error}"}, HTTPStatus.INTERNAL_SERVER_ERROR)

    def do_DELETE(self) -> None:
        prefix = "/api/documents/"
        path = urlparse(self.path).path
        try:
            if not path.startswith(prefix):
                self.send_error(HTTPStatus.NOT_FOUND, "Không tìm thấy API")
                return
            self.require_admin()
            self.delete_document(unquote(path[len(prefix):]))
        except PermissionError as error:
            self.send_json({"error": str(error)}, HTTPStatus.UNAUTHORIZED)
        except ValueError as error:
            self.send_json({"error": str(error)}, HTTPStatus.BAD_REQUEST)

    def login(self) -> None:
        data = self.read_json()
        username = str(data.get("username", "")).strip()
        password = str(data.get("password", ""))
        with database() as connection:
            user = connection.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
            if user is None or not verify_password(password, user["password"]):
                raise PermissionError("Sai tài khoản hoặc mật khẩu.")
            token = secrets.token_urlsafe(32)
            connection.execute("INSERT INTO sessions VALUES (?, ?, ?)", (token, user["id"], int(time.time()) + 86400))
            connection.commit()
        self.response_cookie = f"{SESSION_COOKIE}={token}; HttpOnly; SameSite=Lax; Path=/; Max-Age=86400"
        self.send_json({"message": "Đăng nhập thành công.", "user": {"username": user["username"], "role": user["role"]}})

    def register(self) -> None:
        data = self.read_json()
        username = str(data.get("username", "")).strip()
        password = str(data.get("password", ""))
        if not re.fullmatch(r"[A-Za-z0-9_.-]{3,40}", username) or len(password) < 6:
            raise ValueError("Tên tài khoản 3-40 ký tự và mật khẩu tối thiểu 6 ký tự.")
        try:
            with database() as connection:
                connection.execute("INSERT INTO users (username, password) VALUES (?, ?)", (username, hash_password(password)))
                connection.commit()
        except sqlite3.IntegrityError as error:
            raise ValueError("Tên tài khoản đã tồn tại.") from error
        self.send_json({"message": "Đăng ký thành công. Hãy đăng nhập."}, HTTPStatus.CREATED)

    def logout(self) -> None:
        token = self.cookie(SESSION_COOKIE)
        if token:
            with database() as connection:
                connection.execute("DELETE FROM sessions WHERE token = ?", (token,))
                connection.commit()
        self.response_cookie = f"{SESSION_COOKIE}=; HttpOnly; SameSite=Lax; Path=/; Max-Age=0"
        self.send_json({"message": "Đã đăng xuất."})

    def change_password(self) -> None:
        user = self.current_user()
        if not user:
            raise PermissionError("Vui lòng đăng nhập.")
        data = self.read_json()
        old_password, new_password = str(data.get("old_password", "")), str(data.get("new_password", ""))
        with database() as connection:
            record = connection.execute("SELECT password FROM users WHERE username = ?", (user["username"],)).fetchone()
            if not record or not verify_password(old_password, record["password"]):
                raise PermissionError("Mật khẩu hiện tại không đúng.")
            if len(new_password) < 6:
                raise ValueError("Mật khẩu mới tối thiểu 6 ký tự.")
            connection.execute("UPDATE users SET password = ? WHERE username = ?", (hash_password(new_password), user["username"]))
            connection.commit()
        self.send_json({"message": "Đã đổi mật khẩu."})

    def reset_password(self) -> None:
        data = self.read_json()
        username, new_password = str(data.get("username", "")).strip(), str(data.get("new_password", ""))
        if len(new_password) < 6:
            raise ValueError("Mật khẩu mới tối thiểu 6 ký tự.")
        with database() as connection:
            if connection.execute("SELECT 1 FROM users WHERE username = ?", (username,)).fetchone() is None:
                raise ValueError("Không tìm thấy tài khoản.")
            connection.execute("UPDATE users SET password = ? WHERE username = ?", (hash_password(new_password), username))
            connection.commit()
        self.send_json({"message": "Đã đặt lại mật khẩu. Hãy đăng nhập lại."})

    def current_user(self) -> dict | None:
        token = self.cookie(SESSION_COOKIE)
        if not token:
            return None
        with database() as connection:
            user = connection.execute("SELECT u.username, u.role FROM users u JOIN sessions s ON s.user_id = u.id WHERE s.token = ? AND s.expires_at > ?", (token, int(time.time()))).fetchone()
        return dict(user) if user else None

    def require_admin(self) -> None:
        user = self.current_user()
        if not user:
            raise PermissionError("Vui lòng đăng nhập.")
        if user["role"] != "admin":
            raise PermissionError("Chỉ quản trị viên mới có quyền thực hiện thao tác này.")

    def answer_question(self, data: dict) -> None:
        question = str(data.get("question", "")).strip()
        if not question:
            raise ValueError("Vui lòng nhập câu hỏi.")
        if len(question) > 800:
            raise ValueError("Câu hỏi tối đa 800 ký tự.")
        started = time.perf_counter()
        chunks = load_index(INDEX_PATH)
        contexts = retrieve(question, chunks, top_k=1)
        sources = [
            {"file": chunk.source, "score": round(score * 100), "preview": chunk.text[:420].strip()}
            for score, chunk in contexts
        ]
        self.send_json({"answer": openai_answer(question, contexts), "sources": sources, "response_time_ms": round((time.perf_counter() - started) * 1000)})

    def rebuild_index(self) -> None:
        build_index(DOCS_DIR, INDEX_PATH, chunk_size=INDEX_CHUNK_SIZE, overlap=INDEX_OVERLAP)
        self.send_json({"message": "Đã cập nhật kho tri thức.", **self.status_payload()})

    def ensure_current_index(self) -> None:
        with INDEX_LOCK:
            if not INDEX_PATH.exists():
                return
            try:
                payload = json.loads(INDEX_PATH.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                payload = {}
            if payload.get("chunk_size") != INDEX_CHUNK_SIZE or payload.get("overlap") != INDEX_OVERLAP:
                build_index(DOCS_DIR, INDEX_PATH, chunk_size=INDEX_CHUNK_SIZE, overlap=INDEX_OVERLAP)

    def upload_document(self) -> None:
        filename, content = self.read_multipart_file()
        if Path(filename).suffix.lower() not in SUPPORTED_EXTENSIONS:
            raise ValueError("Chỉ hỗ trợ file .txt, .pdf hoặc .docx.")
        if not content:
            raise ValueError("File tải lên đang rỗng.")
        safe_name = re.sub(r"[^A-Za-z0-9._ -]", "_", Path(filename).name).strip(". ")
        if not safe_name:
            raise ValueError("Tên file không hợp lệ.")
        DOCS_DIR.mkdir(parents=True, exist_ok=True)
        destination = self.unique_path(DOCS_DIR / safe_name)
        destination.write_bytes(content)
        try:
            build_index(DOCS_DIR, INDEX_PATH, chunk_size=INDEX_CHUNK_SIZE, overlap=INDEX_OVERLAP)
        except Exception:
            destination.unlink(missing_ok=True)
            raise
        self.send_json({"message": f"Đã thêm {destination.name} vào kho tri thức.", **self.status_payload()})

    def convert_pdf_to_word(self) -> None:
        filename, content = self.read_multipart_file()
        if Path(filename).suffix.lower() != ".pdf":
            raise ValueError("Vui lòng chọn một file PDF.")
        if not content:
            raise ValueError("File PDF đang rỗng.")
        try:
            import pymupdf
            from docx import Document
        except ImportError as error:
            raise RuntimeError("Thiếu thư viện chuyển PDF sang Word. Hãy chạy CHAY_RAG_WEB.bat.") from error
        source = pymupdf.open(stream=content, filetype="pdf")
        try:
            document = Document()
            document.add_heading(Path(filename).stem, level=1)
            for page_number, page in enumerate(source, start=1):
                text = page.get_text("text").strip()
                if text:
                    document.add_heading(f"Trang {page_number}", level=2)
                    for paragraph in text.split("\n"):
                        if paragraph.strip():
                            document.add_paragraph(paragraph.strip())
            output = BytesIO()
            document.save(output)
        finally:
            source.close()
        self.send_file(output.getvalue(), f"{Path(filename).stem}.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document")

    def delete_document(self, filename: str) -> None:
        if not filename or Path(filename).name != filename or Path(filename).suffix.lower() not in SUPPORTED_EXTENSIONS:
            raise ValueError("Tên tài liệu không hợp lệ.")
        target = DOCS_DIR / filename
        if not target.is_file():
            raise ValueError("Không tìm thấy tài liệu.")
        target.unlink()
        remaining = self.document_list()
        if remaining:
            build_index(DOCS_DIR, INDEX_PATH, chunk_size=INDEX_CHUNK_SIZE, overlap=INDEX_OVERLAP)
        else:
            INDEX_PATH.unlink(missing_ok=True)
        self.send_json({"message": f"Đã xóa {filename}.", **self.status_payload()})

    def view_document(self, filename: str) -> None:
        if not filename or Path(filename).name != filename or Path(filename).suffix.lower() not in SUPPORTED_EXTENSIONS:
            raise ValueError("Tên tài liệu không hợp lệ.")
        target = DOCS_DIR / filename
        if not target.is_file():
            raise ValueError("Không tìm thấy tài liệu.")
        content_type = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        body = target.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Disposition", f'inline; filename="{target.name}"')
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def preview_document(self, filename: str) -> None:
        if not filename or Path(filename).name != filename or Path(filename).suffix.lower() not in SUPPORTED_EXTENSIONS:
            raise ValueError("Tên tài liệu không hợp lệ.")
        target = DOCS_DIR / filename
        if not target.is_file():
            raise ValueError("Không tìm thấy tài liệu.")
        if target.suffix.lower() == ".txt":
            return self.send_json({"type": "text", "content": target.read_text(encoding="utf-8")})
        if target.suffix.lower() == ".docx":
            return self.send_json({"type": "text", "content": extract_docx_text(target)})
        self.send_json({"type": "pdf", "url": f"/api/documents/{quote(filename)}/view"})

    def document_list(self) -> list[dict]:
        if not DOCS_DIR.exists():
            return []
        documents = []
        for path in sorted(DOCS_DIR.rglob("*")):
            if not path.is_file() or path.suffix.lower() not in SUPPORTED_EXTENSIONS:
                continue
            file_stat = path.stat()
            documents.append({
                "name": str(path.relative_to(DOCS_DIR)),
                "size": file_stat.st_size,
                "uploaded_at": file_stat.st_mtime,
            })
        return documents

    def status_payload(self) -> dict:
        documents = self.document_list()
        chunk_count = 0
        if INDEX_PATH.exists():
            try:
                chunk_count = len(load_index(INDEX_PATH))
            except (json.JSONDecodeError, TypeError, KeyError):
                pass
        return {"documents": len(documents), "chunks": chunk_count, "ready": INDEX_PATH.exists()}

    def read_json(self) -> dict:
        content_length = int(self.headers.get("Content-Length", "0"))
        if content_length > 10_000:
            raise ValueError("Dữ liệu gửi lên quá lớn.")
        try:
            return json.loads(self.rfile.read(content_length).decode("utf-8"))
        except json.JSONDecodeError as error:
            raise ValueError("Dữ liệu gửi lên không hợp lệ.") from error

    def read_multipart_file(self) -> tuple[str, bytes]:
        content_type = self.headers.get("Content-Type", "")
        content_length = int(self.headers.get("Content-Length", "0"))
        if not content_type.startswith("multipart/form-data"):
            raise ValueError("Dữ liệu tải lên không hợp lệ.")
        if not 0 < content_length <= 25 * 1024 * 1024:
            raise ValueError("File phai nho hon 25 MB.")
        raw = self.rfile.read(content_length)
        message = BytesParser(policy=policy.default).parsebytes(
            f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode() + raw
        )
        for part in message.iter_attachments():
            filename = part.get_filename()
            if filename:
                return filename, part.get_payload(decode=True) or b""
        raise ValueError("Không tìm thấy file trong dữ liệu tải lên.")

    def cookie(self, name: str) -> str | None:
        for item in self.headers.get("Cookie", "").split(";"):
            key, _, value = item.strip().partition("=")
            if key == name:
                return value
        return None

    @staticmethod
    def unique_path(path: Path) -> Path:
        if not path.exists():
            return path
        for number in range(2, 1_000):
            candidate = path.with_stem(f"{path.stem}_{number}")
            if not candidate.exists():
                return candidate
        raise ValueError("Không thể tạo tên file mới.")

    def send_json(self, payload: dict, status: HTTPStatus = HTTPStatus.OK) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        if hasattr(self, "response_cookie"):
            self.send_header("Set-Cookie", self.response_cookie)
            del self.response_cookie
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_error(self, code: int | HTTPStatus, message: str | None = None, explain: str | None = None) -> None:
        """Trả lỗi UTF-8 thay vì để http.server mã hóa thông báo bằng latin-1."""
        status = HTTPStatus(code)
        self.send_json({"error": message or status.phrase}, status)

    def send_file(self, body: bytes, filename: str, content_type: str) -> None:
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def serve_file(self, file_path: Path) -> None:
        body = file_path.read_bytes()
        content_type = mimetypes.guess_type(file_path.name)[0] or "application/octet-stream"
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", f"{content_type}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        print(f"[web] {self.address_string()} - {format % args}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Web chatbot RAG")
    parser.add_argument("--port", type=int, default=8000, help="Cong web can su dung")
    args = parser.parse_args()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), RAGWebHandler)
    print(f"Chatbot RAG đang chạy tại http://127.0.0.1:{args.port}")
    print("Nhan Ctrl+C de dung may chu.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nDa dung may chu.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
