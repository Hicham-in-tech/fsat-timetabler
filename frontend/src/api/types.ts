export interface Page<T> {
  items: T[];
  total: number;
}
// Reference rows are generic records driven by the column configuration of the data page.
export type Row = Record<string, any> & { id: string };

export interface Version {
  id: string;
  name: string;
  status: "DRAFT" | "SIMULATION" | "PUBLISHED" | "ARCHIVED";
  term_id: string;
  score_total: number;
  hard_violations: number;
  soft_penalty: number;
  unplaced: number;
  created_by: string | null;
  created_at: string;
  history?: { undo: number; redo: number };
}

export interface SessionView {
  session_id: string;
  label: string;
  module_code: string;
  module_name: string;
  kind: string;
  duration: number;
  grid: string;
  audience: string;
  promotion_ids: string[];
  promotions: string[];
  color: string;
  teacher_ids: string[];
  teachers: string[];
  headcount: number;
  conflicts: string[];
  assignment_id?: string;
  day?: string;
  slot_index?: number;
  start?: number;
  end?: number;
  room_id?: string | null;
  room?: string | null;
  locked?: boolean;
}

export interface GridData {
  assignments: SessionView[];
  unplaced: SessionView[];
  external: { day: string; start: number; end: number; owner: string }[];
}

export interface TimeSlot {
  index: number;
  start_minute: number;
  end_minute: number;
  is_midday: boolean;
  half_day: string;
  label: string;
}

export interface Violation {
  code: string;
  severity: "HARD" | "SOFT";
  penalty: number;
  message_fr: string;
  sessions: string[];
}

export interface Cell {
  day: string;
  slot_index: number;
  status: "OK" | "DEGRADE" | "HARD" | "OUT";
  delta: number;
  reasons_fr: string[];
  best_room_id: string | null;
}

export interface MoveValidation {
  hard: Violation[];
  soft: Violation[];
  delta: number;
  status: string;
  room_id: string | null;
  suggested_rooms: { room_id: string; room: string; score: number }[];
  rooms: { room_id: string; room: string; capacity: number; blocked_fr: string | null }[];
}

export interface RepairProposal {
  ok: boolean;
  message_fr: string;
  delta: number;
  diff: {
    session_id: string;
    label: string;
    from: { day: string; slot_index: number; room: string | null } | null;
    to: { day: string; slot_index: number; room_id: string | null; room: string | null };
  }[];
}

export interface Job {
  id: string;
  kind: string;
  status: string;
  version_id: string | null;
  progress: Record<string, any>;
  result_summary: Record<string, any>;
  created_at: string;
}
