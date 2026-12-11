import { useEffect, useRef, useState } from "react";
import { FaBookOpen, FaExternalLinkAlt } from "react-icons/fa";
import api, { API_BASE_URL } from "./api";
import TopicForm from "./components/TopicForm";
import AgentStatus from "./components/AgentStatus";
import ReportView from "./components/ReportView";

const INITIAL_AGENTS = [
  { id: "researcher", name: "Researcher", status: "pending" },
  { id: "analyst", name: "Analyst", status: "pending" },
  { id: "writer", name: "Writer", status: "pending" },
];

export default function App() {
  const [agents, setAgents] = useState(INITIAL_AGENTS);
  const [result, setResult] = useState(null);
  const [mode, setMode] = useState("");
  const [phase, setPhase] = useState("idle");
  const [error, setError] = useState("");
  const active = useRef(null);
  const loading = phase === "running" || phase === "reconnecting";

  useEffect(() => () => active.current?.abort(), []);

  async function startResearch(topic) {
    if (active.current) return;
    const controller = new AbortController();
    active.current = controller;
    setError("");
    setMode("");
    setResult(null);
    setAgents(INITIAL_AGENTS);
    setPhase("running");
    let source;
    let deadline;

    function close() {
      clearTimeout(deadline);
      source?.close();
      active.current = null;
    }

    function fail(message) {
      close();
      setPhase("failed");
      setError(message);
    }

    controller.signal.addEventListener("abort", close, { once: true });
    try {
      const { data } = await api.post("/api/research", { topic }, { signal: controller.signal, timeout: 15000 });
      if (controller.signal.aborted) return;
      setMode(data.mode);
      source = new EventSource(`${API_BASE_URL}/api/research/${data.job_id}/stream`);
      source.onopen = () => {
        clearTimeout(deadline);
        deadline = undefined;
        setPhase("running");
      };
      source.addEventListener("agent_update", (event) => {
        const update = JSON.parse(event.data);
        setAgents((items) => items.map((item) => item.id === update.id ? { ...item, status: update.status } : item));
      });
      source.addEventListener("completed", (event) => {
        setResult({ topic, report: JSON.parse(event.data).report });
        setPhase("done");
        close();
      });
      source.addEventListener("error_event", (event) => fail(JSON.parse(event.data).message));
      source.onerror = () => {
        const message = "The connection to the research session was lost. Generate the report again.";
        if (source.readyState === EventSource.CLOSED) {
          fail(message);
          return;
        }
        setPhase("reconnecting");
        deadline ??= setTimeout(() => fail(message), 20000);
      };
    } catch (err) {
      if (controller.signal.aborted) return;
      const detail = err.response?.data?.detail;
      fail(typeof detail === "string" ? detail : "Could not start research. Check that the backend is running and try again.");
    }
  }

  return (
    <main className="workspace">
      <header className="masthead">
        <div className="brand"><span className="brand-icon"><FaBookOpen /></span><h1>AI Research Assistant</h1></div>
        <a className="docs" href={`${API_BASE_URL}/docs`} target="_blank" rel="noreferrer">API docs <FaExternalLinkAlt aria-hidden="true" /></a>
      </header>
      <div className="layout">
        <aside className="controls">
          <TopicForm onSubmit={startResearch} loading={loading} />
          <AgentStatus agents={agents} phase={phase} />
        </aside>
        <ReportView result={result} phase={phase} mode={mode} error={error} />
      </div>
    </main>
  );
}
