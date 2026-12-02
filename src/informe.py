"""Construye los gráficos (Plotly, como JSON) y renderiza la plantilla HTML."""
import json
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path

import numpy as np
import pandas as pd
from jinja2 import Environment, FileSystemLoader, select_autoescape

from .narrativa import etiqueta_dia, n, rango, redactar

TZ = "Europe/Madrid"
RAIZ = Path(__file__).resolve().parent.parent


def _l(a):
    """Lista JSON-segura (NaN -> None)."""
    out = []
    for v in np.asarray(a, dtype=object).tolist() if not isinstance(a, list) else a:
        if isinstance(v, (float, np.floating)):
            out.append(None if (np.isnan(v) or np.isinf(v)) else round(float(v), 3))
        else:
            out.append(v)
    return out


def _eje_semana(idx):
    """Ticks al inicio de cada día local (correcto con días de 23/25 h)."""
    loc = idx.tz_convert(TZ)
    vals, txt, ult = [], [], None
    for i, t in enumerate(loc):
        if t.date() != ult:
            vals.append(i)
            txt.append(etiqueta_dia(t.date()))
            ult = t.date()
    return vals, txt


def graficos(res):
    ch = {}
    dias = res["dias"]
    ylab = [etiqueta_dia(d) for d in dias]

    # --- mapa de calor
    z = res["calor"]
    zmin = float(min(0, np.nanmin(z)))
    zmax = float(np.nanpercentile(z, 99))
    z0 = (0 - zmin) / (zmax - zmin) if zmax > zmin else 0
    esc = [[0, "#b23a48"], [z0, "#f1ede4"]] if z0 > 0.001 else [[0, "#f1ede4"]]
    for f, c in ((0.35, "#7fc6c1"), (0.7, "#1f7a8c"), (1, "#10263a")):
        esc.append([round(z0 + (1 - z0) * f, 4), c])
    txt = [[f"{s // 4:02d}:{(s % 4) * 15:02d}" for s in range(96)]] * len(dias)
    c, d = res["marcas_carga"], res["marcas_desc"]
    ch["g_calor"] = {
        "data": [
            {
                "type": "heatmap", "z": [_l(r) for r in z], "x": list(range(96)), "y": ylab,
                "text": txt, "colorscale": esc, "zmin": zmin, "zmax": zmax, "hoverongaps": False,
                "hovertemplate": "%{y} · %{text}<br>%{z:.1f} €/MWh<extra></extra>",
                "colorbar": {"thickness": 10, "len": 0.9, "title": {"text": "€/MWh"}},
            },
            {
                "type": "scatter", "mode": "markers", "name": "Carga óptima", "x": c[0], "y": [ylab[i] for i in c[1]],
                "marker": {"size": 4, "color": "#13212c"}, "hoverinfo": "skip",
            },
            {
                "type": "scatter", "mode": "markers", "name": "Descarga óptima", "x": d[0], "y": [ylab[i] for i in d[1]],
                "marker": {"size": 4, "color": "#ffffff", "line": {"width": 0.6, "color": "#13212c"}}, "hoverinfo": "skip",
            },
        ],
        "layout": {
            "height": 330, "margin": {"l": 52, "r": 10, "t": 8, "b": 56},
            "xaxis": {"tickvals": list(range(0, 96, 8)), "ticktext": [f"{h:02d}h" for h in range(0, 24, 2)], "showgrid": False},
            "yaxis": {"type": "category", "autorange": "reversed", "showgrid": False},
            "legend": {"orientation": "h", "y": -0.2, "x": 0},
        },
    }

    # --- ingreso diario batería
    vals = [res["bess_por_dia"].get(x, np.nan) for x in dias]
    ch["g_bess"] = {
        "data": [{
            "type": "bar", "x": ylab, "y": _l(vals), "marker": {"color": "#1f7a8c"},
            "text": [n(v, 0) if not np.isnan(v) else "" for v in vals], "textposition": "outside",
            "hovertemplate": "%{x}<br>%{y:.0f} €/MW<extra></extra>",
        }],
        "layout": {"height": 260, "margin": {"l": 52, "r": 10, "t": 20, "b": 36},
                   "yaxis": {"title": {"text": "€/MW·día"}, "rangemode": "tozero"}},
    }

    # --- perfil intradía
    pa, pp = res["perfil_act"], res["perfil_prev"]
    ch["g_perfil"] = {
        "data": [
            {"type": "scatter", "mode": "lines", "name": "Esta semana", "x": _l(list(pa.index / 60)), "y": _l(pa.values),
             "line": {"color": "#1f7a8c", "width": 3}},
            {"type": "scatter", "mode": "lines", "name": "Media 4 semanas anteriores", "x": _l(list(pp.index / 60)), "y": _l(pp.values),
             "line": {"color": "#8a99a4", "width": 2, "dash": "dash"}},
        ],
        "layout": {"height": 290, "margin": {"l": 52, "r": 10, "t": 8, "b": 40},
                   "xaxis": {"tickvals": list(range(0, 24, 3)), "ticktext": [f"{h:02d}h" for h in range(0, 24, 3)]},
                   "yaxis": {"title": {"text": "€/MWh"}}, "legend": {"orientation": "h", "y": -0.22}},
    }

    # --- tendencia 5 semanas (+ historial)
    s = res["semanas"]
    ch["g_tend"] = {
        "data": [
            {"type": "bar", "name": "Techo batería (€/MW·día)", "x": [x["corta"] for x in s], "y": _l([x["bess_dia"] for x in s]),
             "marker": {"color": "#d9902f"}, "yaxis": "y2", "opacity": 0.85},
            {"type": "scatter", "mode": "lines+markers", "name": "Precio medio (€/MWh)", "x": [x["corta"] for x in s],
             "y": _l([x["precio_medio"] for x in s]), "line": {"color": "#1f7a8c", "width": 3}},
        ],
        "layout": {"height": 270, "margin": {"l": 52, "r": 56, "t": 8, "b": 40},
                   "yaxis": {"title": {"text": "€/MWh"}},
                   "yaxis2": {"overlaying": "y", "side": "right", "showgrid": False, "title": {"text": "€/MW·día"}, "rangemode": "tozero"},
                   "legend": {"orientation": "h", "y": -0.22}},
    }

    # --- demanda
    d = res["demanda"]
    if d:
        idx = d["real"].index
        tv, tt = _eje_semana(idx)
        tr = [{"type": "scatter", "mode": "lines", "name": "Real", "x": list(range(len(idx))), "y": _l(d["real"].values),
               "line": {"color": "#10263a", "width": 2}}]
        if "prevista" in d:
            tr.append({"type": "scatter", "mode": "lines", "name": "Prevista", "x": list(range(len(idx))), "y": _l(d["prevista"].values),
                       "line": {"color": "#d9902f", "width": 1.5, "dash": "dot"}})
        ch["g_dem"] = {"data": tr, "layout": {"height": 270, "margin": {"l": 60, "r": 10, "t": 8, "b": 40},
                       "xaxis": {"tickvals": tv, "ticktext": tt}, "yaxis": {"title": {"text": "MW"}},
                       "legend": {"orientation": "h", "y": -0.22}}}

    # --- otros mercados
    if res["extras"]:
        idx = res["spot"].index
        tv, tt = _eje_semana(idx)
        tr = [{"type": "scatter", "mode": "lines", "name": "Mercado diario", "x": list(range(len(idx))), "y": _l(res["spot"].values),
               "line": {"color": "#10263a", "width": 2}}]
        for e in res["extras"]:
            principal = e["nombre"].startswith("Intradiario")       # el resto (balance) se activa desde la leyenda
            tr.append({"type": "scatter", "mode": "lines", "name": e["nombre"], "x": list(range(len(idx))), "y": _l(e["serie"].values),
                       "line": {"width": 1.2}, "opacity": 0.8, **({} if principal else {"visible": "legendonly"})})
        ch["g_merc"] = {"data": tr, "layout": {"height": 330, "margin": {"l": 52, "r": 10, "t": 8, "b": 40},
                        "xaxis": {"tickvals": tv, "ticktext": tt}, "yaxis": {"title": {"text": "€/MWh"}},
                        "legend": {"orientation": "h", "y": -0.25}}}

    # --- mix de generación (apilado, GW)
    m = res.get("mix")
    if m:
        from .extras import COL_MIX, ORDEN_MIX

        g = m["series"]
        tv, tt = _eje_semana(g.index)
        tr = []
        for k in [k for k in ORDEN_MIX if k in g.columns and g[k].fillna(0).sum() > 0]:
            tr.append({"type": "scatter", "mode": "lines", "stackgroup": "g", "name": m["nombres"].get(k, k), "x": list(range(len(g))),
                       "y": _l((g[k].fillna(0) / 1000).values), "line": {"width": 0, "color": COL_MIX.get(k)}, "fillcolor": COL_MIX.get(k),
                       "hovertemplate": "%{y:.1f} GW<extra>" + m["nombres"].get(k, k) + "</extra>"})
        dem = res["series"].get("demanda_real")
        if dem is not None and dem.notna().mean() > 0.5:
            tr.append({"type": "scatter", "mode": "lines", "name": "Demanda", "x": list(range(len(g))), "y": _l((dem / 1000).values),
                       "line": {"color": "#13212c", "width": 1.4, "dash": "dash"}})
        ch["g_mix"] = {"data": tr, "layout": {"height": 340, "margin": {"l": 52, "r": 10, "t": 8, "b": 40},
                       "xaxis": {"tickvals": tv, "ticktext": tt}, "yaxis": {"title": {"text": "GW"}},
                       "legend": {"orientation": "h", "y": -0.22}, "hovermode": "x unified"}}

    # --- baterías del sistema: perfil medio de carga/entrega frente al precio
    b = res.get("baterias")
    if b:
        pn, pa = b["perfil_neto"], res["perfil_act"]
        ch["g_bat"] = {"data": [
            {"type": "bar", "name": "Entrega (MW)", "x": _l(list(pn.index / 60)), "y": _l(pn.clip(lower=0).values), "marker": {"color": "#5F8D4E"}},
            {"type": "bar", "name": "Carga (MW)", "x": _l(list(pn.index / 60)), "y": _l(pn.clip(upper=0).values), "marker": {"color": "#b23a48"}},
            {"type": "scatter", "mode": "lines", "name": "Precio diario (€/MWh)", "x": _l(list(pa.index / 60)), "y": _l(pa.values),
             "yaxis": "y2", "line": {"color": "#1f7a8c", "width": 2.5}},
        ], "layout": {"height": 300, "barmode": "relative", "margin": {"l": 52, "r": 56, "t": 8, "b": 40},
                      "xaxis": {"tickvals": list(range(0, 24, 3)), "ticktext": [f"{h:02d}h" for h in range(0, 24, 3)]},
                      "yaxis": {"title": {"text": "MW medios"}},
                      "yaxis2": {"overlaying": "y", "side": "right", "showgrid": False, "title": {"text": "€/MWh"}},
                      "legend": {"orientation": "h", "y": -0.22}}}

    # --- histórico semanal
    h = res.get("historico")
    if h is not None and len(h) >= 3:
        h = h.sort_values("lunes").tail(60)
        et = h["etiqueta"].tolist()
        ch["g_hist"] = {"data": [
            {"type": "bar", "name": "Techo arbitraje 4 h (€/MW·día)", "x": et, "y": _l(h["bess_4h"].values), "marker": {"color": "#d9902f"}, "opacity": 0.8, "yaxis": "y2"},
            {"type": "scatter", "mode": "lines+markers", "name": "Precio medio (€/MWh)", "x": et, "y": _l(h["precio_medio"].values),
             "line": {"color": "#1f7a8c", "width": 2.5}, "marker": {"size": 4}},
            {"type": "scatter", "mode": "lines", "name": "Captura solar (% del medio)", "x": et, "y": _l(h["ratio_fv"].values),
             "line": {"color": "#b9751a", "width": 1.6, "dash": "dot"}},
        ], "layout": {"height": 320, "margin": {"l": 52, "r": 56, "t": 8, "b": 60},
                      "yaxis": {"title": {"text": "€/MWh · %"}},
                      "yaxis2": {"overlaying": "y", "side": "right", "showgrid": False, "title": {"text": "€/MW·día"}, "rangemode": "tozero"},
                      "xaxis": {"tickangle": -45}, "legend": {"orientation": "h", "y": -0.32}}}
    return ch


# Páginas del PDF que se exportan como imagen para la web. Desde el rediseño de dic-2026 la web no pega diapositivas
# del PDF (todo lo de la web es interactivo o nativo), así que la lista está vacía y no se generan imágenes nuevas.
WEB_CLAVES = []


def es_web(titulo):
    return bool(titulo) and any(titulo.startswith(k) for k in WEB_CLAVES)


def _esenciales(paginas):
    def clave(p):
        return next(i for i, k in enumerate(WEB_CLAVES) if (p["titulo"] or "").startswith(k))

    return sorted([p for p in paginas or [] if es_web(p["titulo"])], key=clave)


def _graficos_seguro(res):
    """Si un gráfico interactivo falla, la web sale igual (sin ese gráfico) en vez de no salir."""
    try:
        return graficos(res)
    except Exception as e:
        import traceback

        traceback.print_exc()
        print(f"AVISO: gráficos de la web omitidos ({type(e).__name__}: {str(e)[:100]})")
        return {}


def _simulador():
    """Cifras clave del simulador BESS mensual (docs/simulador/resumen.json, lo escribe el simulador). Solo se lee:
    si no existe o está mal, la web sale sin ese bloque."""
    import json
    f = RAIZ / "docs" / "simulador" / "resumen.json"
    try:
        s = json.loads(f.read_text(encoding="utf-8"))
        return s if s.get("c_trim") else None
    except (OSError, ValueError):
        return None


def _senales(res, cfg):
    """Semáforos de «Señales de la semana» (mismas reglas que la diapositiva del PDF) para pintarlos en la web."""
    try:
        from .extras import AMBAR, ROJO, VERDE, resumen_extras, senales
        cls = {ROJO: "r", AMBAR: "a", VERDE: "v"}
        return [{"perfil": nom, "estado": et, "clase": cls.get(col, "g"), "detalle": txt.split(" Regla:")[0]}
                for nom, (col, et), txt in senales(res, cfg, resumen_extras(res, cfg))]
    except Exception as e:
        print(f"AVISO: señales de la web omitidas ({type(e).__name__}: {str(e)[:100]})")
        return []


def graficos_sim(sim):
    """Gráficos interactivos del bloque del simulador: los prepara el propio simulador en docs/simulador/resumen.json
    (simulador/web.py), así la web semanal y la del simulador pintan exactamente lo mismo."""
    g = (sim or {}).get("graficos") or {}
    return {k: v for k, v in g.items() if k.startswith("g_sim_") and isinstance(v, dict) and v.get("data")}


def render(res, cfg, meta, demo=False, base="", paginas=None, pdf_url=None, npag=None):
    textos = redactar(res)
    env = Environment(loader=FileSystemLoader(RAIZ / "templates"), autoescape=select_autoescape(["html", "j2"]))
    env.filters["n"] = n
    tpl = env.get_template("informe.html.j2")
    semana_num = int(res["etiqueta"].split("S")[1])
    sim = None if demo else _simulador()
    charts = _graficos_seguro(res)
    charts.update(graficos_sim(sim))
    return tpl.render(
        res=res, t=textos, charts=charts, cfg=cfg, meta=meta, demo=demo, senales=_senales(res, cfg),
        rango=rango(res), semana_num=semana_num, anio=res["etiqueta"].split("-")[0],
        generado=datetime.now(ZoneInfo(TZ)).strftime("%d/%m/%Y %H:%M"),
        bat=cfg["bateria"], base=base,
        esenciales=_esenciales(paginas), npag=npag, pdf_url=pdf_url,
        sim=sim,
    )
