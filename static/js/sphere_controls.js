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

        <!-- PITCH UP (Wraps over top pole along meridian ellipse rx=20 ry=64) -->
        <g class="sphere-btn sphere-pitch-yaw" data-action="pitch_up">
          <circle cx="100" cy="44" r="26" fill="transparent" pointer-events="all" />
          <path class="arc-backing" d="M83.6 63.3 A 20 64 0 0 1 112.5 52.0" fill="none" stroke="#0f172a" stroke-width="9" stroke-linecap="round" opacity="0.75" />
          <path class="arc-shaft" d="M83.6 63.3 A 20 64 0 0 1 111.0 50.0" fill="none" stroke="#38bdf8" stroke-width="4.5" stroke-linecap="round" />
          <path class="arc-head" d="M117 58 L103 55 L114 43 Z" fill="#38bdf8" />
          <title>Pitch Su (inclina indietro)</title>
        </g>

        <!-- PITCH DOWN (Wraps under bottom pole along meridian ellipse rx=20 ry=64) -->
        <g class="sphere-btn sphere-pitch-yaw" data-action="pitch_down">
          <circle cx="100" cy="156" r="26" fill="transparent" pointer-events="all" />
          <path class="arc-backing" d="M83.6 136.7 A 20 64 0 0 0 112.5 148.0" fill="none" stroke="#0f172a" stroke-width="9" stroke-linecap="round" opacity="0.75" />
          <path class="arc-shaft" d="M83.6 136.7 A 20 64 0 0 0 111.0 150.0" fill="none" stroke="#38bdf8" stroke-width="4.5" stroke-linecap="round" />
          <path class="arc-head" d="M117 142 L114 157 L103 145 Z" fill="#38bdf8" />
          <title>Pitch Giù (inclina avanti)</title>
        </g>

        <!-- YAW LEFT (Wraps around left rim along equator ellipse rx=64 ry=20) -->
        <g class="sphere-btn sphere-pitch-yaw" data-action="yaw_left">
          <circle cx="44" cy="100" r="26" fill="transparent" pointer-events="all" />
          <path class="arc-backing" d="M63.3 116.4 A 64 20 0 0 1 52.0 87.5" fill="none" stroke="#0f172a" stroke-width="9" stroke-linecap="round" opacity="0.75" />
          <path class="arc-shaft" d="M63.3 116.4 A 64 20 0 0 1 50.0 89.0" fill="none" stroke="#38bdf8" stroke-width="4.5" stroke-linecap="round" />
          <path class="arc-head" d="M58 83 L55 97 L43 86 Z" fill="#38bdf8" />
          <title>Yaw Sinistra (ruota a sinistra)</title>
        </g>

        <!-- YAW RIGHT (Wraps around right rim along equator ellipse rx=64 ry=20) -->
        <g class="sphere-btn sphere-pitch-yaw" data-action="yaw_right">
          <circle cx="156" cy="100" r="26" fill="transparent" pointer-events="all" />
          <path class="arc-backing" d="M136.7 116.4 A 64 20 0 0 0 148.0 87.5" fill="none" stroke="#0f172a" stroke-width="9" stroke-linecap="round" opacity="0.75" />
          <path class="arc-shaft" d="M136.7 116.4 A 64 20 0 0 0 150.0 89.0" fill="none" stroke="#38bdf8" stroke-width="4.5" stroke-linecap="round" />
          <path class="arc-head" d="M142 83 L157 86 L145 97 Z" fill="#38bdf8" />
          <title>Yaw Destra (ruota a destra)</title>
        </g>

        <!-- ROLL CCW (Hugging top-left rim) -->
        <g class="sphere-btn sphere-roll" data-action="roll_ccw">
          <circle cx="40" cy="48" r="24" fill="transparent" pointer-events="all" />
          <path class="arc-backing" d="M58 34 A 78 78 0 0 0 30 66" fill="none" stroke="#0f172a" stroke-width="9" stroke-linecap="round" opacity="0.75" />
          <path class="arc-shaft" d="M58 34 A 78 78 0 0 0 32 64" fill="none" stroke="#f59e0b" stroke-width="4.5" stroke-linecap="round" />
          <path class="arc-head" d="M25 74 L27 58 L39 66 Z" fill="#f59e0b" />
          <title>Roll Antiorario</title>
        </g>

        <!-- ROLL CW (Hugging top-right rim) -->
        <g class="sphere-btn sphere-roll" data-action="roll_cw">
          <circle cx="160" cy="48" r="24" fill="transparent" pointer-events="all" />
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
