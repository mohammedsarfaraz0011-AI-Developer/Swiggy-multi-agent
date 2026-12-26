"use client";
import { useState } from "react";
import { Badge } from "./Badge";
import { errorText, rupees, type Answer, type Card, type CardsBlock, type Dish, type Slot } from "@/lib/api";

export type Actions = {
  menu: (key: string) => Promise<void>;
  dish: (key: string) => Promise<Dish>;
  slots: (key: string, date: string) => Promise<Answer>;
  add: (key: string, selections?: Record<string, string>) => Promise<void>;
  reserve: (slotKey: string, guests: number) => Promise<void>;
};

const today = () => new Date().toLocaleDateString("en-CA");

export function Cards({ block, actions }: { block: CardsBlock; actions: Actions }) {
  if (block.cards.every((c) => c.kind === "slot"))
    return <Slots block={block} actions={actions} />;
  return (
    <section className="results" aria-label={block.title}>
      <header><h3>{block.title}</h3><Badge service={block.service} /></header>
      <ul className="cards">
        {block.cards.map((card) => (
          <li key={card.key} className="card">
            <CardBody card={card} actions={actions} guests={block.guests ?? null} day={block.day ?? null} />
          </li>
        ))}
      </ul>
    </section>
  );
}

function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const run = async (work: () => Promise<unknown>) => {
    setBusy(true);
    setError("");
    try { await work(); } catch (e) { setError(errorText(e)); } finally { setBusy(false); }
  };
  return { busy, error, run };
}

function Photo({ url }: { url?: string | null }) {
  const [broken, setBroken] = useState(false);
  if (!url || broken) return null;
  return <img className="photo" src={url} alt="" loading="lazy" referrerPolicy="no-referrer" onError={() => setBroken(true)} />;
}

const facts = (...parts: (string | null | undefined | false)[]) =>
  <p className="facts">{parts.filter(Boolean).join(" · ")}</p>;

function CardBody({ card, actions, guests, day }: { card: Card; actions: Actions; guests: number | null; day: string | null }) {
  const { busy, error, run } = useAction();
  const [options, setOptions] = useState<Dish | null>(null);
  const [venue, setVenue] = useState<Answer | null>(null);
  const [date, setDate] = useState(() => day ?? today());

  if (card.kind === "restaurant")
    return (<>
      <Photo url={card.image_url} />
      <h4>{card.name}</h4>
      {facts(card.rating && `★ ${card.rating}`, card.delivery_minutes != null && `${card.delivery_minutes} min`,
        card.distance_km != null && `${card.distance_km} km`)}
      {facts(card.cuisines?.slice(0, 3).join(", "), card.cost_for_two)}
      {card.offer && <p className="offer">{card.offer}</p>}
      {card.open
        ? <button disabled={busy} onClick={() => run(() => actions.menu(card.key))}>{busy ? "Opening…" : "View menu"}</button>
        : <p className="muted">Not taking orders now</p>}
      {error && <p className="error" role="alert">{error}</p>}
    </>);

  if (card.kind === "dish")
    return (<>
      <Photo url={card.image_url} />
      <h4>{card.name}</h4>
      {facts(card.veg == null ? null : card.veg ? "Veg" : "Non-veg", card.rating && `★ ${card.rating}`, card.restaurant_name)}
      <p className="price">{rupees(card.price_paise)}</p>
      {options
        ? <Options dish={options} busy={busy} onAdd={(chosen) => run(() => actions.add(card.key, chosen))} />
        : !card.in_stock ? <p className="muted">Out of stock</p>
        : <button disabled={busy} onClick={() => run(async () => {
            const dish = await actions.dish(card.key);
            if (dish.blocked_reason) throw new Error(dish.blocked_reason);
            if (dish.groups?.length) setOptions(dish);
            else await actions.add(card.key);
          })}>{busy ? "Working…" : card.customisable ? "Choose options" : "Add to cart"}</button>}
      {error && <p className="error" role="alert">{error}</p>}
    </>);

  if (card.kind === "product")
    return (<>
      <Photo url={card.image_url} />
      <h4>{card.name}</h4>
      {facts(card.pack, card.brand, card.rating && `★ ${card.rating}`)}
      <p className="price">
        {rupees(card.price_paise)}
        {card.mrp_paise != null && card.price_paise != null && card.mrp_paise > card.price_paise &&
          <s><span className="sr">MRP </span>{rupees(card.mrp_paise)}</s>}
      </p>
      {card.in_stock
        ? <button disabled={busy} onClick={() => run(() => actions.add(card.key))}>{busy ? "Adding…" : "Add to cart"}</button>
        : <p className="muted">Out of stock</p>}
      {error && <p className="error" role="alert">{error}</p>}
    </>);

  if (card.kind === "venue")
    return (<>
      <Photo url={card.image_url} />
      <h4>{card.name}</h4>
      {facts(card.rating && `★ ${card.rating}`, card.area, card.distance)}
      {facts(card.cuisines?.slice(0, 3).join(", "), card.cost_for_two)}
      {card.offer && <p className="offer">{card.offer}</p>}
      <label className="field">Date
        <input type="date" value={date} min={today()} onChange={(e) => setDate(e.target.value)} />
      </label>
      <button disabled={busy || !date} onClick={() => run(async () => setVenue(await actions.slots(card.key, date)))}>
        {busy ? "Checking…" : "See times"}</button>
      {error && <p className="error" role="alert">{error}</p>}
      {venue && (venue.blocks?.length
        ? venue.blocks.map((b, i) => b.type === "cards" && <Slots key={i} block={{ ...b, guests }} actions={actions} />)
        : <p className="muted">{venue.message}</p>)}
    </>);
  return null;
}

function Options({ dish, busy, onAdd }: { dish: Dish; busy: boolean; onAdd: (s: Record<string, string>) => void }) {
  const [chosen, setChosen] = useState<Record<string, string>>({});
  const groups = dish.groups ?? [];
  return (
    <div className="options">
      {groups.map((g) => (
        <fieldset key={g.id}>
          <legend>{g.name}</legend>
          {g.choices.map((c) => (
            <label key={c.id}>
              <input type="radio" name={`${dish.key}-${g.id}`} disabled={!c.in_stock} checked={chosen[g.id] === c.id}
                onChange={() => setChosen({ ...chosen, [g.id]: c.id })} />
              {c.name}{c.price_paise && dish.price_model ? ` (${dish.price_model === "additive" ? "+" : ""}${rupees(c.price_paise)})` : ""}{c.in_stock ? "" : " (out of stock)"}
            </label>
          ))}
        </fieldset>
      ))}
      <button disabled={busy || groups.some((g) => !chosen[g.id])} onClick={() => onAdd(chosen)}>
        {busy ? "Adding…" : "Add to cart"}</button>
    </div>
  );
}

function Slots({ block, actions }: { block: CardsBlock; actions: Actions }) {
  const { busy, error, run } = useAction();
  const [guests, setGuests] = useState(block.guests ?? 2);
  const slots = block.cards.filter((c): c is Slot => c.kind === "slot");
  return (
    <section className="slots" aria-label={`Table times at ${block.title}`}>
      <Badge service="dineout" />
      <label className="field">Guests
        <input type="number" min={1} max={20} value={guests} onChange={(e) => setGuests(Number(e.target.value))} />
      </label>
      <ul>
        {slots.map((s) => (
          <li key={s.key}>
            <button className="slot" disabled={busy || !s.available || !s.free || guests < 1 || guests > 20}
              onClick={() => run(() => actions.reserve(s.key, guests))}>
              <strong>{s.time}</strong>
              <span>{s.deal ?? "Table"}</span>
              <span>{!s.available ? "Full" : s.free ? "Free to book" : `Prepaid${s.fee_text ? `, fee ${s.fee_text}` : ""}: use the Swiggy app`}</span>
            </button>
          </li>
        ))}
      </ul>
      {error && <p className="error" role="alert">{error}</p>}
    </section>
  );
}
