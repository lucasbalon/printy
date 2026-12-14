export interface SlicedFile {
  id: number;
  model_id: number;
  filename: string;
  size: number;
  has_thumbnail: boolean;
  printer_model: string | null;
  duration_s: number | null;
  filament_g: number | null;
  filament_m: number | null;
  material: string | null;
  color: string | null;
  layer_height: number | null;
  nozzle: number | null;
  pieces: number;
  created_at: string;
  archived_at: string | null; // replaced by a newer version, kept for its history
  replaces_id: number | null; // may replace this older version: the user decides
}

export interface PendingFile {
  id: number;
  filename: string;
  size: number;
  kind: "sliced" | "source";
  suggested_name: string;
  has_thumbnail: boolean;
  printer_model?: string | null;
  duration_s?: number | null;
  filament_g?: number | null;
  material?: string | null;
  color?: string | null;
  layer_height?: number | null;
  created_at: string;
}

export interface SourceFile {
  id: number;
  filename: string;
  size: number;
  created_at: string;
}

export interface ModelSummary {
  id: number;
  name: string;
  description: string;
  tags: string[];
  cover_id: number | null;
  sliced_count: number;
  source_count: number;
  duration_s: number | null;
  filament_g: number | null;
  colors: string[];
  materials: string[];
  updated_at: string;
  stock_alert: number | null;
  version_offer: boolean; // a new file may replace an older version
  kind: "print" | "supply"; // supply: bought (cord, bulb), stock only
  photo: string | null; // version of the article's photo, if any
  consume_tag: string | null; // a supply leaves with each sold piece carrying this tag
  icon: string | null; // a supply's icon without photo; null: guessed from its name
  consume_qty: number;
  shop_part: string | null; // "shade:mira", "base:socle-2", "none" (not on the shop)
}

export interface JobPreview {
  off_peak: { start_at: string; share: number } | null;
  spool_change?: boolean;
  previous_spool_id?: number | null;
  low_filament?: boolean;
  spool_remaining_g?: number | null;
}

export interface Energy {
  kwh_per_piece: number | null;
  measured_on: number;
  history: { at: string; kwh_per_piece: number }[];
}

export interface StockVariant {
  variant: string;
  color: string | null;
  quantity: number;
}

export interface Product extends ModelSummary {
  stock: StockVariant[];
  stock_total: number;
  stocked: boolean; // in stock now or at some point
  stock_low: boolean;
  energy: Energy;
}

export interface StockMove {
  id: number;
  model_id: number;
  model_name: string;
  variant: string;
  delta: number;
  reason: "print" | "sale" | "adjust" | "defect";
  job_id: number | null;
  note: string;
  at: string;
}

export interface ModelFull extends ModelSummary {
  sliced: SlicedFile[];
  archived: SlicedFile[];
  sources: SourceFile[];
}

export type PrinterState = "offline" | "idle" | "printing" | "paused" | "finished" | "error" | "busy";

export interface PrinterLive {
  state: PrinterState;
  nozzle_temp: number | null;
  bed_temp: number | null;
  progress: number | null;
  file: string | null;
  remaining_s: number | null;
  message: string;
  power_on: boolean | null;
  power_w: number | null;
  spool_tracked?: boolean;
  elapsed_s?: number | null;
  print_started_at?: string | null;
  print_ends_at?: string | null;
  job_id?: number | null;
}

export interface Printer {
  id: number;
  name: string;
  driver: string;
  driver_label: string;
  host: string;
  options: Record<string, unknown>;
  switch_entity: string | null;
  power_entity: string | null;
  camera_source: "printer" | "ha" | "none";
  camera_entity: string | null;
  power_on_lead_min: number;
  cooldown_temp: number;
  power_off_pending: boolean;
  bed_clear: boolean;
  piece_on_bed: boolean;
  loaded_spool_id: number | null;
  sort_order: number;
  live: PrinterLive;
}

export interface OptionField {
  key: string;
  label: string;
  kind: "text" | "password" | "number";
  default: unknown;
  help: string;
  required: boolean;
}

export interface DriverInfo {
  key: string;
  label: string;
  host_label: string;
  host_required: boolean;
  has_camera: boolean;
  options: OptionField[];
  note: string;
}

export type JobStatus =
  | "scheduled"
  | "powering_on"
  | "awaiting_confirmation"
  | "ready"
  | "starting"
  | "printing"
  | "paused"
  | "finished"
  | "failed"
  | "cancelled"
  | "needs_attention";

export interface JobEvent {
  at: string;
  kind: string;
  message: string;
}

export interface Job {
  id: number;
  status: JobStatus;
  printer_id: number;
  sliced_file_id: number;
  model_id: number;
  model_name: string;
  has_thumbnail: boolean;
  color: string | null;
  material: string | null;
  filament_g: number | null;
  start_at: string;
  end_at: string;
  duration_s: number;
  confirm_required: boolean;
  confirmed_at: string | null;
  started_at: string | null;
  finished_at: string | null;
  message: string;
  note: string;
  progress?: number | null;
  remaining_s?: number | null;
  events?: JobEvent[];
  spool_id: number | null;
  filament_used_g: number | null;
  progress_end: number | null; // 0..1 reached by an ended print
  spool_change?: boolean;
  previous_spool_id?: number | null;
  low_filament?: boolean;
  spool_remaining_g?: number | null;
  filament_needed_g?: number | null;
  waits_for_print?: boolean;
  energy_wh: number | null;
  stock_added: number;
}

export interface Spool {
  id: number;
  name: string;
  vendor: string | null;
  material: string | null;
  color: string | null;
  remaining_g: number | null;
  location: string | null;
  label: string;
  match: boolean;
  filament_id?: number | null;
  initial_g?: number | null;
  loaded_on?: string | null;
  planned_g?: number;
  plan?: SpoolPlan | null; // what the spool is meant for
  plan_pieces?: number; // pieces it will still print with that model
}

export interface SpoolPlan {
  tag: string | null;
  sliced_id: number | null;
  model_id: number | null;
  model_name: string | null;
  version: string;
  filament_g: number | null;
  pieces_per_print: number | null;
}

export interface PlanOptions {
  suggested_tags: string[];
  tags: string[];
  models: {
    model_id: number;
    model_name: string;
    tags: string[];
    versions: { sliced_id: number; label: string; filament_g: number; pieces: number; material: string | null }[];
  }[];
}

export interface ForecastSpool extends Spool {
  spool_id: number;
  plan: SpoolPlan | null;
  prints: number;
  pieces: number;
  piece_g: number | null; // the tag's average piece, when no model is chosen
  planned_pieces: number;
}

export interface Forecast {
  enabled: boolean;
  error: string | null;
  spools: ForecastSpool[];
  by_model: Record<string, { variant: string; color: string | null; coming: number }[]>;
  by_tag: Record<string, { variant: string; color: string | null; coming: number }[]>; // tag only, no model
}

export interface TagRule {
  tag: string;
  material: string | null;
  color: string | null;
}

export interface FinishItem {
  sliced_id: number;
  model_id: number;
  model_name: string;
  label: string;
  count: number;
  filament_g: number;
  pieces: number;
  stock: number;
  alert: number | null;
  under_alert: boolean;
}

export interface FinishProposal {
  kind: "reste" | "stock";
  items: FinishItem[];
  prints: number;
  used_g: number;
  leftover_g: number;
  margin_g: number;
  duration_s: number;
  also_stock?: boolean;
}

export interface FinishResult {
  spool: Spool;
  remaining_g: number;
  reserve_g: number;
  margin_pct: number;
  planned_g: number;
  available_g: number;
  tags: string[]; // empty: every model
  suggested_tags: string[];
  rules: { index: number; tag: string }[]; // remembered tags that apply to this spool
  candidates: number;
  proposals: FinishProposal[];
  catalog: FinishCatalogItem[]; // every model that fits the spool, to compose by hand
}

export interface FinishCatalogItem {
  sliced_id: number;
  model_id: number;
  model_name: string;
  label: string;
  filament_g: number;
  need_g: number; // with the margin
  pieces: number;
  duration_s: number;
  stock: number;
  alert: number | null;
}

export interface SpoolList {
  enabled: boolean;
  error: string | null;
  spools: Spool[];
  suggested_id?: number | null;
  url?: string;
}

export interface OffPeakRange {
  start: string;
  end: string;
}

export interface Settings {
  notify_targets: string[];
  confirm_by_default: boolean;
  confirm_lead_min: number;
  bed_reminder: boolean;
  tag_rules: TagRule[];
  filament_margin_pct: number;
  spool_reserve_g: number;
  snooze_min: number;
  bed_reminder_hours: number;
  bed_reminder_after_min: number;
  bed_photo_threshold_pct: number;
  offpeak_horizon_days: number;
  finish_max_prints: number;
  finish_stock_slack_g: number;
  boot_settle_min: number;
  offline_grace_min: number;
  launch_timeout_min: number;
  start_grace_min: number;
  busy_grace_min: number;
  confirm_timeout_min: number;
  keep_on_window_min: number;
  off_peak: OffPeakRange[];
  import_octoprint: boolean;
  import_watch_folder: boolean;
  octoprint_api_key: string;
  spoolman_url: string;
  spool_reminder_finish: boolean;
  spool_reminder_morning: string | null;
  stock_auto: boolean;
  ha_entities: boolean;
  shop_url: string;
  shop_key: string; // only sent, never received
  shop_key_set: boolean;
  shop_backorders: boolean;
  shop_colors: Record<string, string>;
  env: {
    home_assistant: boolean;
    inbox_dir: string;
    timezone: string;
    entities: { mode: "mqtt" | "rest" | "off"; count: number; last_ok: number | null; error: string };
    errors: Record<string, { error: string; at: string }>;
  };
}

export interface EntityOption {
  id: string;
  name: string;
}

export interface HaEntities {
  switches: EntityOption[];
  cameras: EntityOption[];
  power_sensors: EntityOption[];
  notify: EntityOption[];
}

/** Stock sync with the shop site (GET /shop). */
export interface ShopToMake {
  order: string;
  sku: string;
  label: string;
  piece: string; // "base:socle-2", "shade:mira"
  color_code: string | null;
  missing: number;
  paid_at: string | null;
  model_id: number | null;
  model_name: string | null;
}

export interface ShopStatus {
  configured: boolean;
  backorders: boolean;
  backorders_on: boolean | null;
  last_ok: string | null;
  error: string | null;
  error_at: string | null;
  to_make: ShopToMake[];
  differences: { sku: string; label: string; site: number; printy: number }[];
  unmatched_colors: string[];
  colors: { code: string; name: string }[];
  colors_chosen: Record<string, string>;
  pieces: { key: string; label: string; on_sale: boolean }[]; // as the site lists them
  refreshing: boolean; // an exchange with the site has just been asked for: ask again soon
}
