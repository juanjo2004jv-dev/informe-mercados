"""Informe del simulador: PDF (16:9) y web resumida en docs/simulador/. Determinista, sin IA.

Misma paleta que el informe semanal (copiada, no importada: el simulador no depende de src/).
"""
import json
import textwrap
from datetime import date
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import yaml
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.patches import Rectangle

from .datos import tramos

RAIZ = Path(__file__).resolve().parent.parent
RES = RAIZ / "data" / "simulador" / "resultados"
SAL = RAIZ / "docs" / "simulador"
W, H = 13.333, 7.5
C = dict(fondo="#FFFFFF", tinta="#13212C", verde="#14304A", musgo="#4E9F7A", coral="#D1495B",
         ciruela="#7A5C99", mostaza="#E3A33B", gris="#5B6B76", panel="#F0F3F5", linea="#DDE3E8",
         azul="#3D8FC6", marron="#9C6644", acento="#1F7A8C", acento_c="#BFE3E8", texto2="#3A4A55", noche="#0F1E2A")
INTER_URL = "https://github.com/rsms/inter/releases/download/v4.0/Inter-4.0.zip"
INTER_SHA = "ff970a5d4561a04f102a7cb781adbd6ac4e9b6c460914c7a101f15acb7f7d1a4"
INTER_TTF = ["Inter-Regular", "Inter-Medium", "Inter-SemiBold", "Inter-Bold", "InterDisplay-SemiBold", "InterDisplay-Bold"]


def _tipografia():
    """Inter (SIL OFL) desde su versión oficial fijada y comprobada por SHA-256; si no se puede, DejaVu Sans."""
    import hashlib
    import io
    import os
    import urllib.request
    import zipfile

    from matplotlib import font_manager as fm

    dest = Path(os.environ.get("RADAR_FUENTES", Path.home() / ".cache" / "radar_fuentes"))
    try:
        if not all((dest / f"{k}.ttf").exists() for k in INTER_TTF):
            datos = urllib.request.urlopen(INTER_URL, timeout=60).read()
            if hashlib.sha256(datos).hexdigest() != INTER_SHA:
                raise ValueError("huella de Inter distinta")
            dest.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(io.BytesIO(datos)) as z:
                for k in INTER_TTF:
                    (dest / f"{k}.ttf").write_bytes(z.read(f"extras/ttf/{k}.ttf"))
        fm.fontManager.ttflist = [f for f in fm.fontManager.ttflist if not (f.name.startswith("Inter") and not f.fname.endswith(".ttf"))]
        for k in INTER_TTF:
            fm.fontManager.addfont(str(dest / f"{k}.ttf"))
        return ["Inter", "DejaVu Sans"]
    except Exception as e:
        print(f"Aviso: tipografía Inter no disponible ({type(e).__name__}); se usa DejaVu Sans")
        return ["DejaVu Sans"]


FAMILIA = _tipografia()
TITULAR = ["Inter Display"] + FAMILIA if FAMILIA[0] == "Inter" else FAMILIA
LINEAS = {"diario_bess": ("Diario (BESS)", C["verde"]), "diario_fv": ("Diario (FV)", C["mostaza"]),
          "gdo": ("GdO", "#B8A9C9"),
          "intradiario": ("Intradiario (IDA)", C["azul"]), "continuo": ("Continuo (MIC)", "#7FB3C8"),
          "afrr_banda": ("aFRR banda", C["coral"]),
          "afrr_activacion": ("aFRR activación", C["ciruela"]), "mfrr": ("mFRR", C["musgo"]),
          "reposicion": ("Reposición (continuo)", C["marron"])}
plt.rcParams.update({
    "font.family": FAMILIA, "pdf.fonttype": 42, "axes.edgecolor": C["linea"], "axes.labelcolor": C["gris"],
    "axes.labelsize": 9.5, "xtick.color": C["gris"], "ytick.color": C["gris"], "xtick.labelsize": 9, "ytick.labelsize": 9,
    "text.color": C["tinta"], "axes.linewidth": 0.8, "xtick.major.size": 0, "ytick.major.size": 0,
    "xtick.major.pad": 5, "ytick.major.pad": 5, "legend.frameon": False, "legend.fontsize": 9,
})


def _compensar_interlineado():
    """Inter declara un alto de línea ~20 % mayor que DejaVu Sans (con el que se maquetaron las diapositivas): con
    interlineado numérico, se escala para que cada bloque de texto ocupe exactamente lo mismo que antes."""
    if FAMILIA[0] == "DejaVu Sans":
        return
    import matplotlib.text as mtext

    fig = plt.figure(figsize=(2, 2))
    r = fig.canvas.get_renderer()
    alto = lambda fam: fig.text(0, 0, "a\nb\nc", fontsize=10, family=fam, linespacing=1.0).get_window_extent(r).height
    k = alto(["DejaVu Sans"]) / alto(FAMILIA)
    plt.close(fig)
    original = mtext.Text.set_linespacing
    if getattr(original, "_radar", False):
        return

    def set_linespacing(self, spacing):
        original(self, spacing * k if isinstance(spacing, (int, float)) else spacing)

    set_linespacing._radar = True
    mtext.Text.set_linespacing = set_linespacing


_compensar_interlineado()
FUENTE = "Fuente: ESIOS (REE) y OMIE. Simulación propia (optimización día a día; ver supuestos de cada escenario)."


def n(v, d=0):
    s = f"{v:,.{d}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def _resultados():
    out = {}
    vigentes = {f.stem for f in (Path(__file__).parent / "escenarios").glob("*.yml")}
    for carpeta in sorted(p for p in RES.iterdir() if p.is_dir() and p.name in vigentes):
        arch = tramos(carpeta)
        if not arch:
            continue
        m = pd.concat(pd.read_csv(x, index_col=0) for x in arch)
        m = m[~m.index.duplicated(keep="last")].sort_index()
        nombre = carpeta.name
        for x in tramos(carpeta, "_avisos.json"):
            nombre = json.load(open(x, encoding="utf-8")).get("escenario", nombre)
        out[carpeta.name] = (nombre, m)
    return out


class Deck:
    def __init__(self, ruta, periodo):
        self.pdf, self.periodo, self.n = PdfPages(ruta), periodo, 0

    def hoja(self, titulo, lectura=None, fuente=FUENTE):
        self.n += 1
        fig = plt.figure(figsize=(W, H), facecolor=C["fondo"])
        if getattr(self, "seccion", None):
            fig.text(0.056, 0.972, self.seccion.upper(), fontsize=8, fontweight="semibold", color=C["acento"], va="center")
        fig.text(0.056, 0.928, titulo, fontsize=21, fontweight="bold", color=C["tinta"], va="center", family=TITULAR)
        if lectura:
            fig.add_artist(Rectangle((0.045, 0.806), 0.0022, 0.073, color=C["acento"], transform=fig.transFigure, lw=0))
            fig.text(0.056, 0.8425, textwrap.fill(lectura, 150), fontsize=10.5, va="center", linespacing=1.4, color=C["texto2"])
        fig.text(0.045, 0.014, textwrap.fill(fuente, 150), fontsize=7, color=C["gris"], va="bottom")
        fig.text(0.932, 0.03, f"Simulador BESS · {self.periodo}", fontsize=7.5, color=C["gris"], ha="right")
        fig.text(0.955, 0.03, f"{self.n}", fontsize=8.5, color=C["acento"], ha="right", fontweight="bold")
        return fig

    def eje(self, fig, caja=(0.07, 0.17, 0.875, 0.57)):
        ax = fig.add_axes(caja)
        ax.set_facecolor("none")
        for sp in ("top", "right", "left"):
            ax.spines[sp].set_visible(False)
        ax.grid(axis="y", color=C["linea"], linewidth=0.6)
        ax.set_axisbelow(True)
        return ax

    def guardar(self, fig, png=None):
        self.pdf.savefig(fig, facecolor=fig.get_facecolor())
        if png:
            fig.savefig(png, dpi=100, facecolor=fig.get_facecolor())
        plt.close(fig)


def _tabla(fig, df, caja, ancho_col=None, fs=10):
    ax = fig.add_axes(caja)
    ax.axis("off")
    t = ax.table(cellText=df.values, colLabels=list(df.columns), loc="upper left", cellLoc="right",
                 colLoc="center", colWidths=ancho_col)
    t.auto_set_font_size(False)
    t.set_fontsize(fs)
    t.scale(1, 1.45)
    for (r, c_), cel in t.get_celld().items():
        cel.set_edgecolor(C["linea"])
        if r == 0:
            cel.set_facecolor(C["verde"])
            if any("\n" in str(x) for x in df.columns):
                cel.set_height(cel.get_height() * 1.9)
            cel.get_text().set_color("white")
            cel.get_text().set_fontweight("bold")
        else:
            cel.set_facecolor("white" if r % 2 else C["panel"])
        if c_ == 0:
            cel.get_text().set_ha("left")
    return t


def barras_mensuales(dk, nombre, m, png):
    lin = [k for k in LINEAS if k in m and m[k].abs().sum() > 1]
    tot = m["total"]
    fig = dk.hoja(f"{nombre}", f"Ingreso neto por mercado y mes (€/MW). Total del periodo {n(tot.sum())} €/MW; "
                  f"media mensual {n(tot.mean())} €/MW; {n(m['ciclos_dia'].mean(), 2)} ciclos/día.")
    ax = dk.eje(fig)
    x = np.arange(len(m))
    pos, neg = np.zeros(len(m)), np.zeros(len(m))
    for k in lin:
        v = m[k].values
        ax.bar(x, np.where(v > 0, v, 0), bottom=pos, color=LINEAS[k][1], width=0.7, label=LINEAS[k][0])
        ax.bar(x, np.where(v < 0, v, 0), bottom=neg, color=LINEAS[k][1], width=0.7)
        pos += np.where(v > 0, v, 0)
        neg += np.where(v < 0, v, 0)
    ax.plot(x, tot.values, "o-", color=C["tinta"], lw=1.5, ms=4, label="Total neto")
    for xi, v in zip(x, tot.values):
        ax.text(xi, max(v, 0) + tot.abs().max() * 0.03, n(v / 1000, 1) + "k", ha="center", fontsize=8)
    ax.set_xticks(x, [str(i) for i in m.index], rotation=45 if len(m) > 12 else 0, fontsize=8)
    ax.axhline(0, color=C["gris"], lw=0.8)
    ax.set_ylabel("€/MW")
    ax.legend(ncol=8, fontsize=8.5, frameon=False, loc="lower left", bbox_to_anchor=(0, 1.0))
    dk.guardar(fig, png)


def validacion(dk, png):
    f = RES / "validacion_unef.csv"
    if not f.exists():
        return None
    v = pd.read_csv(f)
    alias = {"unef_a": "A", "unef_b": "B", "unef_c": "C", "modo_diario_4h": "Solo diario 4 h",
             "bess_4h_realista": "Realista 4 h", "c_techo": "C techo", "c_operable": "C operable"}
    tab = pd.DataFrame({
        "Escenario": v["escenario"].map(lambda x: alias.get(x, x)), "Periodo": v["mes"],
        "Referencia (€/MW)": v["total UNEF"].map(n), "Simulador (€/MW)": v["total nuestro"].map(n),
        "Desviación": v["desviación total"], "": v["ok"]})
    fig = dk.hoja("Validación contra referencias públicas",
                  "Meses y años: UNEF BESS Index (mismos supuestos: 50 MW / 4 h, FV 50 MW en A y B, coste de ciclado "
                  "4 €/MWh, banda precio-aceptante, diario antes que banda; ±10 % mensual, ±15 % anual) y Modo "
                  "(solo diario, ±8 %). "
                  "ℹ = informativo: Aurora (ingreso bruto, supuestos propios) y captura de «C operable» (sin conocer "
                  "los precios del día) frente a su techo; Modo usa un 80 % como factor de captura por defecto.",
                  fuente="Fuentes: UNEF, acta del GT de Almacenamiento de 22-10-2026; Modo Energy (ME vBESS ES); "
                         "Aurora Energy Research vía Energy-Storage.News (20-11-2026); ESIOS (REE) y OMIE. Simulación propia.")
    _tabla(fig, tab, (0.07, 0.10, 0.86, 0.66), ancho_col=[0.14, 0.30, 0.16, 0.16, 0.14, 0.10], fs=9.5)
    dk.guardar(fig, png)
    return v


def dia_tipo(dk, esc, png):
    arch = tramos(RES / esc, "_cuartos.csv.gz")
    if not arch:
        return
    det = pd.read_csv(arch[-1], index_col=0, parse_dates=True)
    det.index = pd.to_datetime(det.index, utc=True)
    from .datos import leer
    loc = det.index.tz_convert("Europe/Madrid")
    dias = pd.Series(loc.normalize()).unique()
    dia = dias[-1]
    sel = loc.normalize() == dia
    d = det[sel]
    pr = leer(str(pd.Timestamp(dia).date()), str((pd.Timestamp(dia) + pd.Timedelta(days=1)).date()))
    t = d.index.tz_convert("Europe/Madrid")
    fig = dk.hoja(f"Un día de operación ({pd.Timestamp(dia).strftime('%d-%m-%Y')}, escenario {esc.replace('unef_', '').upper()})",
                  "Barras: carga (−) y descarga (+) en el diario tras el intradiario. Franja: banda aFRR ofrecida a subir y a bajar. "
                  "Línea negra: precio del diario. Línea verde: estado de carga (eje derecho).")
    ax = dk.eje(fig, caja=(0.07, 0.17, 0.80, 0.55))
    neto = d["dis"] - d["cg"] - d["cpv"]
    ax.bar(t, neto, width=0.009, color=np.where(neto >= 0, C["verde"], C["coral"]))
    ax.fill_between(t, neto, neto + d["bu"], color=C["ciruela"], alpha=0.18, step="mid", label="Banda a subir")
    ax.fill_between(t, neto, neto - d["bd"], color=C["azul"], alpha=0.18, step="mid", label="Banda a bajar")
    ax.set_ylabel("MW")
    ax2 = ax.twinx()
    ax2.plot(t, pr["da"].values, color=C["tinta"], lw=1.4, label="Precio diario")
    ax2.set_ylabel("€/MWh")
    ax3 = ax.twinx()
    ax3.spines["right"].set_position(("axes", 1.08))
    ax3.plot(t, d["e"], color=C["musgo"], lw=2, label="SoC (MWh)")
    ax3.set_ylabel("SoC (MWh)")
    import matplotlib.dates as mdates
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M", tz=t.tz))
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    h3, l3 = ax3.get_legend_handles_labels()
    ax.legend(h1 + h2 + h3, l1 + l2 + l3, ncol=5, fontsize=8.5, frameon=False, loc="lower left", bbox_to_anchor=(0, 1.0))
    dk.guardar(fig, png)


ALIAS = {"unef_a": "A", "unef_b": "B", "unef_c": "C", "modo_diario_4h": "Solo diario 4 h",
         "bess_4h_realista": "Realista 4 h", "c_techo": "C techo", "c_operable": "C operable"}
FUENTE_FIN = ("Fuentes: ACER, encuesta de recursos 2030 (PC-2026-E-04): CAPEX 547 €/kW (4 h), O&M 15 €/kW·año, WACC 10,9 %, "
              "15 años; NREL/TP-6A40-93281 (reparto potencia/energía); Modo Energy (previsión 2028); DNV y Politecnico di "
              "Torino (degradación); Ley 15/2012 (IVPEE), RD 1544/2011 (peaje), Ley 27/2014 (IS). Simulación propia con ESIOS (REE) y OMIE.")


def _pct(x):
    return "—" if pd.isna(x) else n(100 * x, 1) + " %"


def rentabilidad(dk, png):
    f = RES / "finanzas.csv"
    if not f.exists():
        return None
    v = pd.read_csv(f)
    b = v[v.trayectoria == "base"].sort_values(["horas", "ingreso_base"]).set_index("escenario")
    otros = v.pivot(index="escenario", columns="trayectoria", values="tir_antes")
    tab = pd.DataFrame({
        "Escenario": [ALIAS.get(k, f"Barrido {n(b.loc[k, 'horas'])} h") for k in b.index],
        "CAPEX\n(k€/MW)": [n(x / 1000) for x in b["capex"]],
        "Ingreso base\n(k€/MW·año)": [n(x / 1000) for x in b["ingreso_base"]],
        "TIR antes IS\nbase": [_pct(x) for x in b["tir_antes"]],
        "TIR después IS\nbase": [_pct(x) for x in b["tir_despues"]],
        "VAN al 10,9 %\n(k€/MW)": [n(x / 1000) for x in b["van"]],
        "LCOS sin carga\n(€/MWh)": [n(x, 1) for x in b["lcos"]],
        "Recuperación\n(años)": ["—" if pd.isna(x) else n(x) for x in b["payback"]],
        "TIR antes IS\npersistencia": [_pct(otros.loc[k, "persistencia"]) for k in b.index],
        "TIR antes IS\nsaturación": [_pct(otros.loc[k, "saturacion"]) for k in b.index]})
    per = b["periodo_base"].iloc[0]
    fig = dk.hoja("Rentabilidad de los escenarios stand-alone (por MW de BESS)",
                  f"Año base {per}. Base: converge en 3 años a la previsión de Modo para 2028 (152 k€/MW·año en el 4 h operable; "
                  "mismo factor para todos) y queda plana en real. Persistencia: se repite el año base. Saturación: base y −5 %/año "
                  "desde 2028. Incluye degradación, O&M, IVPEE, peaje e IS; sin mecanismo de capacidad ni compra del proyecto.",
                  fuente=FUENTE_FIN)
    _tabla(fig, tab, (0.04, 0.10, 0.92, 0.64), ancho_col=[0.15] + [0.095] * 9, fs=9)
    dk.guardar(fig, png)
    return b


def barrido(dk, b, png):
    sel = b[[k.startswith("barrido") or k == "c_operable" for k in b.index]].sort_values("horas")
    if len(sel) < 3:
        return
    fig = dk.hoja("Barrido de duración (operable, 50 MW)",
                  "Barras: CAPEX e ingreso del año base por MW. Línea: TIR antes de impuestos (trayectoria base, eje derecho). "
                  "CAPEX = 152 €/kW + 98,75 €/kWh × horas (ACER 2030 para el 4 h; reparto de NREL). Mismo mercado, misma previsión "
                  "y mismas reglas en todas las duraciones; máximo 2 ciclos/día.", fuente=FUENTE_FIN)
    ax = dk.eje(fig)
    x = np.arange(len(sel))
    ax.bar(x - 0.2, sel["capex"] / 1000, 0.4, color=C["panel"], edgecolor=C["linea"], label="CAPEX (k€/MW)")
    ax.bar(x + 0.2, sel["ingreso_base"] / 1000, 0.4, color=C["verde"], label="Ingreso año base (k€/MW·año)")
    ax.set_xticks(x, [n(h) + " h" for h in sel["horas"]])
    ax.set_ylabel("k€/MW")
    ax2 = ax.twinx()
    ax2.plot(x, 100 * sel["tir_antes"], "o-", color=C["coral"], lw=2, label="TIR antes de IS (%)")
    for xi, v in zip(x, sel["tir_antes"]):
        ax2.text(xi, 100 * v + 0.8, _pct(v), ha="center", fontsize=9, color=C["coral"])
    ax2.set_ylabel("TIR (%)")
    ax2.set_ylim(0, max(100 * sel["tir_antes"].max() * 1.3, 10))
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, ncol=3, fontsize=9, frameon=False, loc="lower left", bbox_to_anchor=(0, 1.0))
    dk.guardar(fig, png)


def sensibilidad(dk, png):
    f = RES / "finanzas_sensibilidad.csv"
    if not f.exists():
        return
    s = pd.read_csv(f)
    tab = pd.DataFrame({"Caso (C operable 4 h, trayectoria base)": s["caso"], "TIR antes de IS": s["tir_antes"].map(_pct),
                        "TIR después de IS": s["tir_despues"].map(_pct), "VAN (k€/MW)": (s["van"] / 1000).map(n),
                        "LCOS sin carga\n(€/MWh)": s["lcos"].map(lambda x: n(x, 1))})
    rtb = s.loc[s["caso"].str.startswith("Compra"), "tir_antes"]
    resta = n(100 * (s["tir_antes"].iloc[0] - rtb.iloc[0]), 1) if len(rtb) else "—"
    fig = dk.hoja("Sensibilidad de la rentabilidad",
                  "Un parámetro cada vez sobre el caso base. El CAPEX es la palanca principal; comprar un proyecto listo para "
                  f"construir (~100 k€/MW) resta {resta} puntos de TIR. El mecanismo de capacidad (aprobado por la CE el "
                  "29-5-2026, operativo hacia 2030-2031) no está incluido.", fuente=FUENTE_FIN)
    _tabla(fig, tab, (0.10, 0.18, 0.80, 0.56), ancho_col=[0.36, 0.16, 0.16, 0.16, 0.16], fs=10.5)
    dk.guardar(fig, png)


def metodologia(dk):
    fig = dk.hoja("Metodología y supuestos")
    txt = [
        "Motor: optimización lineal entera mixta (HiGHS, código abierto) día a día, a 15 minutos, en tres etapas:",
        "  1) Diario y banda aFRR, con previsión perfecta del día. Réplica de UNEF (A, B, C): en el orden real de cierre, "
        "primero el diario (cierre 12:00 de D-1) y después la banda sobre lo que queda (ofertas hasta las 16:00 de D-1). "
        "C techo y realista: diario y banda co-optimizados (cota superior).",
        "  2) Intradiario: IDA1, IDA2 e IDA3 reoptimizan por turno los cuartos que cubren, con la banda ya fijada.",
        "  3) Tiempo real: activación aFRR = banda ofrecida × (energía activada ÷ banda asignada del sistema); mFRR con la "
        "potencia libre, solo en la dirección dominante del cuarto (la que fija el precio publicado) y con tope de profundidad "
        "de mercado; la energía activada se recompra o revende en el continuo al precio medio de las 2 h siguientes.",
        "Batería: rendimiento ida y vuelta 88 % (93,8 % en carga y en descarga), máximo 2 ciclos/día contando activaciones, "
        "SoC 0 a medianoche, el SoC debe cubrir 15 minutos de la banda ofrecida, sin degradación ni indisponibilidad.",
        "Coste de ciclado 4 €/MWh descargado (igual que UNEF) en la optimización; se informa aparte y no se resta del total.",
        "Híbridos: la FV y el BESS comparten el punto de conexión; sin carga de red, la batería solo carga de la FV. Perfil FV: "
        "generación FV peninsular real (ESIOS 1295) con la energía mensual de PVGIS 5.3 (JRC, SARAH3) en el emplazamiento "
        "(A y B: Badajoz, seguidor de un eje, pérdidas 14 %).",
        "Banda aFRR: precio en €/MW por hora; precio-aceptante en la réplica de UNEF; con tope de profundidad (fórmula pública de "
        "Modo Energy) en los escenarios «realistas». Cuartohoraria cuando el precio publicado cambia dentro de la hora.",
        "Previsión imperfecta (C operable y realista): diario y banda con la media cuarto a cuarto de los 7 días anteriores "
        "(captura del arbitraje en el diario: 92,9 % en 2025 y 95,7 % en 2026, fuera de muestra); sin subastas intradiarias; "
        "continuo en ventanas de 2 h con el precio de referencia (ESIOS 1727), con tope = energía casada en el cuarto (1442) "
        "y 2 P; ofertas de energía aFRR y mFRR al precio del diario del cuarto (sin activaciones con pérdida).",
        "Tiempo real (C operable y realista): las activaciones se limitan al SoC disponible cuarto a cuarto y se reponen en el "
        "continuo con 1 h y 1 cuarto de retraso (cierre 60 min antes de la entrega), al precio de cada cuarto, sin pasar de 2 "
        "ciclos equivalentes al día contando activaciones y reposición (garantía del fabricante).",
        "Banda aFRR a subir y a bajar independientes (REE, guía SRS oct-2024; CNMC, BOE-A-2024-11535). UNEF mantiene más banda a "
        "subir: más activación y reposición negativa; el neto de ambas partidas es casi igual (C jul-2026: 1.460 frente a 1.572 €/MW).",
        "Rentabilidad: CAPEX, O&M, WACC y vida de ACER (España, 2030); degradación LFP 1 %/año + 3 % por 1.000 ciclos; IVPEE 7 % "
        "sobre las ventas de la descarga, peaje de generación 0,5 €/MWh e IS 25 %. Garantías de origen en los híbridos desde "
        "ene-2026 (volumen: CNMC, CNS/DE/1467/24; precio: subastas solares de OMIP). Sin restricciones técnicas ni mecanismo de "
        "capacidad. Las cifras son referencias de optimización, no ingresos garantizados.",
    ]
    y = 0.84
    for linea in txt:
        partes = textwrap.wrap(linea, 150, subsequent_indent="  " if linea.startswith("  ") else "")
        if y - 0.035 * len(partes) < 0.10:      # no cabe: sigue en otra página
            dk.guardar(fig)
            fig = dk.hoja("Metodología y supuestos (cont.)")
            y = 0.84
        for p in partes:
            fig.text(0.06, y, p, fontsize=10.5, va="top")
            y -= 0.035
        y -= 0.012
    dk.guardar(fig)


def generar():
    SAL.mkdir(parents=True, exist_ok=True)
    res = _resultados()
    if not res:
        print("Sin resultados que publicar.")
        return
    meses = sorted({mes for _, m in res.values() for mes in m.index})
    periodo = f"{meses[0]} a {meses[-1]}"
    dk = Deck(SAL / "simulador.pdf", periodo)
    fig = plt.figure(figsize=(W, H), facecolor=C["noche"])
    from matplotlib.patches import Ellipse
    for k, r in enumerate((0.46, 0.36, 0.26, 0.16)):
        fig.add_artist(Ellipse((0.80, 0.50), 2 * r * H / W, 2 * r, transform=fig.transFigure, fill=False,
                               edgecolor=C["mostaza"], linewidth=1.8, alpha=0.18 + 0.14 * k))
    fig.add_artist(Ellipse((0.80, 0.50), 0.07 * H / W, 0.07, transform=fig.transFigure, color=C["mostaza"]))
    fig.add_artist(Rectangle((0.07, 0.72), 0.05, 0.006, color=C["mostaza"], transform=fig.transFigure, lw=0))
    fig.text(0.07, 0.62, "Simulador de escenarios BESS", fontsize=40, fontweight="bold", color="white", family=TITULAR)
    fig.text(0.07, 0.52, "Radar del mercado eléctrico · península", fontsize=18, color=C["acento_c"])
    fig.text(0.07, 0.40, f"Periodo simulado: {periodo}", fontsize=14, color="white")
    fig.text(0.07, 0.35, f"Generado el {date.today().strftime('%d-%m-%Y')} con datos públicos de ESIOS (REE) y OMIE",
             fontsize=11, color="#9FB0BC")
    dk.pdf.savefig(fig, facecolor=fig.get_facecolor())
    plt.close(fig)
    dk.n += 1
    filas = []
    for clave, (nombre, m) in res.items():
        dias = sum(pd.Period(x).days_in_month for x in m.index)
        filas.append([nombre, n(m["total"].sum()), n(m["total"].sum() / dias * 365), n(m["ciclos_dia"].mean(), 2),
                      n(m["apuntamiento"].mean(), 0)])
    tab = pd.DataFrame(filas, columns=["Escenario", "Total periodo\n(€/MW)", "Anualizado\n(€/MW·año)", "Ciclos/día",
                                       "Precio medio\ndescarga (€/MWh)"])
    from . import paginas as pg
    pg.separador(dk, 1, "Escenarios y resumen", "Qué se simula, con qué mercados y cuánto ingresa cada configuración.")
    fig = dk.hoja("Resumen por escenario", f"Ingreso neto de mercado por MW (POI en híbridos, BESS en stand-alone), {periodo}.")
    _tabla(fig, tab, (0.06, 0.25, 0.88, 0.5), ancho_col=[0.44, 0.14, 0.15, 0.11, 0.16], fs=10.5)
    dk.guardar(fig, SAL / "resumen.png")
    from . import paginas as pg
    princ = [k for k in pg.PRINCIPALES if k in res]
    if princ:
        pg.escenarios(dk, princ, SAL / "escenarios.png")
    pg.comparativa(dk, res, SAL / "comparativa.png")
    imgs = []
    if princ:
        pg.separador(dk, 2, "Resultados del último trimestre",
                     "Ficha por escenario: resumen financiero, ingresos por mercado y contraste con el UNEF BESS Index.")
        for clave in princ:
            nombre, m = res[clave]
            png = SAL / f"ficha_{clave}.png"
            pg.ficha(dk, clave, nombre, m, png)
            imgs.append((f"{nombre} · último trimestre", png.name))
    pg.separador(dk, 3, "Evolución desde 2025", "Ingresos por mercado y mes, total anual, apuntamiento y ciclos diarios.")
    for clave, (nombre, m) in res.items():
        png = SAL / f"{clave}.png"
        pg.historico(dk, clave, nombre, m, png)
        if clave in princ:
            imgs.append((f"{nombre} · evolución", png.name))
    pg.separador(dk, 4, "Validación", "Contraste con el UNEF BESS Index, Modo y Aurora, y un día de operación.")
    val = validacion(dk, SAL / "validacion.png")
    esc_dia = "unef_c" if "unef_c" in res else next(iter(res))
    dia_tipo(dk, esc_dia, SAL / "dia.png")
    from . import finanzas
    try:
        finanzas.calcular()
    except Exception as ex:  # el informe de mercado no debe caer por la parte financiera
        print(f"Aviso: finanzas no calculadas ({ex})")
    if (RES / "finanzas.csv").exists():
        pg.separador(dk, 5, "Rentabilidad", "TIR, VAN, LCOS, barrido de duración y sensibilidad (stand-alone).")
    fin = rentabilidad(dk, SAL / "rentabilidad.png")
    if fin is not None:
        barrido(dk, fin, SAL / "barrido.png")
        sensibilidad(dk, SAL / "sensibilidad.png")
    pg.separador(dk, 6, "Metodología")
    metodologia(dk)
    dk.pdf.close()
    # web (sin imágenes del PDF: gráficos interactivos con los mismos resultados)
    out = pg.resumen_web(res, fin, dk.n, SAL)
    from . import web
    web.pagina(res, fin, out, filas, SAL)
    print(f"Informe del simulador: {dk.n} páginas en {SAL}")


if __name__ == "__main__":
    generar()
