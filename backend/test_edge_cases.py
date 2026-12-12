import os
import sys

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

import unittest
from datetime import datetime, date
from backend.app import create_app
from backend.database import db
from backend.models.user import User
from backend.models.transaction import Transaction
from backend.ai.financial_query_engine import FinancialQueryEngine
from backend.rag.rag_engine import query_rag_assistant
from backend.services.analytics_service import calculate_user_analytics
from backend.ocr.receipt_processor import ReceiptProcessor

class TestFinAIEdgeCases(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = create_app()
        cls.client = cls.app.test_client()
        cls.ctx = cls.app.app_context()
        cls.ctx.push()

    @classmethod
    def tearDownClass(cls):
        cls.ctx.pop()

    def test_transaction_crud_regression(self):
        """Test full Transaction CRUD cycle via API."""
        # Login
        login_res = self.client.post('/api/auth/login', json={
            'email': 'demo@finai.com',
            'password': 'Password123!'
        })
        token = login_res.json['token']
        headers = {'Authorization': f'Bearer {token}'}

        # 1. CREATE Transaction
        create_res = self.client.post('/api/transactions', json={
            'date': '2026-10-30',
            'transaction_type': 'Expense',
            'category': 'Groceries',
            'amount': 450.75,
            'payment_mode': 'UPI',
            'location': 'Fresh Mart Supermarket',
            'notes': 'Test Grocery Purchase'
        }, headers=headers)
        self.assertEqual(create_res.status_code, 201)
        tx_id = create_res.json['transaction']['id']

        # 2. READ Transaction
        get_res = self.client.get(f'/api/transactions?search=Fresh+Mart', headers=headers)
        self.assertEqual(get_res.status_code, 200)
        self.assertTrue(any(t['id'] == tx_id for t in get_res.json['transactions']))

        # 3. UPDATE Transaction
        update_res = self.client.put(f'/api/transactions/{tx_id}', json={
            'amount': 525.00,
            'notes': 'Updated Fresh Mart Purchase'
        }, headers=headers)
        self.assertEqual(update_res.status_code, 200)
        self.assertEqual(update_res.json['transaction']['amount'], 525.00)

        # 4. DELETE Transaction
        delete_res = self.client.delete(f'/api/transactions/{tx_id}', headers=headers)
        self.assertEqual(delete_res.status_code, 200)

    def test_no_matching_records_question(self):
        """Test asking about non-existent category/period."""
        u = User.query.first()
        res = FinancialQueryEngine.execute_hybrid_financial_analysis(
            u.id,
            "How much did I spend on healthcare in year 2010?"
        )
        self.assertEqual(res['intent'], 'category_spending')
        self.assertEqual(res['data']['total'], 0.0)
        self.assertIn("did not have any recorded expenses", res['direct_answer'])

    def test_ambiguous_question(self):
        """Test handling of ambiguous question."""
        u = User.query.first()
        txs = Transaction.query.filter_by(user_id=u.id).order_by(Transaction.date.desc()).limit(50).all()
        tx_list = [t.to_dict() for t in txs]
        analytics = calculate_user_analytics(tx_list)

        res = query_rag_assistant(
            user=u,
            query_text="How is my money looking?",
            transactions=tx_list,
            analytics_summary=analytics
        )
        self.assertIsNotNone(res['answer'])
        self.assertTrue(len(res['answer']) > 10)

if __name__ == '__main__':
    unittest.main()
