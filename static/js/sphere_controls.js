/**
 * Sphere-hugging 6-arrow rotation widget (2 per Pitch, Yaw, Roll)
 * displayed when a piece is selected ("In Manipolazione").
 */
export class SphereControls {
  constructor(hostElement, { onRotate, onRelease, onReturnToReserve }) {
    this.host = hostElement;
    this.onRotate = onRotate;
    this.onRelease = onRelease;
    this.onReturnToReserve = onReturnToReserve;
    this.currentPieceName = "";
    this._render();
  }

  _render() {
    this.host.innerHTML = `
      <div class="sphere-title" id="sphere-piece-label">Ruota Pezzo</div>
      <svg class="sphere-svg" viewBox="0 0 200 200" aria-label="Controlli rotazione sfera">
        <defs>
          <radialGradient id="sphereGrad" cx="38%" cy="32%" r="65%">
            <stop offset="0%" stop-color="#475569" />
            <stop offset="65%" stop-color="#1e293b" />
            <stop offset="100%" stop-color="#0f172a" />
          </radialGradient>
        </defs>

        <!-- Central Sphere -->
        <circle cx="100" cy="100" r="64" fill="url(#sphereGrad)" stroke="#475569" stroke-width="1.5" />
        <!-- Latitude & Longitude guides -->
        <ellipse cx="100" cy="100" rx="64" ry="20" fill="none" stroke="#64748b" stroke-width="1" stroke-dasharray="3 3" opacity="0.55" />
        <ellipse cx="100" cy="100" rx="20" ry="64" fill="none" stroke="#64748b" stroke-width="1" stroke-dasharray="3 3" opacity="0.55" />
        <circle cx="100" cy="100" r="3.5" fill="#94a3b8" opacity="0.6" />

        <!-- PITCH UP (Hugging upper meridian) -->
        <g class="sphere-btn sphere-pitch-yaw" data-action="pitch_up">
          <path d="M97 88 Q87 64 100 41" fill="none" stroke="transparent" stroke-width="26" stroke-linecap="round" />
          <path class="arc-backing" d="M97 88 Q87 64 100 41" fill="none" stroke="#0f172a" stroke-width="9" stroke-linecap="round" opacity="0.75" />
          <path class="arc-shaft" d="M97 88 Q87 64 100 43" fill="none" stroke="#38bdf8" stroke-width="4.5" stroke-linecap="round" />
          <path class="arc-head" d="M100 32 L108 46 L93 45 Z" fill="#38bdf8" />
          <title>Pitch Su (inclina indietro)</title>
        </g>

        <!-- PITCH DOWN (Hugging lower meridian) -->
        <g class="sphere-btn sphere-pitch-yaw" data-action="pitch_down">
          <path d="M97 112 Q87 136 100 159" fill="none" stroke="transparent" stroke-width="26" stroke-linecap="round" />
          <path class="arc-backing" d="M97 112 Q87 136 100 159" fill="none" stroke="#0f172a" stroke-width="9" stroke-linecap="round" opacity="0.75" />
          <path class="arc-shaft" d="M97 112 Q87 136 100 157" fill="none" stroke="#38bdf8" stroke-width="4.5" stroke-linecap="round" />
          <path class="arc-head" d="M100 168 L93 155 L108 154 Z" fill="#38bdf8" />
          <title>Pitch Giù (inclina avanti)</title>
        </g>

        <!-- YAW LEFT (Hugging left equator) -->
        <g class="sphere-btn sphere-pitch-yaw" data-action="yaw_left">
          <path d="M88 103 Q64 113 41 100" fill="none" stroke="transparent" stroke-width="26" stroke-linecap="round" />
          <path class="arc-backing" d="M88 103 Q64 113 41 100" fill="none" stroke="#0f172a" stroke-width="9" stroke-linecap="round" opacity="0.75" />
          <path class="arc-shaft" d="M88 103 Q64 113 43 100" fill="none" stroke="#38bdf8" stroke-width="4.5" stroke-linecap="round" />
          <path class="arc-head" d="M32 100 L45 92 L46 107 Z" fill="#38bdf8" />
          <title>Yaw Sinistra (ruota a sinistra)</title>
        </g>

        <!-- YAW RIGHT (Hugging right equator) -->
        <g class="sphere-btn sphere-pitch-yaw" data-action="yaw_right">
          <path d="M112 103 Q136 113 159 100" fill="none" stroke="transparent" stroke-width="26" stroke-linecap="round" />
          <path class="arc-backing" d="M112 103 Q136 113 159 100" fill="none" stroke="#0f172a" stroke-width="9" stroke-linecap="round" opacity="0.75" />
          <path class="arc-shaft" d="M112 103 Q136 113 157 100" fill="none" stroke="#38bdf8" stroke-width="4.5" stroke-linecap="round" />
          <path class="arc-head" d="M168 100 L154 107 L155 92 Z" fill="#38bdf8" />
          <title>Yaw Destra (ruota a destra)</title>
        </g>

        <!-- ROLL CCW (Hugging top-left rim) -->
        <g class="sphere-btn sphere-roll" data-action="roll_ccw">
          <path d="M58 34 A 78 78 0 0 0 30 66" fill="none" stroke="transparent" stroke-width="24" stroke-linecap="round" />
          <path class="arc-backing" d="M58 34 A 78 78 0 0 0 30 66" fill="none" stroke="#0f172a" stroke-width="9" stroke-linecap="round" opacity="0.75" />
          <path class="arc-shaft" d="M58 34 A 78 78 0 0 0 32 64" fill="none" stroke="#f59e0b" stroke-width="4.5" stroke-linecap="round" />
          <path class="arc-head" d="M25 74 L27 58 L39 66 Z" fill="#f59e0b" />
          <title>Roll Antiorario</title>
        </g>

        <!-- ROLL CW (Hugging top-right rim) -->
        <g class="sphere-btn sphere-roll" data-action="roll_cw">
          <path d="M142 34 A 78 78 0 0 1 170 66" fill="none" stroke="transparent" stroke-width="24" stroke-linecap="round" />
          <path class="arc-backing" d="M142 34 A 78 78 0 0 1 170 66" fill="none" stroke="#0f172a" stroke-width="9" stroke-linecap="round" opacity="0.75" />
          <path class="arc-shaft" d="M142 34 A 78 78 0 0 1 168 64" fill="none" stroke="#f59e0b" stroke-width="4.5" stroke-linecap="round" />
          <path class="arc-head" d="M175 74 L161 66 L173 58 Z" fill="#f59e0b" />
          <title>Roll Orario</title>
        </g>
      </svg>
      <div class="sphere-actions">
        <button type="button" class="btn btn-primary" id="btn-release-piece">Posa</button>
        <button type="button" class="btn btn-secondary" id="btn-reserve-piece">In Riserva</button>
      </div>
    `;

    this.host.querySelectorAll(".sphere-btn").forEach((btn) => {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        const action = btn.getAttribute("data-action");
        if (action && this.onRotate) this.onRotate(action);
      });
    });

    this.host.querySelector("#btn-release-piece").addEventListener("click", (e) => {
      e.stopPropagation();
      if (this.onRelease) this.onRelease();
    });

    this.host.querySelector("#btn-reserve-piece").addEventListener("click", (e) => {
      e.stopPropagation();
      if (this.onReturnToReserve) this.onReturnToReserve();
    });
  }

  show(pieceName) {
    this.currentPieceName = pieceName;
    const label = this.host.querySelector("#sphere-piece-label");
    if (label) label.textContent = pieceName;
    this.host.classList.remove("hidden");
  }

  hide() {
    this.host.classList.add("hidden");
  }
}
