// Pieces sold on the shop (lamarmotte-web, table shop_parts): a Printy article is linked
// to one by the start of its SKU. Shades are always white, bases come in colours.
export interface ShopPiece {
  key: string; // "shade:mira", "base:socle-2"
  label: string;
}

export const SHOP_PIECES: ShopPiece[] = [
  { key: "shade:mira", label: "Abat-jour Mira" },
  { key: "shade:vega", label: "Abat-jour Vega" },
  { key: "base:socle-1", label: "Socle Texturé" },
  { key: "base:socle-2", label: "Socle Cannelé" },
];
export const NOT_ON_SHOP = "none";

/** Base colours of the site (its colour codes), as the cart draws them. */
export const SITE_COLORS: Record<string, string> = {
  vert: "#777E71",
  corail: "#FF6E66",
  beige: "#DBBAA5",
  mandarine: "#FF8C00",
  rouge: "#BB3D43",
  peche: "#F6BF8B",
  aubergine: "#753E4C",
};

export const shopLabel = (key: string | null) => SHOP_PIECES.find((p) => p.key === key)?.label ?? null;

/** The site's pieces as Printy last received them (with the retired ones, such as
 * Nova), or the built-in list before the first sync. */
export function shopPieces(fromSite: { key: string; label: string; on_sale: boolean }[] | undefined): ShopPiece[] {
  if (!fromSite?.length) return SHOP_PIECES;
  return fromSite.map((p) => ({ key: p.key, label: p.on_sale ? p.label : `${p.label} (plus en vente)` }));
}

/** The shop piece a model name most likely is, to pre-select it (the user confirms). */
export function guessShopPiece(name: string): string | null {
  const n = name.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
  if (/socle|base/.test(n)) {
    if (n.includes("cannel")) return "base:socle-2";
    if (/textur|lisse/.test(n)) return "base:socle-1";
    return null;
  }
  if (n.includes("mira")) return "shade:mira";
  if (n.includes("vega")) return "shade:vega";
  if (n.includes("nova")) return "shade:nova";
  return null;
}
