import ReactMarkdown from "react-markdown";
import { FaDownload, FaRegFileAlt } from "react-icons/fa";

function downloadReport({ topic, report }) {
  const name = topic.replace(/[^\p{L}\p{N}]+/gu, "-").replace(/^-|-$/g, "").slice(0, 80);
  const url = URL.createObjectURL(new Blob([report + "\n"], { type: "text/markdown;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = (name || "research-report") + ".md";
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

const messages = {
  idle: "Enter a topic to start a research report.",
  running: "Your agents are preparing the report…",
  reconnecting: "Reconnecting to your research session…",
};

export default function ReportView({ result, phase, mode, error }) {
  return (
    <section className="panel report" aria-labelledby="report-title">
      <header className="report-header">
        <h2 id="report-title">Research report</h2>
        {result && <button type="button" className="download" onClick={() => downloadReport(result)}>
          <FaDownload aria-hidden="true" /> Download .md
        </button>}
      </header>
      {mode && !(result && mode === "demo") && <p className="mode">{mode === "demo" ? "Demo mode · Sample outline" : "Live mode · OpenRouter"}</p>}
      {result ? (
        <article className="prose max-w-none"><ReactMarkdown disallowedElements={["img"]}>{result.report}</ReactMarkdown></article>
      ) : error ? (
        <p className="error" role="alert">{error}</p>
      ) : (
        <div className="empty" role="status"><FaRegFileAlt aria-hidden="true" /><p>{messages[phase]}</p></div>
      )}
    </section>
  );
}
