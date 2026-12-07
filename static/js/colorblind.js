/**
 * Shared colorblind accessibility mapping (letter + procedural texture per piece/color).
 * Used by both the 3D scene (CanvasTexture) and the 2D card grid (data URL).
 */

export const PIECE_ACCESSIBILITY = {
  "#8b5a2b": { letter: "A", texture: "pallini" },
  "#f8fafc": { letter: "B", texture: "liscio" },
  "#94a3b8": { letter: "C", texture: "rumore" },
  "#111827": { letter: "D", texture: "liscio" },
  "#22c55e": { letter: "E", texture: "strisce_diag" },
  "#f472b6": { letter: "F", texture: "ondine" },
  "#a855f7": { letter: "G", texture: "spirale" },
  "#f97316": { letter: "H", texture: "triangolini" },
  "#facc15": { letter: "I", texture: "scacchiera" },
  "#ef4444": { letter: "J", texture: "strisce_dritt" },
  "#3b82f6": { letter: "K", texture: "smile" },
};

function isLightHex(hex) {
  const n = parseInt(hex.slice(1), 16);
  const r = (n >> 16) & 255;
  const g = (n >> 8) & 255;
  const b = n & 255;
  const lum = (0.299 * r + 0.587 * g + 0.114 * b) / 255;
  return lum > 0.58;
}

function drawPattern(ctx, size, textureName, fgColor, bgSubtle) {
  ctx.save();
  ctx.fillStyle = fgColor;
  ctx.strokeStyle = fgColor;

  if (textureName === "pallini") {
    const step = size / 4;
    for (let y = step / 2; y < size; y += step) {
      for (let x = step / 2; x < size; x += step) {
        ctx.beginPath();
        ctx.arc(x, y, size * 0.055, 0, Math.PI * 2);
        ctx.fill();
      }
    }
  } else if (textureName === "strisce_diag") {
    ctx.lineWidth = size * 0.075;
    const step = size / 4;
    for (let i = -size; i < size * 2; i += step) {
      ctx.beginPath();
      ctx.moveTo(i, 0);
      ctx.lineTo(i + size, size);
      ctx.stroke();
    }
  } else if (textureName === "strisce_dritt") {
    ctx.lineWidth = size * 0.075;
    const step = size / 4;
    for (let x = step / 2; x < size; x += step) {
      ctx.beginPath();
      ctx.moveTo(x, 0);
      ctx.lineTo(x, size);
      ctx.stroke();
    }
  } else if (textureName === "triangolini") {
    const step = size / 3;
    const r = size * 0.095;
    for (let row = 0; row < 3; row++) {
      for (let col = 0; col < 3; col++) {
        const cx = (col + 0.5) * step;
        const cy = (row + 0.55) * step;
        ctx.beginPath();
        ctx.moveTo(cx, cy - r);
        ctx.lineTo(cx + r * 0.9, cy + r * 0.75);
        ctx.lineTo(cx - r * 0.9, cy + r * 0.75);
        ctx.closePath();
        ctx.fill();
      }
    }
  } else if (textureName === "ondine") {
    ctx.lineWidth = size * 0.055;
    const rows = 4;
    const stepY = size / rows;
    const amp = size * 0.065;
    for (let r = 0; r < rows; r++) {
      const y0 = (r + 0.5) * stepY;
      ctx.beginPath();
      for (let x = 0; x <= size; x += 4) {
        const y = y0 + Math.sin((x / size) * Math.PI * 4) * amp;
        if (x === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      }
      ctx.stroke();
    }
  } else if (textureName === "rumore") {
    // Deterministic white-noise speckles
    let seed = 1337;
    const rand = () => {
      seed = (seed * 1664525 + 1013904223) >>> 0;
      return seed / 4294967296;
    };
    const dot = Math.max(2, Math.round(size * 0.04));
    for (let i = 0; i < 110; i++) {
      ctx.fillStyle = i % 2 === 0 ? fgColor : bgSubtle;
      const x = Math.floor(rand() * (size - dot));
      const y = Math.floor(rand() * (size - dot));
      ctx.fillRect(x, y, dot, dot);
    }
  } else if (textureName === "spirale") {
    ctx.lineWidth = size * 0.05;
    const cx = size / 2;
    const cy = size / 2;
    ctx.beginPath();
    const turns = 2.6;
    const steps = 90;
    for (let i = 0; i <= steps; i++) {
      const t = i / steps;
      const ang = t * Math.PI * 2 * turns;
      const rad = t * size * 0.44;
      const x = cx + Math.cos(ang) * rad;
      const y = cy + Math.sin(ang) * rad;
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    }
    ctx.stroke();
  } else if (textureName === "scacchiera") {
    const n = 4;
    const cell = size / n;
    for (let r = 0; r < n; r++) {
      for (let c = 0; c < n; c++) {
        if ((r + c) % 2 === 0) {
          ctx.fillRect(c * cell, r * cell, cell, cell);
        }
      }
    }
  } else if (textureName === "smile") {
    const cx = size / 2;
    const cy = size / 2;
    const r = size * 0.36;
    ctx.lineWidth = size * 0.055;
    ctx.beginPath();
    ctx.arc(cx, cy, r, 0, Math.PI * 2);
    ctx.stroke();
    // Eyes
    ctx.beginPath();
    ctx.arc(cx - r * 0.35, cy - r * 0.25, size * 0.045, 0, Math.PI * 2);
    ctx.arc(cx + r * 0.35, cy - r * 0.25, size * 0.045, 0, Math.PI * 2);
    ctx.fill();
    // Smile arc
    ctx.beginPath();
    ctx.arc(cx, cy + r * 0.05, r * 0.55, 0.15 * Math.PI, 0.85 * Math.PI);
    ctx.stroke();
  }
  // "liscio" draws no pattern
  ctx.restore();
}

export function createPieceFaceCanvas(hexColor, { size = 128, includeLetter = true } = {}) {
  const key = hexColor.toLowerCase();
  const info = PIECE_ACCESSIBILITY[key] || { letter: "?", texture: "liscio" };
  const canvas = document.createElement("canvas");
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext("2d");

  ctx.fillStyle = hexColor;
  ctx.fillRect(0, 0, size, size);

  const light = isLightHex(key);
  const patternFg = light ? "rgba(15, 23, 42, 0.26)" : "rgba(255, 255, 255, 0.28)";
  const patternAlt = light ? "rgba(255, 255, 255, 0.35)" : "rgba(15, 23, 42, 0.35)";
  drawPattern(ctx, size, info.texture, patternFg, patternAlt);

  if (includeLetter) {
    ctx.save();
    ctx.font = `900 ${Math.round(size * 0.44)}px system-ui, -apple-system, sans-serif`;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.lineJoin = "round";
    ctx.lineWidth = Math.max(3, Math.round(size * 0.09));
    ctx.strokeStyle = light ? "rgba(255, 255, 255, 0.92)" : "rgba(15, 23, 42, 0.92)";
    ctx.fillStyle = light ? "#0f172a" : "#ffffff";
    ctx.strokeText(info.letter, size / 2, size / 2 + size * 0.02);
    ctx.fillText(info.letter, size / 2, size / 2 + size * 0.02);
    ctx.restore();
  }

  return canvas;
}

const _dataUrlCache = new Map();

export function getCardCellPatternDataUrl(hexColor) {
  const key = hexColor.toLowerCase();
  if (_dataUrlCache.has(key)) return _dataUrlCache.get(key);
  const canvas = createPieceFaceCanvas(hexColor, { size: 64, includeLetter: false });
  const url = canvas.toDataURL("image/png");
  _dataUrlCache.set(key, url);
  return url;
}
