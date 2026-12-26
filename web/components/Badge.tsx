import type { Service } from "@/lib/api";

const NAMES = { food: "Swiggy", instamart: "Instamart", dineout: "Dineout" };

/** Swiggy's required attribution: official square logo plus the exact wording. */
export function Badge({ service }: { service: Service }) {
  return (
    <span className="badge">
      <img src={`/brand/${service}.jpg`} alt="" width={24} height={24} />
      Powered by {NAMES[service]}
    </span>
  );
}
