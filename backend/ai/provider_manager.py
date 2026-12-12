import os
import time
import json
import logging
import requests
import base64
from typing import Dict, Any, Optional, Tuple

logger = logging.getLogger('FinAI.AIProvider')
if not logger.handlers:
    handler = logging.StreamHandler()
    formatter = logging.Formatter('[%(asctime)s] [%(levelname)s] [AIProvider] %(message)s')
    handler.setFormatter(formatter)
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)

def _mask_key(key: Optional[str]) -> str:
    if not key:
        return "<not_set>"
    if len(key) <= 8:
        return "***"
    return f"{key[:4]}...{key[-4:]}"

class AIProviderManager:
    """
    Centralized AI Provider Manager:
    - Primary Provider: Google Gemini API
    - Secondary Fallback: OpenAI API
    - Handles retries with exponential backoff for transient errors
    - Catches quota exhaustion (429) and immediately falls back
    - Never exposes full API keys in logs or errors
    """
    def __init__(self, gemini_api_key: Optional[str] = None,
                 gemini_model: Optional[str] = None,
                 openai_api_key: Optional[str] = None,
                 openai_model: Optional[str] = None):
        self.gemini_api_key = (gemini_api_key or os.environ.get('GEMINI_API_KEY') or os.environ.get('LLM_API_KEY', '')).strip()
        self.gemini_model = (gemini_model or os.environ.get('GEMINI_MODEL') or os.environ.get('LLM_MODEL', 'gemini-1.5-flash')).strip()
        self.openai_api_key = (openai_api_key or os.environ.get('OPENAI_API_KEY', '')).strip()
        self.openai_model = (openai_model or os.environ.get('OPENAI_MODEL', 'gpt-4o-mini')).strip()

    def generate_text(self, prompt: str, system_instruction: Optional[str] = None,
                      temperature: float = 0.2, max_tokens: int = 1500,
                      response_json: bool = False) -> Dict[str, Any]:
        """
        Generates text using Gemini first, falling back to OpenAI if Gemini fails.
        Returns:
            {
                'success': bool,
                'text': str,
                'provider': 'gemini' | 'openai' | None,
                'model': str,
                'error': Optional[str]
            }
        """
        gemini_err = None
        # Try Primary: Gemini
        if self.gemini_api_key:
            success, text, err = self._call_gemini_text(
                prompt=prompt,
                system_instruction=system_instruction,
                temperature=temperature,
                max_tokens=max_tokens,
                response_json=response_json
            )
            if success:
                logger.info(f"Text generation successfully handled by primary provider: Gemini ({self.gemini_model})")
                return {
                    'success': True,
                    'text': text,
                    'provider': 'gemini',
                    'model': self.gemini_model,
                    'error': None
                }
            gemini_err = err
            logger.warning(f"Primary provider (Gemini) failed: {err}. Attempting fallback to OpenAI...")
        else:
            gemini_err = "Gemini API key not configured"

        # Try Fallback: OpenAI
        if self.openai_api_key:
            success, text, err = self._call_openai_text(
                prompt=prompt,
                system_instruction=system_instruction,
                temperature=temperature,
                max_tokens=max_tokens,
                response_json=response_json
            )
            if success:
                logger.info(f"Text generation handled by fallback provider: OpenAI ({self.openai_model})")
                return {
                    'success': True,
                    'text': text,
                    'provider': 'openai',
                    'model': self.openai_model,
                    'error': None
                }
            logger.error(f"Fallback provider (OpenAI) also failed: {err}")
            return {
                'success': False,
                'text': '',
                'provider': None,
                'model': None,
                'error': f"All providers failed. Gemini: {gemini_err} | OpenAI: {err}"
            }

        return {
            'success': False,
            'text': '',
            'provider': None,
            'model': None,
            'error': f"Gemini failed ({gemini_err}) and OpenAI API key is not configured"
        }

    def generate_vision(self, prompt: str, image_bytes_or_b64: Any,
                        mime_type: str = "image/jpeg",
                        temperature: float = 0.1,
                        response_json: bool = True) -> Dict[str, Any]:
        """
        Processes an image using Gemini Vision first, falling back to OpenAI Vision.
        Returns:
            {
                'success': bool,
                'text': str,
                'parsed_json': Optional[dict],
                'provider': 'gemini' | 'openai' | None,
                'model': str,
                'error': Optional[str]
            }
        """
        # Ensure base64 string
        if isinstance(image_bytes_or_b64, bytes):
            b64_str = base64.b64encode(image_bytes_or_b64).decode('utf-8')
        else:
            b64_str = str(image_bytes_or_b64)

        gemini_err = None
        # Try Primary: Gemini Vision
        if self.gemini_api_key:
            success, raw_text, parsed, err = self._call_gemini_vision(
                prompt=prompt,
                b64_img=b64_str,
                mime_type=mime_type,
                temperature=temperature,
                response_json=response_json
            )
            if success:
                logger.info(f"Vision request successfully handled by primary provider: Gemini ({self.gemini_model})")
                return {
                    'success': True,
                    'text': raw_text,
                    'parsed_json': parsed,
                    'provider': 'gemini',
                    'model': self.gemini_model,
                    'error': None
                }
            gemini_err = err
            logger.warning(f"Primary Vision provider (Gemini) failed: {err}. Attempting fallback to OpenAI...")
        else:
            gemini_err = "Gemini API key not configured"

        # Try Fallback: OpenAI Vision
        if self.openai_api_key:
            success, raw_text, parsed, err = self._call_openai_vision(
                prompt=prompt,
                b64_img=b64_str,
                mime_type=mime_type,
                temperature=temperature,
                response_json=response_json
            )
            if success:
                logger.info(f"Vision request handled by fallback provider: OpenAI ({self.openai_model})")
                return {
                    'success': True,
                    'text': raw_text,
                    'parsed_json': parsed,
                    'provider': 'openai',
                    'model': self.openai_model,
                    'error': None
                }
            logger.error(f"Fallback Vision provider (OpenAI) also failed: {err}")
            return {
                'success': False,
                'text': '',
                'parsed_json': None,
                'provider': None,
                'model': None,
                'error': f"All Vision providers failed. Gemini: {gemini_err} | OpenAI: {err}"
            }

        return {
            'success': False,
            'text': '',
            'parsed_json': None,
            'provider': None,
            'model': None,
            'error': f"Gemini Vision failed ({gemini_err}) and OpenAI API key is not configured"
        }

    # ==================== INTERNAL GEMINI METHODS ====================

    def _call_gemini_text(self, prompt: str, system_instruction: Optional[str],
                          temperature: float, max_tokens: int,
                          response_json: bool) -> Tuple[bool, str, Optional[str]]:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.gemini_model}:generateContent?key={self.gemini_api_key}"
        headers = {'Content-Type': 'application/json'}

        parts = []
        if system_instruction:
            parts.append({"text": f"SYSTEM INSTRUCTION: {system_instruction}\n\n"})
        parts.append({"text": prompt})

        payload = {
            "contents": [{"parts": parts}],
            "generationConfig": {
                "temperature": temperature,
                "maxOutputTokens": max_tokens
            }
        }
        if response_json:
            payload["generationConfig"]["responseMimeType"] = "application/json"

        return self._post_with_retry(url, headers, payload, "Gemini Text")

    def _call_gemini_vision(self, prompt: str, b64_img: str, mime_type: str,
                            temperature: float, response_json: bool) -> Tuple[bool, str, Optional[dict], Optional[str]]:
        candidate_models = [self.gemini_model, 'gemini-1.5-flash', 'gemini-2.5-flash', 'gemini-flash-latest']
        seen = set()
        models_to_try = [m for m in candidate_models if not (m in seen or seen.add(m))]

        last_err = None
        for model in models_to_try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={self.gemini_api_key}"
            headers = {'Content-Type': 'application/json'}
            payload = {
                "contents": [{
                    "parts": [
                        {"inline_data": {"mime_type": mime_type, "data": b64_img}},
                        {"text": prompt}
                    ]
                }],
                "generationConfig": {
                    "temperature": temperature
                }
            }
            if response_json:
                payload["generationConfig"]["responseMimeType"] = "application/json"

            success, text, err = self._post_with_retry(url, headers, payload, f"Gemini Vision ({model})", max_retries=1)
            if success:
                parsed = None
                if response_json:
                    parsed = self._extract_json(text)
                return True, text, parsed, None
            last_err = err
            # If 429 quota exhausted or permission denied, break early to fallback
            if err and ("429" in err or "RESOURCE_EXHAUSTED" in err or "403" in err):
                break

        return False, "", None, last_err

    # ==================== INTERNAL OPENAI METHODS ====================

    def _call_openai_text(self, prompt: str, system_instruction: Optional[str],
                          temperature: float, max_tokens: int,
                          response_json: bool) -> Tuple[bool, str, Optional[str]]:
        url = "https://api.openai.com/v1/chat/completions"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.openai_api_key}"
        }

        messages = []
        if system_instruction:
            messages.append({"role": "system", "content": system_instruction})
        messages.append({"role": "user", "content": prompt})

        payload = {
            "model": self.openai_model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens
        }
        if response_json:
            payload["response_format"] = {"type": "json_object"}

        return self._post_with_retry(url, headers, payload, "OpenAI Text", is_openai=True)

    def _call_openai_vision(self, prompt: str, b64_img: str, mime_type: str,
                            temperature: float, response_json: bool) -> Tuple[bool, str, Optional[dict], Optional[str]]:
        url = "https://api.openai.com/v1/chat/completions"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.openai_api_key}"
        }

        messages = [{
            "role": "user",
            "content": [
                {"type": "text", "text": prompt},
                {
                    "type": "image_url",
                    "image_url": {
                        "url": f"data:{mime_type};base64,{b64_img}",
                        "detail": "high"
                    }
                }
            ]
        }]

        payload = {
            "model": self.openai_model if 'gpt-4' in self.openai_model else 'gpt-4o-mini',
            "messages": messages,
            "temperature": temperature
        }
        if response_json:
            payload["response_format"] = {"type": "json_object"}

        success, text, err = self._post_with_retry(url, headers, payload, "OpenAI Vision", is_openai=True, max_retries=1)
        if success:
            parsed = self._extract_json(text) if response_json else None
            return True, text, parsed, None
        return False, "", None, err

    # ==================== RETRY & ERROR HANDLING HELPER ====================

    def _post_with_retry(self, url: str, headers: dict, payload: dict,
                         operation_name: str, is_openai: bool = False,
                         max_retries: int = 2) -> Tuple[bool, str, Optional[str]]:
        last_error = None
        for attempt in range(max_retries + 1):
            try:
                resp = requests.post(url, json=payload, headers=headers, timeout=25)
                
                # Check HTTP Status
                if resp.status_code == 200:
                    data = resp.json()
                    # Parse response format
                    if is_openai:
                        choices = data.get('choices', [])
                        if choices and 'message' in choices[0]:
                            return True, choices[0]['message'].get('content', '').strip(), None
                        return False, "", "OpenAI returned empty choices in response."
                    else:
                        # Gemini response format
                        candidates = data.get('candidates', [])
                        if candidates and 'content' in candidates[0]:
                            parts = candidates[0]['content'].get('parts', [])
                            if parts:
                                return True, parts[0].get('text', '').strip(), None
                        return False, "", "Gemini returned empty candidates in response."

                # Status not 200
                status = resp.status_code
                err_body = resp.text[:300]
                last_error = f"HTTP {status}: {err_body}"

                # Do not retry quota exhaustion (429) or client auth errors (400, 401, 403)
                if status in (400, 401, 403, 429):
                    logger.warning(f"[{operation_name}] Request failed with non-retryable status {status}.")
                    return False, "", last_error

                # Transient server errors: 500, 502, 503, 504 -> retry with exponential backoff
                if attempt < max_retries and status in (500, 502, 503, 504):
                    backoff = (2 ** attempt)
                    logger.warning(f"[{operation_name}] Server error {status}. Retrying in {backoff}s (attempt {attempt + 1}/{max_retries})...")
                    time.sleep(backoff)
                    continue

                return False, "", last_error

            except requests.exceptions.Timeout:
                last_error = f"Request timed out after 25s on {operation_name}."
                if attempt < max_retries:
                    time.sleep(1)
                    continue
                return False, "", last_error
            except requests.exceptions.ConnectionError as ce:
                last_error = f"Connection error: {str(ce)}"
                if attempt < max_retries:
                    time.sleep(1)
                    continue
                return False, "", last_error
            except Exception as ex:
                last_error = f"Unexpected error during {operation_name}: {str(ex)}"
                return False, "", last_error

        return False, "", last_error

    def _extract_json(self, text: str) -> Optional[dict]:
        """Safely parses JSON from model output, stripping markdown code fences if present."""
        if not text:
            return None
        cleaned = text.strip()
        if cleaned.startswith("```"):
            import re
            cleaned = re.sub(r'^```(?:json)?\s*', '', cleaned)
            cleaned = re.sub(r'\s*```$', '', cleaned)
        try:
            return json.loads(cleaned)
        except Exception as e:
            logger.warning(f"Failed to parse JSON from AI response: {e}")
            # Try finding first { and last }
            start = cleaned.find('{')
            end = cleaned.rfind('}')
            if start != -1 and end != -1 and end > start:
                try:
                    return json.loads(cleaned[start:end+1])
                except Exception:
                    pass
            return None

# Singleton accessor
_GLOBAL_AI_PROVIDER: Optional[AIProviderManager] = None

def get_ai_provider() -> AIProviderManager:
    global _GLOBAL_AI_PROVIDER
    if _GLOBAL_AI_PROVIDER is None:
        _GLOBAL_AI_PROVIDER = AIProviderManager()
    return _GLOBAL_AI_PROVIDER
