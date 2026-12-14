<script setup lang="ts">
import { Camera, Package, Trash2 } from "lucide-vue-next";
import { computed, onBeforeUnmount, reactive, ref, watch } from "vue";
import { api, urls } from "../api";
import { SUPPLY_ICONS, supplyIconKey } from "../supplyIcons";
import type { Product } from "../types";
import AppSheet from "./AppSheet.vue";

// A bought item (cord, bulb): add it, or edit it when `supply` is given
const props = defineProps<{ open: boolean; supply: Product | null; tags: string[] }>();
const emit = defineEmits<{ close: []; saved: [] }>();

// icon "": guessed from the name until one is picked
const form = reactive({ name: "", quantity: 0, alert: null as number | null, tag: "", qty: 1, icon: "" });
const photoFile = ref<File | null>(null);
const preview = ref<string | null>(null);
const removePhoto = ref(false);
const saving = ref(false);
const confirmDelete = ref(false);
const error = ref("");

function clearPreview() {
  if (preview.value) URL.revokeObjectURL(preview.value);
  preview.value = null;
}
onBeforeUnmount(clearPreview);

watch(
  () => props.open,
  (open) => {
    if (!open) return;
    const s = props.supply;
    Object.assign(form, {
      name: s?.name ?? "",
      quantity: 0,
      alert: s ? s.stock_alert : null,
      tag: s?.consume_tag ?? "",
      qty: s?.consume_qty ?? 1,
      icon: s?.icon ?? "",
    });
    photoFile.value = null;
    clearPreview();
    removePhoto.value = false;
    confirmDelete.value = false;
    error.value = "";
  },
  { immediate: true },
);

const shownPhoto = computed(() => {
  if (preview.value) return preview.value;
  if (removePhoto.value || !props.supply?.photo) return null;
  return urls.photo(props.supply.id, props.supply.photo);
});
// the tag chosen for the consumption, even if no piece carries it any more
const tagChoices = computed(() => {
  const list = [...props.tags];
  if (form.tag && !list.includes(form.tag)) list.push(form.tag);
  return list;
});
const shownIcon = computed(() => supplyIconKey(form.icon || null, form.name));
const canSave = computed(() => !saving.value && form.name.trim().length > 0);

function pick(e: Event) {
  const file = (e.target as HTMLInputElement).files?.[0];
  if (!file) return;
  clearPreview();
  photoFile.value = file;
  preview.value = URL.createObjectURL(file);
  removePhoto.value = false;
}
function dropPhoto() {
  clearPreview();
  photoFile.value = null;
  removePhoto.value = true;
}

async function save() {
  if (!canSave.value) return;
  saving.value = true;
  error.value = "";
  // an emptied number field gives "": no alert
  const alert = typeof form.alert === "number" ? form.alert : null;
  try {
    let id: number;
    if (props.supply) {
      id = props.supply.id;
      await api.patch(`/models/${id}`, {
        name: form.name.trim(),
        ...(alert == null ? { clear_stock_alert: true } : { stock_alert: alert }),
        consume_tag: form.tag,
        consume_qty: form.qty,
        icon: form.icon,
      });
    } else {
      const created = await api.post<Product>("/stock/supplies", {
        name: form.name.trim(),
        quantity: form.quantity || 0,
        stock_alert: alert,
        consume_tag: form.tag || null,
        consume_qty: form.qty,
        icon: form.icon || null,
      });
      id = created.id;
    }
    if (photoFile.value) {
      const data = new FormData();
      data.append("file", photoFile.value);
      await api.post(`/models/${id}/photo`, data);
    } else if (removePhoto.value && props.supply?.photo) {
      await api.del(`/models/${id}/photo`);
    }
    emit("saved");
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    saving.value = false;
  }
}

async function remove() {
  if (!props.supply) return;
  if (!confirmDelete.value) {
    confirmDelete.value = true;
    return;
  }
  saving.value = true;
  try {
    await api.del(`/models/${props.supply.id}`);
    emit("saved");
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <AppSheet :open="open" :title="supply ? supply.name : 'Nouvelle fourniture'" @close="emit('close')">
    <form id="supply-form" class="form-grid" @submit.prevent="save">
      <div class="field">
        <label for="sup-name">Nom</label>
        <input id="sup-name" v-model="form.name" class="input" placeholder="Cordon avec interrupteur" autocomplete="off" autofocus />
      </div>

      <div class="photo">
        <label class="photo__pick">
          <img v-if="shownPhoto" :src="shownPhoto" alt="" />
          <span v-else class="photo__empty"><Camera aria-hidden="true" />Photo</span>
          <input class="visually-hidden" type="file" accept="image/*" @change="pick" />
          <span class="visually-hidden">{{ shownPhoto ? "Changer la photo" : "Ajouter une photo" }}</span>
        </label>
        <div class="photo__side">
          <p class="small muted">Facultative. Prends-la avec le téléphone ou choisis une image : sans photo, une icône la remplace.</p>
          <button v-if="shownPhoto" type="button" class="btn btn--ghost btn--sm" @click="dropPhoto">Retirer la photo</button>
        </div>
      </div>

      <div class="field">
        <span id="sup-icon" class="field__label">Icône</span>
        <div class="icons" role="group" aria-labelledby="sup-icon">
          <button
            v-for="i in SUPPLY_ICONS"
            :key="i.key"
            type="button"
            class="icons__btn"
            :title="i.label"
            :aria-label="i.label"
            :aria-pressed="shownIcon === i.key"
            @click="form.icon = i.key"
          >
            <component :is="i.icon" aria-hidden="true" />
          </button>
        </div>
        <p class="field__help">Montrée dans le stock quand il n'y a pas de photo.</p>
      </div>

      <div class="form-row">
        <div v-if="!supply" class="field">
          <label for="sup-qty">En stock</label>
          <input id="sup-qty" v-model.number="form.quantity" class="input mono" type="number" min="0" inputmode="numeric" />
        </div>
        <div class="field">
          <label for="sup-alert">Alerte sous</label>
          <input
            id="sup-alert"
            v-model.number="form.alert"
            class="input mono"
            type="number"
            min="0"
            inputmode="numeric"
            placeholder="Aucune"
          />
        </div>
      </div>

      <div class="field">
        <span id="sup-tag" class="field__label">Retirer à chaque vente de…</span>
        <div class="chips" role="group" aria-labelledby="sup-tag">
          <button
            v-for="t in tagChoices"
            :key="t"
            type="button"
            class="chip"
            :aria-pressed="form.tag === t"
            @click="form.tag = t"
          >
            {{ t }}
          </button>
          <button type="button" class="chip" :aria-pressed="form.tag === ''" @click="form.tag = ''">Rien, à la main</button>
        </div>
        <p class="field__help">
          <template v-if="form.tag">
            <input
              v-model.number="form.qty"
              class="input mono per"
              type="number"
              min="1"
              max="100"
              inputmode="numeric"
              aria-label="Combien par pièce vendue"
            />
            par pièce « {{ form.tag }} » vendue. Une vente annulée la remet.
          </template>
          <template v-else-if="!tagChoices.length">Mets une étiquette à tes pièces (ex. « socles ») pour décompter tout seul.</template>
          <template v-else>Tu corriges le stock toi-même avec − et +.</template>
        </p>
      </div>

      <p v-if="error" class="field__help field__help--error" role="alert">{{ error }}</p>
    </form>

    <template #foot>
      <button
        v-if="supply"
        type="button"
        class="btn btn--danger"
        :disabled="saving"
        @click="remove"
      >
        <Trash2 aria-hidden="true" />{{ confirmDelete ? "Confirmer la suppression" : "Supprimer" }}
      </button>
      <span class="grow" />
      <button type="button" class="btn btn--ghost" @click="emit('close')">Annuler</button>
      <button type="submit" form="supply-form" class="btn btn--primary" :disabled="!canSave" :aria-busy="saving">
        <Package aria-hidden="true" />{{ supply ? "Enregistrer" : "Ajouter au stock" }}
      </button>
    </template>
  </AppSheet>
</template>

<style scoped>
.photo { display: flex; gap: var(--space-md); align-items: center; }
.photo__pick {
  position: relative;
  display: grid;
  place-items: center;
  width: 104px;
  height: 104px;
  flex: none;
  overflow: hidden;
  background: var(--color-paper-2);
  border: var(--rule-hair) dashed var(--color-muted);
  cursor: pointer;
}
.photo__pick:focus-within { outline: 2px solid var(--color-focus); outline-offset: 2px; }
.photo__pick img { width: 100%; height: 100%; object-fit: cover; }
.photo__empty { display: grid; justify-items: center; gap: var(--space-2xs); font-size: var(--text-sm); color: var(--color-muted); }
.photo__empty svg { width: 24px; height: 24px; }
.photo__side { display: grid; gap: var(--space-xs); justify-items: start; }
.photo__side p { margin: 0; }
.icons { display: grid; grid-template-columns: repeat(auto-fill, minmax(40px, 1fr)); gap: var(--space-2xs); }
.icons__btn {
  display: grid;
  place-items: center;
  height: 40px;
  padding: 0;
  border: var(--rule-hair) solid var(--color-rule);
  background: var(--color-plate);
  color: var(--color-ink-2);
  cursor: pointer;
}
.icons__btn svg { width: 20px; height: 20px; stroke-width: 1.5; }
.icons__btn:hover { background: var(--color-paper-2); }
.icons__btn[aria-pressed="true"] { background: var(--color-ink); border-color: var(--color-ink); color: var(--color-paper); }
.icons__btn:focus-visible { outline: 2px solid var(--color-focus); outline-offset: 2px; }
.chips { display: flex; flex-wrap: wrap; gap: var(--space-xs); }
.chip {
  min-height: var(--control-h-sm);
  padding: 0 var(--space-sm);
  border: var(--rule-hair) solid var(--color-rule);
  background: var(--color-plate);
  color: var(--color-ink);
  font: inherit;
  cursor: pointer;
}
.chip:hover { background: var(--color-paper-2); }
.chip[aria-pressed="true"] { background: var(--color-ink); border-color: var(--color-ink); color: var(--color-paper); }
.chip:focus-visible { outline: 2px solid var(--color-focus); outline-offset: 2px; }
.per { display: inline-block; width: 4.5em; min-height: var(--control-h-sm); margin-right: var(--space-2xs); }
.grow { flex: 1; }
</style>
