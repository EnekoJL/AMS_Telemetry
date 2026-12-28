# Third-party files (copied from AMS_GitHub tools/AMS_Telemetry)

One local change: in `uPlot.iife.min.js` the mouse offset
`l.clientX-ci.left` / `l.clientY-ci.top` is divided by `FK1_TV_ZOOM`
(`js/tv_boot.js`), because with CSS zoom the browser gives the mouse and the
plot rectangle in zoomed pixels while uPlot works in CSS pixels. Keep it if
uPlot is updated.

| File | Library | Version | License |
|---|---|---|---|
| `uPlot.iife.min.js`, `uPlot.min.css` | uPlot, https://github.com/leeoniya/uPlot | 1.6.30 | MIT, (c) Leon Sorokin |
| `leaflet.js`, `leaflet.css`, `images/` | Leaflet, https://leafletjs.com | 1.9.4 | BSD-2-Clause, (c) 2010-2023 Vladimir Agafonkin, (c) 2010-2011 CloudMade |
| `three/` | three.js (core, GLTFLoader, BufferGeometryUtils; only the import paths changed), https://threejs.org | 0.170.0 | MIT, (c) 2010-2024 three.js authors (`three/LICENSE`) |
| `fonts/ibm-plex-sans-latin-wdth-normal.woff2` | IBM Plex Sans (variable) | fontsource 5 | SIL OFL 1.1, (c) 2019 IBM Corp. (`fonts/OFL.txt`) |

Satellite layer (optional, needs internet): Esri World Imagery,
"Tiles © Esri — Source: Esri, Maxar, Earthstar Geographics, and the GIS User
Community" (attribution shown on the map).
