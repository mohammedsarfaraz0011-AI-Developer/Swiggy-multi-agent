import type { components } from "./schema";

type S = components["schemas"];
export type Session = S["SessionInfo"];
export type Address = S["Address"];
export type Cart = S["Cart"];
export type CartLine = S["CartLine"];
export type Review = S["Review"];
export type Restaurant = S["Restaurant"];
export type Dish = S["Dish"];
export type Product = S["Product"];
export type Venue = S["Venue"];
export type Slot = S["Slot"];
export type Answer = S["Answer"];
export type Block = NonNullable<Answer["blocks"]>[number];
export type CardsBlock = S["CardsBlock"];
export type ConfirmBlock = S["ConfirmBlock"];
export type Card = CardsBlock["cards"][number];
export type Service = CardsBlock["service"];
export type CartService = Cart["service"];
export type StreamEvent =
  | { type: "progress"; text: string }
  | { type: "answer"; message: string; blocks: Block[] }
  | { type: "error"; message: string }
  | { type: "done" };

const BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";
const DOWN = "The backend is not running. Start it, then reload this page.";
let token = "";

async function request(path: string, body?: unknown): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(BASE + path, {
      method: body === undefined ? "GET" : "POST",
      headers: { "content-type": "application/json", "x-session-token": token },
      body: body === undefined ? undefined : JSON.stringify(body),
      cache: "no-store",
    });
  } catch {
    throw new Error(DOWN);
  }
  if (!response.ok) {
    const detail = (await response.json().catch(() => null))?.detail;
    throw new Error(typeof detail === "string" ? detail : `Request failed (${response.status}).`);
  }
  return response;
}

export const get = async <T>(path: string): Promise<T> => (await request(path)).json();
export const post = async <T>(path: string, body: unknown = {}): Promise<T> =>
  (await request(path, body)).json();

export async function openSession(): Promise<Session> {
  // A simple request with no custom header still carries our origin because it is cross-origin.
  const session = await get<Session>("/session");
  token = session.token;
  return session;
}

export async function send(path: string, text: string, onEvent: (e: StreamEvent) => void) {
  const response = await request(path, { text });
  const reader = response.body!.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  let finished = false;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += value;
    const parts = buffer.split("\n\n");
    buffer = parts.pop()!;
    for (const part of parts) {
      const event = JSON.parse(part.slice(6)) as StreamEvent;
      if (event.type === "done") finished = true;
      onEvent(event);
    }
  }
  if (!finished) throw new Error("The connection dropped. Check your cart before trying again.");
}

export function rupees(paise: number | null | undefined): string {
  if (paise == null) return "Price not provided";
  return "₹" + (paise / 100).toLocaleString("en-IN", {
    minimumFractionDigits: paise % 100 ? 2 : 0, maximumFractionDigits: 2,
  });
}

export const errorText = (e: unknown) => (e instanceof Error ? e.message : "Something went wrong.");
