import { useState } from 'react';
import { MessageSquare, LayoutDashboard, Settings2, BarChart3, Truck } from 'lucide-react';
import { MetricsBar } from './components/MetricsBar';
import { WhatsAppChat } from './components/WhatsAppChat';
import { OpsConsole } from './components/OpsConsole';
import { BrandConfig } from './components/BrandConfig';
import { EvalSummary } from './components/EvalSummary';

type Tab = 'whatsapp' | 'ops' | 'brands' | 'eval';

export default function App() {
  const [tab, setTab] = useState<Tab>('whatsapp');
  const [refreshKey, setRefreshKey] = useState(0);

  const bump = () => setRefreshKey((k) => k + 1);

  const tabs: { id: Tab; label: string; icon: any }[] = [
    { id: 'whatsapp', label: 'WhatsApp Simulator', icon: MessageSquare },
    { id: 'ops', label: 'Ops Console', icon: LayoutDashboard },
    { id: 'brands', label: 'Brand Config', icon: Settings2 },
    { id: 'eval', label: 'Eval Benchmark (300)', icon: BarChart3 },
  ];

  return (
    <div className="min-h-screen bg-slate-50">
      <header className="bg-slate-900 text-white border-b border-slate-800">
        <div className="max-w-7xl mx-auto px-4 py-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div className="bg-emerald-500 p-1.5 rounded-lg">
              <Truck className="w-5 h-5 text-slate-950" />
            </div>
            <div>
              <h1 className="font-bold text-base leading-tight">Dellivery NDR Rescue</h1>
              <p className="text-[11px] text-slate-400">
                Multilingual AI Agent • Resilient TMS • Gurugram Ops Console
              </p>
            </div>
          </div>

          <nav className="flex gap-1.5 flex-wrap">
            {tabs.map((t) => {
              const Icon = t.icon;
              const active = tab === t.id;
              return (
                <button
                  key={t.id}
                  onClick={() => setTab(t.id)}
                  className={`px-3 py-1.5 rounded-lg text-xs font-medium flex items-center gap-1.5 transition ${
                    active
                      ? 'bg-emerald-500 text-slate-950'
                      : 'text-slate-300 hover:bg-slate-800'
                  }`}
                >
                  <Icon className="w-3.5 h-3.5" />
                  {t.label}
                </button>
              );
            })}
          </nav>
        </div>
      </header>

      <main className="max-w-7xl mx-auto px-4 py-4">
        <MetricsBar refreshKey={refreshKey} />
        {tab === 'whatsapp' && <WhatsAppChat onActivity={bump} />}
        {tab === 'ops' && <OpsConsole onActivity={bump} />}
        {tab === 'brands' && <BrandConfig />}
        {tab === 'eval' && <EvalSummary />}
      </main>
    </div>
  );
}
