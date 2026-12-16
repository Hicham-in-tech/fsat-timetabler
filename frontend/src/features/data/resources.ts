import { t } from "@/lib/i18n";
import { DAYS, formatTime } from "@/lib/time";
import type { Row } from "@/api/types";

export type FieldType = "text" | "number" | "bool" | "select" | "multi" | "time" | "color" | "tags";

export interface FieldDef {
  key: string;
  label: string;
  type?: FieldType;
  required?: boolean;
  options?: [string, string][];
  /** Options loaded from another resource. */
  source?: { resource: string; label: (row: Row) => string };
  /** Text shown in the table instead of the raw value. */
  show?: (row: Row) => string;
  formOnly?: boolean;
  tableOnly?: boolean;
}

export interface ResourceDef {
  id: string;
  fields: FieldDef[];
  /** Restrict the list to the selected term. */
  termParam?: boolean;
  defaults?: Record<string, unknown>;
}

const dayOptions: [string, string][] = DAYS.map((d) => [d, t(`days.${d}`)]);
const byCode = (resource: string, label: (row: Row) => string = (r) => r.code) => ({ resource, label });
const teacher = byCode("teachers", (r) => r.display_name);
const room = byCode("rooms", (r) => r.name);
const promotion = byCode("promotions");
const kinds: [string, string][] = ["CM", "TD", "TP", "CM_TD", "CM_TP", "TD_TP", "CM_TD_TP"].map((k) => [k, k.replaceAll("_", "/")]);
const time = (key: string, label: string): FieldDef => ({
  key,
  label,
  type: "time",
  required: true,
  show: (r) => formatTime(r[key]),
});
const code: FieldDef = { key: "code", label: "Code", required: true };
const name: FieldDef = { key: "name", label: "Nom", required: true };

export const RESOURCES: ResourceDef[] = [
  { id: "departments", fields: [code, name] },
  {
    id: "programs",
    fields: [
      code,
      name,
      {
        key: "level",
        label: "Niveau",
        type: "select",
        options: [
          ["LICENCE", "Licence"],
          ["MASTER", "Master"],
        ],
      },
      { key: "department_id", label: "Département", type: "select", source: byCode("departments") },
      { key: "color_hex", label: "Couleur", type: "color" },
    ],
  },
  {
    id: "promotions",
    termParam: true,
    defaults: { headcount: 60, semester_number: 1 },
    fields: [
      code,
      name,
      { key: "program_id", label: "Filière", type: "select", source: byCode("programs") },
      { key: "semester_number", label: "Semestre", type: "number", required: true },
      { key: "headcount", label: "Effectif", type: "number" },
      { key: "headcount_estimated", label: "Effectif estimé", type: "bool" },
      { key: "time_grid_id", label: "Grille", type: "select", source: byCode("time-grids"), required: true },
      { key: "is_common_core", label: "Tronc commun", type: "bool" },
      { key: "max_slots_per_day", label: "Créneaux max./jour", type: "number" },
    ],
  },
  {
    id: "student-groups",
    fields: [
      { key: "promotion_id", label: "Promotion", type: "select", source: promotion, required: true },
      code,
      name,
      { key: "headcount", label: "Effectif", type: "number" },
      { key: "is_whole_promotion", label: "Promotion entière", type: "bool" },
    ],
  },
  {
    id: "pathway-links",
    fields: [
      { key: "from_promotion_id", label: "De", type: "select", source: promotion, required: true },
      { key: "to_promotion_id", label: "Vers", type: "select", source: promotion, required: true },
    ],
  },
  {
    id: "teachers",
    fields: [
      code,
      { key: "title", label: "Titre" },
      { key: "last_name", label: "Nom", required: true },
      { key: "first_name", label: "Prénom" },
      { key: "email", label: "E-mail" },
      { key: "department_id", label: "Département", type: "select", source: byCode("departments") },
      { key: "seniority_years", label: "Ancienneté (ans)", type: "number" },
      { key: "priority", label: "Priorité (1–5)", type: "number" },
      { key: "is_external", label: "Vacataire", type: "bool" },
      { key: "active", label: "Actif", type: "bool" },
    ],
    defaults: { title: "Pr.", active: true },
  },
  {
    id: "teacher-unavailabilities",
    fields: [
      { key: "teacher_id", label: "Enseignant", type: "select", source: teacher, required: true },
      { key: "day", label: "Jour", type: "select", options: dayOptions, required: true },
      time("start_minute", "Début"),
      time("end_minute", "Fin"),
      { key: "reason", label: "Motif" },
    ],
  },
  {
    id: "teacher-preferences",
    fields: [
      { key: "teacher_id", label: "Enseignant", type: "select", source: teacher, required: true },
      {
        key: "kind",
        label: "Type",
        type: "select",
        required: true,
        options: [
          ["PREFERRED_DAY", "Jour préféré"],
          ["AVOID_DAY", "Jour à éviter"],
          ["PREFERRED_SLOT", "Créneau préféré"],
          ["AVOID_SLOT", "Créneau à éviter"],
        ],
      },
      { key: "day", label: "Jour", type: "select", options: dayOptions },
      { key: "slot_index", label: "N° de créneau", type: "number" },
      { key: "strict", label: "Strict (contrainte dure)", type: "bool" },
    ],
  },
  {
    id: "rooms",
    defaults: { capacity: 40, active: true, shared_with_pole: true },
    fields: [
      code,
      name,
      { key: "room_type_id", label: "Type", type: "select", source: byCode("room-types", (r) => r.name), required: true },
      { key: "capacity", label: "Capacité", type: "number" },
      { key: "capacity_estimated", label: "Capacité estimée", type: "bool" },
      { key: "equipment", label: "Équipements (;)", type: "tags" },
      { key: "is_exam_room", label: "Salle d'examen", type: "bool" },
      { key: "shared_with_pole", label: "Partagée (pôle)", type: "bool" },
      { key: "active", label: "Active", type: "bool" },
    ],
  },
  {
    id: "modules",
    fields: [
      { key: "promotion_id", label: "Promotion", type: "select", source: promotion, required: true },
      code,
      name,
      { key: "has_repeaters", label: "Avec redoublants", type: "bool" },
      { key: "hours_cm", label: "Heures CM", type: "number" },
      { key: "hours_td", label: "Heures TD", type: "number" },
      { key: "hours_tp", label: "Heures TP", type: "number" },
      { key: "coordinator_teacher_id", label: "Coordinateur", type: "select", source: teacher },
    ],
  },
  {
    id: "session-requirements",
    defaults: { sessions_per_week: 1, duration_slots: 1, start_week: 1 },
    fields: [
      {
        key: "module_id",
        label: "Module",
        type: "select",
        required: true,
        source: byCode("modules", (r) => `${r.promotion_code} — ${r.code} ${r.name}`),
        show: (r) => `${r.promotion_code} — ${r.module_name}`,
      },
      { key: "kind", label: "Type", type: "select", options: kinds, required: true },
      {
        key: "audience_ids",
        label: "Audience",
        type: "multi",
        source: byCode("student-groups", (r) => r.name),
        show: (r) => r.audience_label,
      },
      { key: "teacher_ids", label: "Enseignants", type: "multi", source: teacher, show: (r) => r.teachers.join(" / ") },
      { key: "sessions_per_week", label: "Par semaine", type: "number" },
      { key: "duration_slots", label: "Créneaux", type: "number" },
      {
        key: "room_type_ids",
        label: "Types de salle acceptés",
        type: "multi",
        source: byCode("room-types", (r) => r.name),
        show: (r) => r.room_types.join(", "),
      },
      { key: "fixed_room_id", label: "Salle imposée", type: "select", source: room },
      { key: "preferred_room_id", label: "Salle préférée", type: "select", source: room, formOnly: true },
      { key: "sharing_key", label: "Clé de mutualisation" },
      { key: "start_week", label: "Semaine de début", type: "number", formOnly: true },
      { key: "is_rotation", label: "Rotation", type: "bool", formOnly: true },
    ],
  },
  {
    id: "external-reservations",
    termParam: true,
    fields: [
      { key: "room_id", label: "Salle", type: "select", source: room, required: true },
      { key: "day", label: "Jour", type: "select", options: dayOptions, required: true },
      time("start_minute", "Début"),
      time("end_minute", "Fin"),
      { key: "owner_label", label: "Occupant", required: true },
    ],
  },
];
