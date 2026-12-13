<div align="center">

# 🗓️ FSAT Timetabler

### Conflict-free university timetables, generated in minutes

Constraint programming · real-time drag and drop · PDF and Excel exports

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![OR-Tools](https://img.shields.io/badge/OR--Tools-CP--SAT-4285F4?logo=google&logoColor=white)
![React](https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=black)
![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?logo=typescript&logoColor=white)
![Tailwind CSS](https://img.shields.io/badge/Tailwind-06B6D4?logo=tailwindcss&logoColor=white)

[Français](#-en-bref) · [العربية](#-باختصار) · [Features](#-features) · [Quick start](#-quick-start) · [Architecture](#-architecture)

<img src="docs/screenshots/simulator.png" alt="Drag-and-drop timetable simulator" width="100%">

</div>

> [!NOTE]
> This repository is being published **step by step**, so some folders may still be on their way.
> All teacher names are **anonymised** demo values (`ENS001`, `ENS002`…).

---

## 🎯 The problem

A faculty shares its rooms with two other institutions. Timetables are built by hand, so room clashes,
overlapping year groups and overloaded days are easy to miss. FSAT Timetabler places every session with a
constraint solver, shows conflicts while you edit, and exports the result.

| Measured on the demo data | |
|---|---|
| Sessions placed | **227 / 227** |
| Promotions · rooms · teachers | 16 · 37 · 73 |
| Hard conflicts | **0**, within a 90 s limit |
| Checking a manual move | about 17 ms through the API |

## ✨ Features

| | |
|---|---|
| 🧠 **Generate** | OR-Tools CP-SAT in three phases: times, rooms, then large-neighbourhood improvement |
| 🖱️ **Simulate** | Drag a session: cells show free, worse, conflict or impossible |
| 🛠️ **Repair** | Fix a conflicting move while changing as few other sessions as possible |
| 🔍 **Explain** | Every violation names the rule, the people or rooms involved and a suggestion |
| 📥 **Import** | Excel with located error reports, preview, then all-or-nothing commit |
| 📤 **Export** | PDF and Excel per promotion, teacher, room, semester calendar |
| 🗂️ **Version** | Drafts, simulations, comparison, publishing |
| ⚙️ **Configure** | 32 hard and soft rules, weights and profiles editable in the app |

<table>
<tr>
<td width="50%"><img src="docs/screenshots/dashboard.png" alt="Dashboard"></td>
<td width="50%"><img src="docs/screenshots/generate.png" alt="Generation with live progress"></td>
</tr>
<tr><td align="center"><b>Dashboard</b></td><td align="center"><b>Live generation</b></td></tr>
</table>

## 🚀 Quick start

Requirements: Python 3.12, [uv](https://docs.astral.sh/uv/), Node.js 20+, and Edge or Chrome (PDF export).

```bash
python tasks.py setup    # install dependencies
python tasks.py serve    # create the database, load demo data, build the UI
```

Open <http://127.0.0.1:8000> and sign in with `admin@fsat.ma` / `admin123!`.

> [!WARNING]
> That account is for local development only. In production set `FSAT_APP_ENV=production`,
> `FSAT_SECRET_KEY` and `FSAT_ADMIN_PASSWORD` (see [`.env.example`](.env.example)); the server
> refuses to start with the default values.

| Command | Does |
|---|---|
| `python tasks.py dev` | API with reload and Vite dev server |
| `python tasks.py test` | backend and frontend tests |
| `python tasks.py lint` | ruff, mypy --strict, tsc, eslint, prettier |
| `python tasks.py solve-demo` | generate a timetable from the command line |

## 🏗 Architecture

```mermaid
flowchart LR
    X[Excel workbook] --> I[Importer<br/>checks + preview]
    I --> DB[(SQLite)]
    DB --> S[CP-SAT solver<br/>time → rooms → LNS]
    S --> V[Timetable version]
    V <--> U[Simulator<br/>React + dnd-kit]
    U <--> R[Real-time validator]
    V --> E[PDF · Excel]
    C[[32 constraint classes]] --> S
    C --> R
```

Each rule is written **once** and used twice: by the solver and by the real-time validator. Tests check
the two against each other.

```
backend/app/
  domain/       rules and validator (no solver dependency)
  solver/       CP-SAT model, phases, repair, diagnosis
  importers/    Excel, pole bookings, observed timetable
  exporters/    PDF and Excel
  api/v1/       REST API (docs at /api/docs)
frontend/src/   React application
```

## 📘 Illustrated guide

[`frontend/public/guide.html`](frontend/public/guide.html) explains the app in **French, Arabic and
English**, with two interactive simulations. Download it and open it in a browser, or use the **Guide**
button inside the app.

<img src="docs/screenshots/guide.png" alt="Illustrated guide" width="100%">

## 🇫🇷 En bref

Application de génération d’emplois du temps universitaires sans conflit : import Excel, solveur de
contraintes, simulateur glisser-déposer et exports PDF/Excel. L’interface est en français.

## 🇲🇦 باختصار

<div dir="rtl">

تطبيق لإعداد جداول الحصص الجامعية دون تعارض: استيراد من Excel، محرّك قيود، محاكاة بالسحب والإفلات، وتصدير
PDF وExcel.

</div>

## 🧭 Known limits

- Some overlaps between linked year groups are unavoidable, so that rule is soft by default.
- Room capacity is only as reliable as the headcounts entered.
- The interface is in French only; SQLite is the tested database.
- Details in [`CHANGELOG.md`](CHANGELOG.md).
