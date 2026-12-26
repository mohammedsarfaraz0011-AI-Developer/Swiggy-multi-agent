"use client";
import { Badge } from "./Badge";
import { rupees, type Cart, type CartService } from "@/lib/api";

type Props = {
  service: CartService;
  cart: Cart | null;
  busy: boolean;
  error: string;
  onService: (s: CartService) => void;
  onQuantity: (lineId: string, quantity: number) => void;
  onClear: () => void;
  onReview: () => void;
  onRefresh: () => void;
  onClose: () => void;
};

export function CartPanel(p: Props) {
  const lines = p.cart?.lines ?? [];
  return (
    <aside className="cart" aria-label="Your cart">
      <div className="cart-head">
        <h2>Your cart</h2>
        <button className="quiet close" onClick={p.onClose}>Close</button>
      </div>
      <div className="switch" role="group" aria-label="Which cart">
        {(["food", "instamart"] as const).map((s) => (
          <button key={s} aria-pressed={p.service === s} onClick={() => p.onService(s)}>
            {s === "food" ? "Food" : "Groceries"}
          </button>
        ))}
      </div>
      <Badge service={p.service} />
      {p.error && <p className="error" role="alert">{p.error}</p>}
      {!p.cart && !p.error && <p className="muted">{p.busy ? "Reading your cart from Swiggy…" : "Choose an address to see your cart."}</p>}
      {p.cart && !lines.length && <p className="muted">Nothing here yet. Ask for something and add it from its card.</p>}
      {lines.length > 0 && p.cart && (<>
        {p.cart.merchant && <h3>{p.cart.merchant}</h3>}
        <ul className="lines">
          {lines.map((l) => (
            <li key={l.id}>
              <div><strong>{l.name}</strong>{l.detail && <span className="muted">{l.detail}</span>}
                <span>{rupees(l.amount_paise)}</span></div>
              <div className="stepper">
                <button disabled={p.busy} aria-label={l.quantity === 1 ? `Remove ${l.name}` : `One less ${l.name}`}
                  onClick={() => p.onQuantity(l.id, l.quantity - 1)}>−</button>
                <span aria-label={`Quantity ${l.quantity}`}>{l.quantity}</span>
                <button disabled={p.busy || (l.max_quantity != null && l.quantity >= l.max_quantity)}
                  aria-label={`One more ${l.name}`} onClick={() => p.onQuantity(l.id, l.quantity + 1)}>+</button>
              </div>
            </li>
          ))}
        </ul>
        <dl className="bill">
          {p.cart.charges?.map((c) => <div key={c.label}><dt>{c.label}</dt><dd>{c.value}</dd></div>)}
          <div className="total"><dt>To pay</dt><dd>{p.cart.total_paise == null ? "Not provided" : rupees(p.cart.total_paise)}</dd></div>
        </dl>
        {p.cart.problems?.map((x) => <p key={x} className="warn">{x}</p>)}
        <button className="primary" disabled={p.busy} onClick={p.onReview}>Review order</button>
        <button className="quiet" disabled={p.busy} onClick={p.onClear}>Empty cart</button>
      </>)}
      {p.cart && <button className="quiet" disabled={p.busy} onClick={p.onRefresh}>Refresh from Swiggy</button>}
    </aside>
  );
}
