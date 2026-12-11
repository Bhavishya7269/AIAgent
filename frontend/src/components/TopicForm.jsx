import { useState } from "react";
import { FaArrowRight } from "react-icons/fa";

export default function TopicForm({ onSubmit, loading }) {
  const [topic, setTopic] = useState("");
  return (
    <form className="panel topic" onSubmit={(event) => {
      event.preventDefault();
      if (topic.trim() && !loading) onSubmit(topic.trim());
    }}>
      <h2><label htmlFor="topic">Research topic</label></h2>
      <textarea id="topic" rows={3} maxLength={300} placeholder="What would you like to research?"
        value={topic} onChange={(event) => setTopic(event.target.value)} disabled={loading} />
      <button className="generate" type="submit" disabled={loading || !topic.trim()}>
        {loading ? "Generating report…" : "Generate report"} <FaArrowRight aria-hidden="true" />
      </button>
    </form>
  );
}
