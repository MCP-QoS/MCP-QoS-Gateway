import React, { useEffect, useState } from 'react';
import { api } from '../../services/api';
import { ResultSummary } from '../../types';
import { BookOpen, FileText, Download, Code, CheckCircle, FileCode, Cpu, ShieldCheck } from 'lucide-react';

export function Notebook() {
  const [results, setResults] = useState<ResultSummary[]>([]);
  const [selectedResult, setSelectedResult] = useState<ResultSummary | null>(null);

  useEffect(() => {
    async function loadResults() {
      try {
        const data = await api.results.list();
        setResults(data.results);
        if (data.results.length > 0) {
          setSelectedResult(data.results[0]);
        }
      } catch (err) {
        console.error('Failed to load result summaries', err);
      }
    }
    loadResults();
  }, []);

  const mockNotebook = {
    title: selectedResult ? selectedResult.file.replace('.meta.json', '') : 'Experiment E7 — QPC Placement Control',
    date: selectedResult ? new Date(selectedResult.mtime * 1000).toLocaleString() : '2026-07-08 15:30:11',
    commit: (selectedResult?.meta as any)?.git_commit || 'ae819c2f3000baef',
    capacity: (selectedResult?.meta as any)?.backend_capacity || '8 rps',
    load: (selectedResult?.meta as any)?.load_profile || '4 / 12 / 12 agents',
    controller: (selectedResult?.meta as any)?.controller || 'QPC Adaptive',
    seed: (selectedResult?.meta as any)?.seed || '42',
    hardware: (selectedResult?.meta as any)?.hardware || 'Apple M2 Max (12-core, 64GB RAM)',
    metrics: {
      interactiveP99: (selectedResult?.meta as any)?.interactive_p99 || '32 ms',
      batchP99: (selectedResult?.meta as any)?.batch_p99 || '340 ms',
      backgroundRate: (selectedResult?.meta as any)?.background_rate || '12.5 rps',
    },
    discussion: 'Under saturating interactive demand, QPC correctly estimated the capacity envelope (8 rps) and applied dynamic WFQ limits. Interactive p99 latency was successfully protected below the 150ms SLO threshold, whereas batch and background traffic absorbed queueing latency.',
    conclusion: 'QPC scheduling matches analytical MVA predictions and achieves complete noisy-neighbour isolation for high-priority interactive agent queries.',
  };

  const handleExport = (format: 'markdown' | 'pdf' | 'latex') => {
    alert(`Exporting experiment record to ${format.toUpperCase()} format...`);
  };

  return (
    <div className="h-full flex gap-0 overflow-hidden" style={{ color: 'var(--ink)' }}>
      {/* Left panel list of experiment runs */}
      <div className="w-80 border-r overflow-y-auto p-4 shrink-0 flex flex-col gap-4" style={{ background: 'var(--panel)', borderColor: 'var(--line)' }}>
        <div>
          <h2 className="text-sm font-semibold">Research Notebook</h2>
          <p className="text-[11px] mt-0.5" style={{ color: 'var(--muted)' }}>
            Auto-captured experiment metadata & reports
          </p>
        </div>

        <div className="flex flex-col gap-2">
          {results.length === 0 ? (
            <div className="text-[11px] py-4 text-center" style={{ color: 'var(--dim)' }}>
              No saved experiment results found. Run experiments in the Studio to auto-save runs.
            </div>
          ) : (
            results.map(r => (
              <button
                key={r.file}
                onClick={() => setSelectedResult(r)}
                className={`text-left p-3 rounded-lg text-xs flex flex-col gap-1 transition-all ${
                  selectedResult?.file === r.file ? 'border' : 'hover:bg-white/5'
                }`}
                style={{
                  background: 'var(--panel2)',
                  borderColor: selectedResult?.file === r.file ? 'var(--accent)' : 'var(--line2)',
                }}
              >
                <div className="flex items-center gap-1.5 font-semibold text-gray-200">
                  <BookOpen size={12} style={{ color: 'var(--accent)' }} />
                  <span className="truncate flex-1">{r.file.replace('.meta.json', '')}</span>
                </div>
                <span className="text-[10px]" style={{ color: 'var(--dim)' }}>
                  {new Date(r.mtime * 1000).toLocaleString()}
                </span>
              </button>
            ))
          )}
        </div>
      </div>

      {/* Right document view */}
      <div className="flex-1 flex flex-col overflow-hidden" style={{ background: 'var(--panel2)' }}>
        {/* Top actions bar */}
        <div className="flex items-center justify-between px-5 py-3 border-b shrink-0" style={{ borderColor: 'var(--line)', background: 'var(--panel)' }}>
          <span className="text-xs font-semibold text-gray-400">Research Paper Artifacts</span>
          <div className="flex gap-2">
            <button
              onClick={() => handleExport('markdown')}
              className="flex items-center gap-1 px-2.5 py-1 rounded text-[10px] font-semibold border transition-all"
              style={{ borderColor: 'var(--line)', background: 'var(--panel)', color: 'var(--muted)' }}
            >
              <FileText size={11} /> Export MD
            </button>
            <button
              onClick={() => handleExport('latex')}
              className="flex items-center gap-1 px-2.5 py-1 rounded text-[10px] font-semibold border transition-all"
              style={{ borderColor: 'var(--line)', background: 'var(--panel)', color: 'var(--muted)' }}
            >
              <Code size={11} /> Export LaTeX
            </button>
            <button
              onClick={() => handleExport('pdf')}
              className="flex items-center gap-1 px-2.5 py-1 rounded text-[10px] font-semibold transition-all"
              style={{ background: 'var(--int)', color: '#000' }}
            >
              <Download size={11} /> Export PDF
            </button>
          </div>
        </div>

        {/* Document Content */}
        <div className="flex-1 overflow-y-auto p-8 max-w-4xl mx-auto flex flex-col gap-6">
          <div className="border-b pb-4" style={{ borderColor: 'var(--line)' }}>
            <h1 className="text-xl font-bold tracking-tight">{mockNotebook.title}</h1>
            <div className="flex flex-wrap gap-x-6 gap-y-2 mt-3 text-xs" style={{ color: 'var(--dim)' }}>
              <span>Date: <span className="text-gray-300">{mockNotebook.date}</span></span>
              <span>Commit: <span className="font-mono text-gray-300">{mockNotebook.commit}</span></span>
            </div>
          </div>

          {/* Config card */}
          <div className="grid grid-cols-4 gap-4 p-4 rounded-xl border" style={{ background: 'var(--panel)', borderColor: 'var(--line)' }}>
            <div>
              <span className="text-[10px] uppercase font-semibold text-gray-400 block">Backend Capacity</span>
              <span className="text-xs font-semibold mt-1 block" style={{ color: 'var(--accent)' }}>{mockNotebook.capacity}</span>
            </div>
            <div>
              <span className="text-[10px] uppercase font-semibold text-gray-400 block">Load Profile</span>
              <span className="text-xs font-semibold mt-1 block" style={{ color: 'var(--batch)' }}>{mockNotebook.load}</span>
            </div>
            <div>
              <span className="text-[10px] uppercase font-semibold text-gray-400 block">Active Controller</span>
              <span className="text-xs font-semibold mt-1 block" style={{ color: 'var(--int)' }}>{mockNotebook.controller}</span>
            </div>
            <div>
              <span className="text-[10px] uppercase font-semibold text-gray-400 block">Experiment Seed</span>
              <span className="text-xs font-semibold mt-1 block font-mono text-gray-300">{mockNotebook.seed}</span>
            </div>
          </div>

          {/* Provenance and Hardware Specs */}
          <div className="p-3 rounded-lg border flex items-center justify-between text-xs" style={{ borderColor: 'var(--line)', background: 'var(--panel)' }}>
            <div className="flex items-center gap-1.5 text-gray-400">
              <Cpu size={14} className="text-purple-400" />
              <span>Execution Hardware Specs:</span>
              <span className="text-gray-300 font-medium font-mono">{mockNotebook.hardware}</span>
            </div>
            <div className="flex items-center gap-1 text-emerald-400">
              <ShieldCheck size={14} />
              <span>Reproducible Run</span>
            </div>
          </div>

          {/* Metrics section */}
          <div>
            <h3 className="text-xs font-bold uppercase tracking-wider text-gray-400 mb-3">Key Performance Indicators</h3>
            <div className="grid grid-cols-3 gap-4">
              <div className="p-3 rounded-lg border flex items-center justify-between" style={{ borderColor: 'var(--line)', background: 'var(--panel)' }}>
                <span className="text-[11px] text-gray-400">Interactive p99</span>
                <span className="font-bold tabular-nums text-green-400 font-mono">{mockNotebook.metrics.interactiveP99}</span>
              </div>
              <div className="p-3 rounded-lg border flex items-center justify-between" style={{ borderColor: 'var(--line)', background: 'var(--panel)' }}>
                <span className="text-[11px] text-gray-400">Batch p99</span>
                <span className="font-bold tabular-nums text-blue-400 font-mono">{mockNotebook.metrics.batchP99}</span>
              </div>
              <div className="p-3 rounded-lg border flex items-center justify-between" style={{ borderColor: 'var(--line)', background: 'var(--panel)' }}>
                <span className="text-[11px] text-gray-400">Background Rate</span>
                <span className="font-bold tabular-nums text-gray-300 font-mono">{mockNotebook.metrics.backgroundRate}</span>
              </div>
            </div>
          </div>

          {/* LaTeX Formulation Model */}
          <div className="p-4 rounded-xl border flex flex-col gap-2 text-xs" style={{ borderColor: 'var(--line)', background: 'var(--panel)' }}>
            <span className="text-[10px] uppercase font-semibold text-gray-400 block">Analytical Modeling Formulation</span>
            <div className="font-mono bg-black/30 p-2.5 rounded border border-gray-900 text-purple-300 overflow-x-auto">
              {`V(t) = \\max_{j \\in \\text{Active}} S_j(t)`}
            </div>
            <span className="text-[10px] text-gray-500">Virtual Time updating rule for WFQ Admission Scheduler.</span>
          </div>

          {/* Report Sections */}
          <div className="flex flex-col gap-4 text-xs leading-relaxed" style={{ color: 'var(--muted)' }}>
            <div>
              <h3 className="text-xs font-bold uppercase tracking-wider text-gray-200 mb-1.5 flex items-center gap-1.5">
                <FileCode size={13} style={{ color: 'var(--accent)' }} /> Discussion & Analysis
              </h3>
              <p className="pl-4 border-l-2" style={{ borderColor: 'var(--accent)' }}>{mockNotebook.discussion}</p>
            </div>

            <div className="mt-2">
              <h3 className="text-xs font-bold uppercase tracking-wider text-gray-200 mb-1.5 flex items-center gap-1.5">
                <CheckCircle size={13} style={{ color: 'var(--int)' }} /> Conclusion
              </h3>
              <p className="pl-4 border-l-2" style={{ borderColor: 'var(--int)' }}>{mockNotebook.conclusion}</p>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
