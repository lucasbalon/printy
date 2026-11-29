<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { api } from "../api";
import { grams } from "../format";
import { attempt, state } from "../store";
import type { PlanOptions } from "../types";

// What a spool is meant for: a tag, then the model (version) it will print.
// The pieces it gives feed the theoretical stock.
const props = defineProps<{
  material: string | null;
  color: string | null;
  remainingG?: number | null; // to estimate the pieces; absent for a new spool (full)
  initialG?: number | null;
}>();
const model = defineModel<{ tag: string | null; sliced_id: number | null }>({ required: true });

const options = ref<PlanOptions | null>(null);
let timer: ReturnType<typeof setTimeout> | undefined;
watch(
  () => [props.material, props.color],
  () => {
    // the colour picker fires while dragging: wait for it to settle
    clearTimeout(timer);
    timer = setTimeout(load, options.value ? 300 : 0);
  },
  { immediate: true },
);
onBeforeUnmount(() => clearTimeout(timer));

async function load() {
  const q = new URLSearchParams();
  if (props.material) q.set("material", props.material);
  if (props.color) q.set("color", props.color);
  options.value = (await attempt(() => api.get<PlanOptions>(`/stock/plan-options?${q}`))) ?? null;
  // a remembered tag for this kind of spool is proposed from the start
  if (options.value && !model.value.tag && !model.value.sliced_id && options.value.suggested_tags.length) {
    model.value = { tag: options.value.suggested_tags[0], sliced_id: null };
  }
}

const models = computed(() => {
  const list = options.value?.models ?? [];
  return model.value.tag ? list.filter((m) => m.tags.includes(model.value.tag!)) : list;
});

function pickTag(tag: string | null) {
  // the chosen model stays when it carries the new tag
  const keep =
    !tag ||
    !!options.value?.models.some((m) => m.tags.includes(tag) && m.versions.some((v) => v.sliced_id === model.value.sliced_id));
  model.value = { tag, sliced_id: keep ? model.value.sliced_id : null };
}
function pickVersion(id: number | null) {
  model.value = { ...model.value, sliced_id: id };
}

// pieces a whole spool (or what is left) gives with this version
function estimate(filamentG: number, pieces: number): number | null {
  const left = props.remainingG ?? props.initialG ?? 1000;
  const margin = state.settings?.filament_margin_pct ?? 5;
  const reserve = state.settings?.spool_reserve_g ?? 0;
  const need = filamentG * (1 + margin / 100);
  if (!need) return null;
  return Math.max(0, Math.floor((left - reserve) / need)) * pieces;
}
</script>

<template>
  <div class="plan">
    <div class="field">
      <span class="field__label">Étiquette</span>
      <div v-if="options" class="tagpick" role="group" aria-label="Étiquette de la bobine">
        <button type="button" class="tag" :aria-pressed="!model.tag" @click="pickTag(null)">Aucune</button>
        <button v-for="t in options.tags" :key="t" type="button" class="tag" :aria-pressed="model.tag === t" @click="pickTag(t)">
          {{ t }}<span v-if="options.suggested_tags.includes(t)" class="visually-hidden"> (proposée pour ce type de bobine)</span>
        </button>
      </div>
      <div v-else class="skeleton" style="height: 26px" />
      <span v-if="options && !options.tags.length" class="field__help">
        Ajoute des étiquettes à tes modèles (par exemple « abat-jour ») depuis leur fiche.
      </span>
    </div>

    <div v-if="options" class="field">
      <span class="field__label">Modèle à imprimer avec</span>
      <div class="versions" role="listbox" aria-label="Modèle à imprimer">
        <button type="button" role="option" class="version version--none" :aria-selected="model.sliced_id === null" @click="pickVersion(null)">
          Pas encore choisi
        </button>
        <template v-for="m in models" :key="m.model_id">
          <button
            v-for="v in m.versions"
            :key="v.sliced_id"
            type="button"
            role="option"
            class="version"
            :aria-selected="model.sliced_id === v.sliced_id"
            @click="pickVersion(v.sliced_id)"
          >
            <span class="version__name">{{ m.model_name }}<span v-if="v.label" class="muted small">, {{ v.label }}</span></span>
            <span class="muted small mono">{{ grams(v.filament_g) }}<template v-if="v.pieces > 1"> / {{ v.pieces }} pièces</template></span>
            <span class="mono small version__est">≈ {{ estimate(v.filament_g, v.pieces) }} pièces</span>
          </button>
        </template>
      </div>
      <span v-if="!models.length" class="field__help">
        Aucun modèle {{ model.tag ? `de « ${model.tag} » ` : "" }}n’a de fichier tranché{{ material ? ` en ${material}` : "" }}.
      </span>
      <span v-else class="field__help">Les pièces que la bobine donnera comptent dans le stock théorique.</span>
    </div>
  </div>
</template>

<style scoped>
.plan { display: grid; gap: var(--space-md); }
.tagpick { display: flex; flex-wrap: wrap; gap: var(--space-2xs); }
.versions { display: grid; border-top: var(--rule-hair) solid var(--color-rule); max-height: 260px; overflow-y: auto; }
.version {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto auto;
  align-items: center;
  gap: var(--space-sm);
  min-height: 44px;
  padding: 0 var(--space-sm);
  border: 0;
  border-bottom: var(--rule-hair) solid var(--color-rule);
  background: transparent;
  color: inherit;
  text-align: left;
  cursor: pointer;
}
.version:hover { background: var(--color-paper-2); }
.version[aria-selected="true"] { background: var(--color-accent-soft); box-shadow: inset 3px 0 0 var(--color-ink); }
.version:focus-visible { outline: 2px solid var(--color-focus); outline-offset: -2px; }
.version--none { grid-template-columns: minmax(0, 1fr); color: var(--color-muted); }
.version__name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
@media (max-width: 40rem) {
  .version { grid-template-columns: minmax(0, 1fr) auto; padding-block: var(--space-2xs); }
  .version__est { grid-column: 2; grid-row: 1; }
}
</style>
