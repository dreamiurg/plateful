// Loaded only for a project with meshes. All coordinates, including the camera's up axis, follow the 3MF.
import * as THREE from "three";
import { OrbitControls } from "./three/OrbitControls.js";

function surface(w, d, keepOut) {
  const canvas = document.createElement("canvas");
  const scale = 512 / Math.max(w, d);
  canvas.width = Math.round(w * scale);
  canvas.height = Math.round(d * scale);
  const ctx = canvas.getContext("2d");
  ctx.setTransform(scale, 0, 0, -scale, 0, canvas.height);
  ctx.fillStyle = "#21232a";
  ctx.fillRect(0, 0, w, d);
  ctx.fillStyle = "#393b42";
  const step = Math.max(10, 1 / scale);
  for (let x = step; x < w; x += step) ctx.fillRect(x, 0, 0.5, d);
  for (let y = step; y < d; y += step) ctx.fillRect(0, y, w, 0.5);
  ctx.save();
  ctx.clip(new Path2D(keepOut), "evenodd");
  ctx.resetTransform();
  ctx.fillStyle = "#32282b";
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.rotate(-Math.PI / 4);
  ctx.fillStyle = "#b75b4b";
  for (let y = 0; y < 740; y += 12) ctx.fillRect(-512, y, 1024, 4);
  ctx.restore();
  ctx.strokeStyle = "#9a9ca4";
  ctx.strokeRect(0, 0, w, d);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  return texture;
}

export function preview(host, data, colours, fallback) {
  const scene = new THREE.Scene();
  const canvas = document.createElement("canvas");
  const context = canvas.getContext("webgl2", { antialias: true, alpha: true });
  if (!context) throw new Error("WebGL 2 unavailable");
  const renderer = new THREE.WebGLRenderer({ canvas, context, alpha: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  canvas.addEventListener("webglcontextlost", fallback);
  canvas.tabIndex = 0;
  canvas.setAttribute("aria-label", "3D plates. Drag or use arrow keys to rotate, scroll or press plus and minus to zoom.");
  host.replaceChildren(canvas);
  const camera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 50000);
  camera.up.set(0, 0, 1);
  const controls = new OrbitControls(camera, canvas);
  controls.maxPolarAngle = Math.PI * 0.48;
  controls.minPolarAngle = 0.01;
  controls.minZoom = 0.25;
  controls.maxZoom = 16;
  const sun = new THREE.DirectionalLight(0xfff7ee, 2.15);
  sun.castShadow = true;
  sun.shadow.autoUpdate = false;
  sun.shadow.mapSize.set(2048, 2048);
  sun.shadow.normalBias = 0.35;
  const rim = new THREE.PointLight(0xe1ecff);
  const sky = new THREE.HemisphereLight(0xffffff, 0xa0a0b0, 0.65);
  sky.position.set(0, 0, 1);
  scene.add(sun, rim, sky);

  const models = data.meshes.map(([xyz, indices], i) => {
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute("position", new THREE.BufferAttribute(xyz, 3));
    geometry.setIndex(new THREE.BufferAttribute(indices, 1));
    geometry.computeBoundingBox();
    const material = new THREE.MeshStandardMaterial({
      color: colours[i], roughness: 0.5, side: THREE.DoubleSide, flatShading: true,
    });
    const mesh = new THREE.Mesh(geometry, material);
    mesh.castShadow = mesh.receiveShadow = true;
    scene.add(mesh);
    return mesh;
  });
  const beds = new THREE.Group();
  scene.add(beds);
  let layout, frame, labels = [];
  function draw() {
    frame = 0;
    if (!layout || host.hidden) return;
    try { renderer.render(scene, camera); }
    catch { return fallback(); }
    for (const [label, point] of labels) {
      const v = point.clone().project(camera);
      label.style.left = (1 + v.x) * 50 + "%";
      label.style.top = (1 - v.y) * 50 + "%";
    }
  }
  const redraw = () => { frame ||= requestAnimationFrame(draw); };
  controls.addEventListener("change", redraw);
  canvas.onkeydown = (e) => {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    const delta = 0.12;
    const offset = camera.position.clone().sub(controls.target);
    const right = new THREE.Vector3().crossVectors(camera.up, offset).normalize();
    switch (e.key) {
      case "ArrowLeft": case "ArrowRight": offset.applyAxisAngle(camera.up, e.key === "ArrowLeft" ? delta : -delta); break;
      case "ArrowUp": case "ArrowDown": offset.applyAxisAngle(right, e.key === "ArrowUp" ? delta : -delta); break;
      case "+": case "=": camera.zoom = Math.min(controls.maxZoom, camera.zoom * 1.2); break;
      case "-": camera.zoom = Math.max(controls.minZoom, camera.zoom / 1.2); break;
      default: return;
    }
    e.preventDefault();
    camera.position.copy(controls.target).add(offset);
    camera.updateProjectionMatrix();
    controls.update();
    redraw();
  };

  function release(mesh) {
    mesh.material.map?.dispose();
    mesh.material.dispose();
    mesh.geometry.dispose();
  }
  function fit() {
    const { clientWidth: width, clientHeight: height } = host;
    if (!layout || !width || !height) return;
    renderer.setSize(width, height, false);
    const w = layout.w ?? data.w, d = layout.d ?? data.d;
    const n = layout.plates.length;
    const cols = Math.max(1, Math.min(n, Math.round(Math.sqrt(n * width * d / (height * w)))));
    const rows = Math.ceil(n / cols);
    const origins = new Map();
    beds.children.forEach(release);
    beds.clear();
    labels.forEach(([label]) => label.remove());
    const textures = new Map();
    labels = layout.plates.map(([k, , , keepOut], i) => {
      const row = Math.floor(i / cols), count = Math.min(cols, n - row * cols);
      const x = (i % cols - (count - 1) / 2) * w * 1.09;
      const y = ((rows - 1) / 2 - row) * d * 1.32;
      origins.set(k, [x - w / 2, y - d / 2]);
      if (!textures.has(keepOut)) textures.set(keepOut, surface(w, d, keepOut));
      const plate = new THREE.Mesh(new THREE.BoxGeometry(w, d, 4),
        new THREE.MeshStandardMaterial({ map: textures.get(keepOut), roughness: 0.85 }));
      plate.receiveShadow = true;
      plate.position.set(x, y, -2.05);
      beds.add(plate);
      const label = document.createElement("span");
      label.textContent = String(k + 1).padStart(2, "0");
      host.append(label);
      return [label, new THREE.Vector3(x, y - d * 0.55, -4)];
    });
    layout.poses.forEach(([k, x, y, angle], i) => {
      const [ox, oy] = origins.get(k);
      models[i].position.set(ox + x, oy + y, 0);
      models[i].rotation.z = THREE.MathUtils.degToRad(angle);
    });

    // Fit the tallest actual part as well as the beds, with room for the number below each.
    const box = new THREE.Box3().setFromObject(beds);
    for (const model of models) box.expandByObject(model);
    const center = box.getCenter(new THREE.Vector3());
    const span = box.getSize(new THREE.Vector3());
    const radius = span.length() * 0.6;
    const tilt = 0.69;
    const half = Math.max(span.x * height / width * 0.535, (span.y * Math.cos(tilt) + span.z * Math.sin(tilt)) * 0.57 + 12);
    const wide = half * width / height;
    Object.assign(camera, { top: half, bottom: -half, left: -wide, right: wide, zoom: 1, far: 8 * radius });
    camera.position.set(0, -Math.sin(tilt), Math.cos(tilt)).multiplyScalar(4 * radius).add(center);
    camera.updateProjectionMatrix();
    controls.target.copy(center);
    rim.position.set(radius * 0.25, radius * 0.9, radius);
    rim.intensity = radius * radius * 2.1;
    sun.position.set(-1.4 * radius, -0.85 * radius, 2 * radius);
    Object.assign(sun.shadow.camera, { left: -radius, right: radius, top: radius, bottom: -radius, far: radius * 5 });
    sun.shadow.camera.updateProjectionMatrix();
    sun.shadow.needsUpdate = true;
    controls.update();
    redraw();
  }
  const observer = new ResizeObserver(fit);
  observer.observe(host);
  return {
    show(next) {
      if (layout !== next) {
        layout = next;
        fit();
      }
    },
    fit,
    dispose() {
      observer.disconnect();
      cancelAnimationFrame(frame);
      canvas.removeEventListener("webglcontextlost", fallback);
      controls.dispose();
      models.forEach(release);
      beds.children.forEach(release);
      sun.shadow.dispose();
      renderer.dispose();
      renderer.forceContextLoss();
      host.replaceChildren();
    },
  };
}
