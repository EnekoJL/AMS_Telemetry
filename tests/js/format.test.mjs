// Numbers and times as the viewer writes them (frontend/js/format.js).
import assert from "node:assert/strict";
import { escapeHtml, fixed, fmtDuration, fmtLap, fmtNum, fmtTime, fmtValue, limitClass, rampColor, setLimits } from "../../frontend/js/format.js";

// rounded before it is split: never 60 seconds
assert.equal(fmtLap(59.996), "1:00.00");
assert.equal(fmtLap(119.998), "2:00.00");
assert.equal(fmtLap(83.139), "1:23.14");
assert.equal(fmtLap(null), "—");
assert.equal(fmtDuration(119.7), "2 min 0 s");
assert.equal(fmtDuration(59.6), "1 min 0 s");
assert.equal(fmtDuration(42.2), "42 s");
assert.equal(fmtTime(59.97), "1:00.0");
assert.equal(fmtTime(59.94), "0:59.9");
assert.equal(fmtTime(3599.99), "1:00:00");
assert.equal(fmtTime(-61.5), "-1:01.5");
assert.equal(fmtTime(-0.01), "0:00.0");
assert.equal(fmtTime(NaN), "—");

// no minus zero
assert.equal(fixed(-0.004, 2), "0.00");
assert.equal(fixed(-0.006, 2), "-0.01");
assert.equal(fmtValue(-0.3, "inverter.rpm", "rpm"), "0");
assert.equal(fmtValue(undefined, "x", "V"), "—");
assert.equal(fmtNum(-0.01), "0,0");
assert.equal(fmtNum(-1.25, 2), "-1,25");

setLimits([{ channels: ["bms.ntc_*_C"], amber_hi: 45, red_hi: 60 }, { channels: ["bms.cell_min_V"], amber_lo: 3, red_lo: 2.5 }]);
assert.equal(limitClass("bms.ntc_3_C", 44.9), "");
assert.equal(limitClass("bms.ntc_3_C", 45), "warn");
assert.equal(limitClass("bms.ntc_3_C", 60), "crit");
assert.equal(limitClass("bms.cell_min_V", 2.5), "crit");
assert.equal(limitClass("bmsxntc_3_C", 99), "");              // the dot is a dot
assert.equal(limitClass("bms.ntc_3_C", null), "");

assert.equal(rampColor(-1), rampColor(0));
assert.equal(rampColor(0), "rgb(59,76,192)");
assert.equal(rampColor(1), "rgb(232,51,59)");
assert.equal(escapeHtml(`"><img onerror='x'>&`), "&quot;&gt;&lt;img onerror=&#39;x&#39;&gt;&amp;");
console.log("ok");
