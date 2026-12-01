import { LaBocaScene3D } from "./scene3d.js";
import { SphereControls } from "./sphere_controls.js";

const STORAGE_PLAYER_ID = "laboca_player_id";
const STORAGE_NICKNAME = "laboca_nickname";

function getOrCreatePlayerId() {
  let pid = sessionStorage.getItem(STORAGE_PLAYER_ID);
  if (!pid) {
    pid = crypto.randomUUID ? crypto.randomUUID() : `p-${Math.random().toString(36).slice(2, 10)}`;
    sessionStorage.setItem(STORAGE_PLAYER_ID, pid);
  }
  return pid;
}

const playerId = getOrCreatePlayerId();
let savedNickname = localStorage.getItem(STORAGE_NICKNAME) || "";
let currentRoom = null;
let selectedPieceId = null;
let ws = null;
let timerInterval = null;

// DOM elements
const connStatusEl = document.getElementById("connection-status");
const nicknameInput = document.getElementById("nickname-input");
const nicknameSaveBtn = document.getElementById("nickname-save");
const lobbyView = document.getElementById("lobby-view");
const roomsGrid = document.getElementById("rooms-grid");
const roomView = document.getElementById("room-view");
const roomTitleEl = document.getElementById("room-title");
const mySideBadgeEl = document.getElementById("my-side-badge");
const timerBadgeEl = document.getElementById("timer-badge");
const waitingOverlay = document.getElementById("waiting-overlay");
const waitingRoomName = document.getElementById("waiting-room-name");
const waitSlotA = document.getElementById("wait-slot-A");
const waitSlotB = document.getElementById("wait-slot-B");
const readyCheckbox = document.getElementById("room-ready-checkbox");
const cardTitleEl = document.getElementById("card-title");
const cardSideLabelEl = document.getElementById("card-side-label");
const cardGridEl = document.getElementById("card-grid");
const chatMessagesEl = document.getElementById("chat-messages");
const chatForm = document.getElementById("chat-form");
const chatInput = document.getElementById("chat-input");
const victoryModal = document.getElementById("victory-modal");
const winCardTitle = document.getElementById("win-card-title");
const winElapsed = document.getElementById("win-elapsed");
const toastEl = document.getElementById("toast");

nicknameInput.value = savedNickname;

function showToast(msg) {
  toastEl.textContent = msg;
  toastEl.classList.remove("hidden");
  clearTimeout(showToast._t);
  showToast._t = setTimeout(() => toastEl.classList.add("hidden"), 3200);
}

function sendWs(payload) {
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify(payload));
  }
}

// 3D Scene & Sphere Controls
const scene3d = new LaBocaScene3D(document.getElementById("canvas-container"), {
  onSelectPiece: (pieceId) => {
    if (!currentRoom || currentRoom.status !== "playing") return;
    const piece = currentRoom.pieces.find((p) => p.id === pieceId);
    if (piece && piece.lockedBy && piece.lockedBy !== currentRoom.mySide) {
      showToast("Questo pezzo è in manipolazione dall'altro giocatore.");
      return;
    }
    sendWs({ type: "select_piece", pieceId });
  },
  onMovePiece: (pieceId, x, y) => {
    sendWs({ type: "move_piece", pieceId, x, y });
  },
  onReturnToReserve: (pieceId) => {
    sendWs({ type: "return_to_reserve", pieceId });
  },
  onDeselectAll: () => {
    if (selectedPieceId) {
      sendWs({ type: "release_piece", pieceId: selectedPieceId });
    }
  },
});

const sphereControls = new SphereControls(document.getElementById("sphere-controls-host"), {
  onRotate: (action) => {
    if (!selectedPieceId) return;
    sendWs({ type: "rotate_piece", pieceId: selectedPieceId, action });
  },
  onRelease: () => {
    if (!selectedPieceId) return;
    sendWs({ type: "release_piece", pieceId: selectedPieceId });
  },
  onReturnToReserve: () => {
    if (!selectedPieceId) return;
    sendWs({ type: "return_to_reserve", pieceId: selectedPieceId });
  },
});

// Camera Preset Buttons
document.getElementById("cam-left-45").addEventListener("click", () => scene3d.setCameraPreset("left45"));
document.getElementById("cam-front").addEventListener("click", () => scene3d.setCameraPreset("front"));
document.getElementById("cam-right-45").addEventListener("click", () => scene3d.setCameraPreset("right45"));
document.getElementById("cam-up-60").addEventListener("click", () => scene3d.setCameraPreset("up60"));

// Room Actions
document.getElementById("btn-leave-room").addEventListener("click", () => {
  sendWs({ type: "leave_room" });
});
document.getElementById("btn-clear-base").addEventListener("click", () => {
  sendWs({ type: "clear_base" });
});
document.getElementById("btn-play-again").addEventListener("click", () => {
  victoryModal.classList.add("hidden");
  sendWs({ type: "play_again" });
});
document.getElementById("btn-win-lobby").addEventListener("click", () => {
  victoryModal.classList.add("hidden");
  sendWs({ type: "leave_room" });
});

readyCheckbox.addEventListener("change", () => {
  sendWs({ type: "toggle_ready", ready: readyCheckbox.checked });
});

nicknameSaveBtn.addEventListener("click", saveNickname);
nicknameInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter") saveNickname();
});

function saveNickname() {
  const val = nicknameInput.value.trim();
  if (!val) return;
  savedNickname = val;
  localStorage.setItem(STORAGE_NICKNAME, val);
  sendWs({ type: "set_nickname", nickname: val });
}

chatForm.addEventListener("submit", (e) => {
  e.preventDefault();
  const text = chatInput.value.trim();
  if (!text) return;
  sendWs({ type: "chat_message", text });
  chatInput.value = "";
});

function renderLobby(rooms) {
  roomsGrid.innerHTML = "";
  for (const room of rooms) {
    const card = document.createElement("div");
    card.className = "room-card";

    const statusLabel =
      room.status === "playing" ? "In gioco" : room.status === "won" ? "Completata" : "In attesa";
    const statusClass = room.status === "playing" ? "playing" : "";

    card.innerHTML = `
      <div class="room-card-header">
        <strong>${room.name}</strong>
        <span class="room-status-tag ${statusClass}">${statusLabel}</span>
      </div>
    `;

    for (const side of ["A", "B"]) {
      const slot = room.slots[side];
      const row = document.createElement("div");
      row.className = "slot-row";

      const isMine = slot.playerId === playerId;
      const isOccupied = Boolean(slot.playerId);

      const labelDiv = document.createElement("div");
      labelDiv.className = "slot-label";
      labelDiv.innerHTML = `
        <span class="slot-side">Slot ${side} (Lato ${side})</span>
        <span class="slot-player">${isOccupied ? escapeHtml(slot.nickname) : "Libero"}</span>
      `;
      row.appendChild(labelDiv);

      if (slot.ready) {
        const tick = document.createElement("span");
        tick.className = "tick-badge";
        tick.textContent = "✓ Pronto";
        row.appendChild(tick);
      }

      if (!isOccupied || isMine) {
        const btn = document.createElement("button");
        btn.className = isMine ? "btn btn-secondary btn-sm" : "btn btn-primary btn-sm";
        btn.textContent = isMine ? "Entra" : "Tick / Entra";
        btn.addEventListener("click", () => {
          if (nicknameInput.value.trim() && nicknameInput.value.trim() !== savedNickname) {
            saveNickname();
          }
          sendWs({ type: "claim_slot", roomId: room.id, side });
        });
        row.appendChild(btn);
      }

      card.appendChild(row);
    }

    roomsGrid.appendChild(card);
  }
}

function renderRoom(room) {
  currentRoom = room;
  lobbyView.classList.add("hidden");
  roomView.classList.remove("hidden");

  roomTitleEl.textContent = room.name;
  mySideBadgeEl.textContent = `Lato ${room.mySide}`;
  scene3d.setSide(room.mySide);

  if (room.status === "waiting") {
    waitingOverlay.classList.remove("hidden");
    victoryModal.classList.add("hidden");
    waitingRoomName.textContent = room.name;
    renderWaitSlot(waitSlotA, "A", room.slots.A);
    renderWaitSlot(waitSlotB, "B", room.slots.B);
    readyCheckbox.checked = Boolean(room.slots[room.mySide]?.ready);
  } else {
    waitingOverlay.classList.add("hidden");
  }

  if (room.status === "won") {
    winCardTitle.textContent = room.card.title;
    winElapsed.textContent = `${room.elapsedSeconds ?? 0}s`;
    victoryModal.classList.remove("hidden");
  } else {
    victoryModal.classList.add("hidden");
  }

  renderCard(room.card);
  scene3d.updatePieces(room.pieces);

  const mine = room.pieces.find((p) => p.lockedBy === room.mySide);
  selectedPieceId = mine ? mine.id : null;
  if (mine && room.status === "playing") {
    sphereControls.show(mine.name);
  } else {
    sphereControls.hide();
  }

  renderChat(room.chat);
  updateTimer();
}

function renderWaitSlot(el, side, slot) {
  if (!slot.playerId) {
    el.innerHTML = `<strong>Slot ${side}</strong><br/><span class="muted">In attesa...</span>`;
  } else {
    const tick = slot.ready ? '<span class="tick-badge">✓ Pronto</span>' : '<span class="muted">Non pronto</span>';
    el.innerHTML = `<strong>Slot ${side}</strong><br/>${escapeHtml(slot.nickname)}<br/>${tick}`;
  }
}

function renderCard(card) {
  cardTitleEl.textContent = card.title;
  cardSideLabelEl.textContent = `Vista Lato ${card.side}`;
  cardGridEl.innerHTML = "";

  // Render top row (z = height-1) down to bottom row (z = 0)
  for (let z = card.height - 1; z >= 0; z--) {
    const row = card.grid[z];
    for (let x = 0; x < 4; x++) {
      const cell = document.createElement("div");
      const hex = row[x];
      if (hex) {
        cell.className = "card-cell";
        cell.style.backgroundColor = hex;
      } else {
        cell.className = "card-cell empty";
      }
      cardGridEl.appendChild(cell);
    }
  }
}

function renderChat(messages) {
  chatMessagesEl.innerHTML = "";
  for (const m of messages) {
    appendChatMessage(m);
  }
}

function appendChatMessage(m) {
  const div = document.createElement("div");
  div.className = `chat-msg side-${m.side}`;
  div.innerHTML = `
    <div class="chat-msg-meta">${escapeHtml(m.sender)} (Lato ${m.side})</div>
    <div>${escapeHtml(m.text)}</div>
  `;
  chatMessagesEl.appendChild(div);
  chatMessagesEl.scrollTop = chatMessagesEl.scrollHeight;
}

function updateTimer() {
  if (!currentRoom || currentRoom.status !== "playing" || !currentRoom.startedAt) {
    if (currentRoom && currentRoom.status === "won" && currentRoom.elapsedSeconds != null) {
      timerBadgeEl.textContent = formatSeconds(currentRoom.elapsedSeconds);
    } else {
      timerBadgeEl.textContent = "00:00";
    }
    return;
  }
  const elapsed = Math.max(0, Date.now() / 1000 - currentRoom.startedAt);
  timerBadgeEl.textContent = formatSeconds(elapsed);
}

function formatSeconds(sec) {
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

function escapeHtml(str) {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function connectWebSocket() {
  const proto = location.protocol === "https:" ? "wss:" : "ws:";
  const url = `${proto}//${location.host}/ws?player_id=${encodeURIComponent(playerId)}`;
  ws = new WebSocket(url);

  ws.addEventListener("open", () => {
    connStatusEl.textContent = "Connesso";
    connStatusEl.className = "status-pill online";
    if (savedNickname) {
      sendWs({ type: "set_nickname", nickname: savedNickname });
    }
  });

  ws.addEventListener("close", () => {
    connStatusEl.textContent = "Disconnesso";
    connStatusEl.className = "status-pill offline";
    setTimeout(connectWebSocket, 2000);
  });

  ws.addEventListener("message", (event) => {
    const data = JSON.parse(event.data);
    if (data.type === "welcome") {
      if (data.nickname && !savedNickname) {
        nicknameInput.value = data.nickname;
      }
      renderLobby(data.rooms);
    } else if (data.type === "lobby_state") {
      renderLobby(data.rooms);
    } else if (data.type === "room_state") {
      renderRoom(data.room);
    } else if (data.type === "left_room") {
      currentRoom = null;
      selectedPieceId = null;
      sphereControls.hide();
      roomView.classList.add("hidden");
      lobbyView.classList.remove("hidden");
    } else if (data.type === "chat_message") {
      appendChatMessage(data.message);
    } else if (data.type === "error") {
      showToast(data.message);
    }
  });
}

timerInterval = setInterval(updateTimer, 500);
connectWebSocket();
