"""Local geometry preview powered by the gltfpack binary beside this folder."""
import argparse
import json
import os
import shutil
import struct
import subprocess
import tempfile
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from math import cos, pi, sin
from pathlib import Path
from threading import Lock
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parent
PACK = ROOT.parent / "gltfpack"
MAX_UPLOAD = 64 * 1024 * 1024
PACK_LOCK = Lock()
FBX_LOCK = Lock()


def find_blender():
    configured = os.environ.get("MESH_UI_BLENDER")
    candidates = [configured or shutil.which("blender")]
    if not configured:
        candidates.extend(sorted(
            Path.home().glob("Applications/blender-*/blender"), reverse=True))
    for candidate in candidates:
        if candidate and os.access(candidate, os.X_OK):
            return str(Path(candidate).resolve())
    return None


def convert_model(blender, data, input_format):
    if blender is None:
        raise ValueError("Cần Blender để dùng FBX. Đặt đường dẫn qua MESH_UI_BLENDER.")
    output_format = "glb" if input_format == "fbx" else "fbx"
    with FBX_LOCK, tempfile.TemporaryDirectory(prefix="mesh-ui-fbx-") as folder:
        source = Path(folder) / f"input.{input_format}"
        output = Path(folder) / f"output.{output_format}"
        source.write_bytes(data)
        result = subprocess.run([
            blender, "--background", "--factory-startup", "--disable-autoexec",
            "--threads", "2", "--python-exit-code", "1",
            "--python", str(ROOT / "convert_fbx.py"), "--", str(source), str(output),
        ], capture_output=True, timeout=90, cwd=folder)
        if result.returncode or not output.is_file():
            if result.stdout:
                print(result.stdout.decode(errors="replace").strip(), flush=True)
            if result.stderr:
                print(result.stderr.decode(errors="replace").strip(), flush=True)
            raise ValueError("Blender không chuyển đổi được mô hình. Kiểm tra định dạng tệp.")
        converted = output.read_bytes()
    if output_format == "glb" and len(converted) > MAX_UPLOAD:
        raise ValueError("GLB sau khi chuyển đổi vượt quá 64 MiB.")
    return converted


def sample_obj():
    rows, sides = 144, 32
    lines = []
    for row in range(rows):
        u = 2 * pi * row / rows
        for side in range(sides):
            v = 2 * pi * side / sides
            tube = 0.40 + 0.09 * cos(6 * u)
            radius = 1.28 + tube * cos(v)
            x, y, z = radius * cos(u), tube * sin(v) + 0.26 * cos(3 * u), radius * sin(u)
            lines.append(f"v {x:.6f} {y:.6f} {z:.6f}")
    for row in range(rows):
        for side in range(sides):
            a = row * sides + side + 1
            b = row * sides + (side + 1) % sides + 1
            c = ((row + 1) % rows) * sides + side + 1
            d = ((row + 1) % rows) * sides + (side + 1) % sides + 1
            lines.extend((f"f {a} {b} {c}", f"f {b} {d} {c}"))
    return ("\n".join(lines) + "\n").encode("ascii")


DEMO = sample_obj()


def prepare_input(data, extension):
    if extension == "obj":
        # Geometry mode ignores external material libraries and their textures.
        # Keep only the OBJ records needed to build triangle geometry.
        data = data.replace(b"\\\r\n", b"").replace(b"\\\n", b"")
        records = {b"v", b"vn", b"vt", b"f", b"o", b"g", b"s"}
        geometry = []
        for line in data.splitlines():
            fields = line.split(None, 1)
            if fields and fields[0] in records:
                geometry.append(line)
        return b"\n".join(geometry) + b"\n"

    try:
        magic, version, size, json_size, kind = struct.unpack_from("<4s4I", data)
        if (magic, version, size, kind) != (b"glTF", 2, len(data), 0x4E4F534A):
            raise ValueError("Tệp GLB không hợp lệ.")
        if json_size > len(data) - 20:
            raise ValueError("Tệp GLB không hợp lệ.")
        doc = json.loads(data[20:20 + json_size])
        if any(not item["uri"].startswith("data:")
               for key in ("buffers", "images") for item in doc.get(key, []) if "uri" in item):
            raise ValueError("GLB cần nhúng các tệp đi kèm.")
    except (struct.error, AttributeError, TypeError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("Tệp GLB không hợp lệ.") from exc
    return data


class ViewerHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def log_request(self, code="-", size="-"):
        if self.path != "/health":
            super().log_request(code, size)

    def send_data(self, code, data, content_type):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/demo":
            self.send_data(200, DEMO, "application/octet-stream")
        elif path == "/health":
            self.send_data(200, b"mesh-studio", "text/plain")
        elif path in ("/", "/index.html", "/viewer.js", "/style.css", "/icon.png"):
            super().do_GET()
        else:
            self.send_error(404)

    def do_POST(self):
        request = urlsplit(self.path)
        if request.path not in ("/preview", "/import-fbx", "/export-fbx", "/shutdown"):
            self.send_error(404)
            return
        if self.headers.get("Origin") != self.server.origin:
            self.send_error(403)
            return
        if request.path == "/shutdown":
            try:
                self.send_data(204, b"", "text/plain")
            finally:
                self.server.shutdown()
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            limit = 2 * MAX_UPLOAD if request.path == "/export-fbx" else MAX_UPLOAD
            if not 0 < length <= limit:
                raise ValueError(f"Tệp trống hoặc vượt quá {limit // (1024 * 1024)} MiB.")
            data = self.rfile.read(length)
            if request.path == "/import-fbx":
                preview = convert_model(self.server.blender, data, "fbx")
                self.send_data(200, preview, "model/gltf-binary")
                return
            if request.path == "/export-fbx":
                fbx = convert_model(self.server.blender, prepare_input(data, "glb"), "glb")
                self.send_data(200, fbx, "application/octet-stream")
                return

            query = parse_qs(request.query)
            extension = query["format"][0]
            ratio = int(query["ratio"][0])
            if extension not in ("obj", "glb") or not 1 <= ratio <= 100:
                raise ValueError("Chọn OBJ hoặc GLB và tỷ lệ từ 1 đến 100%.")
            data = prepare_input(data, extension)
            with PACK_LOCK, tempfile.TemporaryDirectory(prefix="mesh-ui-") as folder:
                source = Path(folder) / f"input.{extension}"
                output = Path(folder) / "preview.glb"
                source.write_bytes(data)
                command = [str(PACK), "-i", str(source), "-o", str(output),
                           "-noq", "-si", str(ratio / 100)]
                if ratio < 100:
                    command.append("-sa")
                result = subprocess.run(command, capture_output=True, timeout=45, cwd=folder)
                if result.returncode or not output.is_file():
                    details = result.stderr.decode(errors="replace").strip().splitlines()
                    raise ValueError(details[-1] if details else "gltfpack không đọc được tệp.")
                preview = output.read_bytes()
            self.send_data(200, preview, "model/gltf-binary")
        except (BrokenPipeError, ConnectionResetError):
            pass  # A newer slider request can replace this response.
        except (ValueError, KeyError) as exc:
            self.send_data(400, str(exc).encode(), "text/plain; charset=utf-8")
        except subprocess.TimeoutExpired:
            self.send_data(504, "Quá thời gian xử lý mô hình.".encode(), "text/plain; charset=utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    options = parser.parse_args()
    if not PACK.is_file():
        parser.error(f"Không tìm thấy {PACK}")
    with ThreadingHTTPServer(("127.0.0.1", options.port), ViewerHandler) as server:
        server.origin = f"http://127.0.0.1:{server.server_port}"
        server.blender = find_blender()
        print(f"Mở {server.origin}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
