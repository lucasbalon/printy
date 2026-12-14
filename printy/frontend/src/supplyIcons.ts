import {
  Battery,
  Bolt,
  Box,
  Cable,
  CircleDot,
  Droplet,
  Gift,
  LampCeiling,
  Layers,
  Lightbulb,
  Magnet,
  Mail,
  Nut,
  Package,
  PaintBucket,
  Plug,
  Ribbon,
  Scissors,
  Sticker,
  Tag,
  Truck,
  Wrench,
  Zap,
} from "lucide-vue-next";
import type { Component } from "vue";

// Icons a supply can wear when it has no photo
export const SUPPLY_ICONS: { key: string; label: string; icon: Component }[] = [
  { key: "package", label: "Carton", icon: Package },
  { key: "plug", label: "Cordon, prise", icon: Plug },
  { key: "cable", label: "Câble", icon: Cable },
  { key: "lightbulb", label: "Ampoule", icon: Lightbulb },
  { key: "lamp-ceiling", label: "Douille", icon: LampCeiling },
  { key: "zap", label: "Électrique", icon: Zap },
  { key: "battery", label: "Pile", icon: Battery },
  { key: "bolt", label: "Vis", icon: Bolt },
  { key: "nut", label: "Écrou", icon: Nut },
  { key: "magnet", label: "Aimant", icon: Magnet },
  { key: "circle-dot", label: "Patin", icon: CircleDot },
  { key: "layers", label: "Plaque, feutrine", icon: Layers },
  { key: "droplet", label: "Colle", icon: Droplet },
  { key: "paint-bucket", label: "Peinture", icon: PaintBucket },
  { key: "box", label: "Boîte", icon: Box },
  { key: "gift", label: "Emballage", icon: Gift },
  { key: "ribbon", label: "Ruban", icon: Ribbon },
  { key: "tag", label: "Étiquette", icon: Tag },
  { key: "sticker", label: "Autocollant", icon: Sticker },
  { key: "mail", label: "Enveloppe", icon: Mail },
  { key: "truck", label: "Expédition", icon: Truck },
  { key: "scissors", label: "Découpe", icon: Scissors },
  { key: "wrench", label: "Outil", icon: Wrench },
];

// Without a chosen icon, the name gives one: "Cordon avec interrupteur" → plug
const GUESSES: [RegExp, string][] = [
  [/cordon|prise|interrupteur|variateur/, "plug"],
  [/ampoule|\bled\b/, "lightbulb"],
  [/douille/, "lamp-ceiling"],
  [/cable|\bfil\b|gaine/, "cable"],
  [/pile|batterie/, "battery"],
  [/\bvis\b|boulon/, "bolt"],
  [/ecrou|insert/, "nut"],
  [/aimant/, "magnet"],
  [/patin|bouchon|pied/, "circle-dot"],
  [/feutr|plaque|mousse/, "layers"],
  [/colle/, "droplet"],
  [/peinture|vernis/, "paint-bucket"],
  [/boite|ecrin/, "box"],
  [/emballage|papier|soie/, "gift"],
  [/ruban|ficelle/, "ribbon"],
  [/etiquette|notice/, "tag"],
  [/autocollant|sticker/, "sticker"],
  [/enveloppe/, "mail"],
];

const fold = (s: string) => s.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();

export function supplyIconKey(icon: string | null, name: string): string {
  if (icon && SUPPLY_ICONS.some((i) => i.key === icon)) return icon;
  const n = fold(name);
  return GUESSES.find(([re]) => re.test(n))?.[1] ?? "package";
}

export const supplyIcon = (icon: string | null, name: string): Component =>
  SUPPLY_ICONS.find((i) => i.key === supplyIconKey(icon, name))!.icon;
