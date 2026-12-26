import { useEffect, useState } from 'react';
import { apiFetch } from '../api';
import { Search, UserCheck, PhoneCall, Send, ShieldAlert } from 'lucide-react';

export function OpsConsole({ onActivity }: { onActivity: () => void }) {
  const [items, setItems] = useState<any[]>([]);
  const [selectedAwb, setSelectedAwb] = useState<string | null>(null);
  const [detail, setDetail] = useState<any>(null);
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [reasonFilter, setReasonFilter] = useState('');
  const [opsReply, setOpsReply] = useState('');
  const [voiceScript, setVoiceScript] = useState('');
  const [msg, setMsg] = useState('');

  const loadList = async () => {
    const params = new URLSearchParams();
    if (search) params.set('q', search);
    if (statusFilter) params.set('status', statusFilter);
    if (reasonFilter) params.set('reason_code', reasonFilter);
    const res = await apiFetch(`/api/ops/shipments?${params.toString()}`);
    setItems(res.items || []);
    if (!selectedAwb && res.items?.length) setSelectedAwb(res.items[0].awb);
  };

  const loadDetail = async (awb: string) => {
    const d = await apiFetch(`/api/ops/shipments/${awb}/detail`);
    setDetail(d);
  };

  useEffect(() => {
    loadList();
  }, [search, statusFilter, reasonFilter]);

  useEffect(() => {
    if (selectedAwb) loadDetail(selectedAwb);
  }, [selectedAwb]);

  const toggleTakeover = async () => {
    if (!detail?.conversation) return;
    await apiFetch(`/api/ops/conversations/${detail.conversation.id}/takeover`, {
      method: 'POST',
      body: JSON.stringify({ human_takeover: !detail.conversation.human_takeover }),
    });
    await loadDetail(selectedAwb!);
    await loadList();
    onActivity();
  };

  const sendOpsReply = async () => {
    if (!detail?.conversation || !opsReply.trim()) return;
    await apiFetch(`/api/ops/conversations/${detail.conversation.id}/reply`, {
      method: 'POST',
      body: JSON.stringify({ text: opsReply }),
    });
    setOpsReply('');
    await loadDetail(selectedAwb!);
    onActivity();
  };

  const manualOverride = async (action: string) => {
    if (!selectedAwb) return;
    setMsg('');
    try {
      const payload =
        action === 'address'
          ? { line1: 'Ops Verified Address', landmark: 'Main Road', city: 'Bengaluru', pincode: '560001' }
          : {};
      await apiFetch(`/api/ops/shipments/${selectedAwb}/override`, {
        method: 'POST',
        body: JSON.stringify({ action, payload }),
      });
      setMsg(`TMS override '${action}' applied.`);
      await loadDetail(selectedAwb);
      await loadList();
      onActivity();
    } catch (e: any) {
      setMsg(e.message);
    }
  };

  const runVoiceCall = async (outcome: string) => {
    if (!detail?.conversation) return;
    const res = await apiFetch(`/api/ops/conversations/${detail.conversation.id}/voice-fallback`, {
      method: 'POST',
      body: JSON.stringify({ simulated_outcome: outcome }),
    });
    setVoiceScript(res.voice_script);
    if ('speechSynthesis' in window && res.voice_script) {
      const u = new SpeechSynthesisUtterance(res.voice_script);
      u.lang = res.language === 'hi' ? 'hi-IN' : res.language === 'ta' ? 'ta-IN' : 'en-IN';
      window.speechSynthesis.speak(u);
    }
    await loadDetail(selectedAwb!);
    await loadList();
    onActivity();
  };

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
      {/* Left: Filterable Shipments Table */}
      <div className="lg:col-span-6 bg-white rounded-xl border border-slate-200 shadow-sm flex flex-col h-[600px]">
        <div className="p-3 border-b border-slate-200 flex flex-wrap gap-2">
          <div className="relative flex-1 min-w-[160px]">
            <Search className="w-4 h-4 text-slate-400 absolute left-2.5 top-2.5" />
            <input
              type="text"
              placeholder="Search AWB..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="w-full pl-8 pr-3 py-1.5 text-sm border border-slate-300 rounded-lg"
            />
          </div>
          <select
            className="border border-slate-300 rounded-lg px-2 py-1.5 text-xs"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
          >
            <option value="">All Statuses</option>
            <option value="active">Active</option>
            <option value="awaiting_confirmation">Awaiting Confirm</option>
            <option value="resolved">Resolved</option>
            <option value="opted_out">Opted Out</option>
            <option value="closed_politely">Closed Politely</option>
            <option value="handed_to_ops">Handed to Ops</option>
            <option value="uncontacted">Uncontacted</option>
          </select>
          <select
            className="border border-slate-300 rounded-lg px-2 py-1.5 text-xs"
            value={reasonFilter}
            onChange={(e) => setReasonFilter(e.target.value)}
          >
            <option value="">All Reasons</option>
            <option value="CUSTOMER_NOT_REACHABLE">Unreachable</option>
            <option value="ADDRESS_ISSUE">Address Issue</option>
            <option value="COD_NOT_READY">COD Not Ready</option>
            <option value="FUTURE_DELIVERY_REQUESTED">Future Delivery</option>
            <option value="CUSTOMER_REFUSED">Refused</option>
          </select>
        </div>

        <div className="flex-1 overflow-y-auto divide-y divide-slate-100">
          {items.map((it) => (
            <div
              key={it.awb}
              onClick={() => setSelectedAwb(it.awb)}
              className={`p-3 cursor-pointer hover:bg-slate-50 flex items-center justify-between ${
                selectedAwb === it.awb ? 'bg-emerald-50/70 border-l-4 border-emerald-600' : ''
              }`}
            >
              <div>
                <div className="font-semibold text-sm text-slate-900 flex items-center gap-2">
                  {it.awb}
                  <span className="text-[11px] font-normal text-slate-500">{it.brand}</span>
                  {it.human_takeover && (
                    <span className="text-[10px] bg-amber-100 text-amber-800 px-1.5 py-0.5 rounded font-medium">
                      TAKEOVER
                    </span>
                  )}
                </div>
                <div className="text-xs text-slate-500 mt-0.5">
                  {it.reason_code} • {it.city} ({it.pincode}) • ₹{it.cod_amount}
                </div>
              </div>
              <div className="text-right">
                <span
                  className={`text-[11px] font-medium px-2 py-0.5 rounded-full ${
                    it.conversation_status === 'resolved'
                      ? 'bg-emerald-100 text-emerald-800'
                      : it.conversation_status === 'opted_out'
                      ? 'bg-red-100 text-red-800'
                      : it.conversation_status === 'awaiting_confirmation'
                      ? 'bg-amber-100 text-amber-800'
                      : it.conversation_status === 'handed_to_ops'
                      ? 'bg-orange-100 text-orange-800'
                      : it.conversation_status === 'active'
                      ? 'bg-blue-100 text-blue-800'
                      : 'bg-slate-100 text-slate-700'
                  }`}
                >
                  {it.conversation_status}
                </span>
                <div className="text-[10px] text-slate-400 mt-1 uppercase">{it.language}</div>
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* Right: Inspector, Human Takeover, Override, Voice Fallback */}
      <div className="lg:col-span-6 bg-white rounded-xl border border-slate-200 shadow-sm flex flex-col h-[600px] overflow-hidden">
        {!detail ? (
          <div className="p-6 text-sm text-slate-500">Select a shipment to inspect.</div>
        ) : (
          <>
            <div className="p-3 border-b border-slate-200 flex flex-wrap items-center justify-between gap-2 bg-slate-50">
              <div>
                <div className="font-bold text-sm text-slate-900">
                  {detail.shipment.awb} — {detail.shipment.brand}
                </div>
                <div className="text-xs text-slate-500 flex items-center gap-1.5 flex-wrap">
                  <span>TMS: {detail.shipment.tms_status}</span>
                  {detail.conversation && (
                    <span className="px-1.5 py-0.5 rounded bg-slate-200 text-slate-800 font-medium text-[10px]">
                      {detail.conversation.status}
                    </span>
                  )}
                  <span>• Remark: {detail.shipment.courier_remark}</span>
                </div>
              </div>
              {detail.conversation && (
                <button
                  onClick={toggleTakeover}
                  className={`text-xs font-medium px-3 py-1.5 rounded-lg flex items-center gap-1.5 ${
                    detail.conversation.human_takeover
                      ? 'bg-amber-600 text-white'
                      : 'bg-white border border-slate-300 text-slate-700 hover:bg-slate-100'
                  }`}
                >
                  <UserCheck className="w-3.5 h-3.5" />
                  {detail.conversation.human_takeover ? 'Release Takeover' : 'Human Takeover'}
                </button>
              )}
            </div>

            <div className="flex-1 overflow-y-auto p-3 space-y-3">
              {/* Manual TMS Overrides */}
              <div className="flex flex-wrap gap-1.5 items-center bg-slate-50 p-2 rounded-lg border border-slate-200">
                <span className="text-xs font-semibold text-slate-600 flex items-center gap-1 mr-1">
                  <ShieldAlert className="w-3.5 h-3.5" /> TMS Override:
                </span>
                {['reattempt', 'prepaid', 'rto'].map((act) => (
                  <button
                    key={act}
                    onClick={() => manualOverride(act)}
                    className="text-xs bg-white border border-slate-300 hover:bg-slate-100 px-2.5 py-1 rounded font-medium uppercase"
                  >
                    {act}
                  </button>
                ))}
                {msg && <span className="text-xs text-emerald-700 font-medium ml-2">{msg}</span>}
              </div>

              {/* Outbound Voice Call Simulator */}
              {detail.conversation && !detail.conversation.opted_out && (
                <div className="bg-indigo-50 border border-indigo-200 rounded-lg p-2.5 space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-semibold text-indigo-900 flex items-center gap-1.5">
                      <PhoneCall className="w-3.5 h-3.5" /> Outbound Voice Call Fallback (TTS + IVR)
                    </span>
                    <div className="flex gap-1.5">
                      <button
                        onClick={() => runVoiceCall('reattempt_tomorrow_morning')}
                        className="text-[11px] bg-indigo-600 text-white px-2 py-1 rounded hover:bg-indigo-700"
                      >
                        Call & Press 1 (Reschedule)
                      </button>
                      <button
                        onClick={() => runVoiceCall('rto')}
                        className="text-[11px] bg-white border border-indigo-300 text-indigo-800 px-2 py-1 rounded"
                      >
                        Press 2 (RTO)
                      </button>
                    </div>
                  </div>
                  {voiceScript && (
                    <div className="text-xs text-indigo-950 bg-white/80 p-2 rounded border border-indigo-100">
                      <strong>IVR Audio Transcript:</strong> {voiceScript}
                    </div>
                  )}
                </div>
              )}

              {/* Messages */}
              <div className="space-y-1.5">
                <div className="text-xs font-bold text-slate-500 uppercase">Conversation</div>
                {detail.messages.map((m: any) => (
                  <div
                    key={m.id}
                    className={`p-2 rounded-lg text-xs ${
                      m.sender === 'customer'
                        ? 'bg-emerald-50 border border-emerald-200 ml-6'
                        : m.sender === 'ops'
                        ? 'bg-amber-50 border border-amber-200 mr-6'
                        : 'bg-slate-100 mr-6'
                    }`}
                  >
                    <span className="font-bold uppercase text-[10px] text-slate-500">{m.sender}: </span>
                    {m.text}
                  </div>
                ))}
              </div>

              {/* Timeline */}
              <div className="space-y-1.5">
                <div className="text-xs font-bold text-slate-500 uppercase">Audit Timeline</div>
                {detail.timeline.map((ev: any) => (
                  <div key={ev.id} className="text-[11px] border-l-2 border-slate-300 pl-2 py-0.5">
                    <span className="font-semibold text-slate-700">{ev.event_type}</span>{' '}
                    <span className="text-slate-500">{JSON.stringify(ev.payload)}</span>
                  </div>
                ))}
              </div>
            </div>

            {detail.conversation && !detail.conversation.opted_out && (
              <div className="p-2.5 border-t border-slate-200 flex gap-2 bg-slate-50">
                <input
                  type="text"
                  placeholder="Send manual Ops reply (auto-enables takeover)..."
                  value={opsReply}
                  onChange={(e) => setOpsReply(e.target.value)}
                  onKeyDown={(e) => e.key === 'Enter' && sendOpsReply()}
                  className="flex-1 text-sm border border-slate-300 rounded-lg px-3 py-1.5 bg-white"
                />
                <button
                  onClick={sendOpsReply}
                  className="bg-amber-600 hover:bg-amber-700 text-white px-3 py-1.5 rounded-lg text-sm flex items-center gap-1"
                >
                  <Send className="w-3.5 h-3.5" /> Reply
                </button>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}
