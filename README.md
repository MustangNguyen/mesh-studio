# Mesh Studio

Mesh Studio là giao diện chạy cục bộ trên Linux để xem và rút gọn lưới 3D. Hai khung xem dùng cùng góc nhìn để so sánh lưới gốc với lưới rút gọn. Thanh trượt đặt tỷ lệ tam giác mục tiêu từ 1% đến 100%. Giao diện hiển thị số tam giác thực tế sau khi xử lý.

- Nhập OBJ, GLB tự chứa và FBX.
- Xuất lưới trong khung bên phải thành GLB hoặc FBX.
- Mở cửa sổ riêng bằng Chrome hoặc Chromium. Nút **Thoát** dừng máy chủ cục bộ.

## Chạy trên Linux

1. Cài Python 3 và dùng trình duyệt hỗ trợ WebGL 2.
2. Tải `gltfpack-ubuntu.zip` từ [Meshoptimizer v1.3](https://github.com/zeux/meshoptimizer/releases/tag/v1.3). Giải nén rồi đặt tệp `gltfpack` ở thư mục gốc của repo, cạnh `README.md`. Chạy `chmod +x gltfpack` nếu cần.
3. Chạy một trong hai lệnh từ thư mục gốc:

   ```bash
   python3 mesh-ui/launch.py   # Cửa sổ riêng, dùng Chrome hoặc Chromium
   python3 mesh-ui/server.py   # Sau đó mở http://127.0.0.1:8765/
   ```

Để tạo biểu tượng mở app từ menu Linux, tạo tệp `~/.local/share/applications/io.meshstudio.MeshStudio.desktop` theo mẫu sau. Thay `/duong/dan/mesh-studio` bằng đường dẫn tuyệt đối đến repo trên máy.

```ini
[Desktop Entry]
Type=Application
Name=Mesh Studio
Exec=/usr/bin/python3 "/duong/dan/mesh-studio/mesh-ui/launch.py"
Icon=/duong/dan/mesh-studio/mesh-ui/icon.png
Terminal=false
Categories=Graphics;3DGraphics;
StartupWMClass=mesh-studio
```

## FBX

Mesh Studio gọi Blender để chuyển đổi FBX cho mô hình tĩnh. App tìm `blender` trong `PATH` hoặc trong `~/Applications/blender-*/blender`. Nếu cần chỉ định đường dẫn, đặt biến môi trường `MESH_UI_BLENDER` trước khi chạy app.

## Dự án tham chiếu

Tính năng tối ưu và rút gọn lưới dùng `gltfpack` của **Meshoptimizer**, do Arseny Kapoulkine phát triển. Mesh Studio bổ sung giao diện xem, điều chỉnh và xuất mô hình. Công cụ `gltfpack` được cài riêng theo hướng dẫn ở trên. [Mã nguồn Meshoptimizer](https://github.com/zeux/meshoptimizer) · [Giấy phép MIT của Meshoptimizer](https://github.com/zeux/meshoptimizer/blob/v1.3/LICENSE.md).
