"""Web del simulador (docs/simulador/index.html) y gráficos interactivos que también usa la web semanal.

Todo sale de los resultados ya calculados (data/simulador/resultados) y del resumen de resumen_web: sin imágenes del PDF.
Misma línea visual que la web semanal (src no se importa: el simulador sigue aislado)."""
import html
import json

import pandas as pd

from .informe_sim import RES, n

TEAL, TEAL_C, AMBAR, ROJO = "#1f7a8c", "#9fc7cf", "#b9751a", "#b23a48"


def graficos(s):
    """Gráficos de la web semanal y de la del simulador a partir del resumen (resumen.json)."""
    ch = {}
    esc = s.get("escalera") or []
    if esc:
        ch["g_sim_esc"] = {"data": [{
            "type": "bar", "orientation": "h", "y": [e["nombre"] for e in esc], "x": [e["trim"] / 1000 for e in esc],
            "marker": {"color": [TEAL if e["clave"] == "c_operable" else TEAL_C for e in esc]},
            "text": [n(e["trim"] / 1000, 1) for e in esc], "textposition": "outside", "cliponaxis": False,
            "hovertemplate": "%{y}<br>%{x:.1f} k€/MW en el trimestre<extra></extra>"}],
            "layout": {"height": 280, "margin": {"l": 210, "r": 40, "t": 28, "b": 40},
                       "xaxis": {"title": {"text": "k€/MW en el trimestre"}, "rangemode": "tozero"}, "yaxis": {"automargin": True}}}
        if s.get("unef_c_trim"):
            u = s["unef_c_trim"] / 1000
            ch["g_sim_esc"]["layout"]["shapes"] = [{"type": "line", "x0": u, "x1": u, "yref": "paper", "y0": 0, "y1": 1,
                                                    "line": {"color": AMBAR, "width": 2, "dash": "dash"}}]
            ch["g_sim_esc"]["layout"]["annotations"] = [{"x": u, "yref": "paper", "y": 1.02, "text": f"UNEF C {n(u, 1)}",
                                                         "showarrow": False, "font": {"size": 11, "color": AMBAR}, "yanchor": "bottom"}]
    bar = s.get("barrido") or []
    if bar:
        mejor = max(bar, key=lambda b: b["tir"])
        x = [f"{b['h']:g} h" for b in bar]
        ch["g_sim_dur"] = {"data": [
            {"type": "bar", "name": "TIR antes de impuestos", "x": x, "y": [b["tir"] * 100 for b in bar],
             "marker": {"color": [TEAL if b is mejor else TEAL_C for b in bar]},
             "text": [n(b["tir"] * 100, 1) + " %" for b in bar], "textposition": "outside", "cliponaxis": False,
             "customdata": [[b["ingreso"] / 1000, b["capex"] / 1000] for b in bar],
             "hovertemplate": "%{x}: TIR %{y:.1f} %<br>Ingreso %{customdata[0]:.0f} k€/MW·año · CAPEX %{customdata[1]:.0f} k€/MW<extra></extra>"},
            {"type": "scatter", "mode": "markers", "name": "TIR tras impuesto de sociedades", "x": x,
             "y": [b["tir_is"] * 100 for b in bar], "marker": {"color": AMBAR, "size": 10, "symbol": "diamond"},
             "hovertemplate": "%{x}: %{y:.1f} % tras IS<extra></extra>"}],
            "layout": {"height": 290, "margin": {"l": 52, "r": 10, "t": 20, "b": 40},
                       "yaxis": {"title": {"text": "TIR (%)"}, "rangemode": "tozero"}, "legend": {"orientation": "h", "y": -0.2}}}
    par = sorted(s.get("partidas") or [], key=lambda p: p["eur"])
    if par:
        ch["g_sim_par"] = {"data": [{
            "type": "bar", "orientation": "h", "y": [p["nombre"] for p in par], "x": [p["eur"] / 1000 for p in par],
            "marker": {"color": [ROJO if p["eur"] < 0 else TEAL for p in par]},
            "text": [n(p["eur"] / 1000, 1) for p in par], "textposition": "outside", "cliponaxis": False,
            "hovertemplate": "%{y}: %{x:.1f} k€/MW<extra></extra>"}],
            "layout": {"height": 260, "margin": {"l": 160, "r": 40, "t": 8, "b": 40},
                       "xaxis": {"title": {"text": "k€/MW en el trimestre"}}, "yaxis": {"automargin": True}}}
    return ch


def _mensual(res, clave, ref):
    """Ingreso mensual del escenario y, donde UNEF lo publica, su valor."""
    m = res[clave][1]
    meses = [str(x) for x in m.index]
    MES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
    et = {k: f"{MES[int(k[5:7]) - 1]} {k[2:4]}" for k in meses}
    tr = [{"type": "bar", "name": "Simulador", "x": [et[k] for k in meses], "y": [round(v / 1000, 2) for v in m["total"]],
           "marker": {"color": TEAL_C}, "hovertemplate": "%{x}: %{y:.1f} k€/MW<extra>Simulador</extra>"}]
    xs = [k for k in meses if k in ref]
    if xs:
        tr.append({"type": "scatter", "mode": "markers", "name": "UNEF BESS Index", "x": [et[k] for k in xs],
                   "y": [round(ref[k]["total"] / 1000, 2) for k in xs], "marker": {"color": AMBAR, "size": 11, "symbol": "diamond"},
                   "hovertemplate": "%{x}: %{y:.1f} k€/MW<extra>UNEF</extra>"})
    return {"data": tr, "layout": {"height": 300, "margin": {"l": 52, "r": 10, "t": 8, "b": 50},
                                   "yaxis": {"title": {"text": "k€/MW·mes"}, "rangemode": "tozero"},
                                   "xaxis": {"tickangle": -45, "type": "category"}, "legend": {"orientation": "h", "y": -0.28}, "bargap": 0.25}}


def _sensibilidad():
    f = RES / "finanzas_sensibilidad.csv"
    if not f.exists():
        return None
    v = pd.read_csv(f)
    base = float(v.loc[v["caso"] == "Caso base", "tir_antes"].iloc[0]) * 100
    v = v[v["caso"] != "Caso base"].copy()
    v["d"] = v["tir_antes"] * 100 - base
    v = v.sort_values("d")
    return {"data": [{"type": "bar", "orientation": "h", "y": list(v["caso"]), "x": [round(x, 2) for x in v["d"]],
                      "base": 0, "marker": {"color": [ROJO if x < 0 else TEAL for x in v["d"]]},
                      "text": [n(x * 100, 1) + " %" for x in v["tir_antes"]], "textposition": "outside", "cliponaxis": False,
                      "hovertemplate": "%{y}: %{x:+.1f} puntos de TIR<extra></extra>"}],
            "layout": {"height": 320, "margin": {"l": 230, "r": 50, "t": 8, "b": 40},
                       "xaxis": {"title": {"text": f"puntos de TIR frente al caso base ({n(base, 1)} %)"}, "zeroline": True},
                       "yaxis": {"automargin": True}}}


CSS = """
:root{--bg:#f3f5f6;--card:#fff;--panel:#e9eef1;--ink:#13212c;--muted:#5b6b76;--rule:#d9e0e4;--teal:#1f7a8c;--teal-2:#e3f0f2;--amber:#b9751a;--red:#b23a48;
--font-body:system-ui,-apple-system,"Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif;--font-head:"Iowan Old Style","Palatino Linotype",Palatino,"Book Antiqua",Georgia,serif;--r:14px}
@media (prefers-color-scheme:dark){:root{--bg:#0e171e;--card:#15222b;--panel:#1b2b36;--ink:#e4ebf0;--muted:#97a8b3;--rule:#26363f;--teal:#5cc0d3;--teal-2:#173540;--amber:#e3a550;--red:#e0707d}}
*{box-sizing:border-box}html{scroll-behavior:smooth;scroll-padding-top:72px}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.6 var(--font-body);font-variant-numeric:tabular-nums;-webkit-font-smoothing:antialiased}
a{color:var(--teal)}.contenedor{max-width:1080px;margin:0 auto;padding:0 24px}
.barra{position:sticky;top:0;z-index:10;background:color-mix(in srgb,var(--bg) 88%,transparent);backdrop-filter:saturate(1.4) blur(10px);border-bottom:1px solid var(--rule)}
.barra .contenedor{display:flex;align-items:center;gap:22px;height:58px}
.marca{font:600 17px/1 var(--font-head);color:var(--ink);text-decoration:none;white-space:nowrap}.marca span{color:var(--teal)}
.barra nav{display:flex;gap:18px;font-size:14px;overflow-x:auto;flex:1;scrollbar-width:none}.barra nav a{color:var(--muted);text-decoration:none;white-space:nowrap}
.barra .acciones{display:flex;gap:8px}
.btn{display:inline-flex;align-items:center;background:var(--teal);color:#fff;padding:10px 18px;border-radius:999px;text-decoration:none;font-size:14.5px;font-weight:600;border:1px solid var(--teal);white-space:nowrap}
.btn.sec{background:transparent;color:var(--teal)}.btn.pq{padding:6px 13px;font-size:13px}
@media (prefers-color-scheme:dark){.btn{color:#0e171e}.btn.sec{color:var(--teal)}}
.portada{padding:56px 0 8px}.eti{display:flex;flex-wrap:wrap;gap:10px;align-items:center;color:var(--muted);font-size:14px;margin:0 0 14px}
.pildora{display:inline-block;padding:3px 10px;border-radius:999px;background:var(--panel);font-size:12.5px;font-weight:600;color:var(--ink)}
h1{font:600 clamp(26px,3.4vw,38px)/1.22 var(--font-head);margin:0 0 14px;max-width:26em;letter-spacing:-.01em}
.lead{color:var(--muted);max-width:68ch;margin:0 0 28px}
.kpis{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin:0 0 18px}
.kpi{background:var(--card);border:1px solid var(--rule);border-radius:var(--r);padding:18px 20px}
.kpi dt{font-size:13px;color:var(--muted);margin:0}.kpi dd{margin:6px 0 2px;font:600 32px/1.05 var(--font-head)}
.kpi dd small{font:500 14px var(--font-body);color:var(--muted);margin-left:2px}.kpi .sub{font-size:13px;color:var(--muted)}
.pdf{position:relative;background:var(--card);border:1px solid var(--rule);border-radius:var(--r);padding:22px 24px;margin:30px 0 0;display:flex;flex-wrap:wrap;gap:14px 30px;align-items:center;overflow:hidden}
.pdf::before{content:"";position:absolute;inset:0 auto 0 0;width:5px;background:var(--amber)}
.pdf div{flex:1 1 420px}.pdf h3{font:600 21px/1.25 var(--font-head);margin:0 0 6px}.pdf p{margin:0;color:var(--muted);font-size:14.5px}
.pdf ul{list-style:none;padding:0;margin:10px 0 0;display:flex;flex-wrap:wrap;gap:6px}.pdf li{font-size:12.5px;padding:3px 10px;border-radius:999px;background:var(--panel)}
section.bloque{margin:72px 0 0}.antetitulo{font-size:12.5px;font-weight:600;letter-spacing:.08em;text-transform:uppercase;color:var(--teal);margin:0 0 6px}
.bloque h2{font:600 clamp(22px,2.4vw,28px)/1.25 var(--font-head);margin:0 0 10px;max-width:34em}
.bloque > p{max-width:68ch;margin:0 0 18px;color:var(--muted)}
.tarjeta{background:var(--card);border:1px solid var(--rule);border-radius:var(--r);padding:14px 16px 8px}
.pestanas{display:flex;gap:6px;flex-wrap:wrap;margin:0 0 10px}
.pestanas button{font:600 13.5px var(--font-body);color:var(--muted);background:transparent;border:1px solid var(--rule);border-radius:999px;padding:7px 15px;cursor:pointer}
.pestanas button[aria-selected="true"]{background:var(--ink);border-color:var(--ink);color:var(--bg)}
.panelp{display:none}.panelp.activo{display:block}.leyenda{font-size:13.5px;color:var(--muted);margin:2px 2px 6px;max-width:80ch}
.mini{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin:14px 0 0}
.mini div{border-top:2px solid var(--teal);padding:10px 2px 0}.mini dt{font-size:12.5px;color:var(--muted)}
.mini dd{margin:2px 0 0;font:600 22px/1.2 var(--font-head)}.mini dd small{font:500 13px var(--font-body);color:var(--muted)}
.nota{color:var(--muted);font-size:13px;margin:10px 2px 0;max-width:80ch}
details{margin:16px 0 0}summary{cursor:pointer;font-weight:600}
table{border-collapse:collapse;width:100%;font-size:13.5px;margin:10px 0}th,td{padding:6px 10px 6px 0;border-bottom:1px solid var(--rule);text-align:right}
th:first-child,td:first-child{text-align:left}th{font-weight:600;color:var(--muted);font-size:12.5px}.tabla-scroll{overflow-x:auto}
footer{margin:88px 0 0;padding:28px 0 48px;border-top:1px solid var(--rule);color:var(--muted);font-size:13.5px}
@media (max-width:860px){.barra nav{display:none}.barra .contenedor{justify-content:space-between}.kpis{grid-template-columns:1fr 1fr}
.portada{padding-top:34px}.kpi{padding:14px}.kpi dd{font-size:26px}.tarjeta{padding:10px 8px 4px}}
"""

JS = """
const CHARTS = __CHARTS__;
function css(v){ return getComputedStyle(document.documentElement).getPropertyValue(v).trim(); }
function pintar(id){
  const el = document.getElementById(id);
  if (!el || !CHARTS[id] || el.offsetParent === null || typeof Plotly === 'undefined') return;
  const tinta = css('--ink'), regla = css('--rule');
  const spec = CHARTS[id], L = Object.assign({}, spec.layout);
  L.paper_bgcolor = 'rgba(0,0,0,0)'; L.plot_bgcolor = 'rgba(0,0,0,0)';
  L.font = { family: css('--font-body'), color: tinta, size: 12 };
  for (const ax of ['xaxis','yaxis','yaxis2']) if (L[ax]) L[ax] = Object.assign({ gridcolor: regla, zerolinecolor: regla, linecolor: regla }, L[ax]);
  let D = spec.data;
  if (el.clientWidth < 600 && L.margin && L.margin.l > 120){
    L.margin = Object.assign({}, L.margin, { l: 8 }); L.yaxis = Object.assign({}, L.yaxis, { showticklabels: false });
    L.bargap = 0.58; L.height = (L.height || 260) + 70; L.annotations = (L.annotations || []).slice();
    D.filter(tr => tr.orientation === 'h').forEach(tr => tr.y.forEach(y => L.annotations.push(
      { x: 0, xref: 'paper', y: y, yref: 'y', yshift: 19, xanchor: 'left', showarrow: false, text: y, font: { size: 11.5, color: tinta } })));
  }
  Plotly.react(el, D, L, { displayModeBar: false, responsive: true });
}
document.querySelectorAll('.pestanas').forEach(g => g.addEventListener('click', ev => {
  const b = ev.target.closest('button[data-p]'); if (!b) return;
  g.querySelectorAll('button').forEach(x => x.setAttribute('aria-selected', x === b ? 'true' : 'false'));
  g.parentElement.querySelectorAll(':scope > .panelp').forEach(p => p.classList.toggle('activo', p.id === b.dataset.p));
  document.querySelectorAll('#' + b.dataset.p + ' [id^="g_"]').forEach(x => pintar(x.id));
}));
const todo = () => Object.keys(CHARTS).forEach(pintar);
todo(); window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', todo);
"""


def _pestanas(paneles):
    """paneles: lista de (id_grafico, título de la pestaña, leyenda)."""
    if not paneles:
        return ""
    bot = "".join(f'<button role="tab" aria-selected="{"true" if i == 0 else "false"}" data-p="p_{g}">{html.escape(t)}</button>'
                  for i, (g, t, _) in enumerate(paneles))
    pan = "".join(f'<div class="panelp{" activo" if i == 0 else ""}" id="p_{g}"><p class="leyenda">{ley}</p><div id="{g}"></div></div>'
                  for i, (g, _, ley) in enumerate(paneles))
    return f'<div class="tarjeta"><div class="pestanas" role="tablist">{bot}</div>{pan}</div>'


def pagina(res, fin, s, filas, sal):
    """Escribe docs/simulador/index.html. `s` es el resumen (resumen.json), `filas` la tabla de escenarios del PDF."""
    from .paginas import _unef
    ch = graficos(s)
    mens = []
    for k, letra in (("unef_c", "C · stand-alone"), ("unef_a", "A · FV + BESS sin carga de red"), ("unef_b", "B · FV + BESS con carga de red")):
        if k in res:
            ch[f"g_m_{k}"] = _mensual(res, k, _unef(k))
            mens.append((f"g_m_{k}", letra, html.escape(res[k][0]) + ". Barras: simulador; rombos: UNEF BESS Index en los meses publicados."))
    sen = _sensibilidad()
    if sen:
        ch["g_sen"] = sen
    fo = fin.loc["c_operable"] if fin is not None and "c_operable" in fin.index else None
    pct = lambda x: n(x * 100, 1)

    k = []
    if s.get("c_trim"):
        d = s.get("c_desv_unef")
        k.append(("Con previsión perfecta (C)", n(s["c_trim"] / 1000, 1), "k€/MW",
                  f"{'+' if d >= 0 else ''}{n(d * 100, 1)} % frente al UNEF BESS Index" if d is not None else "en el trimestre"))
    if s.get("op_trim"):
        k.append(("Sin conocer los precios", n(s["op_trim"] / 1000, 1), "k€/MW", f"{n(s['op_captura'] * 100, 0)} % del techo alcanzable"))
    if s.get("tir_antes") is not None:
        k.append(("TIR del proyecto 4 h", pct(s["tir_antes"]), "%", f"{pct(s['tir_despues'])} % tras impuestos"))
    if s.get("mejor_horas"):
        k.append(("Duración más rentable", n(s["mejor_horas"], 0), "h", "comparando de 1 a 8 h"))
    kpis = "".join(f'<div class="kpi"><dt>{a}</dt><dd>{b}<small>{c}</small></dd><span class="sub">{d}</span></div>' for a, b, c, d in k)

    mini = ""
    if fo is not None:
        mini = (f'<dl class="mini"><div><dt>VAN a 15 años</dt><dd>{n(fo["van"] / 1000, 0)} <small>k€/MW</small></dd></div>'
                f'<div><dt>LCOS sin coste de carga</dt><dd>{n(fo["lcos"], 1)} <small>€/MWh</small></dd></div>'
                f'<div><dt>Recuperación</dt><dd>{n(fo["payback"], 0)} <small>años</small></dd></div>'
                f'<div><dt>CAPEX</dt><dd>{n(fo["capex"] / 1000, 0)} <small>k€/MW (ACER, 4 h)</small></dd></div></dl>')

    val = ""
    f = RES / "validacion_unef.csv"
    if f.exists():
        v = pd.read_csv(f)
        v = v[v["ok"].isin(["✔", "⚠"])]
        nom = {"unef_a": "A", "unef_b": "B", "unef_c": "C", "modo_diario_4h": "Solo diario (Modo)"}
        val = "".join(f'<tr><td>{nom.get(r.escenario, r.escenario)}</td><td>{html.escape(str(r.mes))}</td><td>{n(r["total UNEF"])}</td>'
                      f'<td>{n(r["total nuestro"])}</td><td>{r["desviación total"]} {r.ok}</td></tr>' for _, r in v.iterrows())
        val = ('<details><summary>Las 13 comparaciones, una a una</summary><div class="tabla-scroll"><table><thead><tr><th>Escenario</th>'
               '<th>Periodo</th><th>Referencia €/MW</th><th>Simulador €/MW</th><th>Desviación</th></tr></thead>'
               f'<tbody>{val}</tbody></table></div><p class="nota">Tolerancias: ±10 % mensual, ±15 % anual UNEF, ±8 % Modo.</p></details>')
    tabla = "".join(f"<tr><td>{html.escape(r[0])}</td><td>{r[1]}</td><td>{r[2]}</td><td>{r[3]}</td><td>{r[4]}</td></tr>" for r in filas)

    res_pan = _pestanas([(g, t, l) for g, t, l in [
        ("g_sim_esc", "Según cómo opere", "La misma batería de 50 MW y 4 h en el trimestre según cuánto sepa de antemano y cómo oferte. En azul, sin conocer los precios del día; la línea ámbar es el escenario C publicado por UNEF."),
        ("g_sim_par", "De qué mercados sale", "Reparto por mercado del ingreso sin conocer los precios (antes del coste de ciclado).")] if g in ch])
    rent_pan = _pestanas([(g, t, l) for g, t, l in [
        ("g_sim_dur", "Qué duración rinde más", "TIR a 15 años según la duración, con CAPEX, O&amp;M, IVPEE, degradación e impuesto de sociedades."),
        ("g_sen", "Qué la mueve", "Cuántos puntos de TIR gana o pierde la batería de 4 h operada sin conocer los precios si cambia cada supuesto.")] if g in ch])
    periodo = s.get("periodo", "")
    pag = s.get("paginas", "")
    doc = f"""<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Simulador BESS · Radar del mercado eléctrico</title><meta name="description" content="Cuánto ingresa una batería en el mercado eléctrico español, mercado a mercado, validado contra el UNEF BESS Index.">
<style>{CSS}</style></head><body>
<header class="barra"><div class="contenedor"><a class="marca" href="../index.html">Radar <span>·</span> mercado eléctrico</a>
<nav><a href="#resultados">Resultados</a><a href="#unef">Frente a UNEF</a><a href="#rentabilidad">Rentabilidad</a><a href="#escenarios">Escenarios</a></nav>
<div class="acciones"><a class="btn pq sec" href="../index.html">Radar semanal</a><a class="btn pq" href="simulador.pdf">PDF</a></div></div></header>
<main class="contenedor">
<section class="portada">
<p class="eti"><span class="pildora">Simulador BESS · mensual</span> Último trimestre: {periodo} · actualizado el {s.get('generado', '')}</p>
<h1>Cuánto gana de verdad una batería en el mercado español</h1>
<p class="lead">Una batería de 50 MW operada día a día en el diario, los intradiarios, el continuo, la banda y la activación de aFRR y la mFRR, con el orden real de cierre de los mercados y su estado de carga cuarto a cuarto. Con datos públicos de ESIOS (REE) y OMIE, y contrastada con el UNEF BESS Index.</p>
<dl class="kpis">{kpis}</dl>
<div class="pdf"><div><h3>El informe completo del simulador{f' · {pag} páginas' if pag else ''}</h3>
<p>Ficha trimestral de cada escenario con el detalle por mercado, evolución desde 2025, validación, un día de operación, rentabilidad y metodología.</p>
<ul><li>Escenarios A, B y C del BESS Index</li><li>Ingreso por mercado, mes a mes</li><li>Apuntamiento y ciclos</li><li>TIR, VAN y LCOS</li><li>Sensibilidad</li><li>Supuestos con fuente</li></ul></div>
<p><a class="btn" href="simulador.pdf">Abrir el PDF</a>&nbsp; <a href="simulador.pdf" download>Descargar</a></p></div>
</section>
<section class="bloque" id="resultados"><p class="antetitulo">Resultados · {periodo}</p>
<h2>Saber o no saber los precios: la diferencia que importa</h2>
<p>El techo con previsión perfecta es lo que publica un índice; lo que de verdad cobra una batería depende de cómo oferte sin conocer los precios del día.</p>{res_pan}</section>
<section class="bloque" id="unef"><p class="antetitulo">Validación</p>
<h2>Mes a mes frente al UNEF BESS Index</h2>
<p>{s.get('val_ok', '')} de {s.get('val_total', '')} referencias públicas (UNEF mensual y anual, Modo) quedan dentro de tolerancia.</p>
{_pestanas(mens)}{val}</section>
<section class="bloque" id="rentabilidad"><p class="antetitulo">Rentabilidad · stand-alone 50 MW</p>
<h2>Una batería de 4 h operada sin conocer los precios rinde un {pct(s['tir_antes']) if s.get('tir_antes') is not None else '—'} % de TIR</h2>
<p>Año base de ingresos, trayectoria que converge a la previsión de Modo para 2028, 15 años, WACC 10,9 %.</p>{rent_pan}{mini}</section>
<section class="bloque" id="escenarios"><p class="antetitulo">Todos los escenarios</p>
<h2>Ingreso de cada configuración en todo el periodo simulado</h2>
<details><summary>Ver la tabla de los once escenarios</summary><div class="tabla-scroll"><table><thead><tr><th>Escenario</th><th>Total periodo (€/MW)</th><th>Anualizado (€/MW·año)</th><th>Ciclos/día</th><th>Precio medio de descarga (€/MWh)</th></tr></thead><tbody>{tabla}</tbody></table></div></details>
<p class="nota">A, B, C, C techo y solo diario: previsión perfecta (cota superior). C operable y realista: deciden sin conocer los precios del día. Ingresos de mercado con GdO en los híbridos desde ene-2026, sin restricciones técnicas ni mecanismo de capacidad; la rentabilidad sí incluye CAPEX, O&amp;M, degradación, IVPEE, peaje de generación e IS. Referencias de optimización, no ingresos garantizados.</p></section>
<footer>Fuentes: ESIOS (REE), OMIE, OMIP, PVGIS (JRC) y ACER. Elaboración propia. · <a href="../index.html">Radar semanal</a> · <a href="simulador.pdf">PDF del simulador</a></footer>
</main>
<script src="https://cdn.plot.ly/plotly-2.35.2.min.js" charset="utf-8"></script>
<script>{JS.replace('__CHARTS__', json.dumps(ch, ensure_ascii=False))}</script>
</body></html>"""
    (sal / "index.html").write_text(doc, encoding="utf-8")
