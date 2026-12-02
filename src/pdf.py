"""Presentación en PDF (16:9) con matplotlib. Gratis, sin navegador ni servicios externos."""
import textwrap

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.ticker import FuncFormatter
from matplotlib.colors import LinearSegmentedColormap, Normalize, TwoSlopeNorm
from matplotlib.patches import Circle, Ellipse, Rectangle

from .informe import _eje_semana, es_web
from .narrativa import etiqueta_dia, n, rango, redactar

W, H = 13.333, 7.5
TZ_ = 'Europe/Madrid'
# Identidad visual propia (la misma que la web): azul tinta, turquesa de marca y ámbar sobre blanco.
# Las claves se mantienen (verde = color primario oscuro, coral = alerta/negativos) para no tocar ninguna diapositiva.
C = dict(fondo="#FFFFFF", tinta="#13212C", verde="#14304A", musgo="#4E9F7A", coral="#D1495B",
         ciruela="#7A5C99", mostaza="#E3A33B", gris="#5B6B76", panel="#F0F3F5", linea="#DDE3E8",
         azul="#3D8FC6", marron="#9C6644", acento="#1F7A8C", acento_c="#BFE3E8", texto2="#3A4A55",
         noche="#0F1E2A")
PALETA = [C["acento"], C["verde"], C["ciruela"], C["musgo"], C["mostaza"], C["azul"], C["marron"], C["gris"]]

# Tipografía: Inter (licencia SIL OFL), descargada de su versión oficial fijada y comprobada por SHA-256; si no se
# puede, DejaVu Sans. Los glifos que Inter no tiene (✔, ⚠…) salen de DejaVu Sans.
INTER_URL = "https://github.com/rsms/inter/releases/download/v4.0/Inter-4.0.zip"
INTER_SHA = "ff970a5d4561a04f102a7cb781adbd6ac4e9b6c460914c7a101f15acb7f7d1a4"
INTER_TTF = ["Inter-Regular", "Inter-Medium", "Inter-SemiBold", "Inter-Bold", "InterDisplay-SemiBold", "InterDisplay-Bold"]


def _tipografia():
    import hashlib
    import io
    import os
    import urllib.request
    import zipfile
    from pathlib import Path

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
        # solo las TTF (las OTF de algunos sistemas se incrustan peor en PDF)
        fm.fontManager.ttflist = [f for f in fm.fontManager.ttflist if not (f.name.startswith("Inter") and not f.fname.endswith(".ttf"))]
        for k in INTER_TTF:
            fm.fontManager.addfont(str(dest / f"{k}.ttf"))
        return ["Inter", "DejaVu Sans"]
    except Exception as e:  # sin red o sin fichero: el informe sale igual con DejaVu Sans
        print(f"Aviso: tipografía Inter no disponible ({type(e).__name__}); se usa DejaVu Sans")
        return ["DejaVu Sans"]


FAMILIA = _tipografia()
TITULAR = ["Inter Display"] + FAMILIA if FAMILIA[0] == "Inter" else FAMILIA
plt.rcParams.update({
    "font.family": FAMILIA, "pdf.fonttype": 42, "axes.edgecolor": C["linea"], "axes.labelcolor": C["gris"],
    "axes.labelsize": 9.5, "xtick.color": C["gris"], "ytick.color": C["gris"], "xtick.labelsize": 9, "ytick.labelsize": 9,
    "text.color": C["tinta"], "axes.linewidth": 0.8, "xtick.major.size": 0, "ytick.major.size": 0,
    "xtick.major.pad": 5, "ytick.major.pad": 5, "legend.frameon": False, "legend.fontsize": 9,
    "axes.prop_cycle": matplotlib.cycler(color=PALETA), "lines.solid_capstyle": "round",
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


def _fmt_eje(v, _=None):
    if abs(v - round(v)) < 1e-9:
        return n(v, 0)
    return n(v, 2).rstrip("0").rstrip(",")


class Deck:
    def __init__(self, ruta, marca, autor, periodo):
        self.pdf = PdfPages(ruta)
        self.marca, self.autor, self.periodo = marca, autor, periodo
        self.n = 0
        self.guardadas = 0
        self.paginas = []
        self.errores = []
        self.img_dir = None

    def seguro(self, fn, *args, **kw):
        """Ejecuta una diapositiva sin que un fallo tumbe el informe entero: si falla, se
        descarta la página a medio hacer, se anota el error y el PDF sigue con la siguiente."""
        try:
            return fn(*args, **kw)
        except Exception as e:
            import traceback

            traceback.print_exc()
            nombre = getattr(fn, "__name__", str(fn))
            self.errores.append(f"{nombre}: {type(e).__name__}: {str(e)[:120]}")
            for num in plt.get_fignums():
                f = plt.figure(num)
                if getattr(f, "_n", 0) > self.guardadas:
                    plt.close(f)
            self.n = self.guardadas
            return None

    # ---- marcos
    def _fig(self):
        fig = plt.figure(figsize=(W, H), facecolor=C["fondo"])
        self.n = self.guardadas + 1          # una figura que no se llegó a guardar no consume número
        fig._n = self.n
        return fig

    def diapositiva(self, titulo, lectura=None, fuente="Fuente: ESIOS (REE) y OMIE. Elaboración propia."):
        fig = self._fig()
        # cabecera: sección en versalitas, titular y lectura con un filete de marca
        if getattr(self, "seccion", None):
            fig.text(0.045, 0.972, self.seccion.upper(), fontsize=8, fontweight="semibold", color=C["acento"], va="center")
        fig.text(0.045, 0.928, titulo, fontsize=21, fontweight="bold", color=C["tinta"], va="center", family=TITULAR)
        if lectura:
            fig.add_artist(Rectangle((0.045, 0.806), 0.0022, 0.073, color=C["acento"], transform=fig.transFigure, lw=0))
            fig.text(0.056, 0.8425, textwrap.fill(lectura, 150), fontsize=10.5, va="center", linespacing=1.4, color=C["texto2"])
        # pie: fuente a la izquierda; marca, periodo y número a la derecha
        fig.text(0.045, 0.014, textwrap.fill(fuente, 150), fontsize=7, color=C["gris"], va="bottom", linespacing=1.25)
        fig.text(0.932, 0.03, f"{self.marca} · {self.periodo}", fontsize=7.5, color=C["gris"], ha="right")
        fig.text(0.955, 0.03, f"{self.n}", fontsize=8.5, color=C["acento"], ha="right", fontweight="bold")
        fig._titulo = titulo
        return fig

    def eje(self, fig, lectura=True, caja=None):
        top = 0.74 if lectura else 0.86
        ax = fig.add_axes(caja or [0.07, 0.17, 0.875, top - 0.17])
        ax.set_facecolor("none")
        for sp in ("top", "right", "left"):
            ax.spines[sp].set_visible(False)
        ax.grid(axis="y", color=C["linea"], linewidth=0.6)
        ax.set_axisbelow(True)
        ax.yaxis.set_major_formatter(FuncFormatter(_fmt_eje))
        return ax

    def guardar(self, fig):
        self.pdf.savefig(fig, facecolor=fig.get_facecolor())
        self.guardadas += 1
        if self.img_dir is not None and es_web(getattr(fig, "_titulo", None)):
            num = getattr(fig, "_n", self.n)
            nombre = f"{num:02d}.webp"
            try:
                fig.savefig(self.img_dir / nombre, format="webp", dpi=100, facecolor=fig.get_facecolor(), pil_kwargs={"quality": 82})
            except Exception:
                nombre = f"{num:02d}.png"
                fig.savefig(self.img_dir / nombre, format="png", dpi=100, facecolor=fig.get_facecolor())
            self.paginas.append({"n": num, "img": nombre, "titulo": getattr(fig, "_titulo", None), "sep": getattr(fig, "_sep", None)})
        plt.close(fig)

    def cerrar(self):
        self.pdf.close()


def _ejes_dias(ax, idx):
    tv, tt = _eje_semana(idx)
    ax.set_xticks(tv)
    ax.set_xticklabels(tt)
    ax.set_xlim(0, len(idx))
    for x in tv[1:]:
        ax.axvline(x, color=C["linea"], linewidth=0.6)


def _leyenda(ax, ncol=4):
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.07), ncol=ncol, frameon=False, fontsize=9)


# ------------------------------------------------------------------ diapositivas
def _anillos(fig, cx, cy, radios, color, alfa0=0.12, paso=0.10, lw=1.6):
    """Motivo de marca: anillos de radar concéntricos."""
    asp = H / W
    for k, r in enumerate(radios):
        fig.add_artist(Ellipse((cx, cy), 2 * r * asp, 2 * r, transform=fig.transFigure, fill=False,
                               edgecolor=color, linewidth=lw, alpha=min(1, alfa0 + k * paso), zorder=1))


def portada(d, res, cfg):
    fig = d._fig()
    fig.set_facecolor(C["noche"])
    asp = H / W
    _anillos(fig, 0.78, 0.50, (0.46, 0.36, 0.26, 0.16), C["acento"], 0.18, 0.14, 1.8)
    fig.add_artist(Ellipse((0.78, 0.50), 0.07 * asp, 0.07, transform=fig.transFigure, color=C["acento"]))
    fig.add_artist(Rectangle((0.06, 0.765), 0.05, 0.006, color=C["acento"], transform=fig.transFigure, lw=0))
    fig.text(0.06, 0.62, textwrap.fill(cfg.get("marca", "Radar del mercado eléctrico"), 15), fontsize=40,
             fontweight="bold", color="white", va="center", linespacing=1.05, family=TITULAR)
    fig.text(0.06, 0.40, f"Semana {res['etiqueta'][-2:]} de {res['etiqueta'][:4]}\n{rango(res)}", fontsize=17,
             color=C["acento_c"], va="top", linespacing=1.5)
    fig.text(0.06, 0.14, "Mercados diario e intradiarios, servicios de balance,\nbaterías y demanda del sistema peninsular",
             fontsize=11, color="#9FB0BC", va="top", linespacing=1.5)
    if res.get("provisional"):
        if res.get("i3_anterior"):
            fig.text(0.06, 0.25, "EDICIÓN PROVISIONAL · I3 de la semana anterior", fontsize=11, fontweight="bold", color=C["mostaza"])
            fig.text(0.06, 0.215, "Se actualiza sola cuando REE publique el I3 de esta semana (jueves o viernes).", fontsize=9, color="#C7D3DB")
        else:
            fig.text(0.06, 0.25, "EDICIÓN PROVISIONAL · sin liquidación I3", fontsize=11, fontweight="bold", color=C["mostaza"])
            fig.text(0.06, 0.215, "Las secciones del I3 se añaden solas cuando REE lo publica (entre el jueves y el viernes).", fontsize=9, color="#C7D3DB")
    pie = "Elaboración propia con datos públicos de ESIOS (REE) y OMIE"
    if cfg.get("autor"):
        pie += f" · {cfg['autor']}"
    fig.text(0.53, 0.05, pie, fontsize=9, color="#8C9BA6")
    d.guardar(fig)


def separador(d, num, titulo, sub):
    fig = d._fig()
    fig.set_facecolor(C["noche"])
    _anillos(fig, 1.02, 0.50, (0.58, 0.46, 0.34, 0.22), C["acento"], 0.10, 0.08, 1.4)
    lineas = textwrap.fill(titulo, 24)
    fig.text(0.06, 0.72, f"{num:02d}", fontsize=96, fontweight="bold", color=C["acento"], va="center", family=TITULAR)
    fig.add_artist(Rectangle((0.06, 0.585), 0.05, 0.006, color=C["mostaza"], transform=fig.transFigure, lw=0))
    fig.text(0.06, 0.545, lineas, fontsize=32, fontweight="bold", color="white", va="top", linespacing=1.1, family=TITULAR)
    y_sub = 0.545 - 0.072 * (lineas.count("\n") + 1) - 0.035
    fig.text(0.06, y_sub, textwrap.fill(sub, 55), fontsize=13, color="#9FB0BC", va="top", linespacing=1.45)
    fig.text(0.955, 0.03, f"{d.n}", fontsize=8.5, color=C["acento"], ha="right", fontweight="bold")
    fig._sep = (num, titulo, sub)
    d.seccion = f"{num:02d} · {titulo}"
    d.guardar(fig)


def resumen(d, res, t):
    fig = d.diapositiva("Resumen de la semana", fuente="Fuente: ESIOS (REE) y OMIE. Techo de arbitraje: cálculo propio, solo mercado diario.")
    kp = [
        ("Precio medio", f"{n(res['precio_medio'])}", "€/MWh", f"{n(res['var_prev'], 1, True)} % vs semana anterior"),
        ("Horas a precio ≤ 0", f"{n(res['horas_neg'], 1)}", "h", f"mínimo {n(res['precio_min'], 1)} €/MWh"),
        ("Spread diario medio", f"{n(res['spread_medio'], 0)}", "€/MWh", "máx − mín de cada día"),
        ("Techo arbitraje BESS", f"{n(res['bess_dia'], 0)}", "€/MW·día", f"batería {int(res['_bat_horas'])} h, solo diario"),
    ]
    if "gen_solar_fv" in res["captura"]:
        c = res["captura"]["gen_solar_fv"]
        kp.append(("Solar capturó", f"{n(c['ratio'], 0)}", "% del medio", f"{n(c['precio'])} €/MWh"))
    if res.get("mix"):
        kp.append(("Renovables", f"{n(res['mix']['renovable_pct'], 0)}", "% de la generación", f"máx. {n(res['mix']['renovable_max'], 0)} % en un cuarto"))
    ancho = 0.91 / len(kp)
    for i, (a, b, u, s) in enumerate(kp):
        x = 0.045 + i * ancho
        fig.add_artist(Rectangle((x + 0.005, 0.60), ancho - 0.012, 0.2, color=C["panel"], transform=fig.transFigure))
        fig.add_artist(Rectangle((x + 0.005, 0.60), 0.004, 0.2, color=PALETA[i % len(PALETA)], transform=fig.transFigure))
        fig.text(x + 0.02, 0.775, a, fontsize=9, color=C["gris"])
        fig.text(x + 0.02, 0.70, b, fontsize=30 if len(kp) <= 5 else 25, fontweight="bold", color=C["verde"])
        fig.text(x + 0.02, 0.655, u, fontsize=9.5, color=C["gris"])
        fig.text(x + 0.02, 0.615, s, fontsize=8.5, color=C["gris"])
    pts = [t["titular"], t["h_calor"] + ". " + t["p_calor"].split(". ")[0] + ".", t.get("p_bess", "")]
    if t.get("p_mm"):
        pts.append(t["p_mm"])
    if t.get("p_bat"):
        pts.append(t["p_bat"])
    if t.get("h_solar"):
        pts.append(t["h_solar"] + ".")
    if t.get("h_dem"):
        pts.append(t["h_dem"] + ".")
    if t.get("p_comp"):
        pts.append(t["p_comp"] + (" " + t["p_ytd"] if t.get("p_ytd") else ""))
    if res.get("provisional"):
        fig.text(0.06, 0.555, ("Edición provisional: las secciones de liquidación (I3) usan la semana anterior y se actualizarán solas cuando REE publique esta (entre el jueves y el viernes)."
                               if res.get("i3_anterior") else
                               "Edición provisional: las secciones basadas en la liquidación I3 de REE se añadirán automáticamente cuando se publique (entre el jueves y el viernes)."),
                 fontsize=9.5, color=C["coral"], fontweight="bold")
    y = 0.52
    pts = [p for p in pts if p]
    # tamaño de letra según cuánto texto haya, para que nunca invada el pie de página
    for fs, ancho, paso, hueco in ((11.5, 120, 0.036, 0.024), (10.5, 135, 0.032, 0.02), (9.6, 150, 0.029, 0.016), (8.8, 165, 0.026, 0.013)):
        lineas = sum(textwrap.fill(p, ancho).count("\n") + 1 for p in pts)
        if 0.52 - (paso * lineas + hueco * len(pts)) > 0.07:
            break
    for p in pts:
        txt = textwrap.fill(p, ancho)
        fig.add_artist(Circle((0.055, y - 0.004), 0.0045, color=C["acento"], transform=fig.transFigure))
        fig.text(0.07, y + 0.012, txt, fontsize=fs, va="top", linespacing=1.35)
        y -= paso * (txt.count("\n") + 1) + hueco
    d.guardar(fig)


def precios(d, res, cfg):
    series = [("Mercado diario", res["spot"])]
    for k, v in cfg.get("opcionales", {}).items():
        if v.get("tipo") == "precio" and k in res["series"] and res["series"][k].notna().mean() > 0.3:
            series.append((v["nombre"], res["series"][k]))
    if len(series) < 2:
        return
    fig = d.diapositiva("Precio de los mercados de energía",
                        "Precio de cada sesión en cada cuarto de hora. Donde el mercado es horario, el valor se repite en los cuatro cuartos. "
                        "Con varias series superpuestas, el diario marca la referencia y el resto muestra cuánto se desvía.")
    ax = d.eje(fig)
    for i, (nom, s) in enumerate(series):
        ax.plot(range(len(s)), s.values, lw=2.2 if i == 0 else 1.1, color=C["tinta"] if i == 0 else PALETA[(i - 1) % len(PALETA)],
                label=nom, alpha=1 if i == 0 else 0.85)
    ax.axhline(0, color=C["gris"], lw=0.8)
    _ejes_dias(ax, series[0][1].index)
    ax.set_ylabel("€/MWh")
    _leyenda(ax, 5)
    d.guardar(fig)


def mapa_calor(d, res):
    t = redactar(res)
    fig = d.diapositiva("Mapa de precios del mercado diario: dónde está el valor", t["p_calor"],
                        "Fuente: OMIE vía ESIOS. Puntos oscuros: carga óptima; puntos blancos: descarga óptima de una batería de 1 MW / 4 h.")
    ax = d.eje(fig, caja=[0.12, 0.13, 0.78, 0.60])
    ax.grid(False)
    z = res["calor"]
    zmin, zmax = float(np.nanmin(z)), float(np.nanpercentile(z, 99))
    if zmin < 0:
        cm = LinearSegmentedColormap.from_list("p", [C["coral"], "#FFFFFF", C["acento_c"], C["acento"], C["verde"]])
        norm = TwoSlopeNorm(vmin=zmin, vcenter=0, vmax=max(zmax, 1))
    else:
        cm = LinearSegmentedColormap.from_list("p", ["#FFFFFF", C["acento_c"], C["acento"], C["verde"]])
        norm = Normalize(vmin=0, vmax=max(zmax, 1))
    im = ax.imshow(z, aspect="auto", cmap=cm, norm=norm, interpolation="nearest")
    c, de = res["marcas_carga"], res["marcas_desc"]
    ax.scatter(c[0], c[1], s=7, color=C["tinta"], zorder=3)
    ax.scatter(de[0], de[1], s=7, color="white", edgecolor=C["tinta"], linewidth=0.4, zorder=3)
    ax.set_yticks(range(len(res["dias"])))
    ax.set_yticklabels([etiqueta_dia(x) for x in res["dias"]])
    ax.set_xticks(range(0, 96, 8))
    ax.set_xticklabels([f"{h:02d}h" for h in range(0, 24, 2)])
    for sp in ax.spines.values():
        sp.set_visible(False)
    cb = fig.colorbar(im, ax=ax, fraction=0.025, pad=0.02)
    cb.set_label("€/MWh", color=C["gris"])
    cb.outline.set_visible(False)
    d.guardar(fig)


def perfil(d, res):
    fig = d.diapositiva("La forma del día: esta semana frente a las cuatro anteriores",
                        "Precio medio por hora del reloj. La diferencia entre ambas curvas indica si el valle del mediodía se profundiza "
                        "o si la punta de la tarde se estrecha, que es lo que decide el valor de una batería.")
    ax = d.eje(fig)
    pa, pp = res["perfil_act"], res["perfil_prev"]
    ax.fill_between(pa.index / 60, pa.values, pp.reindex(pa.index).values, color=C["coral"], alpha=0.12)
    ax.plot(pp.index / 60, pp.values, color=C["gris"], lw=2, ls="--", label="Media 4 semanas anteriores")
    ax.plot(pa.index / 60, pa.values, color=C["verde"], lw=3.2, label="Esta semana")
    ax.axhline(0, color=C["gris"], lw=0.8)
    ax.set_xticks(range(0, 24, 2))
    ax.set_xticklabels([f"{h:02d}h" for h in range(0, 24, 2)])
    ax.set_xlim(0, 23.75)
    ax.set_ylabel("€/MWh")
    _leyenda(ax, 2)
    d.guardar(fig)


def bateria(d, res, cfg, t):
    bat = cfg["bateria"]
    fig = d.diapositiva(t["h_bess"], t["p_bess"],
                        "Fuente: OMIE vía ESIOS. Modelo: programación dinámica sobre el estado de carga con previsión perfecta; compra = venta = precio del diario de cada cuarto. "
                        "Un modelo independiente con las mismas hipótesis reproduce estas cifras con un error de ±1 %; las diferencias vienen de cómo se reparte la eficiencia y el coste de ciclado. "
                        "Es un techo, no un ingreso garantizado.")
    ax = d.eje(fig, caja=[0.07, 0.12, 0.56, 0.62])
    vals = [res["bess_por_dia"].get(x, np.nan) for x in res["dias"]]
    barras = ax.bar([etiqueta_dia(x) for x in res["dias"]], vals, color=C["verde"], width=0.62)
    mx = np.nanmax(vals) if not np.all(np.isnan(vals)) else 1
    for b, v in zip(barras, vals):
        if not np.isnan(v):
            ax.text(b.get_x() + b.get_width() / 2, v + mx * 0.02, n(v, 0), ha="center", fontsize=10, fontweight="bold")
    ax.set_ylabel("€/MW·día")
    fig.add_artist(Rectangle((0.67, 0.12), 0.285, 0.62, color=C["panel"], transform=fig.transFigure))
    fig.text(0.685, 0.715, "Supuestos del cálculo", fontsize=12, fontweight="bold", color=C["verde"])
    sup = (f"1 MW (lado batería) y {int(bat['horas'])} MWh útiles\nRendimiento ida y vuelta {int(bat['rendimiento_ida_vuelta'] * 100)} %: √η al cargar\n"
           f"  y √η al descargar (al cargar toma ≈ {n(1 / bat['rendimiento_ida_vuelta'] ** 0.5, 2)} MW de red)\n"
           f"Ciclado {n(bat['coste_ciclado_eur_mwh'], 0)} €/MWh sobre la energía descargada\nTope {n(bat.get('ciclos_max_dia', 1.5), 1)} ciclos/día = "
           f"{n(bat.get('ciclos_max_dia', 1.5) * bat['horas'], 0)} MWh descargados\n"
           "Solo diario (15 min), compra = venta\nEmpieza y acaba cada día vacía\nEstado de carga en pasos de 0,25 MWh\n\n"
           + textwrap.fill("No incluye aFRR, mFRR ni intradiarios, que añaden ingreso real pero dependen de la participación y de la potencia contratada.", 44))
    fig.text(0.685, 0.68, sup, fontsize=8.6, va="top", linespacing=1.45)
    fig.text(0.685, 0.20, f"Semana: {n(res['bess_semana'], 0)} €/MW\nMedia anterior: {n(res['bess_prev'], 0)} €/MW·día",
             fontsize=10.5, fontweight="bold", color=C["coral"], linespacing=1.5)
    d.guardar(fig)


def lineas_tipo(d, res, cfg, tipo, titulo, lectura, unidad, fuente=None, minimo=1):
    ks = [k for k, v in cfg.get("opcionales", {}).items()
          if v.get("tipo") == tipo and k in res["series"] and res["series"][k].notna().mean() > 0.3]
    if len(ks) < minimo or not ks:
        return
    fig = d.diapositiva(titulo, lectura, fuente or "Fuente: ESIOS (REE), indicadores agregados por cuarto de hora.")
    ax = d.eje(fig)
    for i, k in enumerate(ks):
        s = res["series"][k]
        ax.plot(range(len(s)), s.values, lw=1.8, color=PALETA[i % len(PALETA)], label=cfg["opcionales"][k]["nombre"])
    _ejes_dias(ax, res["series"][ks[0]].index)
    ax.set_ylabel(unidad)
    _leyenda(ax, 4)
    d.guardar(fig)


def demanda(d, res, t):
    dem = res["demanda"]
    if not dem:
        return
    m1293 = (res.get("_meta") or {}).get("demanda_real") or {}
    desc = m1293.get("descripcion")
    bal = ((res.get("qc") or {}).get("redata") or {}).get("balance") or {}
    lect = "Demanda real frente a la prevista y la programada. " + t["p_dem"]
    if bal.get("Demanda en b.c."):
        lect += (f" Contraste: la demanda real (ID 1293) suma {n(dem['real'].sum() / 4 / 1000, 0)} GWh y la demanda en barras de central de REData, "
                 f"{n(bal['Demanda en b.c.'], 0)} GWh: son magnitudes distintas.")
    fig = d.diapositiva(t["h_dem"], lect,
                        "Fuente: ESIOS (REE), demanda real (1293), prevista (544) y programada (545); huecos de la 1293 completados con demanda.ree.es. "
                        + (f"Descripción oficial del 1293 (API de ESIOS): «{textwrap.shorten(desc, 260, placeholder='…')}». " if desc else
                           f"La API de ESIOS no devolvió descripción del 1293 (nombre oficial: «{m1293.get('nombre_oficial') or m1293.get('api') or 'Demanda real Peninsular'}»); no se supone qué incluye. ")
                        + "Error medio de la previsión = media de |prevista (544) − real (1293)| / real, cuarto a cuarto, solo donde hay dato en las dos (MAPE).")
    ax = d.eje(fig)
    ax.plot(range(len(dem["real"])), dem["real"].values, color=C["verde"], lw=2.2, label="Real")
    if "prevista" in dem:
        ax.plot(range(len(dem["prevista"])), dem["prevista"].values, color=C["coral"], lw=1.3, ls="--", label="Prevista")
    prog = res["series"].get("demanda_programada")
    if prog is not None and prog.notna().mean() > 0.3:
        ax.plot(range(len(prog)), prog.values, color=C["ciruela"], lw=1.3, ls=":", label="Programada")
    _ejes_dias(ax, dem["real"].index)
    ax.set_ylabel("MW")
    ax.set_ylim(bottom=0)
    _leyenda(ax, 3)
    d.guardar(fig)


def captura(d, res, cfg, t):
    cs = res["captura"]
    if not cs:
        return
    fig = d.diapositiva(t.get("h_solar", "Precio capturado por tecnología"), t.get("p_solar", ""),
                        "Fuente: ESIOS (REE) y demanda.ree.es. Precio capturado = Σ(precio × generación) / Σ generación, con generación en tiempo real y precio diario. Tiempo real de REE "
                        "(telemedida y estimación, cada 5 min); el balance oficial (REData) puede diferir, sobre todo en FV: se usa el tiempo real porque es la única serie cuartohoraria.")
    ax = d.eje(fig, caja=[0.07, 0.12, 0.45, 0.62])
    nombres = {"gen_solar_fv": "Solar FV", "gen_eolica": "Eólica"}
    ks = list(cs)
    x = np.arange(len(ks) + 1)
    vals = [res["precio_medio"]] + [cs[k]["precio"] for k in ks]
    cols = [C["gris"]] + [C["coral"] if k == "gen_solar_fv" else C["azul"] for k in ks]
    b = ax.bar(x, vals, color=cols, width=0.55)
    ax.set_xticks(x)
    from .validacion import marca

    ax.set_xticklabels(["Precio medio"] + [nombres[k] + marca(res, "captura") for k in ks])
    for r, v in zip(b, vals):
        ax.text(r.get_x() + r.get_width() / 2, v + max(vals) * 0.02, n(v), ha="center", fontweight="bold")
    ax.set_ylabel("€/MWh")
    ax2 = fig.add_axes([0.56, 0.12, 0.385, 0.62])
    ax2.set_facecolor("none")
    for sp in ("top", "right"):
        ax2.spines[sp].set_visible(False)
    ax2.grid(axis="y", color=C["linea"], lw=0.7)
    for k in ks:
        g = res["series"][k]
        ax2.plot(range(len(g)), g.values / 1000, lw=1.2, color=C["coral"] if k == "gen_solar_fv" else C["azul"], label=nombres[k])
    _ejes_dias(ax2, res["series"][ks[0]].index)
    ax2.set_ylabel("GW")
    ax2.set_title("Generación en tiempo real", fontsize=10, color=C["gris"], loc="left")
    ax2.legend(frameon=False, fontsize=9, loc="upper right")
    d.guardar(fig)


def tabla_mercados(d, res, cfg):
    filas = []

    def stats(nom, mag, uni, s, total=False):
        if s is None or s.notna().mean() < 0.3:
            return
        v = s.dropna()
        cub = f"{v.index[0].tz_convert(TZ_).strftime('%d-%m')} a {v.index[-1].tz_convert(TZ_).strftime('%d-%m')}"
        tot = n(s.sum() / 4, 0) if total else "—"
        filas.append((nom, mag, uni, cub, n(s.mean()), n(s.min()), n(s.max()), tot))
    stats("Mercado diario", "Precio", "€/MWh", res["spot"])
    for k, v in cfg.get("opcionales", {}).items():
        s = res["series"].get(k)
        mag = {"precio": "Precio", "banda_precio": "Precio banda", "banda_mw": "Banda (MW)",
               "energia": "Energía", "energia_balance": "Energía balance", "potencia": "Generación"}.get(v.get("tipo"), "")
        stats(v["nombre"], mag, v.get("unidad", ""), s, total=v.get("tipo") in ("energia", "energia_balance", "potencia"))
    for k, nom in (("demanda_real", "Demanda real"), ("demanda_prevista", "Demanda prevista"), ("demanda_programada", "Demanda programada")):
        stats(nom, "Potencia", "MW", res["series"].get(k), total=(k == "demanda_real"))
    por = 14
    for pag in range(0, len(filas), por):
        fig = d.diapositiva("Qué publicó cada mercado" + (f" ({pag // por + 1}/{(len(filas) - 1) // por + 1})" if len(filas) > por else ""),
                            "Medio, mínimo y máximo se calculan sobre los valores de cada cuarto de hora, y el total solo tiene sentido en la energía (potencia media dividida entre cuatro). "
                            "La energía de mercados distintos no se puede sumar.")
        cols = ["Mercado", "Magnitud", "Unidad", "Cubre", "Medio", "Mínimo", "Máximo", "Total (MWh)"]
        xs = [0.055, 0.30, 0.43, 0.51, 0.66, 0.75, 0.84, 0.935]
        al = ["left", "left", "left", "left", "right", "right", "right", "right"]
        fig.add_artist(Rectangle((0.045, 0.725), 0.91, 0.045, color=C["verde"], transform=fig.transFigure))
        for x, c, a_ in zip(xs, cols, al):
            fig.text(x, 0.7475, c, color="white", fontsize=9.5, fontweight="bold", va="center", ha=a_)
        for i, fila in enumerate(filas[pag:pag + por]):
            y = 0.70 - i * 0.0415
            if i % 2 == 0:
                fig.add_artist(Rectangle((0.045, y - 0.0207), 0.91, 0.0415, color=C["panel"], transform=fig.transFigure))
            for x, v, a_ in zip(xs, fila, al):
                fig.text(x, y, v, fontsize=8.6, va="center", ha=a_)
        d.guardar(fig)


def tendencia(d, res, t):
    fig = d.diapositiva(t["h_tend"],
                        "Cinco semanas seguidas, la actual incluida. El precio medio y el techo de arbitraje no siempre se mueven juntos: "
                        "lo que paga a una batería es la forma del día y el spread, no el nivel del precio.")
    ax = d.eje(fig)
    s = res["semanas"]
    x = np.arange(len(s))
    ax.bar(x, [v["bess_dia"] for v in s], color=C["mostaza"], width=0.55, label="Techo arbitraje (€/MW·día)")
    for xi, v in zip(x, s):
        ax.text(xi, v["bess_dia"] + 4, n(v["bess_dia"], 0), ha="center", fontsize=9, color=C["marron"])
    ax.set_ylabel("€/MW·día")
    ax.set_xticks(x)
    ax.set_xticklabels([v["corta"] for v in s])
    ax.set_ylim(0, np.nanmax([v["bess_dia"] for v in s] + [1.0]) * 1.25)
    ax2 = ax.twinx()
    ax2.set_ylim(0, np.nanmax([v["precio_medio"] for v in s] + [1.0]) * 1.25)
    ax2.plot(x, [v["precio_medio"] for v in s], color=C["verde"], lw=3, marker="o", label="Precio medio (€/MWh)")
    ax2.set_ylabel("€/MWh")
    ax2.spines["top"].set_visible(False)
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, loc="upper center", bbox_to_anchor=(0.5, -0.07), ncol=2, frameon=False)
    d.guardar(fig)


def metodologia(d, res, cfg, meta, i3_estado=None):
    fig = d.diapositiva("Cómo leer este informe", fuente="El panel de mercados es de ESIOS y refleja lo publicado en el momento de generar el informe; el I3 llega a los cuatro días y el I90, a los noventa.")
    notas = [
        "El signo es el que publica REE: la compra es negativa, así que un ingreso negativo es un coste.",
        "Las celdas vacías son conceptos que REE no valora (bilaterales, indisponibilidades, desvíos comerciales), no ceros.",
        "La energía de mercados distintos no se puede sumar: lo vendido en el diario y recomprado en restricciones aparecería dos veces. El ingreso sí se suma, porque son euros.",
        "Las restricciones salen del I3, que agrega por tecnología: aquí no hay unidad de programación ni empresa. El detalle activo a activo está en el I90, con noventa días de retraso.",
        "En restricciones, el precio publicado no se abre por tipo: el €/MWh de COT y el de SOT de una misma fila son el mismo.",
        "COT y SOT: el I3 da el ingreso bruto (energía × precio de restricciones). La prima sobre el spot (ingreso − energía × precio del diario del mismo periodo) es lo que se puede llamar coste del servicio; la referencia previa al apagón (1-ene a 27-abr-2025) es un contrafactual propio. La cifra oficial de la operación reforzada es la de REE y la CNMC.",
        "Tiempo real: cuando ESIOS deja huecos, se completan con REE en tiempo real (demanda.ree.es) tras validar cada serie en los cuartos comunes; el origen de cada serie sale en «Series y fuentes» y en el control de calidad.",
        "Techo de arbitraje, ratio de captura y semáforos son cálculos propios de este informe con datos públicos: sirven para comparar semanas, no son ingresos ni recomendaciones.",
        "Calendario: el lunes se publica la edición provisional (mercados, balance, mix y baterías completos; las secciones de I3 con la última semana completa) y, en cuanto REE publica el I3 de los siete días (D+4: el del domingo, entre el jueves y el viernes), el informe se regenera solo con todas las secciones de la semana.",
    ]
    y = 0.84
    for p in notas:
        txt = textwrap.fill(p, 150)
        fig.add_artist(Circle((0.055, y - 0.004), 0.0035, color=C["acento"], transform=fig.transFigure))
        fig.text(0.068, y + 0.009, txt, fontsize=10, va="top", linespacing=1.4)
        y -= 0.036 * (txt.count("\n") + 1) + 0.022
    if i3_estado:
        fig.text(0.06, 0.09, textwrap.fill("Estado del I3: " + " ".join(i3_estado), 170), fontsize=8.5, color=C["gris"], va="top")
    if res.get("_errores_pdf"):
        fig.text(0.06, 0.15, textwrap.fill("Páginas omitidas en esta edición por un dato que no se pudo procesar: " + "; ".join(res["_errores_pdf"]), 170),
                 fontsize=8.5, color=C["coral"], va="top")
    d.guardar(fig)
    fig = d.diapositiva("Series utilizadas y su cobertura", fuente="Cobertura = porcentaje de cuartos de hora de la semana con dato; «REE x %» = parte completada con REE en tiempo real (el resto, ESIOS). El IDA3 cubre por diseño solo de 12:00 a 24:00 (≈ 50 %); en el resto, una cobertura baja es un día que el mercado no se celebró o que ESIOS aún no ha publicado.")
    y = 0.80
    cob = list(res["cobertura"].items())
    mitad = (len(cob) + 1) // 2
    for col, tramo in enumerate((cob[:mitad], cob[mitad:])):
        yy = y
        x0 = 0.05 + col * 0.47
        for k, c in tramo:
            m = meta.get(k, {})
            fig.text(x0, yy, textwrap.shorten(str(m.get("nombre", k)), 30), fontsize=8.5, va="center")
            fig.text(x0 + 0.24, yy, f"ID {m.get('id', '—')}", fontsize=8.5, va="center", color=C["gris"])
            est = "ESTIMA" in m.get("aviso", "")                      # completada con estimación: no es dato publicado
            ok = c > 0.97 or (k in ("ida3", "casada_ida3") and c >= 0.45)  # el IDA3 solo cubre 12-24 h por diseño
            o = m.get("origen")
            fig.text(x0 + 0.42, yy, f"{c * 100:.0f} %" + (" est." if est else "") + (f" · REE {o['ree'] * 100:.0f} %" if o and o["ree"] > 0 else ""),
                     fontsize=8.5, va="center", ha="right", color=C["mostaza"] if est else (C["verde"] if ok else C["coral"]))
            yy -= 0.034
    avisos = [f"{m['nombre']}: {m['aviso']}" for m in meta.values() if m.get("aviso")]
    if avisos:
        txt_av = textwrap.fill("Avisos: " + " | ".join(avisos), 215)
        lineas = txt_av.split("\n")
        if len(lineas) > 7:
            txt_av = "\n".join(lineas[:7]) + " […]"
        fig.text(0.05, min(0.27, yy - 0.01), txt_av, fontsize=7.4, color=C["coral"], va="top", linespacing=1.3)
    d.guardar(fig)


# ------------------------------------------------------------------ orquestación
def generar_pdf(res, cfg, meta, ruta, demo=False, i3=None, i3_hist=None, i3_estado=None, img_dir=None):
    """i3: tabla I3 de la semana (o None). i3_hist: histórico desde 2025-01-01 (o None).

    Cada diapositiva va envuelta en Deck.seguro: si una falla (dato raro, serie vacía), se omite
    esa página, se anota en «Cómo leer este informe» y el informe sale igual."""
    from . import extras as X
    from . import pdf_i3 as P3
    from . import validacion as V

    res["_meta"] = meta
    t = redactar(res)
    per = f"semana {res['etiqueta'][-2:]}/{res['etiqueta'][:4]}"
    d = Deck(ruta, cfg.get("marca", "Radar del mercado eléctrico"), cfg.get("autor", ""), per)
    d.img_dir = img_dir
    S = d.seguro
    dias = pd.DatetimeIndex([pd.Timestamp(x) for x in res["dias"]])
    rango_i3 = f"{res['dias'][0]} a {res['dias'][-1]} (7 días)"
    ant = bool(res.get("i3_anterior")) and i3 is not None
    if i3 is not None and len(i3):
        fi = sorted(pd.to_datetime(i3["fecha"]).dt.date.unique())
        dias = pd.DatetimeIndex([pd.Timestamp(x) for x in fi])          # los días del I3 (la semana anterior si es provisional)
        rango_i3 = f"{fi[0]} a {fi[-1]} ({len(fi)} días)" + (" · semana anterior" if ant else "")
    sub_ant = (f" Edición provisional: se usa el I3 de la semana anterior ({rango_i3.split(' (')[0]}); el de esta semana llega entre el jueves y el viernes "
               "y el informe se actualiza solo.") if ant else ""
    portada(d, res, cfg)
    S(resumen, d, res, t)
    S(X.sec_senales, d, res, cfg)
    # ---- 01 mercados
    separador(d, 1, "Los mercados del periodo", "Precio, energía casada, servicios de balance y demanda, cuarto de hora a cuarto de hora.")
    S(precios, d, res, cfg)
    est = [m["aviso"] for k, m in meta.items() if k.startswith("afrr_banda_p") and "ESTIMA" in m.get("aviso", "")]
    res["nota_banda"] = ("Parte de la semana es ESTIMADA: " + est[0].rstrip(".").split("; ")[-1] + ".") if est else ""
    S(lineas_tipo, d, res, cfg, "banda_precio", "Precio de la banda de aFRR",
      "La banda se contrata en potencia, no en energía: su precio va en €/MW y por eso no cabe en el mismo eje que el resto.", "€/MW",
      fuente=("Fuente: ESIOS (REE). " + res["nota_banda"]) if res["nota_banda"] else None)
    S(lineas_tipo, d, res, cfg, "energia", "Energía casada en los mercados",
      "Energía casada en cada cuarto de hora, leída como potencia (MW medios). La energía de cada mercado no se puede sumar entre sí: "
      "lo vendido en el diario y recomprado en un intradiario aparecería dos veces.", "MW")
    S(lineas_tipo, d, res, cfg, "energia_balance", "Servicios de balance: energía activada y asignada",
      "aFRR activada (lo que la regulación secundaria movió de verdad) y mFRR asignada en activación programada, en MW medios por cuarto de hora. "
      "Es el volumen que se reparten las unidades que prestan balance, baterías incluidas.", "MW")
    asig = any(k in res["series"] and res["series"][k].notna().mean() > 0.3 for k in ("afrr_banda_subir", "afrr_banda_bajar"))
    S(lineas_tipo, d, res, cfg, "banda_mw", "Banda de aFRR: asignada y requerida" if asig else "Banda de aFRR requerida por REE",
      "Potencia reservada en cada sentido (asignada, ID 632/633) y la que pide REE (requerida, ID 630/631)." if asig else
      "Potencia de banda que pide REE en cada sentido (requerida, ID 630/631). ESIOS no ha publicado esta semana la banda asignada "
      "(ID 632/633), así que solo se muestra la requerida.", "MW")
    S(demanda, d, res, t)
    S(X.sec_mix, d, res)
    S(V.pag_redata, d, res)
    S(tabla_mercados, d, res, cfg)
    ok3 = i3 is not None and len(i3) > 0
    if ok3:
        # ---- 02 sector
        separador(d, 2, "Sector: la foto por tecnología (I3)", "Qué cobra cada tecnología en cada mercado, con la liquidación publicada por REE." + sub_ant)
        S(P3.precio_capturado, d, i3, rango_i3)
        S(P3.ingreso_tabla, d, i3, rango_i3)
        S(P3.ingreso_dos_escalas, d, i3, rango_i3)
        for tec, nom in P3.TEC_CLAVE:
            S(P3.tecnologia_detalle, d, i3, tec, {"Solar FV": "Solar fotovoltaica"}.get(nom, nom.replace("Almac. gen.", "Almacenamiento generación").replace("Almac. cons.", "Almacenamiento consumo")), dias, rango_i3)
        # ---- 03 restricciones
        separador(d, 3, "Restricciones técnicas (I3)", "Cómo se mueve la energía entre el programa del mercado y el programa final, y quién paga el control de tensión." + sub_ant)
        S(P3.sankey, d, i3, None, "Toda la energía · cascada de programas",
          "La cadena de programas del PO 3.1, con el ancho de cada cinta proporcional a la energía. Las restricciones entran dos veces: las del PBF antes de la primera sesión de intradiario "
          "y las de tiempo real después. En el conjunto del sistema las dos ramas casi se cancelan: las restricciones no crean ni destruyen energía, la mueven de unas tecnologías a otras.", rango_i3)
        S(P3.tabla_recorte, d, i3, rango_i3)
        for tec, nom in (("Solar fotovoltaica", "Solar fotovoltaica"), ("Eólica", "Eólica"), ("Solar térmica", "Solar térmica")):
            S(P3.sankey, d, i3, tec, f"{nom} · cascada de programas",
              "La misma cadena para una sola tecnología. Aquí la rama de subir prácticamente no existe: a una renovable las restricciones le quitan energía, casi nunca se la piden.", rango_i3)
            S(P3.programa_dia, d, i3, tec, nom, dias, rango_i3)
        S(P3.fase_tipologia, d, i3, dias, rango_i3)
        S(P3.tabla_fases, d, i3, rango_i3)
        S(P3.reparto_tecnologia, d, i3, rango_i3)
        if i3_hist is not None and len(i3_hist):
            f0, f1 = i3_hist["fecha"].min().date(), i3_hist["fecha"].max().date()
            S(P3.operacion_reforzada, d, i3_hist, f"{f0} a {f1} ({(f1 - f0).days + 1} días)", oficiales=cfg.get("oficiales_operacion_reforzada"))
    # ---- 04 lectura propia
    n_sec = 4 if ok3 else 2
    separador(d, n_sec, "Almacenamiento y renovables: lectura propia", "Lo que el mercado dice sobre baterías, solar y servicios de balance, más allá de las liquidaciones.")
    S(mapa_calor, d, res)
    S(X.sec_duracion_precios, d, res)
    S(X.sec_rango_diario, d, res)
    S(perfil, d, res)
    S(bateria, d, res, cfg, t)
    S(X.sec_multimercado, d, res)
    S(X.sec_baterias, d, res)
    S(X.sec_duraciones, d, res, cfg)
    S(X.sec_banda, d, res, cfg)
    S(X.sec_primas, d, res, cfg)
    S(captura, d, res, cfg, t)
    S(X.sec_canibalizacion, d, res)
    S(X.sec_residual, d, res)
    if not S(X.sec_historico, d, res):
        S(tendencia, d, res, t)
    S(X.sec_glosario, d)
    res["_errores_pdf"] = list(d.errores)
    metodologia(d, res, cfg, meta, i3_estado)
    S(V.pag_fuentes, d, res, meta)
    S(V.pag_control, d, res)                      # página final: control de calidad de los datos
    d.cerrar()
    if d.errores:
        print("AVISO: páginas omitidas por error:\n  " + "\n  ".join(d.errores))
    return d.n, d.paginas
