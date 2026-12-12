import re
from datetime import datetime, date
from dateutil.relativedelta import relativedelta
from sqlalchemy import text
from typing import Dict, Any, List, Optional, Tuple
from backend.database import db

CATEGORIES_LIST = [
    'food', 'groceries', 'rent', 'utilities', 'education', 'entertainment',
    'shopping', 'healthcare', 'transportation', 'travel', 'salary', 'freelance', 'investment', 'others'
]

MONTH_NAMES = {
    'january': 1, 'jan': 1,
    'february': 2, 'feb': 2,
    'march': 3, 'mar': 3,
    'april': 4, 'apr': 4,
    'may': 5,
    'june': 6, 'jun': 6,
    'july': 7, 'jul': 7,
    'august': 8, 'aug': 8,
    'september': 9, 'sep': 9, 'sept': 9,
    'october': 10, 'oct': 10,
    'november': 11, 'nov': 11,
    'december': 12, 'dec': 12
}

class FinancialQueryEngine:
    """
    Intelligent Financial Question Router & SQL Execution Engine.
    - Classifies questions into exact query types:
      1. Extrema & Top Transactions (highest/lowest amount, top 5, etc.)
      2. Total Spending (overall or period)
      3. Category-based questions (specific category, highest spending category)
      4. Comparison questions (MoM, YoY, category changes)
      5. Analytical questions (savings rate, cutbacks, averages)
      6. Conversational follow-ups (inheriting dates, categories, limits)
    - Directly executes parameterized SQL on PostgreSQL.
    - Enforces strict user_id data isolation and distinguishes Expense vs Income.
    """

    @classmethod
    def get_user_date_anchor(cls, user_id: int) -> date:
        """
        Retrieves the latest transaction date for the user to anchor relative dates,
        falling back to today.
        """
        sql = text("SELECT MAX(date) FROM transactions WHERE user_id = :uid")
        result = db.session.execute(sql, {'uid': user_id}).scalar()
        return result or date.today()

    @classmethod
    def resolve_conversation_context(cls, query: str, conversation_history: Optional[List[Dict[str, str]]],
                                     anchor_date: date) -> Tuple[str, Optional[str], Optional[Tuple[Optional[date], Optional[date], str]]]:
        """
        Inspects multi-turn history to resolve follow-ups (e.g. 'Which category was highest?',
        'Show the top five transactions', 'What about the previous month?', 'What about this month?').
        """
        q = query.lower().strip()
        prior_category = None
        prior_date_range = None

        if conversation_history:
            for item in reversed(conversation_history):
                text_content = item.get('text', '').lower()
                sender = item.get('sender', '')

                # Check for prior category ONLY from user query where user specified a category
                if not prior_category and sender == 'user':
                    if not any(w in text_content for w in ['which category', 'what category', 'category with', 'category was highest']):
                        for cat in CATEGORIES_LIST:
                            if re.search(r'\b' + cat + r'\b', text_content):
                                prior_category = cat
                                break

                # Check for prior date range from either user or bot text
                if not prior_date_range:
                    s_d, e_d, lbl = cls._extract_date_range(text_content, anchor_date)
                    if s_d and e_d:
                        prior_date_range = (s_d, e_d, lbl)

                if prior_category and prior_date_range:
                    break

        # Handle specific follow-up query transformations
        if any(w in q for w in ['previous month', 'last month']) and 'what about' in q:
            if prior_date_range and prior_date_range[0]:
                prev_start = prior_date_range[0] - relativedelta(months=1)
                prev_end = (prev_start + relativedelta(months=1)) - relativedelta(days=1)
                prior_date_range = (prev_start, prev_end, f"in {prev_start.strftime('%B %Y')}")

        if any(w in q for w in ['this month', 'current month']) and 'what about' in q:
            curr_start = date(anchor_date.year, anchor_date.month, 1)
            curr_end = (curr_start + relativedelta(months=1)) - relativedelta(days=1)
            prior_date_range = (curr_start, curr_end, f"this month ({curr_start.strftime('%B %Y')})")

        return q, prior_category, prior_date_range

    @classmethod
    def execute_hybrid_financial_analysis(cls, user_id: int, query: str,
                                         conversation_history: Optional[List[Dict[str, str]]] = None) -> Dict[str, Any]:
        """
        Intelligent Question Router:
        1. Resolves conversational context.
        2. Classifies question into specific financial query types.
        3. Executes direct parameterized SQL on PostgreSQL.
        4. Returns verified facts and grounded explanation.
        """
        anchor_date = cls.get_user_date_anchor(user_id)
        q, prior_cat, prior_dates = cls.resolve_conversation_context(query, conversation_history, anchor_date)

        # Check explicit or inherited category
        matched_cat = None
        for cat in CATEGORIES_LIST:
            if re.search(r'\b' + cat + r'\b', q):
                matched_cat = cat
                break
        if not matched_cat and prior_cat and any(w in q for w in ['what about', 'how about', 'show only', 'and for', 'previous month', 'this month']):
            matched_cat = prior_cat

        # Check explicit or inherited date range
        start_date, end_date, period_label = cls._extract_date_range(q, anchor_date)
        if any(w in q for w in ['what about', 'how about']) and any(w in q for w in ['previous month', 'last month']) and prior_dates:
            start_date, end_date, period_label = prior_dates
        elif not start_date and prior_dates:
            should_inherit = (
                matched_cat is not None or
                any(w in q for w in ['which category', 'what category', 'top five', 'top 5', 'highest', 'lowest', 'show', 'transactions', 'that month', 'then', 'what about', 'how about', 'and for', 'breakdown', 'expenses'])
            )
            if should_inherit:
                start_date, end_date, period_label = prior_dates

        # ==================== CLASSIFIER 1: EXTREMA & TOP TRANSACTIONS ====================
        # Questions like:
        # "What is the most expensive thing I bought?"
        # "Which purchase cost me the most?"
        # "What is the highest amount I have spent?"
        # "Where did I spend the highest amount?"
        # "What is my biggest expense?"
        # "What is my largest expense transaction?"
        # "Show my lowest expense"
        # "Show my top five expenses"
        is_highest = (
            any(w in q for w in [
                'highest', 'largest', 'biggest', 'maximum', 'max', 'most expensive',
                'cost me the most', 'cost the most', 'costliest', 'priciest', 'most costly'
            ]) or
            bool(re.search(r'\b(most\s+expensive|spent\s+the\s+most|cost\s+(?:me\s+)?the\s+most|biggest\s+(?:expense|purchase|spend)|largest\s+(?:expense|purchase|spend))\b', q))
        )
        is_lowest = (
            any(w in q for w in [
                'lowest', 'smallest', 'minimum', 'min', 'cheapest', 'least expensive',
                'least spent', 'least costly'
            ]) or
            bool(re.search(r'\b(least\s+expensive|cheapest|spent\s+the\s+least|smallest\s+(?:expense|purchase))\b', q))
        )
        has_amount_or_spend = any(w in q for w in [
            'amount', 'spend', 'spent', 'spending', 'expense', 'expenses', 'transaction', 'transactions',
            'purchase', 'purchases', 'bought', 'buy', 'buying', 'cost', 'costs', 'pay', 'paid',
            'thing', 'things', 'item', 'items', 'order', 'orders', 'where', 'single'
        ])
        is_top_n = bool(re.search(r'\b(top\s*(?:5|five|10|ten|3|three|\d+)|show\s*(?:my\s*)?top|show\s+the\s+top)\b', q))

        # Check if question is asking for category ranking vs individual transaction
        is_category_ranking_query = any(w in q for w in [
            'which category', 'what category', 'category with', 'category has', 'biggest spending category'
        ])

        if (is_highest or is_lowest or is_top_n) and (has_amount_or_spend or is_top_n or 'show' in q) and not is_category_ranking_query:
            limit = 5 if is_top_n else 1
            if '10' in q or 'ten' in q:
                limit = 10
            elif '3' in q or 'three' in q:
                limit = 3
            elif '5' in q or 'five' in q:
                limit = 5
            elif is_highest or is_lowest:
                limit = 1

            desc = not is_lowest
            tx_type = 'Income' if ('income' in q or 'earned' in q) else 'Expense'
            is_purchase_query = any(w in q for w in ['thing', 'item', 'bought', 'purchase'])
            return cls._query_top_transactions_sql(
                user_id=user_id,
                tx_type=tx_type,
                limit=limit,
                desc=desc,
                category=matched_cat,
                start_date=start_date,
                end_date=end_date,
                period_label=period_label,
                is_item_query=is_purchase_query
            )

        # ==================== CLASSIFIER 1.5: TOTAL INCOME ====================
        # Questions like:
        # "What is my total income?"
        # "How much did I earn in total?"
        # "Total earnings"
        is_income_query = (
            any(w in q for w in [
                'total income', 'my income', 'all income', 'total earnings', 'how much have i earned',
                'how much did i earn', 'my earnings', 'income total', 'overall income', 'overall earnings'
            ]) or
            (q.strip('?').strip() in ['income', 'total income', 'what is my income', 'show my income'])
        )
        if is_income_query:
            return cls._query_total_income_sql(
                user_id=user_id,
                start_date=start_date,
                end_date=end_date,
                period_label=period_label
            )

        # ==================== CLASSIFIER 2: CATEGORY RANKING ====================
        # Questions like:
        # "Which category has the highest expenditure?"
        # "Which category do I spend the most on?"
        # "What did I spend the most on last month?"
        # "Which category was highest?"
        # "Where did most of my money go?"
        is_category_ranking = (
            any(w in q for w in [
                'which category', 'what category', 'spend the most on', 'spending the most on',
                'top category', 'top categories', 'highest category', 'highest expenditure category',
                'spent the most on', 'spend most on', 'spent most on', 'most of my money go',
                'consumes most of my money', 'consume most of my money', 'biggest spending category'
            ]) or
            ('category' in q and any(w in q for w in ['highest', 'most', 'top', 'lowest', 'least'])) or
            (q.startswith('which was highest') or q == 'which category was highest?' or q == 'which category was highest')
        )
        if is_category_ranking:
            return cls._query_highest_spending_category_sql(
                user_id=user_id,
                start_date=start_date,
                end_date=end_date,
                period_label=period_label
            )

        # ==================== CLASSIFIER 3: SPECIFIC CATEGORY SPENDING ====================
        # Questions like:
        # "What did I spend on groceries?"
        # "How much did I spend on food?"
        # "Show only food expenses"
        if matched_cat and any(w in q for w in ['spend', 'spent', 'cost', 'pay', 'paid', 'expense', 'much', 'total', 'show only', 'how much', 'for', 'what about', 'how about', 'on']):
            return cls._query_category_spending_sql(
                user_id=user_id,
                category=matched_cat,
                start_date=start_date,
                end_date=end_date,
                period_label=period_label
            )

        # ==================== CLASSIFIER 4: COMPARISONS (MoM, YoY, Trends) ====================
        # Questions like:
        # "Compare my spending over the last three months"
        # "Compare this month with last month"
        # "Which category increased the most?"
        # "Why did my expenses increase?"
        is_comparison = any(w in q for w in ['compare', 'difference', 'versus', 'vs', 'increased the most', 'why did my expenses increase', 'how has my spending changed', 'change in spending', 'why did my spending increase', 'expenses increase'])
        if is_comparison:
            return cls._query_spending_comparison_sql(user_id=user_id, query=q, anchor_date=anchor_date)

        # ==================== CLASSIFIER 5: TOTAL SPENDING & PERIOD SPENDING ====================
        # Questions like:
        # "What is my total spending?"
        # "What is my total expenditure?"
        # "How much did I spend last month?"
        # "What about this month?"
        is_total_or_period_spending = (
            any(w in q for w in ['total spending', 'total spend', 'total expense', 'total expenses', 'total expenditure', 'how much did i spend', 'how much have i spent', 'how much i spent', 'all expenses', 'overall spend', 'overall spending']) or
            (start_date is not None and any(w in q for w in ['spend', 'spent', 'expense', 'expenses', 'how much', 'what about']))
        )
        if is_total_or_period_spending:
            return cls._query_total_or_period_spending_sql(
                user_id=user_id,
                start_date=start_date,
                end_date=end_date,
                period_label=period_label
            )

        # ==================== CLASSIFIER 6: SAVINGS & FINANCIAL STATUS ====================
        # Questions like:
        # "What is my current savings rate?"
        # "What are my net savings?"
        if any(w in q for w in ['savings rate', 'net savings', 'how much did i save', 'how much have i saved', 'savings percentage', 'savings deficit', 'savings']):
            return cls._query_savings_summary_sql(user_id=user_id)

        # ==================== CLASSIFIER 7: AVERAGE SPENDING ====================
        if any(w in q for w in ['average monthly', 'avg monthly', 'average expense', 'average spending', 'monthly average', 'avg expense']):
            return cls._query_average_spending_sql(user_id=user_id)

        # ==================== CLASSIFIER 8: CUTBACKS & REDUCTION INSIGHTS ====================
        if any(w in q for w in ['reduce', 'cut back', 'save money', 'save more', 'unnecessary', 'unusually high', 'anomaly', 'anomalies', 'suggestions', 'where can i save', 'potentially save']):
            return cls._query_spending_reduction_insights_sql(user_id=user_id)

        # ==================== AI-ASSISTED INTENT DISAMBIGUATION (FALLBACK) ====================
        # If question is ambiguous or contains spelling errors/informal phrasing,
        # consult Gemini/OpenAI for structured classification:
        ai_intent = cls._classify_query_with_ai(q, conversation_history, anchor_date)
        if ai_intent and ai_intent.get('intent') != 'general':
            target_intent = ai_intent.get('intent')
            if target_intent == 'top_transactions':
                return cls._query_top_transactions_sql(
                    user_id=user_id,
                    tx_type=ai_intent.get('tx_type', 'Expense'),
                    limit=ai_intent.get('limit', 1),
                    desc=ai_intent.get('desc', True),
                    category=ai_intent.get('category'),
                    start_date=start_date,
                    end_date=end_date,
                    period_label=period_label
                )
            elif target_intent == 'highest_category':
                return cls._query_highest_spending_category_sql(
                    user_id=user_id,
                    start_date=start_date,
                    end_date=end_date,
                    period_label=period_label
                )
            elif target_intent == 'category_spending' and ai_intent.get('category'):
                return cls._query_category_spending_sql(
                    user_id=user_id,
                    category=ai_intent['category'],
                    start_date=start_date,
                    end_date=end_date,
                    period_label=period_label
                )
            elif target_intent == 'total_income':
                return cls._query_total_income_sql(
                    user_id=user_id,
                    start_date=start_date,
                    end_date=end_date,
                    period_label=period_label
                )
            elif target_intent == 'total_spending':
                return cls._query_total_or_period_spending_sql(
                    user_id=user_id,
                    start_date=start_date,
                    end_date=end_date,
                    period_label=period_label
                )
            elif target_intent == 'savings':
                return cls._query_savings_summary_sql(user_id=user_id)
            elif target_intent == 'comparison':
                return cls._query_spending_comparison_sql(user_id=user_id, query=q, anchor_date=anchor_date)
            elif target_intent == 'reduction':
                return cls._query_spending_reduction_insights_sql(user_id=user_id)

        # ==================== CLASSIFIER 9: DEFAULT GENERAL SUMMARY ====================
        return cls._query_general_user_facts_sql(user_id=user_id)

    # ==================== DIRECT SQL EXECUTIONS ====================

    @classmethod
    def _query_top_transactions_sql(cls, user_id: int, tx_type: str = 'Expense',
                                    limit: int = 1, desc: bool = True,
                                    category: Optional[str] = None,
                                    start_date: Optional[date] = None,
                                    end_date: Optional[date] = None,
                                    period_label: str = "across all time",
                                    is_item_query: bool = False) -> Dict[str, Any]:
        """
        Executes exact SQL for highest/lowest transaction or top N transactions.
        Matches: SELECT * FROM transactions WHERE user_id = :uid AND transaction_type = :ttype ORDER BY amount DESC, date DESC, id DESC LIMIT :limit
        """
        order = "DESC" if desc else "ASC"
        where_clause = "user_id = :uid AND transaction_type = :ttype"
        params: Dict[str, Any] = {'uid': user_id, 'ttype': tx_type, 'limit': limit}

        if category:
            where_clause += " AND LOWER(category) = :cat"
            params['cat'] = category.lower()

        if start_date and end_date:
            where_clause += " AND date >= :start_date AND date <= :end_date"
            params['start_date'] = start_date
            params['end_date'] = end_date

        sql = text(f"""
            SELECT id, date, category, amount, payment_mode, location, notes
            FROM transactions
            WHERE {where_clause}
            ORDER BY amount {order}, date DESC, id DESC
            LIMIT :limit
        """)
        rows = db.session.execute(sql, params).fetchall()

        if not rows:
            return {
                'intent': 'top_transactions',
                'facts_text': f"No {tx_type.lower()} transactions recorded for this user {period_label}.",
                'data': [],
                'direct_answer': f"No {tx_type.lower()} transactions were found in your database records {period_label}.",
                'period_label': period_label,
                'suggested_followups': cls._generate_suggested_followups('top_transactions', category, period_label)
            }

        tx_list = []
        for r in rows:
            tx_list.append({
                'id': r[0],
                'date': r[1].strftime('%B %d, %Y') if r[1] else 'Unknown Date',
                'raw_date': r[1].strftime('%Y-%m-%d') if r[1] else '',
                'category': r[2],
                'amount': float(r[3]),
                'payment_mode': r[4],
                'location': r[5] or 'N/A',
                'notes': r[6] or ''
            })

        top = tx_list[0]
        direction_word = "highest" if desc else "lowest"

        if limit == 1:
            loc_str = f" at {top['location']}" if top['location'] and top['location'] != 'N/A' else ""
            notes_str = f" ({top['notes']})" if top['notes'] else ""
            item_clarification = (
                "\n\n*Note: Financial records in your database are logged at the purchase transaction level. Individual itemized store lines are aggregated into their parent transaction.*"
                if is_item_query else ""
            )
            facts_text = f"The {direction_word} amount you have spent is ₹{top['amount']:,.2f} on {top['category']} on {top['date']}{loc_str}{notes_str} (ID #{top['id']})."
            direct_answer = (
                f"The **{direction_word} amount you have spent** is **₹{top['amount']:,.2f}** "
                f"for **{top['category']}** on **{top['date']}**{loc_str}{notes_str}.{item_clarification}"
            )
        else:
            facts_text = f"Top {len(tx_list)} {direction_word} {tx_type.lower()} transactions {period_label}: " + "; ".join(
                [f"₹{t['amount']:,.2f} on {t['category']} ({t['date']})" for t in tx_list]
            )
            item_rows = "\n".join([
                f"{i+1}. **₹{t['amount']:,.2f}** — {t['category']} on {t['date']} ({t['payment_mode']}" +
                (f", {t['location']}" if t['location'] != 'N/A' else "") +
                (f": {t['notes']}" if t['notes'] else "") + ")"
                for i, t in enumerate(tx_list)
            ])
            direct_answer = (
                f"Here are your **top {len(tx_list)} {tx_type.lower()}s** {period_label}:\n\n"
                f"{item_rows}"
            )

        return {
            'intent': 'top_transactions',
            'facts_text': facts_text,
            'data': tx_list,
            'direct_answer': direct_answer,
            'period_label': period_label,
            'suggested_followups': cls._generate_suggested_followups('top_transactions', category, period_label)
        }

    @classmethod
    def _query_highest_spending_category_sql(cls, user_id: int, start_date: Optional[date] = None,
                                            end_date: Optional[date] = None,
                                            period_label: str = "across all time") -> Dict[str, Any]:
        """
        Executes exact SQL for category expenditure ranking:
        SELECT category, SUM(amount) FROM transactions WHERE user_id = ? AND transaction_type = 'Expense' GROUP BY category ORDER BY SUM(amount) DESC
        """
        where_clause = "user_id = :uid AND transaction_type = 'Expense'"
        params: Dict[str, Any] = {'uid': user_id}
        if start_date and end_date:
            where_clause += " AND date >= :start_date AND date <= :end_date"
            params['start_date'] = start_date
            params['end_date'] = end_date

        sql = text(f"""
            SELECT category, SUM(amount) as total, COUNT(*) as cnt
            FROM transactions
            WHERE {where_clause}
            GROUP BY category
            ORDER BY total DESC
        """)
        rows = db.session.execute(sql, params).fetchall()

        if not rows:
            recent_sql = text("""
                SELECT TO_CHAR(date, 'YYYY-MM') as ym, category, SUM(amount) as total
                FROM transactions
                WHERE user_id = :uid AND transaction_type = 'Expense'
                GROUP BY ym, category
                ORDER BY ym DESC, total DESC
                LIMIT 1
            """)
            rec = db.session.execute(recent_sql, {'uid': user_id}).fetchone()
            recent_note = ""
            if rec:
                recent_note = f" (In your most recent active historical month, **{rec[0]}**, your highest spending was on **{rec[1]}** totaling **₹{float(rec[2]):,.2f}**)."

            return {
                'intent': 'highest_category',
                'facts_text': f"No expense transactions found for period: {period_label}.{recent_note}",
                'data': [],
                'direct_answer': f"No expense transactions were found for **{period_label}**.{recent_note}",
                'period_label': period_label,
                'suggested_followups': cls._generate_suggested_followups('highest_category', None, period_label)
            }

        total_all_exp = sum(float(r[1]) for r in rows)
        top = rows[0]
        top_cat = top[0]
        top_total = float(top[1])
        top_pct = round((top_total / max(total_all_exp, 1)) * 100, 1)

        breakdown_text = ", ".join([f"{r[0]}: ₹{float(r[1]):,.2f} ({round(float(r[1])/max(total_all_exp,1)*100,1)}%)" for r in rows[:5]])
        facts_text = f"Top spending category for {period_label}: {top_cat} with ₹{top_total:,.2f} ({top_pct}% of ₹{total_all_exp:,.2f} total expenses across {top[2]} transactions). Breakdown: {breakdown_text}."

        item_lines = "\n".join([f"- **{r[0]}**: ₹{float(r[1]):,.2f} ({round(float(r[1])/max(total_all_exp,1)*100,1)}%) across {r[2]} transaction(s)" for r in rows[:5]])
        direct_answer = (
            f"The category with the **highest expenditure** {period_label} is **{top_cat}**, totaling **₹{top_total:,.2f}** "
            f"across {top[2]} transactions, which represents **{top_pct}%** of your total expenses.\n\n"
            f"#### Top Categories Breakdown:\n{item_lines}"
        )

        return {
            'intent': 'highest_category',
            'facts_text': facts_text,
            'data': [{'category': r[0], 'total': float(r[1]), 'count': r[2]} for r in rows],
            'direct_answer': direct_answer,
            'period_label': period_label,
            'suggested_followups': cls._generate_suggested_followups('highest_category', None, period_label)
        }

    @classmethod
    def _query_category_spending_sql(cls, user_id: int, category: str,
                                    start_date: Optional[date] = None,
                                    end_date: Optional[date] = None,
                                    period_label: str = "across all time") -> Dict[str, Any]:
        cat_title = category.capitalize()
        where_clause = "user_id = :uid AND transaction_type = 'Expense' AND LOWER(category) = :cat"
        params: Dict[str, Any] = {'uid': user_id, 'cat': category.lower()}

        if start_date and end_date:
            where_clause += " AND date >= :start_date AND date <= :end_date"
            params['start_date'] = start_date
            params['end_date'] = end_date

        sql = text(f"""
            SELECT SUM(amount), COUNT(*), AVG(amount), MIN(amount), MAX(amount)
            FROM transactions
            WHERE {where_clause}
        """)
        row = db.session.execute(sql, params).fetchone()

        total = float(row[0]) if row[0] is not None else 0.0
        count = int(row[1]) if row[1] is not None else 0
        avg = float(row[2]) if row[2] is not None else 0.0
        max_amt = float(row[4]) if row[4] is not None else 0.0

        # Sample transactions for this category
        sample_sql = text(f"""
            SELECT id, date, amount, payment_mode, location, notes
            FROM transactions
            WHERE {where_clause}
            ORDER BY date DESC
            LIMIT 5
        """)
        sample_rows = db.session.execute(sample_sql, params).fetchall()
        samples = [{'date': str(r[1]), 'amount': float(r[2]), 'location': r[4] or 'N/A', 'notes': r[5] or ''} for r in sample_rows]

        facts_text = f"Total spent on {cat_title} for {period_label}: ₹{total:,.2f} across {count} transaction(s). Average per transaction: ₹{avg:,.2f}, Max single: ₹{max_amt:,.2f}."

        if count == 0:
            note_clause = "user_id = :uid AND transaction_type = 'Expense' AND LOWER(notes) LIKE :term"
            if start_date and end_date:
                note_clause += " AND date >= :start_date AND date <= :end_date"
            note_sql = text(f"""
                SELECT SUM(amount), COUNT(*)
                FROM transactions
                WHERE {note_clause}
            """)
            term = 'grocer' if 'grocer' in category.lower() else category.lower()
            note_row = db.session.execute(note_sql, {**params, 'term': f"%{term}%"}).fetchone()
            note_total = float(note_row[0]) if note_row and note_row[0] is not None else 0.0
            note_cnt = int(note_row[1]) if note_row and note_row[1] is not None else 0

            if note_cnt > 0:
                direct_answer = (
                    f"You have no dedicated database category labeled **'{cat_title}'** (which is typically tracked under **Food**). "
                    f"However, searching your transaction records {period_label} for '{category}' in notes found **{note_cnt}** transaction(s) totaling **₹{note_total:,.2f}**."
                )
                facts_text = f"No dedicated '{cat_title}' category found in database (typically categorized under Food). Found {note_cnt} transactions mentioning '{category}' in notes totaling ₹{note_total:,.2f}."
                data = {'category': cat_title, 'total': note_total, 'count': note_cnt, 'average': round(note_total/max(note_cnt, 1), 2), 'samples': []}
            else:
                direct_answer = f"You did not have any recorded expenses for **{cat_title}** {period_label}."
                data = {'category': cat_title, 'total': 0.0, 'count': 0, 'average': 0.0, 'samples': []}
        else:
            sample_lines = "\n".join([f"- {s['date']}: ₹{s['amount']:,.2f} at {s['location']}" + (f" ({s['notes']})" if s['notes'] else "") for s in samples])
            direct_answer = (
                f"You have spent a total of **₹{total:,.2f}** on **{cat_title}** {period_label} across {count} transaction(s) "
                f"(average of ₹{avg:,.2f} per transaction).\n\n"
                f"#### Recent {cat_title} Transactions:\n{sample_lines}"
            )
            data = {'category': cat_title, 'total': total, 'count': count, 'average': avg, 'samples': samples}

        return {
            'intent': 'category_spending',
            'facts_text': facts_text,
            'data': data,
            'direct_answer': direct_answer,
            'period_label': period_label,
            'suggested_followups': cls._generate_suggested_followups('category_spending', category, period_label)
        }

    @classmethod
    def _query_total_or_period_spending_sql(cls, user_id: int, start_date: Optional[date] = None,
                                           end_date: Optional[date] = None,
                                           period_label: str = "across all time") -> Dict[str, Any]:
        """
        Executes SUM(amount) on transactions table for user_id and optional date filter.
        """
        where_clause = "user_id = :uid AND transaction_type = 'Expense'"
        params: Dict[str, Any] = {'uid': user_id}
        if start_date and end_date:
            where_clause += " AND date >= :start_date AND date <= :end_date"
            params['start_date'] = start_date
            params['end_date'] = end_date

        sql = text(f"""
            SELECT SUM(amount), COUNT(*), AVG(amount)
            FROM transactions
            WHERE {where_clause}
        """)
        row = db.session.execute(sql, params).fetchone()

        total = float(row[0]) if row[0] is not None else 0.0
        count = int(row[1]) if row[1] is not None else 0
        avg = float(row[2]) if row[2] is not None else 0.0

        # Income for same period
        inc_clause = "user_id = :uid AND transaction_type = 'Income'"
        if start_date and end_date:
            inc_clause += " AND date >= :start_date AND date <= :end_date"
        inc_sql = text(f"SELECT SUM(amount) FROM transactions WHERE {inc_clause}")
        inc_val = db.session.execute(inc_sql, params).scalar()
        income = float(inc_val) if inc_val is not None else 0.0
        net_savings = income - total

        facts_text = f"Total spending for {period_label}: ₹{total:,.2f} across {count} expense transactions (Total Income: ₹{income:,.2f}, Net Savings: ₹{net_savings:,.2f})."

        direct_answer = (
            f"Your **total spending** {period_label} is **₹{total:,.2f}** across {count} transaction(s).\n\n"
            f"- **Total Expenses:** ₹{total:,.2f}\n"
            f"- **Total Income:** ₹{income:,.2f}\n"
            f"- **Net Savings:** ₹{net_savings:,.2f}\n"
            f"- **Average per Transaction:** ₹{avg:,.2f}"
        )

        return {
            'intent': 'period_spending',
            'facts_text': facts_text,
            'data': {'total_expense': total, 'total_income': income, 'net_savings': net_savings, 'count': count},
            'direct_answer': direct_answer,
            'period_label': period_label,
            'suggested_followups': cls._generate_suggested_followups('total_spending', None, period_label)
        }

    @classmethod
    def _query_total_income_sql(cls, user_id: int, start_date: Optional[date] = None,
                                end_date: Optional[date] = None,
                                period_label: str = "across all time") -> Dict[str, Any]:
        """
        Calculates total income recorded for the user in the given date range.
        SELECT COALESCE(SUM(amount), 0), COUNT(*) FROM transactions WHERE user_id = :uid AND transaction_type = 'Income'
        """
        where_clause = "user_id = :uid AND transaction_type = 'Income'"
        params: Dict[str, Any] = {'uid': user_id}
        if start_date and end_date:
            where_clause += " AND date >= :start_date AND date <= :end_date"
            params['start_date'] = start_date
            params['end_date'] = end_date

        sql = text(f"""
            SELECT COALESCE(SUM(amount), 0), COUNT(*)
            FROM transactions
            WHERE {where_clause}
        """)
        row = db.session.execute(sql, params).fetchone()
        income = float(row[0]) if row and row[0] is not None else 0.0
        count = int(row[1]) if row and row[1] is not None else 0

        # Also get expenses to compute savings for context
        exp_where = "user_id = :uid AND transaction_type = 'Expense'"
        if start_date and end_date:
            exp_where += " AND date >= :start_date AND date <= :end_date"
        exp_sql = text(f"SELECT COALESCE(SUM(amount), 0) FROM transactions WHERE {exp_where}")
        exp_val = db.session.execute(exp_sql, params).scalar()
        expenses = float(exp_val) if exp_val is not None else 0.0
        net_savings = income - expenses

        facts_text = f"Total income recorded for {period_label}: ₹{income:,.2f} across {count} income transaction(s) (Total Expenses: ₹{expenses:,.2f}, Net Savings: ₹{net_savings:,.2f})."
        direct_answer = (
            f"Your **total income** {period_label} is **₹{income:,.2f}** across {count} transaction(s).\n\n"
            f"- **Recorded Income:** ₹{income:,.2f}\n"
            f"- **Recorded Expenses:** ₹{expenses:,.2f}\n"
            f"- **Net Savings:** ₹{net_savings:,.2f}"
        )
        return {
            'intent': 'total_income',
            'facts_text': facts_text,
            'data': {'income': income, 'expenses': expenses, 'net_savings': net_savings, 'count': count},
            'direct_answer': direct_answer,
            'period_label': period_label,
            'suggested_followups': cls._generate_suggested_followups('total_income', None, period_label)
        }

    @classmethod
    def _query_spending_comparison_sql(cls, user_id: int, query: str, anchor_date: date) -> Dict[str, Any]:
        """
        Calculates Month-over-Month comparison or multi-month trend with verified figures.
        """
        sql = text("""
            SELECT TO_CHAR(date, 'YYYY-MM') as ym,
                   SUM(CASE WHEN transaction_type = 'Expense' THEN amount ELSE 0 END) as expense,
                   SUM(CASE WHEN transaction_type = 'Income' THEN amount ELSE 0 END) as income
            FROM transactions
            WHERE user_id = :uid
            GROUP BY ym
            ORDER BY ym DESC
            LIMIT 6
        """)
        rows = db.session.execute(sql, {'uid': user_id}).fetchall()
        rows = list(reversed(rows))

        if len(rows) < 2:
            return {
                'intent': 'comparison',
                'facts_text': "Insufficient historical months to perform expenditure comparison.",
                'data': [],
                'direct_answer': "You need transactions across at least two months to perform a spending comparison.",
                'period_label': "historical months",
                'suggested_followups': cls._generate_suggested_followups('comparison', None, "historical months")
            }

        q_lower = query.lower()
        is_three_months = any(w in q_lower for w in ['3 months', 'three months', 'last 3', 'past 3', 'last three'])

        if is_three_months and len(rows) >= 3:
            three_m = rows[-3:]
            lines_m = []
            m_data = []
            for r in three_m:
                ym_str, exp_val, inc_val = r[0], float(r[1]), float(r[2])
                lines_m.append(f"- **{ym_str}:** Expenses: ₹{exp_val:,.2f} | Income: ₹{inc_val:,.2f} | Net Savings: ₹{(inc_val - exp_val):,.2f}")
                m_data.append({'month': ym_str, 'expense': exp_val, 'income': inc_val})

            earliest_exp = float(three_m[0][1])
            latest_exp = float(three_m[-1][1])
            diff_3m = latest_exp - earliest_exp
            trend_word = "increased" if diff_3m > 0 else "decreased"

            facts_text = f"Spending comparison across last 3 months: " + ", ".join([f"{r[0]}: ₹{float(r[1]):,.2f}" for r in three_m]) + f". Overall change: ₹{diff_3m:,.2f} ({trend_word})."
            direct_answer = (
                f"### Spending Comparison Over the Last Three Months:\n\n"
                + "\n".join(lines_m) + "\n\n"
                f"**Trend Analysis:** Your monthly spending has **{trend_word}** by **₹{abs(diff_3m):,.2f}** from {three_m[0][0]} to {three_m[-1][0]}."
            )
            return {
                'intent': 'comparison',
                'facts_text': facts_text,
                'data': m_data,
                'direct_answer': direct_answer,
                'period_label': "over the last three months",
                'suggested_followups': cls._generate_suggested_followups('comparison', None, "over the last three months")
            }

        m_prev = rows[-2]
        m_curr = rows[-1]
        prev_label, prev_exp, prev_inc = m_prev[0], float(m_prev[1]), float(m_prev[2])
        curr_label, curr_exp, curr_inc = m_curr[0], float(m_curr[1]), float(m_curr[2])

        diff_exp = curr_exp - prev_exp
        pct_change = round((diff_exp / max(prev_exp, 1)) * 100, 1)

        cat_sql = text("""
            SELECT category,
                   SUM(CASE WHEN TO_CHAR(date, 'YYYY-MM') = :prev THEN amount ELSE 0 END) as prev_amt,
                   SUM(CASE WHEN TO_CHAR(date, 'YYYY-MM') = :curr THEN amount ELSE 0 END) as curr_amt
            FROM transactions
            WHERE user_id = :uid AND transaction_type = 'Expense'
              AND TO_CHAR(date, 'YYYY-MM') IN (:prev, :curr)
            GROUP BY category
            ORDER BY (SUM(CASE WHEN TO_CHAR(date, 'YYYY-MM') = :curr THEN amount ELSE 0 END) -
                      SUM(CASE WHEN TO_CHAR(date, 'YYYY-MM') = :prev THEN amount ELSE 0 END)) DESC
        """)
        cat_rows = db.session.execute(cat_sql, {'uid': user_id, 'prev': prev_label, 'curr': curr_label}).fetchall()

        cat_breakdown = []
        for r in cat_rows:
            p_val, c_val = float(r[1]), float(r[2])
            delta = c_val - p_val
            cat_breakdown.append({'category': r[0], 'previous': p_val, 'current': c_val, 'change': delta})

        top_inc = cat_breakdown[0] if cat_breakdown else None
        direction = "increased" if diff_exp > 0 else "decreased"

        facts_text = f"Spending comparison between {curr_label} (₹{curr_exp:,.2f}) and {prev_label} (₹{prev_exp:,.2f}): difference of ₹{diff_exp:,.2f} ({pct_change}%). Category with highest increase: {top_inc['category'] if top_inc else 'None'}."

        direct_answer = (
            f"### Spending Comparison ({curr_label} vs {prev_label})\n\n"
            f"- **{curr_label} Expenditure:** ₹{curr_exp:,.2f}\n"
            f"- **{prev_label} Expenditure:** ₹{prev_exp:,.2f}\n"
            f"- **Net Change:** ₹{abs(diff_exp):,.2f} ({pct_change}%) {direction}\n\n"
        )
        if top_inc and top_inc['change'] > 0:
            direct_answer += f"The primary spending driver was **{top_inc['category']}**, which increased by **₹{top_inc['change']:,.2f}** (from ₹{top_inc['previous']:,.2f} to ₹{top_inc['current']:,.2f}).\n\n"

        direct_answer += "#### Category Comparison:\n"
        for c in cat_breakdown[:4]:
            sign = "+" if c['change'] >= 0 else "-"
            direct_answer += f"- **{c['category']}**: ₹{c['current']:,.2f} ({sign}₹{abs(c['change']):,.2f} vs prior month)\n"

        return {
            'intent': 'comparison',
            'facts_text': facts_text,
            'data': {'prev_month': prev_label, 'curr_month': curr_label, 'diff': diff_exp, 'pct': pct_change, 'breakdown': cat_breakdown},
            'direct_answer': direct_answer,
            'period_label': f"{curr_label} vs {prev_label}",
            'suggested_followups': cls._generate_suggested_followups('comparison', None, f"{curr_label} vs {prev_label}")
        }

    @classmethod
    def _query_savings_summary_sql(cls, user_id: int) -> Dict[str, Any]:
        sql = text("""
            SELECT 
                SUM(CASE WHEN transaction_type = 'Income' THEN amount ELSE 0 END) as inc,
                SUM(CASE WHEN transaction_type = 'Expense' THEN amount ELSE 0 END) as exp
            FROM transactions
            WHERE user_id = :uid
        """)
        row = db.session.execute(sql, {'uid': user_id}).fetchone()
        inc = float(row[0]) if row[0] is not None else 0.0
        exp = float(row[1]) if row[1] is not None else 0.0
        savings = inc - exp
        rate = round((savings / max(inc, 1)) * 100, 2) if inc > 0 else 0.0

        facts_text = f"Savings summary: Total Income: ₹{inc:,.2f}, Total Expenses: ₹{exp:,.2f}, Net Savings: ₹{savings:,.2f}, Savings Rate: {rate}%."
        direct_answer = (
            f"Your current financial savings status:\n\n"
            f"- **Total Income:** ₹{inc:,.2f}\n"
            f"- **Total Expenses:** ₹{exp:,.2f}\n"
            f"- **Net Savings:** ₹{savings:,.2f}\n"
            f"- **Savings Rate:** **{rate}%**\n\n"
            + ("You are in a healthy financial position exceeding the 20% savings threshold." if rate >= 20
               else "Your savings rate is below the recommended 20% mark. Consider trimming non-essential categories.")
        )
        return {
            'intent': 'savings',
            'facts_text': facts_text,
            'data': {'income': inc, 'expense': exp, 'savings': savings, 'rate': rate},
            'direct_answer': direct_answer,
            'period_label': "across all time",
            'suggested_followups': cls._generate_suggested_followups('savings', None, "across all time")
        }

    @classmethod
    def _query_average_spending_sql(cls, user_id: int) -> Dict[str, Any]:
        sql = text("""
            SELECT TO_CHAR(date, 'YYYY-MM') as ym, SUM(amount)
            FROM transactions
            WHERE user_id = :uid AND transaction_type = 'Expense'
            GROUP BY ym
        """)
        rows = db.session.execute(sql, {'uid': user_id}).fetchall()
        if not rows:
            return {
                'intent': 'average_spending',
                'facts_text': 'No transactions logged.',
                'data': {},
                'direct_answer': 'No expense transactions recorded.',
                'period_label': "across all active months",
                'suggested_followups': cls._generate_suggested_followups('general', None, "across all active months")
            }

        months_count = len(rows)
        total_exp = sum(float(r[1]) for r in rows)
        avg_monthly = round(total_exp / max(months_count, 1), 2)

        facts_text = f"Average monthly expenditure: ₹{avg_monthly:,.2f} across {months_count} active month(s) (total expenses ₹{total_exp:,.2f})."
        direct_answer = f"Your **average monthly expenditure** is **₹{avg_monthly:,.2f}** based on {months_count} active month(s) of records."
        return {
            'intent': 'average_spending',
            'facts_text': facts_text,
            'data': {'avg_monthly': avg_monthly, 'months': months_count},
            'direct_answer': direct_answer,
            'period_label': "across all active months",
            'suggested_followups': cls._generate_suggested_followups('general', None, "across all active months")
        }

    @classmethod
    def _query_spending_reduction_insights_sql(cls, user_id: int) -> Dict[str, Any]:
        sql = text("""
            SELECT category, SUM(amount) as total, COUNT(*) as cnt
            FROM transactions
            WHERE user_id = :uid AND transaction_type = 'Expense'
            GROUP BY category
            ORDER BY total DESC
        """)
        rows = db.session.execute(sql, {'uid': user_id}).fetchall()
        discretionary_categories = ['entertainment', 'shopping', 'food', 'travel', 'others']
        discretionary_total = 0.0
        items = []

        for r in rows:
            cat_name = r[0]
            val = float(r[1])
            if cat_name.lower() in discretionary_categories:
                discretionary_total += val
                items.append({'category': cat_name, 'total': val, 'count': r[2]})

        potential_15 = round(discretionary_total * 0.15, 2)
        facts_text = f"Discretionary spending total: ₹{discretionary_total:,.2f}. Potential 15% reduction could save ₹{potential_15:,.2f}."
        lines = "\n".join([f"- **{d['category']}**: ₹{d['total']:,.2f} across {d['count']} transactions" for d in items])
        direct_answer = (
            f"### Actionable Areas to Reduce Spending:\n\n"
            f"Your discretionary spending totals **₹{discretionary_total:,.2f}** across non-essential categories:\n\n"
            f"{lines}\n\n"
            f"💡 **Recommendation:** Trimming expenses in these flexible areas by just **15%** could save you approximately **₹{potential_15:,.2f}** in monthly savings."
        )
        return {
            'intent': 'reduction',
            'facts_text': facts_text,
            'data': items,
            'direct_answer': direct_answer,
            'period_label': "across all time",
            'suggested_followups': cls._generate_suggested_followups('reduction', None, "across all time")
        }

    @classmethod
    def _query_general_user_facts_sql(cls, user_id: int) -> Dict[str, Any]:
        sql = text("""
            SELECT 
                SUM(CASE WHEN transaction_type = 'Expense' THEN amount ELSE 0 END) as exp,
                SUM(CASE WHEN transaction_type = 'Income' THEN amount ELSE 0 END) as inc,
                COUNT(*) as count
            FROM transactions
            WHERE user_id = :uid
        """)
        row = db.session.execute(sql, {'uid': user_id}).fetchone()
        exp = float(row[0]) if row[0] is not None else 0.0
        inc = float(row[1]) if row[1] is not None else 0.0
        cnt = int(row[2]) if row[2] is not None else 0
        facts_text = f"User profile financials: Total Income: ₹{inc:,.2f}, Total Expenses: ₹{exp:,.2f}, Net Savings: ₹{(inc - exp):,.2f} across {cnt} records."
        direct_answer = f"Your total expenditure across all records is **₹{exp:,.2f}** with recorded income of **₹{inc:,.2f}** across {cnt} transactions."
        return {
            'intent': 'general',
            'facts_text': facts_text,
            'data': {'expense': exp, 'income': inc, 'count': cnt},
            'direct_answer': direct_answer,
            'period_label': "across all time",
            'suggested_followups': cls._generate_suggested_followups('general', None, "across all time")
        }

    @classmethod
    def _generate_suggested_followups(cls, intent: str, category: Optional[str] = None,
                                      period_label: str = "across all time") -> List[str]:
        """
        Generates contextual follow-up questions tailored to the user's current inquiry.
        """
        if intent == 'top_transactions':
            return [
                "Show my top five expenses",
                "What is my lowest expense?",
                "Which category has the highest spending?",
                "What did I spend the most on last month?"
            ]
        elif intent == 'highest_category':
            return [
                "What did I spend on groceries?",
                "Show my top five expenses",
                "Compare my spending over the last three months",
                "Where can I reduce spending?"
            ]
        elif intent == 'category_spending':
            cat_name = category.capitalize() if category else "this category"
            return [
                f"What was my highest expense for {cat_name}?",
                "Which category has the highest spending?",
                "How much did I spend last month?",
                "What is my current savings rate?"
            ]
        elif intent in ('total_spending', 'period_spending'):
            return [
                "Which category was highest?",
                "Show the top five expenses",
                "What is my current savings rate?",
                "What about this month?"
            ]
        elif intent == 'total_income':
            return [
                "What is my current savings rate?",
                "What is my total expenditure?",
                "Which category has the highest spending?",
                "Where can I reduce spending?"
            ]
        elif intent == 'savings':
            return [
                "Where can I reduce spending?",
                "What is the most expensive thing I bought?",
                "Which category has the highest spending?",
                "Compare my spending over the last three months"
            ]
        elif intent == 'comparison':
            return [
                "Why did my expenses increase?",
                "Which category increased the most?",
                "Show my top five expenses",
                "Where can I reduce spending?"
            ]
        elif intent == 'reduction':
            return [
                "What is my current savings rate?",
                "Show my top five expenses",
                "What did I spend on groceries?",
                "Compare my spending over the last three months"
            ]
        else:
            return [
                "What is my current savings rate?",
                "What is the most expensive thing I bought?",
                "Show my top five expenses",
                "Which category has the highest spending?"
            ]

    @classmethod
    def _classify_query_with_ai(cls, query: str, conversation_history: Optional[List[Dict[str, str]]],
                               anchor_date: date) -> Optional[Dict[str, Any]]:
        """
        Uses Gemini (with OpenAI fallback) to interpret ambiguous, colloquial,
        or misspelled financial questions into structured intent JSON.
        """
        try:
            from backend.ai.provider_manager import get_ai_provider
            import json

            if len(query.strip()) < 3:
                return None

            system_instruction = (
                "You are an intent classifier for a personal finance system. "
                "Classify the user's question into one of the following intents:\n"
                "- top_transactions (for questions about biggest/highest/lowest/most expensive/cheapest purchases or transactions, top N expenses)\n"
                "- highest_category (for questions asking which category had the most/highest spending)\n"
                "- category_spending (for questions asking about amount spent on a specific category like groceries, food, rent)\n"
                "- total_spending (for questions asking about overall expenditure or spending in a time period)\n"
                "- total_income (for questions asking about overall earnings or income)\n"
                "- savings (for questions about savings rate, net savings, financial health)\n"
                "- comparison (for questions comparing months, changes in expenses, or asking why expenses increased)\n"
                "- reduction (for questions asking where to cut back, save money, or reduce spending)\n"
                "- general (for greetings or general questions)\n\n"
                "Return ONLY a valid JSON object with:\n"
                "{\n"
                '  "intent": "<intent_name>",\n'
                '  "tx_type": "Expense" | "Income",\n'
                '  "limit": <int, default 1>,\n'
                '  "desc": <true for highest/most expensive, false for lowest/cheapest>,\n'
                '  "category": <category string or null>\n'
                "}"
            )

            prompt = f"User Question: \"{query}\"\nAnchor Date: {anchor_date.strftime('%Y-%m-%d')}"
            provider = get_ai_provider()
            res = provider.generate_text(
                prompt=prompt,
                system_instruction=system_instruction,
                temperature=0.0,
                max_tokens=200,
                response_json=True
            )
            if res.get('success') and res.get('text'):
                text_resp = res['text'].strip()
                if text_resp.startswith("```json"):
                    text_resp = text_resp[7:]
                if text_resp.startswith("```"):
                    text_resp = text_resp[3:]
                if text_resp.endswith("```"):
                    text_resp = text_resp[:-3]
                parsed = json.loads(text_resp.strip())
                return parsed
        except Exception:
            return None
        return None

    # ==================== DATE EXTRACTION HELPER ====================

    @classmethod
    def _extract_date_range(cls, query: str, anchor_date: date) -> Tuple[Optional[date], Optional[date], str]:
        q = query.lower()

        # Check explicit month + year (e.g., 'march 2024' or 'november 2023')
        for m_name, m_num in MONTH_NAMES.items():
            pattern = r'\b' + m_name + r'(?:\s+(\d{4}))?\b'
            match = re.search(pattern, q)
            if match:
                yr = int(match.group(1)) if match.group(1) else anchor_date.year
                start_d = date(yr, m_num, 1)
                end_d = (start_d + relativedelta(months=1)) - relativedelta(days=1)
                return start_d, end_d, f"in {m_name.capitalize()} {yr}"

        # Relative month
        if any(w in q for w in ['last month', 'previous month', 'past month']):
            target = anchor_date - relativedelta(months=1)
            start_d = date(target.year, target.month, 1)
            end_d = (start_d + relativedelta(months=1)) - relativedelta(days=1)
            return start_d, end_d, f"last month ({start_d.strftime('%B %Y')})"

        if any(w in q for w in ['this month', 'current month']):
            start_d = date(anchor_date.year, anchor_date.month, 1)
            end_d = (start_d + relativedelta(months=1)) - relativedelta(days=1)
            return start_d, end_d, f"this month ({start_d.strftime('%B %Y')})"

        if any(w in q for w in ['last 3 months', 'last three months', 'past 3 months', 'past three months']):
            start_d = (date(anchor_date.year, anchor_date.month, 1) - relativedelta(months=2))
            end_d = (date(anchor_date.year, anchor_date.month, 1) + relativedelta(months=1)) - relativedelta(days=1)
            return start_d, end_d, "over the last three months"

        if 'this year' in q:
            start_d = date(anchor_date.year, 1, 1)
            end_d = date(anchor_date.year, 12, 31)
            return start_d, end_d, f"this year ({anchor_date.year})"

        if 'last year' in q:
            yr = anchor_date.year - 1
            start_d = date(yr, 1, 1)
            end_d = date(yr, 12, 31)
            return start_d, end_d, f"last year ({yr})"

        yr_match = re.search(r'\b(20\d{2})\b', q)
        if yr_match:
            yr = int(yr_match.group(1))
            start_d = date(yr, 1, 1)
            end_d = date(yr, 12, 31)
            return start_d, end_d, f"in year {yr}"

        return None, None, "across all time"
