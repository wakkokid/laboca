import { LaBocaScene3D } from "./scene3d.js?v=11";
import { SphereControls } from "./sphere_controls.js?v=8";
import { PIECE_ACCESSIBILITY, getCardCellPatternDataUrl } from "./colorblind.js?v=11";
import { VoiceChatManager, getVoiceStateMeta } from "./voice_chat.js?v=1";

const STORAGE_PLAYER_ID = "laboca_player_id";
const STORAGE_NICKNAME = "laboca_nickname";
const STORAGE_AUTH_TOKEN = "laboca_auth_token";
const STORAGE_COLORBLIND = "laboca_colorblind";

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
let authToken = localStorage.getItem(STORAGE_AUTH_TOKEN) || "";
let colorblindMode = localStorage.getItem(STORAGE_COLORBLIND) === "1";
let isRegistered = false;
let authMode = "login"; // "login" | "register"
let currentRoom = null;
let selectedPieceId = null;
let ws = null;
let timerInterval = null;

// DOM elements
const connStatusEl = document.getElementById("connection-status");
const colorblindCheckbox = document.getElementById("colorblind-checkbox");
const guestNicknameBox = document.getElementById("guest-nickname-box");
const nicknameInput = document.getElementById("nickname-input");
const nicknameSaveBtn = document.getElementById("nickname-save");
const btnOpenAuth = document.getElementById("btn-open-auth");
const authUserBox = document.getElementById("auth-user-box");
const authNicknameDisplay = document.getElementById("auth-nickname-display");
const btnLogout = document.getElementById("btn-logout");
const lobbyView = document.getElementById("lobby-view");
const roomsGrid = document.getElementById("rooms-grid");
const onlineCountEl = document.getElementById("online-count");
const onlinePlayersList = document.getElementById("online-players-list");
const authModal = document.getElementById("auth-modal");
const tabLogin = document.getElementById("tab-login");
const tabRegister = document.getElementById("tab-register");
const authForm = document.getElementById("auth-form");
const authNicknameInput = document.getElementById("auth-nickname");
const authPasswordInput = document.getElementById("auth-password");
const authErrorEl = document.getElementById("auth-error");
const btnAuthSubmit = document.getElementById("btn-auth-submit");
const btnAuthClose = document.getElementById("btn-auth-close");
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
const cardDifficultyBadgeEl = document.getElementById("card-difficulty-badge");
const difficultyPickerEl = document.getElementById("difficulty-picker");
const nextDiffHintEl = document.getElementById("next-diff-hint");
const cardSideLabelEl = document.getElementById("card-side-label");
const cardGridEl = document.getElementById("card-grid");
const chatMessagesEl = document.getElementById("chat-messages");
const chatForm = document.getElementById("chat-form");
const chatInput = document.getElementById("chat-input");
const victoryModal = document.getElementById("victory-modal");
const victoryIconEl = document.getElementById("victory-icon");
const victoryTitleEl = document.getElementById("victory-title");
const victorySubtitleEl = document.getElementById("victory-subtitle");
const winCardTitle = document.getElementById("win-card-title");
const winElapsed = document.getElementById("win-elapsed");
const btnShowSolution = document.getElementById("btn-show-solution");
const solutionBanner = document.getElementById("solution-banner");
const confirmModal = document.getElementById("confirm-modal");
const confirmTitleEl = document.getElementById("confirm-title");
const confirmMessageEl = document.getElementById("confirm-message");
const btnConfirmOk = document.getElementById("btn-confirm-ok");
const btnConfirmCancel = document.getElementById("btn-confirm-cancel");
const toastEl = document.getElementById("toast");
const voiceP2pBadgeEl = document.getElementById("voice-p2p-badge");
const btnVoiceToggle = document.getElementById("btn-voice-toggle");
const voiceSlotMeEl = document.getElementById("voice-slot-me");
const voiceSlotPartnerEl = document.getElementById("voice-slot-partner");
const voiceInviteBannerEl = document.getElementById("voice-invite-banner");
const voiceWarningBannerEl = document.getElementById("voice-warning-banner");
const voiceControlsEl = document.getElementById("voice-controls");
const btnVoicePtt = document.getElementById("btn-voice-ptt");
const btnVoiceRetry = document.getElementById("btn-voice-retry");
const voiceOpenMicCheckbox = document.getElementById("voice-open-mic");
const voiceBeepCheckbox = document.getElementById("voice-beep-toggle");
const btnVoiceMutePartner = document.getElementById("btn-voice-mute-partner");
const voiceVolumeSlider = document.getElementById("voice-volume-slider");
const voiceVolumeValueEl = document.getElementById("voice-volume-value");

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

const voiceChat = new VoiceChatManager({
  sendSignal: (signal) => sendWs({ type: "voice_signal", signal }),
  sendVoiceState: (state) => sendWs({ type: "voice_status", state }),
  onToast: (msg) => showToast(msg),
  onStateChange: (snap) => renderVoiceUI(snap),
});

const P2P_STATUS_LABELS = {
  idle: "Spenta",
  waiting_partner: "In attesa compagno",
  connecting: "Connessione P2P...",
  connected: "P2P attivo",
  failed: "Bloccata (NAT)",
};

function renderVoiceSlotChip(el, prefix, voiceState) {
  const meta = getVoiceStateMeta(voiceState);
  el.className = `voice-slot-chip ${meta.cls}`;
  el.querySelector(".voice-slot-icon").textContent = meta.icon;
  el.querySelector(".voice-slot-text").textContent = `${prefix}: ${meta.label}`;
}

function renderVoiceUI(snap) {
  voiceP2pBadgeEl.className = `voice-p2p-badge ${snap.p2pStatus}`;
  voiceP2pBadgeEl.textContent = snap.optedIn
    ? P2P_STATUS_LABELS[snap.p2pStatus] || "Attiva"
    : snap.bothPresent
    ? "Pronta"
    : "In attesa";

  if (!snap.bothPresent) {
    btnVoiceToggle.disabled = true;
    btnVoiceToggle.className = "btn btn-secondary btn-xs";
    btnVoiceToggle.textContent = "Attiva Voice Chat";
  } else if (snap.activating) {
    btnVoiceToggle.disabled = true;
    btnVoiceToggle.className = "btn btn-secondary btn-xs";
    btnVoiceToggle.textContent = "Richiesta mic...";
  } else if (snap.optedIn) {
    btnVoiceToggle.disabled = false;
    btnVoiceToggle.className = "btn btn-danger btn-xs";
    btnVoiceToggle.textContent = "Disattiva";
  } else {
    btnVoiceToggle.disabled = false;
    btnVoiceToggle.className = "btn btn-primary btn-xs";
    btnVoiceToggle.textContent = "Attiva Voice Chat";
  }

  renderVoiceSlotChip(voiceSlotMeEl, "Tu", snap.myState);
  renderVoiceSlotChip(
    voiceSlotPartnerEl,
    snap.bothPresent ? snap.partnerNickname : "Compagno",
    snap.partnerState
  );

  voiceInviteBannerEl.classList.toggle("hidden", !snap.partnerWaitingForMe);

  const warningText =
    snap.diagnosticWarning ||
    (!snap.secureContext && snap.inRoom
      ? "HTTP non sicuro: microfono disabilitato dal browser (usa HTTPS / Tailscale Funnel o localhost). Puoi comunque attivare in Solo ascolto."
      : "");
  if (warningText) {
    voiceWarningBannerEl.textContent = warningText;
    voiceWarningBannerEl.classList.remove("hidden");
  } else {
    voiceWarningBannerEl.classList.add("hidden");
  }

  voiceControlsEl.classList.toggle("hidden", !snap.optedIn);

  if (!snap.hasMic) {
    btnVoicePtt.disabled = true;
    btnVoicePtt.className = "btn btn-ptt";
    btnVoicePtt.textContent = "🎧 Solo ascolto (nessun microfono)";
    voiceOpenMicCheckbox.disabled = true;
    voiceOpenMicCheckbox.checked = false;
  } else if (snap.openMic) {
    btnVoicePtt.disabled = true;
    btnVoicePtt.className = "btn btn-ptt ptt-active";
    btnVoicePtt.textContent = "🔊 Microfono sempre aperto";
    voiceOpenMicCheckbox.disabled = false;
    voiceOpenMicCheckbox.checked = true;
  } else {
    btnVoicePtt.disabled = false;
    btnVoicePtt.className = snap.transmitting ? "btn btn-ptt ptt-active" : "btn btn-ptt";
    btnVoicePtt.textContent = snap.transmitting
      ? "🔊 Trasmissione attiva..."
      : "🎙️ Tieni premuto o [Spazio]";
    voiceOpenMicCheckbox.disabled = false;
    voiceOpenMicCheckbox.checked = false;
  }

  btnVoiceRetry.classList.toggle("hidden", !(snap.optedIn && snap.p2pStatus === "failed"));

  voiceBeepCheckbox.checked = snap.beepEnabled;
  voiceBeepCheckbox.disabled = !snap.hasMic;
  btnVoiceMutePartner.textContent = snap.partnerMuted ? "🔇" : "🔊";
  voiceVolumeSlider.value = String(Math.round(snap.partnerVolume * 100));
  voiceVolumeValueEl.textContent = snap.partnerMuted
    ? "Muto"
    : `${Math.round(snap.partnerVolume * 100)}%`;

  if (currentRoom && currentRoom.status === "waiting") {
    renderWaitSlot(waitSlotA, "A", currentRoom.slots.A);
    renderWaitSlot(waitSlotB, "B", currentRoom.slots.B);
  }
}

btnVoiceToggle.addEventListener("click", () => {
  if (voiceChat.optedIn) {
    voiceChat.deactivate({ notifyServer: true });
  } else {
    voiceChat.activate();
  }
});

btnVoiceRetry.addEventListener("click", () => {
  voiceChat.retryPeer();
});

btnVoicePtt.addEventListener("pointerdown", (e) => {
  if (!voiceChat.canUsePttKey()) return;
  e.preventDefault();
  btnVoicePtt.setPointerCapture?.(e.pointerId);
  voiceChat.setPttButton(true);
});

for (const evName of ["pointerup", "pointercancel", "lostpointercapture"]) {
  btnVoicePtt.addEventListener(evName, () => {
    voiceChat.setPttButton(false);
  });
}

voiceOpenMicCheckbox.addEventListener("change", () => {
  voiceChat.setOpenMic(voiceOpenMicCheckbox.checked);
});

voiceBeepCheckbox.addEventListener("change", () => {
  voiceChat.setBeepEnabled(voiceBeepCheckbox.checked);
});

btnVoiceMutePartner.addEventListener("click", () => {
  voiceChat.togglePartnerMuted();
});

voiceVolumeSlider.addEventListener("input", () => {
  voiceChat.setPartnerVolume(Number(voiceVolumeSlider.value) / 100);
});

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

colorblindCheckbox.checked = colorblindMode;
scene3d.setColorblindMode(colorblindMode);
colorblindCheckbox.addEventListener("change", () => {
  colorblindMode = colorblindCheckbox.checked;
  localStorage.setItem(STORAGE_COLORBLIND, colorblindMode ? "1" : "0");
  scene3d.setColorblindMode(colorblindMode);
  if (currentRoom) {
    renderCard(currentRoom.card, currentRoom.nextDifficulty || "random");
  }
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

let pendingConfirmAction = null;

function openConfirm(title, message, onConfirm) {
  confirmTitleEl.textContent = title;
  confirmMessageEl.textContent = message;
  pendingConfirmAction = onConfirm;
  confirmModal.classList.remove("hidden");
}

btnConfirmOk.addEventListener("click", () => {
  confirmModal.classList.add("hidden");
  const act = pendingConfirmAction;
  pendingConfirmAction = null;
  if (act) act();
});

btnConfirmCancel.addEventListener("click", () => {
  confirmModal.classList.add("hidden");
  pendingConfirmAction = null;
});

// Room Actions
document.getElementById("btn-leave-room").addEventListener("click", () => {
  voiceChat.deactivate({ notifyServer: true });
  sendWs({ type: "leave_room" });
});
document.getElementById("btn-finish").addEventListener("click", () => {
  openConfirm(
    "Confermi di aver finito?",
    "Verrà verificata la soluzione: se non corrisponde alla carta o ci sono sbalzi, la partita sarà persa.",
    () => sendWs({ type: "finish_game" })
  );
});
document.getElementById("btn-clear-base").addEventListener("click", () => {
  openConfirm(
    "Svuotare la base?",
    "Tutti i pezzi sulla Base torneranno nella Riserva.",
    () => sendWs({ type: "clear_base" })
  );
});
cardDifficultyBadgeEl.addEventListener("click", () => {
  difficultyPickerEl.classList.toggle("hidden");
});
for (const btn of difficultyPickerEl.querySelectorAll(".diff-option")) {
  btn.addEventListener("click", () => {
    const diff = btn.dataset.diff || "random";
    sendWs({ type: "set_difficulty", difficulty: diff });
    difficultyPickerEl.classList.add("hidden");
    const label = DIFFICULTY_LABELS[diff] || "Casuale";
    showToast(`Prossime partite impostate su: ${label}`);
  });
}
btnShowSolution.addEventListener("click", () => {
  sendWs({ type: "show_solution" });
});
document.getElementById("btn-play-again").addEventListener("click", () => {
  victoryModal.classList.add("hidden");
  sendWs({ type: "play_again" });
});
document.getElementById("btn-win-lobby").addEventListener("click", () => {
  victoryModal.classList.add("hidden");
  voiceChat.deactivate({ notifyServer: true });
  sendWs({ type: "leave_room" });
});
document.getElementById("btn-sol-play-again").addEventListener("click", () => {
  solutionBanner.classList.add("hidden");
  sendWs({ type: "play_again" });
});
document.getElementById("btn-sol-lobby").addEventListener("click", () => {
  solutionBanner.classList.add("hidden");
  voiceChat.deactivate({ notifyServer: true });
  sendWs({ type: "leave_room" });
});

readyCheckbox.addEventListener("change", () => {
  sendWs({ type: "toggle_ready", ready: readyCheckbox.checked });
});

function isTextEntryFocused() {
  const el = document.activeElement;
  if (!el) return false;
  if (el.isContentEditable) return true;
  const tag = el.tagName;
  if (tag === "TEXTAREA" || tag === "SELECT") return true;
  if (tag === "INPUT") {
    const type = (el.type || "text").toLowerCase();
    return !["checkbox", "radio", "button", "submit", "reset", "range"].includes(type);
  }
  return false;
}

// Keyboard shortcuts: Space for Push-to-Talk, WASD/QE to rotate, Arrow keys or Shift+WASD to move by 1 cell
window.addEventListener("keydown", (e) => {
  if (e.ctrlKey || e.metaKey || e.altKey) return;
  if ((e.code === "Space" || e.key === " ") && !isTextEntryFocused()) {
    if (
      authModal.classList.contains("hidden") &&
      confirmModal.classList.contains("hidden") &&
      voiceChat.canUsePttKey()
    ) {
      e.preventDefault();
      if (!e.repeat) {
        voiceChat.setPttKey(true);
      }
      return;
    }
  }

  const tag = document.activeElement?.tagName;
  if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
  if (
    !authModal.classList.contains("hidden") ||
    !confirmModal.classList.contains("hidden") ||
    !victoryModal.classList.contains("hidden")
  ) {
    return;
  }
  if (!currentRoom || currentRoom.status !== "playing" || !selectedPieceId) return;

  const key = e.key.toLowerCase();
  const sideSign = currentRoom.mySide === "B" ? -1 : 1;

  // Move 1 cell: Arrow keys or Shift + W/A/S/D
  let dx = 0;
  let dy = 0;
  let isMove = false;
  if (e.key === "ArrowUp" || (e.shiftKey && key === "w")) {
    dy = 1 * sideSign;
    isMove = true;
  } else if (e.key === "ArrowDown" || (e.shiftKey && key === "s")) {
    dy = -1 * sideSign;
    isMove = true;
  } else if (e.key === "ArrowLeft" || (e.shiftKey && key === "a")) {
    dx = -1 * sideSign;
    isMove = true;
  } else if (e.key === "ArrowRight" || (e.shiftKey && key === "d")) {
    dx = 1 * sideSign;
    isMove = true;
  }

  if (isMove) {
    e.preventDefault();
    const piece = currentRoom.pieces.find((p) => p.id === selectedPieceId);
    if (!piece) return;
    const baseX = piece.onBase ? piece.x : 1;
    const baseY = piece.onBase ? piece.y : 1;
    sendWs({
      type: "move_piece",
      pieceId: selectedPieceId,
      x: baseX + dx,
      y: baseY + dy,
    });
    return;
  }

  // Rotate: W/A/S/D/Q/E (without Shift)
  if (e.shiftKey) return;
  const rotMap = {
    w: "pitch_up",
    s: "pitch_down",
    a: "yaw_left",
    d: "yaw_right",
    q: "roll_ccw",
    e: "roll_cw",
  };
  const action = rotMap[key];
  if (action) {
    e.preventDefault();
    sendWs({ type: "rotate_piece", pieceId: selectedPieceId, action });
  }
});

window.addEventListener("keyup", (e) => {
  if (e.code === "Space" || e.key === " ") {
    voiceChat.setPttKey(false);
  }
});

window.addEventListener("blur", () => voiceChat.releaseAllPtt());
document.addEventListener("visibilitychange", () => {
  if (document.hidden) voiceChat.releaseAllPtt();
});

nicknameSaveBtn.addEventListener("click", saveNickname);
nicknameInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter") saveNickname();
});

function saveNickname() {
  if (isRegistered) return;
  const val = nicknameInput.value.trim();
  if (!val) return;
  sendWs({ type: "set_nickname", nickname: val });
}

function updateAuthUI(nickname, registered) {
  isRegistered = Boolean(registered);
  if (isRegistered) {
    guestNicknameBox.classList.add("hidden");
    authUserBox.classList.remove("hidden");
    authNicknameDisplay.textContent = nickname || "";
  } else {
    authUserBox.classList.add("hidden");
    guestNicknameBox.classList.remove("hidden");
    if (nickname) {
      nicknameInput.value = nickname;
    }
  }
}

function openAuthModal(mode = "login", prefillNickname = "") {
  authMode = mode;
  tabLogin.classList.toggle("active", mode === "login");
  tabRegister.classList.toggle("active", mode === "register");
  btnAuthSubmit.textContent = mode === "login" ? "Accedi" : "Registrati";
  authPasswordInput.autocomplete = mode === "login" ? "current-password" : "new-password";
  authErrorEl.classList.add("hidden");
  authErrorEl.textContent = "";
  if (prefillNickname) {
    authNicknameInput.value = prefillNickname;
  }
  authPasswordInput.value = "";
  authModal.classList.remove("hidden");
  (prefillNickname ? authPasswordInput : authNicknameInput).focus();
}

function closeAuthModal() {
  authModal.classList.add("hidden");
}

btnOpenAuth.addEventListener("click", () => openAuthModal("login", nicknameInput.value.trim()));
btnAuthClose.addEventListener("click", closeAuthModal);
tabLogin.addEventListener("click", () => openAuthModal("login", authNicknameInput.value));
tabRegister.addEventListener("click", () => openAuthModal("register", authNicknameInput.value));

btnLogout.addEventListener("click", () => {
  authToken = "";
  localStorage.removeItem(STORAGE_AUTH_TOKEN);
  savedNickname = "";
  localStorage.removeItem(STORAGE_NICKNAME);
  sendWs({ type: "logout" });
});

authForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  authErrorEl.classList.add("hidden");
  const nickname = authNicknameInput.value.trim();
  const password = authPasswordInput.value;
  const endpoint = authMode === "register" ? "/api/auth/register" : "/api/auth/login";

  try {
    const res = await fetch(endpoint, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ nickname, password }),
    });
    const payload = await res.json();
    if (!res.ok) {
      authErrorEl.textContent = payload.detail || "Operazione non riuscita.";
      authErrorEl.classList.remove("hidden");
      return;
    }
    authToken = payload.token;
    localStorage.setItem(STORAGE_AUTH_TOKEN, authToken);
    closeAuthModal();
    sendWs({ type: "authenticate", token: authToken });
    showToast(authMode === "register" ? `Account "${payload.nickname}" creato!` : `Bentornato, ${payload.nickname}!`);
  } catch {
    authErrorEl.textContent = "Errore di rete durante l'autenticazione.";
    authErrorEl.classList.remove("hidden");
  }
});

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
      room.status === "playing"
        ? "In gioco"
        : room.status === "won"
        ? "Vinta"
        : room.status === "lost"
        ? "Persa"
        : "In attesa";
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
      const regTag = isOccupied && slot.registered ? ' <span class="reg-badge">Reg</span>' : "";
      labelDiv.innerHTML = `
        <span class="slot-side">Slot ${side} (Lato ${side})</span>
        <span class="slot-player">${isOccupied ? escapeHtml(slot.nickname) + regTag : "Libero"}</span>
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
          if (!isRegistered && nicknameInput.value.trim() && nicknameInput.value.trim() !== savedNickname) {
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
    btnShowSolution.classList.add("hidden");
    solutionBanner.classList.add("hidden");
    victoryIconEl.textContent = "🏆";
    victoryTitleEl.textContent = "Vittoria!";
    victorySubtitleEl.innerHTML = `Avete completato la <strong>${escapeHtml(room.card.title)}</strong> senza sbalzi!`;
    winElapsed.textContent = `${room.elapsedSeconds ?? 0}s`;
    victoryModal.classList.remove("hidden");
  } else if (room.status === "lost") {
    if (room.showingSolution) {
      victoryModal.classList.add("hidden");
      btnShowSolution.classList.add("hidden");
      solutionBanner.classList.remove("hidden");
    } else {
      solutionBanner.classList.add("hidden");
      btnShowSolution.classList.remove("hidden");
      victoryIconEl.textContent = "❌";
      victoryTitleEl.textContent = "Partita Persa!";
      victorySubtitleEl.innerHTML = `La costruzione non corrisponde alla <strong>${escapeHtml(room.card.title)}</strong> (o ci sono sbalzi / pezzi mancanti).`;
      winElapsed.textContent = `${room.elapsedSeconds ?? 0}s`;
      victoryModal.classList.remove("hidden");
    }
  } else {
    btnShowSolution.classList.add("hidden");
    solutionBanner.classList.add("hidden");
    victoryModal.classList.add("hidden");
  }

  renderCard(room.card, room.nextDifficulty || "random");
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
  voiceChat.syncRoom(room);
}

function renderWaitSlot(el, side, slot) {
  if (!slot.playerId) {
    el.innerHTML = `<strong>Slot ${side}</strong><br/><span class="muted">In attesa...</span>`;
  } else {
    const tick = slot.ready ? '<span class="tick-badge">✓ Pronto</span>' : '<span class="muted">Non pronto</span>';
    const voiceState =
      currentRoom && side === currentRoom.mySide && voiceChat.optedIn
        ? voiceChat.computeLocalVoiceState()
        : slot.voiceState || "off";
    const meta = getVoiceStateMeta(voiceState);
    el.innerHTML = `
      <strong>Slot ${side}</strong><br/>
      ${escapeHtml(slot.nickname)}<br/>
      ${tick}
      <div class="wait-slot-voice ${meta.cls}">${meta.icon} ${meta.label}</div>
    `;
  }
}

const DIFFICULTY_LABELS = {
  random: "Casuale",
  easy: "Facile",
  medium: "Media",
  hard: "Difficile",
};

function renderCard(card, nextDifficulty = "random") {
  cardTitleEl.textContent = card.title;
  const diff = card.difficulty || "medium";
  cardDifficultyBadgeEl.textContent = DIFFICULTY_LABELS[diff] || diff;
  cardDifficultyBadgeEl.className = `diff-badge diff-${diff} diff-btn`;
  cardSideLabelEl.textContent = `Vista Lato ${card.side}`;

  for (const btn of difficultyPickerEl.querySelectorAll(".diff-option")) {
    btn.classList.toggle("active", btn.dataset.diff === nextDifficulty);
  }
  if (nextDifficulty !== "random") {
    nextDiffHintEl.textContent = `Prossime partite: ${DIFFICULTY_LABELS[nextDifficulty] || nextDifficulty}`;
    nextDiffHintEl.classList.remove("hidden");
  } else {
    nextDiffHintEl.classList.add("hidden");
  }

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
        if (colorblindMode) {
          cell.style.backgroundImage = `url(${getCardCellPatternDataUrl(hex)})`;
          cell.style.backgroundSize = "cover";
          const info = PIECE_ACCESSIBILITY[hex.toLowerCase()];
          if (info) {
            const span = document.createElement("span");
            span.className = "cell-letter";
            span.textContent = info.letter;
            cell.appendChild(span);
          }
        }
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
    if (
      currentRoom &&
      (currentRoom.status === "won" || currentRoom.status === "lost") &&
      currentRoom.elapsedSeconds != null
    ) {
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

function renderOnlinePlayers(players) {
  onlineCountEl.textContent = String(players.length);
  onlinePlayersList.innerHTML = "";
  if (players.length === 0) {
    const empty = document.createElement("li");
    empty.className = "muted";
    empty.textContent = "Nessun giocatore connesso.";
    onlinePlayersList.appendChild(empty);
    return;
  }
  for (const p of players) {
    const li = document.createElement("li");
    li.className = "online-player-item";
    const badge = p.registered
      ? '<span class="reg-badge">Registrato</span>'
      : '<span class="guest-badge">Ospite</span>';
    li.innerHTML = `
      <div class="online-player-main">
        <span class="online-player-name">${escapeHtml(p.nickname)}</span>
        ${badge}
      </div>
      <span class="online-player-loc">${escapeHtml(p.location || "In Lobby")}</span>
    `;
    onlinePlayersList.appendChild(li);
  }
}

function connectWebSocket() {
  const proto = location.protocol === "https:" ? "wss:" : "ws:";
  let url = `${proto}//${location.host}/ws?player_id=${encodeURIComponent(playerId)}`;
  if (authToken) {
    url += `&token=${encodeURIComponent(authToken)}`;
  }
  ws = new WebSocket(url);

  ws.addEventListener("open", () => {
    connStatusEl.textContent = "Connesso";
    connStatusEl.className = "status-pill online";
    if (!authToken && savedNickname) {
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
      if (Array.isArray(data.iceServers)) {
        voiceChat.setIceServers(data.iceServers);
      }
      if (!data.registered && authToken) {
        authToken = "";
        localStorage.removeItem(STORAGE_AUTH_TOKEN);
      }
      updateAuthUI(data.nickname, data.registered);
      renderLobby(data.rooms);
      if (Array.isArray(data.onlinePlayers)) {
        renderOnlinePlayers(data.onlinePlayers);
      }
    } else if (data.type === "auth_state") {
      updateAuthUI(data.nickname, data.registered);
    } else if (data.type === "nickname_ack") {
      savedNickname = data.nickname;
      localStorage.setItem(STORAGE_NICKNAME, data.nickname);
      nicknameInput.value = data.nickname;
      showToast(`Nickname aggiornato: ${data.nickname}`);
    } else if (data.type === "nickname_error") {
      showToast(data.message);
      nicknameInput.value = savedNickname;
      if (data.code === "reserved") {
        openAuthModal("login", data.nickname || "");
      }
    } else if (data.type === "online_players") {
      renderOnlinePlayers(data.players || []);
    } else if (data.type === "lobby_state") {
      renderLobby(data.rooms);
    } else if (data.type === "room_state") {
      renderRoom(data.room);
    } else if (data.type === "left_room") {
      currentRoom = null;
      selectedPieceId = null;
      sphereControls.hide();
      voiceChat.deactivate({ notifyServer: false });
      voiceChat.syncRoom(null);
      roomView.classList.add("hidden");
      lobbyView.classList.remove("hidden");
    } else if (data.type === "voice_state_update") {
      if (currentRoom && currentRoom.id === data.roomId) {
        for (const s of ["A", "B"]) {
          if (currentRoom.slots[s] && data.slots?.[s]) {
            currentRoom.slots[s].voiceState = data.slots[s];
          }
        }
        voiceChat.syncVoiceStates(data.slots);
      }
    } else if (data.type === "voice_signal") {
      voiceChat.handleSignal(data.fromSide, data.signal);
    } else if (data.type === "chat_message") {
      appendChatMessage(data.message);
    } else if (data.type === "error") {
      showToast(data.message);
    }
  });
}

timerInterval = setInterval(updateTimer, 500);
connectWebSocket();
