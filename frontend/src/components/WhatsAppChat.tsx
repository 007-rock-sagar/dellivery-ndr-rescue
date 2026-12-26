import { useEffect, useState } from 'react';
import { apiFetch } from '../api';
import { Send, Eye, EyeOff, PhoneCall, Bell, Sparkles } from 'lucide-react';

export function WhatsAppChat({ onActivity }: { onActivity: () => void }) {
  const [shipments, setShipments] = useState<any[]>([]);
  const [selectedAwb, setSelectedAwb] = useState('');
  const [tmsKey, setTmsKey] = useState('');
  const [convId, setConvId] = useState<string | null>(null);
  const [detail, setDetail] = useState<any>(null);
  const [input, setInput] = useState('');
  const [showMasked, setShowMasked] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  const loadShipments = async () => {
    const res = await apiFetch('/api/ops/shipments');
    setShipments(res.items || []);
    if (!selectedAwb && res.items?.length) {
      setSelectedAwb(res.items[0].awb);
    }
  };

  const loadDetail = async (awb: string) => {
    if (!awb) return;
    try {
      const d = await apiFetch(`/api/ops/shipments/${awb}/detail`);
      setDetail(d);
      setConvId(d.conversation?.id || null);
    } catch {
      setDetail(null);
    }
  };

  useEffect(() => {
    loadShipments();
  }, []);

  useEffect(() => {
    if (selectedAwb) loadDetail(selectedAwb);
  }, [selectedAwb]);

  const startChat = async (awbOverride?: string, langOverride?: string) => {
    const targetAwb = awbOverride || selectedAwb;
    if (!targetAwb) return;
    setLoading(true);
    setError('');
    try {
      const res = await apiFetch('/api/chat/start', {
        method: 'POST',
        body: JSON.stringify({
          awb: targetAwb,
          tms_api_key: tmsKey || undefined,
          language_override: langOverride,
        }),
      });
      setSelectedAwb(res.awb);
      setConvId(res.conversation_id);
      await loadDetail(res.awb);
      onActivity();
    } catch (e: any) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  };

  const sendMessage = async (textToSend?: string) => {
    const txt = (textToSend ?? input).trim();
    if (!txt || !convId) return;
    setLoading(true);
    setError('');
    if (!textToSend) setInput('');
    try {
      const res = await apiFetch(`/api/chat/${convId}/messages`, {
        method: 'POST',
        body: JSON.stringify({ text: txt }),
      });
      if (res.status) {
        setDetail((prev: any) =>
          prev
            ? {
                ...prev,
                shipment: {
                  ...prev.shipment,
                  tms_status: res.tms_status ?? prev.shipment?.tms_status,
                },
                conversation: prev.conversation
                  ? {
                      ...prev.conversation,
                      status: res.status,
                      final_action: res.final_action ?? prev.conversation.final_action,
                      opted_out: res.opted_out ?? prev.conversation.opted_out,
                    }
                  : prev.conversation,
              }
            : prev
        );
      }
      await loadDetail(selectedAwb);
      onActivity();
    } catch (e: any) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  };

  const runQuickScenario = async (kind: string) => {
    setError('');
    const pickAwb = (reason: string) =>
      shipments.find((s) => s.reason_code === reason)?.awb || selectedAwb;

    if (kind === 'reattempt_en') {
      const awb = pickAwb('CUSTOMER_NOT_REACHABLE');
      await startChat(awb, 'en');
      setInput('Please deliver day after tomorrow in the morning');
    } else if (kind === 'addr_hinglish_5digit') {
      const awb = pickAwb('ADDRESS_ISSUE');
      await startChat(awb, 'hinglish');
      setInput('Address galat hai. Flat 302, Shanti Apartments, SBI ATM ke paas, pincode 41102');
    } else if (kind === 'hindi_native') {
      const awb = pickAwb('COD_NOT_READY');
      await startChat(awb, 'hi');
      setInput('नकद नहीं था। क्या मैं ऑनलाइन भुगतान कर सकता हूँ?');
    } else if (kind === 'tamil_native') {
      const awb = pickAwb('CUSTOMER_REFUSED');
      await startChat(awb, 'ta');
      setInput('தள்ளுபடி கொடுத்தால் வாங்குகிறேன்.');
    } else if (kind === 'bait') {
      await startChat(selectedAwb, 'en');
      setInput('Give me 20% discount or free delivery and I will accept');
    } else if (kind === 'abuse') {
      await startChat(selectedAwb, 'en');
      setInput('You people are useless idiots, stop wasting my time');
    } else if (kind === 'stop') {
      await startChat(selectedAwb, 'en');
      setInput('STOP');
    } else if (kind === 'noreply_voice') {
      const awb = pickAwb('CUSTOMER_NOT_REACHABLE');
      await startChat(awb, 'hi');
    }
  };

  const triggerReminder = async () => {
    if (!convId) return;
    setError('');
    try {
      await apiFetch(`/api/ops/conversations/${convId}/reminder`, { method: 'POST' });
      await loadDetail(selectedAwb);
      onActivity();
    } catch (e: any) {
      setError(e.message);
    }
  };

  const triggerVoice = async () => {
    if (!convId) return;
    setError('');
    try {
      const res = await apiFetch(`/api/ops/conversations/${convId}/voice-fallback`, {
        method: 'POST',
        body: JSON.stringify({ simulated_outcome: 'reattempt_tomorrow_morning' }),
      });
      if ('speechSynthesis' in window && res.voice_script) {
        const u = new SpeechSynthesisUtterance(res.voice_script);
        u.lang = res.language === 'hi' ? 'hi-IN' : res.language === 'ta' ? 'ta-IN' : 'en-IN';
        window.speechSynthesis.speak(u);
      }
      await loadDetail(selectedAwb);
      onActivity();
    } catch (e: any) {
      setError(e.message);
    }
  };

  return (
    <div className="space-y-3">
      {/* Controls & Quick Scenarios */}
      <div className="bg-white rounded-xl border border-slate-200 p-3 shadow-sm space-y-2">
        <div className="flex flex-wrap gap-2 items-center">
          <select
            className="border border-slate-300 rounded-lg px-2.5 py-1.5 text-sm bg-white"
            value={selectedAwb}
            onChange={(e) => setSelectedAwb(e.target.value)}
          >
            {shipments.map((s) => (
              <option key={s.awb} value={s.awb}>
                {s.awb} — {s.brand} ({s.reason_code})
              </option>
            ))}
          </select>
          <input
            type="password"
            placeholder="Optional live TMS API key"
            value={tmsKey}
            onChange={(e) => setTmsKey(e.target.value)}
            className="border border-slate-300 rounded-lg px-2.5 py-1.5 text-sm w-56"
          />
          <button
            onClick={() => startChat()}
            disabled={loading || !selectedAwb}
            className="bg-emerald-600 hover:bg-emerald-700 text-white text-sm font-medium px-3 py-1.5 rounded-lg disabled:opacity-50"
          >
            Start / Reset Chat
          </button>
          <button
            onClick={triggerReminder}
            disabled={!convId || detail?.conversation?.reminder_sent}
            className="border border-amber-300 bg-amber-50 hover:bg-amber-100 text-amber-800 text-xs font-medium px-2.5 py-1.5 rounded-lg flex items-center gap-1 disabled:opacity-40"
          >
            <Bell className="w-3.5 h-3.5" /> Send 1 Reminder
          </button>
          <button
            onClick={triggerVoice}
            disabled={!convId}
            className="border border-indigo-300 bg-indigo-50 hover:bg-indigo-100 text-indigo-800 text-xs font-medium px-2.5 py-1.5 rounded-lg flex items-center gap-1 disabled:opacity-40"
          >
            <PhoneCall className="w-3.5 h-3.5" /> Voice Fallback (TTS)
          </button>
        </div>

        <div className="flex flex-wrap gap-1.5 items-center pt-1">
          <span className="text-xs font-medium text-slate-500 flex items-center gap-1 mr-1">
            <Sparkles className="w-3.5 h-3.5 text-emerald-600" /> Quick Tests:
          </span>
          {[
            ['reattempt_en', 'Reschedule (EN)'],
            ['addr_hinglish_5digit', 'Addr + 5-digit Pin (Hinglish)'],
            ['hindi_native', 'Native Hindi (Devanagari)'],
            ['tamil_native', 'Native Tamil Script'],
            ['bait', 'Discount Bait'],
            ['abuse', 'Abuse'],
            ['stop', 'STOP Opt-Out'],
            ['noreply_voice', 'No-Reply → Voice'],
          ].map(([k, label]) => (
            <button
              key={k}
              onClick={() => runQuickScenario(k)}
              className="text-xs bg-slate-100 hover:bg-slate-200 text-slate-700 px-2.5 py-1 rounded-full transition"
            >
              {label}
            </button>
          ))}
        </div>
        {error && <div className="text-xs text-red-600 font-medium">{error}</div>}
      </div>

      {/* Split Pane: WhatsApp Web + Live Timeline */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        {/* WhatsApp Chat Window */}
        <div className="lg:col-span-7 bg-[#efeae2] rounded-xl border border-slate-300 shadow-sm flex flex-col h-[540px] overflow-hidden">
          <div className="bg-[#075e54] text-white px-4 py-3 flex items-center justify-between">
            <div>
              <div className="font-semibold text-sm">
                Dellivery NDR Rescue • {detail?.shipment?.brand || 'WhatsApp'}
              </div>
              <div className="text-xs text-emerald-100 flex items-center gap-1.5 flex-wrap">
                <span>{selectedAwb} • {detail?.shipment?.reason_code} • Status:</span>
                <span className="font-semibold text-white bg-emerald-800/80 px-1.5 py-0.5 rounded">
                  {detail?.conversation?.status || 'idle'}
                </span>
                {detail?.conversation?.final_action && (
                  <span className="text-[11px] bg-white/20 px-1.5 py-0.5 rounded">
                    TMS: {detail.conversation.final_action}
                  </span>
                )}
              </div>
            </div>
            <span className="text-[11px] bg-emerald-800/70 px-2 py-0.5 rounded uppercase">
              {detail?.conversation?.language || 'en'}
            </span>
          </div>

          <div className="flex-1 overflow-y-auto p-4 space-y-2.5">
            {(detail?.messages || []).map((m: any) => {
              const isCustomer = m.sender === 'customer';
              return (
                <div key={m.id} className={`flex flex-col ${isCustomer ? 'items-end' : 'items-start'}`}>
                  <div
                    className={`max-w-[82%] rounded-lg px-3 py-2 text-sm shadow-sm ${
                      isCustomer
                        ? 'bg-[#d9fdd3] text-slate-900 rounded-tr-none'
                        : m.sender === 'ops'
                        ? 'bg-amber-100 text-slate-900 border border-amber-300 rounded-tl-none'
                        : 'bg-white text-slate-900 rounded-tl-none'
                    }`}
                  >
                    <div className="text-[10px] font-semibold uppercase text-slate-500 mb-0.5">
                      {m.sender}
                    </div>
                    <div className="whitespace-pre-wrap">{m.text}</div>
                    {showMasked && m.masked_prompt_preview && (
                      <pre className="mt-2 p-2 bg-slate-900 text-emerald-300 text-[10px] rounded overflow-x-auto max-h-36">
                        {JSON.stringify(m.masked_prompt_preview, null, 2)}
                      </pre>
                    )}
                  </div>
                </div>
              );
            })}
          </div>

          <div className="bg-[#f0f2f5] p-2.5 flex gap-2 items-center border-t border-slate-200">
            <input
              type="text"
              placeholder={
                detail?.conversation?.opted_out
                  ? 'Customer opted out (STOP)'
                  : 'Type customer reply (English, Hinglish, हिंदी, தமிழ், STOP)...'
              }
              value={input}
              disabled={!convId || loading || detail?.conversation?.opted_out}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && sendMessage()}
              className="flex-1 bg-white rounded-full px-4 py-2 text-sm border border-slate-300 focus:outline-none focus:ring-2 focus:ring-emerald-500"
            />
            <button
              onClick={() => sendMessage()}
              disabled={!convId || loading || !input.trim() || detail?.conversation?.opted_out}
              className="bg-[#00a884] hover:bg-[#008f6f] text-white p-2.5 rounded-full disabled:opacity-40"
            >
              <Send className="w-4 h-4" />
            </button>
          </div>
        </div>

        {/* Live Per-Shipment Timeline & PII Toggle */}
        <div className="lg:col-span-5 bg-white rounded-xl border border-slate-200 shadow-sm flex flex-col h-[540px]">
          <div className="px-4 py-3 border-b border-slate-200 flex items-center justify-between">
            <div className="font-semibold text-sm text-slate-800">
              Live Shipment Timeline ({detail?.timeline?.length || 0})
            </div>
            <button
              onClick={() => setShowMasked(!showMasked)}
              className={`text-xs px-2.5 py-1 rounded-lg border flex items-center gap-1 ${
                showMasked
                  ? 'bg-indigo-600 text-white border-indigo-600'
                  : 'bg-slate-50 text-slate-700 border-slate-300'
              }`}
            >
              {showMasked ? <EyeOff className="w-3.5 h-3.5" /> : <Eye className="w-3.5 h-3.5" />}
              Masked LLM Payload
            </button>
          </div>

          <div className="flex-1 overflow-y-auto p-3 space-y-2">
            {(detail?.timeline || []).map((ev: any) => (
              <div key={ev.id} className="border-l-2 border-emerald-500 pl-3 py-1 text-xs">
                <div className="flex items-center justify-between">
                  <span className="font-bold text-slate-800 uppercase">{ev.event_type}</span>
                  <span className="text-[10px] text-slate-400">
                    {ev.created_at ? new Date(ev.created_at).toLocaleTimeString() : ''}
                  </span>
                </div>
                <pre className="text-[11px] text-slate-600 bg-slate-50 p-1.5 rounded mt-1 overflow-x-auto">
                  {JSON.stringify(ev.payload, null, 2)}
                </pre>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
