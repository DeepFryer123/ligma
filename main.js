// frontend/main.js
// Fetches /world and renders jellyfish as simple glowing spheres in Three.js.

const BACKEND = "http://localhost:5000";
const POLL_MS = 80;

let scene, camera, renderer, container;
let jellyMap = new Map(); // id -> mesh
let worldMeta = null;

init();
pollLoop();

function init(){
  container = document.getElementById('canvas-container');

  // Scene & camera
  scene = new THREE.Scene();
  scene.fog = new THREE.FogExp2(0x001022, 0.06);

  const width = container.clientWidth;
  const height = container.clientHeight;
  camera = new THREE.PerspectiveCamera(55, width / height, 0.1, 1000);
  camera.position.set(0, 10, 40);

  // Renderer
  renderer = new THREE.WebGLRenderer({ antialias: true });
  renderer.setSize(width, height);
  renderer.setPixelRatio(window.devicePixelRatio ? window.devicePixelRatio : 1);
  container.appendChild(renderer.domElement);

  // Lights (soft bluish ambient + a faint rim)
  const ambient = new THREE.AmbientLight(0x444a66, 0.6);
  scene.add(ambient);
  const rim = new THREE.DirectionalLight(0x88ccff, 0.25);
  rim.position.set(-1, 0.5, 0.7);
  scene.add(rim);

  // add some particles/volumetric specks to simulate plankton
  addSpeckField();

  window.addEventListener('resize', onResize);
  animate();
}

function addSpeckField() {
  const speckCount = 500;
  const geo = new THREE.BufferGeometry();
  const positions = new Float32Array(speckCount * 3);
  for (let i = 0; i < speckCount; i++) {
    positions[3*i + 0] = (Math.random() - 0.5) * 80;
    positions[3*i + 1] = (Math.random() - 0.5) * 40;
    positions[3*i + 2] = (Math.random() - 0.5) * 60;
  }
  geo.setAttribute('position', new THREE.BufferAttribute(positions, 3));
  const mat = new THREE.PointsMaterial({ size: 0.15, transparent: true, opacity: 0.4 });
  const points = new THREE.Points(geo, mat);
  scene.add(points);
}

function createJellyMesh(entity) {
  // simple glowing sphere with soft emissive material
  const radius = 0.6 + Math.min(1.2, Math.max(0.2, entity.energy * 0.6));
  const geo = new THREE.SphereGeometry(radius, 16, 12);
  const mat = new THREE.MeshStandardMaterial({
    color: 0xaad8ff,
    roughness: 0.6,
    metalness: 0.1,
    emissive: new THREE.Color(0x88c8ff).multiplyScalar(0.2 + entity.biolum * 0.8),
    emissiveIntensity: 0.7,
    transparent: true,
    opacity: 0.95
  });
  const mesh = new THREE.Mesh(geo, mat);
  mesh.userData.baseRadius = radius;
  scene.add(mesh);

  // optional soft point light that follows
  const light = new THREE.PointLight(0x88c8ff, 0.6 * entity.biolum, 6);
  mesh.add(light);
  return mesh;
}

async function pollLoop() {
  while (true) {
    try {
      const res = await fetch(BACKEND + "/world");
      const data = await res.json();
      worldMeta = data;
      document.getElementById('info').innerText = `Tick ${data.tick} — Jellyfish: ${data.stats.jelly_count}`;
      pushWorldToScene(data);
    } catch (e) {
      document.getElementById('info').innerText = `Backend unreachable (${e.message})`;
    }
    await sleep(POLL_MS);
  }
}

function pushWorldToScene(data) {
  const width = data.width;
  const depth = data.depth;
  const cell = data.cell_size || 1.0;

  // create/update meshes
  const ids = new Set();
  data.entities.forEach(ent => {
    ids.add(ent.id);
    if (!jellyMap.has(ent.id)) {
      const mesh = createJellyMesh(ent);
      jellyMap.set(ent.id, mesh);
    }
    const mesh = jellyMap.get(ent.id);
    const pos = simToWorldPosition(ent.x, ent.depth_idx, width, depth, cell);
    mesh.position.set(pos.x, pos.y, pos.z);
    // scale by energy slightly
    const s = 0.6 + Math.max(0.2, Math.min(1.6, ent.energy));
    mesh.scale.set(s, s, s);
    // tweak emissive intensity by energy/biolum
    const emissive = mesh.material.emissive;
    const intensity = 0.2 + (ent.biolum * 0.8) + Math.max(0, (ent.energy - 0.6) * 0.6);
    mesh.material.emissiveIntensity = intensity;
  });

  // remove meshes that no longer exist
  for (const [id, mesh] of jellyMap.entries()){
    if (!ids.has(id)){
      scene.remove(mesh);
      if (mesh.geometry) mesh.geometry.dispose();
      if (mesh.material) mesh.material.dispose();
      jellyMap.delete(id);
    }
  }
}

function simToWorldPosition(sx, sy, width, depth, cell) {
  // Map simulation grid (sx: 0..width, sy: 0..depth-1) to 3D coordinates:
  // x: centered horizontal, y: vertical height (surface near +Y), z: depth forward/back
  const x = (sx - width / 2) * cell;
  const normalizedDepth = sy / (depth - 1); // 0 near surface, 1 deep
  // map to world Y: surface => +10, bottom => -18 (tweak as you like)
  const y = (1.0 - normalizedDepth) * 16 - 4;
  // subtle z offset for parallax
  const z = (normalizedDepth - 0.5) * 40;
  return { x, y, z };
}

function animate() {
  requestAnimationFrame(animate);
  // gentle camera orbit
  const t = performance.now() * 0.0002;
  camera.position.x = Math.sin(t) * 28;
  camera.lookAt(0, 2, 0);
  renderer.render(scene, camera);
}

function onResize() {
  const width = container.clientWidth;
  const height = container.clientHeight;
  camera.aspect = width / height;
  camera.updateProjectionMatrix();
  renderer.setSize(width, height);
}

function sleep(ms){ return new Promise(res => setTimeout(res, ms)); }
