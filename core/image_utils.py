import base64
import io
from PIL import Image


def image_file_to_data_url(file_storage, max_size=(400, 400), quality=82):
    """Đọc ảnh upload, resize + nén JPEG rồi trả về chuỗi Base64 Data URL."""
    img = Image.open(file_storage.stream)
    if img.mode in ("RGBA", "P", "LA"):
        img = img.convert("RGB")
    img.thumbnail(max_size)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality, optimize=True)
    b64 = base64.b64encode(buf.getvalue()).decode("utf-8")
    return f"data:image/jpeg;base64,{b64}"
