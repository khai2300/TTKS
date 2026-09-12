const form = document.querySelector("#question-form");
const input = document.querySelector("#question");
const conversation = document.querySelector("#conversation");
const sourceList = document.querySelector("#source-list");
const sourceCount = document.querySelector("#source-count");
const sourcePanel = document.querySelector("#source-panel");
const statusIndicator = document.querySelector("#status-indicator");
const sendButton = form.querySelector("button");
const rebuildButton = document.querySelector("#rebuild-button");
const uploadInput = document.querySelector("#upload-input");
const uploadDropzone = document.querySelector("#upload-dropzone");
const convertInput = document.querySelector("#convert-input");
const convertButton = document.querySelector("#convert-button");
const authScreen = document.querySelector("#auth-screen");
const authForm = document.querySelector("#auth-form");
const authMessage = document.querySelector("#auth-message");
const registerToggle = document.querySelector("#register-toggle");
const logoutButton = document.querySelector("#logout-button");
const adminDocuments = document.querySelector("#admin-documents");
const documentList = document.querySelector("#document-list");
const showDocumentsButton = document.querySelector("#show-documents-button");
const previewModal = document.querySelector("#preview-modal");
const previewTitle = document.querySelector("#preview-title");
const previewContent = document.querySelector("#preview-content");
const closePreviewButton = document.querySelector("#close-preview");
const browserShell = document.querySelector(".browser-shell");
const currentUserEl = document.querySelector("#current-user");
let registerMode = false;
let questionPending = false;

function showAuthScreen() {
  authScreen.hidden = false;
  authScreen.classList.remove("hidden");
  browserShell.classList.add("hidden");
}

function showAppScreen() {
  authScreen.hidden = true;
  authScreen.classList.add("hidden");
  browserShell.classList.remove("hidden");
}

function setStatus(label, loading = false) {
  statusIndicator.classList.toggle("loading", loading);
  statusIndicator.lastChild.textContent = ` ${label}`;
}

function createMessage(text, role, extraClass = "") {
  const article = document.createElement("article");
  article.className = `message ${role}-message ${extraClass}`;
  const avatar = document.createElement("div");
  avatar.className = "avatar";
  avatar.textContent = role === "assistant" ? "AI" : "B";
  const content = document.createElement("div");
  content.className = "message-content";
  const paragraph = document.createElement("p");
  paragraph.textContent = text;
  content.appendChild(paragraph);
  article.append(avatar, content);
  conversation.appendChild(article);
  conversation.scrollTop = conversation.scrollHeight;
  return article;
}

function renderSources(sources) {
  sourcePanel.hidden = false;
  sourceList.replaceChildren();
  sourceCount.textContent = `${sources.length} nguồn`;
  if (!sources.length) {
    sourceList.innerHTML = '<p class="empty-state">Không tìm thấy đoạn văn phù hợp trong kho tài liệu.</p>';
    return;
  }
  for (const source of sources) {
    const item = document.createElement("article");
    item.className = "source";
    const top = document.createElement("div");
    top.className = "source-top";
    const file = document.createElement("span");
    file.textContent = source.file;
    const score = document.createElement("span");
    score.className = "score";
    score.textContent = `${source.score}% liên quan`;
    const preview = document.createElement("p");
    preview.textContent = source.preview;
    top.append(file, score);
    item.append(top, preview);
    sourceList.appendChild(item);
  }
}

async function ask(question) {
  if (questionPending) return;
  questionPending = true;
  createMessage(question, "user");
  input.value = "";
  input.style.height = "auto";
  sendButton.disabled = true;
  document.querySelectorAll("[data-question]").forEach((button) => { button.disabled = true; });
  setStatus("Đang tìm kiếm tài liệu", true);
  const typing = createMessage("Đang phân tích câu hỏi và truy xuất ngữ cảnh...", "assistant", "typing");
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 30000);
  try {
    const response = await fetch("/api/ask", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ question }), signal: controller.signal });
    const data = await response.json();
    typing.remove();
    if (!response.ok) throw new Error(data.error || "Không thể xử lý câu hỏi.");
    createMessage(`${data.answer}\n\nThời gian xử lý: ${data.response_time_ms} ms`, "assistant");
    renderSources(data.sources);
    setStatus("Sẵn sàng");
  } catch (error) {
    typing.remove();
    const message = error.name === "AbortError" ? "Xử lý quá 30 giây. Hãy kiểm tra chỉ mục rồi thử lại." : error.message;
    createMessage(message, "assistant");
    setStatus("Không thể xử lý");
  } finally {
    clearTimeout(timeout);
    sendButton.disabled = false;
    document.querySelectorAll("[data-question]").forEach((button) => { button.disabled = false; });
    questionPending = false;
    input.focus();
  }
}

form.addEventListener("submit", (event) => { event.preventDefault(); const question = input.value.trim(); if (question) ask(question); });
input.addEventListener("input", () => { input.style.height = "auto"; input.style.height = `${Math.min(input.scrollHeight, 150)}px`; });
document.querySelectorAll("[data-question]").forEach((button) => button.addEventListener("click", () => ask(button.dataset.question)));

rebuildButton.addEventListener("click", async () => {
  rebuildButton.disabled = true;
  rebuildButton.textContent = "Đang cập nhật...";
  try {
    const response = await fetch("/api/rebuild", { method: "POST" });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Không thể cập nhật tài liệu.");
    updateStatus(data);
    setStatus("Đã cập nhật kho tri thức");
  } catch (error) { setStatus(error.message); }
  finally { rebuildButton.disabled = false; rebuildButton.textContent = "Cập nhật tài liệu"; }
});

async function uploadFile(file) {
  if (!file) return;
  const extension = file.name.split(".").pop().toLowerCase();
  if (!["txt", "pdf", "docx"].includes(extension)) {
    setStatus("Chỉ nhận file .txt, .pdf hoặc .docx");
    return;
  }
  if (file.size > 25 * 1024 * 1024) {
    setStatus("File lớn hơn 25 MB");
    return;
  }
  setStatus("Đang đọc và lập chỉ mục file", true);
  const formData = new FormData();
  formData.append("document", file);
  try {
    const response = await fetch("/api/upload", { method: "POST", body: formData });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Không thể thêm file.");
    updateStatus(data);
    loadDocuments();
    createMessage(data.message + " Bây giờ bạn có thể đặt câu hỏi về tài liệu này.", "assistant");
    setStatus("Đã cập nhật kho tri thức");
  } catch (error) {
    createMessage(error.message, "assistant");
    setStatus("Tải file thất bại");
  } finally {
    uploadInput.value = "";
  }
}

uploadInput.addEventListener("change", () => uploadFile(uploadInput.files[0]));
convertInput.addEventListener("change", async () => {
  const file = convertInput.files[0];
  if (!file) return;
  setStatus("Đang chuyển PDF sang Word", true);
  const formData = new FormData();
  formData.append("document", file);
  try {
    const response = await fetch("/api/convert/pdf-to-word", { method: "POST", body: formData });
    if (!response.ok) {
      const data = await response.json();
      throw new Error(data.error || "Không thể chuyển file.");
    }
    const blob = await response.blob();
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = file.name.replace(/\.pdf$/i, "") + ".docx";
    link.click();
    URL.revokeObjectURL(link.href);
    setStatus("Đã chuyển sang Word");
  } catch (error) {
    setStatus(error.message);
  } finally {
    convertInput.value = "";
  }
});

convertButton.addEventListener("click", () => convertInput.click());

["dragenter", "dragover"].forEach((eventName) => {
  uploadDropzone.addEventListener(eventName, (event) => {
    event.preventDefault();
    uploadDropzone.classList.add("drag-active");
  });
});
["dragleave", "drop"].forEach((eventName) => {
  uploadDropzone.addEventListener(eventName, (event) => {
    event.preventDefault();
    uploadDropzone.classList.remove("drag-active");
  });
});
uploadDropzone.addEventListener("drop", (event) => uploadFile(event.dataTransfer.files[0]));

function updateStatus(data) {
  document.querySelector("#document-count").textContent = `${data.documents} tài liệu`;
  document.querySelector("#chunk-count").textContent = `${data.chunks} đoạn văn đã lập chỉ mục`;
}

async function loadDocuments() {
  const response = await fetch("/api/documents");
  if (!response.ok) return;
  const data = await response.json();
  documentList.replaceChildren();
  data.documents.forEach((fileDocument) => {
    const row = document.createElement("div");
    row.className = "document-row";
    row.innerHTML = '<div class="document-info"><strong></strong><small></small></div><div class="document-actions"><button type="button" class="view-button" title="Xem tài liệu">Xem</button><button type="button" class="download-button" title="Tải xuống file">Tải xuống</button><button type="button" class="export-word-button" title="Xuất PDF sang Word">Word</button><button type="button" class="delete-button" title="Xóa tài liệu">Xóa</button></div>';
    row.querySelector("strong").textContent = fileDocument.name;
    row.querySelector("small").textContent = `Thêm lúc: ${new Date(fileDocument.uploaded_at * 1000).toLocaleString("vi-VN")}`;
    row.querySelector(".view-button").addEventListener("click", () => previewDocument(fileDocument.name));
    row.querySelector(".download-button").addEventListener("click", async () => {
      const response = await fetch(`/api/documents/${encodeURIComponent(fileDocument.name)}/view`);
      if (!response.ok) return setStatus("Không thể tải xuống file này.");
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = fileDocument.name;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
    });
    const exportButton = row.querySelector(".export-word-button");
    if (!fileDocument.name.toLowerCase().endsWith(".pdf")) {
      exportButton.hidden = true;
    } else {
      exportButton.addEventListener("click", async () => {
        const file = new File([""], fileDocument.name, { type: "application/pdf" });
        const formData = new FormData();
        formData.append("document", file);
        try {
          const response = await fetch(`/api/documents/${encodeURIComponent(fileDocument.name)}/view`);
          if (!response.ok) throw new Error("Không thể lấy file PDF.");
          const blob = await response.blob();
          const pdfFile = new File([blob], fileDocument.name, { type: "application/pdf" });
          const convertData = new FormData();
          convertData.append("document", pdfFile);
          const convertResponse = await fetch("/api/convert/pdf-to-word", { method: "POST", body: convertData });
          if (!convertResponse.ok) {
            const data = await convertResponse.json();
            throw new Error(data.error || "Không thể chuyển PDF sang Word.");
          }
          const wordBlob = await convertResponse.blob();
          const wordUrl = URL.createObjectURL(wordBlob);
          const link = document.createElement("a");
          link.href = wordUrl;
          link.download = fileDocument.name.replace(/\.pdf$/i, "") + ".docx";
          document.body.appendChild(link);
          link.click();
          link.remove();
          URL.revokeObjectURL(wordUrl);
          setStatus("Đã xuất bản Word");
        } catch (error) {
          setStatus(error.message || "Không thể xuất Word.");
        }
      });
    }
    row.querySelector(".delete-button").addEventListener("click", async () => {
      if (!window.confirm(`Xóa ${fileDocument.name}?`)) return;
      const result = await fetch(`/api/documents/${encodeURIComponent(fileDocument.name)}`, { method: "DELETE" });
      const body = await result.json();
      if (!result.ok) return setStatus(body.error || "Không thể xóa tài liệu");
      updateStatus(body); loadDocuments(); setStatus("Đã xóa tài liệu");
    });
    documentList.appendChild(row);
  });
}

async function previewDocument(filename) {
  previewTitle.textContent = filename;
  previewContent.replaceChildren();
  previewContent.innerHTML = '<p class="empty-state">Đang mở tài liệu...</p>';
  previewModal.hidden = false;
  try {
    const response = await fetch(`/api/documents/${encodeURIComponent(filename)}/preview`);
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Không thể mở tài liệu.");
    previewContent.replaceChildren();
    if (data.type === "pdf") {
      const frame = document.createElement("iframe");
      frame.src = data.url;
      frame.title = filename;
      previewContent.appendChild(frame);
    } else {
      const text = document.createElement("pre");
      text.textContent = data.content || "File không có nội dung văn bản.";
      previewContent.appendChild(text);
    }
  } catch (error) {
    previewContent.innerHTML = `<p class="empty-state">${error.message}</p>`;
  }
}

closePreviewButton.addEventListener("click", () => { previewModal.hidden = true; });
previewModal.addEventListener("click", (event) => { if (event.target === previewModal) previewModal.hidden = true; });

async function enterApp(user) {
  currentUserEl.textContent = `${user.username} (${user.role})`;
  showAppScreen();
  const admin = user.role === "admin";
  adminDocuments.hidden = !admin;
  uploadDropzone.hidden = !admin;
  showDocumentsButton.hidden = !admin;
  rebuildButton.hidden = !admin;
  convertButton.hidden = !admin;
  if (admin) loadDocuments();
}

showDocumentsButton.addEventListener("click", () => {
  adminDocuments.hidden = false;
  adminDocuments.scrollIntoView({ behavior: "smooth", block: "nearest" });
});

authForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const response = await fetch(registerMode ? "/api/register" : "/api/login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ username: document.querySelector("#auth-username").value, password: document.querySelector("#auth-password").value }) });
  const data = await response.json();
  if (!response.ok) { authMessage.textContent = data.error || "Không thể thực hiện."; return; }
  if (registerMode) { registerMode = false; authMessage.textContent = data.message; authForm.reset(); registerToggle.textContent = "Tạo tài khoản người dùng"; return; }
  enterApp(data.user);
});
registerToggle.addEventListener("click", () => { registerMode = !registerMode; document.querySelector("#auth-submit").textContent = registerMode ? "Đăng ký" : "Đăng nhập"; registerToggle.textContent = registerMode ? "Quay lại đăng nhập" : "Tạo tài khoản người dùng"; authMessage.textContent = registerMode ? "Tạo tài khoản người dùng mới." : "Đăng nhập để tra cứu tài liệu."; });
logoutButton.addEventListener("click", async () => {
  await fetch("/api/logout", { method: "POST" });
  authForm.reset();
  currentUserEl.textContent = "";
  showAuthScreen();
});
fetch("/api/status").then((response) => response.json()).then((data) => {
  updateStatus(data);
  if (data.user) {
    enterApp(data.user);
  } else {
    showAuthScreen();
  }
}).catch(() => {
  setStatus("Máy chủ chưa sẵn sàng");
  showAuthScreen();
});
