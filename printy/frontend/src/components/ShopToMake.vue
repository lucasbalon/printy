<script setup lang="ts">
// Pieces sold on the site that were not in stock: made first, each with its order.
import { onMounted } from "vue";
import { useRouter } from "vue-router";
import { SITE_COLORS } from "../shop";
import { loadShop, state } from "../store";
import ShopPieceIcon from "./ShopPieceIcon.vue";

const router = useRouter();

// Printy asks the site when a page shows this panel: the answer comes a moment later
onMounted(async () => {
  await loadShop().catch(() => undefined);
  if (state.shop?.refreshing) window.setTimeout(() => loadShop().catch(() => undefined), 4000);
});

function plan(modelId: number) {
  router.push({ path: "/", query: { planifier: String(modelId) } });
}
</script>

<template>
  <section v-if="state.shop?.to_make.length" class="to-make" aria-labelledby="to-make-title">
    <h2 id="to-make-title" class="to-make__title">À fabriquer pour le site</h2>
    <ul class="to-make__list" role="list">
      <li v-for="b in state.shop.to_make" :key="`${b.order}-${b.sku}`" class="to-make__row">
        <span class="to-make__icon" aria-hidden="true">
          <ShopPieceIcon :piece="b.piece" :color="b.color_code ? SITE_COLORS[b.color_code] : null" />
        </span>
        <span class="to-make__text">
          <strong>{{ b.missing }} × {{ b.label }}</strong>
          <small class="muted">Commande {{ b.order }}</small>
        </span>
        <button v-if="b.model_id" type="button" class="btn btn--secondary btn--sm" @click="plan(b.model_id)">Planifier</button>
        <small v-else class="muted">Aucun modèle relié</small>
      </li>
    </ul>
  </section>
</template>

<style scoped>
.to-make {
  margin-bottom: var(--space-lg);
  padding: var(--space-sm) var(--space-md);
  background: var(--color-plate);
  border: var(--rule-hair) solid var(--color-accent);
}
.to-make__title {
  margin: 0 0 var(--space-xs);
  font-size: var(--text-sm);
  font-weight: 600;
  color: var(--color-accent-strong);
}
.to-make__list { display: grid; gap: var(--space-xs); margin: 0; padding: 0; list-style: none; }
.to-make__row { display: flex; align-items: center; gap: var(--space-sm); }
.to-make__icon { flex: none; width: 2.5rem; height: 2.5rem; }
.to-make__icon :deep(svg) { width: 100%; height: 100%; }
.to-make__text { display: flex; flex-direction: column; flex: 1; min-width: 0; }
</style>
