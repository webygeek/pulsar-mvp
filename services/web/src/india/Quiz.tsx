import { useEffect, useState } from "react";
import { api } from "../api";

export default function Quiz() {
  const [questions, setQuestions] = useState<any[]>([]);
  const [answers, setAnswers] = useState<Record<number, string>>({});
  const [submitted, setSubmitted] = useState(false);
  const [busy, setBusy] = useState(false);

  const load = async () => {
    setBusy(true); setAnswers({}); setSubmitted(false);
    const r = await api.learn.quiz(5);
    setQuestions(r.questions); setBusy(false);
  };

  useEffect(() => { load(); /* eslint-disable-next-line */ }, []);

  if (busy) return <div className="p-6 text-muted">Loading quiz…</div>;

  const correct = submitted ? questions.filter((q, i) => answers[i] === q.correct).length : 0;

  return (
    <div className="p-4 space-y-4 max-w-3xl">
      <header className="bg-panel border border-border rounded p-4 flex items-center justify-between">
        <div>
          <h2 className="text-sm font-semibold text-accent">Quiz — historical analogs</h2>
          <div className="text-xs text-muted mt-1">
            Each question is a real past event. Pick what Nifty actually did over the next 5 trading days.
          </div>
        </div>
        <button onClick={load}
                className="text-xs px-2 py-1 bg-accent/20 text-accent border border-accent/40 rounded">
          ↻ New quiz
        </button>
      </header>

      {questions.map((q, i) => (
        <section key={i} className="bg-panel border border-border rounded p-4">
          <div className="flex justify-between items-baseline">
            <div className="text-sm font-semibold">Q{i + 1}. {q.question}</div>
            <div className="text-xs text-muted">
              {q.event_type} · regime {q.regime ?? "—"}
              {q.surprise != null && <> · surprise {q.surprise > 0 ? "+" : ""}{q.surprise.toFixed(2)}</>}
            </div>
          </div>
          <div className="grid grid-cols-2 gap-2 mt-3 text-sm">
            {q.choices.map((c: string) => {
              const isPicked = answers[i] === c;
              const isCorrect = c === q.correct;
              const tone = !submitted ? (isPicked ? "border-accent/60 bg-accent/15" : "border-border")
                : isCorrect ? "border-ok/60 bg-ok/15 text-ok"
                : isPicked ? "border-bad/60 bg-bad/15 text-bad" : "border-border opacity-50";
              return (
                <button key={c} disabled={submitted}
                        onClick={() => setAnswers({ ...answers, [i]: c })}
                        className={`px-3 py-2 rounded border text-left ${tone}`}>
                  {c}
                </button>
              );
            })}
          </div>
          {submitted && (
            <div className="mt-3 text-xs text-muted italic">{q.explanation}</div>
          )}
        </section>
      ))}

      {!submitted ? (
        <button onClick={() => setSubmitted(true)}
                disabled={Object.keys(answers).length < questions.length}
                className="px-4 py-2 bg-warn/20 text-warn border border-warn/40 rounded text-sm disabled:opacity-30">
          Submit answers
        </button>
      ) : (
        <div className={`p-4 border rounded text-sm font-semibold ${
          correct >= questions.length * 0.6 ? "bg-ok/10 border-ok/40 text-ok" : "bg-bad/10 border-bad/40 text-bad"
        }`}>
          You got {correct}/{questions.length} correct.
        </div>
      )}
    </div>
  );
}
