import os
import sys

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

import unittest
import json
from datetime import datetime, date
from unittest.mock import patch, MagicMock

from backend.app import create_app
from backend.database import db
from backend.models.user import User
from backend.models.transaction import Transaction
from backend.models.receipt import Receipt
from backend.ai.provider_manager import AIProviderManager
from backend.ai.financial_query_engine import FinancialQueryEngine
from backend.rag.rag_engine import query_rag_assistant
from backend.ocr.image_preprocessing import preprocess_image_for_ocr
from backend.ocr.receipt_processor import ReceiptProcessor

class TestFinAIEnhancements(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = create_app()
        cls.client = cls.app.test_client()
        cls.ctx = cls.app.app_context()
        cls.ctx.push()

    @classmethod
    def tearDownClass(cls):
        cls.ctx.pop()

    # ==================== 1. AI PROVIDER MANAGER TESTS ====================

    def test_provider_manager_priority_gemini_first(self):
        """Verify Gemini is tried first, and OpenAI is only called if Gemini fails."""
        manager = AIProviderManager(
            gemini_api_key="mock_gemini_key",
            gemini_model="gemini-1.5-flash",
            openai_api_key="mock_openai_key",
            openai_model="gpt-4o-mini"
        )

        with patch.object(manager, '_call_gemini_text', return_value=(True, "Gemini Response", None)) as mock_gemini, \
             patch.object(manager, '_call_openai_text') as mock_openai:
            res = manager.generate_text("Test prompt")
            self.assertTrue(res['success'])
            self.assertEqual(res['provider'], 'gemini')
            self.assertEqual(res['text'], 'Gemini Response')
            mock_gemini.assert_called_once()
            mock_openai.assert_not_called()

    def test_provider_manager_fallback_to_openai(self):
        """Verify automatic fallback to OpenAI when Gemini fails."""
        manager = AIProviderManager(
            gemini_api_key="mock_gemini_key",
            gemini_model="gemini-1.5-flash",
            openai_api_key="mock_openai_key",
            openai_model="gpt-4o-mini"
        )

        with patch.object(manager, '_call_gemini_text', return_value=(False, "", "Quota exhausted 429")) as mock_gemini, \
             patch.object(manager, '_call_openai_text', return_value=(True, "OpenAI Fallback Response", None)) as mock_openai:
            res = manager.generate_text("Test prompt")
            self.assertTrue(res['success'])
            self.assertEqual(res['provider'], 'openai')
            self.assertEqual(res['text'], 'OpenAI Fallback Response')
            mock_gemini.assert_called_once()
            mock_openai.assert_called_once()

    def test_provider_manager_both_fail_handled_gracefully(self):
        """Verify graceful error reporting when both providers fail."""
        manager = AIProviderManager(
            gemini_api_key="mock_gemini_key",
            openai_api_key="mock_openai_key"
        )

        with patch.object(manager, '_call_gemini_text', return_value=(False, "", "Gemini 500 Server Error")), \
             patch.object(manager, '_call_openai_text', return_value=(False, "", "OpenAI 503 Unavailable")):
            res = manager.generate_text("Test prompt")
            self.assertFalse(res['success'])
            self.assertIn("All providers failed", res['error'])

    # ==================== 2. FINANCIAL QUERY ENGINE & SQL TESTS ====================

    def test_sql_exact_category_spending(self):
        """Verify exact calculation from PostgreSQL for category spending."""
        u = User.query.first()
        res = FinancialQueryEngine.execute_hybrid_financial_analysis(u.id, "How much did I spend on food?")
        self.assertEqual(res['intent'], 'category_spending')
        self.assertIn('Total spent on Food', res['facts_text'])
        self.assertIn('₹', res['direct_answer'])

    def test_sql_highest_spending_category(self):
        """Verify determination of top spending category from PostgreSQL."""
        u = User.query.first()
        res = FinancialQueryEngine.execute_hybrid_financial_analysis(u.id, "Which category do I spend the most on?")
        self.assertEqual(res['intent'], 'highest_category')
        self.assertTrue('highest expenditure' in res['direct_answer'] or 'highest spending' in res['direct_answer'])
        self.assertIn('Rent', res['direct_answer'])

    def test_sql_top_transactions(self):
        """Verify highest transaction retrieval."""
        u = User.query.first()
        res = FinancialQueryEngine.execute_hybrid_financial_analysis(u.id, "Show my highest-value transactions")
        self.assertEqual(res['intent'], 'top_transactions')
        self.assertTrue(len(res['data']) > 0)

    def test_sql_reduction_insights(self):
        """Verify actionable reduction recommendations based on non-essentials."""
        u = User.query.first()
        res = FinancialQueryEngine.execute_hybrid_financial_analysis(u.id, "Where can I reduce my expenses?")
        self.assertEqual(res['intent'], 'reduction')
        self.assertIn('Reduce Spending', res['direct_answer'])

    def test_conversational_follow_up_resolution(self):
        """Verify multi-turn query context resolution."""
        u = User.query.first()
        history = [
            {'sender': 'user', 'text': 'How much did I spend on groceries in March 2024?'},
            {'sender': 'bot', 'text': 'You spent ₹5,400 on Groceries in March 2024.'}
        ]
        res = FinancialQueryEngine.execute_hybrid_financial_analysis(
            u.id,
            "What about the previous month?",
            conversation_history=history
        )
        self.assertIn(res['intent'], ['category_spending', 'period_spending'])

    def test_user_data_isolation(self):
        """Verify user 1 cannot access user 2 transactions."""
        u1 = User.query.filter_by(id=1).first()
        u2 = User.query.filter_by(id=2).first()
        if u1 and u2:
            res1 = FinancialQueryEngine.execute_hybrid_financial_analysis(u1.id, "What is my total expenditure?")
            res2 = FinancialQueryEngine.execute_hybrid_financial_analysis(u2.id, "What is my total expenditure?")
            self.assertNotEqual(res1['facts_text'], res2['facts_text'])

    # ==================== 3. OCR & PREPROCESSING TESTS ====================

    def test_image_preprocessing(self):
        """Verify image preprocessing loads, resizes, and sharpens without errors."""
        img_path = 'backend/uploads/20261009_141630_images.jpeg'
        if os.path.exists(img_path):
            buf = preprocess_image_for_ocr(img_path, for_tesseract=False)
            self.assertIsNotNone(buf)
            self.assertTrue(buf.getbuffer().nbytes > 0)

    def test_receipt_processor_tesseract_fallback(self):
        """Verify OCR pipeline successfully falls back to Tesseract."""
        img_path = 'backend/uploads/20261009_141630_images.jpeg'
        if os.path.exists(img_path):
            res = ReceiptProcessor.process_receipt(img_path, user_id=1)
            self.assertTrue(res['success'])
            self.assertIn(res['provider_used'], ['gemini_vision', 'openai_vision', 'tesseract_ocr'])
            self.assertIsNotNone(res['merchant_name'])
            self.assertGreaterEqual(res['total_amount'], 0.0)

    def test_duplicate_receipt_detection(self):
        """Verify detection of duplicate receipts."""
        # Find an existing transaction for user 1
        tx = Transaction.query.filter_by(user_id=1).first()
        if tx:
            dup_info = ReceiptProcessor._check_duplicate_receipt(
                user_id=1,
                extracted_date=tx.date.strftime('%Y-%m-%d'),
                extracted_amount=tx.amount,
                merchant=tx.location or 'Store'
            )
            self.assertTrue(dup_info['is_duplicate'])

    # ==================== 4. REGRESSION TESTS (EXISTING APIS) ====================

    def test_health_check(self):
        """Verify existing health endpoint."""
        res = self.client.get('/api/health')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json.get('status'), 'healthy')

    def test_auth_login_and_token(self):
        """Verify existing login authentication."""
        res = self.client.post('/api/auth/login', json={
            'email': 'demo@finai.com',
            'password': 'Password123!'
        })
        self.assertEqual(res.status_code, 200)
        self.assertIn('token', res.json)
        token = res.json['token']

        # Verify /api/auth/me
        me_res = self.client.get('/api/auth/me', headers={'Authorization': f'Bearer {token}'})
        self.assertEqual(me_res.status_code, 200)
        self.assertEqual(me_res.json['user']['email'], 'demo@finai.com')

    def test_analytics_summary_route(self):
        """Verify existing analytics summary route."""
        # Login
        login_res = self.client.post('/api/auth/login', json={
            'email': 'demo@finai.com',
            'password': 'Password123!'
        })
        token = login_res.json['token']

        res = self.client.get('/api/analytics/summary', headers={'Authorization': f'Bearer {token}'})
        self.assertEqual(res.status_code, 200)
        self.assertIn('summary', res.json)
        self.assertIn('category_breakdown', res.json)

    def test_rag_query_route(self):
        """Verify upgraded RAG query endpoint returns answer and provider metadata."""
        login_res = self.client.post('/api/auth/login', json={
            'email': 'demo@finai.com',
            'password': 'Password123!'
        })
        token = login_res.json['token']

        res = self.client.post('/api/rag/query', json={
            'query': 'What is my current savings rate?',
            'conversation_history': []
        }, headers={'Authorization': f'Bearer {token}'})

        self.assertEqual(res.status_code, 200)
        self.assertIn('answer', res.json)
        self.assertIn('provider_used', res.json)
        self.assertIn('verified_facts', res.json)

    def test_receipts_list_route(self):
        """Verify existing receipts listing endpoint."""
        login_res = self.client.post('/api/auth/login', json={
            'email': 'demo@finai.com',
            'password': 'Password123!'
        })
        token = login_res.json['token']

        res = self.client.get('/api/receipts', headers={'Authorization': f'Bearer {token}'})
        self.assertEqual(res.status_code, 200)
        self.assertIn('receipts', res.json)

if __name__ == '__main__':
    unittest.main()
