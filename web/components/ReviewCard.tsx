"use client";
import { useEffect, useRef, useState } from "react";
import { Badge } from "./Badge";
import { errorText, get, post, rupees, type Review } from "@/lib/api";

const OUTCOME: Record<string, { title: string; tone: string }> = {
  SUCCEEDED: { title: "Confirmed by Swiggy", tone: "good" },
  FAILED: { title: "Not ordered", tone: "bad" },
  UNKNOWN: { title: "We don't know if this went through", tone: "warn" },
  EXECUTING: { title: "Sending to Swiggy. Please wait.", tone: "wait" },
  APPROVED: { title: "Checking that nothing changed…", tone: "wait" },
  REJECTED: { title: "Cancelled. Nothing was ordered.", tone: "plain" },
  EXPIRED: { title: "This review expired. Nothing was ordered.", tone: "plain" },
  SUPERSEDED: { title: "Replaced by a newer review. Nothing was ordered from this one.", tone: "plain" },
};

export function ReviewCard({ initial, testData, onSettled }: { initial: Review; testData: boolean; onSettled: () => void }) {
  const [review, setReview] = useState(initial);
  const [changed, setChanged] = useState<Review | null>(null);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");
  const [left, setLeft] = useState(() => initial.expires_at - Date.now() / 1000);
  const heading = useRef<HTMLHeadingElement>(null);
  const result = useRef<HTMLDivElement>(null);
  const pending = review.status === "PENDING";
  const running = review.status === "EXECUTING" || review.status === "APPROVED";

  useEffect(() => { heading.current?.focus({ preventScroll: true }); }, []);
  useEffect(() => { if (review.status !== initial.status) result.current?.scrollIntoView({ block: "nearest" }); }, [review.status, initial.status]);
  useEffect(() => {
    if (!pending) return;
    const timer = setInterval(() => setLeft(review.expires_at - Date.now() / 1000), 1000);
    return () => clearInterval(timer);
  }, [pending, review.expires_at]);
  useEffect(() => {
    if (!running) return;
    const timer = setInterval(async () => {
      try { setReview(await get<Review>(`/approvals/${review.approval_id}`)); } catch { /* keep polling */ }
    }, 2000);
    return () => clearInterval(timer);
  }, [running, review.approval_id]);

  async function act(path: string, body: unknown = {}) {
    setSending(true);
    setError("");
    try {
      const next = await post<Review>(`/approvals/${review.approval_id}/${path}`, body);
      if (next.approval_id !== review.approval_id) {
        setChanged(review);
        setLeft(next.expires_at - Date.now() / 1000);
      }
      setReview(next);
      onSettled();
    } catch (e) {
      // Never send an approval again. Ask what happened to it instead.
      try { setReview(await get<Review>(`/approvals/${review.approval_id}`)); } catch { /* shown below */ }
      setError(errorText(e));
    } finally {
      setSending(false);
    }
  }

  const table = review.service === "dineout";
  const expired = pending && left <= 0;
  const outcome = expired ? OUTCOME.EXPIRED : OUTCOME[review.status];
  const title = testData && review.status === "SUCCEEDED" ? "Confirmed with test data. No real order." : outcome?.title;
  const minutes = `${Math.max(0, Math.floor(left / 60))}:${String(Math.max(0, Math.floor(left % 60))).padStart(2, "0")}`;

  return (
    <section className="review" aria-label="Review">
      <header>
        <h3 ref={heading} tabIndex={-1}>{table ? "Review your booking" : "Review your order"}</h3>
        <Badge service={review.service} />
      </header>
      {changed && <p className="warn" role="alert">
        Something changed since your last review{changed.total_paise !== review.total_paise &&
          `: the total was ${rupees(changed.total_paise)} and is now ${rupees(review.total_paise)}`}. Nothing was ordered. Please check again.</p>}
      <dl className="bill">
        <div><dt>{table ? "Restaurant" : "From"}</dt><dd>{review.merchant ?? "Not provided"}</dd></div>
        {review.lines.map((l, i) => (
          <div key={i}><dt>{table ? "" : `${l.quantity} × `}{l.name}{l.detail && <small>{l.detail}</small>}</dt>
            <dd>{table ? "" : l.amount_paise == null ? "Not provided" : rupees(l.amount_paise)}</dd></div>
        ))}
        {review.charges.map((c) => <div key={c.label}><dt>{c.label}</dt><dd>{c.value}</dd></div>)}
        <div className="total"><dt>Total</dt><dd>{table && !review.total_paise ? "Free" : rupees(review.total_paise)}</dd></div>
        <div><dt>{table ? "When" : "Deliver to"}</dt><dd>{review.destination}</dd></div>
        <div><dt>Payment</dt><dd>{review.payment_method}</dd></div>
      </dl>
      {pending && !expired ? (
        review.can_place ? (<>
          <button className="approve" disabled={sending}
            onClick={() => act("approve", { snapshot_hash: review.snapshot_hash })}>
            {sending ? "Sending. Please wait." : table ? "Approve free booking" : `Approve ${rupees(review.total_paise)}, cash on delivery`}
          </button>
          <button className="quiet" disabled={sending} onClick={() => act("reject")}>Cancel</button>
          <p className="muted">Expires in {minutes}. {table ? "This books a table." : "Orders placed here can't be cancelled from this app."}</p>
        </>) : <p className="warn">Real orders are switched off. To allow them, set TRANSACTIONS_ENABLED=true in .env and restart the backend.</p>
      ) : (
        <div className={`outcome ${outcome.tone}`} role="status" ref={result}>
          <strong>{title}</strong>
          {review.order_id && <span>{table ? "Booking" : "Order"} ID: {review.order_id}</span>}
          {review.detail && <span>{review.detail}</span>}
          {review.status === "UNKNOWN" && <div className="row">
            <button disabled={sending} onClick={() => act("resolve", { placed: true })}>I see it in the Swiggy app</button>
            <button disabled={sending} onClick={() => act("resolve", { placed: false })}>It's not there</button>
          </div>}
        </div>
      )}
      {error && <p className="error" role="alert">{error}</p>}
    </section>
  );
}
