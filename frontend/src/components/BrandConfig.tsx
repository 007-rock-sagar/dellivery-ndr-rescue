import { useEffect, useState } from 'react';
import { apiFetch } from '../api';
import { Save } from 'lucide-react';

export function BrandConfig() {
  const [brands, setBrands] = useState<any[]>([]);
  const [savedBrand, setSavedBrand] = useState('');

  const load = async () => {
    const res = await apiFetch('/api/ops/brand-configs');
    setBrands(res.items || []);
  };

  useEffect(() => {
    load();
  }, []);

  const updateField = (idx: number, field: string, value: any) => {
    setBrands((prev) => prev.map((b, i) => (i === idx ? { ...b, [field]: value } : b)));
  };

  const toggleItem = (idx: number, field: 'allowed_actions' | 'allowed_languages', val: string) => {
    setBrands((prev) =>
      prev.map((b, i) => {
        if (i !== idx) return b;
        const list: string[] = b[field] || [];
        const next = list.includes(val) ? list.filter((x) => x !== val) : [...list, val];
        return { ...b, [field]: next };
      })
    );
  };

  const saveBrand = async (b: any) => {
    await apiFetch(`/api/ops/brand-configs/${encodeURIComponent(b.brand)}`, {
      method: 'PUT',
      body: JSON.stringify({
        tone: b.tone,
        allowed_actions: b.allowed_actions,
        allowed_languages: b.allowed_languages,
        allow_cod_to_prepaid: b.allow_cod_to_prepaid,
      }),
    });
    setSavedBrand(b.brand);
    setTimeout(() => setSavedBrand(''), 2000);
  };

  return (
    <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
      {brands.map((b, idx) => (
        <div key={b.brand} className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="font-bold text-slate-900">{b.brand}</h3>
            <button
              onClick={() => saveBrand(b)}
              className="bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-medium px-3 py-1.5 rounded-lg flex items-center gap-1"
            >
              <Save className="w-3.5 h-3.5" />
              {savedBrand === b.brand ? 'Saved!' : 'Save'}
            </button>
          </div>

          <div>
            <label className="text-xs font-medium text-slate-500">Agent Tone</label>
            <input
              type="text"
              value={b.tone}
              onChange={(e) => updateField(idx, 'tone', e.target.value)}
              className="w-full mt-1 border border-slate-300 rounded-lg px-2.5 py-1.5 text-sm"
            />
          </div>

          <div className="flex flex-wrap gap-3 items-center text-xs">
            <span className="font-medium text-slate-500">Actions:</span>
            {['reattempt', 'address_update', 'prepaid', 'rto'].map((act) => (
              <label key={act} className="flex items-center gap-1 cursor-pointer">
                <input
                  type="checkbox"
                  checked={(b.allowed_actions || []).includes(act)}
                  onChange={() => toggleItem(idx, 'allowed_actions', act)}
                />
                {act}
              </label>
            ))}
          </div>

          <div className="flex flex-wrap gap-3 items-center text-xs">
            <span className="font-medium text-slate-500">Languages:</span>
            {['en', 'hinglish', 'hi', 'ta'].map((lang) => (
              <label key={lang} className="flex items-center gap-1 cursor-pointer">
                <input
                  type="checkbox"
                  checked={(b.allowed_languages || []).includes(lang)}
                  onChange={() => toggleItem(idx, 'allowed_languages', lang)}
                />
                {lang}
              </label>
            ))}
          </div>

          <label className="flex items-center gap-2 text-xs font-medium text-slate-700 cursor-pointer">
            <input
              type="checkbox"
              checked={b.allow_cod_to_prepaid}
              onChange={(e) => updateField(idx, 'allow_cod_to_prepaid', e.target.checked)}
            />
            Allow COD → Prepaid Switch
          </label>
        </div>
      ))}
    </div>
  );
}
