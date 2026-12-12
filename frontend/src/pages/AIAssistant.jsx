import React, { useState, useEffect, useRef } from 'react';
import api from '../services/api';
import {
  Bot, Send, User, Database, ShieldCheck, ChevronDown, ChevronUp, Cpu,
  CheckCircle, RefreshCw, Trash2, Sparkles, TrendingUp, DollarSign,
  CreditCard, Calendar, PieChart, Tag, ArrowRight, CornerDownLeft,
  Info, HelpCircle, Layers, Award, BarChart3, Clock, AlertCircle, ArrowLeftRight, ShieldAlert
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';

// Suggested starter questions specified in Part 8 Welcome Screen
const WELCOME_SUGGESTED_QUESTIONS = [
  {
    title: "What is my savings rate?",
    desc: "Calculate net savings, income vs expenses, and savings health percentage",
    icon: TrendingUp,
    color: "#10b981"
  },
  {
    title: "What is my highest expense?",
    desc: "Find your single largest transaction amount, merchant, and category",
    icon: DollarSign,
    color: "#f59e0b"
  },
  {
    title: "Show my top five expenses",
    desc: "Rank your top 5 highest expenditure transactions across all records",
    icon: Award,
    color: "#6366f1"
  },
  {
    title: "Which category has the highest spending?",
    desc: "See which spending category consumes the largest share of your budget",
    icon: PieChart,
    color: "#ec4899"
  },
  {
    title: "Compare my monthly expenses",
    desc: "Analyze expenditure trends and month-over-month category differences",
    icon: ArrowLeftRight,
    color: "#06b6d4"
  },
  {
    title: "Where can I reduce spending?",
    desc: "Discover non-essential discretionary costs and actionable potential savings",
    icon: ShieldAlert,
    color: "#8b5cf6"
  }
];

const AIAssistant = () => {
  const { user } = useAuth();
  const [query, setQuery] = useState('');
  const [messages, setMessages] = useState(() => {
    const saved = localStorage.getItem(`finai_rag_chat_${user?.id || 'guest'}`);
    if (saved) {
      try {
        const parsed = JSON.parse(saved);
        if (Array.isArray(parsed) && parsed.length > 0) return parsed;
      } catch (e) {
        // Fall back to default
      }
    }
    return [
      {
        sender: 'bot',
        text: `Hello ${user?.name || 'there'}! How can I help you understand your finances today?\n\nI have real-time access to your verified PostgreSQL financial records. Ask me about your spending, savings rate, highest purchases, category breakdowns, or monthly comparisons.`,
        context: [],
        provider_used: null,
        verified_facts: null,
        financial_data: null,
        suggested_followups: [
          "What is my savings rate?",
          "What is my highest expense?",
          "Show my top five expenses",
          "Which category has the highest spending?"
        ]
      }
    ];
  });

  const [loading, setLoading] = useState(false);
  const [expandedSourceIndex, setExpandedSourceIndex] = useState(null);
  const [expandedFactsIndex, setExpandedFactsIndex] = useState(null);
  const [expandedChunksIndex, setExpandedChunksIndex] = useState(null);

  const messagesEndRef = useRef(null);
  const textareaRef = useRef(null);

  // Auto-scroll to bottom of messages
  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, loading]);

  // Save conversation per authenticated user
  useEffect(() => {
    if (user?.id) {
      localStorage.setItem(`finai_rag_chat_${user.id}`, JSON.stringify(messages));
    }
  }, [messages, user?.id]);

  const handleSend = async (qText) => {
    const textToSend = qText || query;
    if (!textToSend.trim() || loading) return;

    const userMsg = { sender: 'user', text: textToSend };
    const updatedMessages = [...messages, userMsg];
    setMessages(updatedMessages);
    setQuery('');

    // Reset textarea height
    if (textareaRef.current) {
      textareaRef.current.style.height = 'auto';
    }

    setLoading(true);

    try {
      // Send conversation history for multi-turn conversational context
      const historyPayload = updatedMessages
        .slice(-8)
        .map(m => ({ sender: m.sender, text: m.text }));

      const res = await api.post('/rag/query', {
        query: textToSend,
        conversation_history: historyPayload
      });

      const botMsg = {
        sender: 'bot',
        text: res.data.answer,
        context: res.data.retrieved_context || [],
        provider_used: res.data.provider_used || 'gemini',
        model_used: res.data.model_used,
        verified_facts: res.data.verified_facts,
        financial_data: res.data.financial_data,
        intent: res.data.intent,
        period_label: res.data.period_label,
        suggested_followups: res.data.suggested_followups || [],
        direct_sql_answer: res.data.direct_sql_answer,
        query_plan: res.data.query_plan
      };
      setMessages(prev => [...prev, botMsg]);
    } catch (err) {
      setMessages(prev => [...prev, {
        sender: 'bot',
        text: 'Sorry, I encountered an issue retrieving your verified financial records. Please try again.',
        context: [],
        provider_used: 'error',
        verified_facts: null
      }]);
    } finally {
      setLoading(false);
    }
  };

  const handleKeyDown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  };

  const handleNewChat = () => {
    const initialMsg = {
      sender: 'bot',
      text: `Hello ${user?.name || 'there'}! How can I help you understand your finances today?\n\nI have real-time access to your verified PostgreSQL financial records. Ask me about your spending, savings rate, highest purchases, category breakdowns, or monthly comparisons.`,
      context: [],
      provider_used: null,
      verified_facts: null,
      financial_data: null,
      suggested_followups: [
        "What is my savings rate?",
        "What is my highest expense?",
        "Show my top five expenses",
        "Which category has the highest spending?"
      ]
    };
    setMessages([initialMsg]);
    if (user?.id) {
      localStorage.setItem(`finai_rag_chat_${user.id}`, JSON.stringify([initialMsg]));
    }
  };

  const handleClearHistory = () => {
    if (window.confirm("Are you sure you want to clear your current conversation history?")) {
      handleNewChat();
    }
  };

  // Provider Badge Renderer
  const renderProviderBadge = (provider, model) => {
    if (!provider) return null;
    let label = 'Google Gemini 1.5 Flash';
    let bg = 'rgba(59, 130, 246, 0.15)';
    let color = '#60a5fa';
    let border = '1px solid rgba(59, 130, 246, 0.3)';

    if (provider === 'openai') {
      label = `OpenAI Fallback (${model || 'gpt-4o-mini'})`;
      bg = 'rgba(16, 185, 129, 0.15)';
      color = '#34d399';
      border = '1px solid rgba(16, 185, 129, 0.3)';
    } else if (provider === 'postgresql_calculation') {
      label = 'PostgreSQL Ground Truth (Zero LLM Mod)';
      bg = 'rgba(129, 140, 248, 0.15)';
      color = '#a5b4fc';
      border = '1px solid rgba(129, 140, 248, 0.3)';
    } else if (provider === 'gemini') {
      label = `Google Gemini (${model || '1.5-flash'})`;
    }

    return (
      <span style={{
        display: 'inline-flex',
        alignItems: 'center',
        gap: '0.35rem',
        fontSize: '0.72rem',
        padding: '0.2rem 0.55rem',
        borderRadius: '12px',
        background: bg,
        color: color,
        border: border,
        fontWeight: 600,
        marginBottom: '0.6rem'
      }}>
        <Cpu size={12} />
        {label}
      </span>
    );
  };

  // Simple and safe markdown formatter helper
  const renderFormattedMarkdown = (text) => {
    if (!text) return null;
    const lines = text.split('\n');

    return (
      <div style={{ display: 'flex', flexDirection: 'column', gap: '0.45rem' }}>
        {lines.map((line, idx) => {
          if (!line.trim()) {
            return <div key={idx} style={{ height: '0.3rem' }} />;
          }

          // Header 3 / 4
          if (line.startsWith('### ')) {
            return (
              <h3 key={idx} style={{ fontSize: '1.05rem', fontWeight: 600, color: '#f8fafc', marginTop: '0.4rem', marginBottom: '0.2rem' }}>
                {line.replace('### ', '')}
              </h3>
            );
          }
          if (line.startsWith('#### ')) {
            return (
              <h4 key={idx} style={{ fontSize: '0.92rem', fontWeight: 600, color: '#cbd5e1', marginTop: '0.3rem' }}>
                {line.replace('#### ', '')}
              </h4>
            );
          }

          // Bullet points
          if (line.startsWith('- ') || line.startsWith('* ')) {
            const content = line.substring(2);
            return (
              <div key={idx} style={{ display: 'flex', gap: '0.5rem', alignItems: 'flex-start', paddingLeft: '0.3rem' }}>
                <span style={{ color: 'var(--primary)', marginTop: '0.2rem' }}>•</span>
                <span dangerouslySetInnerHTML={{ __html: parseBoldText(content) }} />
              </div>
            );
          }

          // Numbered lists
          const numMatch = line.match(/^(\d+)\.\s+(.*)/);
          if (numMatch) {
            return (
              <div key={idx} style={{ display: 'flex', gap: '0.5rem', alignItems: 'flex-start', paddingLeft: '0.3rem' }}>
                <span style={{ color: '#06b6d4', fontWeight: 600, minWidth: '1.2rem' }}>{numMatch[1]}.</span>
                <span dangerouslySetInnerHTML={{ __html: parseBoldText(numMatch[2]) }} />
              </div>
            );
          }

          // Note blockquote
          if (line.startsWith('*Note:') || line.startsWith('_Note:')) {
            return (
              <div key={idx} style={{
                background: 'rgba(99, 102, 241, 0.08)',
                borderLeft: '3px solid var(--primary)',
                padding: '0.4rem 0.75rem',
                borderRadius: '0 6px 6px 0',
                fontSize: '0.82rem',
                color: '#cbd5e1',
                fontStyle: 'italic',
                marginTop: '0.3rem'
              }} dangerouslySetInnerHTML={{ __html: parseBoldText(line.replace(/[*_]/g, '')) }} />
            );
          }

          return (
            <div key={idx} dangerouslySetInnerHTML={{ __html: parseBoldText(line) }} />
          );
        })}
      </div>
    );
  };

  const parseBoldText = (str) => {
    // Escaping safety
    let s = str
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;');
    // Bold replacement **bold**
    s = s.replace(/\*\*(.*?)\*\*/g, '<strong style="color: #ffffff; font-weight: 600;">$1</strong>');
    return s;
  };

  // Structured Financial Response Card Component (Part 8 Requirement)
  const renderFinancialResponseCard = (msg) => {
    const data = msg.financial_data;
    if (!data) return null;

    // 1. Top Transactions Card (Highest Purchase, Single Transaction, or Top 5)
    if (msg.intent === 'top_transactions' && Array.isArray(data)) {
      if (data.length === 1) {
        const tx = data[0];
        return (
          <div style={{
            background: 'linear-gradient(135deg, rgba(30, 41, 59, 0.8), rgba(15, 23, 42, 0.9))',
            border: '1px solid rgba(99, 102, 241, 0.3)',
            borderRadius: '10px',
            padding: '1rem',
            marginTop: '0.75rem',
            display: 'flex',
            flexDirection: 'column',
            gap: '0.6rem'
          }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '0.4rem', color: '#818cf8', fontSize: '0.75rem', fontWeight: 600, textTransform: 'uppercase' }}>
                <DollarSign size={14} />
                <span>Verified Transaction Record</span>
              </div>
              <span style={{ fontSize: '0.72rem', background: 'rgba(255, 255, 255, 0.08)', padding: '0.15rem 0.5rem', borderRadius: '4px', color: '#94a3b8' }}>
                ID #{tx.id}
              </span>
            </div>

            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', flexWrap: 'wrap', gap: '0.5rem' }}>
              <div>
                <span style={{ fontSize: '1.6rem', fontWeight: 700, color: '#10b981' }}>
                  ₹{Number(tx.amount).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
                </span>
                <span style={{ marginLeft: '0.5rem', fontSize: '0.82rem', color: '#cbd5e1' }}>
                  for <strong>{tx.category}</strong>
                </span>
              </div>
              <span style={{
                background: 'rgba(6, 182, 212, 0.15)',
                color: '#22d3ee',
                border: '1px solid rgba(6, 182, 212, 0.3)',
                padding: '0.2rem 0.6rem',
                borderRadius: '12px',
                fontSize: '0.75rem',
                fontWeight: 600
              }}>
                {tx.category}
              </span>
            </div>

            <div style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fit, minmax(130px, 1fr))',
              gap: '0.5rem',
              background: 'rgba(0, 0, 0, 0.25)',
              padding: '0.6rem',
              borderRadius: '6px',
              fontSize: '0.78rem'
            }}>
              <div>
                <span style={{ color: '#64748b', display: 'block' }}>Date</span>
                <strong style={{ color: '#e2e8f0' }}>{tx.date}</strong>
              </div>
              <div>
                <span style={{ color: '#64748b', display: 'block' }}>Merchant / Location</span>
                <strong style={{ color: '#e2e8f0' }}>{tx.location || 'N/A'}</strong>
              </div>
              <div>
                <span style={{ color: '#64748b', display: 'block' }}>Payment Method</span>
                <strong style={{ color: '#e2e8f0' }}>{tx.payment_mode || 'Cash'}</strong>
              </div>
              {tx.notes && (
                <div>
                  <span style={{ color: '#64748b', display: 'block' }}>Description</span>
                  <strong style={{ color: '#e2e8f0' }}>{tx.notes}</strong>
                </div>
              )}
            </div>
          </div>
        );
      } else if (data.length > 1) {
        // Multi-transaction table / list (e.g. Top 5)
        return (
          <div style={{
            background: 'rgba(15, 23, 42, 0.85)',
            border: '1px solid rgba(99, 102, 241, 0.25)',
            borderRadius: '10px',
            padding: '0.75rem',
            marginTop: '0.75rem',
            overflowX: 'auto'
          }}>
            <div style={{ fontSize: '0.75rem', color: '#818cf8', fontWeight: 600, marginBottom: '0.5rem', textTransform: 'uppercase', display: 'flex', alignItems: 'center', gap: '0.35rem' }}>
              <Award size={14} />
              <span>Top {data.length} Transactions Breakdown</span>
            </div>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.8rem' }}>
              <thead>
                <tr style={{ borderBottom: '1px solid rgba(255, 255, 255, 0.1)', color: '#94a3b8', textAlign: 'left' }}>
                  <th style={{ padding: '0.4rem 0.5rem' }}>#</th>
                  <th style={{ padding: '0.4rem 0.5rem' }}>Amount</th>
                  <th style={{ padding: '0.4rem 0.5rem' }}>Category</th>
                  <th style={{ padding: '0.4rem 0.5rem' }}>Date</th>
                  <th style={{ padding: '0.4rem 0.5rem' }}>Merchant</th>
                </tr>
              </thead>
              <tbody>
                {data.map((item, i) => (
                  <tr key={item.id} style={{ borderBottom: '1px solid rgba(255, 255, 255, 0.04)' }}>
                    <td style={{ padding: '0.4rem 0.5rem', color: '#64748b' }}>{i + 1}</td>
                    <td style={{ padding: '0.4rem 0.5rem', fontWeight: 600, color: '#10b981' }}>
                      ₹{Number(item.amount).toLocaleString('en-IN', { minimumFractionDigits: 2 })}
                    </td>
                    <td style={{ padding: '0.4rem 0.5rem', color: '#cbd5e1' }}>{item.category}</td>
                    <td style={{ padding: '0.4rem 0.5rem', color: '#94a3b8' }}>{item.date}</td>
                    <td style={{ padding: '0.4rem 0.5rem', color: '#94a3b8' }}>{item.location || 'N/A'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        );
      }
    }

    // 2. Savings Summary Card
    if (msg.intent === 'savings' && typeof data === 'object') {
      const isPositive = Number(data.savings) >= 0;
      return (
        <div style={{
          background: 'rgba(15, 23, 42, 0.9)',
          border: '1px solid rgba(16, 185, 129, 0.3)',
          borderRadius: '10px',
          padding: '1rem',
          marginTop: '0.75rem'
        }}>
          <div style={{ fontSize: '0.75rem', color: '#34d399', fontWeight: 600, marginBottom: '0.6rem', textTransform: 'uppercase', display: 'flex', alignItems: 'center', gap: '0.35rem' }}>
            <TrendingUp size={14} />
            <span>Verified Savings & Cash Flow Card</span>
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(130px, 1fr))', gap: '0.75rem' }}>
            <div style={{ background: 'rgba(255, 255, 255, 0.03)', padding: '0.6rem', borderRadius: '6px' }}>
              <span style={{ fontSize: '0.72rem', color: '#94a3b8', display: 'block' }}>Total Income</span>
              <strong style={{ fontSize: '1.05rem', color: '#34d399' }}>
                ₹{Number(data.income).toLocaleString('en-IN', { minimumFractionDigits: 2 })}
              </strong>
            </div>
            <div style={{ background: 'rgba(255, 255, 255, 0.03)', padding: '0.6rem', borderRadius: '6px' }}>
              <span style={{ fontSize: '0.72rem', color: '#94a3b8', display: 'block' }}>Total Expenses</span>
              <strong style={{ fontSize: '1.05rem', color: '#f87171' }}>
                ₹{Number(data.expense).toLocaleString('en-IN', { minimumFractionDigits: 2 })}
              </strong>
            </div>
            <div style={{ background: 'rgba(255, 255, 255, 0.03)', padding: '0.6rem', borderRadius: '6px' }}>
              <span style={{ fontSize: '0.72rem', color: '#94a3b8', display: 'block' }}>Net Savings</span>
              <strong style={{ fontSize: '1.05rem', color: isPositive ? '#34d399' : '#f87171' }}>
                ₹{Number(data.savings).toLocaleString('en-IN', { minimumFractionDigits: 2 })}
              </strong>
            </div>
            <div style={{ background: 'rgba(255, 255, 255, 0.03)', padding: '0.6rem', borderRadius: '6px' }}>
              <span style={{ fontSize: '0.72rem', color: '#94a3b8', display: 'block' }}>Savings Rate</span>
              <strong style={{ fontSize: '1.05rem', color: isPositive ? '#38bdf8' : '#fb923c' }}>
                {data.rate}%
              </strong>
            </div>
          </div>
        </div>
      );
    }

    // 3. Highest Spending Category Breakdown Card
    if (msg.intent === 'highest_category' && Array.isArray(data) && data.length > 0) {
      const totalAll = data.reduce((acc, c) => acc + (Number(c.total) || 0), 0);
      return (
        <div style={{
          background: 'rgba(15, 23, 42, 0.9)',
          border: '1px solid rgba(236, 72, 153, 0.3)',
          borderRadius: '10px',
          padding: '1rem',
          marginTop: '0.75rem'
        }}>
          <div style={{ fontSize: '0.75rem', color: '#f472b6', fontWeight: 600, marginBottom: '0.6rem', textTransform: 'uppercase', display: 'flex', alignItems: 'center', gap: '0.35rem' }}>
            <PieChart size={14} />
            <span>Category Spending Distribution ({msg.period_label || 'All Time'})</span>
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: '0.5rem' }}>
            {data.slice(0, 5).map((cat, i) => {
              const pct = totalAll > 0 ? Math.round((cat.total / totalAll) * 100) : 0;
              return (
                <div key={i} style={{ display: 'flex', flexDirection: 'column', gap: '0.2rem' }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.78rem' }}>
                    <span style={{ color: '#e2e8f0', fontWeight: 500 }}>{cat.category}</span>
                    <span style={{ color: '#94a3b8' }}>
                      ₹{Number(cat.total).toLocaleString('en-IN', { minimumFractionDigits: 2 })} ({pct}%)
                    </span>
                  </div>
                  <div style={{ height: '5px', width: '100%', background: 'rgba(255, 255, 255, 0.08)', borderRadius: '3px', overflow: 'hidden' }}>
                    <div style={{
                      height: '100%',
                      width: `${Math.min(pct, 100)}%`,
                      background: i === 0 ? 'linear-gradient(90deg, #ec4899, #8b5cf6)' : 'rgba(99, 102, 241, 0.6)',
                      borderRadius: '3px'
                    }} />
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      );
    }

    return null;
  };

  return (
    <div style={{
      padding: '1.5rem',
      display: 'flex',
      flexDirection: 'column',
      gap: '1rem',
      height: 'calc(100vh - 85px)',
      maxWidth: '1280px',
      margin: '0 auto',
      width: '100%'
    }}>
      {/* Header with Connection & Provider Statuses (Part 8 Requirement) */}
      <div style={{
        display: 'flex',
        justifyContent: 'space-between',
        alignItems: 'center',
        flexWrap: 'wrap',
        gap: '1rem',
        paddingBottom: '0.5rem',
        borderBottom: '1px solid rgba(255, 255, 255, 0.07)'
      }}>
        <div>
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
            <h1 style={{ fontSize: '1.45rem', fontWeight: 700, margin: 0, letterSpacing: '-0.02em' }}>
              Financial AI Assistant
            </h1>
            <span style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: '0.3rem',
              fontSize: '0.72rem',
              padding: '0.15rem 0.5rem',
              borderRadius: '20px',
              background: 'rgba(16, 185, 129, 0.12)',
              color: '#34d399',
              border: '1px solid rgba(16, 185, 129, 0.3)',
              fontWeight: 600
            }}>
              <span style={{ width: '6px', height: '6px', borderRadius: '50%', background: '#10b981', display: 'inline-block' }} />
              PostgreSQL Active
            </span>
          </div>
          <p style={{ fontSize: '0.82rem', color: 'var(--text-muted)', marginTop: '0.2rem', marginBottom: 0 }}>
            Grounded financial assistant with exact PostgreSQL calculations, FAISS semantic search & Gemini/OpenAI fallback.
          </p>
        </div>

        {/* Status Indicators & Conversation Controls */}
        <div style={{ display: 'flex', alignItems: 'center', gap: '0.6rem', flexWrap: 'wrap' }}>
          <div style={{
            display: 'flex',
            alignItems: 'center',
            gap: '0.35rem',
            background: 'rgba(99, 102, 241, 0.12)',
            color: '#818cf8',
            border: '1px solid rgba(99, 102, 241, 0.25)',
            padding: '0.3rem 0.65rem',
            borderRadius: '20px',
            fontSize: '0.75rem',
            fontWeight: 600
          }}>
            <ShieldCheck size={13} />
            <span>User #{user?.id} Isolated</span>
          </div>

          <div style={{
            display: 'flex',
            alignItems: 'center',
            gap: '0.35rem',
            background: 'rgba(6, 182, 212, 0.1)',
            color: '#22d3ee',
            border: '1px solid rgba(6, 182, 212, 0.25)',
            padding: '0.3rem 0.65rem',
            borderRadius: '20px',
            fontSize: '0.75rem',
            fontWeight: 600
          }}>
            <Cpu size={13} />
            <span>Gemini + OpenAI Fallback</span>
          </div>

          <button
            onClick={handleNewChat}
            title="Start a fresh conversation"
            style={{
              background: 'rgba(255, 255, 255, 0.05)',
              border: '1px solid var(--border-color)',
              color: '#cbd5e1',
              padding: '0.35rem 0.75rem',
              borderRadius: '6px',
              fontSize: '0.78rem',
              display: 'flex',
              alignItems: 'center',
              gap: '0.35rem',
              cursor: 'pointer',
              transition: 'all 0.2s ease'
            }}
          >
            <RefreshCw size={13} />
            <span>New Chat</span>
          </button>

          <button
            onClick={handleClearHistory}
            title="Clear all messages"
            style={{
              background: 'rgba(239, 68, 68, 0.1)',
              border: '1px solid rgba(239, 68, 68, 0.25)',
              color: '#f87171',
              padding: '0.35rem 0.65rem',
              borderRadius: '6px',
              fontSize: '0.78rem',
              display: 'flex',
              alignItems: 'center',
              gap: '0.35rem',
              cursor: 'pointer'
            }}
          >
            <Trash2 size={13} />
            <span>Clear</span>
          </button>
        </div>
      </div>

      {/* Main Glass Card Chat Layout */}
      <div className="glass-card" style={{
        flex: 1,
        display: 'flex',
        flexDirection: 'column',
        overflow: 'hidden',
        border: '1px solid var(--border-color)',
        borderRadius: '14px',
        background: 'rgba(15, 22, 38, 0.75)'
      }}>

        {/* Message Stream */}
        <div style={{
          flex: 1,
          padding: '1.25rem',
          overflowY: 'auto',
          display: 'flex',
          flexDirection: 'column',
          gap: '1.25rem'
        }}>

          {/* Welcome Screen Cards if only 1 message exists (Part 8 Requirement) */}
          {messages.length === 1 && (
            <div style={{
              display: 'flex',
              flexDirection: 'column',
              alignItems: 'center',
              textAlign: 'center',
              padding: '1.5rem 1rem 0.5rem',
              maxWidth: '850px',
              margin: '0 auto',
              width: '100%'
            }}>
              <div style={{
                width: '48px',
                height: '48px',
                borderRadius: '14px',
                background: 'linear-gradient(135deg, #6366f1, #06b6d4)',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                color: '#fff',
                marginBottom: '1rem',
                boxShadow: '0 8px 24px rgba(99, 102, 241, 0.35)'
              }}>
                <Sparkles size={24} />
              </div>

              <h2 style={{ fontSize: '1.35rem', fontWeight: 600, color: '#f8fafc', marginBottom: '0.4rem' }}>
                Hello! How can I help you understand your finances today?
              </h2>
              <p style={{ fontSize: '0.85rem', color: 'var(--text-muted)', maxWidth: '600px', marginBottom: '1.5rem' }}>
                Ask any question about your transactions, category breakdowns, savings rate, or spending trends. Select a suggested starter below:
              </p>

              {/* 6 Starter Question Cards Grid */}
              <div style={{
                display: 'grid',
                gridTemplateColumns: 'repeat(auto-fit, minmax(240px, 1fr))',
                gap: '0.85rem',
                width: '100%',
                textAlign: 'left'
              }}>
                {WELCOME_SUGGESTED_QUESTIONS.map((item, idx) => {
                  const IconCmp = item.icon;
                  return (
                    <button
                      key={idx}
                      onClick={() => handleSend(item.title)}
                      style={{
                        background: 'rgba(255, 255, 255, 0.03)',
                        border: '1px solid rgba(255, 255, 255, 0.08)',
                        borderRadius: '10px',
                        padding: '0.85rem 1rem',
                        cursor: 'pointer',
                        display: 'flex',
                        flexDirection: 'column',
                        gap: '0.35rem',
                        transition: 'all 0.2s ease',
                        color: 'inherit'
                      }}
                      onMouseEnter={(e) => {
                        e.currentTarget.style.borderColor = 'rgba(99, 102, 241, 0.4)';
                        e.currentTarget.style.background = 'rgba(99, 102, 241, 0.06)';
                      }}
                      onMouseLeave={(e) => {
                        e.currentTarget.style.borderColor = 'rgba(255, 255, 255, 0.08)';
                        e.currentTarget.style.background = 'rgba(255, 255, 255, 0.03)';
                      }}
                    >
                      <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
                        <div style={{
                          width: '26px',
                          height: '26px',
                          borderRadius: '6px',
                          background: `${item.color}20`,
                          color: item.color,
                          display: 'flex',
                          alignItems: 'center',
                          justifyContent: 'center'
                        }}>
                          <IconCmp size={15} />
                        </div>
                        <span style={{ fontSize: '0.85rem', fontWeight: 600, color: '#f1f5f9' }}>
                          {item.title}
                        </span>
                      </div>
                      <span style={{ fontSize: '0.75rem', color: '#94a3b8', lineHeight: 1.4 }}>
                        {item.desc}
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>
          )}

          {/* Render Conversation Messages */}
          {messages.map((msg, idx) => (
            <div
              key={idx}
              style={{
                display: 'flex',
                flexDirection: 'column',
                alignItems: msg.sender === 'user' ? 'flex-end' : 'flex-start'
              }}
            >
              <div style={{
                display: 'flex',
                gap: '0.75rem',
                maxWidth: '88%',
                flexDirection: msg.sender === 'user' ? 'row-reverse' : 'row'
              }}>
                {/* Avatar */}
                <div style={{
                  width: '36px',
                  height: '36px',
                  borderRadius: '10px',
                  background: msg.sender === 'user'
                    ? 'linear-gradient(135deg, #4f46e5, #6366f1)'
                    : 'linear-gradient(135deg, #06b6d4, #3b82f6)',
                  color: '#fff',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  flexShrink: 0,
                  boxShadow: msg.sender === 'user' ? '0 4px 12px rgba(99, 102, 241, 0.25)' : '0 4px 12px rgba(6, 182, 212, 0.25)'
                }}>
                  {msg.sender === 'user' ? <User size={18} /> : <Bot size={18} />}
                </div>

                {/* Message Bubble */}
                <div style={{
                  backgroundColor: msg.sender === 'user'
                    ? 'rgba(99, 102, 241, 0.95)'
                    : 'rgba(21, 30, 50, 0.92)',
                  color: '#fff',
                  padding: '0.9rem 1.15rem',
                  borderRadius: msg.sender === 'user' ? '14px 14px 2px 14px' : '14px 14px 14px 2px',
                  border: msg.sender === 'user' ? 'none' : '1px solid rgba(255, 255, 255, 0.1)',
                  fontSize: '0.88rem',
                  lineHeight: 1.55,
                  boxShadow: '0 4px 16px rgba(0, 0, 0, 0.25)'
                }}>
                  {msg.sender === 'bot' && renderProviderBadge(msg.provider_used, msg.model_used)}
                  {renderFormattedMarkdown(msg.text)}
                  {msg.sender === 'bot' && renderFinancialResponseCard(msg)}
                </div>
              </div>

              {/* Source Transparency & Facts Drawer (Part 8 Requirement) */}
              {msg.sender === 'bot' && (msg.verified_facts || (msg.context && msg.context.length > 0)) && (
                <div style={{
                  marginTop: '0.6rem',
                  maxWidth: '88%',
                  marginLeft: '3.2rem',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: '0.4rem'
                }}>
                  <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
                    {/* "How was this answer generated?" expandable button */}
                    <button
                      onClick={() => setExpandedSourceIndex(expandedSourceIndex === idx ? null : idx)}
                      style={{
                        background: expandedSourceIndex === idx ? 'rgba(99, 102, 241, 0.18)' : 'rgba(255, 255, 255, 0.04)',
                        border: '1px solid rgba(99, 102, 241, 0.3)',
                        color: '#a5b4fc',
                        fontSize: '0.74rem',
                        padding: '0.25rem 0.65rem',
                        borderRadius: '6px',
                        cursor: 'pointer',
                        display: 'flex',
                        alignItems: 'center',
                        gap: '0.35rem',
                        fontWeight: 500,
                        transition: 'all 0.15s ease'
                      }}
                    >
                      <Info size={12} />
                      <span>How was this answer generated?</span>
                      {expandedSourceIndex === idx ? <ChevronUp size={12} /> : <ChevronDown size={12} />}
                    </button>
                  </div>

                  {/* Expanded Source Transparency Panel */}
                  {expandedSourceIndex === idx && (
                    <div style={{
                      background: 'rgba(15, 23, 42, 0.95)',
                      border: '1px solid rgba(99, 102, 241, 0.25)',
                      borderRadius: '8px',
                      padding: '0.85rem',
                      fontSize: '0.78rem',
                      display: 'flex',
                      flexDirection: 'column',
                      gap: '0.6rem',
                      color: '#cbd5e1'
                    }}>
                      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: '0.5rem' }}>
                        <div>
                          <span style={{ color: '#64748b', display: 'block', fontSize: '0.7rem' }}>PostgreSQL Query Status</span>
                          <span style={{ color: '#34d399', fontWeight: 600, display: 'inline-flex', alignItems: 'center', gap: '0.25rem' }}>
                            <CheckCircle size={11} /> Executed & Verified
                          </span>
                        </div>
                        <div>
                          <span style={{ color: '#64748b', display: 'block', fontSize: '0.7rem' }}>FAISS Retrieval Status</span>
                          <span style={{ color: '#38bdf8', fontWeight: 600, display: 'inline-flex', alignItems: 'center', gap: '0.25rem' }}>
                            <Database size={11} /> {msg.context?.length || 0} Context Chunks
                          </span>
                        </div>
                        <div>
                          <span style={{ color: '#64748b', display: 'block', fontSize: '0.7rem' }}>Date Scope</span>
                          <strong style={{ color: '#e2e8f0' }}>{msg.period_label || 'across all time'}</strong>
                        </div>
                        <div>
                          <span style={{ color: '#64748b', display: 'block', fontSize: '0.7rem' }}>AI Synthesis Provider</span>
                          <strong style={{ color: '#e2e8f0' }}>
                            {msg.provider_used === 'gemini' ? 'Google Gemini 1.5 Flash' : msg.provider_used === 'openai' ? 'OpenAI Fallback' : 'PostgreSQL Direct'}
                          </strong>
                        </div>
                      </div>

                      {/* Verified Database Facts View */}
                      {msg.verified_facts && (
                        <div style={{
                          background: 'rgba(0, 0, 0, 0.35)',
                          padding: '0.5rem 0.65rem',
                          borderRadius: '5px',
                          borderLeft: '3px solid #10b981'
                        }}>
                          <strong style={{ color: '#34d399', display: 'block', marginBottom: '0.15rem' }}>
                            Verified SQL Facts:
                          </strong>
                          <span>{msg.verified_facts}</span>
                        </div>
                      )}

                      {/* Expandable FAISS Chunks View */}
                      {msg.context && msg.context.length > 0 && (
                        <div>
                          <button
                            onClick={() => setExpandedChunksIndex(expandedChunksIndex === idx ? null : idx)}
                            style={{
                              background: 'transparent',
                              border: 'none',
                              color: '#60a5fa',
                              fontSize: '0.74rem',
                              cursor: 'pointer',
                              display: 'flex',
                              alignItems: 'center',
                              gap: '0.25rem',
                              padding: 0
                            }}
                          >
                            <span>{expandedChunksIndex === idx ? 'Hide FAISS chunks' : `Show ${msg.context.length} FAISS chunks`}</span>
                            {expandedChunksIndex === idx ? <ChevronUp size={11} /> : <ChevronDown size={11} />}
                          </button>

                          {expandedChunksIndex === idx && (
                            <div style={{ marginTop: '0.4rem', display: 'flex', flexDirection: 'column', gap: '0.35rem' }}>
                              {msg.context.map((chunk, cIdx) => (
                                <div key={cIdx} style={{
                                  background: 'rgba(0, 0, 0, 0.25)',
                                  padding: '0.4rem 0.6rem',
                                  borderRadius: '4px',
                                  fontSize: '0.72rem',
                                  color: '#94a3b8'
                                }}>
                                  <strong style={{ color: '#818cf8' }}>Chunk {cIdx + 1}: </strong>
                                  {chunk}
                                </div>
                              ))}
                            </div>
                          )}
                        </div>
                      )}
                    </div>
                  )}

                  {/* Follow-up Question Suggestions Chips (Part 8 Requirement) */}
                  {msg.suggested_followups && msg.suggested_followups.length > 0 && (
                    <div style={{
                      display: 'flex',
                      gap: '0.4rem',
                      flexWrap: 'wrap',
                      marginTop: '0.35rem'
                    }}>
                      {msg.suggested_followups.map((followup, fIdx) => (
                        <button
                          key={fIdx}
                          onClick={() => handleSend(followup)}
                          style={{
                            background: 'rgba(99, 102, 241, 0.08)',
                            border: '1px solid rgba(99, 102, 241, 0.25)',
                            color: '#c7d2fe',
                            padding: '0.25rem 0.6rem',
                            borderRadius: '14px',
                            fontSize: '0.74rem',
                            cursor: 'pointer',
                            display: 'inline-flex',
                            alignItems: 'center',
                            gap: '0.3rem',
                            transition: 'all 0.15s ease'
                          }}
                          onMouseEnter={(e) => {
                            e.currentTarget.style.background = 'rgba(99, 102, 241, 0.18)';
                            e.currentTarget.style.borderColor = 'rgba(99, 102, 241, 0.5)';
                          }}
                          onMouseLeave={(e) => {
                            e.currentTarget.style.background = 'rgba(99, 102, 241, 0.08)';
                            e.currentTarget.style.borderColor = 'rgba(99, 102, 241, 0.25)';
                          }}
                        >
                          <span>{followup}</span>
                          <ArrowRight size={10} />
                        </button>
                      ))}
                    </div>
                  )}

                </div>
              )}
            </div>
          ))}

          {/* Loading Indicator */}
          {loading && (
            <div style={{
              display: 'flex',
              gap: '0.75rem',
              alignItems: 'center',
              color: 'var(--text-muted)',
              fontSize: '0.85rem',
              paddingLeft: '0.5rem'
            }}>
              <Bot size={18} className="animate-spin" color="#06b6d4" />
              <span>Querying PostgreSQL ground truth & synthesizing verified answer...</span>
            </div>
          )}

          <div ref={messagesEndRef} />
        </div>

        {/* Input Bar with Enter-to-Send & Shift+Enter Handling (Part 8 Requirement) */}
        <div style={{
          padding: '0.85rem 1.25rem',
          borderTop: '1px solid rgba(255, 255, 255, 0.08)',
          background: 'rgba(11, 15, 25, 0.85)',
          display: 'flex',
          flexDirection: 'column',
          gap: '0.4rem'
        }}>
          <div style={{ display: 'flex', gap: '0.75rem', alignItems: 'flex-end' }}>
            <textarea
              ref={textareaRef}
              rows={1}
              value={query}
              onChange={(e) => {
                setQuery(e.target.value);
                e.target.style.height = 'auto';
                e.target.style.height = `${Math.min(e.target.scrollHeight, 120)}px`;
              }}
              onKeyDown={handleKeyDown}
              placeholder="Ask a financial question (e.g. 'What is the most expensive thing I bought?')..."
              style={{
                flex: 1,
                background: 'rgba(255, 255, 255, 0.05)',
                border: '1px solid rgba(255, 255, 255, 0.12)',
                borderRadius: '10px',
                padding: '0.7rem 0.9rem',
                color: '#fff',
                fontSize: '0.88rem',
                fontFamily: 'inherit',
                resize: 'none',
                outline: 'none',
                lineHeight: 1.4,
                maxHeight: '120px'
              }}
              onFocus={(e) => {
                e.target.style.borderColor = 'rgba(99, 102, 241, 0.6)';
              }}
              onBlur={(e) => {
                e.target.style.borderColor = 'rgba(255, 255, 255, 0.12)';
              }}
            />

            <button
              onClick={() => handleSend()}
              disabled={loading || !query.trim()}
              className="glow-btn"
              style={{
                padding: '0.7rem 1.2rem',
                opacity: loading || !query.trim() ? 0.5 : 1,
                cursor: loading || !query.trim() ? 'not-allowed' : 'pointer',
                borderRadius: '10px',
                flexShrink: 0
              }}
            >
              <Send size={15} />
              <span>Send</span>
            </button>
          </div>

          <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.7rem', color: '#64748b' }}>
            <span>Press <kbd style={{ background: 'rgba(255, 255, 255, 0.1)', padding: '0.1rem 0.3rem', borderRadius: '3px' }}>Enter</kbd> to send, <kbd style={{ background: 'rgba(255, 255, 255, 0.1)', padding: '0.1rem 0.3rem', borderRadius: '3px' }}>Shift + Enter</kbd> for new line</span>
            <span>User isolation enforced (User #{user?.id})</span>
          </div>
        </div>

      </div>
    </div>
  );
};

export default AIAssistant;
