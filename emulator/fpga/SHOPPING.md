# Shopping list

Parts for the adapter board (`adapter/`) and the logic analyzer's two boards (`analyzer/`). Links looked up on 2026-12-31; prices and stock change.
LCSC pages opened and showed the part in stock. DigiKey and Newark block automatic checks: those links come from a search. **Check the part number before paying.**
Quantities are for one of each board, with spares; LCSC sells small parts in fixed minimum lots.

## 1. Connectors: buy these first, they decide the last heights
| Part | Need | Buy | Link |
|---|---|---|---|
| Socket 2x20, 1.27 mm, through-hole, 4.3 mm high (adapter J2-J4) | 3 | 5 | [Megastar ZX-PM1.27-2-20PU-Z](https://www.lcsc.com/product-detail/C41370657.html), or [BXCONN B127UP-ZS20P](https://www.lcsc.com/product-detail/C41366870.html). Drawings agree with the board |
| Pin header 2x20, 1.27 mm, **SMD** (riser with one header) | 1 | 3 | [Megastar ZX-PZ1.27-2-20PWZ](https://www.lcsc.com/product-detail/C41370787.html), or [BXCONN A127US-WS20P](https://www.lcsc.com/product-detail/C41366811.html). Legs 5.5 mm: fit |
| Pin header 2x20, 1.27 mm, **through-hole** (cable board J1) | 1 | 2 | [Boomele 1.27-2*20P](https://www.lcsc.com/product-detail/C71827.html). Drawing not seen |
| ISA socket, 98 pins, through-hole (J1) | 1 | 2 | The Foxconn one chosen earlier (rows 5.08 mm: fits). Otherwise [Sullins EBC49DCWN-S420](https://www.digikey.co.uk/en/products/detail/sullins-connector-solutions/EBC49DCWN-S420/927281): **check the row spacing, 5.08 mm, first** |
| Tall Pi header 2x20, 2.54 mm, 8.4 mm body, 10.5 mm pins in a frame (J6) | 1 | 2 | The listing chosen earlier. No shop found with the same sizes; the tall ones from Adafruit and The Pi Hut are lower, so the Pi's USB sockets might touch |
| Box header 2x5, 2.54 mm (adapter J5) | 1 | 2 | [ZHOURI DC3-2.54-10PAS](https://www.lcsc.com/product-detail/C2977596.html) |
| Box header 2x7, 2.54 mm (cable board J3) | 1 | 2 | [ZHOURI DC3-2.54-14PAS](https://www.lcsc.com/product-detail/C2977595.html) |
| Box header 2x10, 2.54 mm (cable board J2) | 1 | 2 | [ZHOURI DC3-2.54-20PAS](https://www.lcsc.com/product-detail/C2977593.html) |
| Screw terminal, 2 poles, 5.08 mm (adapter J7) | 1 | 1 | [Phoenix MKDS 1,5/2-5,08, 1715721](https://uk.rs-online.com/web/p/pcb-terminal-blocks/1930564) |

## 2. Chips
| Part | Need | Buy | Link |
|---|---|---|---|
| SN74LVC4245A**DW**, SO-24 wide (U1, U2) | 2 | 3 | [DigiKey](https://www.digikey.co.uk/en/products/detail/texas-instruments/SN74LVC4245ADW/377503) |
| SN74AHC**T**541**DW**R, SO-20 wide (U3-U7) | 5 | 6 | [DigiKey](https://www.digikey.co.uk/en/products/detail/texas-instruments/SN74AHCT541DWR/375247). With the T: the AHC541 is wrong |
| SN74LVC541A**DW**, SO-20 wide (U8, U9) | 2 | 3 | [DigiKey](https://www.digikey.com/en/products/detail/texas-instruments/SN74LVC541ADW/377512) |
| Oscillator 14.31818 MHz, **5 V** (X1): **one** of these | 1 | 1 | 14-pin: [ECS-100AX-143](https://www.digikey.com/en/products/detail/ecs-inc/ECS-100AX-143/827239). 8-pin: [Abracon ACH-14.31818MHZ-EK](https://www.digikey.ca/en/products/detail/abracon-llc/ACH-14-31818MHZ-EK/675365). SMD 7 x 5 mm: [Citizen CSX-750FCC14318180T](https://canada.newark.com/citizen-finedevice/csx-750fcc14318180t/oscillator-14-31818mhz-7-x-5mm/dp/96J0204); most SMD ones are 3.3 V, those don't fit |

## 3. Small parts
| Part | Need | Buy | Link |
|---|---|---|---|
| Fuse 4 A slow with SMD holder (F1) | 1 | 3 | [Littelfuse 0154004.**DRT**](https://www.lcsc.com/product-detail/C206915.html). The one ending in .DR is fast |
| 470 uF 10 V, SMD, 8 x 10.2 mm (C1, C2) | 2 | 3 | [Panasonic EEEFK1A471AP](https://www.lcsc.com/product-detail/C178529.html) |
| 100 nF 50 V, 0805 (C3-C14) | 12 | 20 | [Yageo CC0805KRX7R9BB104](https://www.lcsc.com/product-detail/C49678.html) |
| 10 uF 16 V, 0805 (adapter C15, cable board C1) | 2 | 5 | [Samsung CL21A106KOQNNNE](https://www.lcsc.com/product-detail/C1713.html) |
| 10 k, 0805 | 29 | 40 | [0805W8F1002T5E](https://www.lcsc.com/product-detail/C17414.html) |
| 4.7 k, 0805 | 14 | 20 | [0805W8F4701T5E](https://www.lcsc.com/product-detail/C17673.html) |
| 33 ohm, 0805 | 9 | 15 | [0805W8F330JT5E](https://www.lcsc.com/product-detail/C17634.html) |
| 1 k, 0805 | 6 | 10 | [0805W8F1001T5E](https://www.lcsc.com/product-detail/C17513.html) |
| 470 ohm, **0603** (riser: 28 with one header, 47 with two) | 28 | 40 | [0603WAF4700T5E](https://www.lcsc.com/product-detail/C23179.html) |
| MMBT3904, SOT-23 (Q1, Q2) | 2 | 5 | [JSCJ MMBT3904](https://www.lcsc.com/product-detail/C20526.html) |
| 1N4148W, SOD-123 (D1) | 1 | 5 | [JSCJ 1N4148W](https://www.lcsc.com/product-detail/C2099.html) |
| Green LED, 0805 (D2) | 1 | 5 | [Lite-On LTST-C170KGKT](https://www.lcsc.com/product-detail/C98221.html) |
| Buzzer 5 V **without** its own tone, 12 mm, pins 6.5 mm apart (LS1) | 1 | 1 | [PUI AT-1224-TWT-5V-2-R](https://www.digikey.com.br/en/products/detail/pui-audio-inc/AT-1224-TWT-5V-2-R/5011404). Not a TMB12A05: that one beeps by itself |

## 4. Cables, supply, tape
| Part | Need | Link |
|---|---|---|
| Ribbon 10-way, 2.54 mm (adapter J5 to PGM1) | 1 | [Olimex CABLE-IDC10-15cm](https://olimex.com/Products/Modules/Adapters/CABLE-IDC10-15cm). The adapter's guide asks for 8 to 10 cm; 15 cm should do, but isn't tried |
| Ribbon 14-way, 2.54 mm, 15 cm (analyzer) | 1 | [Olimex CABLE-IDC14-15CM](https://olimex.com/Products/Components/Cables/CABLE-IDC14-15CM) |
| Ribbon 20-way, 2.54 mm, 15 cm (analyzer) | 1 | [Olimex CABLE-IDC20-15CM](https://olimex.com/Products/Components/Cables/CABLE-IDC20-15CM) |
| 5 V supply for the HX1K board | 1 | [Olimex SY0605E](https://olimex.com/Products/Power/SY0605E), 1 A, European plug |
| Polyimide (Kapton) tape | 1 | [Adafruit 3057](https://www.adafruit.com/product/3057), 10 mm wide: cut a 2 mm strip for under the riser's header |

Already here: Olimex HX8K, HX1K and iCE40-DIO, the 40-way 1.27 mm ribbons, the Raspberry Pi 4, the jumper wires.

## 5. Later
- **Spacers** (4 x M3 for the Olimex board, 4 x M2.5 for the Pi, with screws): only when the sockets are here and the heights are measured, about 6.7 and 18 mm.
- **The boards themselves:** `adapter/upl_adapter_gerbers.zip`, `analyzer/riser_a/upl_riser_a_gerbers.zip`, `analyzer/cable/upl_cable_gerbers.zip`. Order settings: `analyzer/BUILD.md`, `adapter/README.md`.
