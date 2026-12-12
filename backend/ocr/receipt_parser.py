import os
from typing import Dict, Any, Optional
from backend.ocr.receipt_processor import ReceiptProcessor

def parse_receipt_image(image_path: str, user_id: Optional[int] = None) -> Dict[str, Any]:
    """
    Main entry point for receipt processing.
    Delegates to advanced multi-tier ReceiptProcessor:
    1. Gemini Vision (primary)
    2. OpenAI Vision (secondary fallback)
    3. Local Tesseract OCR (tertiary fallback)
    """
    result = ReceiptProcessor.process_receipt(image_path, user_id=user_id)
    if not result.get('success'):
        return result

    # Ensure backward-compatible dictionary keys for existing route consumers
    result['extracted_amount'] = result.get('total_amount', 0.0)
    result['extracted_category'] = result.get('category', 'Others')
    result['extracted_date'] = result.get('transaction_date')
    result['payment_mode'] = result.get('payment_method', 'Card')
    result['vision_api_used'] = 'vision' in str(result.get('provider_used', ''))
    return result

def parse_receipt_with_vision_llm(image_path: str):
    """Backward-compatible alias."""
    return parse_receipt_image(image_path)
