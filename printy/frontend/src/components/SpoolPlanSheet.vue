<script setup lang="ts">
import { ref, watch } from "vue";
import { api } from "../api";
import { attempt } from "../store";
import type { Spool, SpoolPlan } from "../types";
import AppSheet from "./AppSheet.vue";
import SpoolPlanFields from "./SpoolPlanFields.vue";

// What an existing spool is meant for (tag and model), for the theoretical stock.
const props = defineProps<{ open: boolean; spool: Spool | null }>();
const emit = defineEmits<{ close: []; saved: [] }>();

const plan = ref<{ tag: string | null; sliced_id: number | null }>({ tag: null, sliced_id: null });
const saving = ref(false);

watch(
  () => props.open,
  (open) => {
    if (open) plan.value = { tag: props.spool?.plan?.tag ?? null, sliced_id: props.spool?.plan?.sliced_id ?? null };
  },
  { immediate: true },
);

async function save() {
  if (!props.spool) return;
  saving.value = true;
  const ok = await attempt(
    () => api.put<{ plan: SpoolPlan | null }>(`/spools/${props.spool!.id}/plan`, plan.value),
    "Bobine associée.",
  );
  saving.value = false;
  if (ok) emit("saved");
}
</script>

<template>
  <AppSheet :open="open" :title="spool ? `Bobine n° ${spool.id}, ${spool.label}` : 'Bobine'" @close="emit('close')">
    <form v-if="spool && open" id="plan-form" class="form-grid" @submit.prevent="save">
      <p class="muted small">
        Choisis l’étiquette et le modèle que tu imprimeras avec cette bobine : les pièces qu’elle peut encore donner
        comptent dans le stock théorique.
      </p>
      <SpoolPlanFields
        v-model="plan"
        :material="spool.material"
        :color="spool.color"
        :remaining-g="spool.remaining_g"
        :initial-g="spool.initial_g"
      />
    </form>
    <template #foot>
      <button type="button" class="btn btn--ghost" @click="emit('close')">Annuler</button>
      <button type="submit" form="plan-form" class="btn btn--primary" :disabled="saving" :aria-busy="saving">Enregistrer</button>
    </template>
  </AppSheet>
</template>
