/** WebRTC peer-to-peer Push-to-Talk voice chat manager for La Boca Online. */

const STORAGE_BEEP = "laboca_voice_beep";
const STORAGE_VOLUME = "laboca_voice_volume";
const STORAGE_PARTNER_MUTED = "laboca_voice_partner_muted";

export const VOICE_STATE_META = {
  off: { icon: "🔇", label: "Voce spenta", cls: "voice-off" },
  listen_only: { icon: "🎧", label: "Solo ascolto", cls: "voice-listen" },
  muted: { icon: "🎙️", label: "Pronto (muto)", cls: "voice-muted" },
  speaking: { icon: "🔊", label: "Sta parlando", cls: "voice-speaking" },
};

export function getVoiceStateMeta(state) {
  return VOICE_STATE_META[state] || VOICE_STATE_META.off;
}

export class VoiceChatManager {
  constructor({ sendSignal, sendVoiceState, onToast, onStateChange }) {
    this.sendSignal = sendSignal;
    this.sendVoiceState = sendVoiceState;
    this.onToast = onToast;
    this.onStateChange = onStateChange;

    this.iceServers = [
      { urls: ["stun:stun.l.google.com:19302", "stun:stun1.l.google.com:19302"] },
    ];
    this.room = null;
    this.optedIn = false;
    this._activating = false;
    this.hasMic = false;
    this.localStream = null;

    this.openMic = false;
    this.pttHeldByKey = false;
    this.pttHeldByButton = false;
    this._lastSentVoiceState = "off";

    this.beepEnabled = localStorage.getItem(STORAGE_BEEP) !== "0";
    const savedVol = Number(localStorage.getItem(STORAGE_VOLUME));
    this.partnerVolume = Number.isFinite(savedVol) ? Math.min(1, Math.max(0, savedVol)) : 1;
    this.partnerMuted = localStorage.getItem(STORAGE_PARTNER_MUTED) === "1";

    this.pc = null;
    this.sessionGen = 0;
    this.pendingCandidates = [];
    this.p2pStatus = "idle"; // "idle" | "waiting_partner" | "connecting" | "connected" | "failed"
    this.diagnosticWarning = null;

    this.audioCtx = null;
    this.remoteAudio = document.createElement("audio");
    this.remoteAudio.autoplay = true;
    this.remoteAudio.playsInline = true;
    this.remoteAudio.className = "hidden";
    this._applyAudioOutputSettings();
    document.body.appendChild(this.remoteAudio);
  }

  setIceServers(servers) {
    if (Array.isArray(servers) && servers.length > 0) {
      this.iceServers = servers;
    }
  }

  isSecureForMic() {
    return Boolean(window.isSecureContext && navigator.mediaDevices?.getUserMedia);
  }

  bothPlayersPresent() {
    return Boolean(this.room?.slots?.A?.playerId && this.room?.slots?.B?.playerId);
  }

  getPartnerSide() {
    if (!this.room?.mySide) return null;
    return this.room.mySide === "A" ? "B" : "A";
  }

  getPartnerSlot() {
    const partnerSide = this.getPartnerSide();
    return partnerSide ? this.room?.slots?.[partnerSide] || null : null;
  }

  canTransmit() {
    return this.optedIn && this.hasMic && Boolean(this.localStream);
  }

  canUsePttKey() {
    return this.canTransmit() && !this.openMic;
  }

  isTransmitting() {
    return this.canTransmit() && (this.openMic || this.pttHeldByKey || this.pttHeldByButton);
  }

  computeLocalVoiceState() {
    if (!this.optedIn) return "off";
    if (!this.hasMic) return "listen_only";
    return this.isTransmitting() ? "speaking" : "muted";
  }

  getSnapshot() {
    const mySide = this.room?.mySide || null;
    const partnerSide = this.getPartnerSide();
    const mySlot = mySide ? this.room?.slots?.[mySide] : null;
    const partnerSlot = partnerSide ? this.room?.slots?.[partnerSide] : null;

    const myState = this.optedIn
      ? this.computeLocalVoiceState()
      : mySlot?.voiceState || "off";
    const partnerState = partnerSlot?.voiceState || "off";

    return {
      inRoom: Boolean(this.room),
      bothPresent: this.bothPlayersPresent(),
      mySide,
      partnerSide,
      myNickname: mySlot?.nickname || "Tu",
      partnerNickname: partnerSlot?.nickname || "Compagno",
      myState,
      partnerState,
      optedIn: this.optedIn,
      activating: this._activating,
      hasMic: this.hasMic,
      openMic: this.openMic,
      transmitting: this.isTransmitting(),
      p2pStatus: this.p2pStatus,
      diagnosticWarning: this.diagnosticWarning,
      secureContext: this.isSecureForMic(),
      beepEnabled: this.beepEnabled,
      partnerVolume: this.partnerVolume,
      partnerMuted: this.partnerMuted,
      partnerWaitingForMe:
        this.bothPlayersPresent() && !this.optedIn && partnerState !== "off",
    };
  }

  syncRoom(room) {
    this.room = room;
    if (!room || !this.bothPlayersPresent()) {
      if (this.optedIn || this._activating) {
        this.deactivate({ notifyServer: Boolean(room) });
        return;
      }
      this._teardownPeer();
      this.p2pStatus = "idle";
      this.onStateChange(this.getSnapshot());
      return;
    }

    const mySlot = room.slots[room.mySide];
    if (this.optedIn && mySlot?.voiceState === "off") {
      // Re-sync after a transient WebSocket reconnect
      const desired = this.computeLocalVoiceState();
      this._lastSentVoiceState = desired;
      this.sendVoiceState(desired);
    }

    this._reconcilePeerConnection();
    this.onStateChange(this.getSnapshot());
  }

  syncVoiceStates(slotsMap) {
    if (!this.room || !slotsMap) return;
    if (this.room.slots.A && slotsMap.A) {
      this.room.slots.A.voiceState = slotsMap.A;
    }
    if (this.room.slots.B && slotsMap.B) {
      this.room.slots.B.voiceState = slotsMap.B;
    }
    this._reconcilePeerConnection();
    this.onStateChange(this.getSnapshot());
  }

  async activate() {
    if (!this.room || !this.bothPlayersPresent() || this.optedIn || this._activating) {
      return;
    }

    this._activating = true;
    this.diagnosticWarning = null;
    this._ensureAudioContext();
    this.onStateChange(this.getSnapshot());

    if (!this.isSecureForMic()) {
      this._activating = false;
      this.optedIn = true;
      this.hasMic = false;
      this.localStream = null;
      this.diagnosticWarning =
        "HTTP non sicuro: microfono bloccato dal browser (usa HTTPS / Tailscale Funnel o localhost). Sei in Solo ascolto.";
      this.onToast(this.diagnosticWarning);
      this._emitLocalVoiceState("listen_only");
      this._reconcilePeerConnection();
      this.onStateChange(this.getSnapshot());
      return;
    }

    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
        video: false,
      });

      if (!this._activating || !this.room || !this.bothPlayersPresent()) {
        for (const track of stream.getTracks()) {
          track.stop();
        }
        this._activating = false;
        this.onStateChange(this.getSnapshot());
        return;
      }

      for (const track of stream.getAudioTracks()) {
        track.enabled = false;
      }
      this.localStream = stream;
      this.hasMic = true;
      this.optedIn = true;
      this.openMic = false;
      this.pttHeldByKey = false;
      this.pttHeldByButton = false;
      this._activating = false;
      this._emitLocalVoiceState("muted");
    } catch (err) {
      this._activating = false;
      if (!this.room || !this.bothPlayersPresent()) {
        this.onStateChange(this.getSnapshot());
        return;
      }
      this.localStream = null;
      this.hasMic = false;
      this.optedIn = true;
      this.openMic = false;
      this.pttHeldByKey = false;
      this.pttHeldByButton = false;

      const name = err?.name || "";
      if (name === "NotAllowedError" || name === "PermissionDeniedError") {
        this.diagnosticWarning = "Permesso microfono negato: sei in Solo ascolto.";
      } else {
        this.diagnosticWarning = "Nessun microfono rilevato: sei in Solo ascolto.";
      }
      this.onToast(this.diagnosticWarning);
      this._emitLocalVoiceState("listen_only");
    }

    this._reconcilePeerConnection();
    this.onStateChange(this.getSnapshot());
  }

  deactivate({ notifyServer = true } = {}) {
    this._activating = false;
    this.optedIn = false;
    this.hasMic = false;
    this.openMic = false;
    this.pttHeldByKey = false;
    this.pttHeldByButton = false;
    this.diagnosticWarning = null;

    if (this.localStream) {
      for (const track of this.localStream.getTracks()) {
        track.stop();
      }
      this.localStream = null;
    }

    this._teardownPeer();
    this.p2pStatus = "idle";

    if (notifyServer && this.room) {
      this._emitLocalVoiceState("off");
    } else {
      this._lastSentVoiceState = "off";
    }
    this.onStateChange(this.getSnapshot());
  }

  retryPeer() {
    if (!this.optedIn || !this.room || !this.bothPlayersPresent()) return;
    const partnerState = this.getPartnerSlot()?.voiceState || "off";
    if (partnerState === "off") return;

    this.diagnosticWarning = null;
    this._teardownPeer();
    if (this.room.mySide === "A") {
      this._startOffer();
    } else {
      this.p2pStatus = "connecting";
      this.sendSignal({ kind: "renegotiate" });
    }
    this.onStateChange(this.getSnapshot());
  }

  setPttKey(held) {
    const next = Boolean(held);
    if (next && !this.canUsePttKey()) return;
    if (this.pttHeldByKey === next) return;
    const wasTransmitting = this.isTransmitting();
    this.pttHeldByKey = next;
    this._applyTransmissionState({
      fromPttEdge: !this.openMic && wasTransmitting !== this.isTransmitting(),
    });
  }

  setPttButton(held) {
    const next = Boolean(held);
    if (next && !this.canUsePttKey()) return;
    if (this.pttHeldByButton === next) return;
    const wasTransmitting = this.isTransmitting();
    this.pttHeldByButton = next;
    this._applyTransmissionState({
      fromPttEdge: !this.openMic && wasTransmitting !== this.isTransmitting(),
    });
  }

  releaseAllPtt() {
    if (!this.pttHeldByKey && !this.pttHeldByButton) return;
    const wasTransmitting = this.isTransmitting();
    this.pttHeldByKey = false;
    this.pttHeldByButton = false;
    this._applyTransmissionState({
      fromPttEdge: !this.openMic && wasTransmitting !== this.isTransmitting(),
    });
  }

  setOpenMic(enabled) {
    if (!this.canTransmit()) return;
    const next = Boolean(enabled);
    if (this.openMic === next) return;
    this.openMic = next;
    if (!next) {
      this.pttHeldByKey = false;
      this.pttHeldByButton = false;
    }
    this._applyTransmissionState({ fromPttEdge: false });
  }

  setBeepEnabled(enabled) {
    this.beepEnabled = Boolean(enabled);
    localStorage.setItem(STORAGE_BEEP, this.beepEnabled ? "1" : "0");
    this.onStateChange(this.getSnapshot());
  }

  setPartnerVolume(volume) {
    const num = Number(volume);
    this.partnerVolume = Number.isFinite(num) ? Math.min(1, Math.max(0, num)) : 1;
    localStorage.setItem(STORAGE_VOLUME, String(this.partnerVolume));
    this._applyAudioOutputSettings();
    this.onStateChange(this.getSnapshot());
  }

  togglePartnerMuted() {
    this.partnerMuted = !this.partnerMuted;
    localStorage.setItem(STORAGE_PARTNER_MUTED, this.partnerMuted ? "1" : "0");
    this._applyAudioOutputSettings();
    this.onStateChange(this.getSnapshot());
  }

  async handleSignal(fromSide, signal) {
    if (!this.optedIn || !this.room || !this.bothPlayersPresent()) return;
    if (!signal || fromSide === this.room.mySide) return;

    const gen = this.sessionGen;
    try {
      if (signal.kind === "renegotiate") {
        if (this.room.mySide === "A" && this.getPartnerSlot()?.voiceState !== "off") {
          this._teardownPeer();
          await this._startOffer();
        }
        return;
      }

      if (signal.kind === "offer" && this.room.mySide === "B") {
        this._teardownPeer();
        const localGen = this.sessionGen;
        const pc = this._createPeerConnection(localGen);
        this.pc = pc;
        this.p2pStatus = "connecting";
        this.onStateChange(this.getSnapshot());

        await pc.setRemoteDescription(new RTCSessionDescription(signal.sdp));
        if (localGen !== this.sessionGen) return;

        await this._attachLocalAudioToAnswer(pc);
        await this._flushPendingCandidates(pc, localGen);
        if (localGen !== this.sessionGen) return;

        const answer = await pc.createAnswer();
        await pc.setLocalDescription(answer);
        if (localGen !== this.sessionGen) return;

        this.sendSignal({ kind: "answer", sdp: pc.localDescription });
        return;
      }

      if (signal.kind === "answer" && this.room.mySide === "A" && this.pc) {
        await this.pc.setRemoteDescription(new RTCSessionDescription(signal.sdp));
        if (gen !== this.sessionGen) return;
        await this._flushPendingCandidates(this.pc, gen);
        return;
      }

      if (signal.kind === "ice" && signal.candidate) {
        if (this.pc && this.pc.remoteDescription) {
          await this.pc.addIceCandidate(new RTCIceCandidate(signal.candidate));
        } else {
          this.pendingCandidates.push(signal.candidate);
        }
      }
    } catch {
      if (gen === this.sessionGen && this.p2pStatus !== "connected") {
        this.p2pStatus = "failed";
        this.diagnosticWarning = "Errore nella negoziazione P2P. Premi Riprova P2P.";
        this.onStateChange(this.getSnapshot());
      }
    }
  }

  _reconcilePeerConnection() {
    if (!this.optedIn || !this.bothPlayersPresent()) {
      this._teardownPeer();
      this.p2pStatus = "idle";
      return;
    }

    const partnerState = this.getPartnerSlot()?.voiceState || "off";
    if (partnerState === "off") {
      this._teardownPeer();
      this.p2pStatus = "waiting_partner";
      return;
    }

    if (!this.pc) {
      if (this.room.mySide === "A") {
        this._startOffer();
      } else {
        this.p2pStatus = "connecting";
      }
    }
  }

  async _startOffer() {
    this._teardownPeer();
    const localGen = this.sessionGen;
    const pc = this._createPeerConnection(localGen);
    this.pc = pc;
    this.p2pStatus = "connecting";
    this.diagnosticWarning = null;
    this.onStateChange(this.getSnapshot());

    try {
      const micTrack = this.localStream?.getAudioTracks()?.[0] || null;
      if (micTrack) {
        pc.addTrack(micTrack, this.localStream);
      } else {
        pc.addTransceiver("audio", { direction: "recvonly" });
      }

      const offer = await pc.createOffer();
      if (localGen !== this.sessionGen) return;
      await pc.setLocalDescription(offer);
      if (localGen !== this.sessionGen) return;

      this.sendSignal({ kind: "offer", sdp: pc.localDescription });
    } catch {
      if (localGen === this.sessionGen) {
        this.p2pStatus = "failed";
        this.diagnosticWarning = "Impossibile avviare la chiamata P2P.";
        this.onStateChange(this.getSnapshot());
      }
    }
  }

  async _attachLocalAudioToAnswer(pc) {
    const micTrack = this.localStream?.getAudioTracks()?.[0] || null;
    if (!micTrack) return;

    const transceivers = pc.getTransceivers ? pc.getTransceivers() : [];
    const audioTransceiver = transceivers.find(
      (t) => t.receiver?.track?.kind === "audio" || t.mid !== null
    );
    if (audioTransceiver) {
      await audioTransceiver.sender.replaceTrack(micTrack);
      const remoteRecv = audioTransceiver.direction === "recvonly" || audioTransceiver.currentDirection === "sendonly";
      audioTransceiver.direction = remoteRecv ? "sendrecv" : "sendonly";
    } else {
      pc.addTrack(micTrack, this.localStream);
    }
  }

  _createPeerConnection(localGen) {
    const pc = new RTCPeerConnection({ iceServers: this.iceServers });
    this.pendingCandidates = [];

    pc.onicecandidate = (event) => {
      if (localGen !== this.sessionGen || !event.candidate) return;
      this.sendSignal({ kind: "ice", candidate: event.candidate });
    };

    pc.ontrack = (event) => {
      if (localGen !== this.sessionGen) return;
      const stream = event.streams?.[0] || new MediaStream([event.track]);
      this.remoteAudio.srcObject = stream;
      this._applyAudioOutputSettings();
      this.remoteAudio.play().catch(() => {});
    };

    const handleStateChange = () => {
      if (localGen !== this.sessionGen) return;
      const state = pc.connectionState || pc.iceConnectionState;
      if (state === "connected" || state === "completed") {
        this.p2pStatus = "connected";
        this.diagnosticWarning = null;
      } else if (state === "failed") {
        this.p2pStatus = "failed";
        this.diagnosticWarning =
          "Connessione P2P diretta bloccata dal router/rete (NAT simmetrico).";
        this.onToast(this.diagnosticWarning);
      } else if (state === "connecting" || state === "checking" || state === "new") {
        this.p2pStatus = "connecting";
      }
      this.onStateChange(this.getSnapshot());
    };

    pc.onconnectionstatechange = handleStateChange;
    pc.oniceconnectionstatechange = handleStateChange;
    return pc;
  }

  async _flushPendingCandidates(pc, localGen) {
    while (this.pendingCandidates.length > 0) {
      if (localGen !== this.sessionGen) return;
      const cand = this.pendingCandidates.shift();
      try {
        await pc.addIceCandidate(new RTCIceCandidate(cand));
      } catch {
        // Ignore stale candidates
      }
    }
  }

  _teardownPeer() {
    this.sessionGen += 1;
    this.pendingCandidates = [];
    if (this.pc) {
      this.pc.onicecandidate = null;
      this.pc.ontrack = null;
      this.pc.onconnectionstatechange = null;
      this.pc.oniceconnectionstatechange = null;
      try {
        this.pc.close();
      } catch {
        // Ignore close errors
      }
      this.pc = null;
    }
    if (this.remoteAudio.srcObject) {
      this.remoteAudio.srcObject = null;
    }
  }

  _applyTransmissionState({ fromPttEdge }) {
    const active = this.isTransmitting();
    if (this.localStream) {
      for (const track of this.localStream.getAudioTracks()) {
        track.enabled = active;
      }
    }
    if (fromPttEdge && this.beepEnabled) {
      this._playPttBeep(active);
    }
    this._emitLocalVoiceState(this.computeLocalVoiceState());
    this.onStateChange(this.getSnapshot());
  }

  _emitLocalVoiceState(state) {
    this._lastSentVoiceState = state;
    this.sendVoiceState(state);
  }

  _applyAudioOutputSettings() {
    this.remoteAudio.volume = this.partnerVolume;
    this.remoteAudio.muted = this.partnerMuted;
  }

  _ensureAudioContext() {
    const Ctx = window.AudioContext || window.webkitAudioContext;
    if (!Ctx) return null;
    if (!this.audioCtx) {
      this.audioCtx = new Ctx();
    }
    if (this.audioCtx.state === "suspended") {
      this.audioCtx.resume().catch(() => {});
    }
    return this.audioCtx;
  }

  _playPttBeep(isStart) {
    const ctx = this._ensureAudioContext();
    if (!ctx) return;
    try {
      const now = ctx.currentTime;
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "sine";
      osc.frequency.setValueAtTime(isStart ? 880 : 620, now);
      osc.frequency.exponentialRampToValueAtTime(isStart ? 1046 : 480, now + 0.04);

      gain.gain.setValueAtTime(0.055, now);
      gain.gain.exponentialRampToValueAtTime(0.001, now + 0.045);

      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(now);
      osc.stop(now + 0.05);
    } catch {
      // Ignore Web Audio errors
    }
  }
}
