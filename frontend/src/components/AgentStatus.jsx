import { FaCheck, FaCircleNotch, FaMinus, FaTimes } from "react-icons/fa";

const statuses = {
  pending: ["Waiting", FaMinus],
  running: ["Running", FaCircleNotch],
  done: ["Done", FaCheck],
  failed: ["Failed", FaTimes],
  stopped: ["Stopped", FaMinus],
  skipped: ["Skipped", FaMinus],
};

export default function AgentStatus({ agents, phase }) {
  return (
    <section className="panel progress" aria-labelledby="progress-title">
      <h2 id="progress-title">Agent progress</h2>
      <ol aria-live="polite">{agents.map((agent) => {
        let state = agent.status;
        if (phase === "failed" && state === "running") state = "stopped";
        if (phase === "failed" && state === "pending") state = "skipped";
        const [label, Icon] = statuses[state] || statuses.pending;
        return <li key={agent.id} className={state}>
          <span className="marker"><Icon aria-hidden="true" /></span>
          <span>{agent.name}</span><span className="state">{label}</span>
        </li>;
      })}</ol>
    </section>
  );
}
