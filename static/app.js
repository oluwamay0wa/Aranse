const CHAR_LIMIT = 3000;
const RING_CIRCUMFERENCE = 2 * Math.PI * 9;

const state = {
  posts: [],
  activeStatus: "PENDING",
  editingId: null,
  selectedFile: null,
  existingMediaUrl: null,
  localPreviewUrl: null,
  demoMode: false,
};

const els = {
  form: document.getElementById("post-form"),
  composerHeading: document.getElementById("composer-heading"),
  name: document.getElementById("post-name"),
  scheduledAt: document.getElementById("scheduled-at"),
  content: document.getElementById("post-content"),
  charCount: document.getElementById("char-count"),
  meterProgress: document.getElementById("meter-progress"),
  submitBtn: document.getElementById("submit-btn"),
  submitLabel: document.getElementById("submit-label"),
  cancelEditBtn: document.getElementById("cancel-edit-btn"),
  clearBtn: document.getElementById("clear-btn"),
  insertBreakBtn: document.getElementById("insert-break-btn"),

  dropzone: document.getElementById("dropzone"),
  mediaInput: document.getElementById("media-input"),
  dropzoneEmpty: document.getElementById("dropzone-empty"),
  dropzonePreview: document.getElementById("dropzone-preview"),
  mediaThumb: document.getElementById("media-thumb"),
  mediaFilename: document.getElementById("media-filename"),
  mediaSub: document.getElementById("media-sub"),
  removeMediaBtn: document.getElementById("remove-media-btn"),

  previewTime: document.getElementById("preview-time"),
  previewBody: document.getElementById("preview-body"),
  previewMedia: document.getElementById("preview-media"),

  connectionPill: document.getElementById("connection-pill"),
  connectionLabel: document.getElementById("connection-label"),
  connectBtn: document.getElementById("connect-btn"),

  queueList: document.getElementById("queue-list"),
  queueSummary: document.getElementById("queue-summary"),
  refreshBtn: document.getElementById("refresh-btn"),
  countPending: document.getElementById("count-pending"),
  countPublished: document.getElementById("count-published"),
  countFailed: document.getElementById("count-failed"),
  toastRoot: document.getElementById("toast-root"),
};

// --- Utilities ---

function toUnicodeStyled(text, upperBase, lowerBase) {
  let out = "";
  for (const ch of text) {
    const code = ch.codePointAt(0);
    if (code >= 65 && code <= 90) {
      out += String.fromCodePoint(upperBase + (code - 65));
    } else if (code >= 97 && code <= 122) {
      out += String.fromCodePoint(lowerBase + (code - 97));
    } else {
      out += ch;
    }
  }
  return out;
}

function applyFormat(type) {
  const start = els.content.selectionStart;
  const end = els.content.selectionEnd;
  if (start === end) {
    showToast("Highlight the words you want to format first.");
    return;
  }
  const selected = els.content.value.slice(start, end);
  const formatted =
    type === "bold"
      ? toUnicodeStyled(selected, 0x1d5d4, 0x1d5ee)
      : toUnicodeStyled(selected, 0x1d608, 0x1d622);

  els.content.setRangeText(formatted, start, end, "end");
  els.content.focus();
  updateMetricsAndPreview();
}

function defaultScheduleLocalValue() {
  const d = new Date(Date.now() + 60 * 60 * 1000);
  d.setMinutes(Math.ceil(d.getMinutes() / 5) * 5, 0, 0);
  return toLocalInputValue(d);
}

function toLocalInputValue(date) {
  const pad = (n) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(
    date.getHours()
  )}:${pad(date.getMinutes())}`;
}

function formatReadableDate(isoString) {
  if (!isoString) return "Unscheduled";
  const d = new Date(isoString);
  return d.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function friendlyError(detail) {
  if (!detail) return "Something went wrong. Please try again.";
  const msg = String(detail);
  if (msg.includes("not connected")) return "Connect your LinkedIn account before scheduling.";
  if (msg.includes("past")) return "Pick a publish time in the future.";
  if (msg.includes("3,000")) return "Your post is over LinkedIn's 3,000-character limit.";
  if (msg.includes("Unsupported file")) return "Use a JPG, PNG, or PDF attachment.";
  return msg;
}

function showToast(message, tone = "info") {
  const node = document.createElement("div");
  node.className = `toast ${tone}`;
  node.textContent = message;
  els.toastRoot.appendChild(node);
  setTimeout(() => {
    node.style.opacity = "0";
    node.style.transform = "translateY(8px)";
    node.style.transition = "opacity 0.2s ease, transform 0.2s ease";
    setTimeout(() => node.remove(), 220);
  }, 3400);
}

function revokePreviewUrl() {
  if (state.localPreviewUrl) {
    URL.revokeObjectURL(state.localPreviewUrl);
    state.localPreviewUrl = null;
  }
}

// --- Editor Metrics & Preview ---

function updateMetricsAndPreview() {
  const text = els.content.value;
  const len = text.length;
  const ratio = Math.min(len / CHAR_LIMIT, 1);

  els.charCount.textContent = `${len} / ${CHAR_LIMIT}`;
  els.charCount.classList.toggle("is-over", len > CHAR_LIMIT);

  els.meterProgress.style.strokeDashoffset = String(RING_CIRCUMFERENCE * (1 - ratio));
  els.meterProgress.style.stroke = len > CHAR_LIMIT ? "var(--terracotta)" : "var(--accent)";

  if (text.trim().length === 0) {
    els.previewBody.textContent =
      "Start writing in the editor to see how your post will read in the feed.";
    els.previewBody.classList.add("is-empty");
  } else {
    els.previewBody.textContent = text;
    els.previewBody.classList.remove("is-empty");
  }

  els.previewTime.textContent = els.scheduledAt.value
    ? formatReadableDate(new Date(els.scheduledAt.value).toISOString())
    : "Unscheduled";

  // Preview Media
  const mediaSrc = state.localPreviewUrl || state.existingMediaUrl;
  const isPdf = state.selectedFile
    ? state.selectedFile.name.toLowerCase().endsWith(".pdf")
    : (state.existingMediaUrl || "").split("?")[0].toLowerCase().endsWith(".pdf");

  if (!mediaSrc) {
    els.previewMedia.hidden = true;
    els.previewMedia.innerHTML = "";
  } else if (isPdf) {
    els.previewMedia.hidden = false;
    els.previewMedia.innerHTML = `<div class="preview-pdf-badge">PDF Carousel attached</div>`;
  } else {
    els.previewMedia.hidden = false;
    els.previewMedia.innerHTML = "";
    const img = document.createElement("img");
    img.src = mediaSrc;
    img.alt = "Post attachment preview";
    els.previewMedia.appendChild(img);
  }
}

// --- Media Attachment ---

function renderMediaChip() {
  if (!state.selectedFile && !state.existingMediaUrl) {
    els.dropzoneEmpty.hidden = false;
    els.dropzonePreview.hidden = true;
    els.mediaThumb.innerHTML = "";
    updateMetricsAndPreview();
    return;
  }

  els.dropzoneEmpty.hidden = true;
  els.dropzonePreview.hidden = false;
  els.mediaThumb.innerHTML = "";

  if (state.selectedFile) {
    const isPdf = state.selectedFile.name.toLowerCase().endsWith(".pdf");
    els.mediaFilename.textContent = state.selectedFile.name;
    els.mediaSub.textContent = `${(state.selectedFile.size / 1024).toFixed(0)} KB Â· Ready to upload`;
    if (isPdf) {
      els.mediaThumb.textContent = "PDF";
    } else {
      const img = document.createElement("img");
      img.src = state.localPreviewUrl;
      img.alt = "";
      els.mediaThumb.appendChild(img);
    }
  } else if (state.existingMediaUrl) {
    const cleanName = state.existingMediaUrl.split("?")[0].split("/").pop() || "Attached media";
    const isPdf = cleanName.toLowerCase().endsWith(".pdf");
    els.mediaFilename.textContent = cleanName;
    els.mediaSub.textContent = "Already uploaded";
    if (isPdf) {
      els.mediaThumb.textContent = "PDF";
    } else {
      const img = document.createElement("img");
      img.src = state.existingMediaUrl;
      img.alt = "";
      els.mediaThumb.appendChild(img);
    }
  }

  updateMetricsAndPreview();
}

function handleSelectedFile(file) {
  if (!file) return;
  const ext = file.name.split(".").pop().toLowerCase();
  if (!["jpg", "jpeg", "png", "pdf"].includes(ext)) {
    showToast("Use a JPG, PNG, or PDF attachment.", "error");
    return;
  }
  revokePreviewUrl();
  state.selectedFile = file;
  state.existingMediaUrl = null;
  state.localPreviewUrl = URL.createObjectURL(file);
  renderMediaChip();
}

function clearMedia() {
  revokePreviewUrl();
  state.selectedFile = null;
  state.existingMediaUrl = null;
  els.mediaInput.value = "";
  renderMediaChip();
}

// --- API Integration ---

async function checkAuthStatus() {
  try {
    const res = await fetch("/auth/status");
    const data = await res.json();
    els.connectionPill.classList.remove("is-loading", "is-connected", "is-disconnected");
    if (data.connected) {
      els.connectionPill.classList.add("is-connected");
      els.connectionLabel.textContent = "LinkedIn connected";
      els.connectBtn.textContent = "Reconnect";
    } else {
      els.connectionPill.classList.add("is-disconnected");
      els.connectionLabel.textContent = "Account not connected";
      els.connectBtn.textContent = "Connect LinkedIn";
    }
  } catch {
    els.connectionPill.classList.remove("is-loading");
    els.connectionPill.classList.add("is-disconnected");
    els.connectionLabel.textContent = "Status unavailable";
  }
}

async function fetchPosts() {
  try {
    const res = await fetch("/api/posts");
    if (!res.ok) throw new Error("Unable to load queue.");
    state.posts = await res.json();
    renderQueue();
  } catch {
    els.queueSummary.textContent = "Could not load queue";
    showToast("Unable to reach the server right now.", "error");
  }
}

function renderQueue() {
  const counts = { PENDING: 0, PUBLISHED: 0, FAILED: 0 };
  for (const p of state.posts) {
    const key = (p.status || "PENDING").toUpperCase();
    if (key in counts) counts[key] += 1;
  }

  els.countPending.textContent = String(counts.PENDING);
  els.countPublished.textContent = String(counts.PUBLISHED);
  els.countFailed.textContent = String(counts.FAILED);
  els.queueSummary.textContent =
    counts.PENDING === 1 ? "1 post waiting to publish" : `${counts.PENDING} posts waiting to publish`;

  const filtered = state.posts.filter(
    (p) => (p.status || "PENDING").toUpperCase() === state.activeStatus
  );

  els.queueList.innerHTML = "";

  if (filtered.length === 0) {
    const empty = document.createElement("div");
    empty.className = "empty-state";
    const copy = {
      PENDING: "No drafts queued yet. Schedule your next post on the left.",
      PUBLISHED: "Published posts will appear here once they go live.",
      FAILED: "No failed posts. Everything is running smoothly.",
    };
    empty.textContent = copy[state.activeStatus];
    els.queueList.appendChild(empty);
    return;
  }

  for (const post of filtered) {
    const status = (post.status || "PENDING").toLowerCase();
    const card = document.createElement("article");
    card.className = `queue-card${state.editingId === post.id ? " is-editing" : ""}`;

    const top = document.createElement("div");
    top.className = "card-top";
    const title = document.createElement("h3");
    title.className = "card-title";
    title.textContent = post.post_name || "Untitled Post";
    const badge = document.createElement("span");
    badge.className = `status-badge ${status}`;
    badge.textContent = status;
    top.append(title, badge);

    const excerpt = document.createElement("p");
    excerpt.className = "card-excerpt";
    excerpt.textContent = post.content || "";

    card.append(top, excerpt);

    if (post.status === "FAILED" && post.error_message) {
      const err = document.createElement("p");
      err.className = "card-error";
      err.textContent = "Publishing failed after retries. Review and reschedule.";
      card.appendChild(err);
    }

    const meta = document.createElement("div");
    meta.className = "card-meta";
    const timeEl = document.createElement("span");
    timeEl.className = "card-time";
    timeEl.textContent = formatReadableDate(post.scheduled_at);

    const actions = document.createElement("div");
    actions.className = "card-actions";

    if (post.status !== "PUBLISHED") {
      const editBtn = document.createElement("button");
      editBtn.type = "button";
      editBtn.className = "card-action-btn";
      editBtn.textContent = "Edit";
      editBtn.addEventListener("click", () => loadPostIntoEditor(post));
      actions.appendChild(editBtn);
    }

    const delBtn = document.createElement("button");
    delBtn.type = "button";
    delBtn.className = "card-action-btn danger";
    delBtn.textContent = "Delete";
    delBtn.addEventListener("click", () => deletePost(post.id));
    actions.appendChild(delBtn);

    meta.append(timeEl, actions);
    card.appendChild(meta);
    els.queueList.appendChild(card);
  }
}

function loadPostIntoEditor(post) {
  state.editingId = post.id;
  els.composerHeading.textContent = "Edit Draft";
  els.submitLabel.textContent = "Save Changes";
  els.cancelEditBtn.hidden = false;

  els.name.value = post.post_name || "";
  els.content.value = post.content || "";
  if (post.scheduled_at) {
    els.scheduledAt.value = toLocalInputValue(new Date(post.scheduled_at));
  }

  revokePreviewUrl();
  state.selectedFile = null;
  state.existingMediaUrl = post.media_url || null;
  els.mediaInput.value = "";
  renderMediaChip();
  renderQueue();
  switchEditorView("write");
  els.name.focus();
}

function resetComposer() {
  state.editingId = null;
  els.composerHeading.textContent = "New Draft";
  els.submitLabel.textContent = "Schedule Post";
  els.cancelEditBtn.hidden = true;
  els.name.value = "";
  els.content.value = "";
  els.scheduledAt.value = defaultScheduleLocalValue();
  clearMedia();
  renderQueue();
}

async function deletePost(id) {
  try {
    const res = await fetch(`/api/posts/${id}`, { method: "DELETE" });
    if (!res.ok) throw new Error("Delete failed");
    if (state.editingId === id) resetComposer();
    showToast("Post removed from queue.", "success");
    await fetchPosts();
  } catch {
    showToast("Could not delete this post right now.", "error");
  }
}

function switchEditorView(view) {
  document.querySelectorAll(".mode-btn").forEach((btn) => {
    btn.classList.toggle("is-active", btn.dataset.view === view);
  });
  document.getElementById("write-view").classList.toggle("is-active", view === "write");
  document.getElementById("preview-view").classList.toggle("is-active", view === "preview");
  updateMetricsAndPreview();
}

// --- Event Wiring ---

els.form.addEventListener("submit", async (e) => {
  e.preventDefault();
  const postName = els.name.value.trim();
  const content = els.content.value.trim();
  const localVal = els.scheduledAt.value;

  if (!postName || !content || !localVal) {
    showToast("Add a title, content, and publish time.", "error");
    return;
  }
  if (content.length > CHAR_LIMIT) {
    showToast("Your post is over LinkedIn's 3,000-character limit.", "error");
    return;
  }

  const formData = new FormData();
  formData.append("post_name", postName);
  formData.append("content", content);
  formData.append("scheduled_at", new Date(localVal).toISOString());

  if (state.selectedFile) {
    formData.append("media", state.selectedFile);
  }
  if (state.editingId) {
    formData.append("keep_existing_media", state.existingMediaUrl ? "true" : "false");
  }

  els.submitBtn.disabled = true;
  els.submitLabel.textContent = state.editingId ? "Savingâ€¦" : "Schedulingâ€¦";

  try {
    const url = state.editingId ? `/api/posts/${state.editingId}` : "/api/posts";
    const method = state.editingId ? "PUT" : "POST";
    const res = await fetch(url, { method, body: formData });

    if (!res.ok) {
      const errData = await res.json().catch(() => ({}));
      throw new Error(errData.detail || "Unable to save post.");
    }

    showToast(
      state.editingId ? "Draft updated." : "Post scheduled.",
      "success"
    );
    state.activeStatus = "PENDING";
    document.querySelectorAll(".filter-tab").forEach((t) => {
      t.classList.toggle("is-active", t.dataset.status === "PENDING");
    });
    resetComposer();
    await fetchPosts();
  } catch (err) {
    showToast(friendlyError(err.message), "error");
  } finally {
    els.submitBtn.disabled = false;
    els.submitLabel.textContent = state.editingId ? "Save Changes" : "Schedule Post";
  }
});

document.querySelectorAll(".mode-btn").forEach((btn) => {
  btn.addEventListener("click", () => switchEditorView(btn.dataset.view));
});

document.querySelectorAll("[data-format]").forEach((btn) => {
  btn.addEventListener("click", () => applyFormat(btn.dataset.format));
});

els.insertBreakBtn.addEventListener("click", () => {
  const pos = els.content.selectionEnd;
  els.content.setRangeText("\n\n", pos, pos, "end");
  els.content.focus();
  updateMetricsAndPreview();
});

els.content.addEventListener("input", updateMetricsAndPreview);
els.scheduledAt.addEventListener("input", updateMetricsAndPreview);
els.cancelEditBtn.addEventListener("click", resetComposer);
els.clearBtn.addEventListener("click", resetComposer);
els.refreshBtn.addEventListener("click", fetchPosts);

// Dropzone interactions
els.dropzone.addEventListener("click", (e) => {
  if (e.target.closest("#remove-media-btn")) return;
  els.mediaInput.click();
});
els.mediaInput.addEventListener("change", (e) => handleSelectedFile(e.target.files[0]));
els.removeMediaBtn.addEventListener("click", (e) => {
  e.stopPropagation();
  clearMedia();
});
["dragenter", "dragover"].forEach((evt) => {
  els.dropzone.addEventListener(evt, (e) => {
    e.preventDefault();
    els.dropzone.classList.add("is-dragover");
  });
});
["dragleave", "drop"].forEach((evt) => {
  els.dropzone.addEventListener(evt, (e) => {
    e.preventDefault();
    els.dropzone.classList.remove("is-dragover");
  });
});
els.dropzone.addEventListener("drop", (e) => {
  const file = e.dataTransfer.files[0];
  if (file) handleSelectedFile(file);
});

// Queue status filters
document.querySelectorAll(".filter-tab").forEach((tab) => {
  tab.addEventListener("click", () => {
    state.activeStatus = tab.dataset.status;
    document.querySelectorAll(".filter-tab").forEach((t) => t.classList.remove("is-active"));
    tab.classList.add("is-active");
    renderQueue();
  });
});

// --- Init ---
els.scheduledAt.value = defaultScheduleLocalValue();
updateMetricsAndPreview();
checkAuthStatus();
fetchPosts();

if (new URLSearchParams(window.location.search).get("connected") === "true") {
  showToast("LinkedIn account connected.", "success");
  window.history.replaceState({}, "", "/");
}

// --- Portfolio Demo Mode ---
const DEMO_SAMPLE_POSTS = [
  {
    id: 101,
    post_name: "Building Resilient Background Workers",
    content:
      "Most developers treat queues like an afterthought until a network drop silently eats half their jobs.\n\nMoving Àránṣẹ́'s queue to Postgres with explicit retry tracking changed everything.",
    media_url: null,
    scheduled_at: new Date(Date.now() + 2 * 60 * 60 * 1000).toISOString(),
    status: "PENDING",
    error_message: null,
  },
  {
    id: 102,
    post_name: "Why I Moved from Desktop to Web",
    content:
      "A local scheduler fights its own promise: set it and forget it.\n\nIf your laptop is asleep when a post is due, the window is gone. Here is the architecture shift to FastAPI + Render.",
    media_url: null,
    scheduled_at: new Date(Date.now() + 26 * 60 * 60 * 1000).toISOString(),
    status: "PENDING",
    error_message: null,
  },
  {
    id: 103,
    post_name: "Shipping Small Tools Consistently",
    content:
      "One focused weekend tool teaches you more about OAuth, rate limits, and deployment than three tutorial playlists.\n\nBuild the MVP, break it, fix it, ship it.",
    media_url: null,
    scheduled_at: new Date(Date.now() - 18 * 60 * 60 * 1000).toISOString(),
    status: "PUBLISHED",
    error_message: null,
  },
];

let DEMO_MODE_ACTIVE = false;
let demoNextId = 200;

const _origFetch = window.fetch.bind(window);
window.fetch = async (input, init = {}) => {
  const url = typeof input === "string" ? input : input.url;
  const method = (init.method || "GET").toUpperCase();

  if (url === "/auth/status") {
    const res = await _origFetch(input, init);
    const data = await res.clone().json().catch(() => ({}));
    if (data.demo_mode) {
      DEMO_MODE_ACTIVE = true;
      state.demoMode = true;
      els.connectionPill.classList.remove("is-loading", "is-disconnected");
      els.connectionPill.classList.add("is-connected");
      els.connectionLabel.textContent = "Demo mode · Live preview";
      els.connectBtn.hidden = true;
      showToast("Demo mode active — changes stay in your browser.");
    }
    return res;
  }

  if (DEMO_MODE_ACTIVE && url.startsWith("/api/posts")) {
    if (method === "GET") {
      if (state.posts.length === 0) state.posts = [...DEMO_SAMPLE_POSTS];
      return new Response(JSON.stringify(state.posts), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }
    if (method === "POST" && init.body instanceof FormData) {
      const item = {
        id: demoNextId++,
        post_name: String(init.body.get("post_name") || "Untitled Post"),
        content: String(init.body.get("content") || ""),
        media_url: null,
        scheduled_at: String(init.body.get("scheduled_at") || new Date().toISOString()),
        status: "PENDING",
        error_message: null,
      };
      state.posts.unshift(item);
      return new Response(JSON.stringify(item), {
        status: 201,
        headers: { "Content-Type": "application/json" },
      });
    }
    if (method === "PUT" && init.body instanceof FormData) {
      const id = Number(url.split("/").pop());
      const target = state.posts.find((p) => p.id === id);
      if (target) {
        target.post_name = String(init.body.get("post_name") || target.post_name);
        target.content = String(init.body.get("content") || target.content);
        target.scheduled_at = String(init.body.get("scheduled_at") || target.scheduled_at);
        target.status = "PENDING";
      }
      return new Response(JSON.stringify(target || {}), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }
    if (method === "DELETE") {
      const id = Number(url.split("/").pop());
      state.posts = state.posts.filter((p) => p.id !== id);
      return new Response(JSON.stringify({ deleted: true, id }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }
  }

  return _origFetch(input, init);
};
