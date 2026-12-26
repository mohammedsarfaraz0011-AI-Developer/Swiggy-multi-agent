"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { Cards, type Actions } from "@/components/Cards";
import { CartPanel } from "@/components/CartPanel";
import { ReviewCard } from "@/components/ReviewCard";
import {
  errorText, get, openSession, post, send,
  type Address, type Answer, type Block, type Cart, type CartService, type ConfirmBlock, type Dish, type Review, type Session,
} from "@/lib/api";

type Entry = { id: number; from: "you" | "app"; text: string; blocks: Block[]; error?: boolean };

const BOWLS = [
  { name: "Order in", hint: "Dinner, delivered", text: "Find me biryani for delivery" },
  { name: "Stock up", hint: "Milk, eggs, bread", text: "I need milk, eggs and bread" },
  { name: "Eat out", hint: "Book a table", text: "Book an Italian table for 2 in Jubilee Hills" },
];

export default function Page() {
  const [session, setSession] = useState<Session | null>(null);
  const [fatal, setFatal] = useState("");
  const [addresses, setAddresses] = useState<Address[]>([]);
  const [address, setAddress] = useState("");
  const [addressError, setAddressError] = useState("");
  const [entries, setEntries] = useState<Entry[]>([]);
  const [draft, setDraft] = useState("");
  const [progress, setProgress] = useState("");
  const [service, setService] = useState<CartService>("food");
  const [cart, setCart] = useState<Cart | null>(null);
  const [cartBusy, setCartBusy] = useState(false);
  const [cartError, setCartError] = useState("");
  const [cartOpen, setCartOpen] = useState(false);
  const [thread] = useState(() => `/threads/${Math.random().toString(36).slice(2)}`);
  const nextId = useRef(0);
  const cartRead = useRef(0);
  const started = useRef(false);
  const log = useRef<HTMLDivElement>(null);

  const say = useCallback((from: Entry["from"], text: string, blocks: Block[] = [], error = false) => {
    setEntries((all) => [...all, { id: nextId.current++, from, text, blocks, error }]);
  }, []);

  useEffect(() => {
    if (started.current) return;
    started.current = true;
    if (location.hostname === "localhost") {
      location.replace(location.href.replace("//localhost", "//127.0.0.1"));
      return;
    }
    (async () => {
      try {
        setSession(await openSession());
      } catch (e) {
        setFatal(errorText(e));
        return;
      }
      try {
        const open = await get<Review[]>("/approvals/unresolved");
        if (open.length) say("app", "An earlier order has an unclear result. Please check the Swiggy app.",
          open.map((review) => ({ type: "review", review })));
        setAddresses(await get<Address[]>("/addresses"));
      } catch (e) {
        setAddressError(errorText(e));
      }
    })();
  }, [say]);

  useEffect(() => {
    // Show each new message from its start, so long results are read from the top.
    [...(log.current?.querySelectorAll("article") ?? [])].at(-1)?.scrollIntoView({ block: "start" });
  }, [entries]);

  const loadCart = useCallback(async (which: CartService) => {
    const read = ++cartRead.current;
    setCartBusy(true);
    setCartError("");
    try {
      const fresh = await get<Cart>(`${thread}/carts/${which}`);
      if (read === cartRead.current) setCart(fresh);
    } catch (e) {
      if (read === cartRead.current) { setCart(null); setCartError(errorText(e)); }
    } finally {
      if (read === cartRead.current) setCartBusy(false);
    }
  }, [thread]);

  /** Carts go to the side panel. Everything else belongs in the conversation. */
  const show = useCallback((answer: Answer) => {
    const rest: Block[] = [];
    for (const block of answer.blocks ?? []) {
      if (block.type === "cart") {
        cartRead.current++;
        setCartBusy(false);
        setCartError("");
        setService(block.cart.service);
        setCart(block.cart);
      } else rest.push(block);
    }
    if (answer.message || rest.length) say("app", answer.message, rest);
  }, [say]);

  async function chooseAddress(id: string) {
    setAddressError("");
    try {
      await post(`${thread}/address`, { address_id: id });
      setAddress(id);
      setCart(null);
      await loadCart(service);
    } catch (e) {
      setAddressError(errorText(e));
    }
  }

  async function ask(text: string) {
    if (!text.trim() || progress) return;
    say("you", text);
    setDraft("");
    setProgress("Sending");
    try {
      await send(`${thread}/messages`, text, (event) => {
        if (event.type === "progress") setProgress(event.text);
        if (event.type === "answer") show(event);
        if (event.type === "error") say("app", event.message, [], true);
      });
    } catch (e) {
      say("app", errorText(e), [], true);
    } finally {
      setProgress("");
    }
  }

  async function changeCart(path: string, body: unknown = {}) {
    setCartBusy(true);
    setCartError("");
    try { show(await post<Answer>(`${thread}${path}`, body)); setCartOpen(false); }
    catch (e) { setCartError(errorText(e)); }
    finally { setCartBusy(false); }
  }

  async function confirm(block: ConfirmBlock) {
    try {
      show(await post<Answer>(`${thread}/changes/${block.change_id}/confirm`));
    } finally {
      if (block.service === "address") {
        const saved = await get<Address[]>("/addresses");
        setAddresses(saved);
        if (!saved.some((a) => a.id === address)) { setAddress(""); setCart(null); }
      }
    }
  }

  async function review(body: unknown) {
    const made = await post<Review>(`${thread}/reviews`, body);
    setCartOpen(false);
    say("app", "Check everything, then approve. Nothing is ordered until you do.", [{ type: "review", review: made }]);
  }

  const actions: Actions = {
    menu: async (key) => show(await post<Answer>(`${thread}/menu`, { key })),
    dish: (key) => post<Dish>(`${thread}/dish`, { key }),
    slots: (key, date) => post<Answer>(`${thread}/slots`, { key, date }),
    add: async (key, selections = {}) => show(await post<Answer>(`${thread}/carts/add`, { key, selections })),
    reserve: (slot_key, guests) => review({ service: "dineout", slot_key, guests }),
  };

  if (fatal) return <main className="stop"><h1>Food Stori</h1><p className="error" role="alert">{fatal}</p></main>;
  if (!session) return <main className="stop"><h1>Food Stori</h1><p className="muted">Starting…</p></main>;

  const count = cart?.lines?.reduce((n, l) => n + l.quantity, 0) ?? 0;

  return (
    <div className="app">
      <header className="top">
        <h1>Food Stori</h1>
        <label className="address">Deliver to
          <select value={address} onChange={(e) => chooseAddress(e.target.value)}>
            <option value="" disabled>Choose an address</option>
            {addresses.map((a) => <option key={a.id} value={a.id}>{a.label}: {a.line}</option>)}
          </select>
        </label>
        <span className={session.test_data ? "mode test" : "mode live"}>
          {session.test_data ? "Demo with test data" : session.can_place ? "Live: real orders" : "Live: ordering off"}
        </span>
        <button className="open-cart" onClick={() => setCartOpen(true)}>Cart{count ? ` (${count})` : ""}</button>
      </header>
      {addressError && <p className="banner" role="alert">{addressError}</p>}
      {!session.has_openai_key && <p className="banner" role="alert">OPENAI_API_KEY is empty in .env. Add it, save, and restart the backend.</p>}

      <main className="chat">
        <div className="log" aria-live="polite" ref={log}>
          {!entries.length && (
            <div className="welcome">
              <h2>What are you in the mood for?</h2>
              <p>A LangGraph orchestrator with Swiggy sub agents for food, groceries, tables and addresses.</p>
              <div className="thali">
                {BOWLS.map((b) => (
                  <button key={b.name} className="bowl" onClick={() => ask(b.text)}>
                    <strong>{b.name}</strong><span>{b.hint}</span>
                  </button>
                ))}
              </div>
              <p className="muted">You approve every order yourself, with the full bill in front of you.</p>
            </div>
          )}
          {entries.map((e) => (
            <article key={e.id} className={`entry from-${e.from}${e.error ? " failed" : ""}`}>
              {e.text && <p className="text">{e.text}</p>}
              {e.blocks.map((b, i) =>
                b.type === "cards" ? <Cards key={i} block={b} actions={actions} />
                : b.type === "review" ? <ReviewCard key={i} initial={b.review} testData={session.test_data} onSettled={() => b.review.service !== "dineout" && address && loadCart(b.review.service)} />
                : b.type === "confirm" ? <Confirm key={i} block={b} onConfirm={() => confirm(b)} />
                : null)}
            </article>
          ))}
          {progress && <p className="progress" role="status">{progress}…</p>}
        </div>
        <form className="ask" onSubmit={(e) => { e.preventDefault(); ask(draft); }}>
          <label className="sr" htmlFor="ask">Your message</label>
          <input id="ask" value={draft} maxLength={1000} autoComplete="off" onChange={(e) => setDraft(e.target.value)}
            placeholder="Biryani for two under ₹500" />
          <button disabled={!draft.trim() || !!progress}>Send</button>
        </form>
      </main>

      <div className={cartOpen ? "drawer open" : "drawer"}>
        <CartPanel service={service} cart={cart} busy={cartBusy} error={cartError}
          onService={(s) => { setService(s); setCart(null); if (address) loadCart(s); }}
          onQuantity={(line_id, quantity) => changeCart(`/carts/${service}/quantity`, { line_id, quantity })}
          onClear={() => changeCart(`/carts/${service}/clear`)}
          onReview={async () => { setCartBusy(true); setCartError(""); try { await review({ service }); } catch (e) { setCartError(errorText(e)); } finally { setCartBusy(false); } }}
          onRefresh={() => loadCart(service)} onClose={() => setCartOpen(false)} />
      </div>
    </div>
  );
}

function Confirm({ block, onConfirm }: { block: ConfirmBlock; onConfirm: () => Promise<void> }) {
  const [state, setState] = useState<"open" | "busy" | "done" | "kept">("open");
  const [error, setError] = useState("");
  return (
    <section className="confirm" aria-label="Confirm change">
      <p>{block.question}</p>
      <ul>{block.removed.map((r) => <li key={r}>{r}</li>)}</ul>
      {state === "open" || state === "busy" ? (
        <div className="row">
          <button className="danger" disabled={state === "busy"} onClick={async () => {
            setState("busy");
            try { await onConfirm(); setState("done"); } catch (e) { setError(errorText(e)); setState("kept"); }
          }}>{block.confirm_label}</button>
          <button className="quiet" disabled={state === "busy"} onClick={() => setState("kept")}>{block.service === "address" ? "Don't change" : "Keep my cart"}</button>
        </div>
      ) : <p className="muted">{state === "done" ? "Done." : "Not changed."}</p>}
      {error && <p className="error" role="alert">{error}</p>}
    </section>
  );
}
