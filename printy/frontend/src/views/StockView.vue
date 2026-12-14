<script setup lang="ts">
import { Minus, Plus, X } from "lucide-vue-next";
import { computed, ref } from "vue";
import { api } from "../api";
import ModelThumb from "../components/ModelThumb.vue";
import ShopPieceIcon from "../components/ShopPieceIcon.vue";
import ShopToMake from "../components/ShopToMake.vue";
import SpoolPicker from "../components/SpoolPicker.vue";
import SupplySheet from "../components/SupplySheet.vue";
import { kwh, when } from "../format";
import { NOT_ON_SHOP, guessShopPiece, shopPieces } from "../shop";
import { supplyIcon } from "../supplyIcons";
import { attempt, loadSpools, spoolById, state, toast, usePolling } from "../store";
import type { Forecast, Product, StockMove } from "../types";

const products = ref<Product[] | null>(null);
const moves = ref<StockMove[]>([]);
const failed = ref(false);
const busy = ref(false);
const filter = ref<"stocked" | "all" | "in">("stocked");
const view = ref<"products" | "colors" | "tags">("products");
// what the spools will still print (theoretical stock); the real stock works without it
const forecast = ref<Forecast | null>(null);

async function load() {
  try {
    const [p, m] = await Promise.all([api.get<Product[]>("/stock"), api.get<StockMove[]>("/stock/moves?limit=30")]);
    products.value = p;
    moves.value = m;
    failed.value = false;
  } catch {
    failed.value = true;
  }
  forecast.value = (await api.get<Forecast>("/stock/forecast").catch(() => null)) ?? forecast.value;
}
usePolling(load, 15000);

const isSupply = (p: Product) => p.kind === "supply";
const pieces = computed(() => (products.value ?? []).filter((p) => !isSupply(p)));
const supplies = computed(() => (products.value ?? []).filter(isSupply));

// ---- real stock and pieces to come, per article and colour --------------------------
interface Row {
  variant: string;
  color: string | null;
  quantity: number;
  coming: number;
  real: boolean; // a line of the real stock (else only to come)
}
function rowsOf(p: Product): Row[] {
  const rows: Row[] = p.stock.map((v) => ({ ...v, coming: 0, real: true }));
  for (const c of forecast.value?.by_model[String(p.id)] ?? []) {
    const row = rows.find((r) => r.variant === c.variant);
    if (row) row.coming += c.coming;
    else rows.push({ variant: c.variant, color: c.color, quantity: 0, coming: c.coming, real: false });
  }
  return rows.sort((a, b) => a.variant.localeCompare(b.variant));
}
const rows = computed(() => new Map(pieces.value.map((p) => [p.id, rowsOf(p)])));
const comingOf = (p: Product) => (rows.value.get(p.id) ?? []).reduce((n, r) => n + r.coming, 0);

// "Suivis": what is or was on the shelf, or comes from the spools. An emptied article
// without a tag drops out (still in "Tous"): a tag marks what is still sold.
const forgotten = (p: Product) => p.stock_total === 0 && comingOf(p) === 0 && !p.tags.length;
const keep = (p: Product) =>
  filter.value === "in"
    ? p.stock_total > 0
    : filter.value === "stocked"
      ? (p.stocked || comingOf(p) > 0) && !forgotten(p)
      : true;
const shown = computed(() => pieces.value.filter(keep));
const shownSupplies = computed(() => supplies.value.filter((p) => filter.value === "stocked" || keep(p)));
const hidden = computed(() =>
  filter.value === "stocked" ? pieces.value.filter((p) => p.stocked && forgotten(p)) : [],
);

// one section per tag (its first one), untagged last
const NO_TAG = "Sans étiquette";
const capital = (t: string) => t.charAt(0).toUpperCase() + t.slice(1);
const sections = computed(() => {
  const map = new Map<string, Product[]>();
  for (const p of shown.value) {
    const key = p.tags[0] ? capital(p.tags[0]) : NO_TAG;
    map.set(key, [...(map.get(key) ?? []), p]);
  }
  return [...map.entries()]
    .sort(([a], [b]) => (a === NO_TAG ? 1 : b === NO_TAG ? -1 : a.localeCompare(b)))
    .map(([title, list]) => ({ title, list: list.sort((a, b) => a.name.localeCompare(b.name)) }));
});

// pieces of spools meant for a tag without a model: no article yet
const tagOnly = computed(() =>
  Object.entries(forecast.value?.by_tag ?? {}).flatMap(([tag, list]) => list.map((r) => ({ tag, ...r }))),
);
const totals = computed(() => {
  const list = pieces.value;
  const inStock = list.reduce((n, p) => n + p.stock_total, 0);
  return {
    pieces: inStock,
    coming: list.reduce((n, p) => n + comingOf(p), 0) + tagOnly.value.reduce((n, r) => n + r.coming, 0),
    rebuy: supplies.value.filter((p) => p.stock_low).length,
  };
});

// spools without a tag nor a model: they do not count in the theoretical stock
const unplanned = computed(() => (forecast.value?.spools ?? []).filter((s) => !s.plan?.sliced_id && !s.piece_g).length);

// gauge: real stock, then what comes from the spools
function gauge(p: Product) {
  const coming = comingOf(p);
  const max = Math.max(p.stock_total + coming, 1);
  const pct = (n: number) => `${(n / max) * 100}%`;
  return { real: pct(p.stock_total), coming: pct(coming) };
}

// ---- the piece on the shop: the cart's drawing, and the link for the sync ------------
const sitePieces = computed(() => shopPieces(state.shop?.pieces));
const onShop = (p: Product) => (p.shop_part && p.shop_part !== NOT_ON_SHOP ? p.shop_part : null);
// the card's picture: a photo, else the cart's drawing (in its first colour), else the slicer's
const cardColor = (p: Product) =>
  (rows.value.get(p.id) ?? []).find((r) => r.quantity > 0 && r.color)?.color ?? null;
const linking = ref<Record<number, string>>({});
const linkChoice = (p: Product) => linking.value[p.id] ?? guessShopPiece(p.name) ?? NOT_ON_SHOP;
async function link(p: Product) {
  const shop_part = linkChoice(p);
  busy.value = true;
  const res = await attempt(() => api.patch<Product>(`/models/${p.id}`, { shop_part }));
  busy.value = false;
  if (res) p.shop_part = res.shop_part;
}

// ---- summaries by colour and by tag ---------------------------------------------------
interface Sum {
  key: string;
  color: string | null;
  real: number;
  coming: number;
  parts: { key: string; label: string; color: string | null; real: number; coming: number }[];
}
function add(map: Map<string, Sum>, key: string, color: string | null, real: number, coming: number) {
  const s = map.get(key) ?? { key, color, real: 0, coming: 0, parts: [] };
  s.real += real;
  s.coming += coming;
  s.color ??= color;
  map.set(key, s);
  return s;
}
function part(s: Sum, key: string, label: string, color: string | null, real: number, coming: number) {
  const x = s.parts.find((p) => p.key === key);
  if (x) {
    x.real += real;
    x.coming += coming;
  } else s.parts.push({ key, label, color, real, coming });
}
const sorted = (map: Map<string, Sum>) =>
  [...map.values()]
    .filter((s) => s.real + s.coming > 0)
    .map((s) => ({ ...s, parts: s.parts.filter((p) => p.real + p.coming > 0).sort((a, b) => b.real + b.coming - (a.real + a.coming)) }))
    .sort((a, b) => b.real + b.coming - (a.real + a.coming) || a.key.localeCompare(b.key));

const byColor = computed(() => {
  const map = new Map<string, Sum>();
  for (const p of pieces.value) {
    for (const r of rows.value.get(p.id) ?? []) {
      part(add(map, r.variant, r.color, r.quantity, r.coming), `p${p.id}`, p.name, null, r.quantity, r.coming);
    }
  }
  for (const r of tagOnly.value) {
    part(add(map, r.variant, r.color, 0, r.coming), `t${r.tag}`, `« ${r.tag} »`, null, 0, r.coming);
  }
  return sorted(map);
});

const byTag = computed(() => {
  const map = new Map<string, Sum>();
  for (const p of pieces.value) {
    for (const tag of p.tags.length ? p.tags : [NO_TAG]) {
      for (const r of rows.value.get(p.id) ?? []) {
        part(add(map, tag, null, r.quantity, r.coming), r.variant, r.variant, r.color, r.quantity, r.coming);
      }
    }
  }
  for (const r of tagOnly.value) {
    part(add(map, r.tag, null, 0, r.coming), r.variant, r.variant, r.color, 0, r.coming);
  }
  return sorted(map);
});

// ---- moves ----------------------------------------------------------------------------
function replace(res: Product) {
  const i = products.value?.findIndex((x) => x.id === res.id) ?? -1;
  if (i >= 0 && products.value) products.value[i] = res;
}

async function stockMove(p: Product, variant: string, color: string | null, delta: number, reason: StockMove["reason"]) {
  busy.value = true;
  const res = await attempt(() => api.post<Product>("/stock/move", { model_id: p.id, variant, color, delta, reason }));
  busy.value = false;
  if (!res) return;
  replace(res);
  // a sale may take supplies (a cord per base): their counts changed too
  if (reason === "sale" && supplies.value.some((x) => x.consume_tag && p.tags.includes(x.consume_tag))) {
    attempt(async () => (products.value = await api.get<Product[]>("/stock")));
  }
  attempt(async () => (moves.value = await api.get<StockMove[]>("/stock/moves?limit=30")));
  if (reason === "sale" && delta < 0) {
    toast(`Vente enregistrée : ${p.name}, ${variant}.`, "info", {
      label: "Annuler",
      run: () => stockMove(p, variant, color, -delta, "sale"),
    });
  }
}

// a colour tile picked: its actions show under the tiles
const picked = ref<{ id: number; variant: string } | null>(null);
const pickedRow = (p: Product) =>
  picked.value?.id === p.id ? (rows.value.get(p.id) ?? []).find((r) => r.variant === picked.value?.variant) ?? null : null;
function pick(p: Product, r: Row) {
  adding.value = null;
  picked.value = picked.value?.id === p.id && picked.value.variant === r.variant ? null : { id: p.id, variant: r.variant };
}

// add a colour by hand (pieces printed before Printy, or bought in):
// either a spool (its name and colour, like a print would) or a free name and colour
const DEFAULT_COLOR = "#808080";
const adding = ref<number | null>(null);
const addMode = ref<"spool" | "free">("free");
const newSpool = ref<number | null>(null);
const newVariant = ref("");
const newColor = ref(DEFAULT_COLOR);
const newQty = ref(1);
const spoolsOn = computed(() => state.spools.enabled && state.spools.spools.length > 0);
const canAdd = computed(() =>
  newQty.value >= 1 && (addMode.value === "spool" ? newSpool.value != null : !!newVariant.value.trim()),
);

function openAdd(p: Product) {
  picked.value = null;
  adding.value = p.id;
  newSpool.value = null;
  newVariant.value = "";
  newColor.value = DEFAULT_COLOR;
  newQty.value = 1;
  addMode.value = spoolsOn.value ? "spool" : "free";
  attempt(async () => {
    const had = spoolsOn.value;
    await loadSpools();
    if (!had && spoolsOn.value && !newVariant.value.trim()) addMode.value = "spool";
    if (!spoolsOn.value) addMode.value = "free";
  });
}

async function addVariant(p: Product) {
  if (!canAdd.value) return;
  let name: string;
  let color: string | null;
  if (addMode.value === "spool") {
    const spool = spoolById(newSpool.value);
    if (!spool) return;
    name = spool.name;
    color = spool.color;
  } else {
    name = newVariant.value.trim();
    color = newColor.value;
  }
  await stockMove(p, name, color, newQty.value, "adjust");
  adding.value = null;
  picked.value = { id: p.id, variant: name };
}

// an emptied colour can leave the list (its moves stay in the history)
async function removeVariant(p: Product, variant: string) {
  busy.value = true;
  const res = await attempt(() => api.post<Product>("/stock/remove-variant", { model_id: p.id, variant }));
  busy.value = false;
  if (!res) return;
  replace(res);
  picked.value = null;
}

// ---- supplies -------------------------------------------------------------------------
const supplyOpen = ref(false);
const editing = ref<Product | null>(null);
const pieceTags = computed(() => [...new Set(pieces.value.flatMap((p) => p.tags))].sort());
function openSupply(p: Product | null) {
  editing.value = p;
  supplyOpen.value = true;
}
function supplySaved() {
  supplyOpen.value = false;
  load();
}
const SUPPLY_VARIANT = "Sans couleur"; // a supply has a single line
function supplyNote(p: Product) {
  if (p.stock_low) return "À racheter";
  const rule = p.consume_tag ? `${p.consume_qty} par pièce « ${p.consume_tag} » vendue` : "Compté à la main";
  return p.stock_alert != null ? `${rule} · alerte sous ${p.stock_alert}` : rule;
}

const REASONS: Record<StockMove["reason"], string> = {
  print: "Impression",
  sale: "Vente",
  adjust: "Ajustement",
  defect: "Ratée",
};
const reasonLabel = (m: StockMove) => (m.reason === "sale" && m.delta > 0 ? "Vente annulée" : REASONS[m.reason]);
</script>

<template>
  <div class="page">
    <header class="page-head">
      <div class="page-head__title">
        <h1>Stock</h1>
        <p class="muted small">Ce qui est sur l’étagère, pièce par pièce.</p>
      </div>
      <div class="page-head__actions">
        <div class="segmented" role="group" aria-label="Vue">
          <button type="button" :aria-pressed="view === 'products'" @click="view = 'products'">Articles</button>
          <button type="button" :aria-pressed="view === 'colors'" @click="view = 'colors'">Couleurs</button>
          <button type="button" :aria-pressed="view === 'tags'" @click="view = 'tags'">Étiquettes</button>
        </div>
      </div>
    </header>

    <ShopToMake />

    <div v-if="products" class="stats">
      <p class="stat">
        <span class="stat__dt">pièces en stock</span>
        <span class="stat__dd">{{ totals.pieces }}</span>
      </p>
      <p v-if="totals.coming" class="stat">
        <span class="stat__dt">à venir des bobines</span>
        <span class="stat__dd">+{{ totals.coming }}</span>
      </p>
      <a v-if="totals.rebuy" href="#fournitures" class="stat stat--warn">
        <span class="stat__dt">fourniture{{ totals.rebuy > 1 ? "s" : "" }} à racheter</span>
        <span class="stat__dd">{{ totals.rebuy }}</span>
      </a>
    </div>

    <p v-if="forecast?.enabled && unplanned" class="hint small muted">
      {{ unplanned }} bobine{{ unplanned > 1 ? "s" : "" }} sans étiquette ne compte{{ unplanned > 1 ? "nt" : "" }} pas
      dans le stock théorique.
      <RouterLink to="/bobines">Les associer</RouterLink>
    </p>
    <p v-else-if="forecast?.error" class="hint small muted">Spoolman ne répond pas : stock théorique indisponible.</p>

    <div v-if="products?.length && view === 'products'" class="segmented filter" role="group" aria-label="Filtrer">
      <button type="button" :aria-pressed="filter === 'stocked'" title="En stock, déjà eu en stock ou à venir des bobines" @click="filter = 'stocked'">Suivis</button>
      <button type="button" :aria-pressed="filter === 'in'" @click="filter = 'in'">En stock</button>
      <button type="button" :aria-pressed="filter === 'all'" @click="filter = 'all'">Tous</button>
    </div>

    <div v-if="failed && !products" class="empty empty--error">
      <h2>Stock indisponible</h2>
      <p>Printy ne répond pas. Vérifie que l’add-on tourne, puis réessaie.</p>
      <button type="button" class="btn btn--secondary" @click="load">Réessayer</button>
    </div>

    <div v-else-if="!products" class="cards" aria-busy="true">
      <div v-for="i in 3" :key="i" class="skeleton" style="height: 220px" />
    </div>

    <div v-else-if="!products.length" class="empty">
      <h2>Aucun article</h2>
      <p>
        Chaque modèle de la bibliothèque est un article. Les pièces arrivent en stock toutes seules à la fin d’une
        impression réussie, rangées par couleur de bobine. Les fournitures (cordons, ampoules) s’ajoutent à la main.
      </p>
      <div class="empty__actions">
        <RouterLink to="/bibliotheque" class="btn btn--primary">Ouvrir la bibliothèque</RouterLink>
        <button type="button" class="btn btn--secondary" @click="openSupply(null)"><Plus aria-hidden="true" />Ajouter une fourniture</button>
      </div>
    </div>

    <template v-else-if="view !== 'products'">
      <p v-if="!(view === 'colors' ? byColor : byTag).length" class="muted">Rien en stock ni à venir des bobines.</p>
      <ul v-else class="sums" role="list">
        <li class="sum sum--head" aria-hidden="true">
          <span />
          <span class="small muted">Réel</span>
          <span class="small muted">Théorique</span>
        </li>
        <li v-for="s in view === 'colors' ? byColor : byTag" :key="s.key" class="sum">
          <span class="sum__name">
            <span v-if="view === 'colors'" class="swatch" :style="{ background: s.color ?? 'transparent' }" />
            <strong>{{ s.key }}</strong>
          </span>
          <span class="sum__num mono" :aria-label="`${s.real} en stock`">{{ s.real }}</span>
          <span class="sum__num mono" :aria-label="`${s.real + s.coming} en théorie`">
            {{ s.real + s.coming }}<span v-if="s.coming" class="coming">+{{ s.coming }}</span>
          </span>
          <ul class="parts" role="list">
            <li v-for="x in s.parts" :key="x.key" class="part small">
              <span v-if="view === 'tags'" class="swatch" :style="{ background: x.color ?? 'transparent' }" />
              <span class="part__name">{{ x.label }}</span>
              <span class="mono">{{ x.real }}<span v-if="x.coming" class="coming">+{{ x.coming }}</span></span>
            </li>
          </ul>
        </li>
      </ul>
    </template>

    <template v-else>
      <p v-if="!shown.length && !shownSupplies.length && filter === 'stocked'" class="muted">
        Aucun article n’a encore été en stock. Les pièces arrivent à la fin d’une impression réussie, ou ajoute-les à la
        main depuis <button type="button" class="linkish" @click="filter = 'all'">Tous</button>.
      </p>
      <p v-else-if="!shown.length && !shownSupplies.length" class="muted">Aucun article dans ce filtre.</p>

      <section v-for="sec in sections" :key="sec.title" class="group" :aria-labelledby="`sec-${sec.title}`">
        <h2 :id="`sec-${sec.title}`" class="group__title">{{ sec.title }}</h2>
        <ul class="cards" role="list">
          <li v-for="p in sec.list" :key="p.id" class="card">
            <div class="card__head">
              <RouterLink :to="`/bibliotheque/${p.id}`" class="card__thumb" :aria-label="p.name">
                <span v-if="!p.photo && onShop(p)" class="card__drawing">
                  <ShopPieceIcon :piece="onShop(p)!" :color="cardColor(p)" />
                </span>
                <ModelThumb v-else :sliced-id="p.cover_id" :model-id="p.id" :photo="p.photo" size="sm" />
              </RouterLink>
              <div class="card__title">
                <RouterLink :to="`/bibliotheque/${p.id}`" class="card__name">{{ p.name }}</RouterLink>
                <p v-if="p.energy.kwh_per_piece != null" class="small muted">≈ {{ kwh(p.energy.kwh_per_piece) }} par pièce</p>
              </div>
              <div class="card__total">
                <span class="card__count">{{ p.stock_total }}</span>
                <span v-if="comingOf(p)" class="small muted">+{{ comingOf(p) }} à venir</span>
              </div>
            </div>

            <form v-if="p.shop_part == null" class="linkform" @submit.prevent="link(p)">
              <label :for="`shop-${p.id}`" class="small">Sur le site</label>
              <select
                :id="`shop-${p.id}`"
                class="input"
                :value="linkChoice(p)"
                @change="linking[p.id] = ($event.target as HTMLSelectElement).value"
              >
                <option v-for="s in sitePieces" :key="s.key" :value="s.key">{{ s.label }}</option>
                <option :value="NOT_ON_SHOP">Pas vendu sur le site</option>
              </select>
              <button type="submit" class="btn btn--secondary btn--sm" :disabled="busy">Associer</button>
            </form>

            <div v-if="comingOf(p)" class="gauge" aria-hidden="true">
              <span class="gauge__real" :style="{ width: gauge(p).real }" />
              <span class="gauge__coming" :style="{ left: gauge(p).real, width: gauge(p).coming }" />
            </div>

            <ul class="tiles" role="list">
              <li v-for="r in rows.get(p.id)" :key="r.variant">
                <button
                  type="button"
                  class="tile"
                  :class="{ 'is-empty': r.quantity === 0, 'is-picked': picked?.id === p.id && picked.variant === r.variant }"
                  :aria-pressed="picked?.id === p.id && picked.variant === r.variant"
                  :aria-label="`${r.variant} : ${r.quantity} en stock${r.coming ? `, ${r.coming} à venir des bobines` : ''}`"
                  @click="pick(p, r)"
                >
                  <span v-if="onShop(p)" class="tile__drawing"><ShopPieceIcon :piece="onShop(p)!" :color="r.color" /></span>
                  <span v-else class="tile__color" :style="{ background: r.color ?? 'var(--color-paper-2)' }" />
                  <span class="tile__body">
                    <span class="tile__name">{{ r.variant }}</span>
                    <span class="tile__qty">{{ r.quantity }}</span>
                  </span>
                  <span class="tile__note" :class="{ 'is-out': r.quantity === 0 && !r.coming }">
                    {{ r.coming ? `+${r.coming} à venir` : r.quantity === 0 ? "Épuisé" : "\u00a0" }}
                  </span>
                </button>
              </li>
              <li>
                <button type="button" class="tile tile--add" :aria-expanded="adding === p.id" @click="adding === p.id ? (adding = null) : openAdd(p)">
                  <Plus aria-hidden="true" />
                  <span>Ajouter des pièces</span>
                </button>
              </li>
            </ul>

            <div v-if="pickedRow(p)" class="actions">
              <span class="actions__label">
                <strong>{{ pickedRow(p)!.variant }}</strong>
                <span class="muted"> · {{ pickedRow(p)!.quantity }} en stock</span>
              </span>
              <button
                type="button"
                class="btn btn--ghost btn--sm btn--icon"
                :aria-label="`Retirer une pièce ${pickedRow(p)!.variant}`"
                :disabled="busy || pickedRow(p)!.quantity === 0"
                @click="stockMove(p, pickedRow(p)!.variant, pickedRow(p)!.color, -1, 'adjust')"
              >
                <Minus aria-hidden="true" />
              </button>
              <button
                type="button"
                class="btn btn--ghost btn--sm btn--icon"
                :aria-label="`Ajouter une pièce ${pickedRow(p)!.variant}`"
                :disabled="busy"
                @click="stockMove(p, pickedRow(p)!.variant, pickedRow(p)!.color, 1, 'adjust')"
              >
                <Plus aria-hidden="true" />
              </button>
              <button
                v-if="pickedRow(p)!.quantity === 0 && pickedRow(p)!.real && !pickedRow(p)!.coming"
                type="button"
                class="btn btn--ghost btn--sm"
                :disabled="busy"
                @click="removeVariant(p, pickedRow(p)!.variant)"
              >
                <X aria-hidden="true" />Retirer la couleur
              </button>
              <button
                v-else
                type="button"
                class="btn btn--primary btn--sm"
                :disabled="busy || pickedRow(p)!.quantity === 0"
                @click="stockMove(p, pickedRow(p)!.variant, pickedRow(p)!.color, -1, 'sale')"
              >
                Vendue
              </button>
            </div>

            <form v-if="adding === p.id" class="addform" @submit.prevent="addVariant(p)">
              <div v-if="spoolsOn" class="segmented" role="group" aria-label="Couleur depuis">
                <button type="button" :aria-pressed="addMode === 'spool'" @click="addMode = 'spool'">Bobine</button>
                <button type="button" :aria-pressed="addMode === 'free'" @click="addMode = 'free'">Autre couleur</button>
              </div>
              <SpoolPicker
                v-if="addMode === 'spool'"
                v-model="newSpool"
                :spools="state.spools.spools"
                label="Bobine des pièces"
                none-label="Choisis une bobine"
              />
              <div v-else class="addform__row">
                <label class="colorpick">
                  <span class="visually-hidden">Couleur</span>
                  <input v-model="newColor" type="color" />
                </label>
                <label :for="`nv-${p.id}`" class="visually-hidden">Nom de la couleur</label>
                <input :id="`nv-${p.id}`" v-model="newVariant" class="input" placeholder="Nom, ex. Blanc mat" autocomplete="off" />
              </div>
              <div class="addform__row">
                <label :for="`nq-${p.id}`" class="visually-hidden">Quantité</label>
                <input :id="`nq-${p.id}`" v-model.number="newQty" class="input mono addform__qty" type="number" min="1" inputmode="numeric" />
                <button type="submit" class="btn btn--secondary btn--sm" :disabled="busy || !canAdd">Ajouter</button>
                <button type="button" class="btn btn--ghost btn--sm" @click="adding = null">Annuler</button>
              </div>
            </form>
          </li>
        </ul>
      </section>

      <p v-if="hidden.length" class="hidden-line small">
        <span>
          {{ hidden.length }} article{{ hidden.length > 1 ? "s" : "" }} à 0 et sans étiquette
          {{ hidden.length > 1 ? "sont masqués" : "est masqué" }} : {{ hidden.map((p) => p.name).join(", ") }}.
        </span>
        <button type="button" class="linkish" @click="filter = 'all'">Les afficher</button>
      </p>

      <section id="fournitures" class="group" aria-labelledby="sec-fournitures">
        <div class="group__head">
          <div>
            <h2 id="sec-fournitures" class="group__title">Fournitures</h2>
            <p class="small muted">Achetées, pas imprimées : cordons, ampoules…</p>
          </div>
          <button type="button" class="btn btn--secondary btn--sm" @click="openSupply(null)">
            <Plus aria-hidden="true" />Ajouter une fourniture
          </button>
        </div>
        <ul v-if="shownSupplies.length" class="cards cards--supplies" role="list">
          <li v-for="p in shownSupplies" :key="p.id" class="supply" :class="{ 'is-low': p.stock_low }">
            <button type="button" class="supply__thumb" :aria-label="`Modifier ${p.name}`" @click="openSupply(p)">
              <ModelThumb v-if="p.photo" :sliced-id="null" :model-id="p.id" :photo="p.photo" size="sm" />
              <component :is="supplyIcon(p.icon, p.name)" v-else aria-hidden="true" />
            </button>
            <div class="supply__main">
              <button type="button" class="supply__name" @click="openSupply(p)">{{ p.name }}</button>
              <p class="small" :class="p.stock_low ? 'low' : 'muted'">{{ supplyNote(p) }}</p>
            </div>
            <div class="supply__qty">
              <button
                type="button"
                class="btn btn--ghost btn--sm btn--icon"
                :aria-label="`Retirer un ${p.name}`"
                :disabled="busy || p.stock_total === 0"
                @click="stockMove(p, SUPPLY_VARIANT, null, -1, 'adjust')"
              >
                <Minus aria-hidden="true" />
              </button>
              <span class="supply__count" :class="{ low: p.stock_low }">{{ p.stock_total }}</span>
              <button
                type="button"
                class="btn btn--ghost btn--sm btn--icon"
                :aria-label="`Ajouter un ${p.name}`"
                :disabled="busy"
                @click="stockMove(p, SUPPLY_VARIANT, null, 1, 'adjust')"
              >
                <Plus aria-hidden="true" />
              </button>
            </div>
          </li>
        </ul>
        <p v-else-if="!supplies.length" class="small muted">
          Ajoute ici ce que tu achètes : un cordon peut partir tout seul à chaque socle vendu.
        </p>
        <p v-else class="small muted">Aucune fourniture dans ce filtre.</p>
      </section>
    </template>

    <section v-if="moves.length" class="section">
      <div class="section-head">
        <h2>Mouvements récents</h2>
      </div>
      <table class="spec">
        <thead>
          <tr>
            <th scope="col">Quand</th>
            <th scope="col">Article</th>
            <th scope="col">Couleur</th>
            <th scope="col">Motif</th>
            <th scope="col" class="num">Quantité</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="m in moves" :key="m.id">
            <td class="small">{{ when(m.at) }}</td>
            <td>{{ m.model_name }}</td>
            <td>{{ m.variant === SUPPLY_VARIANT ? "" : m.variant }}</td>
            <td>{{ reasonLabel(m) }}<span v-if="m.note" class="small muted"> · {{ m.note }}</span></td>
            <td class="num mono" :class="m.delta > 0 ? 'plus' : 'minus'">{{ m.delta > 0 ? `+${m.delta}` : m.delta }}</td>
          </tr>
        </tbody>
      </table>
    </section>

    <SupplySheet :open="supplyOpen" :supply="editing" :tags="pieceTags" @close="supplyOpen = false" @saved="supplySaved" />
  </div>
</template>

<style scoped>
.low { color: var(--color-accent-strong); font-weight: 500; }

/* summary */
.stats { display: flex; flex-wrap: wrap; gap: var(--space-sm); margin: 0 0 var(--space-lg); }
.stat {
  display: flex;
  flex-direction: column-reverse;
  justify-content: flex-end;
  gap: var(--space-3xs);
  min-width: 140px;
  margin: 0;
  padding: var(--space-sm) var(--space-md);
  background: var(--color-plate);
  border: var(--rule-hair) solid var(--color-rule);
  color: inherit;
  font: inherit;
  text-align: left;
  text-decoration: none;
}
.stat__dt { font-size: var(--text-sm); color: var(--color-muted); }
.stat__dd { font-family: var(--font-display); font-weight: 700; font-size: var(--text-3xl); line-height: 1; font-variant-numeric: tabular-nums; }
button.stat, a.stat { cursor: pointer; }
.stat--warn { border-color: var(--color-accent); }
.stat--warn .stat__dd { color: var(--color-accent-strong); }
.stat:focus-visible { outline: 2px solid var(--color-focus); outline-offset: 2px; }

.filter { margin-bottom: var(--space-lg); }
.hint { margin: 0 0 var(--space-md); }

/* sections and article cards */
.group { display: grid; gap: var(--space-sm); margin-bottom: var(--space-xl); scroll-margin-top: var(--space-xl); }
.group__head { display: flex; flex-wrap: wrap; align-items: end; justify-content: space-between; gap: var(--space-sm); }
.group__head p { margin: 0; }
.group__title { margin: 0; font-family: var(--font-display); font-size: var(--text-2xl); letter-spacing: var(--tracking-display); }
.cards { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 360px), 1fr)); gap: var(--space-md); margin: 0; padding: 0; list-style: none; align-items: start; }
.card {
  display: grid;
  gap: var(--space-sm);
  padding: var(--space-md);
  background: var(--color-plate);
  border: var(--rule-hair) solid var(--color-rule);
  border-top: 4px solid var(--color-rule);
}
.card__head { display: grid; grid-template-columns: 56px minmax(0, 1fr) auto; gap: var(--space-sm); align-items: start; }
.card__thumb { display: block; width: 56px; }
.card__title { min-width: 0; }
.card__title p { margin: 0; }
.card__name { font-weight: 500; font-size: var(--text-lg); text-decoration: none; overflow-wrap: anywhere; }
.card__name:hover { text-decoration: underline; }
.card__total { display: grid; justify-items: end; gap: var(--space-3xs); }
.card__count { font-family: var(--font-display); font-weight: 700; font-size: var(--text-3xl); line-height: 1; font-variant-numeric: tabular-nums; }
.card__drawing { display: block; aspect-ratio: 1; padding: 4px; background: var(--color-paper-2); }
.linkform { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-xs); padding: var(--space-xs); background: var(--color-paper-2); }
.linkform .input { flex: 1 1 160px; width: auto; min-height: var(--control-h-sm); }

.gauge { position: relative; height: 6px; background: var(--color-paper-2); }
.gauge__real { position: absolute; inset: 0 auto 0 0; background: var(--color-ink); }
.gauge__coming { position: absolute; top: 0; bottom: 0; background: repeating-linear-gradient(90deg, var(--color-paper-3) 0 4px, transparent 4px 7px); }

/* colour tiles */
.tiles { display: grid; grid-template-columns: repeat(auto-fill, minmax(104px, 1fr)); gap: var(--space-xs); margin: 0; padding: 0; list-style: none; }
.tile {
  display: grid;
  width: 100%;
  height: 100%;
  padding: 0;
  border: var(--rule-hair) solid var(--color-rule);
  background: var(--color-plate);
  color: inherit;
  font: inherit;
  text-align: left;
  cursor: pointer;
  transition: border-color var(--dur-micro) var(--ease-out);
}
.tile:hover { border-color: var(--color-ink-2); }
.tile:focus-visible { outline: 2px solid var(--color-focus); outline-offset: 2px; }
.tile.is-picked { border-color: var(--color-ink); box-shadow: inset 0 0 0 1px var(--color-ink); }
.tile__color { display: block; height: 36px; border-bottom: var(--rule-hair) solid var(--color-rule); }
.tile__drawing { display: block; height: 56px; padding: 4px 0; background: var(--color-paper-2); border-bottom: var(--rule-hair) solid var(--color-rule); }
/* sold out: the colour stays true (a faded swatch reads as another colour); the
   dashed border, grey count and "Épuisé" tell it */
.tile.is-empty { border-style: dashed; }
.tile.is-empty:not(.is-picked):not(:hover) { border-color: var(--color-muted); }
.tile__body { display: flex; align-items: baseline; justify-content: space-between; gap: var(--space-2xs); padding: var(--space-2xs) var(--space-xs) 0; }
.tile__name { font-size: var(--text-sm); line-height: 1.25; overflow-wrap: anywhere; }
.tile__qty { font-family: var(--font-display); font-weight: 700; font-size: var(--text-xl); line-height: 1; font-variant-numeric: tabular-nums; }
.tile.is-empty .tile__qty { color: var(--color-muted); }
.tile__note { padding: 0 var(--space-xs) var(--space-2xs); font-size: var(--text-xs); color: var(--color-muted); min-height: 1lh; }
.tile__note.is-out { color: var(--color-accent-strong); font-weight: 500; }
.tile--add { place-content: center; justify-items: center; gap: var(--space-3xs); min-height: 88px; border-style: dashed; color: var(--color-ink-2); font-size: var(--text-sm); text-align: center; }
.tile--add svg { width: 18px; height: 18px; }

.actions { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-2xs); padding: var(--space-xs); background: var(--color-paper-2); }
.actions__label { flex: 1 1 140px; min-width: 0; }

.addform { display: grid; gap: var(--space-xs); justify-items: start; }
.addform .picker,
.addform__row { justify-self: stretch; }
.addform__row { display: flex; flex-wrap: wrap; gap: var(--space-xs); align-items: center; }
.addform .input { min-height: var(--control-h-sm); width: auto; flex: 1 1 160px; }
.addform .addform__qty { flex: 0 0 80px; }
.colorpick input {
  display: block;
  width: 44px;
  height: var(--control-h-sm);
  padding: 0;
  border: var(--rule-hair) solid var(--color-ink);
  background: var(--color-plate);
  cursor: pointer;
}
.colorpick input:focus-visible { outline: 2px solid var(--color-focus); outline-offset: 2px; }

.hidden-line { display: flex; flex-wrap: wrap; gap: var(--space-xs) var(--space-md); align-items: center; margin: 0 0 var(--space-xl); padding: var(--space-sm) var(--space-md); border: var(--rule-hair) dashed var(--color-rule); color: var(--color-muted); }
.hidden-line span { flex: 1 1 260px; }

/* supplies */
.cards--supplies { grid-template-columns: repeat(auto-fill, minmax(min(100%, 320px), 1fr)); }
.supply {
  display: grid;
  grid-template-columns: 64px minmax(0, 1fr) auto;
  gap: var(--space-sm);
  align-items: center;
  padding: var(--space-sm);
  background: var(--color-plate);
  border: var(--rule-hair) solid var(--color-rule);
}
.supply.is-low { border-color: var(--color-accent); }
.supply__thumb {
  display: grid;
  place-items: center;
  width: 64px;
  height: 64px;
  padding: 0;
  border: 0;
  overflow: hidden;
  background: var(--color-paper-2);
  color: var(--color-ink-2);
  cursor: pointer;
}
.supply__thumb > svg { width: 28px; height: 28px; stroke-width: 1.5; }
.supply__thumb :deep(.thumb) { width: 100%; }
.supply__thumb:focus-visible { outline: 2px solid var(--color-focus); outline-offset: 2px; }
.supply__main { min-width: 0; }
.supply__main p { margin: 0; }
.supply__name { padding: 0; border: 0; background: none; color: inherit; font: inherit; font-weight: 500; text-align: left; cursor: pointer; overflow-wrap: anywhere; }
.supply__name:hover { text-decoration: underline; }
.supply__name:focus-visible { outline: 2px solid var(--color-focus); outline-offset: 2px; }
.supply__qty { display: flex; align-items: center; gap: var(--space-3xs); }
.supply__count { min-width: 2.2ch; text-align: center; font-family: var(--font-display); font-weight: 700; font-size: var(--text-2xl); font-variant-numeric: tabular-nums; }

/* summaries */
.coming { margin-left: var(--space-3xs); color: var(--color-muted); font-size: var(--text-sm); }
.sums { display: grid; margin: 0; padding: 0; list-style: none; border-top: var(--rule-hair) solid var(--color-rule); }
.sum {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 6rem 7rem;
  align-items: center;
  gap: var(--space-2xs) var(--space-md);
  padding: var(--space-sm) 0;
  border-bottom: var(--rule-hair) solid var(--color-rule);
}
.sum--head { padding-block: var(--space-2xs); }
.sum--head span, .sum__num { text-align: right; }
.sum__name { display: flex; align-items: center; gap: var(--space-xs); min-width: 0; }
.sum__name strong { font-weight: 500; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.sum__num { font-size: var(--text-lg); }
.parts { grid-column: 1 / -1; display: flex; flex-wrap: wrap; gap: var(--space-3xs) var(--space-md); margin: 0; padding: 0; list-style: none; }
.part { display: inline-flex; align-items: center; gap: var(--space-2xs); color: var(--color-ink-2); }
.part .swatch { width: 12px; height: 12px; }
.linkish { padding: 0; border: 0; background: none; color: inherit; text-decoration: underline; cursor: pointer; font: inherit; }
.empty__actions { display: flex; flex-wrap: wrap; gap: var(--space-sm); justify-content: center; }
td.plus { color: var(--color-success); }
td.minus { color: var(--color-accent-strong); }
.spec .num { text-align: right; }

@media (max-width: 40rem) {
  .stat { min-width: 0; flex: 1 1 40%; }
  .sum { grid-template-columns: minmax(0, 1fr) 4rem 5rem; gap: var(--space-2xs) var(--space-sm); }
  .spec thead { display: none; }
  .spec tr { display: grid; grid-template-columns: minmax(0, 1fr) auto; padding: var(--space-xs) 0; border-bottom: var(--rule-hair) solid var(--color-rule); }
  .spec td { border: 0; padding: 0 var(--space-xs); }
  .spec td.num { grid-row: 1 / span 2; grid-column: 2; align-self: center; }
}
</style>
