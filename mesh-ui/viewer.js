"use strict";

const get = (id) => document.getElementById(id);
const slider = get("ratio");
const formatCount = new Intl.NumberFormat("vi-VN");
const initialCamera = { yaw: -0.45, pitch: 0.78, zoom: 1 };
const camera = { ...initialCamera };

function nodeMatrix(node) {
  if (node.matrix) return node.matrix;
  const [x, y, z, w] = node.rotation ?? [0, 0, 0, 1];
  const [a, b, c] = node.scale ?? [1, 1, 1];
  const [tx, ty, tz] = node.translation ?? [0, 0, 0];
  return [
    a * (1 - 2 * (y*y + z*z)), a * 2 * (x*y + z*w), a * 2 * (x*z - y*w), 0,
    b * 2 * (x*y - z*w), b * (1 - 2 * (x*x + z*z)), b * 2 * (y*z + x*w), 0,
    c * 2 * (x*z + y*w), c * 2 * (y*z - x*w), c * (1 - 2 * (x*x + y*y)), 0,
    tx, ty, tz, 1,
  ];
}

function multiply(left, right) {
  return right.map((_, i) => {
    const row = i % 4;
    const col = i - row;
    return left[row] * right[col] + left[row+4] * right[col+1] +
      left[row+8] * right[col+2] + left[row+12] * right[col+3];
  });
}

// Read the uncompressed triangle geometry produced by gltfpack -noq.
function readMesh(buffer) {
  const data = new DataView(buffer);
  const jsonSize = data.getUint32(12, true);
  const doc = JSON.parse(new TextDecoder().decode(new Uint8Array(buffer, 20, jsonSize)));
  const bin = 28 + jsonSize;
  const parts = [];
  let vertexCount = 0;
  function visit(id, parent) {
    const node = doc.nodes[id];
    const world = multiply(parent, nodeMatrix(node));
    for (const primitive of doc.meshes?.[node.mesh]?.primitives ?? []) {
      if ((primitive.mode ?? 4) !== 4 || primitive.attributes.POSITION == null) continue;
      const position = doc.accessors[primitive.attributes.POSITION];
      const indices = doc.accessors[primitive.indices];
      const count = indices?.count ?? position.count;
      parts.push({ position, indices, count, world });
      vertexCount += count;
    }
    for (const child of node.children ?? []) visit(child, world);
  }
  for (const root of doc.scenes?.[doc.scene ?? 0]?.nodes ?? []) visit(root, nodeMatrix({}));
  if (!vertexCount) throw new Error("Mô hình không có lưới tam giác để hiển thị.");

  const points = new Float32Array(vertexCount * 3);
  const min = [Infinity, Infinity, Infinity];
  const max = [-Infinity, -Infinity, -Infinity];
  let offset = 0;
  for (const { position, indices, count, world } of parts) {
    const posView = doc.bufferViews[position.bufferView];
    const origin = bin + (posView.byteOffset ?? 0) + (position.byteOffset ?? 0);
    const stride = posView.byteStride ?? 12;
    let readIndex = (i) => i;
    if (indices) {
      const view = doc.bufferViews[indices.bufferView];
      const base = bin + (view.byteOffset ?? 0) + (indices.byteOffset ?? 0);
      switch (indices.componentType) {
        case 5121: readIndex = (i) => data.getUint8(base + i); break;
        case 5123: readIndex = (i) => data.getUint16(base + i * 2, true); break;
        case 5125: readIndex = (i) => data.getUint32(base + i * 4, true); break;
        default: throw new Error("Định dạng chỉ mục không được hỗ trợ.");
      }
    }
    for (let i = 0; i < count; i++) {
      const addr = origin + readIndex(i) * stride;
      const x = data.getFloat32(addr, true);
      const y = data.getFloat32(addr + 4, true);
      const z = data.getFloat32(addr + 8, true);
      for (let axis = 0; axis < 3; axis++) {
        const value = world[axis] * x + world[axis+4] * y + world[axis+8] * z + world[axis+12];
        points[offset++] = value;
        min[axis] = Math.min(min[axis], value);
        max[axis] = Math.max(max[axis], value);
      }
    }
  }
  const center = min.map((low, axis) => (low + max[axis]) / 2);
  let radiusSquared = 0;
  for (let i = 0; i < points.length; i += 3) {
    const x = points[i] - center[0];
    const y = points[i + 1] - center[1];
    const z = points[i + 2] - center[2];
    radiusSquared = Math.max(radiusSquared, x*x + y*y + z*z);
  }
  const radius = Math.sqrt(radiusSquared) || 1;
  return { points, center, radius, count: vertexCount / 3 };
}

const vertex = `#version 300 es
layout(location = 0) in vec3 position;
uniform vec3 center;
uniform float scale;
uniform vec2 viewport;
uniform vec2 yaw;
uniform vec2 pitch;
out vec3 viewPosition;
out vec3 barycentric;
void main() {
  vec3 p = (position - center) * scale;
  vec3 q = vec3(yaw.x*p.x + yaw.y*p.z, p.y, -yaw.y*p.x + yaw.x*p.z);
  viewPosition = vec3(q.x, pitch.x*q.y - pitch.y*q.z, pitch.y*q.y + pitch.x*q.z);
  gl_Position = vec4(viewPosition.xy * viewport, -viewPosition.z * 0.19, 1.0);
  int corner = gl_VertexID % 3;
  barycentric = vec3(float(corner == 0), float(corner == 1), float(corner == 2));
}`;

const fragment = `#version 300 es
precision highp float;
in vec3 viewPosition;
in vec3 barycentric;
uniform vec3 tint;
uniform bool drawEdges;
out vec4 pixel;
void main() {
  vec3 normal = normalize(cross(dFdx(viewPosition), dFdy(viewPosition)));
  float diffuse = max(dot(normal, normalize(vec3(-0.4, 0.72, 0.85))), 0.0);
  vec3 face = tint * (0.30 + 0.70 * diffuse);
  vec3 distance = smoothstep(vec3(0.0), fwidth(barycentric) * 1.15, barycentric);
  float interior = min(distance.x, min(distance.y, distance.z));
  vec3 edge = mix(face, vec3(0.05, 0.16, 0.16), 0.63);
  pixel = vec4(drawEdges ? mix(edge, face, interior) : face, 1.0);
}`;

function createView(id, tint) {
  const canvas = get(id);
  const gl = canvas.getContext("webgl2", { alpha: true, antialias: true });
  if (!gl) throw new Error("Trình duyệt cần bật WebGL 2 để hiển thị lưới.");
  const program = gl.createProgram();
  for (const [type, source] of [[gl.VERTEX_SHADER, vertex], [gl.FRAGMENT_SHADER, fragment]]) {
    const shader = gl.createShader(type);
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(shader));
    gl.attachShader(program, shader);
    gl.deleteShader(shader);
  }
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(program));
  gl.useProgram(program);
  const uniform = Object.fromEntries(
    ["tint", "center", "scale", "viewport", "yaw", "pitch", "drawEdges"]
      .map((key) => [key, gl.getUniformLocation(program, key)])
  );
  gl.uniform3fv(uniform.tint, tint);
  gl.enable(gl.DEPTH_TEST);
  const buffer = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
  gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 0, 0);
  gl.enableVertexAttribArray(0);
  let count = 0;
  let frame;
  return {
    canvas,
    set(mesh, reference) {
      gl.bufferData(gl.ARRAY_BUFFER, mesh.points, gl.STATIC_DRAW);
      frame = reference;
      count = mesh.points.length / 3;
      get(id + "-count").textContent = formatCount.format(mesh.count) + " tam giác";
    },
    draw() {
      const dpi = Math.min(window.devicePixelRatio, 2);
      const width = Math.max(1, Math.round(canvas.clientWidth * dpi));
      const height = Math.max(1, Math.round(canvas.clientHeight * dpi));
      if (canvas.width !== width || canvas.height !== height) {
        canvas.width = width;
        canvas.height = height;
      }
      gl.viewport(0, 0, width, height);
      gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
      if (!frame) return;
      gl.uniform3fv(uniform.center, frame.center);
      gl.uniform1f(uniform.scale, camera.zoom * 0.88 / frame.radius);
      gl.uniform2f(uniform.viewport, Math.min(1, height / width), Math.min(1, width / height));
      gl.uniform2f(uniform.yaw, Math.cos(camera.yaw), Math.sin(camera.yaw));
      gl.uniform2f(uniform.pitch, Math.cos(camera.pitch), Math.sin(camera.pitch));
      gl.uniform1i(uniform.drawEdges, Number(get("wire").checked));
      gl.drawArrays(gl.TRIANGLES, 0, count);
    },
  };
}

function status(message, error = false) {
  get("status").textContent = message;
  get("status").classList.toggle("error", error);
}

async function preview(source, ratio, signal) {
  const response = await fetch(`/preview?format=${source.format}&ratio=${ratio}`, {
    method: "POST", body: source.data, signal,
  });
  if (!response.ok) throw new Error(await response.text());
  const glb = await response.arrayBuffer();
  return { ...readMesh(glb), glb };
}

async function start() {
  const original = createView("original", [0.69, 0.77, 0.83]);
  const reduced = createView("reduced", [0.40, 0.91, 0.74]);
  const views = [original, reduced];
  let drawPending = false;
  function redraw() {
    if (drawPending) return;
    drawPending = true;
    requestAnimationFrame(() => {
      drawPending = false;
      for (const view of views) view.draw();
    });
  }
  const observer = new ResizeObserver(redraw);
  for (const { canvas } of views) {
    observer.observe(canvas);
    canvas.addEventListener("pointerdown", (event) => {
      if (event.button === 0) canvas.setPointerCapture(event.pointerId);
    });
    canvas.addEventListener("pointermove", (event) => {
      if (!canvas.hasPointerCapture(event.pointerId)) return;
      camera.yaw += event.movementX * 0.012;
      camera.pitch = Math.max(-1.55, Math.min(1.55, camera.pitch + event.movementY * 0.012));
      redraw();
    });
    canvas.addEventListener("wheel", (event) => {
      event.preventDefault();
      camera.zoom = Math.max(0.35, Math.min(4, camera.zoom * Math.exp(-event.deltaY * 0.0015)));
      redraw();
    }, { passive: false });
  }
  get("wire").addEventListener("change", redraw);
  get("reset").addEventListener("click", () => {
    Object.assign(camera, initialCamera);
    redraw();
  });

  let source;
  let baseline;
  const exportButton = get("export");
  const fbxButton = get("export-fbx");
  let exportResult;
  let fbxBusy = false;
  let request = new AbortController();
  let timer;
  let revision = 0;
  let loadId = 0;

  function setExportAvailable(available) {
    exportButton.disabled = !available;
    fbxButton.disabled = !available || fbxBusy;
  }

  function download(blob, filename) {
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  exportButton.addEventListener("click", () => {
    const { glb, filename } = exportResult;
    download(new Blob([glb], { type: "model/gltf-binary" }), filename + ".glb");
  });

  fbxButton.addEventListener("click", async () => {
    const { glb, filename } = exportResult;
    const current = revision;
    fbxBusy = true;
    setExportAvailable(true);
    fbxButton.textContent = "Đang xuất FBX…";
    try {
      const response = await fetch("/export-fbx", { method: "POST", body: glb });
      if (!response.ok) throw new Error(await response.text());
      download(await response.blob(), filename + ".fbx");
    } catch (error) {
      if (current === revision) status(error.message, true);
    } finally {
      fbxBusy = false;
      fbxButton.textContent = "Xuất FBX";
      setExportAvailable(!exportButton.disabled);
    }
  });

  function showResult(mesh, ratio) {
    reduced.set(mesh, baseline);
    exportResult = {
      glb: mesh.glb,
      ratio,
      filename: `${source.name.replace(/\.(obj|glb|fbx)$/i, "")}-${ratio}pct`,
    };
    setExportAvailable(true);
    redraw();
    const percent = 100 * mesh.count / baseline.count;
    status(`Còn ${percent.toLocaleString("vi-VN", { maximumFractionDigits: 1 })}% số tam giác gốc`);
  }

  function schedule() {
    clearTimeout(timer);
    request.abort();
    const current = ++revision;
    const ratio = Number(slider.value);
    get("target").value = ratio + "%";
    if (ratio === 100) {
      showResult(baseline, ratio);
      return;
    }
    setExportAvailable(false);
    status("Đang cập nhật lưới…");
    timer = setTimeout(async () => {
      request = new AbortController();
      try {
        const result = await preview(source, ratio, request.signal);
        if (current === revision) showResult(result, ratio);
      } catch (error) {
        if (current === revision) status(error.message, true);
      }
    }, 170);
  }
  slider.addEventListener("input", schedule);

  async function open(next) {
    const current = ++loadId;
    ++revision;
    clearTimeout(timer);
    request.abort();
    request = new AbortController();
    slider.disabled = true;
    setExportAvailable(false);
    status("Đang đọc mô hình…");
    try {
      if (next.format === "fbx") {
        status("Đang chuyển đổi FBX…");
        const response = await fetch("/import-fbx", {
          method: "POST", body: next.data, signal: request.signal,
        });
        if (!response.ok) throw new Error(await response.text());
        next = { ...next, format: "glb", data: await response.blob() };
        if (current !== loadId) return;
      }
      const model = await preview(next, 100, request.signal);
      if (current !== loadId) return;
      source = next;
      baseline = model;
      get("name").textContent = next.name;
      Object.assign(camera, initialCamera);
      original.set(model, model);
      reduced.set(model, model);
      redraw();
      slider.disabled = false;
      schedule();
    } catch (error) {
      if (current !== loadId) return;
      slider.disabled = !baseline;
      setExportAvailable(exportResult?.ratio === Number(slider.value));
      status(error.message, true);
    }
  }

  get("file").addEventListener("change", (event) => {
    const file = event.target.files[0];
    event.target.value = "";
    if (!file) return;
    const extension = file.name.split(".").pop().toLowerCase();
    if (!["obj", "glb", "fbx"].includes(extension)) {
      status("Chọn tệp OBJ, GLB hoặc FBX.", true);
      return;
    }
    if (file.size > 64 * 1024 * 1024) {
      status("Tệp vượt quá 64 MiB.", true);
      return;
    }
    open({ name: file.name, format: extension, data: file });
  });

  const demo = await fetch("/demo");
  if (!demo.ok) throw new Error("Không tải được mô hình mẫu.");
  const data = await demo.blob();
  if (loadId === 0) await open({ name: "Mô hình mẫu", format: "obj", data });
}

get("quit").addEventListener("click", async (event) => {
  const button = event.currentTarget;
  button.disabled = true;
  try {
    const response = await fetch("/shutdown", { method: "POST" });
    if (!response.ok) throw new Error();
    document.querySelector("main").hidden = true;
    get("closed").hidden = false;
  } catch {
    status("Không tắt được Mesh Studio. Thử lại.", true);
    button.disabled = false;
  }
});

start().catch((error) => status(error.message, true));
