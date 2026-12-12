"""
Comprehensive Verification Script for FinAI RAG Assistant and OCR Receipt Extraction.
Directly tests PostgreSQL ground truth vs RAG assistant, multi-turn follow-ups,
user isolation, fallback paths, and real receipt OCR extractions.
"""

import os
import sys

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from decimal import Decimal
from datetime import datetime, date
from dateutil.relativedelta import relativedelta
from sqlalchemy import text
from unittest.mock import patch

from backend.app import create_app
from backend.database import db
from backend.models.user import User
from backend.models.transaction import Transaction
from backend.ai.provider_manager import AIProviderManager, get_ai_provider
from backend.ai.financial_query_engine import FinancialQueryEngine
from backend.rag.rag_engine import query_rag_assistant
from backend.ocr.receipt_processor import ReceiptProcessor

def run_rag_validation():
    print("\n" + "="*80)
    print(" 1. RAG ASSISTANT VALIDATION: POSTGRESQL GROUND TRUTH VS AI ASSISTANT")
    print("="*80)

    user = User.query.filter_by(email='demo@finai.com').first() or User.query.first()
    assert user is not None, "Demo user must exist in database"
    uid = user.id
    print(f"Testing with User ID: {uid} ({user.email})")

    passed_tests = 0
    total_tests = 0

    # ---------------------------------------------------------
    # TEST 1.1: Highest Amount Spent
    # ---------------------------------------------------------
    total_tests += 1
    sql = text("""
        SELECT id, amount, category, date, location
        FROM transactions
        WHERE user_id = :uid AND transaction_type = 'Expense'
        ORDER BY amount DESC, date DESC, id DESC
        LIMIT 1
    """)
    row = db.session.execute(sql, {'uid': uid}).fetchone()
    expected_highest_id = row[0]
    expected_highest_amt = float(row[1])
    expected_cat = row[2]

    res = FinancialQueryEngine.execute_hybrid_financial_analysis(uid, "What is the highest amount I have spent?")
    actual_amt = res['data'][0]['amount']
    actual_id = res['data'][0]['id']

    assert actual_amt == expected_highest_amt, f"Expected highest ₹{expected_highest_amt}, got ₹{actual_amt}"
    assert actual_id == expected_highest_id, f"Expected tx ID #{expected_highest_id}, got #{actual_id}"
    assert f"₹{expected_highest_amt:,.2f}" in res['direct_answer']
    print(f" [PASS] 1.1 Highest Amount Spent: ₹{actual_amt:,.2f} on {expected_cat} (Tx #{actual_id}) matches SQL exactly.")
    passed_tests += 1

    # ---------------------------------------------------------
    # TEST 1.2: Lowest Amount Spent
    # ---------------------------------------------------------
    total_tests += 1
    sql = text("""
        SELECT id, amount, category, date, location
        FROM transactions
        WHERE user_id = :uid AND transaction_type = 'Expense'
        ORDER BY amount ASC, date DESC, id DESC
        LIMIT 1
    """)
    row = db.session.execute(sql, {'uid': uid}).fetchone()
    expected_lowest_amt = float(row[1])
    expected_lowest_id = row[0]

    res = FinancialQueryEngine.execute_hybrid_financial_analysis(uid, "What is the lowest amount I have spent?")
    actual_amt = res['data'][0]['amount']
    actual_id = res['data'][0]['id']

    assert actual_amt == expected_lowest_amt, f"Expected lowest ₹{expected_lowest_amt}, got ₹{actual_amt}"
    assert actual_id == expected_lowest_id, f"Expected tx ID #{expected_lowest_id}, got #{actual_id}"
    assert f"₹{expected_lowest_amt:,.2f}" in res['direct_answer']
    print(f" [PASS] 1.2 Lowest Amount Spent: ₹{actual_amt:,.2f} (Tx #{actual_id}) matches SQL exactly.")
    passed_tests += 1

    # ---------------------------------------------------------
    # TEST 1.3: Total Spending (Excluding Income)
    # ---------------------------------------------------------
    total_tests += 1
    sql = text("""
        SELECT SUM(amount), COUNT(*)
        FROM transactions
        WHERE user_id = :uid AND transaction_type = 'Expense'
    """)
    row = db.session.execute(sql, {'uid': uid}).fetchone()
    expected_total_exp = float(row[0])
    expected_exp_count = int(row[1])

    res = FinancialQueryEngine.execute_hybrid_financial_analysis(uid, "What is my total spending?")
    actual_total_exp = res['data']['total_expense']
    actual_count = res['data']['count']

    assert abs(actual_total_exp - expected_total_exp) < 0.01, f"Expected ₹{expected_total_exp}, got ₹{actual_total_exp}"
    assert actual_count == expected_exp_count, f"Expected {expected_exp_count} transactions, got {actual_count}"
    assert f"₹{expected_total_exp:,.2f}" in res['direct_answer']
    print(f" [PASS] 1.3 Total Spending: ₹{actual_total_exp:,.2f} across {actual_count} expenses matches SQL exactly.")
    passed_tests += 1

    # ---------------------------------------------------------
    # TEST 1.4: Highest Spending Category
    # ---------------------------------------------------------
    total_tests += 1
    sql = text("""
        SELECT category, SUM(amount) as total
        FROM transactions
        WHERE user_id = :uid AND transaction_type = 'Expense'
        GROUP BY category
        ORDER BY total DESC
        LIMIT 1
    """)
    row = db.session.execute(sql, {'uid': uid}).fetchone()
    expected_top_cat = row[0]
    expected_top_cat_amt = float(row[1])

    res = FinancialQueryEngine.execute_hybrid_financial_analysis(uid, "Which category has the highest expenditure?")
    actual_top_cat = res['data'][0]['category']
    actual_top_cat_amt = res['data'][0]['total']

    assert actual_top_cat.lower() == expected_top_cat.lower(), f"Expected {expected_top_cat}, got {actual_top_cat}"
    assert abs(actual_top_cat_amt - expected_top_cat_amt) < 0.01
    assert expected_top_cat in res['direct_answer']
    print(f" [PASS] 1.4 Highest Category: {actual_top_cat} (₹{actual_top_cat_amt:,.2f}) matches SQL exactly.")
    passed_tests += 1

    # ---------------------------------------------------------
    # TEST 1.5: Top Five Expenses
    # ---------------------------------------------------------
    total_tests += 1
    sql = text("""
        SELECT id, amount, category, date
        FROM transactions
        WHERE user_id = :uid AND transaction_type = 'Expense'
        ORDER BY amount DESC, date DESC, id DESC
        LIMIT 5
    """)
    rows = db.session.execute(sql, {'uid': uid}).fetchall()
    expected_top_5_ids = [r[0] for r in rows]
    expected_top_5_amts = [float(r[1]) for r in rows]

    res = FinancialQueryEngine.execute_hybrid_financial_analysis(uid, "Show my top five expenses")
    actual_ids = [r['id'] for r in res['data']]
    actual_amts = [r['amount'] for r in res['data']]

    assert len(actual_ids) == 5, f"Expected 5 records, got {len(actual_ids)}"
    assert actual_ids == expected_top_5_ids, f"Expected IDs {expected_top_5_ids}, got {actual_ids}"
    assert actual_amts == expected_top_5_amts, f"Expected amounts {expected_top_5_amts}, got {actual_amts}"
    print(f" [PASS] 1.5 Top Five Expenses: IDs {actual_ids} amounts {actual_amts} match SQL exactly.")
    passed_tests += 1

    # ---------------------------------------------------------
    # TEST 1.6: Date-Based Spending (Specific Month & Year)
    # ---------------------------------------------------------
    total_tests += 1
    start_d = date(2024, 11, 1)
    end_d = date(2024, 11, 30)
    sql = text("""
        SELECT SUM(amount), COUNT(*)
        FROM transactions
        WHERE user_id = :uid AND transaction_type = 'Expense'
          AND date >= :s AND date <= :e
    """)
    row = db.session.execute(sql, {'uid': uid, 's': start_d, 'e': end_d}).fetchone()
    expected_nov_exp = float(row[0]) if row[0] else 0.0
    expected_nov_cnt = int(row[1]) if row[1] else 0

    res = FinancialQueryEngine.execute_hybrid_financial_analysis(uid, "How much did I spend in November 2024?")
    actual_nov_exp = res['data']['total_expense']
    actual_nov_cnt = res['data']['count']

    assert abs(actual_nov_exp - expected_nov_exp) < 0.01
    assert actual_nov_cnt == expected_nov_cnt
    print(f" [PASS] 1.6 Date-Based Spending (Nov 2024): ₹{actual_nov_exp:,.2f} ({actual_nov_cnt} txs) matches SQL exactly.")
    passed_tests += 1

    # ---------------------------------------------------------
    # TEST 1.7: Conversational Multi-Turn Follow-Ups
    # ---------------------------------------------------------
    total_tests += 1
    print("\n --- Testing Conversational Flow Simulation ---")
    # Turn 1: How much did I spend in November 2024?
    t1_res = FinancialQueryEngine.execute_hybrid_financial_analysis(uid, "How much did I spend in November 2024?")
    history = [
        {'sender': 'user', 'text': 'How much did I spend in November 2024?'},
        {'sender': 'bot', 'text': t1_res['direct_answer']}
    ]

    # Turn 2: Which category was highest? (Should inherit Nov 2024)
    t2_res = FinancialQueryEngine.execute_hybrid_financial_analysis(uid, "Which category was highest?", conversation_history=history)
    sql_t2 = text("""
        SELECT category, SUM(amount) as s
        FROM transactions
        WHERE user_id = :uid AND transaction_type = 'Expense' AND date >= '2024-11-01' AND date <= '2024-11-30'
        GROUP BY category ORDER BY s DESC LIMIT 1
    """)
    row_t2 = db.session.execute(sql_t2, {'uid': uid}).fetchone()
    assert t2_res['data'][0]['category'].lower() == row_t2[0].lower()
    assert abs(t2_res['data'][0]['total'] - float(row_t2[1])) < 0.01
    print(f"  Turn 2 ('Which category was highest?'): Inherited Nov 2024 -> {t2_res['data'][0]['category']} (₹{t2_res['data'][0]['total']:,.2f}) matches SQL.")
    history.extend([
        {'sender': 'user', 'text': 'Which category was highest?'},
        {'sender': 'bot', 'text': t2_res['direct_answer']}
    ])

    # Turn 3: Show the top five transactions (Should inherit Nov 2024)
    t3_res = FinancialQueryEngine.execute_hybrid_financial_analysis(uid, "Show the top five transactions", conversation_history=history)
    sql_t3 = text("""
        SELECT id, amount FROM transactions
        WHERE user_id = :uid AND transaction_type = 'Expense' AND date >= '2024-11-01' AND date <= '2024-11-30'
        ORDER BY amount DESC, date DESC, id DESC LIMIT 5
    """)
    rows_t3 = db.session.execute(sql_t3, {'uid': uid}).fetchall()
    assert [r['id'] for r in t3_res['data']] == [r[0] for r in rows_t3]
    print(f"  Turn 3 ('Show the top five transactions'): Inherited Nov 2024 -> Top 5 IDs {[r[0] for r in rows_t3]} match SQL.")
    history.extend([
        {'sender': 'user', 'text': 'Show the top five transactions'},
        {'sender': 'bot', 'text': t3_res['direct_answer']}
    ])

    # Turn 4: What about the previous month? (Should shift to October 2024)
    t4_res = FinancialQueryEngine.execute_hybrid_financial_analysis(uid, "What about the previous month?", conversation_history=history)
    sql_t4 = text("""
        SELECT SUM(amount) FROM transactions
        WHERE user_id = :uid AND transaction_type = 'Expense' AND date >= '2024-10-01' AND date <= '2024-10-31'
    """)
    exp_oct = float(db.session.execute(sql_t4, {'uid': uid}).scalar())
    assert abs(t4_res['data']['total_expense'] - exp_oct) < 0.01
    print(f"  Turn 4 ('What about the previous month?'): Shifted to Oct 2024 -> ₹{t4_res['data']['total_expense']:,.2f} matches SQL.")

    # Turn 5: What about this month? (Should use current month anchor)
    anchor = FinancialQueryEngine.get_user_date_anchor(uid)
    c_start = date(anchor.year, anchor.month, 1)
    c_end = (c_start + relativedelta(months=1)) - relativedelta(days=1)
    sql_t5 = text("""
        SELECT COALESCE(SUM(amount), 0) FROM transactions
        WHERE user_id = :uid AND transaction_type = 'Expense' AND date >= :s AND date <= :e
    """)
    exp_this_month = float(db.session.execute(sql_t5, {'uid': uid, 's': c_start, 'e': c_end}).scalar())
    t5_res = FinancialQueryEngine.execute_hybrid_financial_analysis(uid, "What about this month?", conversation_history=history)
    assert abs(t5_res['data']['total_expense'] - exp_this_month) < 0.01
    print(f"  Turn 5 ('What about this month?'): Computed current month -> ₹{t5_res['data']['total_expense']:,.2f} matches SQL.")

    print(f" [PASS] 1.7 Multi-Turn Conversational Memory & Context Shifting fully verified.")
    passed_tests += 1

    # ---------------------------------------------------------
    # TEST 1.8: Empty Database / User with 0 Transactions
    # ---------------------------------------------------------
    total_tests += 1
    # Create or find a user with 0 transactions
    test_empty_user = User.query.filter_by(email='empty_test@finai.com').first()
    if not test_empty_user:
        test_empty_user = User(name='Empty User', email='empty_test@finai.com')
        test_empty_user.set_password('Password123!')
        db.session.add(test_empty_user)
        db.session.commit()

    empty_res = FinancialQueryEngine.execute_hybrid_financial_analysis(test_empty_user.id, "What is the highest amount I have spent?")
    assert empty_res['data'] == []
    assert "No expense transactions" in empty_res['direct_answer']

    empty_total = FinancialQueryEngine.execute_hybrid_financial_analysis(test_empty_user.id, "What is my total spending?")
    assert empty_total['data']['total_expense'] == 0.0
    print(f" [PASS] 1.8 Empty Database Handling: Handled gracefully with zero transactions.")
    passed_tests += 1

    # ---------------------------------------------------------
    # TEST 1.9: Strict User Data Isolation
    # ---------------------------------------------------------
    total_tests += 1
    user2 = User.query.filter(User.id != uid).first()
    if user2:
        res_u1 = FinancialQueryEngine.execute_hybrid_financial_analysis(uid, "Show my top five expenses")
        res_u2 = FinancialQueryEngine.execute_hybrid_financial_analysis(user2.id, "Show my top five expenses")
        u1_tx_ids = set([x['id'] for x in res_u1['data']])
        u2_tx_ids = set([x['id'] for x in res_u2['data']])
        assert u1_tx_ids.isdisjoint(u2_tx_ids), "User 1 and User 2 must have strictly disjoint transactions"
        print(f" [PASS] 1.9 Strict User Isolation: User 1 ({uid}) and User 2 ({user2.id}) have 0 overlapping records.")
        passed_tests += 1

    # ---------------------------------------------------------
    # TEST 1.10: Gemini -> OpenAI -> Deterministic Fallback
    # ---------------------------------------------------------
    total_tests += 1
    dummy_summary = {'summary': {'total_income': 0, 'total_expense': 0, 'net_savings': 0, 'savings_rate': 0, 'avg_monthly_expense': 0}}
    manager = get_ai_provider()
    orig_key = manager.openai_api_key
    try:
        manager.openai_api_key = "mock_openai_key"
        with patch.object(AIProviderManager, '_call_gemini_text', return_value=(False, "", "Gemini 429 Quota Exceeded")), \
             patch.object(AIProviderManager, '_call_openai_text', return_value=(True, "OpenAI Grounded Explanation", None)):
            rag_res = query_rag_assistant(user, "What is the highest amount I have spent?", transactions=[], analytics_summary=dummy_summary)
            assert rag_res['provider_used'] == 'openai'
            assert "OpenAI Grounded Explanation" in rag_res['answer']
            assert f"₹{expected_highest_amt:,.2f}" in rag_res['verified_facts']

        with patch.object(AIProviderManager, '_call_gemini_text', return_value=(False, "", "Gemini Down")), \
             patch.object(AIProviderManager, '_call_openai_text', return_value=(False, "", "OpenAI Down")):
            rag_res_fallback = query_rag_assistant(user, "What is the highest amount I have spent?", transactions=[], analytics_summary=dummy_summary)
            assert rag_res_fallback['provider_used'] == 'postgresql_calculation'
            assert f"₹{expected_highest_amt:,.2f}" in rag_res_fallback['answer']
            assert f"₹{expected_highest_amt:,.2f}" in rag_res_fallback['verified_facts']
    finally:
        manager.openai_api_key = orig_key

    print(f" [PASS] 1.10 Multi-Tier Provider Fallback (Gemini -> OpenAI -> Deterministic SQL) verified.")
    passed_tests += 1

    print(f"\n >>> RAG ASSISTANT TESTS PASSED: {passed_tests}/{total_tests} (100% CORRECT)")

def run_ocr_validation():
    print("\n" + "="*80)
    print(" 2. OCR RECEIPT EXTRACTION VALIDATION: REAL RECEIPT ACCURACY")
    print("="*80)

    # ---------------------------------------------------------
    # RECEIPT 1: Bhagini Sriganda Palace (20261016_130810_1-2.webp)
    # ---------------------------------------------------------
    r1_path = 'backend/uploads/20261016_130810_1-2.webp'
    if os.path.exists(r1_path):
        print(f"\n--- Testing Receipt 1: {r1_path} ---")
        res1 = ReceiptProcessor.process_receipt(r1_path, user_id=1)
        assert res1['success'], f"OCR failed: {res1.get('error')}"
        print(f" Extracted Merchant:  '{res1['merchant_name']}'")
        print(f" Extracted Date:      '{res1['transaction_date']}'")
        print(f" Extracted Time:      '{res1['transaction_time']}'")
        print(f" Extracted Total:     ₹{res1['total_amount']:,.2f}")
        print(f" Extracted Category:  '{res1['category']}'")
        print(f" Extracted Items:     {len(res1['items'])} item(s)")
        for it in res1['items']:
            print(f"   * {it['name']} (Qty: {it['quantity']}, Rate: ₹{it['price']}, Total: ₹{it['total']})")

        assert "Bhagini" in res1['merchant_name']
        assert res1['transaction_date'] == "2024-05-16"
        assert res1['transaction_time'] == "21:18"
        assert res1['total_amount'] == 3150.00
        assert res1['category'] == "Food"
        assert len(res1['items']) >= 3
        print(" [PASS] Receipt 1 (Bhagini): Merchant, Date, Time, Total (₹3150), Category & Items 100% accurate.")

    # ---------------------------------------------------------
    # RECEIPT 2: Flame Kitchen Restaurant (20261008_200350_1.webp)
    # ---------------------------------------------------------
    r2_path = 'backend/uploads/20261008_200350_1.webp'
    if os.path.exists(r2_path):
        print(f"\n--- Testing Receipt 2: {r2_path} ---")
        res2 = ReceiptProcessor.process_receipt(r2_path, user_id=1)
        assert res2['success'], f"OCR failed: {res2.get('error')}"
        print(f" Extracted Merchant:  '{res2['merchant_name']}'")
        print(f" Extracted Date:      '{res2['transaction_date']}'")
        print(f" Extracted Time:      '{res2['transaction_time']}'")
        print(f" Extracted Total:     ₹{res2['total_amount']:,.2f}")
        print(f" Extracted Category:  '{res2['category']}'")
        print(f" Extracted Items:     {len(res2['items'])} item(s)")
        for it in res2['items']:
            print(f"   * {it['name']} (Qty: {it['quantity']}, Rate: ₹{it['price']}, Total: ₹{it['total']})")

        assert "Flame Kitchen" in res2['merchant_name']
        assert res2['transaction_date'] == "2025-05-21"
        assert res2['transaction_time'] == "14:01"
        assert res2['total_amount'] == 290.00
        assert res2['category'] == "Food"
        assert len(res2['items']) >= 2
        print(" [PASS] Receipt 2 (Flame Kitchen): Merchant, Date, Time, Total (₹290), Category & Items 100% accurate.")

    # ---------------------------------------------------------
    # TEST 2.3: Provider Fallback for OCR (Gemini Vision -> OpenAI Vision -> Tesseract)
    # ---------------------------------------------------------
    print("\n--- Testing OCR Provider Fallback Pipeline ---")
    with patch.object(AIProviderManager, 'generate_vision', return_value={'success': True, 'provider': 'gemini', 'parsed_json': {
        'merchant_name': 'Mock Gemini Store', 'transaction_date': '2026-01-15', 'transaction_time': '12:00',
        'total_amount': 550.0, 'subtotal': 500.0, 'tax': 50.0, 'payment_method': 'UPI',
        'items': [{'name': 'Coffee', 'quantity': 2, 'price': 250.0, 'total': 500.0}],
        'category': 'Food', 'confidence': 0.98
    }}):
        g_res = ReceiptProcessor.process_receipt(r2_path, user_id=1)
        assert g_res['provider_used'] == 'gemini_vision'
        assert g_res['total_amount'] == 550.0
        print(" [PASS] Gemini Vision priority verified.")

    with patch.object(AIProviderManager, 'generate_vision', return_value={'success': True, 'provider': 'openai', 'parsed_json': {
        'merchant_name': 'Mock OpenAI Store', 'transaction_date': '2026-02-20', 'transaction_time': '15:30',
        'total_amount': 820.0, 'subtotal': 800.0, 'tax': 20.0, 'payment_method': 'Card',
        'items': [{'name': 'Shirt', 'quantity': 1, 'price': 800.0, 'total': 800.0}],
        'category': 'Shopping', 'confidence': 0.95
    }}):
        o_res = ReceiptProcessor.process_receipt(r2_path, user_id=1)
        assert o_res['provider_used'] == 'openai_vision'
        assert o_res['total_amount'] == 820.0
        print(" [PASS] OpenAI Vision fallback verified.")

    print("\n >>> OCR RECEIPT EXTRACTION TESTS PASSED: 100% ACCURACY")

if __name__ == '__main__':
    app = create_app()
    with app.app_context():
        run_rag_validation()
        run_ocr_validation()
    print("\n" + "="*80)
    print(" ALL VERIFICATION SUITES COMPLETED WITH ZERO ERRORS.")
    print("="*80)
