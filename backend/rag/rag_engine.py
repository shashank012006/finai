import os
import re
import json
import logging
import numpy as np
import pandas as pd
from sentence_transformers import SentenceTransformer
import faiss

from backend.ai.provider_manager import get_ai_provider
from backend.ai.financial_query_engine import FinancialQueryEngine

logger = logging.getLogger('FinAI.RAG')

# Global cache for sentence transformer model
_EMBEDDING_MODEL = None

CATEGORIES_LIST = [
    'food', 'groceries', 'rent', 'utilities', 'education', 'entertainment',
    'shopping', 'healthcare', 'transportation', 'travel', 'salary', 'freelance', 'investment', 'others'
]

def get_embedding_model():
    global _EMBEDDING_MODEL
    if _EMBEDDING_MODEL is None:
        _EMBEDDING_MODEL = SentenceTransformer('all-MiniLM-L6-v2')
    return _EMBEDDING_MODEL

def generate_user_financial_documents(user, transactions, analytics_summary, forecast_data=None):
    """
    Constructs user-isolated financial context chunks from authenticated user records.
    Metadata-aware chunking covering summary metrics, categories, trends, insights, and individual transactions.
    """
    docs = []

    # 1. Profile & Executive Summary Chunk
    summary_text = (
        f"User Profile: Name: {user.name}, Email: {user.email}. "
        f"Financial Summary: Total Income: ₹{analytics_summary['summary']['total_income']:,.2f}, "
        f"Total Expenses: ₹{analytics_summary['summary']['total_expense']:,.2f}, "
        f"Net Savings: ₹{analytics_summary['summary']['net_savings']:,.2f}, "
        f"Savings Rate: {analytics_summary['summary']['savings_rate']}%, "
        f"Average Monthly Expenditure: ₹{analytics_summary['summary']['avg_monthly_expense']:,.2f}."
    )
    docs.append(summary_text)

    # 2. Category Breakdown Chunk
    if analytics_summary.get('category_breakdown'):
        cat_texts = []
        for cat in analytics_summary['category_breakdown']:
            cat_texts.append(f"Category {cat['category']}: Total ₹{cat['total']:,.2f} across {cat['count']} transactions ({cat['percentage']}% of expenses).")
        docs.append("Category Spending Breakdown: " + " ".join(cat_texts))

    # 3. Monthly Financial Trends Chunk
    if analytics_summary.get('monthly_trend'):
        trend_texts = []
        for m in analytics_summary['monthly_trend']:
            trend_texts.append(f"Month {m['month']}: Income ₹{m['income']:,.2f}, Expense ₹{m['expense']:,.2f}, Savings ₹{m['savings']:,.2f}.")
        docs.append("Monthly Financial Trends: " + " ".join(trend_texts))

    # 4. Dynamic Insights & Anomalies Chunk
    if analytics_summary.get('insights'):
        docs.append("Dynamic Insights: " + " ".join(analytics_summary['insights']))

    # 5. Forecast Predictions Chunk
    if forecast_data and not forecast_data.get('insufficient_data') and forecast_data.get('predictions'):
        preds_text = ", ".join([f"{p.get('month', p.get('date', 'N/A'))}: ₹{(p.get('amount', p.get('predicted', 0))):,.2f}" for p in forecast_data['predictions']])
        docs.append(f"Forecast Predictions ({forecast_data.get('model_name', 'Best Model')}): Projected expenditure for upcoming months: {preds_text}.")

    # 6. Detailed Transactions List Chunks (semantic chunks of up to 50 transactions)
    if transactions:
        for i in range(0, min(len(transactions), 60), 10):
            tx_batch = transactions[i:i+10]
            lines = [f"TX #{t['id']} on {t['date']}: {t['transaction_type']} ₹{t['amount']:,.2f} for '{t['category']}' via {t['payment_mode']} at '{t.get('location', '')}'. Notes: {t.get('notes', '')}" for t in tx_batch]
            docs.append("Transaction Records:\n" + "\n".join(lines))

    return docs

def build_faiss_index(docs):
    """
    Builds a FAISS index on user document chunks.
    """
    if not docs:
        return None, []
    model = get_embedding_model()
    embeddings = model.encode(docs)
    dimension = embeddings.shape[1]
    index = faiss.IndexFlatL2(dimension)
    index.add(np.array(embeddings).astype('float32'))
    return index, docs

def detect_and_answer_financial_intent(query_text, user, transactions, analytics_summary, forecast_data):
    """
    Direct deterministic calculation fallback for backward compatibility.
    """
    analysis = FinancialQueryEngine.execute_hybrid_financial_analysis(user.id, query_text)
    if analysis and analysis.get('direct_answer'):
        return analysis['direct_answer']
    return None

def query_rag_assistant(user, query_text, transactions, analytics_summary,
                       forecast_data=None, api_key='', provider='gemini',
                       conversation_history=None):
    """
    Advanced Hybrid RAG Assistant:
    1. Runs natural language intent detection and exact SQL computations on PostgreSQL.
    2. Builds/queries FAISS index for semantic retrieval on user transactions.
    3. Synthesizes a grounded conversational response using Gemini API (with OpenAI fallback).
    4. Falls back gracefully to verified PostgreSQL calculation if AI providers are unreachable.
    """
    if not query_text or not query_text.strip():
        return {
            'answer': 'Please enter a valid financial question.',
            'retrieved_context': [],
            'verified_facts': '',
            'provider_used': 'none'
        }

    # Step 1: SQL Ground Truth Computation on PostgreSQL
    sql_analysis = FinancialQueryEngine.execute_hybrid_financial_analysis(
        user_id=user.id,
        query=query_text,
        conversation_history=conversation_history
    )
    verified_facts = sql_analysis.get('facts_text', '')
    direct_sql_answer = sql_analysis.get('direct_answer')

    # Step 2: FAISS Semantic Vector Retrieval
    docs = generate_user_financial_documents(user, transactions, analytics_summary, forecast_data)
    index, indexed_docs = build_faiss_index(docs)

    retrieved_chunks = []
    if index and indexed_docs:
        model = get_embedding_model()
        query_emb = model.encode([query_text]).astype('float32')
        k = min(4, len(indexed_docs))
        distances, indices = index.search(query_emb, k)
        retrieved_chunks = [indexed_docs[i] for i in indices[0] if i < len(indexed_docs)]

    # Step 3: Grounded Synthesis with Gemini -> OpenAI Fallback
    context_str = "\n\n".join(retrieved_chunks) if retrieved_chunks else "No specific context snippets found."
    
    # Build conversation memory string
    history_str = ""
    if conversation_history:
        recent_turns = conversation_history[-4:]
        history_lines = []
        for t in recent_turns:
            role = "User" if t.get('sender') == 'user' else "Assistant"
            history_lines.append(f"{role}: {t.get('text', '')}")
        history_str = "\n".join(history_lines)

    ai_provider = get_ai_provider()

    system_prompt = (
        f"You are the personalized AI Financial Assistant for {user.name}.\n"
        f"CRITICAL GROUNDING RULES:\n"
        f"1. PostgreSQL is the absolute source of truth for numerical calculations. NEVER invent or alter financial amounts.\n"
        f"2. Use the VERIFIED DATABASE FACTS below as your primary numbers:\n"
        f"   VERIFIED DATABASE FACTS: {verified_facts}\n"
        f"3. Base your explanation on the retrieved financial context and answer the user question accurately.\n"
        f"4. Format amounts cleanly in Indian Rupees (₹). Be concise, helpful, and professional.\n"
        f"5. If the database does not contain sufficient information, state that clearly."
    )

    user_prompt = f"RETRIEVED CONTEXT:\n{context_str}\n\n"
    if history_str:
        user_prompt += f"CONVERSATION HISTORY:\n{history_str}\n\n"
    user_prompt += f"USER QUESTION: {query_text}"

    ai_result = ai_provider.generate_text(
        prompt=user_prompt,
        system_instruction=system_prompt,
        temperature=0.2,
        max_tokens=1000
    )

    intent = sql_analysis.get('intent', 'general')
    period_label = sql_analysis.get('period_label', 'across all time')
    financial_data = sql_analysis.get('data')
    suggested_followups = sql_analysis.get('suggested_followups', [])
    query_plan = {
        'intent': intent,
        'period_label': period_label,
        'has_sql_facts': bool(verified_facts),
        'faiss_chunks_count': len(retrieved_chunks)
    }

    if ai_result.get('success') and ai_result.get('text'):
        return {
            'answer': ai_result['text'],
            'retrieved_context': retrieved_chunks,
            'verified_facts': verified_facts,
            'provider_used': ai_result.get('provider', 'gemini'),
            'model_used': ai_result.get('model'),
            'financial_data': financial_data,
            'intent': intent,
            'period_label': period_label,
            'suggested_followups': suggested_followups,
            'direct_sql_answer': direct_sql_answer,
            'query_plan': query_plan
        }

    # If AI Provider call failed, return the verified PostgreSQL calculation answer directly
    fallback_answer = direct_sql_answer or f"Based on your database records: {verified_facts}"
    logger.info(f"Using direct PostgreSQL calculation fallback for user #{user.id}")

    return {
        'answer': fallback_answer,
        'retrieved_context': retrieved_chunks,
        'verified_facts': verified_facts,
        'provider_used': 'postgresql_calculation',
        'financial_data': financial_data,
        'intent': intent,
        'period_label': period_label,
        'suggested_followups': suggested_followups,
        'direct_sql_answer': direct_sql_answer,
        'query_plan': query_plan
    }

def call_llm_api(query, context, user_name, analytics_summary, api_key, provider):
    """
    Backward-compatibility wrapper forwarding to AIProviderManager.
    """
    ai_provider = get_ai_provider()
    system_prompt = (
        f"You are a personalized AI Financial Assistant for {user_name}.\n"
        f"Base your answer strictly on the financial context below in ₹."
    )
    prompt = f"CONTEXT:\n{context}\n\nQUESTION: {query}"
    res = ai_provider.generate_text(prompt=prompt, system_instruction=system_prompt)
    if res.get('success'):
        return res['text']
    return f"Calculated Summary: {analytics_summary.get('insights', ['No insights available'])[0]}"
