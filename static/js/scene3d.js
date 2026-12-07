import * as THREE from "three";

const RESERVE_SLOTS = [
  [-4.3, -2.5],
  [-4.3, 0.0],
  [-4.3, 2.5],
  [-6.8, -2.5],
  [-6.8, 0.0],
  [-6.8, 2.5],
  [4.3, -2.5],
  [4.3, 0.0],
  [4.3, 2.5],
  [6.8, -1.25],
  [6.8, 1.25],
];

export class LaBocaScene3D {
  constructor(container, callbacks) {
    this.container = container;
    this.callbacks = callbacks;
    this.mySide = "A";
    this.piecesData = [];
    this.pieceGroups = new Map();
    this.reserveIndexById = new Map();

    // Camera orbit state (degrees relative to player's front axis)
    this.azimuthDeg = 0;
    this.elevationDeg = 18;
    this.targetAzimuthDeg = 0;
    this.targetElevationDeg = 18;
    this.cameraDistance = 12.5;
    this.lookTarget = new THREE.Vector3(0, 1.3, 0);

    // Interaction state
    this.raycaster = new THREE.Raycaster();
    this.pointerNdc = new THREE.Vector2();
    this.groundPlane = new THREE.Plane(new THREE.Vector3(0, 1, 0), 0);
    this.dragMode = null; // "orbit" | "piece"
    this.dragPieceId = null;
    this.lastMoveCell = null;
    this.lastPointer = { x: 0, y: 0 };
    this.dragMoved = false;

    this._initThree();
    this._buildBoard();
    this._bindEvents();
    this._animate();
  }

  _initThree() {
    const w = this.container.clientWidth || 800;
    const h = this.container.clientHeight || 600;

    this.scene = new THREE.Scene();
    this.camera = new THREE.PerspectiveCamera(42, w / h, 0.1, 100);

    this.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    this.renderer.setSize(w, h);
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    this.container.appendChild(this.renderer.domElement);

    const ambient = new THREE.AmbientLight(0xffffff, 0.65);
    this.scene.add(ambient);

    const dirLight = new THREE.DirectionalLight(0xffffff, 0.9);
    dirLight.position.set(6, 14, 8);
    dirLight.castShadow = true;
    dirLight.shadow.mapSize.set(1024, 1024);
    this.scene.add(dirLight);

    const fillLight = new THREE.DirectionalLight(0x93c5fd, 0.35);
    fillLight.position.set(-8, 6, -8);
    this.scene.add(fillLight);

    this.piecesRoot = new THREE.Group();
    this.scene.add(this.piecesRoot);

    this.partnerHandTexture = this._createCartoonHandTexture();

    this.resizeObserver = new ResizeObserver(() => this._onResize());
    this.resizeObserver.observe(this.container);
  }

  _createCartoonHandTexture() {
    const canvas = document.createElement("canvas");
    canvas.width = 160;
    canvas.height = 160;
    const ctx = canvas.getContext("2d");

    // Soft amber glow behind the hand
    const glow = ctx.createRadialGradient(80, 78, 14, 80, 78, 72);
    glow.addColorStop(0, "rgba(245, 158, 11, 0.55)");
    glow.addColorStop(1, "rgba(245, 158, 11, 0)");
    ctx.fillStyle = glow;
    ctx.beginPath();
    ctx.arc(80, 78, 72, 0, Math.PI * 2);
    ctx.fill();

    ctx.lineCap = "round";
    ctx.lineJoin = "round";

    // Cartoon pinching hand (chess-piece grab pose from above)
    ctx.fillStyle = "#fef3c7";
    ctx.strokeStyle = "#0f172a";
    ctx.lineWidth = 6;

    ctx.beginPath();
    // Wrist base
    ctx.moveTo(62, 34);
    ctx.lineTo(98, 34);
    // Outer right edge -> pinky/ring curled side
    ctx.quadraticCurveTo(116, 48, 118, 74);
    // Index/middle fingers reaching down to pinch
    ctx.quadraticCurveTo(120, 104, 102, 128);
    ctx.quadraticCurveTo(93, 138, 86, 126);
    ctx.quadraticCurveTo(92, 108, 88, 92);
    // Gap between pinching fingers
    ctx.quadraticCurveTo(80, 86, 72, 94);
    // Thumb reaching down-right to pinch
    ctx.quadraticCurveTo(68, 112, 74, 126);
    ctx.quadraticCurveTo(66, 138, 56, 126);
    ctx.quadraticCurveTo(40, 104, 42, 74);
    ctx.quadraticCurveTo(44, 48, 62, 34);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();

    // Inner finger crease lines for cartoon readability
    ctx.lineWidth = 4;
    ctx.beginPath();
    ctx.moveTo(96, 62);
    ctx.quadraticCurveTo(104, 80, 102, 98);
    ctx.moveTo(62, 66);
    ctx.quadraticCurveTo(56, 82, 58, 96);
    ctx.stroke();

    // Amber cuff on wrist
    ctx.fillStyle = "#f59e0b";
    ctx.strokeStyle = "#0f172a";
    ctx.lineWidth = 5;
    ctx.beginPath();
    if (typeof ctx.roundRect === "function") {
      ctx.roundRect(54, 16, 52, 22, 8);
    } else {
      ctx.rect(54, 16, 52, 22);
    }
    ctx.fill();
    ctx.stroke();

    const tex = new THREE.CanvasTexture(canvas);
    tex.colorSpace = THREE.SRGBColorSpace;
    return tex;
  }

  _buildBoard() {
    // Base 4x4 platform
    const baseGeo = new THREE.BoxGeometry(4.16, 0.24, 4.16);
    const baseMat = new THREE.MeshStandardMaterial({
      color: 0x334155,
      roughness: 0.7,
      metalness: 0.1,
    });
    const baseMesh = new THREE.Mesh(baseGeo, baseMat);
    baseMesh.position.set(0, -0.12, 0);
    baseMesh.receiveShadow = true;
    this.scene.add(baseMesh);

    // 4x4 grid lines on top of Base
    const gridHelper = new THREE.GridHelper(4, 4, 0x94a3b8, 0x475569);
    gridHelper.position.set(0, 0.005, 0);
    this.scene.add(gridHelper);

    // Side A (+Z) and Side B (-Z) edge markers
    const stripGeo = new THREE.BoxGeometry(3.8, 0.06, 0.12);
    const stripA = new THREE.Mesh(
      stripGeo,
      new THREE.MeshBasicMaterial({ color: 0x38bdf8 })
    );
    stripA.position.set(0, 0.02, 2.12);
    this.scene.add(stripA);

    const stripB = new THREE.Mesh(
      stripGeo,
      new THREE.MeshBasicMaterial({ color: 0xf59e0b })
    );
    stripB.position.set(0, 0.02, -2.12);
    this.scene.add(stripB);

    // Subtle floor pads for Reserve areas
    const padGeo = new THREE.PlaneGeometry(5.2, 7.6);
    const padMat = new THREE.MeshBasicMaterial({
      color: 0x1e293b,
      transparent: true,
      opacity: 0.45,
      side: THREE.DoubleSide,
    });
    const leftPad = new THREE.Mesh(padGeo, padMat);
    leftPad.rotation.x = -Math.PI / 2;
    leftPad.position.set(-5.55, -0.02, 0);
    this.scene.add(leftPad);

    const rightPad = new THREE.Mesh(padGeo, padMat);
    rightPad.rotation.x = -Math.PI / 2;
    rightPad.position.set(5.55, -0.02, 0);
    this.scene.add(rightPad);
  }

  setSide(side) {
    this.mySide = side || "A";
  }

  setCameraPreset(preset) {
    if (preset === "front") {
      this.targetAzimuthDeg = 0;
      this.targetElevationDeg = 0;
    } else if (preset === "left45") {
      this.targetAzimuthDeg = -45;
    } else if (preset === "right45") {
      this.targetAzimuthDeg = 45;
    } else if (preset === "up60") {
      this.targetElevationDeg = 60;
    }
  }

  updatePieces(pieces) {
    this.piecesData = pieces;
    if (this.reserveIndexById.size === 0) {
      pieces.forEach((p, idx) => this.reserveIndexById.set(p.id, idx));
    }

    // Remove stale groups if any
    const activeIds = new Set(pieces.map((p) => p.id));
    for (const [id, group] of this.pieceGroups.entries()) {
      if (!activeIds.has(id)) {
        this.piecesRoot.remove(group);
        this.pieceGroups.delete(id);
      }
    }

    for (const piece of pieces) {
      let group = this.pieceGroups.get(piece.id);
      if (!group) {
        group = new THREE.Group();
        group.userData.pieceId = piece.id;
        this.piecesRoot.add(group);
        this.pieceGroups.set(piece.id, group);
      }
      this._rebuildPieceGroup(group, piece);
    }
  }

  _rebuildPieceGroup(group, piece) {
    while (group.children.length > 0) {
      const child = group.children.pop();
      if (child.geometry) child.geometry.dispose();
      if (child.material) child.material.dispose();
    }

    const isMine = piece.lockedBy === this.mySide;
    const isPartner = piece.lockedBy && piece.lockedBy !== this.mySide;

    const baseColor = new THREE.Color(piece.hexColor);
    const mat = new THREE.MeshStandardMaterial({
      color: baseColor,
      roughness: 0.45,
      metalness: 0.08,
      emissive: isMine ? new THREE.Color(0x38bdf8) : isPartner ? new THREE.Color(0xf59e0b) : new THREE.Color(0x000000),
      emissiveIntensity: isMine ? 0.35 : isPartner ? 0.25 : 0,
    });

    const isDarkPiece = piece.colorName === "black";
    const edgeMat = new THREE.LineBasicMaterial({
      color: isMine ? 0xffffff : isPartner ? 0xfbbf24 : isDarkPiece ? 0x94a3b8 : 0x0f172a,
      transparent: true,
      opacity: isMine || isPartner ? 0.95 : isDarkPiece ? 0.75 : 0.45,
    });

    const boxGeo = new THREE.BoxGeometry(0.95, 0.95, 0.95);
    const edgesGeo = new THREE.EdgesGeometry(boxGeo);
    const auraGeo = isPartner ? new THREE.BoxGeometry(1.12, 1.12, 1.12) : null;
    const auraMat = isPartner
      ? new THREE.MeshBasicMaterial({
          color: 0xf59e0b,
          transparent: true,
          opacity: 0.28,
          depthWrite: false,
        })
      : null;

    for (const [dx, dy, dz] of piece.voxels) {
      const cube = new THREE.Mesh(boxGeo, mat);
      // Local voxel mapping: +X right, +Y up (server z), -Z away (server y)
      cube.position.set(dx, dz, -dy);
      cube.castShadow = true;
      cube.receiveShadow = true;
      cube.userData.pieceId = piece.id;

      const edges = new THREE.LineSegments(edgesGeo, edgeMat);
      edges.raycast = () => {};
      cube.add(edges);

      if (isPartner && auraGeo && auraMat) {
        const aura = new THREE.Mesh(auraGeo, auraMat);
        aura.position.copy(cube.position);
        aura.raycast = () => {};
        aura.userData.isPartnerAura = true;
        group.add(aura);
      }

      group.add(cube);
    }

    if (isPartner) {
      const xs = piece.voxels.map((v) => v[0]);
      const ys = piece.voxels.map((v) => v[1]);
      const zs = piece.voxels.map((v) => v[2]);
      const cx = (Math.min(...xs) + Math.max(...xs)) / 2;
      const cz = -(Math.min(...ys) + Math.max(...ys)) / 2;
      const topY = Math.max(...zs) + 1.25;

      const handMat = new THREE.SpriteMaterial({
        map: this.partnerHandTexture,
        transparent: true,
        depthTest: false,
      });
      const handSprite = new THREE.Sprite(handMat);
      handSprite.position.set(cx, topY, cz);
      handSprite.scale.set(1.45, 1.45, 1);
      handSprite.renderOrder = 999;
      handSprite.raycast = () => {};
      handSprite.userData.isPartnerHand = true;
      handSprite.userData.baseY = topY;
      group.add(handSprite);
    }

    if (piece.onBase) {
      // Server (x, y, z) -> Three.js (x - 1.5, z + 0.5, 1.5 - y)
      group.position.set(piece.x - 1.5, piece.z + 0.5, 1.5 - piece.y);
      group.scale.setScalar(1);
    } else {
      const slotIdx = this.reserveIndexById.get(piece.id) ?? 0;
      const [rx, rz] = RESERVE_SLOTS[slotIdx % RESERVE_SLOTS.length];
      // Center the piece around its reserve slot
      const maxX = Math.max(...piece.voxels.map((v) => v[0]));
      const maxY = Math.max(...piece.voxels.map((v) => v[1]));
      group.position.set(rx - maxX * 0.38, 0.42, rz + maxY * 0.38);
      group.scale.setScalar(0.75);
    }
  }

  _bindEvents() {
    const dom = this.renderer.domElement;
    dom.style.touchAction = "none";
    dom.addEventListener("contextmenu", (e) => e.preventDefault());

    dom.addEventListener("pointerdown", (e) => {
      this._updatePointerNdc(e);
      this.lastPointer = { x: e.clientX, y: e.clientY };
      this.dragMoved = false;

      if (e.button === 2) {
        this.dragMode = "orbit";
        return;
      }

      if (e.button === 0) {
        this.raycaster.setFromCamera(this.pointerNdc, this.camera);
        const hits = this.raycaster.intersectObjects(this.piecesRoot.children, true);
        let pieceId = null;
        for (const hit of hits) {
          let obj = hit.object;
          while (obj && !obj.userData?.pieceId) {
            obj = obj.parent;
          }
          if (obj?.userData?.pieceId) {
            pieceId = obj.userData.pieceId;
            break;
          }
        }
        if (pieceId) {
          this.dragMode = "piece";
          this.dragPieceId = pieceId;
          this.lastMoveCell = null;
          this.callbacks.onSelectPiece(pieceId);
          return;
        }
        // Clicked empty space: allow orbiting & release any selected piece on simple click
        this.dragMode = "orbit";
      }
    });

    window.addEventListener("pointermove", (e) => {
      if (!this.dragMode) return;
      const dx = e.clientX - this.lastPointer.x;
      const dy = e.clientY - this.lastPointer.y;
      if (Math.hypot(dx, dy) > 4) this.dragMoved = true;

      if (this.dragMode === "orbit") {
        this.targetAzimuthDeg = THREE.MathUtils.clamp(
          this.targetAzimuthDeg - dx * 0.35,
          -45,
          45
        );
        this.targetElevationDeg = THREE.MathUtils.clamp(
          this.targetElevationDeg + dy * 0.35,
          0,
          60
        );
        this.lastPointer = { x: e.clientX, y: e.clientY };
      } else if (this.dragMode === "piece" && this.dragPieceId) {
        this._updatePointerNdc(e);
        this.raycaster.setFromCamera(this.pointerNdc, this.camera);
        const hitPoint = new THREE.Vector3();
        if (this.raycaster.ray.intersectPlane(this.groundPlane, hitPoint)) {
          this._handlePieceDrag(this.dragPieceId, hitPoint);
        }
      }
    });

    window.addEventListener("pointerup", (e) => {
      if (this.dragMode === "orbit" && !this.dragMoved && e.button === 0) {
        // Simple left-click on empty background releases currently selected piece
        this.callbacks.onDeselectAll();
      }
      if (this.dragMode === "piece" && this.dragPieceId && this.dragMoved) {
        this._updatePointerNdc(e);
        this.raycaster.setFromCamera(this.pointerNdc, this.camera);
        const hitPoint = new THREE.Vector3();
        if (this.raycaster.ray.intersectPlane(this.groundPlane, hitPoint)) {
          if (Math.abs(hitPoint.x) > 3.1 || Math.abs(hitPoint.z) > 3.1) {
            this.callbacks.onReturnToReserve(this.dragPieceId);
          }
        }
      }
      this.dragMode = null;
      this.dragPieceId = null;
      this.lastMoveCell = null;
    });
  }

  _handlePieceDrag(pieceId, hitPoint) {
    // Only snap onto Base when pointer is near the 4x4 Base
    if (Math.abs(hitPoint.x) > 3.0 || Math.abs(hitPoint.z) > 3.0) {
      return;
    }
    const piece = this.piecesData.find((p) => p.id === pieceId);
    if (!piece) return;

    const maxX = Math.max(...piece.voxels.map((v) => v[0]));
    const maxY = Math.max(...piece.voxels.map((v) => v[1]));

    const rawX = Math.round(hitPoint.x + 1.5 - maxX / 2);
    const rawY = Math.round(1.5 - hitPoint.z - maxY / 2);
    const gx = Math.max(0, Math.min(3 - maxX, rawX));
    const gy = Math.max(0, Math.min(3 - maxY, rawY));

    const key = `${gx},${gy}`;
    if (this.lastMoveCell !== key) {
      this.lastMoveCell = key;
      this.callbacks.onMovePiece(pieceId, gx, gy);
    }
  }

  _updatePointerNdc(e) {
    const rect = this.renderer.domElement.getBoundingClientRect();
    this.pointerNdc.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
    this.pointerNdc.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
  }

  _onResize() {
    const w = this.container.clientWidth;
    const h = this.container.clientHeight;
    if (!w || !h) return;
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
    this.renderer.setSize(w, h);
  }

  _updateCamera() {
    this.azimuthDeg += (this.targetAzimuthDeg - this.azimuthDeg) * 0.18;
    this.elevationDeg += (this.targetElevationDeg - this.elevationDeg) * 0.18;

    const azRad = THREE.MathUtils.degToRad(this.azimuthDeg);
    const elRad = THREE.MathUtils.degToRad(this.elevationDeg);
    const baseAngle = this.mySide === "A" ? 0 : Math.PI;
    const totalAz = baseAngle + azRad;

    const r = this.cameraDistance;
    const horiz = r * Math.cos(elRad);
    const x = horiz * Math.sin(totalAz);
    const z = horiz * Math.cos(totalAz);
    const y = this.lookTarget.y + r * Math.sin(elRad);

    this.camera.position.set(x, y, z);
    this.camera.lookAt(this.lookTarget);
  }

  _animate() {
    requestAnimationFrame(() => this._animate());
    const t = performance.now() * 0.004;
    for (const group of this.pieceGroups.values()) {
      for (const child of group.children) {
        if (child.userData.isPartnerHand) {
          child.position.y = child.userData.baseY + Math.sin(t) * 0.11;
        } else if (child.userData.isPartnerAura) {
          const pulse = 0.5 + 0.5 * Math.sin(t * 1.4);
          child.material.opacity = 0.18 + 0.16 * pulse;
          child.scale.setScalar(1.0 + 0.045 * pulse);
        }
      }
    }
    this._updateCamera();
    this.renderer.render(this.scene, this.camera);
  }
}
