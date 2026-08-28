const form = document.querySelector("#question-form");
const input = document.querySelector("#question");
const conversation = document.querySelector("#conversation");
const sourceList = document.querySelector("#source-list");
const sourceCount = document.querySelector("#source-count");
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
const browserShell = document.querySelector(".browser-shell");
const currentUserEl = document.querySelector("#current-user");
let registerMode = false;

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
  createMessage(question, "user");
  input.value = "";
  input.style.height = "auto";
  sendButton.disabled = true;
  setStatus("Đang tìm kiếm tài liệu", true);
  const typing = createMessage("Đang phân tích câu hỏi và truy xuất ngữ cảnh...", "assistant", "typing");
  try {
    const response = await fetch("/api/ask", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ question }) });
    const data = await response.json();
    typing.remove();
    if (!response.ok) throw new Error(data.error || "Không thể xử lý câu hỏi.");
    createMessage(`${data.answer}\n\nThời gian xử lý: ${data.response_time_ms} ms`, "assistant");
    renderSources(data.sources);
    setStatus("Sẵn sàng");
  } catch (error) {
    typing.remove();
    createMessage(error.message, "assistant");
    setStatus("Cần kiểm tra chỉ mục");
  } finally {
    sendButton.disabled = false;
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
  data.documents.forEach((document) => {
    const row = document.createElement("div");
    row.className = "document-row";
    row.innerHTML = `<span></span><button type="button" title="Xóa tài liệu">Xóa</button>`;
    row.querySelector("span").textContent = document.name;
    row.querySelector("button").addEventListener("click", async () => {
      if (!window.confirm(`Xóa ${document.name}?`)) return;
      const result = await fetch(`/api/documents/${encodeURIComponent(document.name)}`, { method: "DELETE" });
      const body = await result.json();
      if (!result.ok) return setStatus(body.error || "Không thể xóa tài liệu");
      updateStatus(body); loadDocuments(); setStatus("Đã xóa tài liệu");
    });
    documentList.appendChild(row);
  });
}

async function enterApp(user) {
  currentUserEl.textContent = `${user.username} (${user.role})`;
  showAppScreen();
  const admin = user.role === "admin";
  adminDocuments.hidden = !admin;
  uploadDropzone.hidden = !admin;
  rebuildButton.hidden = !admin;
  convertButton.hidden = !admin;
  if (admin) loadDocuments();
}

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
