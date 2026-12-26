import { useEffect, useState } from 'react';
import { apiFetch } from '../api';
import { IndianRupee, CheckCircle2, Clock, Users, ShieldCheck } from 'lucide-react';

export interface Metrics {
  total_contacted: number;
  resolved_count: number;
  rescued_count: number;
  rescued_pct: number;
  avg_ttr_minutes: number;
  median_ttr_minutes: number;
  estimated_inr_saved_min: number;
  estimated_inr_saved_max: number;
  avg_llm_cost_inr_per_rescue: number;
}

export function MetricsBar({ refreshKey }: { refreshKey: number }) {
  const [m, setM] = useState<Metrics | null>(null);

  useEffect(() => {
    apiFetch<Metrics>('/api/ops/metrics').then(setM).catch(() => {});
  }, [refreshKey]);

  if (!m) return null;

  const cards = [
    { label: 'Contacted', value: m.total_contacted, sub: `${m.resolved_count} resolved`, icon: Users, color: 'text-blue-600' },
    { label: 'Rescued', value: `${m.rescued_count} (${m.rescued_pct}%)`, sub: 'Reattempt / Addr / Prepaid', icon: CheckCircle2, color: 'text-emerald-600' },
    { label: 'Median TTR', value: `${m.median_ttr_minutes}m`, sub: `Avg ${m.avg_ttr_minutes}m (Target <120m)`, icon: Clock, color: 'text-amber-600' },
    { label: 'Est. ₹ Saved', value: `₹${m.estimated_inr_saved_min.toLocaleString()}–₹${m.estimated_inr_saved_max.toLocaleString()}`, sub: '₹150–₹200 per RTO avoided', icon: IndianRupee, color: 'text-emerald-700' },
    { label: 'LLM Cost / Rescue', value: `₹${m.avg_llm_cost_inr_per_rescue.toFixed(4)}`, sub: 'Target < ₹10 / rescue', icon: ShieldCheck, color: 'text-indigo-600' },
  ];

  return (
    <div className="grid grid-cols-2 md:grid-cols-5 gap-3 mb-4">
      {cards.map((c) => {
        const Icon = c.icon;
        return (
          <div key={c.label} className="bg-white rounded-xl border border-slate-200 p-3 shadow-sm">
            <div className="flex items-center justify-between text-xs font-medium text-slate-500">
              <span>{c.label}</span>
              <Icon className={`w-4 h-4 ${c.color}`} />
            </div>
            <div className="text-lg font-bold text-slate-900 mt-1">{c.value}</div>
            <div className="text-[11px] text-slate-500 mt-0.5">{c.sub}</div>
          </div>
        );
      })}
    </div>
  );
}
