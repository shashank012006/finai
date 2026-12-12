import os
import re
import json
import logging
from datetime import datetime, date
from typing import Dict, Any, List, Optional, Tuple
from PIL import Image
import pytesseract

from backend.ai.provider_manager import get_ai_provider
from backend.ocr.image_preprocessing import preprocess_image_for_ocr, get_preprocessed_bytes
from backend.models.transaction import Transaction
from backend.models.receipt import Receipt

logger = logging.getLogger('FinAI.OCR.Processor')

# Configure tesseract executable path if found on system
TESSERACT_CANDIDATE_PATHS = [
    '/opt/homebrew/bin/tesseract',
    '/usr/local/bin/tesseract',
    '/usr/bin/tesseract'
]
for p in TESSERACT_CANDIDATE_PATHS:
    if os.path.exists(p):
        pytesseract.pytesseract.tesseract_cmd = p
        break

VALID_CATEGORIES = [
    'Food', 'Groceries', 'Transportation', 'Shopping',
    'Healthcare', 'Entertainment', 'Education', 'Utilities',
    'Travel', 'Others'
]

MONTH_MAP = {
    'jan': 1, 'feb': 2, 'mar': 3, 'apr': 4, 'may': 5, 'jun': 6,
    'jul': 7, 'aug': 8, 'sep': 9, 'oct': 10, 'nov': 11, 'dec': 12,
    'january': 1, 'february': 2, 'march': 3, 'april': 4, 'june': 6,
    'july': 7, 'august': 8, 'september': 9, 'october': 10, 'november': 11, 'december': 12
}

MERCHANT_CATEGORY_RULES = {
    'Food': ['restaurant', 'cafe', 'coffee', 'starbucks', 'mcdonald', 'burger', 'kfc', 'subway', 'domino', 'pizza', 'diner', 'bistro', 'bakery', 'bar', 'food', 'swiggy', 'zomato', 'kitchen', 'palace', 'biriyani', 'chicken', 'roti', 'rice', 'fry', 'tea', 'dosa', 'meals'],
    'Groceries': ['supermarket', 'mart', 'grocery', 'walmart', 'costco', 'target', 'spencer', 'reliance fresh', 'smart bazaar', 'nature basket', 'dmart', 'provisions', 'kirana', 'fruits', 'vegetables', 'milk'],
    'Transportation': ['fuel', 'petrol', 'diesel', 'gas station', 'shell', 'bpcl', 'hpcl', 'ioccl', 'uber', 'ola', 'metro', 'transit', 'parking', 'toll', 'railway', 'irctc'],
    'Shopping': ['clothing', 'apparel', 'fashion', 'zara', 'h&m', 'uniqlo', 'retail', 'croma', 'reliance digital', 'electronics', 'amazon', 'flipkart', 'footwear', 'shoes', 'mall'],
    'Healthcare': ['pharmacy', 'chemist', 'hospital', 'clinic', 'medical', 'apollo', 'medplus', 'healthcare', 'diagnostic', 'doctor', 'lab', 'dental', 'medicine', 'tablet'],
    'Entertainment': ['cinema', 'movie', 'theatre', 'pvr', 'inox', 'netflix', 'spotify', 'concert', 'amusement', 'gaming', 'bowling'],
    'Education': ['books', 'bookstore', 'stationery', 'university', 'college', 'school', 'academy', 'course', 'tuition'],
    'Utilities': ['electricity', 'water', 'gas utility', 'internet', 'broadband', 'wifi', 'airtel', 'jio', 'bescom', 'mobile recharge'],
    'Travel': ['hotel', 'resort', 'flight', 'airline', 'airways', 'makemytrip', 'booking.com', 'airbnb', 'homestay']
}

VISION_PROMPT = """You are an expert AI Vision receipt and invoice parser.
Carefully examine the entire receipt image from top to bottom.
Extract all transaction details into valid structured JSON according to this schema:
{
  "merchant_name": "Store or merchant name (e.g. Reliance Fresh, Starbucks, Bhagini Sriganda Palace)",
  "transaction_date": "YYYY-MM-DD or null if date is not identifiable",
  "transaction_time": "HH:MM or null",
  "subtotal": 0.00,
  "tax": 0.00,
  "discount": 0.00,
  "total_amount": 0.00,
  "payment_method": "UPI | Card | Cash | NetBanking | Other",
  "items": [
    {"name": "Item description", "quantity": 1.0, "price": 0.00, "total": 0.00}
  ],
  "category": "Food | Groceries | Transportation | Shopping | Healthcare | Entertainment | Education | Utilities | Travel | Others",
  "confidence": 0.95,
  "raw_text": "All readable text extracted from receipt"
}

CRITICAL RULES:
1. total_amount MUST be the final grand total / amount payable. Do NOT confuse subtotal, item price or tax with total_amount.
2. If total_amount cannot be determined reliably (e.g. torn, blurry, cropped), set total_amount to null and confidence below 0.5.
3. Extract each line item with quantity, unit price, and total line price.
4. Output ONLY strict JSON.
"""

class ReceiptProcessor:
    """
    Advanced Multi-Tier OCR Processor:
    1. Primary: Gemini Vision
    2. Secondary: OpenAI Vision
    3. Tertiary Fallback: Local Tesseract OCR
    Includes high-accuracy image preprocessing, line item extraction, validation, and duplicate detection.
    """

    @classmethod
    def process_receipt(cls, image_path: str, user_id: Optional[int] = None) -> Dict[str, Any]:
        if not os.path.exists(image_path):
            return {'success': False, 'error': 'Receipt image file not found on server.'}

        # Step 1: Preprocess image for Cloud Vision
        try:
            preprocessed_bytes = get_preprocessed_bytes(image_path, for_tesseract=False)
        except Exception as e:
            logger.warning(f"Image preprocessing failed: {e}. Using raw bytes.")
            with open(image_path, 'rb') as f:
                preprocessed_bytes = f.read()

        ai_provider = get_ai_provider()
        provider_used = None
        extracted_data = None
        raw_text = ""

        # Step 2: Try Cloud Vision (Gemini primary -> OpenAI fallback)
        cloud_result = ai_provider.generate_vision(
            prompt=VISION_PROMPT,
            image_bytes_or_b64=preprocessed_bytes,
            mime_type="image/jpeg",
            temperature=0.1,
            response_json=True
        )

        if cloud_result.get('success') and cloud_result.get('parsed_json'):
            extracted_data = cloud_result['parsed_json']
            provider_used = f"{cloud_result.get('provider')}_vision"
            raw_text = extracted_data.get('raw_text', cloud_result.get('text', ''))
            logger.info(f"Receipt parsed successfully via {provider_used}")
        else:
            logger.warning(f"Cloud Vision failed or returned no JSON ({cloud_result.get('error')}). Triggering local Tesseract OCR fallback...")
            # Step 3: Tertiary Fallback: Local Tesseract OCR
            tess_result = cls._run_local_tesseract(image_path)
            if tess_result.get('success'):
                extracted_data = tess_result
                provider_used = 'tesseract_ocr'
                raw_text = tess_result.get('raw_text', '')
                logger.info("Receipt parsed via Local Tesseract OCR engine.")
            else:
                return {
                    'success': False,
                    'error': f"All OCR engines failed. Cloud: {cloud_result.get('error')}. Tesseract: {tess_result.get('error')}"
                }

        # Step 4: Validate, Cleanse & Refine Fields
        validated = cls._validate_and_normalize(extracted_data, raw_text, provider_used)

        # Step 5: Duplicate Receipt Detection
        if user_id:
            duplicate_info = cls._check_duplicate_receipt(
                user_id=user_id,
                extracted_date=validated.get('transaction_date'),
                extracted_amount=validated.get('total_amount'),
                merchant=validated.get('merchant_name')
            )
            validated['duplicate_detected'] = duplicate_info.get('is_duplicate', False)
            if duplicate_info.get('warning'):
                validated['warnings'].append(duplicate_info['warning'])

        validated['success'] = True
        return validated

    # ==================== LOCAL TESSERACT OCR ENGINE ====================

    @classmethod
    def _run_local_tesseract(cls, image_path: str) -> Dict[str, Any]:
        try:
            tess_buf = preprocess_image_for_ocr(image_path, for_tesseract=False)
            pil_img = Image.open(tess_buf)

            # Auto-layout OCR (psm 3)
            raw_text = pytesseract.image_to_string(pil_img)
            if not raw_text or len(raw_text.strip()) < 15:
                raw_text = pytesseract.image_to_string(pil_img, config='--oem 3 --psm 6')

            if not raw_text or not raw_text.strip():
                return {'success': False, 'error': 'Tesseract OCR could not detect readable text.'}

            parsed = cls._parse_tesseract_text(raw_text)
            parsed['success'] = True
            parsed['raw_text'] = raw_text
            return parsed

        except Exception as e:
            logger.error(f"Tesseract OCR runtime error: {e}")
            return {'success': False, 'error': f"Tesseract error: {str(e)}"}

    @classmethod
    def _parse_tesseract_text(cls, text: str) -> Dict[str, Any]:
        """
        High-precision pattern matcher for receipt text extracting:
        - Merchant name
        - Date (supports month names e.g. 16 May 2024 and standard numeric formats)
        - Time (HH:MM or HH:MM AM/PM)
        - Grand Total & Subtotal
        - Taxes (CGST, SGST, GST)
        - Line items (Name, Quantity, Price, Total)
        - Payment method & Category
        """
        lines = [line.strip() for line in text.split('\n') if line.strip()]

        # 1. Merchant Extraction
        merchant = cls._extract_merchant_name(lines)

        # 2. Date Extraction
        extracted_date = cls._extract_date_from_text(text)

        # 3. Time Extraction
        extracted_time = cls._extract_time_from_text(text)

        # 4. Totals, Subtotal, Taxes & Line Items
        totals_and_items = cls._extract_totals_and_items(lines, text)

        # 5. Payment Method
        pay_mode = "Card"
        text_lower = text.lower()
        if any(w in text_lower for w in ['upi', 'googlepay', 'phonepe', 'paytm', 'bhim', 'qr']):
            pay_mode = "UPI"
        elif any(w in text_lower for w in ['cash', 'change returned', 'cash tendered']):
            pay_mode = "Cash"
        elif any(w in text_lower for w in ['netbanking', 'neft', 'imps', 'transfer']):
            pay_mode = "NetBanking"

        # 6. Category Prediction
        category = cls._predict_category(merchant, totals_and_items['items'], None)

        total_amount = totals_and_items['total_amount']
        confidence = 0.90 if (total_amount > 0 and extracted_date and len(totals_and_items['items']) > 0) else 0.70 if total_amount > 0 else 0.35

        return {
            'merchant_name': merchant,
            'transaction_date': extracted_date,
            'transaction_time': extracted_time,
            'total_amount': total_amount,
            'subtotal': totals_and_items['subtotal'],
            'tax': totals_and_items['tax'],
            'discount': totals_and_items['discount'],
            'payment_method': pay_mode,
            'items': totals_and_items['items'],
            'category': category,
            'confidence': confidence
        }

    @classmethod
    def _extract_merchant_name(cls, lines: List[str]) -> str:
        skip_keywords = [
            'your order', 'order number', 'invoice', 'receipt', 'bill no',
            'gst no', 'gstin', 'tin', 'service rd', 'welcome', 'table',
            'phone', 'tel', 'contact', 'date', 'time', 'cashier'
        ]
        candidates = []
        for line in lines[:5]:
            clean = re.sub(r'[^a-zA-Z0-9\s&\'\.-]', '', line).strip()
            # Remove leading quotes or punctuation
            clean = clean.lstrip("'‘\"-.* ").strip()
            if len(clean) >= 3 and not any(kw in clean.lower() for kw in skip_keywords):
                candidates.append(clean)
                if len(candidates) >= 2:
                    break

        if len(candidates) >= 2 and len(candidates[0].split()) <= 2:
            return f"{candidates[0]} {candidates[1]}".title()
        elif candidates:
            return candidates[0].title()
        return "Retail Store"

    @classmethod
    def _extract_date_from_text(cls, text: str) -> Optional[str]:
        # Pattern 1: 16 May 2024 or 16-May-2024 or 21 May 2025
        m1 = re.search(r'(\d{1,2})[\s\-\/\.]([a-zA-Z]{3,9})[\s\-\/\.](\d{2,4})', text)
        if m1:
            d, m_name, y = m1.group(1), m1.group(2).lower()[:3], m1.group(3)
            y = ('20' + y) if len(y) == 2 else y
            if m_name in MONTH_MAP:
                try:
                    return f"{int(y):04d}-{MONTH_MAP[m_name]:02d}-{int(d):02d}"
                except ValueError:
                    pass

        # Pattern 2: May 16, 2024
        m2 = re.search(r'([a-zA-Z]{3,9})[\s\-\/\.](\d{1,2})[,\s\-\/\.]+(\d{2,4})', text)
        if m2:
            m_name, d, y = m2.group(1).lower()[:3], m2.group(2), m2.group(3)
            y = ('20' + y) if len(y) == 2 else y
            if m_name in MONTH_MAP:
                try:
                    return f"{int(y):04d}-{MONTH_MAP[m_name]:02d}-{int(d):02d}"
                except ValueError:
                    pass

        # Pattern 3: YYYY-MM-DD
        m3 = re.search(r'(\d{4})[-/\.](\d{1,2})[-/\.](\d{1,2})', text)
        if m3:
            try:
                return f"{int(m3.group(1)):04d}-{int(m3.group(2)):02d}-{int(m3.group(3)):02d}"
            except ValueError:
                pass

        # Pattern 4: DD-MM-YYYY
        m4 = re.search(r'(\d{1,2})[-/\.](\d{1,2})[-/\.](\d{2,4})', text)
        if m4:
            y = m4.group(3)
            y = ('20' + y) if len(y) == 2 else y
            try:
                return f"{int(y):04d}-{int(m4.group(2)):02d}-{int(m4.group(1)):02d}"
            except ValueError:
                pass

        return None

    @classmethod
    def _extract_time_from_text(cls, text: str) -> Optional[str]:
        m = re.search(r'\b(\d{1,2}:\d{2}(?::\d{2})?\s*(?:am|pm)?)\b', text, re.I)
        if m:
            t_str = m.group(1).strip()
            for fmt in ['%H:%M:%S', '%H:%M', '%I:%M %p', '%I:%M%p', '%I:%M:%S %p']:
                try:
                    dt = datetime.strptime(t_str.upper(), fmt)
                    return dt.strftime('%H:%M')
                except ValueError:
                    pass
        return None

    @classmethod
    def _extract_totals_and_items(cls, lines: List[str], text: str) -> Dict[str, Any]:
        # Step A: Find table boundary for line items
        start_idx = -1
        end_idx = len(lines)

        for i, l in enumerate(lines):
            has_item_kw = bool(re.search(r'\b(?:i?tem|particulars|description|product|menu)\b', l, re.I))
            has_metric_kw = bool(re.search(r'\b(?:price|qty|rate|total|amount)\b', l, re.I))
            has_qty_kw = bool(re.search(r'\bqty\b', l, re.I))
            if (has_item_kw and has_metric_kw) or (has_qty_kw and has_metric_kw):
                start_idx = i + 1
                break

        for i in range(max(start_idx, 0), len(lines)):
            l = lines[i]
            if re.search(r'\b(sub\s*total|sub-total|cgst|sgst|vat|service charge|round\s*off|grand\s*total)\b', l, re.I) or (start_idx != -1 and re.search(r'\b(total)\b', l, re.I)):
                end_idx = i
                break

        items = []
        if start_idx != -1 and end_idx > start_idx:
            for l in lines[start_idx:end_idx]:
                l_str = l.strip()
                if not l_str:
                    continue
                cleaned = re.sub(r'^[0-9LIVXla-z]+\s*[\.\-\)]\s*', '', l_str)
                nums = re.findall(r'(\d+(?:\.\d+)?)', cleaned)
                name = re.sub(r'[\d\.\,«\(\)]+', '', cleaned).strip()
                name = re.sub(r'\s+', ' ', name)
                name = re.sub(r'\s+[a-z]$', '', name, flags=re.I).strip()
                if len(name) >= 3 and nums:
                    if len(nums) >= 3:
                        p1, p2, p3 = float(nums[0]), float(nums[1]), float(nums[2])
                        # If p3 is total and p2 is rate, check if p3/p2 is a valid integer quantity
                        if p2 > 0 and abs(p3 / p2 - round(p3 / p2)) < 0.05 and 1 <= round(p3 / p2) <= 100:
                            qty = float(round(p3 / p2))
                            price = p2
                            total = p3
                        elif p1 > 0 and abs(p3 / p1 - round(p3 / p1)) < 0.05 and 1 <= round(p3 / p1) <= 100:
                            qty = float(round(p3 / p1))
                            price = p1
                            total = p3
                        else:
                            qty = min(p1, p2)
                            price = max(p1, p2)
                            total = p3
                        items.append({'name': name, 'quantity': qty, 'price': price, 'total': total})
                    elif len(nums) == 2:
                        n1, n2 = float(nums[0]), float(nums[1])
                        if n1 > 0 and n2 > 0 and n1 <= 20 and n2 >= 10:
                            items.append({'name': name, 'quantity': n1, 'price': n2, 'total': round(n1 * n2, 2)})
                        else:
                            items.append({'name': name, 'quantity': 1.0, 'price': n2, 'total': n2})
                    elif len(nums) == 1:
                        items.append({'name': name, 'quantity': 1.0, 'price': float(nums[0]), 'total': float(nums[0])})

        # Step B: Subtotal, Taxes & Discounts Extraction
        total_amt = None
        subtotal = None
        tax = 0.0
        discount = 0.0

        # Subtotal
        for l in lines:
            if re.search(r'\b(sub\s*total|sub-total)\b', l, re.I):
                m = re.search(r'([\d,]+\.?\d*)', l)
                if m:
                    try:
                        v = float(m.group(1).replace(',', ''))
                        if v > 0 and subtotal is None:
                            subtotal = v
                    except ValueError:
                        pass

        # Taxes (CGST, SGST, GST)
        for l in lines:
            if re.search(r'\b(gst\s*no|gstin|tin|gst\s*number|gst\s*reg)\b', l, re.I):
                continue
            if re.search(r'\b(tax|gst|cgst|sgst)\b', l, re.I):
                pct_match = re.search(r'(\d+(?:\.\d+)?)\s*%', l)
                if pct_match and subtotal:
                    pct_val = float(pct_match.group(1))
                    calc_tax = round(subtotal * (pct_val / 100.0), 2)
                    tax += calc_tax
                else:
                    nums = re.findall(r'([\d,]+\.?\d*)', l)
                    if nums:
                        try:
                            t_val = float(nums[-1].replace(',', ''))
                            if 0 < t_val < 5000:
                                tax += t_val
                        except ValueError:
                            pass

        # Discounts
        for l in lines:
            if re.search(r'\b(discount|disc|saved|off)\b', l, re.I):
                nums = re.findall(r'([\d,]+\.?\d*)', l)
                if nums:
                    try:
                        d_val = float(nums[-1].replace(',', ''))
                        if 0 < d_val < (subtotal or 50000):
                            discount += d_val
                    except ValueError:
                        pass

        # Step C: Grand Total Search (Bottom-Up, strictly ignoring Subtotal)
        for i in range(len(lines) - 1, -1, -1):
            l = lines[i]
            if re.search(r'\b(sub\s*total|sub-total)\b', l, re.I):
                continue

            # Check for grand total keywords
            m_gt = re.search(r'\b(grand\s*total|net\s*payable|amount\s*payable|balance\s*due)\b\s*[:=]?\s*(?:rs\.?|inr|₹|\$)?\s*([\d,]+\.?\d*)', l, re.I)
            if m_gt and m_gt.group(2):
                try:
                    val = float(m_gt.group(2).replace(',', ''))
                    if val > 0 and total_amt is None:
                        total_amt = val
                except ValueError:
                    pass

            # Check next line if grand total keyword was isolated
            if total_amt is None and re.search(r'\b(grand\s*total|net\s*payable)\b', l, re.I) and i + 1 < len(lines):
                m_next = re.search(r'([\d,]+\.?\d*)', lines[i+1])
                if m_next and m_next.group(1):
                    try:
                        v = float(m_next.group(1).replace(',', ''))
                        if v > 0:
                            total_amt = v
                    except ValueError:
                        pass

        # If grand total not explicitly labelled, check generic 'Total:' (NOT subtotal)
        if total_amt is None:
            for i in range(len(lines) - 1, -1, -1):
                l = lines[i]
                if re.search(r'\b(sub\s*total|sub-total)\b', l, re.I):
                    continue

                if re.search(r'\b(total)\b', l, re.I):
                    m_tot = re.search(r'(?:total)\s*[:=]?\s*(?:rs\.?|inr|₹|\$)?\s*([\d,]+\.?\d*)', l, re.I)
                    if m_tot and m_tot.group(1):
                        try:
                            v = float(m_tot.group(1).replace(',', ''))
                            if v > 0:
                                total_amt = v
                                break
                        except ValueError:
                            pass
                    # Check next line
                    if i + 1 < len(lines):
                        m_next = re.search(r'^\s*([\d,]+\.?\d*)', lines[i+1])
                        if m_next and m_next.group(1):
                            try:
                                v = float(m_next.group(1).replace(',', ''))
                                if v > 0:
                                    total_amt = v
                                    break
                            except ValueError:
                                pass

        # Step D: Fallback if grand total was not explicitly printed
        if total_amt is None:
            if subtotal and subtotal > 0 and tax > 0:
                total_amt = round(subtotal + tax - discount, 2)
            elif items:
                total_amt = round(sum(it['total'] for it in items) + tax - discount, 2)
            elif subtotal and subtotal > 0:
                total_amt = round(subtotal - discount, 2)
            else:
                all_nums = re.findall(r'(?:rs\.?|₹|\$)\s*([\d,]+\.?\d*)|([\d,]+\.\d{2})', text.lower())
                vals = []
                for t1, t2 in all_nums:
                    s = (t1 or t2).replace(',', '')
                    try:
                        v = float(s)
                        if 0 < v < 500000:
                            vals.append(v)
                    except ValueError:
                        pass
                if vals:
                    total_amt = max(vals)

        return {
            'total_amount': total_amt or 0.0,
            'subtotal': subtotal,
            'tax': round(tax, 2) if tax > 0 else None,
            'discount': discount if discount > 0 else None,
            'items': items
        }

    # ==================== VALIDATION & NORMALIZATION ====================

    @classmethod
    def _validate_and_normalize(cls, data: Dict[str, Any], raw_text: str, provider_used: str) -> Dict[str, Any]:
        warnings = []
        merchant = str(data.get('merchant_name') or 'Retail Store').strip().title()

        # Date validation
        dt_str = data.get('transaction_date') or data.get('date')
        validated_date = None
        if dt_str and isinstance(dt_str, str):
            for fmt in ['%Y-%m-%d', '%d/%m/%Y', '%m/%d/%Y', '%d-%m-%Y', '%Y/%m/%d']:
                try:
                    d_obj = datetime.strptime(dt_str.strip(), fmt).date()
                    if 2000 <= d_obj.year <= (datetime.now().year + 1):
                        validated_date = d_obj.strftime('%Y-%m-%d')
                        break
                except ValueError:
                    pass

        if not validated_date:
            validated_date = datetime.today().strftime('%Y-%m-%d')
            warnings.append("Transaction date could not be read with certainty; set to today's date for review.")

        # Monetary amount validation
        raw_tot = data.get('total_amount') or data.get('final_amount')
        total_amount = 0.0
        uncertain_amount = False

        if raw_tot is not None:
            try:
                val = float(raw_tot)
                if val > 0:
                    total_amount = round(val, 2)
                else:
                    uncertain_amount = True
            except (ValueError, TypeError):
                uncertain_amount = True
        else:
            uncertain_amount = True

        if uncertain_amount or total_amount <= 0:
            warnings.append("Total payable amount could not be detected with high confidence. Please verify.")

        subtotal = cls._safe_float(data.get('subtotal'))
        tax = cls._safe_float(data.get('tax') or data.get('tax_amount'))
        discount = cls._safe_float(data.get('discount') or data.get('discount_amount'))

        # Line items reconciliation
        raw_items = data.get('items', [])
        clean_items = []
        if isinstance(raw_items, list):
            for itm in raw_items:
                if isinstance(itm, dict):
                    name = str(itm.get('name') or itm.get('description') or 'Item').strip()
                    qty = cls._safe_float(itm.get('quantity'), default=1.0)
                    price = cls._safe_float(itm.get('price'), default=0.0)
                    tot = cls._safe_float(itm.get('total'), default=round(qty * price, 2))
                    clean_items.append({
                        'name': name,
                        'quantity': qty,
                        'price': price,
                        'total': tot
                    })

        # Category prediction
        category = cls._predict_category(merchant, clean_items, data.get('category'))

        # Payment mode
        pay_mode = str(data.get('payment_method') or data.get('payment_mode') or 'Card').strip().title()
        if pay_mode not in ['Card', 'UPI', 'Cash', 'Netbanking', 'Other']:
            pay_mode = 'Card'

        confidence = float(data.get('confidence', 0.85))
        if uncertain_amount:
            confidence = min(confidence, 0.40)

        return {
            'merchant_name': merchant,
            'transaction_date': validated_date,
            'transaction_time': data.get('transaction_time'),
            'subtotal': subtotal,
            'tax': tax,
            'discount': discount,
            'total_amount': total_amount,
            'payment_method': pay_mode,
            'items': clean_items,
            'category': category,
            'confidence': round(confidence, 2),
            'provider_used': provider_used,
            'raw_text': raw_text,
            'uncertain_amount': uncertain_amount,
            'warnings': warnings,
            'duplicate_detected': False
        }

    @classmethod
    def _predict_category(cls, merchant: str, items: List[Dict[str, Any]], suggested_cat: Optional[str]) -> str:
        combined_text = f"{merchant.lower()} " + " ".join([itm.get('name', '').lower() for itm in items])
        for cat, keywords in MERCHANT_CATEGORY_RULES.items():
            for kw in keywords:
                if kw in combined_text:
                    return cat

        if suggested_cat and str(suggested_cat).strip().title() in VALID_CATEGORIES:
            return str(suggested_cat).strip().title()
        return 'Others'

    @classmethod
    def _check_duplicate_receipt(cls, user_id: int, extracted_date: Optional[str],
                                 extracted_amount: float, merchant: str) -> Dict[str, Any]:
        if not extracted_date or extracted_amount <= 0:
            return {'is_duplicate': False}

        try:
            from flask import has_app_context
            if not has_app_context():
                return {'is_duplicate': False}

            d_obj = datetime.strptime(extracted_date, '%Y-%m-%d').date()
            matched_tx = Transaction.query.filter(
                Transaction.user_id == user_id,
                Transaction.date == d_obj,
                Transaction.amount.between(extracted_amount - 1.0, extracted_amount + 1.0)
            ).first()

            if matched_tx:
                return {
                    'is_duplicate': True,
                    'warning': f"Possible duplicate: A transaction of ₹{matched_tx.amount:,.2f} on {extracted_date} at '{matched_tx.location}' already exists (ID #{matched_tx.id})."
                }

            matched_rcpt = Receipt.query.filter(
                Receipt.user_id == user_id,
                Receipt.extracted_date == d_obj,
                Receipt.extracted_amount.between(extracted_amount - 1.0, extracted_amount + 1.0),
                Receipt.status == 'confirmed'
            ).first()

            if matched_rcpt:
                return {
                    'is_duplicate': True,
                    'warning': f"Possible duplicate: A confirmed receipt of ₹{matched_rcpt.extracted_amount:,.2f} on {extracted_date} from '{matched_rcpt.merchant_name}' was found."
                }
        except Exception as e:
            logger.warning(f"Duplicate check error: {e}")

        return {'is_duplicate': False}

    @staticmethod
    def _safe_float(val: Any, default: Optional[float] = None) -> Optional[float]:
        if val is None:
            return default
        try:
            return round(float(val), 2)
        except (ValueError, TypeError):
            return default
