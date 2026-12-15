# PVDsyst - PDF report
# make_report(study, results) -> PDF bytes. Reads only the documented results dictionary (docs/ENGINE_API.md),
# so any simulation backend that returns the same dictionary gets the same report.

import io, datetime, textwrap
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.patches import Rectangle

# House style
BRICK = "#8c1d18"      # header band
GOLD = "#e8a317"       # accent stripe, sun
TEAL = "#167a7a"
NAVY = "#1d3557"
GREY = "#5b5b5b"
LIGHT = "#efefe8"
PAGE_W, PAGE_H = 8.5, 11.0
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 8.5, "axes.titlesize": 9.5, "axes.labelsize": 8.5,
                     "axes.edgecolor": "#333333", "axes.linewidth": 0.7, "grid.color": "#c8c8c8", "grid.linewidth": 0.5,
                     "xtick.labelsize": 7.5, "ytick.labelsize": 7.5, "legend.fontsize": 7.5, "figure.dpi": 100})

MODE_TEXT = {"period": "Time period", "typical_day": "Typical day", "instant": "Single instant"}
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


# -----------------------------------------------------------------------------------------------------
# Page furniture
# -----------------------------------------------------------------------------------------------------

def _new_page(title, study, page_no, n_pages):
  fig = plt.figure(figsize=(PAGE_W, PAGE_H))
  band = fig.add_axes([0, 0.935, 1, 0.065]); band.axis("off")
  band.add_patch(Rectangle((0, 0), 1, 1, color=BRICK, transform=band.transAxes))
  band.add_patch(Rectangle((0, 0), 1, 0.09, color=GOLD, transform=band.transAxes))
  sun = fig.add_axes([0.025, 0.945, 0.045, 0.045*PAGE_W/PAGE_H*1.0], aspect="equal"); sun.axis("off")
  sun.add_patch(plt.Circle((0.5, 0.5), 0.26, color=GOLD))
  for ang in np.linspace(0, 2*np.pi, 12, endpoint=False):
    sun.plot([0.5 + 0.34*np.cos(ang), 0.5 + 0.47*np.cos(ang)], [0.5 + 0.34*np.sin(ang), 0.5 + 0.47*np.sin(ang)],
             color=GOLD, lw=1.4, solid_capstyle="round")
  sun.set_xlim(0, 1); sun.set_ylim(0, 1)
  band.text(0.08, 0.55, "PVDsyst", color="white", fontsize=17, fontweight="bold", va="center", style="italic",
            transform=band.transAxes)
  band.text(0.215, 0.5, "photovoltaic simulation report", color="#f6e3c0", fontsize=9, va="center", transform=band.transAxes)
  band.text(0.97, 0.62, study.get("name", "Untitled project"), color="white", fontsize=10, ha="right", va="center",
            fontweight="bold", transform=band.transAxes)
  band.text(0.97, 0.3, title, color="#f6e3c0", fontsize=8.5, ha="right", va="center", transform=band.transAxes)
  fig.text(0.04, 0.018, f"PVDsyst 1.0  |  Providence, RI  |  generated {datetime.datetime.now():%Y-%m-%d %H:%M}",
           fontsize=7, color=GREY)
  fig.text(0.96, 0.018, f"page {page_no} / {n_pages}", fontsize=7, color=GREY, ha="right")
  fig.add_artist(plt.Line2D([0.04, 0.96], [0.035, 0.035], color="#999999", lw=0.6))
  return fig

def _box(fig, rect, heading, rows, value_x=0.48, size=8):
  # Titled key/value box
  ax = fig.add_axes(rect); ax.axis("off")
  line_h = 0.17/(rect[3]*11)
  ax.add_patch(Rectangle((0, 0), 1, 1, fill=False, ec="#777777", lw=0.8, transform=ax.transAxes))
  ax.add_patch(Rectangle((0, 1 - line_h*1.5), 1, line_h*1.5, color=LIGHT, transform=ax.transAxes))
  ax.text(0.02, 1 - line_h*0.75, heading.upper(), fontsize=8, fontweight="bold", color=BRICK, va="center",
          transform=ax.transAxes)
  y = 1 - line_h*2.0
  for key, val in rows:
    ax.text(0.03, y, key, fontsize=size, color="#333333", va="center", transform=ax.transAxes)
    ax.text(value_x, y, val, fontsize=size, color="black", va="center", fontweight="bold", transform=ax.transAxes)
    y -= line_h
  return ax

def _fmt(x, digits=2, unit=""):
  if x is None or (isinstance(x, float) and not np.isfinite(x)):
    return "–"
  if abs(x) >= 1000:
    s = f"{x:,.0f}"
  elif abs(x) >= 100:
    s = f"{x:.1f}" if digits > 0 else f"{x:.0f}"
  else:
    s = f"{x:.{digits}f}"
  return s + (" " + unit if unit else "")

def _times(results):
  return np.array(results["timeseries"]["time"], dtype="datetime64[m]")

def _arr(results, key):
  return np.array([np.nan if v is None else v for v in results["timeseries"][key]], float)


# -----------------------------------------------------------------------------------------------------
# Pages
# -----------------------------------------------------------------------------------------------------

def _page_summary(pdf, study, results, n_pages):
  s, loc, cell, arr = results["summary"], results["location"], study["cell"], study["array"]
  timing = study.get("timing", {})
  fig = _new_page("Project summary", study, 1, n_pages)
  mode = s["mode"]

  # Study window text
  if mode == "instant":
    window = f"{results['instant']['time'].replace('T', ' ')} (local standard time)"
  elif mode == "typical_day":
    window = f"Average day of {MONTHS[int(timing.get('typical_month', 1)) - 1]} ({s['days']} days averaged)"
  else:
    window = f"{s['window_start'][:10]} to {s['window_end'][:10]} ({s['days']} days)"

  fig.text(0.04, 0.905, f"{MODE_TEXT[mode]} study", fontsize=15, fontweight="bold", color=NAVY)
  fig.text(0.04, 0.885, window, fontsize=9, color=GREY)

  _box(fig, [0.04, 0.715, 0.44, 0.155], "Site and weather", [
    ("Location", study["location"].get("name") or "Custom point"),
    ("Coordinates", f"{loc['latitude']:.4f}°, {loc['longitude']:.4f}°"),
    ("Elevation", _fmt(loc.get("elevation_m"), 0, "m")),
    ("Time zone", f"UTC{loc['utc_offset_h']:+.0f} (standard time)"),
    ("Weather data", loc["weather_source"]),
    ("Time step", f"{s['time_step_h']*60:.0f} min"),
  ])
  _box(fig, [0.04, 0.505, 0.44, 0.195], "PV cell (datasheet, STC)", [
    ("Cell", f"{cell['manufacturer']}"),
    ("Model", cell["model"]),
    ("Technology", cell.get("technology", "")),
    ("Area", f"{cell['area_cm2']:.1f} cm²"),
    ("Pmax / efficiency", f"{cell['pmax_w']:.3f} W / {cell.get('eff_pct', cell['pmax_w']/cell['area_cm2']*10):.1f} %"),
    ("Voc / Isc", f"{cell['voc_v']:.3f} V / {cell['isc_a']:.3f} A"),
    ("Vmpp / Impp", f"{cell['vmp_v']:.3f} V / {cell['imp_a']:.3f} A"),
    ("Temp. coeff. Isc/Voc/P", f"{cell['alpha_isc_pct']:+.3f} / {cell['beta_voc_pct']:+.3f} / "
                               f"{cell.get('gamma_pmax_pct') or float('nan'):+.2f} %/°C"),
  ])
  mounting = {"free_standing": "Free-standing (Uc = 29)", "semi_integrated": "Semi-integrated (Uc = 20)",
              "integrated": "Integrated / insulated (Uc = 15)"}.get(arr.get("mounting"), arr.get("mounting"))
  _box(fig, [0.04, 0.235, 0.44, 0.255], "Array", [
    ("Arrangement", f"{arr['cells_series']} in series × {arr['strings_parallel']} in parallel"),
    ("Cells / active area", f"{s['array_cells']} / {s['array_area_m2']:.2f} m²"),
    ("Nominal power (STC)", _fmt(s["p_stc_w"], 1, "W")),
    ("Voc / Isc (STC)", f"{s['voc_array_stc_v']:.2f} V / {s['isc_array_stc_a']:.2f} A"),
    ("Vmpp / Impp (STC)", f"{s['vmp_array_stc_v']:.2f} V / {s['imp_array_stc_a']:.2f} A"),
    ("Tilt / azimuth", f"{float(arr['tilt']):.0f}° / {float(arr['azimuth']):.0f}°"),
    ("Mounting", mounting),
    ("Sky model / albedo", f"{arr.get('sky_model', 'perez').capitalize()} / {float(arr.get('albedo', 0.2)):.2f}"),
    ("IAM", f"ASHRAE, b0 = {float(arr.get('iam_b0', 0.05)):.2f}"),
    ("Soiling / mismatch / wiring", f"{float(arr['soiling_pct']):.1f} / {float(arr['mismatch_pct']):.1f} / "
                                    f"{float(arr['wiring_pct']):.1f} %"),
    ("Inverter efficiency", f"{float(arr['inverter_eff_pct']):.1f} %"),
  ])

  # Main results
  ax = fig.add_axes([0.52, 0.505, 0.44, 0.365]); ax.axis("off")
  ax.add_patch(Rectangle((0, 0), 1, 1, fill=True, fc="#fbf6ea", ec=GOLD, lw=1.5, transform=ax.transAxes))
  ax.text(0.04, 0.95, "MAIN RESULTS", fontsize=9, fontweight="bold", color=BRICK, va="top", transform=ax.transAxes)
  if mode == "instant":
    ins = results["instant"]
    tiles = [("AC power", _fmt(ins["p_ac"], 1, "W")),
             ("Efficiency (cells, POA)", _fmt(ins["p_dc"]/(ins["poa"]*s["array_area_m2"])*100 if ins["poa"] > 1 else float("nan"), 2, "%")),
             ("Plane-of-array irradiance", _fmt(ins["poa"], 0, "W/m²")),
             ("Cell temperature", _fmt(ins["t_cell"], 1, "°C")),
             ("Operating point", f"{ins['v_mp']:.2f} V, {ins['i_mp']:.2f} A"),
             ("Sun elevation / azimuth", f"{90 - ins['sun_zenith']:.1f}° / {ins['sun_azimuth']:.1f}°")]
  else:
    tiles = [("AC energy", _fmt(s["energy_ac_kwh"], 2, "kWh")),
             ("Average per day", _fmt(s["typical_day_kwh"] if mode == "typical_day" else s["avg_daily_ac_kwh"], 3, "kWh/day")),
             ("Specific yield", _fmt(s["specific_yield_kwh_per_kwp"], 1, "kWh/kWp")),
             ("Performance ratio", _fmt(s["performance_ratio"]*100, 1, "%")),
             ("Peak AC power", _fmt(s["peak_power_ac_w"], 1, "W")),
             ("Peak efficiency (cells)", _fmt(s["peak_efficiency_pct"], 2, "%")),
             ("Mean efficiency (cells)", _fmt(s["mean_efficiency_pct"], 2, "%")),
             ("Max cell temperature", _fmt(s["max_cell_temp_c"], 1, "°C"))]
  y = 0.86
  for label, value in tiles:
    ax.text(0.05, y, label, fontsize=8.5, color=GREY, va="top", transform=ax.transAxes)
    ax.text(0.95, y - 0.005, value, fontsize=13, fontweight="bold", color=NAVY, ha="right", va="top", transform=ax.transAxes)
    ax.plot([0.05, 0.95], [y - 0.075, y - 0.075], color="#e0d3b0", lw=0.6, transform=ax.transAxes)
    y -= 0.103

  # Small chart
  cax = fig.add_axes([0.58, 0.275, 0.37, 0.18])
  if mode == "period" and len(results["monthly"]["month"]) > 1:
    mm = [MONTHS[int(m[5:7]) - 1] for m in results["monthly"]["month"]]
    cax.bar(mm, results["monthly"]["energy_ac_kwh"], color=TEAL, edgecolor="#0b4f4f", lw=0.5)
    cax.set_ylabel("AC energy (kWh)"); cax.set_title("Monthly AC energy")
  elif mode == "period":
    d = np.array(results["daily"]["date"], dtype="datetime64[D]")
    cax.bar(d, results["daily"]["energy_ac_kwh"], color=TEAL, width=0.8)
    cax.set_ylabel("kWh/day"); cax.set_title("Daily AC energy")
    cax.xaxis.set_major_formatter(mdates.DateFormatter("%m-%d"))
  elif mode == "typical_day":
    td = results["typical_day"]
    cax.fill_between(range(24), td["p_ac_min"], td["p_ac_max"], color=GOLD, alpha=0.3, lw=0, label="min-max")
    cax.plot(range(24), td["p_ac"], color=BRICK, lw=1.8, label="mean")
    cax.set_xlabel("hour of day"); cax.set_ylabel("AC power (W)"); cax.set_title("Typical-day AC power"); cax.legend()
  else:
    iv = results["iv_curves"][-1]
    cax.plot(iv["V"], iv["I"], color=NAVY, lw=1.6)
    ins = results["instant"]
    cax.plot([ins["v_mp"]], [ins["i_mp"]], "o", color=BRICK)
    cax.set_xlabel("array voltage (V)"); cax.set_ylabel("current (A)"); cax.set_title("Array I-V at this instant")
  cax.grid(True); cax.tick_params(axis="x", rotation=0)

  # Warnings
  notes = list(results.get("warnings", []))
  notes.append("Energy figures are for the cells' active area only (no module frame or inactive area), "
               "with the AM1.5 spectral shape assumed every hour.")
  wy = 0.205
  fig.text(0.04, wy, "NOTES", fontsize=8, fontweight="bold", color=BRICK)
  wy -= 0.008
  for n in notes:
    for k, line in enumerate(textwrap.wrap(n, 135)):
      wy -= 0.015
      fig.text(0.05, wy, ("• " if k == 0 else "  ") + line, fontsize=7.2, color="#333333")
  pdf.savefig(fig); plt.close(fig)


def _page_generation(pdf, study, results, n_pages, page_no):
  s = results["summary"]
  mode = s["mode"]
  fig = _new_page("Generation", study, page_no, n_pages)
  t = _times(results)
  p_ac = _arr(results, "p_ac")

  if mode == "typical_day":
    td = results["typical_day"]
    ax = fig.add_axes([0.1, 0.62, 0.82, 0.27])
    ax.fill_between(range(24), td["p_ac_min"], td["p_ac_max"], color=GOLD, alpha=0.3, lw=0, label="range over the month")
    ax.plot(range(24), td["p_ac"], color=BRICK, lw=2, marker="o", ms=3, label="average AC power")
    ax.set_xlim(0, 23); ax.set_xticks(range(0, 24, 2)); ax.set_xlabel("hour of day (local standard time)")
    ax.set_ylabel("AC power (W)"); ax.grid(True)
    ax2 = ax.twinx(); ax2.plot(range(24), td["poa"], color=TEAL, lw=1.2, ls="--", label="average POA irradiance")
    ax2.set_ylabel("POA irradiance (W/m²)", color=TEAL)
    h1, l1 = ax.get_legend_handles_labels(); h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, loc="upper left")
    ax.set_title(f"Typical day: {s['typical_day_kwh']:.3f} kWh/day average")
    ax = fig.add_axes([0.1, 0.27, 0.82, 0.25])
    d = np.array(results["daily"]["date"], dtype="datetime64[D]")
    e = np.array(results["daily"]["energy_ac_kwh"])
    ax.bar(d, e, color=TEAL, edgecolor="#0b4f4f", lw=0.4)
    ax.axhline(e.mean(), color=BRICK, lw=1.2, ls="--", label=f"mean {e.mean():.3f} kWh")
    ax.set_ylabel("AC energy (kWh/day)"); ax.set_title("Each day of the month"); ax.grid(True, axis="y"); ax.legend()
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%d"))
    fig.text(0.1, 0.2, f"Best day {e.max():.3f} kWh, worst day {e.min():.3f} kWh, "
                       f"ratio {e.max()/max(e.min(), 1e-9):.1f} : 1.", fontsize=8.5, color=GREY)
  else:
    # Daily energy
    ax = fig.add_axes([0.1, 0.70, 0.82, 0.19])
    d = np.array(results["daily"]["date"], dtype="datetime64[D]")
    e = np.array(results["daily"]["energy_ac_kwh"])
    ax.bar(d, e, color=TEAL, width=0.9 if len(d) < 60 else 1.0, lw=0)
    ax.set_ylabel("kWh/day"); ax.set_title(f"Daily AC energy (total {s['energy_ac_kwh']:.2f} kWh, "
                                           f"mean {s['avg_daily_ac_kwh']:.3f} kWh/day)")
    ax.grid(True, axis="y")
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %d" if len(d) < 90 else "%b"))

    # Hour x day heat map
    ax = fig.add_axes([0.1, 0.40, 0.74, 0.24])
    days = np.unique(t.astype("datetime64[D]"))
    hours = ((t - t.astype("datetime64[D]")).astype("timedelta64[m]").astype(int))//60
    grid = np.full((24, len(days)), np.nan)
    day_pos = np.searchsorted(days, t.astype("datetime64[D]"))
    grid[hours, day_pos] = p_ac
    x0, x1 = mdates.date2num(days[0].astype("datetime64[ms]").astype(object)), mdates.date2num((days[-1] + 1).astype("datetime64[ms]").astype(object))
    im = ax.imshow(grid, aspect="auto", origin="lower", extent=[x0, x1, 0, 24], cmap="inferno")
    ax.xaxis_date(); ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %d" if len(days) < 90 else "%b"))
    ax.set_yticks(range(0, 25, 6)); ax.set_ylabel("hour of day"); ax.set_title("AC power by hour and day")
    cb = fig.colorbar(im, cax=fig.add_axes([0.86, 0.40, 0.015, 0.24])); cb.set_label("W")

    # Hourly power trace or monthly table
    ax = fig.add_axes([0.1, 0.09, 0.82, 0.24])
    if len(results["monthly"]["month"]) > 1:
        m = results["monthly"]
        ax.axis("off")
        cols = ["Month", "GHI (kWh/m²)", "POA (kWh/m²)", "AC energy (kWh)", "kWh/kWp"]
        rows = [[MONTHS[int(mm[5:7]) - 1], f"{g:.1f}", f"{p:.1f}", f"{en:.2f}", f"{en/(s['p_stc_w']/1000):.1f}"]
                for mm, g, p, en in zip(m["month"], m["insolation_ghi_kwh_m2"], m["insolation_poa_kwh_m2"], m["energy_ac_kwh"])]
        rows.append(["Total", f"{sum(m['insolation_ghi_kwh_m2']):.1f}", f"{sum(m['insolation_poa_kwh_m2']):.1f}",
                     f"{sum(m['energy_ac_kwh']):.2f}", f"{s['specific_yield_kwh_per_kwp']:.1f}"])
        tab = ax.table(cellText=rows, colLabels=cols, loc="upper center", cellLoc="center")
        tab.auto_set_font_size(False); tab.set_fontsize(7.5); tab.scale(1, 1.05)
        for (r, c), cellobj in tab.get_celld().items():
          cellobj.set_edgecolor("#999999"); cellobj.set_linewidth(0.4)
          if r == 0: cellobj.set_facecolor(LIGHT); cellobj.set_text_props(fontweight="bold")
          if r == len(rows): cellobj.set_text_props(fontweight="bold")
        ax.set_title("Monthly balance", pad=4)
    else:
        ax.plot(t, p_ac, color=BRICK, lw=0.9)
        ax.fill_between(t, 0, p_ac, color=BRICK, alpha=0.15, lw=0)
        ax.set_ylabel("AC power (W)"); ax.set_title("Hourly AC power"); ax.grid(True)
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%m-%d"))
  pdf.savefig(fig); plt.close(fig)


def _page_instant(pdf, study, results, n_pages, page_no):
  fig = _new_page("Instant conditions", study, page_no, n_pages)
  ins, s = results["instant"], results["summary"]
  ax = fig.add_axes([0.2, 0.60, 0.4, 0.28])
  names = ["GHI", "DNI", "DHI", "POA beam", "POA sky", "POA ground", "POA total", "Effective (IAM, soiling)"]
  vals = [ins["ghi"], ins["dni"], ins["dhi"], ins["poa_beam"], ins["poa_sky"], ins["poa_ground"], ins["poa"], ins["g_eff"]]
  colors = [GREY, GREY, GREY, GOLD, TEAL, "#8a6d3b", BRICK, NAVY]
  ax.barh(names[::-1], vals[::-1], color=colors[::-1])
  for i, v in enumerate(vals[::-1]):
    ax.text(v + 5, i, f"{v:.0f}", va="center", fontsize=7.5)
  ax.set_xlabel("W/m²"); ax.set_title("Irradiance at this instant"); ax.grid(True, axis="x")
  _box(fig, [0.65, 0.60, 0.31, 0.28], "Conditions", [
    ("Time", ins["time"].replace("T", " ")),
    ("Sun elevation", f"{90 - ins['sun_zenith']:.1f}°"),
    ("Sun azimuth", f"{ins['sun_azimuth']:.1f}°"),
    ("Angle of incidence", f"{ins['aoi']:.1f}°"),
    ("Air temperature", f"{ins['t_air']:.1f} °C"),
    ("Cell temperature", f"{ins['t_cell']:.1f} °C"),
    ("DC / AC power", f"{ins['p_dc']:.1f} / {ins['p_ac']:.1f} W"),
  ], value_x=0.55)
  if ins["poa"] < 1:
    fig.text(0.1, 0.55, "The sun is down at this time: no generation.", fontsize=11, color=BRICK, fontweight="bold")
  pdf.savefig(fig); plt.close(fig)


def _page_cell_model(pdf, study, results, n_pages, page_no):
  fig = _new_page("Cell model and I-V curves", study, page_no, n_pages)
  cm = results["cell_model"]; p = cm["params"]; ds = cm["check"]["datasheet"]; md = cm["check"]["model"]
  arr = study["array"]
  colors = [NAVY, TEAL, GOLD, BRICK, GREY]
  ax = fig.add_axes([0.1, 0.60, 0.38, 0.28]); bx = fig.add_axes([0.58, 0.60, 0.38, 0.28])
  for c, iv in zip(colors, results["iv_curves"]):
    V, I = np.array(iv["V"]), np.array(iv["I"])
    ax.plot(V, I, color=c, lw=1.5, label=iv["label"])
    bx.plot(V, V*I, color=c, lw=1.5)
    k = int(np.argmax(V*I)); bx.plot(V[k], V[k]*I[k], "o", color=c, ms=3.5)
  ax.set_xlabel("array voltage (V)"); ax.set_ylabel("array current (A)"); ax.set_title("I-V curves"); ax.grid(True)
  ax.set_ylim(bottom=0); ax.set_xlim(left=0)
  bx.set_xlabel("array voltage (V)"); bx.set_ylabel("array power (W)"); bx.set_title("P-V curves"); bx.grid(True)
  bx.set_ylim(bottom=0); bx.set_xlim(left=0)
  ax.legend(loc="lower left", bbox_to_anchor=(0, -0.42), ncol=2, frameon=False)

  ax = fig.add_axes([0.06, 0.08, 0.42, 0.36]); ax.axis("off")
  ax.set_title("Datasheet vs fitted model (one cell, STC)", loc="left", fontsize=9.5)
  rows = [["Isc (A)", f"{ds['isc_a']:.4f}", f"{md['isc_a']:.4f}"],
          ["Voc (V)", f"{ds['voc_v']:.4f}", f"{md['voc_v']:.4f}"],
          ["Impp (A)", f"{ds['imp_a']:.4f}", f"{md['imp_a']:.4f}"],
          ["Vmpp (V)", f"{ds['vmp_v']:.4f}", f"{md['vmp_v']:.4f}"],
          ["Pmax (W)", f"{ds['pmax_w']:.4f}", f"{md['pmax_w']:.4f}"],
          ["γ Pmax (%/°C)", _fmt(ds.get("gamma_pmax_pct"), 3), f"{md['gamma_pmax_pct']:.3f}"]]
  tab = ax.table(cellText=rows, colLabels=["", "datasheet", "model"], loc="upper left", cellLoc="center",
                 colWidths=[0.36, 0.32, 0.32])
  tab.auto_set_font_size(False); tab.set_fontsize(8); tab.scale(1, 1.35)
  for (r, c), cellobj in tab.get_celld().items():
    cellobj.set_edgecolor("#999999"); cellobj.set_linewidth(0.4)
    if r == 0: cellobj.set_facecolor(LIGHT); cellobj.set_text_props(fontweight="bold")
  fig.text(0.06, 0.13, "γ is a prediction of the model (not fitted): it checks the\n"
                       "temperature physics against the datasheet.", fontsize=7.5, color=GREY)

  _box(fig, [0.54, 0.12, 0.42, 0.32], "Single-diode parameters (STC, one cell)", [
    ("Photocurrent IL", f"{p['IL']:.4f} A"),
    ("Saturation current I0", f"{p['I0']:.3e} A"),
    ("Series resistance Rs", f"{p['Rs']*1000:.3f} mΩ"),
    ("Shunt resistance Rsh", f"{p['Rsh']:.4g} Ω"),
    ("Ideality factor n", f"{p['n']:.4f}"),
    ("Modified ideality a", f"{p['a']*1000:.3f} mV"),
    ("dIsc/dT", f"{p['alpha_isc']*1000:.3f} mA/K"),
    ("dVoc/dT", f"{p['beta_voc']*1000:.3f} mV/K"),
    ("Bandgap Eg (25 °C)", f"{p['Eg']:.3f} eV"),
    ("Fit residual (max)", f"{p['fit_residual']:.1e}"),
  ], value_x=0.55)
  fig.text(0.54, 0.095, f"Array curves: {arr['cells_series']} cells in series × {arr['strings_parallel']} strings. "
                        f"De Soto (2006) model.", fontsize=7.2, color=GREY)
  pdf.savefig(fig); plt.close(fig)


def _page_weather(pdf, study, results, n_pages, page_no):
  fig = _new_page("Irradiance, temperature and efficiency", study, page_no, n_pages)
  s = results["summary"]
  t = _times(results)
  if s["mode"] == "typical_day":
    td = results["typical_day"]
    ax = fig.add_axes([0.1, 0.66, 0.82, 0.23])
    ax.plot(range(24), td["ghi"], color=GREY, lw=1.4, label="GHI")
    ax.plot(range(24), td["poa"], color=GOLD, lw=2, label="plane of array")
    ax.set_xlabel("hour of day"); ax.set_ylabel("W/m²"); ax.set_title("Average irradiance"); ax.grid(True); ax.legend()
    ax = fig.add_axes([0.1, 0.36, 0.82, 0.22])
    ax.plot(range(24), td["t_air"], color=TEAL, lw=1.5, label="air")
    ax.plot(range(24), td["t_cell"], color=BRICK, lw=2, label="cell")
    ax.set_xlabel("hour of day"); ax.set_ylabel("°C"); ax.set_title("Average temperatures"); ax.grid(True); ax.legend()
  else:
    ax = fig.add_axes([0.1, 0.66, 0.82, 0.23])
    d = np.array(results["daily"]["date"], dtype="datetime64[D]")
    if len(d) > 3:
      ghi_daily = [float(np.nansum(_arr(results, "ghi")[t.astype("datetime64[D]") == day])*s["time_step_h"]/1000) for day in d]
      ax.plot(d, ghi_daily, color=GREY, lw=1, label="GHI")
      ax.plot(d, results["daily"]["insolation_poa_kwh_m2"], color=GOLD, lw=1.4, label="plane of array")
      ax.set_ylabel("kWh/m² per day"); ax.set_title("Daily irradiation")
    else:
      ax.plot(t, _arr(results, "ghi"), color=GREY, lw=1, label="GHI")
      ax.plot(t, _arr(results, "poa"), color=GOLD, lw=1.4, label="plane of array")
      ax.set_ylabel("W/m²"); ax.set_title("Irradiance")
    ax.grid(True); ax.legend(); ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %d" if len(d) < 90 else "%b"))
    ax = fig.add_axes([0.1, 0.36, 0.82, 0.22])
    ax.plot(t, _arr(results, "t_air"), color=TEAL, lw=0.6, label="air")
    ax.plot(t, _arr(results, "t_cell"), color=BRICK, lw=0.6, alpha=0.8, label="cell")
    ax.set_ylabel("°C"); ax.set_title("Temperatures"); ax.grid(True); ax.legend()
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %d" if len(d) < 90 else "%b"))
  ax = fig.add_axes([0.1, 0.07, 0.5, 0.22])
  poa, eff, tc = _arr(results, "poa"), _arr(results, "efficiency"), _arr(results, "t_cell")
  ok = np.isfinite(eff) & (poa > 50)
  sc = ax.scatter(poa[ok], eff[ok]*100, c=tc[ok], s=5, cmap="coolwarm", lw=0)
  ax.set_xlabel("POA irradiance (W/m²)"); ax.set_ylabel("cell efficiency (%)"); ax.grid(True)
  ax.set_title("Efficiency vs irradiance (colour = cell temperature)")
  cb = fig.colorbar(sc, ax=ax); cb.set_label("°C")
  _box(fig, [0.68, 0.07, 0.28, 0.22], "Totals", [
    ("GHI", f"{s['insolation_ghi_kwh_m2']:.1f} kWh/m²"),
    ("POA", f"{s['insolation_poa_kwh_m2']:.1f} kWh/m²"),
    ("Transposition", f"{(s['insolation_poa_kwh_m2']/max(s['insolation_ghi_kwh_m2'], 1e-9) - 1)*100:+.1f} %"),
    ("Mean air temp.", f"{s['mean_air_temp_c']:.1f} °C"),
    ("Max cell temp.", f"{s['max_cell_temp_c']:.1f} °C"),
    ("Capacity factor", f"{s['capacity_factor_pct']:.1f} %"),
  ], value_x=0.5, size=7.8)
  pdf.savefig(fig); plt.close(fig)


def _page_losses(pdf, study, results, n_pages, page_no):
  fig = _new_page("Loss diagram", study, page_no, n_pages)
  steps = results["losses"]
  names = [st["step"] for st in steps]
  vals = np.array([st["energy_kwh"] for st in steps])
  fig.text(0.06, 0.895, "Energy flow over the study window (array, kWh)", fontsize=12, fontweight="bold", color=NAVY)
  fig.text(0.06, 0.875, "Each step applies one effect; percentages are relative to the previous line.", fontsize=8, color=GREY)
  ax = fig.add_axes([0.06, 0.12, 0.9, 0.73]); ax.axis("off")
  n = len(steps)
  row_h = 1/(n + 0.5)
  for i, (name, v) in enumerate(zip(names, vals)):
    y = 1 - (i + 1)*row_h
    is_energy = i >= 4
    scale = vals[4:].max() if is_energy else vals[:4].max()
    width = 0.36*v/scale if scale > 0 else 0
    color = TEAL if is_energy else GOLD
    if i in (0, 4, n - 2, n - 1):
      color = NAVY if i >= n - 2 else color
    ax.add_patch(Rectangle((0.5, y + row_h*0.18), width, row_h*0.6, color=color, transform=ax.transAxes))
    ax.text(0.0, y + row_h*0.48, name, fontsize=9, va="center", transform=ax.transAxes,
            fontweight="bold" if i in (0, 1, 4, n - 2, n - 1) else "normal")
    ax.text(0.49, y + row_h*0.48, f"{v:,.2f}", fontsize=9, va="center", ha="right", transform=ax.transAxes)
    if i > 0:
      change = (v/vals[i - 1] - 1)*100 if vals[i - 1] > 0 else 0
      label = f"η STC = {results['summary']['efficiency_stc_pct']:.2f} %" if i == 4 else f"{change:+.2f} %"
      ax.text(0.5 + width + 0.01, y + row_h*0.48, label, fontsize=8.5, va="center", transform=ax.transAxes,
              color=BRICK if change < 0 else TEAL)
    if i == 3:
      ax.plot([0, 1], [y - row_h*0.05, y - row_h*0.05], color="#999999", lw=0.8, ls="--", transform=ax.transAxes)
      ax.text(1.0, y - row_h*0.18, "light (kWh of sunlight)  ↑      electricity  ↓", fontsize=7.5, color=GREY,
              ha="right", transform=ax.transAxes)
  pdf.savefig(fig); plt.close(fig)


# -----------------------------------------------------------------------------------------------------
# Report
# -----------------------------------------------------------------------------------------------------

def make_report(study, results):
  mode = results["summary"]["mode"]
  pages = [_page_summary]
  pages.append(_page_instant if mode == "instant" else _page_generation)
  pages.append(_page_cell_model)
  if mode != "instant":
    pages.append(_page_weather)
  pages.append(_page_losses)
  buf = io.BytesIO()
  with PdfPages(buf) as pdf:
    for i, page in enumerate(pages, 1):
      if page is _page_summary:
        page(pdf, study, results, len(pages))
      else:
        page(pdf, study, results, len(pages), i)
    info = pdf.infodict()
    info["Title"] = f"PVDsyst report - {study.get('name', '')}"
    info["Creator"] = "PVDsyst 1.0"
  return buf.getvalue()
