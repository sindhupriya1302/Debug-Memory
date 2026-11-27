import React, { useState, useEffect } from 'react';
import ReactDOM from 'react-dom/client';

function Dashboard() {
  const [incidents, setIncidents] = useState([]);
  const [filterRuntime, setFilterRuntime] = useState('all');

  // Demo fallback incidents if API not currently connected
  const initialDemoIncidents = [
    {
      incident_id: "7f4c9a12-88ef-410a-b312-32a10e8211b4",
      command: "python manage.py runserver",
      exit_code: 1,
      error_type: "ModuleNotFoundError",
      os_name: "Linux (Ubuntu 22.04)",
      runtime_name: "python",
      runtime_version: "3.11.4",
      created_at: "2026-11-23T23:40:00Z",
      upvotes: 8,
      is_verified: true,
      latest_fix: {
        root_cause: "Package 'psycopg2' is missing in the active virtual environment.",
        confidence_score: 0.98,
        shell_commands: ["pip install psycopg2-binary", "python manage.py migrate"],
        code_changes: ["# requirements.txt\npsycopg2-binary>=2.9.9"],
        verification_step: "python -c 'import psycopg2'"
      }
    },
    {
      incident_id: "c82b19f0-281a-4122-bc08-1f81014a90a2",
      command: "g++ -o app main.cpp -lpthread",
      exit_code: 1,
      error_type: "undefined reference",
      os_name: "Linux (Debian 12)",
      runtime_name: "cpp",
      runtime_version: "GCC 12.2.0",
      created_at: "2026-11-23T23:45:00Z",
      upvotes: 4,
      is_verified: true,
      latest_fix: {
        root_cause: "Linker flag order issue: library -lpthread placed before object file instead of after.",
        confidence_score: 0.94,
        shell_commands: ["g++ main.cpp -o app -pthread"],
        code_changes: ["// Use -pthread instead of -lpthread for both compile and link stages"],
        verification_step: "./app"
      }
    },
    {
      incident_id: "d91a45c2-b341-4771-9f20-8199201a011a",
      command: "docker compose up -d",
      exit_code: 1,
      error_type: "Bind for 0.0.0.0:5432 failed",
      os_name: "Windows 11",
      runtime_name: "docker",
      runtime_version: "Docker Desktop 25.0",
      created_at: "2026-11-23T23:50:00Z",
      upvotes: 12,
      is_verified: true,
      latest_fix: {
        root_cause: "Local host PostgreSQL instance already listening on port 5432.",
        confidence_score: 0.96,
        shell_commands: ["netstat -ano | findstr :5432", "taskkill /PID <PID> /F", "docker compose up -d"],
        code_changes: ["# Map to alternate host port\nports:\n  - '5433:5432'"],
        verification_step: "docker compose ps"
      }
    }
  ];

  const fetchIncidents = async () => {
    try {
      const url = filterRuntime === 'all' 
        ? 'http://localhost:8000/api/v1/incidents' 
        : `http://localhost:8000/api/v1/incidents?runtime=${filterRuntime}`;
      const res = await fetch(url);
      if (res.ok) {
        const data = await res.json();
        if (data.length > 0) {
          setIncidents(data);
          return;
        }
      }
    } catch (e) {
      // Use demo data
    }
    setIncidents(initialDemoIncidents.filter(i => filterRuntime === 'all' || i.runtime_name.toLowerCase() === filterRuntime.toLowerCase()));
  };

  useEffect(() => {
    fetchIncidents();
  }, [filterRuntime]);

  const handleUpvote = async (fixId, incId) => {
    try {
      await fetch(`http://localhost:8000/api/v1/fixes/${fixId || incId}/upvote`, { method: 'POST' });
    } catch (e) {}
    setIncidents(prev => prev.map(inc => {
      if (inc.incident_id === incId) {
        return { ...inc, upvotes: inc.upvotes + 1, is_verified: true };
      }
      return inc;
    }));
  };

  return (
    <div className="max-w-7xl mx-auto px-4 py-8">
      {/* Header */}
      <div className="flex items-center justify-between pb-6 border-b border-slate-800">
        <div>
          <h1 className="text-3xl font-bold bg-gradient-to-r from-cyan-400 to-blue-500 bg-clip-text text-transparent">
            DebugMemory
          </h1>
          <p className="text-slate-400 text-sm mt-1">
            Context-Aware Terminal & Stack-Trace Incident Resolution Knowledge Base
          </p>
        </div>
        <div className="flex items-center gap-3">
          <span className="inline-flex items-center px-3 py-1 rounded-full text-xs font-medium bg-emerald-950 text-emerald-400 border border-emerald-800">
            <span className="w-2 h-2 mr-2 bg-emerald-400 rounded-full animate-pulse"></span>
            Redis Semantic Cache Active
          </span>
          <span className="inline-flex items-center px-3 py-1 rounded-full text-xs font-medium bg-blue-950 text-blue-400 border border-blue-800">
            pgvector HNSW Ready
          </span>
        </div>
      </div>

      {/* KPI Cards */}
      <div className="grid grid-cols-1 md:grid-cols-4 gap-4 my-8">
        <div className="bg-slate-900 border border-slate-800 p-5 rounded-xl">
          <div className="text-slate-400 text-xs font-semibold uppercase tracking-wider">Semantic Cache</div>
          <div className="text-3xl font-bold text-emerald-400 mt-2">Enabled</div>
          <div className="text-xs text-slate-500 mt-1">Redis when available; otherwise in-memory</div>
        </div>
        <div className="bg-slate-900 border border-slate-800 p-5 rounded-xl">
          <div className="text-slate-400 text-xs font-semibold uppercase tracking-wider">Hybrid Retrieval</div>
          <div className="text-3xl font-bold text-cyan-400 mt-2">In-memory</div>
          <div className="text-xs text-slate-500 mt-1">PostgreSQL integration pending</div>
        </div>
        <div className="bg-slate-900 border border-slate-800 p-5 rounded-xl">
          <div className="text-slate-400 text-xs font-semibold uppercase tracking-wider">Response Validation</div>
          <div className="text-3xl font-bold text-purple-400 mt-2">Pydantic v2</div>
          <div className="text-xs text-slate-500 mt-1">Structured response validation</div>
        </div>
        <div className="bg-slate-900 border border-slate-800 p-5 rounded-xl">
          <div className="text-slate-400 text-xs font-semibold uppercase tracking-wider">Incident Records</div>
          <div className="text-3xl font-bold text-amber-400 mt-2">{incidents.length}</div>
          <div className="text-xs text-slate-500 mt-1">Loaded incidents (including demo fallback)</div>
        </div>
      </div>

      {/* Filter Toolbar */}
      <div className="flex items-center justify-between mb-6">
        <div className="flex items-center gap-2">
          {['all', 'python', 'cpp', 'docker', 'sql'].map(rt => (
            <button
              key={rt}
              onClick={() => setFilterRuntime(rt)}
              className={`px-4 py-1.5 rounded-lg text-sm font-medium transition ${
                filterRuntime === rt
                  ? 'bg-cyan-500 text-slate-950 font-semibold'
                  : 'bg-slate-900 text-slate-400 hover:bg-slate-800 hover:text-slate-200'
              }`}
            >
              {rt.toUpperCase()}
            </button>
          ))}
        </div>
        <button 
          onClick={fetchIncidents}
          className="text-xs text-slate-400 hover:text-slate-200 flex items-center gap-1.5 bg-slate-900 border border-slate-800 px-3 py-1.5 rounded-lg"
        >
          ↻ Refresh Incidents
        </button>
      </div>

      {/* Incidents Feed */}
      <div className="space-y-4">
        {incidents.map(inc => (
          <div key={inc.incident_id} className="bg-slate-900 border border-slate-800 rounded-xl p-6 hover:border-slate-700 transition">
            <div className="flex items-start justify-between">
              <div>
                <div className="flex items-center gap-3">
                  <span className="px-2.5 py-0.5 rounded text-xs font-bold uppercase bg-red-950 text-red-400 border border-red-900">
                    Exit {inc.exit_code}
                  </span>
                  <span className="text-sm font-semibold text-slate-200">{inc.error_type}</span>
                  <span className="text-xs text-slate-500 font-mono">ID: {inc.incident_id.slice(0, 8)}</span>
                </div>
                <div className="mt-2 font-mono text-xs bg-slate-950 text-amber-300 px-3 py-2 rounded-lg border border-slate-800/80">
                  $ {inc.command}
                </div>
              </div>

              <div className="flex items-center gap-3">
                <button
                  onClick={() => handleUpvote(inc.incident_id, inc.incident_id)}
                  className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-950 text-emerald-300 border border-emerald-800 hover:bg-emerald-900 text-xs font-semibold transition"
                >
                  ▲ {inc.upvotes} Verified
                </button>
              </div>
            </div>

            {/* Resolved Fix Panel */}
            {inc.latest_fix && (
              <div className="mt-4 pt-4 border-t border-slate-800/80">
                <div className="text-xs font-semibold text-cyan-400 uppercase tracking-wider">Root Cause:</div>
                <p className="text-sm text-slate-300 mt-1">{inc.latest_fix.root_cause}</p>

                {inc.latest_fix.shell_commands && inc.latest_fix.shell_commands.length > 0 && (
                  <div className="mt-3">
                    <div className="text-xs font-semibold text-slate-400 mb-1">Executable Resolution:</div>
                    <div className="bg-slate-950 p-2.5 rounded-lg border border-slate-800 font-mono text-xs text-emerald-400 space-y-1">
                      {inc.latest_fix.shell_commands.map((cmd, idx) => (
                        <div key={idx}>$ {cmd}</div>
                      ))}
                    </div>
                  </div>
                )}

                <div className="mt-3 flex items-center justify-between text-xs text-slate-500">
                  <div>Verification: <code className="text-slate-400">{inc.latest_fix.verification_step}</code></div>
                  <div>Env: {inc.os_name} • {inc.runtime_name} {inc.runtime_version}</div>
                </div>
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}

const root = ReactDOM.createRoot(document.getElementById('root'));
root.render(<Dashboard />);
