import { useState } from 'react';
import { COLORS } from '../theme';
import { useSocket } from '../hooks/useSocket';
import LoadingSpinner from '../components/LoadingSpinner';

interface Message { role: 'user' | 'ai'; text: string; }

export default function AiPage() {
  const { snapshot } = useSocket();
  const [messages, setMessages] = useState<Message[]>([
    { role: 'ai', text: "I can help interpret the patient's vital signs, NEWS2 scores, and PPG metrics. Ask me anything about the current data." },
  ]);
  const [input, setInput] = useState('');
  const [sending, setSending] = useState(false);

  const handleSend = async () => {
    if (!input.trim() || sending) return;
    const userMsg = input.trim();
    setInput('');
    setMessages((m) => [...m, { role: 'user', text: userMsg }]);
    setSending(true);

    let ctx = 'Current patient data:\n';
    if (snapshot?.vitals) {
      const v = snapshot.vitals;
      ctx += `HR=${v.heart_rate ?? '?'}, SpO2=${v.spo2 ?? '?'}%, RR=${v.respiratory_rate ?? '?'}, Temp=${v.temperature_c ?? '?'}, BP=${v.systolic_bp ?? '?'}\n`;
    }
    if (snapshot?.news2) ctx += `NEWS2=${snapshot.news2.total ?? '?'}/15 (${snapshot.news2.clinical_risk ?? '?'} risk)\n`;
    if (snapshot?.risk) ctx += `Risk=${snapshot.risk.score ?? '?'}/100 (${snapshot.risk.risk_band ?? '?'}): ${snapshot.risk.driver_summary ?? 'none'}\n`;

    try {
      const res = await fetch('/api/v1/settings/deepseek_api_key');
      const { value: apiKey } = await res.json();
      if (!apiKey) {
        setMessages((m) => [...m, { role: 'ai', text: 'API key not configured. Set it in the Tkinter app (AI Analysis tab).' }]);
        setSending(false); return;
      }
      const resp = await fetch('https://api.deepseek.com/v1/chat/completions', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${apiKey}` },
        body: JSON.stringify({
          model: 'deepseek-chat', temperature: 0.3, max_tokens: 600,
          messages: [
            { role: 'system', content: 'You are a clinical monitoring assistant. Never diagnose. Be concise.' },
            { role: 'user', content: `${ctx}\n\nQuestion: ${userMsg}` },
          ],
        }),
      });
      const body = await resp.json();
      const reply = body?.choices?.[0]?.message?.content ?? 'No response.';
      setMessages((m) => [...m, { role: 'ai', text: reply }]);
    } catch { setMessages((m) => [...m, { role: 'ai', text: 'Failed to reach AI service.' }]); }
    setSending(false);
  };

  return (
    <div className="page animate-in">
      <h1 className="page-title">AI Analysis</h1>
      <p className="page-subtitle">Ask about the patient's current data</p>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 10, marginBottom: 12 }}>
        {messages.map((msg, i) => (
          <div key={i} style={{
            alignSelf: msg.role === 'user' ? 'flex-end' : 'flex-start', maxWidth: '85%',
            background: msg.role === 'user' ? COLORS.primary : COLORS.surface,
            color: msg.role === 'user' ? '#fff' : COLORS.ink,
            padding: '10px 14px', borderRadius: 12, fontSize: '0.85rem', lineHeight: 1.5,
            boxShadow: msg.role === 'ai' ? '0 1px 3px rgba(0,0,0,0.06)' : 'none', whiteSpace: 'pre-wrap',
          }}>{msg.text}</div>
        ))}
        {sending && <LoadingSpinner text="Thinking..." />}
      </div>
      <div style={{ display: 'flex', gap: 8 }}>
        <input className="input" placeholder="Ask about the patient..." value={input}
          onChange={(e) => setInput(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && handleSend()} disabled={sending} />
        <button className="btn btn-primary" onClick={handleSend} disabled={sending || !input.trim()}>Send</button>
      </div>
    </div>
  );
}
