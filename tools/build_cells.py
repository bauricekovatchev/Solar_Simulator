# Build data/cells.json: datasheet values for the built-in cell library
# Every entry is one power bin from a published datasheet. Area comes from Pmax / (efficiency x 1000 W/m^2)
# when the datasheet gives an efficiency, so that STC efficiency and power stay consistent.
import json, sys

cells = [
  dict(id="sunpower-c60-j", manufacturer="SunPower", model="C60 (bin J)", technology="Mono-Si IBC (Maxeon)",
       wafer="125 mm pseudo-square", pmax_w=3.42, vmp_v=0.582, imp_a=5.93, voc_v=0.687, isc_a=6.28, eff_pct=22.5,
       alpha_isc_pct=None, beta_voc_pct=round(-0.0018/0.687*100, 3), gamma_pmax_pct=-0.32,
       year=2010, source_name="SunPower C60 datasheet (Nov 2010, doc 001-66352)",
       source_url="https://mikrocontroller.net/attachment/238825/sunpower_c60_bin.pdf",
       notes="Voc coefficient given as -1.8 mV/C (converted). Isc coefficient not listed: typical IBC value used."),
  dict(id="maxeon-gen3-363", manufacturer="SunPower / Maxeon", model="Maxeon Gen III 3.63", technology="Mono-Si IBC (Maxeon)",
       wafer="125 mm pseudo-square", pmax_w=3.63, vmp_v=0.621, imp_a=5.84, voc_v=0.721, isc_a=6.15, eff_pct=23.7,
       alpha_isc_pct=0.058, beta_voc_pct=-0.236, gamma_pmax_pct=-0.29,
       year=2015, source_name="ENF Solar cell datasheet (Maxeon Gen III)",
       source_url="https://www.enfsolar.com/pv/materials-datasheet/1010",
       notes="Voc and Isc coefficients from the Maxeon 3 module datasheet (same Gen III cell)."),
  dict(id="tongwei-tnc-m10-252", manufacturer="Tongwei (TW Solar)", model="TNC-M10 TW-182M-252", technology="n-type TOPCon (bifacial)",
       wafer="M10 182 x 183.75 mm", pmax_w=8.435, vmp_v=0.629, imp_a=13.41, voc_v=0.728, isc_a=13.884, eff_pct=25.2,
       alpha_isc_pct=0.046, beta_voc_pct=-0.26, gamma_pmax_pct=-0.32,
       year=2024, source_name="ENF Solar cell datasheet (Tongwei TNC-M10 Bifacial)",
       source_url="https://www.enfsolar.com/pv/cell-datasheet/3359",
       notes="Front-side STC rating."),
  dict(id="aoli-topcon-m10-240", manufacturer="Changzhou Aoli Energy", model="AL-TOPCON-M10 10BB (24.0%)", technology="n-type TOPCon",
       wafer="M10 182 x 182 mm", pmax_w=7.92, vmp_v=0.604, imp_a=13.115, voc_v=0.705, isc_a=13.675, eff_pct=24.0,
       alpha_isc_pct=0.045, beta_voc_pct=-0.25, gamma_pmax_pct=-0.32,
       year=2023, source_name="ENF Solar cell datasheet (AL-TOPCON-M10 10BB)",
       source_url="https://www.enfsolar.com/pv/cell-datasheet/2947", notes=""),
  dict(id="lne-m10-perc-228", manufacturer="Suzhou LNE Energy", model="LNE-M10 (22.8%)", technology="p-type mono PERC (bifacial)",
       wafer="M10 182 x 182 mm", pmax_w=7.53, vmp_v=0.583, imp_a=12.91, voc_v=0.688, isc_a=13.579, eff_pct=22.8,
       alpha_isc_pct=0.07, beta_voc_pct=-0.36, gamma_pmax_pct=-0.38,
       year=2022, source_name="ENF Solar cell datasheet (LNE-M10)",
       source_url="https://www.enfsolar.com/pv/cell-datasheet/3024", notes="Front-side STC rating."),
  dict(id="runda-m6-perc", manufacturer="Jiangsu Runda PV", model="M6-9BB", technology="p-type mono PERC",
       wafer="M6 166 x 166 mm", pmax_w=6.525, vmp_v=0.613, imp_a=10.644, voc_v=0.698, isc_a=11.428, eff_pct=23.8,
       alpha_isc_pct=0.07, beta_voc_pct=-0.36, gamma_pmax_pct=-0.38,
       year=2022, source_name="ENF Solar cell datasheet (Runda M6-9BB)",
       source_url="https://www.enfsolar.com/pv/cell-datasheet/3075",
       notes="Source lists the Voc and Isc coefficients swapped (Voc +0.07, Isc -0.36); corrected here."),
  dict(id="enewe-p156-4bb-180", manufacturer="ENEWE", model="P156-4BB (18.0%)", technology="Multicrystalline Si (Al-BSF)",
       wafer="156 x 156 mm", pmax_w=4.40, vmp_v=round(4.40/8.18, 4), imp_a=8.18, voc_v=0.635, isc_a=8.67, eff_pct=18.0,
       alpha_isc_pct=0.02, beta_voc_pct=-0.32, gamma_pmax_pct=-0.45,
       year=2016, source_name="ENEWE poly cell specification / ENF Solar (P156-4BB)",
       source_url="https://www.enfsolar.com/pv/cell-datasheet/1415",
       notes="Datasheet gives Pmpp and Impp; Vmpp = Pmpp/Impp."),
  dict(id="huasun-hs-g12-250", manufacturer="Anhui Huasun Energy", model="HS-G12-250 (half cell)", technology="n-type heterojunction (HJT)",
       wafer="G12 half cell 210 x 105 mm", pmax_w=5.51, vmp_v=0.66, imp_a=8.36, voc_v=0.753, isc_a=8.77, eff_pct=25.0,
       alpha_isc_pct=0.04, beta_voc_pct=-0.22, gamma_pmax_pct=-0.24,
       year=2024, source_name="ENF Solar cell datasheet (Huasun HS-G12 series)",
       source_url="https://www.enfsolar.com/pv/cell-datasheet/3281", notes="Front-side STC rating."),
]

TYPICAL_ALPHA = 0.04   # %/C, typical c-Si Isc coefficient when a datasheet omits it

for c in cells:
  c["area_cm2"] = round(c["pmax_w"]/(c["eff_pct"]/100*1000)*1e4, 1)
  if c["alpha_isc_pct"] is None:
    c["alpha_isc_pct"] = TYPICAL_ALPHA
  c["eg_ev"] = 1.121          # silicon bandgap at 25 C (De Soto)
  c["degdt"] = -0.0002677     # 1/K
  p_check = c["vmp_v"]*c["imp_a"]
  ff = c["pmax_w"]/(c["voc_v"]*c["isc_a"])
  assert abs(p_check/c["pmax_w"] - 1) < 0.015, (c["id"], p_check)
  if abs(p_check/c["pmax_w"] - 1) > 0.005:
    c["notes"] = (c["notes"] + " " if c["notes"] else "") + f"Datasheet Vmpp x Impp = {p_check:.3f} W vs listed Pmax {c['pmax_w']} W (rounding in the source table)."
  assert c["vmp_v"] < c["voc_v"] and c["imp_a"] < c["isc_a"], c["id"]
  print(f'{c["id"]:24s} P={c["pmax_w"]:6.3f} VmpImp={p_check:6.3f} FF={ff*100:5.2f}% area={c["area_cm2"]:6.1f} cm2')

json.dump({"format": "pvdsyst-cell-library/1", "cells": cells}, open(sys.argv[1], "w"), indent=1)
print(len(cells), "cells written")
