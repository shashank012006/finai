import os
import io
import logging
from PIL import Image, ImageEnhance, ImageFilter, ImageOps

logger = logging.getLogger('FinAI.OCR.Preprocessing')

def preprocess_image_for_ocr(image_path: str, for_tesseract: bool = False) -> io.BytesIO:
    """
    Carefully preprocesses receipt images:
    1. EXIF orientation normalization (auto-rotation).
    2. Adaptive resizing if dimensions exceed 2200px (preserving fine text and aspect ratio).
    3. Mild edge sharpening to clarify receipt characters.
    4. Avoids excessive over-contrast or destructive binarization that degrades colored fonts.
    """
    try:
        with Image.open(image_path) as img:
            # 1. Correct EXIF orientation
            img = ImageOps.exif_transpose(img)

            # Ensure RGB mode
            if img.mode not in ('RGB', 'L'):
                img = img.convert('RGB')

            # 2. Adaptive Resizing if too large
            max_dim = 2200
            w, h = img.size
            if max(w, h) > max_dim:
                ratio = max_dim / max(w, h)
                new_size = (int(w * ratio), int(h * ratio))
                img = img.resize(new_size, Image.Resampling.LANCZOS)
                logger.info(f"Resized image from {w}x{h} to {new_size[0]}x{new_size[1]}")

            # 3. Gentle sharpening for text clarity
            img = img.filter(ImageFilter.SHARPEN)

            # 4. Save to buffer as JPEG
            buf = io.BytesIO()
            img.save(buf, format='JPEG', quality=95, optimize=True)
            buf.seek(0)
            return buf

    except Exception as e:
        logger.warning(f"Error during image preprocessing: {e}. Falling back to raw file reading.")
        with open(image_path, 'rb') as f:
            return io.BytesIO(f.read())

def get_preprocessed_bytes(image_path: str, for_tesseract: bool = False) -> bytes:
    buf = preprocess_image_for_ocr(image_path, for_tesseract=for_tesseract)
    return buf.getvalue()
