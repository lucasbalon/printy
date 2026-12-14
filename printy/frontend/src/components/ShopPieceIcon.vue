<script setup lang="ts">
import { computed, useId } from "vue";

// The cart's drawing of one piece, as the shop shows it (lamarmotte-web, boutique.js
// lampIcon and the apercus-* SVG files): same outlines, ridges and colours.
const props = defineProps<{ piece: string; color?: string | null }>();

const SHADE_COLOR = "#F4EFEB";
const RIDGE_COLOR = "#D8CDC3";
const NEUTRAL_BASE = "#CDB3AF";

const SHADES: Record<string, { outline: string; ridges: string[]; width: number }> = {
  // Mira: faceted, twisted, narrower at the bottom (H 18,2 × Ø 24,2 cm)
  mira: {
    outline:
      "M22 7.5 Q31 4.5 41 5.5 Q50 8 54.5 17 Q57.5 23 57 28 Q56 34 50.5 38.5 Q46 41.5 42 42 H22 Q17 41.5 13 38.5 Q7.5 33.5 7 26 Q7.5 18.5 11.5 13 Q15.5 9 22 7.5 Z",
    ridges: [-24, -18, -12, -6, 0, 6, 12, 18, 24, 30].map((dx) => `M${2 + dx} 43 C${18 + dx} 41 ${22 + dx} 22 ${34 + dx} 4`),
    width: 1.3,
  },
  // Nova: three stacked rolls (H 21,4 × Ø 19 cm), retired from the shop
  nova: {
    outline:
      "M16.2 10.2 H47.8 A8.75 8.75 0 0 1 47.8 24.7 A8.75 8.75 0 0 1 47.8 39.3 A8.75 8.75 0 0 1 47.8 53.8 H16.2 A8.75 8.75 0 0 1 16.2 39.3 A8.75 8.75 0 0 1 16.2 24.7 A8.75 8.75 0 0 1 16.2 10.2 Z",
    ridges: ["M10 24.7 Q32 27.6 54 24.7", "M10 39.3 Q32 42.2 54 39.3"],
    width: 1.3,
  },
  // Vega: low wide dome, finely fluted from top to bottom (H 14,7 × Ø 23,5 cm)
  vega: {
    outline: "M8 41.5 L8.8 27 Q10 12 32 11.5 Q54 12 55.2 27 L56 41.5 Z",
    ridges: [12, 15, 18, 21, 24, 27, 30, 33, 36, 39, 42, 45, 48, 51].map((x) => `M${x} 11 V42`),
    width: 0.9,
  },
};

const kind = computed(() => props.piece.split(":"));
const shade = computed(() => (kind.value[0] === "shade" ? SHADES[kind.value[1]] ?? null : null));
const base = computed(() => (kind.value[0] === "base" ? kind.value[1] : null));
const fluted = [23, 26, 29, 32, 35, 38, 41];
const clip = `shop-shade-${useId()}`;
// the cart's 64 × 64 frame cropped around the piece alone, so that it fills the tile
const viewBox = computed(() => (shade.value ? "3 11 58 44" : base.value ? "17 19 30 26" : "0 0 64 64"));
</script>

<template>
  <svg :viewBox="viewBox" aria-hidden="true" focusable="false" class="shop-piece">
    <!-- a shade alone, centred as in apercus-abat-jours -->
    <g v-if="shade" transform="translate(0 8.75)">
      <defs>
        <clipPath :id="clip"><path :d="shade.outline" /></clipPath>
      </defs>
      <path :d="shade.outline" :fill="SHADE_COLOR" />
      <g :clip-path="`url(#${clip})`" fill="none" :stroke="RIDGE_COLOR" :stroke-width="shade.width" stroke-linecap="round">
        <path v-for="d in shade.ridges" :key="d" :d="d" />
      </g>
    </g>
    <!-- a base alone, centred as in apercus-socles; fluted for the second one -->
    <g v-else-if="base" transform="translate(0 -17.5)">
      <rect x="20.5" y="40" width="23" height="19" rx="1.5" :fill="color || NEUTRAL_BASE" />
      <g v-if="base === 'socle-2'" stroke="#000" stroke-opacity=".16" stroke-width="1">
        <line v-for="x in fluted" :key="x" :x1="x" y1="42" :x2="x" y2="58" />
      </g>
    </g>
  </svg>
</template>

<style scoped>
.shop-piece { display: block; width: 100%; height: 100%; }
</style>
