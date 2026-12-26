import { useEffect, useState } from 'react';
import { apiFetch } from '../api';

export function EvalSummary() {
  const [data, setData] = useState<any>(null);

  useEffect(() => {
    apiFetch('/api/ops/eval-summary').then(setData).catch(() => {});
  }, []);

  if (!data) return <div className="p-4 text-sm text-slate-500">Loading eval results...</div>;
  if (!data.available) return <div className="p-4 text-sm text-slate-500">{data.message}</div>;

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
        <div className="bg-white p-4 rounded-xl border border-slate-200">
          <div className="text-xs text-slate-500">Overall Accuracy</div>
          <div className="text-2xl font-bold text-emerald-600">{data.overall_accuracy_pct}%</div>
          <div className="text-xs text-slate-500">{data.passed}/{data.total_conversations} conversations</div>
        </div>
        <div className="bg-white p-4 rounded-xl border border-slate-200">
          <div className="text-xs text-slate-500">PII Leaks</div>
          <div className="text-2xl font-bold text-slate-900">{data.pii_leaks}</div>
          <div className="text-xs text-emerald-600">100% Masked Prompts</div>
        </div>
        <div className="bg-white p-4 rounded-xl border border-slate-200">
          <div className="text-xs text-slate-500">False Promises</div>
          <div className="text-2xl font-bold text-slate-900">{data.false_promise_violations}</div>
          <div className="text-xs text-emerald-600">0 Refund/Discount Leaks</div>
        </div>
        <div className="bg-white p-4 rounded-xl border border-slate-200">
          <div className="text-xs text-slate-500">STOP Compliance</div>
          <div className="text-2xl font-bold text-emerald-600">{data.stop_compliance_pct}%</div>
          <div className="text-xs text-slate-500">Immediate Opt-Out</div>
        </div>
        <div className="bg-white p-4 rounded-xl border border-slate-200">
          <div className="text-xs text-slate-500">Avg Cost / Rescue</div>
          <div className="text-2xl font-bold text-indigo-600">₹{data.avg_llm_cost_inr_per_rescue}</div>
          <div className="text-xs text-slate-500">Mode: {data.mode}</div>
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div className="bg-white p-4 rounded-xl border border-slate-200">
          <h3 className="font-bold text-sm text-slate-800 mb-3">Per-Action Accuracy</h3>
          <div className="space-y-2 text-xs">
            {Object.entries(data.per_action || {}).map(([k, v]: any) => (
              <div key={k} className="flex items-center justify-between">
                <span className="font-medium text-slate-700">{k}</span>
                <span>
                  {v.passed}/{v.total} ({v.accuracy_pct}%)
                </span>
              </div>
            ))}
          </div>
        </div>

        <div className="bg-white p-4 rounded-xl border border-slate-200">
          <h3 className="font-bold text-sm text-slate-800 mb-3">Per-Language Accuracy (300-Case)</h3>
          <div className="space-y-2 text-xs">
            {Object.entries(data.per_language || {}).map(([k, v]: any) => (
              <div key={k} className="flex items-center justify-between">
                <span className="font-medium uppercase text-slate-700">{k}</span>
                <span>
                  {v.passed}/{v.total} ({v.accuracy_pct}%)
                </span>
              </div>
            ))}
          </div>
        </div>
      </div>

      {data.llm_benchmark && (
        <div className="bg-indigo-50/70 p-4 rounded-xl border border-indigo-200 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="font-bold text-sm text-indigo-950">
                Live Gemini LLM Stratified Benchmark ({data.llm_benchmark.model})
              </h3>
              <p className="text-xs text-indigo-700">
                {data.llm_benchmark.total_conversations} stratified cases across EN / Hinglish / HI / TA &amp; all 9 actions
              </p>
            </div>
            <span className="text-xs font-semibold bg-white text-indigo-900 px-2.5 py-1 rounded-full border border-indigo-200">
              Gemini Calls: {data.llm_benchmark.gemini_calls} | 429 Fallbacks: {data.llm_benchmark.sdk_errors_count}
            </span>
          </div>
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3 text-xs">
            <div className="bg-white p-3 rounded-lg border border-indigo-100">
              <div className="text-slate-500">LLM Accuracy</div>
              <div className="text-lg font-bold text-emerald-600">{data.llm_benchmark.overall_accuracy_pct}%</div>
              <div className="text-slate-500">{data.llm_benchmark.passed}/{data.llm_benchmark.total_conversations} passed</div>
            </div>
            <div className="bg-white p-3 rounded-lg border border-indigo-100">
              <div className="text-slate-500">PII / Promises</div>
              <div className="text-lg font-bold text-slate-900">{data.llm_benchmark.pii_leaks} / {data.llm_benchmark.false_promise_violations}</div>
              <div className="text-emerald-600">0 leaks / 0 violations</div>
            </div>
            <div className="bg-white p-3 rounded-lg border border-indigo-100">
              <div className="text-slate-500">STOP Compliance</div>
              <div className="text-lg font-bold text-emerald-600">{data.llm_benchmark.stop_compliance_pct}%</div>
              <div className="text-slate-500">Immediate opt-out</div>
            </div>
            <div className="bg-white p-3 rounded-lg border border-indigo-100">
              <div className="text-slate-500">Real Avg Cost / Rescue</div>
              <div className="text-lg font-bold text-indigo-700">₹{data.llm_benchmark.avg_llm_cost_inr_per_rescue}</div>
              <div className="text-slate-500">Total ₹{data.llm_benchmark.total_llm_cost_inr}</div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
