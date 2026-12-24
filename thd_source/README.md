# A very low distortion 1 kHz source for testing the UPL itself

**Status: calculated only. Nothing has been built or measured yet.** (2026-12-25)

The UPL with its low distortion generator (B1) reads about −122 dB THD on itself at 1 to 2.8 V, and −95 dB at 5 V.
That is generator and analyzer together. Two small passive boxes separate them:

- **Box A, a 1 kHz filter**, goes after the generator and removes its harmonics. What the analyzer then still
  shows is its own distortion.
- **Box B, a notch**, removes the 1 kHz tone and passes the harmonics. The analyzer then has almost nothing
  to distort, so what it shows comes from the source.

Good passive parts add very little distortion, need no supply, and leave frequency and level control to the UPL.

![Schematic](schematic.svg)

![Response](response.png)

## What it should do

| Calculated at 1008 Hz | Box A | Box B |
|---|---|---|
| 1 kHz tone | −8.6 dB | −49 dB or lower with 1 % parts |
| 2nd harmonic (d2) | 39 dB lower, relative to the tone | −9.2 dB |
| 3rd harmonic (d3) | 49 dB lower | −5.3 dB |
| d4, d5 | 55, 59 dB lower | −3.5, −2.5 dB |
| Load on the generator, at least (its own 10 Ω included) | 450 Ω | 405 Ω |
| Allowed by the data sheet | > 400 Ω balanced, > 200 Ω unbalanced | same |

The generator's d2 and d3 can't be much above the −126 and −129 dB measured for the whole UPL (unless generator and analyzer
partly cancel). After box A that leaves about **−165 and −178 dB**, so the parts of the box become
the limit. I'd expect −140 dB or better from the parts below, but that is a judgement, and test 4 checks it.

With 5 % coils and capacitors and no trimming, box A still takes at least 34 dB off d2 and 44 dB off d3. No adjustment needed.

## Parts

| Part | Value | What matters |
|---|---|---|
| L1, L2 | 10 mH **air core**, about 3 Ω or less | Loudspeaker crossover coils. **No ferrite or iron core**: that would add d3. With 6 Ω the loss is 13.7 dB instead of 8.6 |
| C1, C2 | 2.2 µF + 270 nF, 5 %, **polypropylene film**, 250 V or more | No ceramic, no polyester |
| R1a, R1b | 220 Ω, 1 % metal film, 0.6 W | |
| R2a, R2b | 499 Ω, 1 % metal film, 0.6 W | |
| Ca, Cb, Cs | 4 × 100 nF, 1 %, polypropylene (Cs = two in parallel) | Or buy ten 5 % ones and pick four that match |
| Ra, Rb, Rs | 4 × 1.58 kΩ, 1 % metal film (Rs = two in parallel) | |
| XLRs, one of each per box | Neutrik **NC3FAAH1** (in), **NC3MAAH-1** (out) | These connect pin 1 to the box and the plug shell |
| Two metal boxes | see [Boards](#boards) | Aluminium, not steel |

Building:
- **Keep steel away from the coils**: no steel box, screws or brackets within about 5 cm. Magnetic steel is as bad
  as an iron core. Fix the coils with nylon screws or cable ties.
- L1 and L2 can lie flat next to each other, as on the board. Their coupling is then about 3 %, which costs at most 0.3 dB of d2.
- Solder everything in the signal path; no switches or trimmers.
- Coils pick up mains hum. So use **THD or single harmonics, not THD+N**, and keep box A away from
  transformers, the UPL's included.

## Boards

One two-layer board per box, with the XLRs on the board edges. KiCad's checks find no errors, the netlist matches the circuit above, and the
XLR holes were compared with Neutrik's drawings. **Not ordered or built.**

| | Box A | Box B |
|---|---|---|
| | ![Box A](pcb/filter/thd_filter.png) | ![Box B](pcb/notch/thd_notch.png) |
| Size | 219 × 100 mm | 99 × 100 mm |
| Order this file | [thd_filter_gerbers.zip](pcb/filter/thd_filter_gerbers.zip) | [thd_notch_gerbers.zip](pcb/notch/thd_notch_gerbers.zip) |
| Schematic | [PDF](pcb/filter/thd_filter_schematic.pdf) | [PDF](pcb/notch/thd_notch_schematic.pdf) |

Order as 2 layers, 1.6 mm, 1 oz copper; everything else as the manufacturer has it. Box A is over 100 × 100 mm, so it costs more.

What fits:
- **Coils** up to 62 mm in diameter with a bore of at least 25 mm. Drawn for the Jantzen 000-1549 (10 mH, 57 × 30 mm; the shop lists 2.8 to 2.9 Ω).
  Fix each with cable ties through the holes, or one M4 **nylon** screw in the middle. Scrape or burn the enamel off the wire ends before soldering.
- **2.2 µF**: lead spacing 27.5 mm, body up to 31.5 × 15 mm, for example WIMA MKP 4, 250 V.
- **270 nF and 100 nF**: lead spacing 5, 10 or 15 mm, body up to 18 × 9 mm.
- C1c and C2c stay empty. They are there if you ever want to move a filter stage.

The box:
- The board is 1 mm shorter than the distance between the insides of the two end panels: **220 mm for box A, 100 mm for box B**. Extruded aluminium
  cases for 100 mm wide cards have that shape; check the inside length before ordering.
- Each panel needs a 22 mm hole, its centre **12.5 mm above the top of the board** and in the middle of the board's width, and two 3.2 mm holes for the XLR's screws, 9.9 mm
  sideways and 9.9 mm up or down from the centre, in opposite corners. Which two corners differs between the two XLRs: see Neutrik's drawings for the
  [NC3FAAH1](https://www.neutrik.com/product/nc3faah1) and [NC3MAAH-1](https://www.neutrik.com/product/nc3maah-1).
- Allow about 35 mm above the board, and more over the coils if you can. Use nylon or brass standoffs, if any.
- Scrape anodising off where the XLR touches the panel, or connect the pad marked "box" to the case. Then check with a meter that pin 1 has contact
  with the case, and pins 2 and 3 don't.

To change something, edit [boards.py](pcb/boards.py) and run `sh thd_source/pcb/build.sh` (needs KiCad 10; about 10 seconds).

## Testing

Frequency **1008 Hz**, not 1000: the harmonics of 1000 Hz fall on multiples of 50 Hz, where mains hum adds to them.
B1 on, analyzer A22, 200 kΩ, dynamic mode PRECISION, balanced. Let it warm up for an hour. Take the median of 20 readings,
since single ones spread over about 5 dB.

Measure d2 and d3 separately (`<n>` = 1 for d2, 2 for d3). After `*RST`:

```
OUTP:TYPE BAL
INP:TYPE BAL
SOUR:LOWD ON
SOUR:FREQ 1008 HZ
SOUR:VOLT 5.4 V
SENS1:FUNC 'THD'
SENS:FUNC:DMOD PREC
SENS:FUNC:MMOD SEL
SENS:FUNC:DIST <n>
```

For 1, 2, 3 or 5 V at the analyzer through box A, set about 2.7, 5.4, 8.1 or 13.5 V, then correct it from the RMS reading.
The generator's limit is 20 V, so about 7 V is the most you can get.

1. **Cable only**, generator to analyzer, at 2 V and 5 V: the reference.
2. **Box B only**, generator at 2 V and 5 V. Move the generator frequency (994 to 1022 Hz) for the lowest RMS reading.
   Then take a spectrum and read the lines at 2× and 3× that frequency **in volts**: `python upl_capture.py --port ... fft --no-reset`.
   Generator distortion = 20·log10(line / generator voltage) **+ 9.2 dB for d2, + 5.3 dB for d3**.
   For scale: −126 dB d2 at 2 V is a line of 0.35 µV; −95 dB d3 at 5 V is one of 48 µV.
3. **Box A only**, 2 V and 5 V *at the analyzer*: d2 and d3 are the analyzer's own.
4. **Box A, then box B**: checks box A. As test 2, but use the voltage at box A's output, and add 9.5 dB for d2 and 5.4 dB for d3.
   No visible lines means box A is better than the noise allows you to see.

| Result | Meaning |
|---|---|
| Test 3 much lower than test 1 | the generator limits; the analyzer is better than −122 dB |
| Test 3 the same as test 1, test 2 low | the analyzer limits |
| Both fairly low | they add up to test 1 |
| **Test 3 higher than test 1** | generator and analyzer were partly cancelling |

At high levels, check that box A is still enough: the generator's distortion from test 2 *at the voltage you set for test 3*, minus 39 dB (d2) or
49 dB (d3), must be well below what test 3 shows.

## The 5 V reading is outside the specification

**Update, 2026-12-25:** the fault below was gone two hours later, with the UPL left on: 5 V read −121 dB with the same commands. Test 2 at 5 V only tells something while it is there.

Data sheet, pages 16 and 17:

| | Specified, B1 on | This UPL |
|---|---|---|
| Generator THD, 1 kHz, 1 to 10 V | typ. < −120 dB; guaranteed < −105 dB (20 Hz to 7 kHz) | |
| Generator + analyzer THD, A22 | < −110 dB, typ. −115; "typ. 3 dB less" above 3.5 V | 2 V: −122; 4 V: −97; **5 V: −95** |

So below 3 V this UPL beats its specification, and at 4 to 5 V it misses it by 10 dB or more. That points to a fault, not
normal behaviour. **Box B alone answers whether it is the generator**, so build it first: four resistors and four capacitors.

## Other frequencies and levels

For another frequency, divide all capacitors by (new frequency / 1008 Hz); below about 500 Hz the coils become too lossy.
Recalculate with `python thd_source/design.py`, where all values are at the top (needs `numpy`; `--plot` also needs `matplotlib`).
