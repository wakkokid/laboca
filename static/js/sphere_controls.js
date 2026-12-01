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
        <circle cx="100" cy="100" r="54" fill="url(#sphereGrad)" stroke="#475569" stroke-width="1.5" />
        <!-- Latitude & Longitude guides -->
        <ellipse cx="100" cy="100" rx="54" ry="18" fill="none" stroke="#64748b" stroke-width="1" stroke-dasharray="3 3" opacity="0.6" />
        <ellipse cx="100" cy="100" rx="18" ry="54" fill="none" stroke="#64748b" stroke-width="1" stroke-dasharray="3 3" opacity="0.6" />

        <!-- PITCH UP (Top) -->
        <g class="sphere-btn" data-action="pitch_up" transform="translate(100, 22)">
          <circle r="17" fill="#273549" stroke="#38bdf8" stroke-width="1.5" />
          <path class="arrow-icon" d="M0 -7 L6 3 L2 3 L2 7 L-2 7 L-2 3 L-6 3 Z" fill="#f1f5f9" />
          <title>Pitch Su (inclina indietro)</title>
        </g>

        <!-- PITCH DOWN (Bottom) -->
        <g class="sphere-btn" data-action="pitch_down" transform="translate(100, 178)">
          <circle r="17" fill="#273549" stroke="#38bdf8" stroke-width="1.5" />
          <path class="arrow-icon" d="M0 7 L6 -3 L2 -3 L2 -7 L-2 -7 L-2 -3 L-6 -3 Z" fill="#f1f5f9" />
          <title>Pitch Giù (inclina avanti)</title>
        </g>

        <!-- YAW LEFT (Left) -->
        <g class="sphere-btn" data-action="yaw_left" transform="translate(22, 100)">
          <circle r="17" fill="#273549" stroke="#38bdf8" stroke-width="1.5" />
          <path class="arrow-icon" d="M-7 0 L3 -6 L3 -2 L7 -2 L7 2 L3 2 L3 6 Z" fill="#f1f5f9" />
          <title>Yaw Sinistra (ruota a sinistra)</title>
        </g>

        <!-- YAW RIGHT (Right) -->
        <g class="sphere-btn" data-action="yaw_right" transform="translate(178, 100)">
          <circle r="17" fill="#273549" stroke="#38bdf8" stroke-width="1.5" />
          <path class="arrow-icon" d="M7 0 L-3 -6 L-3 -2 L-7 -2 L-7 2 L-3 2 L-3 6 Z" fill="#f1f5f9" />
          <title>Yaw Destra (ruota a destra)</title>
        </g>

        <!-- ROLL CCW (Top-Left curved) -->
        <g class="sphere-btn" data-action="roll_ccw" transform="translate(42, 42)">
          <circle r="16" fill="#273549" stroke="#f59e0b" stroke-width="1.5" />
          <path class="arrow-icon" d="M4 -5 A6 6 0 1 0 5 4" fill="none" stroke="#f1f5f9" stroke-width="2.2" stroke-linecap="round" />
          <path class="arrow-icon" d="M4 -8 L0 -4 L6 -3 Z" fill="#f1f5f9" />
          <title>Roll Antiorario</title>
        </g>

        <!-- ROLL CW (Top-Right curved) -->
        <g class="sphere-btn" data-action="roll_cw" transform="translate(158, 42)">
          <circle r="16" fill="#273549" stroke="#f59e0b" stroke-width="1.5" />
          <path class="arrow-icon" d="M-4 -5 A6 6 0 1 1 -5 4" fill="none" stroke="#f1f5f9" stroke-width="2.2" stroke-linecap="round" />
          <path class="arrow-icon" d="M-4 -8 L0 -4 L-6 -3 Z" fill="#f1f5f9" />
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
