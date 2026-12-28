# AMS_Telemetry — SD log parser and telemetry viewer (localhost)

Local web viewer for the AMS SD recordings (`*.bin`, log format v3). Upload a
recording and the server decodes it with the parser in `src/AMS_Parser/`
([docs/Parser.md](docs/Parser.md)) into a dated session folder with every CSV,
then shows **everything the bike records**:

- GPS track coloured by speed (blue = slow, green, yellow, red = fast);
- speed, rpm, throttle, torque (demand / actual);
- Id / Iq (target / measured), Ud / Uq, motor RMS current;
- battery voltage (Sevcon and BMS), battery current and power;
- cells (min / max, the 28 cells on demand, imbalance);
- temperatures (motor, heatsink, the 10 pack NTCs, MCU), 12 V and the SD logger.

![AMS Telemetry](docs/screenshot.png)

> **Origin.** Version 2.0.0 replaced the earlier AMS Telemetry Studio with the
> viewer developed on the Testing_FK1 board (FK1_Viewer 1.2.0). Both boards
> write the same log format v3, so the same code reads both: on an FK1
> recording the pack NTCs 6–10 show as gaps (that board has 5). Development of
> the viewer continues **here**.

## Run

**From Windows:** `AMS_GitHub\windows\telemetry\launch_telemetry.bat`. It uses
the Windows Python (3.10+, `python` or `py` on PATH):

- **First run:** creates `.venv/` here and installs `requirements.txt`. This
  needs internet once. `.venv/` is git-ignored; delete it to reinstall.
- **Every run:** starts the viewer and opens http://localhost:8000. Close the
  window to stop it.
- **Arguments:** extra ones go to `run.py`, e.g. `launch_telemetry.bat --port 8060`.

**From WSL / Linux:** `AMS_GitHub/linux/runTelemetry.sh`. It keeps its venv in
`~/.venvs/AMS_Telemetry` (outside the repo, so it never mixes with the Windows
`.venv/`). Or by hand:

```bash
cd AMS_GitHub/tools/analysis/AMS_Telemetry
python3 run.py            # opens http://localhost:8000 (the Windows browser from WSL)
```

| Option | Use |
|---|---|
| `--port 8000` | another port |
| `--host 127.0.0.1` | default: only this PC can open it. Use `0.0.0.0` to open it from another device (anyone on the network could upload) |
| `--logs DIR` | sessions folder (default `tools/analysis/AMS_Telemetry/logs`) |
| `--no-browser` | don't open the browser |

Needs Python ≥ 3.10 with `fastapi`, `uvicorn`, `python-multipart` and `numpy`.
Works **offline**: the libraries are in
`frontend/vendor`, and the track is drawn without map tiles. The *Satélite*
button adds Esri imagery only when there is internet. Zoom goes to 22
(~2 m scale bar); past z19 the photo is scaled up, so it gets blurry.

**Only the CSVs** (no browser): `python3 parse_log.py -i FILE.bin [-o OUT_DIR]`
writes one CSV per record type and prints the integrity summary
([docs/Parser.md](docs/Parser.md)).

## Sessions

Upload a `.bin` with **Subir .bin**, by dropping it anywhere on the page, or
with **Importar** in *Sesiones* for a `.bin` already lying in `logs/`. A **RaceBox
CSV export** (GPS + IMU, no inverter or battery) is uploaded the same way
(`racebox.py`): its laps start at the finish line of the box, and the lean angle it
measured moves the 3D bike instead of the estimate. For a `.bin` the server creates:

```
logs/2026-01-01_10-00-04/                  date of the first GPS fix (else the file name, else the upload time)
    20260101_100004.bin                     the recording
    gps.csv inverter.csv bms.csv adc.csv    every table AMS_Parser decodes (same CSVs as parse_log.py)
    ivt.csv can_raw.csv logger_stats.csv …
    summary.txt                             the AMS_Parser summary (lost records, SIM flag…)
    session.json                            metadata (sha256, duration, firmware…)
    .cache/arrays.npz                       viewer cache (rebuilt if deleted)
```

- **Same name, different file:** the folder gets `_2`, `_3`…
- **Same file again:** it is recognised by its sha256 and the existing session
  opens.
- **Downloads:** *Descargas* gives each CSV, the `.bin`, or a zip of the
  whole folder.
- **Git:** `logs/` is git-ignored.

**Sessions page** (*Sesiones*): every session in a table grouped by day,
with its name, time, bike setup, number of full-throttle pulls (counted the
first time it is opened), duration and notes. Filters: text (name, DCF,
notes), day, crown, Ls. A click opens the session; **✎ Editar** opens its form.

**Bike setup of a recording** (form: ✎ in the session row, or the setup label
in the header):

- name (e.g. "T3 L40 Sat100"), crown, DCF / map, Ls (4641subA), minimum Ls
  saturation (4641sub2B), Im min (4641sub3), max modulation (4641sub1E), torque
  asked for at full throttle (Nm: the throttle scaling, set live with DVT and in no
  DCF; read it from `torque_demand_Nm` at 100 % throttle), notes;
- after an upload or import the form opens by itself, **prefilled with the
  previous session's setup**: if nothing changed, *Guardar* is one click;
  *Configuraciones usadas* lists every combination used so far;
- stored as `"setup"` in the session's `session.json` (with `edited_at`); the
  recording, the CSVs and the folder name are never changed, so links
  (`#s=<folder>`) keep working. Edit it again any time to correct a mistake;
- shown in the header and the sessions table.

## Team database (shared folder in Google Drive)

Everybody runs the viewer on their own PC, but the recordings, names, bike
setups, notes and finish lines are shared through **one folder of the team
Drive**. There is no server and no password: whoever can edit that folder is in.

**Set up, once per PC:**

1. Install [Google Drive for desktop](https://www.google.com/drive/download/) and sign in.
2. If the team folder is under *Shared with me*, right click → *Organise* → *Add
   shortcut* → *My Drive*, so that it shows in the file explorer.
3. In the viewer: *Sesiones* → *Base de datos del equipo* → **Conectar**: your name
   (stored with every change) and the path of the folder. The first person gives an
   **empty** folder and it becomes the database; the rest give the same folder.
4. **Compartir N sesiones de este PC** sends what you already had.

From then on:

- a new recording is shared when it is uploaded (simulated ones are not);
- recordings of the others show as **en Drive**, with their setup and notes; a click
  downloads and decodes them, so nobody stores what they do not open;
- a saved setup, note or finish line reaches the others when Drive syncs, the next
  time they open *Sesiones* or a session;
- a change file that is missing (Drive half synced) never clears what this PC has: a cleared field is written as `null`;
- without internet everything works as before; the changes wait on the PC and are
  sent later.

**In the folder** (`src/AMS_Viewer/shared.py`): `grabaciones/` has the raw `.bin`
plus a small `.json` for each; `cambios/` has one file per edit with author and time.
Nothing is overwritten: the newest value of each field wins, so two people editing at
once do not lose anything unless they change the same field, and the old value stays
on disk. Do not rename or delete files in there by hand. Joining with a session the
team already has: the team's values win, yours fill the gaps, and your previous ones
stay in `session.json` (`before_sharing`).

`modelo/moto.glb` (optional) is the 3D bike of the animation; see *Animation*.

From WSL the Drive letter is not mounted by default: use the Windows launcher.

## Summary and laps (top of the page)

- **Summary** (left), for the whole session or for the selected lap: km,
  time moving, top speed, max estimated lean to each side, max rpm, max current, pack voltage at the start and
  at the end, Wh/km, max temperatures (motor, heatsink, pack NTC) and max cell
  imbalance.
  - Limits colour the values amber or red.
  - With the map hidden (*Mapa* or `M`) the summary fills the width with
    large figures.
- **Energy source:** the Sevcon battery current and voltage (TPDO3; the bike
  has no IVT-S), integrated over time and skipping gaps. Distance comes from
  the GPS fixes.
- **Lap tower** (right): every lap with its time, the gap to the best, km, Ah
  and top speed.
  - **Purple** is the best lap and **green** a lap that beat every earlier
    one. The bar under each lap shows its relative pace.
  - The out lap and the in lap are listed but not ranked. Neither is a **cut
    lap** (*no cuenta*): its distance is more than 10 % away from the median
    lap (through the pits, a short-cut). *Comparar vueltas* uses the same rule.
  - **Click a lap** to zoom every chart to it. The map highlights it and the
    summary switches to it; *Ver sesión*, `0` or `Esc` go back. The link
    `#s=<session>&lap=N` opens a session on that lap.
- **Finish line:** proposed automatically, as the point passed at speed early
  on that gives the most laps.
  - **Mover meta**, then a click on the map, sets it by hand. It snaps to the
    track and the riding direction and is saved in `session.json`.
    *Volver a automática* undoes it.
  - Laps are timed by interpolating between the GPS fixes (20 Hz, RMC only). A crossing
    must be in the riding direction and within ±15 m of the line, and two
    crossings less than 15 s apart count as one.
  - When the real circuit finish coordinates are known they can become the
    default.

## Animation

**Animación** (top bar, key `A`; link `#s=<session>&v=anim`) puts the bike in 3D
in the place of the map, riding the selected lap (which repeats) or the whole
session. The charts and the values strip follow it; paused, it follows the cursor
of the charts.

- `space` plays / pauses, ×0.25 to ×4. Four cameras; drag turns them, the wheel zooms.
- **Lean angle** (`motion.py`, channel `gps.lean_deg`, + = right): *lean = atan(v ×
  yaw rate / g)* on a 1 s fit of the GPS path. It is an **estimate**, not a
  measurement: it is the lean of bike and rider together, so it does not know how far
  the rider hangs off or how wide the tyre is, and quick flicks come out smoothed. The
  same formula with the GPS course instead of the positions gives the same within
  about 1° (median; 4° for 95 % of the points; 9 sessions of 2026-12-12). A real
  figure needs an IMU.
- **Display:** lap clock and slope of the road, throttle, torque and power (blue when the
  motor brakes), speed and revs, temperatures of motor, inverter and battery (hottest
  NTC) in amber / red at the limits of the viewer, pack voltage and current. On the
  charts, a dot on every line marks the instant of the bike.
  *Más datos* adds Iq, Id, motor current, modulation index and the lowest cell.
- **Ghost** (selector *Fantasma*, `js/ghost.js`): another lap rides along as a see-through bike,
  with its line on the road in the same colour.
  It can be the best lap, any lap of the session, or one of **another session** of this PC at the
  same place. It is drawn where it was at the **same time** since the line. The gap (+ = slower than the
  ghost) is always the one at the same place of the track. Its figures, in its colour next to yours, are the
  ones at the **same place** (*Mismo punto*: how each one rides it) or at the **same time** of the lap
  (*Mismo instante*: what the blue bike is doing): buttons on its card or key `G`, kept on the PC.
  - Every session has its own finish line, so the laps of the others are timed at the line of the open
    one (`ghosts.py`): their times can differ from those of their own lap tower.
  - On a known circuit the same place is found by the metres along the road (`road_m`). Metres
    ridden change with the line taken: matching by them put the same corner up to 20 m apart
    (1 s) on FK1. *Comparar vueltas* still matches by metres ridden, so its Δ can differ in the
    middle of a lap; at the finish both give the lap time difference.
  - The GPS error (1 to 4 m, not the same in each session) is in it: do not compare lines by the decimetre.
- **Rider** (button *Piloto*, `js/rider_pose.js` + `js/rider.js`): a dummy in race
  leathers, **not recorded**. Its posture is worked out from the ride: tucked behind the
  screen with the knees against the tank when upright, sits up to brake, hangs off with the lean (all the way from 38°,
  starting 0.3 s before the bike). The knee slider rests on the asphalt or the kerb and
  folds in if the bike leans more: it never goes through (tested on the whole mesh). Do
  not read riding technique from it. The figure, `frontend/vendor/rider/rider.glb`, is
  made by `scripts/build_rider.py`: run it again after changing `REST` or the bones.
- **The team's rider:** `piloto.glb`, kept and shared like `moto.glb` (below) and just as private:
  the same figure painted with the real suit and helmet. `python scripts/build_rider.py
  --livery FOLDER logs/.compartido/piloto.glb` makes it from the suit PDF and three helmet
  photos (`scripts/rider_livery.py`, whose numbers are measured on those files). Without it the plain rider is drawn.
  Simplified: no photo of the helmet front (white chin bar) nor of what the visor hides,
  logos stretch where the suit bends, gloves and boots are plain black.
- **Cost** (MotorLand lap at 1902x947, Chrome, 2026-12-28): with bike and team rider 3.3 ms of
  GPU per picture on an Intel UHD (13th gen), 1 ms on an RTX 4060; about 5 % of the CPU
  of an i7-13620H; nothing while paused. A ghost adds 0.8 ms on the Intel UHD (measured on FK1). Kept low by: at most 60 to 80 pictures a second, no
  `transmission` materials (three.js would draw the scene twice), rider of 48 000 triangles
  (`BODY_TRIANGLES`). Most of what is left is the bike model, 244 000 triangles.
- **Not shown because it is not recorded:** suspension and steering.
- **Circuits** (`src/AMS_Viewer/circuits/`, `circuits.py`): recognised by the GPS; anywhere
  else a flat 9 m road is drawn under the ride. The selector next to the speed shows
  any circuit with a **sample lap, which is made up, not telemetry**.

  | | FK1 (layout since September 2024) | MotorLand Aragón (FIM) |
  |---|---|---|
  | Road | edges measured on the 2025 aerial photo of the Junta de Castilla y León; 10 to 15 m wide | edges measured on the IGN aerial photo; 5079 m against the official 5077.65 m |
  | Kerbs | detected on the photo (white and black) | detected on the photo |
  | Heights | terrain model older than the works, about 2 m in all | terrain model, 50 m between lowest and highest |

  FK1: the layers of IGN (July 2023), Esri (May 2024) and Bing (2022) still show the old
  layout, and so does the satellite view of the map of the viewer. Heights come
  rounded to 1 m in a 5 m grid and are smoothed along the road: good for the hills, not
  for bumps or camber.
  On a known circuit the ride is **drawn on the road**: the GPS is 1 to 4 m off, which put
  some apexes on the grass, so its slow drift is taken off and what is still outside is
  eased in (`keep_on_road`). Excursions over 5 m (box, run-off) stay as recorded. Only the drawing
  changes: laps, map, speed and lean use the recorded positions. So the distance to the kerb
  in the animation is not a measurement.
  Sources: Ortofoto 2025 ITACyL, Junta de Castilla y León; PNOA photo and MDT height model, CC-BY 4.0 [scne.es](https://www.scne.es);
  © OpenStreetMap contributors (ODbL) for the MotorLand centre line.
- **The bike:** `modelo/moto.glb` in the team folder. The viewer keeps a copy in
  `logs/.compartido/moto.glb`; without it a simple bike is drawn. It is the team's
  design with its sponsors, so **never commit it: this repository is public**. Format: glTF, metres,
  nose to −x, y up, nodes `wheel_front` and `wheel_rear` with their origin on the axle.
- `js/bike3d.js` and three.js are only loaded when the animation opens.

## Using it

| | |
|---|---|
| **Zoom** | drag horizontally on any chart: every chart zooms to the same window and the data is fetched again at the new resolution (raw 50 Hz samples when zoomed in) |
| **Whole session** | double click, `0` or *Zoom total* |
| **Cursor** | synced across every chart. The sticky **values strip** (`H`) shows time, lap, time into the lap and the key values at the cursor; the chips show each chart's values. Amber / red only when a limit is crossed |
| **Map** | the marker follows the cursor. Click the track to move the cursor there. The chequered line is the finish. Drag to pan, wheel or `+ −` to zoom. *Mapa* or `M` hides it, *Resumen* or `R` hides the whole top area |
| **Map: rotate and full screen** | `⟲ ⟳` turn it 15° at a time; the angle button puts north up again. *Meta horizontal* turns it so the finish straight is horizontal (press again for the other way), as seen from the box. The angle is kept for every session (same circuit). `⤢` opens the map full screen, `Esc` or `✕` closes it |
| **Maximize** | `⤢` or `F` (panel under the mouse); `Esc` restores |
| **Panels** | `↑ ↓` reorder, `▾` fold, `✕` hide. *Gráficas* brings them back; *Restablecer todo* resets. Chips switch channels on / off |
| **Add data to a chart** | `＋` on any chart lists every recorded channel (searchable). A channel with the chart's unit shares its axis; another unit gets a right-hand axis (two units at most). Added channels show a `✕` on their chip to remove them |
| **Your own charts** | *＋ Añadir una gráfica* (below the charts, or in *Gráficas*) creates an empty chart; fill it with `＋`. Click its title to rename it, `✕` deletes it |
| **Layout** | order, toggles and map / values visibility are kept in the browser (localStorage) |
| **Keys** | `← →` pan · `+ −` zoom around the cursor · `M` map · `H` values · `T` modo tele · `?` help |

**Comparar vueltas** (button in the top bar, *Comparar* in the lap tower,
key `V`, `Esc` to go back; link `#s=<session>&v=laps`). The timed laps of
the open session overlaid **against the metres from the finish line**, to
see where one lap gains or loses against another.

- Each lap is scaled to the length of the reference lap, so the same corner
  falls at the same metre even with a wider line. On the 12-12 sessions the
  speed minimums of a corner line up within about ±15 m (GPS at 20 Hz).
- First chart: **time difference** with the reference (climbs = that lap
  loses time there, drops = it gains). At the end of the lap it equals the
  lap time difference of the tower. Then speed, throttle, par (real /
  pedido), rpm, battery current, Id (real / consigna) and Vbat.
- Reference = the fastest lap of normal length (a cut lap, e.g. through the
  pits, is ±10 % off the median length and is flagged, not used); `ref.`
  on any lap changes it. The reference and the two fastest laps after it
  are ticked at the start; up to 7 at a time, one colour each.
- Drag on a chart to zoom a stretch on all of them, double click for the
  whole lap. The table at the top and a mini map of the reference lap
  (marks every 250 m, turned like the main map) follow the cursor.
- Same chart buttons and keys as the main charts (↑ ↓ ▾ ⤢, `F` / `Esc`; order and
  folding remembered). The lap list on the left folds (◀ / ▶).
- Where the GPS dropped out the lines break: no value is made up.

**Modo tele** (key `T`; link `?tv=150`). The same viewer scaled up to be read
on a TV in the box: `T` cycles 150 / 175 / 200 % / normal and reloads the page
(the session stays). The scale is in the URL, so a second window on the TV
can be scaled while the laptop one stays normal. `js/tv_boot.js` sets CSS zoom
on the page and scales `devicePixelRatio` by the same factor before uPlot
loads, so the charts are drawn sharp at the TV resolution; mouse positions
are corrected (one line in `vendor/uPlot.iife.min.js`, see
`vendor/LICENSES.md`). F11 = browser full screen.

**Panels.** Each panel has one unit and one y axis. A second axis appears
only when you add a channel with another unit (and in Tensiones Ud / Uq, for
the modulation index).

**Battery charge and energy** (Ah, kWh). The bike has no IVT-S, so they come
from the Sevcon battery current and voltage (TPDO3, every 20 ms): Ah = integral
of the current, kWh = integral of V × I (trapezoids; a gap of lost frames adds
nothing). Net values: regen, if the map allows it, counts down. They show in:
- the summary: Carga gastada (Ah and % of 75 Ah, the capacity test of
  2026-12-10, `PACK_CAPACITY_AH` in `stats.py`) and Energía gastada (kWh and
  Wh/km); the same for a selected lap;
- the lap tower: Ah and Wh of each lap;
- the chart «Carga y energía gastadas»: the running total since the start of
  the recording (Ah left axis, kWh dashed on the right; with a steady pack
  voltage the two lines lie together);
- the sessions table: Ah and kWh of each recording (worked out the first time
  it is opened, stored in its `session.json`, «—» until then) and the day
  total (SIM recordings left out). The total does not know about charging in
  between: take that off by hand. Compare with the Ah the charger puts back
  to know how far to trust the Sevcon current.

**Computed channels** (`derived.py`, not sent by the Sevcon): power, Is, Is target, |U|,
U máx, modulation index, apparent Lq, charge and energy used. Id, Iq, Ud and Uq are phase RMS (checked
on the 2026-12-10 run: 3 · 5 · ψ · Iq gives the torque the Sevcon reports), so
the most the inverter can apply is Vbat/√6. Each one uses the rows of the
frame that carries its fastest input; a missing input is a gap.

| Panel | Channels |
|---|---|
| Velocidad | GPS speed |
| RPM | rpm (amber line at 4500, red at 6000) |
| Acelerador | throttle |
| Par | demand (dashed), actual |
| Corrientes Id / Iq | targets (dashed), measured, motor RMS (off by default) |
| Corriente de estator Is | Is = √(Id² + Iq²) and its target √(Id cons² + Iq cons²) (dashed); the Sevcon limits Is with Is max (4641sub2) |
| Tensiones Ud / Uq | Ud, Uq, \|U\| = √(Ud² + Uq²), U máx = Vbat/√6 (dashed) and the modulation index \|U\| / U máx in % on the right axis: ~95–100 % and flat = voltage limited, the Sevcon is in field weakening |
| Inductancia aparente Lq | −Ud / (ωe · Iq), ωe = 5 · rpm · 2π/60 (Rs · Id neglected); only where \|Iq\| ≥ 50 A and rpm ≥ 500 |
| Tensión batería | Sevcon battery V, BMS pack V |
| Corriente batería | Sevcon battery current |
| Potencia | Sevcon V × I |
| Celdas | min / max + "28 celdas" (limit lines 2.50 / 3.00 / 4.20 / 4.25 V, BMS_OK trip 2.70 / 4.30 V dotted) |
| Desequilibrio | cell delta |
| Temperaturas motor / inversor | motor (amber from 90, red from 111 °C), heatsink (amber from 61, red from 80 °C), MCU |
| Temperaturas batería | NTC 1–10 (amber from 41, red from 55 °C), NTC max; NTC balanceo / crítica with `＋` |
| Batería 12 V | 12 V |
| Logger SD | max write / sync ms |
| IVT-S (no montado) | only if the file has IVT-S frames (simulation) |
| Your charts | whatever you add with `＋` |

**Data rules (nothing invented):**

- An empty value (open NTC, sensor not fitted) is a gap, never a 0.
- Inverter channels use only the frames that carry them, so every point is a
  real CAN frame.
- GPS speed and the track only count where there is a fix.
- GPS on the CAN time: one row per GPS epoch (the firmware up to 2026-12-12
  logged each epoch 2-3 times, late), placed at the moment it was measured =
  its UTC on the board clock minus the receiver delay, 0.13 s
  (`gps_time.py`, measured against motor rpm). Speed and rpm then agree within
  ±0.03 s.
- Records lost on the board show as breaks in the lines, plus a banner.
- Files recorded in simulation show a striped **DATOS SIMULADOS** banner.

**Limits** (`src/AMS_Viewer/limits.py`): the cell voltages and the BMS
cell-voltage fault trip (dotted, 2.50 / 4.25 V) come from the AMS firmware
(`Core/Inc/AMS_BmsConfig.h`, `Core/Inc/Algorithms/AMS_bms_safety_algorithms.h`)
and `tests/test_limits.py` fails if they drift apart. rpm, motor / heatsink /
cell temperatures, the 3.00 V cell warning and the pack voltages are the bike
dashboard limits (Testing_FK1), pinned in the same test.

## How it works

- **Backend** (`src/AMS_Viewer/`, FastAPI):

  | File | Job |
  |---|---|
  | `store.py` | session folders, file names, dedup, import |
  | `shared.py` | team database in a shared folder: recordings, one file per edit, outbox |
  | `data.py` | CSV → numpy arrays per channel, plus the cache |
  | `racebox.py` | RaceBox CSV export → `gps.csv` + `racebox.csv` |
  | `channels.py` | labels, units, domains |
  | `derived.py` | computed channels (power, Is, \|U\|, U máx, modulation index, Lq) |
  | `motion.py` | smoothed path, heading and lean angle from the GPS |
  | `animation.py` | what the 3D animation draws, 20 times a second |
  | `ghosts.py` | laps of other sessions timed at the finish line of the open one |
  | `circuits.py` | known circuits: road, kerbs and heights under the ride, sample lap |
  | `pulls.py` | counts the full-throttle pulls (Pasadas column) |
  | `lapcompare.py` | laps on a grid every 5 m from the line, scaled to the reference lap (Comparar vueltas) |
  | `decimate.py` | min/max per bucket, so peaks are never lost |
  | `limits.py` | the limits above |
  | `app.py` | the API |

- **API:** `GET /api/sessions`, `POST /api/sessions` (upload),
  `POST /api/sessions/import`, `GET /api/sessions/{id}` (catalog),
  `POST …/share`, `PUT /api/shared` (team folder), `POST /api/shared/fetch`,
  `PUT …/setup` (bike setup, validated), `GET /api/setups` (setups used),
  `…/series?ch=&t0=&t1=&n=`, `…/at?t=`, `…/track`, `…/motion` and `…/ghosts` (animation), `GET /api/bike-model`, `GET /api/rider-model`, `GET /api/circuits`, `/api/circuits/{id}` and `…/sample`, `GET /api/version`, `…/lapcompare?ref=&laps=`, `…/files`, `…/zip`.
- **Frontend** (`frontend/`, plain ES modules, no build):
  - uPlot 1.6.30 for the charts, Leaflet 1.9.4 for the map (`vendor/LICENSES.md`);
  - `charts.js` for zoom, cursor and layout;
  - `chart_panel.js` for one panel;
  - `lap_view.js` for Comparar vueltas, `lap_map.js` for its mini map;
  - `anim.js` for the animation panel, `ride.js` for its playback, `ghost.js` for the other lap, `bike3d.js` for the 3D scene (three.js 0.170);
  - `tv_boot.js` for the modo tele scale;
  - `sessions.js` for the sessions page, `team_db.js` for its team database strip, `setup.js` for the bike setup form and labels;
  - `map.js`, `hud.js`, `app.js`.
- **Look:**
  - dark (graphite) and light theme: button in the top bar, remembered in the
    browser; the first time it follows the system. Both sets of colours are in
    `css/viewer.css`, `js/theme.js` switches them;
  - team logo (`frontend/img/`, white on dark, black on light) and the viewer
    version next to it (`__version__` in `src/AMS_Viewer/__init__.py`, the same
    as `pyproject.toml`; a test checks it);
  - one signature colour, the green of the team logo (`#3cad49`), kept
    for what matters now (main button, selected lap, cursor);
  - timing purple and green only in the lap tower;
  - typeface IBM Plex Sans (variable, OFL, `vendor/fonts`), tabular figures,
    compact sizes (13 px text) so it fits a laptop at 125–150 % Windows
    scaling;
  - series use a colour-blind-checked categorical palette (7 slots, one set per
    theme with the same clashing pairs), and
    red / amber are reserved for limits;
  - **every channel keeps its colour in every chart** (`panels.js`: its
    `slot`); a channel added with `＋` keeps it too unless that chart already
    uses it. d axis = blue and q axis = orange in Id / Iq, Ud / Uq and Lq;
    U máx is a grey dashed reference line;
  - slots were picked so no chart repeats the colour of the chart above or
    below (except the d / q pairs) and no chart mixes two slots that are hard
    to tell apart (`SLOT_CLASHES`, from the dataviz palette validator:
    normal-vision ΔE < 15 or colour-blind ΔE < 8). Only three slots at a time
    never clash, so Ud / Uq (4 lines) and the 10 NTCs share some colours
    pairs: read them from the chips and the cursor values.

  Designed with Anthropic's `frontend-design` skill (installed in
  `~/.claude/skills`).
- **Laps and summary:** `laps.py` (finish line, crossings) and `stats.py`
  (energy, distance, extremes per window). API: `GET …/laps`,
  `PUT …/gate {lat, lon}`, `DELETE …/gate`.

## Tests

```bash
python3 -m pytest -q      # 174 tests: parser (tests/parser: log format vs the firmware headers, CAN decoding, CSVs),
                          # store, team database, setups, data, pulls, decimation, laps / energy, lean angle, circuits, lap compare, API, limits,
                          # frontend served, frontend logic (tests/js, run with Node when installed; tests/js/lib/page.mjs = a small fake page)
```

The tests build synthetic recordings with
`tests/parser/logwriter.py`, the same writer the parser tests use.
`tests/parser/test_log_format.py` reads `Core/Inc/Algorithms/AMS_log_format.h`
and `Core/Inc/AMS_BmsConfig.h` of AMS_GitHub: a firmware layout change fails it.
