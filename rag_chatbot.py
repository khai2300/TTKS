import argparse
import json
import math
import os
import re
import sys
import unicodedata
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Tuple

import pymupdf
from pypdf import PdfReader
from rapidocr_onnxruntime import RapidOCR


if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


WORD_RE = re.compile(r"[\wÀ-ỹ]+", re.UNICODE)


VI_STOPWORDS = {
    "a", "ai", "anh", "ba", "bằng", "bị", "biết", "bởi", "các", "cái", "cần",
    "càng", "có", "còn", "của", "cùng", "cũng", "đã", "đang", "đâu", "đây",
    "để", "đến", "đi", "đó", "được", "em", "gì", "hay", "hơn", "khi",
    "không", "là", "lại", "làm", "lên", "mà", "một", "này", "nên", "nếu",
    "người", "như", "những", "ở", "phải", "qua", "ra", "rằng", "rất",
    "sẽ", "sau", "theo", "thì", "trên", "trong", "từ", "và", "vào", "về",
    "vì", "với",
}


_ocr_engine: RapidOCR | None = None
SUPPORTED_EXTENSIONS = {".txt", ".pdf", ".docx"}


@dataclass
class Chunk:
    id: int
    source: str
    text: str
    tokens: List[str]
    vector: Dict[str, float]


def normalize_search_text(text: str) -> str:
    normalized = unicodedata.normalize("NFD", text.lower())
    return "".join(
        character for character in normalized
        if unicodedata.category(character) != "Mn"
    ).replace("đ", "d")


NORMALIZED_STOPWORDS = {normalize_search_text(word) for word in VI_STOPWORDS}


def tokenize(text: str) -> List[str]:
    normalized = normalize_search_text(text)
    return [
        token
        for token in WORD_RE.findall(normalized)
        if len(token) > 1 and token not in NORMALIZED_STOPWORDS
    ]


def read_document_files(docs_dir: Path) -> Iterable[Tuple[str, str]]:
    """Đọc .txt, PDF (kể cả bản scan) và Word .docx."""
    for path in sorted(docs_dir.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in SUPPORTED_EXTENSIONS:
            continue
        extension = path.suffix.lower()
        if extension == ".txt":
            content = path.read_text(encoding="utf-8")
        elif extension == ".pdf":
            content = extract_pdf_text(path)
        else:
            content = extract_docx_text(path)
        if content.strip():
            yield str(path.relative_to(docs_dir)), content


def extract_docx_text(path: Path) -> str:
    """Trích xuất đoạn văn và bảng trong tài liệu Word."""
    try:
        from docx import Document
    except ImportError as error:
        raise RuntimeError(
            "Can cai python-docx de doc file Word. Hay chay: pip install -r requirements.txt"
        ) from error

    document = Document(path)
    sections = [paragraph.text.strip() for paragraph in document.paragraphs if paragraph.text.strip()]
    for table in document.tables:
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells]
            if any(cells):
                sections.append(" | ".join(cells))
    return "\n".join(sections)


def extract_pdf_text(path: Path) -> str:
    """Đọc lớp văn bản, sau đó dùng OCR nếu PDF là bản scan."""
    document = pymupdf.open(path)
    try:
        text = "\n".join(page.get_text("text") or "" for page in document)
    finally:
        document.close()
    if text.strip():
        return text

    text = "\n".join(page.extract_text() or "" for page in PdfReader(path).pages)
    if text.strip():
        return text

    global _ocr_engine
    if _ocr_engine is None:
        _ocr_engine = RapidOCR()

    extracted_pages = []
    document = pymupdf.open(path)
    try:
        for page in document:
            image = page.get_pixmap(matrix=pymupdf.Matrix(2, 2), alpha=False).tobytes("png")
            result, _ = _ocr_engine(image)
            page_text = "\n".join(item[1] for item in (result or []))
            if page_text.strip():
                extracted_pages.append(page_text)
    finally:
        document.close()
    return "\n".join(extracted_pages)


def split_into_chunks(text: str, chunk_size: int = 450, overlap: int = 90) -> List[str]:
    words = text.split()
    if not words:
        return []

    chunks = []
    start = 0
    while start < len(words):
        end = min(start + chunk_size, len(words))
        chunks.append(" ".join(words[start:end]))
        if end == len(words):
            break
        start = max(0, end - overlap)
    return chunks


def term_frequency(tokens: List[str]) -> Dict[str, float]:
    counts: Dict[str, int] = {}
    for token in tokens:
        counts[token] = counts.get(token, 0) + 1
    total = max(1, len(tokens))
    return {token: count / total for token, count in counts.items()}


def build_index(docs_dir: Path, index_path: Path, chunk_size: int, overlap: int) -> None:
    raw_chunks = []
    for source, content in read_document_files(docs_dir):
        for chunk_text in split_into_chunks(content, chunk_size, overlap):
            tokens = tokenize(chunk_text)
            if tokens:
                raw_chunks.append((source, chunk_text, tokens))

    if not raw_chunks:
        raise SystemExit(
            f"Không tìm thấy nội dung .txt, .pdf hoặc .docx trong thư mục: {docs_dir}"
        )

    doc_freq: Dict[str, int] = {}
    for _, _, tokens in raw_chunks:
        for token in set(tokens):
            doc_freq[token] = doc_freq.get(token, 0) + 1

    total_docs = len(raw_chunks)
    chunks: List[Chunk] = []
    for chunk_id, (source, text, tokens) in enumerate(raw_chunks, start=1):
        tf = term_frequency(tokens)
        vector = {
            token: weight * math.log((1 + total_docs) / (1 + doc_freq[token])) + 1
            for token, weight in tf.items()
        }
        chunks.append(Chunk(chunk_id, source, text, tokens, vector))

    payload = {
        "chunk_size": chunk_size,
        "overlap": overlap,
        "chunks": [asdict(chunk) for chunk in chunks],
    }
    index_path.parent.mkdir(parents=True, exist_ok=True)
    index_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Đã tạo chỉ mục: {index_path} ({len(chunks)} đoạn)")


def load_index(index_path: Path) -> List[Chunk]:
    if not index_path.exists():
        raise SystemExit(
            f"Chưa có file chỉ mục {index_path}. Hãy chạy: python rag_chatbot.py build"
        )
    payload = json.loads(index_path.read_text(encoding="utf-8"))
    return [Chunk(**item) for item in payload["chunks"]]


def cosine_similarity(left: Dict[str, float], right: Dict[str, float]) -> float:
    common = set(left) & set(right)
    dot = sum(left[token] * right[token] for token in common)
    left_norm = math.sqrt(sum(value * value for value in left.values()))
    right_norm = math.sqrt(sum(value * value for value in right.values()))
    if left_norm == 0 or right_norm == 0:
        return 0.0
    return dot / (left_norm * right_norm)


def query_vector(question: str, chunks: List[Chunk]) -> Dict[str, float]:
    tokens = tokenize(question)
    tf = term_frequency(tokens)
    total_docs = len(chunks)
    doc_freq: Dict[str, int] = {}
    for chunk in chunks:
        for token in set(chunk.tokens):
            doc_freq[token] = doc_freq.get(token, 0) + 1
    return {
        token: weight * math.log((1 + total_docs) / (1 + doc_freq.get(token, 0))) + 1
        for token, weight in tf.items()
    }


def retrieve(question: str, chunks: List[Chunk], top_k: int) -> List[Tuple[float, Chunk]]:
    q_vector = query_vector(question, chunks)
    question_tokens = set(tokenize(question))
    scored = [
        (
            cosine_similarity(q_vector, chunk.vector)
            + 0.35 * len(question_tokens & set(chunk.tokens)) / max(1, len(question_tokens)),
            chunk,
        )
        for chunk in chunks
    ]
    scored = [(score, chunk) for score, chunk in scored if score > 0]
    if not scored:
        return []

    scored.sort(key=lambda item: item[0], reverse=True)
    best_score = scored[0][0]
    best_source = scored[0][1].source
    source_scores = [item for item in scored if item[1].source == best_source]
    minimum_score = max(0.18, best_score * 0.65)
    return [item for item in source_scores if item[0] >= minimum_score][:1]


def fallback_answer(question: str, contexts: List[Tuple[float, Chunk]]) -> str:
    if not contexts:
        return (
            "Tôi chưa tìm thấy thông tin phù hợp trong kho văn bản. "
            "Bạn có thể bổ sung tài liệu .txt, .pdf hoặc .docx và cập nhật kho tri thức."
        )

    question_tokens = set(tokenize(question))
    candidates = []
    for context_rank, (_, chunk) in enumerate(contexts):
        sentences = re.split(r"(?<=[.!?;:])\s+", chunk.text.strip().replace("\n", " "))
        for sentence_rank, sentence in enumerate(sentences):
            sentence = sentence.strip()
            if not sentence:
                continue
            overlap = len(question_tokens & set(tokenize(sentence)))
            if overlap:
                candidates.append((overlap, -context_rank, -sentence_rank, sentence))

    if not candidates:
        return (
            "Tôi chưa tìm thấy điều khoản phù hợp trong các tài liệu đã tải lên. "
            "Vui lòng hỏi lại cụ thể hơn hoặc bổ sung tài liệu có liên quan."
        )

    candidates.sort(reverse=True)
    return " ".join(item[3] for item in candidates[:2])


def openai_answer(question: str, contexts: List[Tuple[float, Chunk]]) -> str:
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        return fallback_answer(question, contexts)

    try:
        from openai import OpenAI
    except ImportError:
        return fallback_answer(question, contexts)

    context_text = "\n\n".join(
        f"Nguồn: {chunk.source}\nNội dung: {chunk.text}"
        for _, chunk in contexts
    )
    client = OpenAI(api_key=api_key, timeout=20.0, max_retries=0)
    response = client.chat.completions.create(
        model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
        messages=[
            {
                "role": "system",
                "content": (
                    "Bạn là chatbot tư vấn văn bản. Chỉ trả lời dựa trên ngữ cảnh "
                    "được cung cấp. Nếu thiếu dữ kiện, hãy nói rõ là chưa đủ thông tin. "
                    "Trả lời bằng tiếng Việt có đầy đủ dấu, ngắn gọn, chỉ dùng đúng "
                    "một nguồn được cung cấp và có dẫn nguồn tên file. Không tự suy đoán "
                    "hoặc đưa nội dung từ tài liệu khác."
                ),
            },
            {
                "role": "user",
                "content": f"Ngữ cảnh:\n{context_text}\n\nCâu hỏi: {question}",
            },
        ],
        temperature=0.2,
    )
    return response.choices[0].message.content or fallback_answer(question, contexts)


def chat(index_path: Path, top_k: int) -> None:
    chunks = load_index(index_path)
    print("Chatbot RAG tư vấn văn bản. Gõ 'exit' để thoát.")
    while True:
        question = input("\nBạn: ").strip()
        if question.lower() in {"exit", "quit", "thoát"}:
            print("Tạm biệt!")
            break
        contexts = retrieve(question, chunks, top_k)
        print("\nBot:")
        print(openai_answer(question, contexts))


def ask_once(index_path: Path, question: str, top_k: int) -> None:
    chunks = load_index(index_path)
    contexts = retrieve(question, chunks, top_k)
    print(openai_answer(question, contexts))


def main() -> None:
    parser = argparse.ArgumentParser(description="Chatbot RAG tư vấn văn bản bằng Python")
    subparsers = parser.add_subparsers(dest="command", required=True)

    build_parser = subparsers.add_parser("build", help="Tạo chỉ mục từ thư mục tài liệu")
    build_parser.add_argument(
        "--docs", default="docs", help="Thư mục chứa file .txt, .pdf hoặc .docx"
    )
    build_parser.add_argument("--index", default="storage/index.json", help="Đường dẫn file chỉ mục")
    build_parser.add_argument("--chunk-size", type=int, default=450, help="Số từ mỗi đoạn")
    build_parser.add_argument("--overlap", type=int, default=90, help="Số từ lặp giữa các đoạn")

    chat_parser = subparsers.add_parser("chat", help="Chạy chatbot tương tác")
    chat_parser.add_argument("--index", default="storage/index.json", help="Đường dẫn file chỉ mục")
    chat_parser.add_argument("--top-k", type=int, default=3, help="Số đoạn truy xuất")

    ask_parser = subparsers.add_parser("ask", help="Hỏi một câu rồi thoát")
    ask_parser.add_argument("question", help="Câu hỏi cần tư vấn")
    ask_parser.add_argument("--index", default="storage/index.json", help="Đường dẫn file chỉ mục")
    ask_parser.add_argument("--top-k", type=int, default=3, help="Số đoạn truy xuất")

    args = parser.parse_args()
    if args.command == "build":
        build_index(Path(args.docs), Path(args.index), args.chunk_size, args.overlap)
    elif args.command == "chat":
        chat(Path(args.index), args.top_k)
    elif args.command == "ask":
        ask_once(Path(args.index), args.question, args.top_k)


if __name__ == "__main__":
    main()
