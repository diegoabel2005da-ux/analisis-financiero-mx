"""Hojas del Excel con el análisis completo de cada acción de la canasta de la nota estructurada.

ANÁLISIS CANASTA (comparativo) y una hoja "AN <ticker>" por acción. Volatilidad, VaR, ES, beta, drawdown, DCF,
primas Black-Scholes, estrategias y cobertura con futuros se calculan con fórmulas sobre los precios descargados;
indicadores técnicos, figuras chartistas y estados financieros se escriben como resultados de la plataforma.
"""
from __future__ import annotations

import re

import numpy as np
import pandas as pd
from xlsxwriter.utility import xl_col_to_name as COL

from .reports_hojas10 import _bs, _chart, _hw
from .reports_nota import H_NOTA, q

H_COMP = "ANÁLISIS CANASTA"
N = q(H_NOTA)


def nombre_hoja(ticker: str, usados: set) -> str:
    base = "AN " + re.sub(r"[\[\]:*?/\\']", "", str(ticker)).upper()
    nombre, k = base[:31], 2
    while nombre.lower() in usados:
        nombre = f"{base[:28]} {k}"
        k += 1
    usados.add(nombre.lower())
    return nombre


def _num(v):
    try:
        return v is not None and not (isinstance(v, float) and np.isnan(v)) and np.isfinite(float(v))
    except (TypeError, ValueError):
        return False


def _tabla(ws, f, r0, c0, df: pd.DataFrame, titulo: str, hw, fmt_num=None, max_filas=60):
    ws.merge_range(r0, c0, r0, c0 + max(len(df.columns) - 1, 1), titulo, f.head)
    for j, c in enumerate(df.columns):
        ws.write(r0 + 1, c0 + j, str(c), hw)
    for i, (_, row) in enumerate(df.head(max_filas).iterrows()):
        for j, v in enumerate(row):
            if isinstance(v, (pd.Timestamp,)):
                ws.write(r0 + 2 + i, c0 + j, str(v.date()), f.txt)
            elif _num(v) and not isinstance(v, bool):
                ws.write_number(r0 + 2 + i, c0 + j, float(v), fmt_num or f.num)
            elif isinstance(v, float) and not np.isfinite(v):
                ws.write(r0 + 2 + i, c0 + j, "Ilimitada" if v > 0 else ("Ilimitada" if v < 0 else ""), f.txt_c)
            else:
                ws.write(r0 + 2 + i, c0 + j, "" if v is None or (isinstance(v, float) and np.isnan(v)) else str(v), f.txt)
    return r0 + 2 + min(len(df), max_filas) + 1


def hoja_accion(wb, f, x: dict, nombre: str, pf_ref: str) -> dict:
    ws = wb.add_worksheet(nombre)
    hw = _hw(wb)
    fi = x["ficha"]
    S = q(nombre)
    ws.merge_range("B2:L2", f"ANÁLISIS COMPLETO — {fi['empresa']} ({fi['ticker']}) · {fi['mercado']} · {fi['sector']}", f.bloque)
    ws.write("B3", f"Precios: Yahoo Finance, cierre del {fi['fecha']} ({fi['moneda']}). Análisis informativo: no cambia los pesos de la nota. "
                   "Celdas azules = supuestos editables; el resto son fórmulas o resultados de la plataforma.", f.nota)
    # ---------- series (columnas a la derecha) ----------
    serie = x["serie"]
    c = serie["Cierre"].dropna()
    al = serie.dropna()
    s0 = 4
    cS = 20  # U: fecha, V: cierre, W: r log, X: drawdown ; Z: fecha alineada, AA: cierre, AB: IPC, AC: r acción, AD: r IPC
    for j, e in enumerate(["Fecha", "Cierre", "Rend. log", "Drawdown"]):
        ws.write(s0, cS + j, e, hw)
    for i, (d, v) in enumerate(c.items()):
        R = s0 + 2 + i
        ws.write(R - 1, cS, str(d.date()), f.txt)
        ws.write_number(R - 1, cS + 1, float(v), f.num)
        if i > 0:
            ws.write_formula(R - 1, cS + 2, f"=LN({COL(cS + 1)}{R}/{COL(cS + 1)}{R - 1})", f.num6)
        ws.write_formula(R - 1, cS + 3, f"={COL(cS + 1)}{R}/MAX(${COL(cS + 1)}${s0 + 2}:{COL(cS + 1)}{R})-1", f.pct)
    n = len(c)
    rl = f"${COL(cS + 2)}${s0 + 3}:${COL(cS + 2)}${s0 + 1 + n}"
    ddr = f"${COL(cS + 3)}${s0 + 2}:${COL(cS + 3)}${s0 + 1 + n}"
    cA = cS + 5
    for j, e in enumerate(["Fecha común", "Cierre", "IPC", "Rend. acción", "Rend. IPC"]):
        ws.write(s0, cA + j, e, hw)
    for i, (d, row) in enumerate(al.iterrows()):
        R = s0 + 2 + i
        ws.write(R - 1, cA, str(d.date()), f.txt)
        ws.write_number(R - 1, cA + 1, float(row["Cierre"]), f.num)
        ws.write_number(R - 1, cA + 2, float(row["IPC"]), f.num)
        if i > 0:
            ws.write_formula(R - 1, cA + 3, f"={COL(cA + 1)}{R}/{COL(cA + 1)}{R - 1}-1", f.num6)
            ws.write_formula(R - 1, cA + 4, f"={COL(cA + 2)}{R}/{COL(cA + 2)}{R - 1}-1", f.num6)
    na = len(al)
    ra = f"${COL(cA + 3)}${s0 + 3}:${COL(cA + 3)}${s0 + 1 + na}"
    rm = f"${COL(cA + 4)}${s0 + 3}:${COL(cA + 4)}${s0 + 1 + na}"
    # ---------- A. mercado y riesgo (fórmulas) ----------
    ws.merge_range("B5:E5", "A. MERCADO Y RIESGO (fórmulas sobre los precios)", f.head)
    monto_pf = fi.get(f"$ {pf_ref}", 0.0) or 0.0
    filas = [("Precio actual", f"={COL(cS + 1)}{s0 + 1 + n}", f.num), ("Moneda", fi["moneda"], f.txt),
             ("Rendimiento del período", f"={COL(cS + 1)}{s0 + 1 + n}/{COL(cS + 1)}{s0 + 2}-1", f.pct),
             ("Volatilidad anual (log, √252)", f"=STDEV({rl})*SQRT(252)", f.pct),
             ("Beta vs IPC (rend. simples, fechas comunes)", f"=SLOPE({ra},{rm})" if na > 11 else "n/d", f.num4),
             ("Beta vs S&P 500 (plataforma)", fi.get("beta vs S&P 500"), f.num4),
             ("Máximo drawdown", f"=MIN({ddr})", f.pct),
             ("Horizonte de la nota (días)", f"={N}!$E$5", f.ent),
             (f"Monto en la nota ({pf_ref}, MXN)", float(monto_pf), f.mon)]
    for k, (lab, v, fm) in enumerate(filas):
        ws.write(5 + k, 1, lab, f.lab_r)
        if isinstance(v, str) and v.startswith("="):
            ws.write_formula(5 + k, 4, v, fm)
        elif _num(v):
            ws.write_number(5 + k, 4, float(v), fm)
        else:
            ws.write(5 + k, 4, v if isinstance(v, str) else "n/d", f.txt_c)
    # VaR/ES
    v0 = 16
    for j, e in enumerate(["Medida", "Confianza", "1 día", "Horizonte (√t)", "Horizonte $ (posición, MXN)"]):
        ws.write(v0, 1 + j, e, hw)
    medidas = []
    for nivel in (0.95, 0.99):
        a_ = 1 - nivel
        medidas += [("VaR histórico", nivel, f"=-PERCENTILE({rl},{a_})"),
                    ("ES histórico", nivel, f'=-AVERAGEIF({rl},"<="&PERCENTILE({rl},{a_}))'),
                    ("VaR paramétrico normal", nivel, f"=-(AVERAGE({rl})+NORMSINV({a_})*STDEV({rl}))"),
                    ("ES paramétrico normal", nivel, f"=-AVERAGE({rl})+STDEV({rl})*NORMDIST(NORMSINV({a_}),0,1,FALSE)/{a_}")]
    for k, (nom, nivel, fo) in enumerate(medidas):
        r, R = v0 + 1 + k, v0 + 2 + k
        ws.write(r, 1, nom, f.lab_r); ws.write(r, 2, f"{nivel:.0%}", f.txt_c)
        ws.write_formula(r, 3, fo, f.pct)
        ws.write_formula(r, 4, f"=D{R}*SQRT($E$13)", f.pct)
        ws.write_formula(r, 5, f"=E{R}*$E$14", f.mon)
    ws.write(v0 + 10, 1, "VaR/ES sobre rendimientos logarítmicos diarios; el horizonte se escala con √t (supone i.i.d.).", f.nota)
    # sensibilidad
    ws.write(v0 + 12, 1, "Choque del IPC", hw); ws.write(v0 + 12, 2, "Impacto estimado (β × choque)", hw)
    for k, ch in enumerate((-0.10, -0.05, 0.05, 0.10)):
        ws.write_number(v0 + 13 + k, 1, ch, f.pct_in)
        ws.write_formula(v0 + 13 + k, 2, f'=IF(ISNUMBER($E$10),$E$10*B{v0 + 14 + k},"")', f.pct)
    fila = v0 + 19
    # ---------- B. técnico, tendencias, patrones (resultados) ----------
    fila = _tabla(ws, f, fila, 1, x.get("tecnico", pd.DataFrame()), "B. INDICADORES TÉCNICOS Y SEÑALES (sección 7)", hw)
    fila = _tabla(ws, f, fila, 1, x.get("tendencias", pd.DataFrame()), "TENDENCIAS (regresión log-lineal y medias móviles)", hw)
    if isinstance(x.get("fibonacci"), pd.DataFrame) and not x["fibonacci"].empty:
        fila = _tabla(ws, f, fila, 1, x["fibonacci"], "RETROCESOS DE FIBONACCI (último par de pivotes)", hw)
    pat = x.get("patrones", pd.DataFrame())
    if isinstance(pat, pd.DataFrame) and not pat.empty:
        cols = [c_ for c_ in ["figura", "sesgo", "estado", "inicio", "fin", "cuello", "criterio"] if c_ in pat]
        fila = _tabla(ws, f, fila, 1, pat[cols], "C. FIGURAS CHARTISTAS DETECTADAS (sección 6)", hw)
    else:
        ws.write(fila, 1, "C. Figuras chartistas: no se detectaron con los parámetros por omisión.", f.nota); fila += 2
    sr = x.get("soportes", pd.DataFrame())
    if isinstance(sr, pd.DataFrame) and not sr.empty:
        fila = _tabla(ws, f, fila, 1, sr, "SOPORTES Y RESISTENCIAS", hw)
    # ---------- D. fundamentales y DCF ----------
    if isinstance(x.get("ratios"), pd.DataFrame):
        fila = _tabla(ws, f, fila, 1, x["ratios"][["ratio", "valor", "fórmula", "estado"]], "D. RAZONES FINANCIERAS (Yahoo Finance)", hw, f.num4)
    if isinstance(x.get("estados"), pd.DataFrame):
        est = x["estados"].copy()
        est.columns = [str(getattr(c_, "date", lambda: c_)()) for c_ in est.columns]
        fila = _tabla(ws, f, fila, 1, est.reset_index().rename(columns={"index": "rubro"}), "ESTADOS FINANCIEROS (resumen)", hw, f.mon)
    d = x.get("dcf", {})
    ws.merge_range(fila, 1, fila, 6, "VALUACIÓN DCF (fórmulas; supuestos editables en azul)", f.head)
    fila += 1
    if "aviso" in d or not d:
        ws.write(fila, 1, "DCF no calculado: " + d.get("aviso", "sin datos"), f.nota); fila += 2
        dcf_cell = None
    else:
        pr = d["parametros"]
        ent = [("FCFF base", pr["FCFF base"], f.num_in), ("Tasa libre de riesgo (larga)", pr["Tasa libre de riesgo"], f.pct_in),
               ("Beta", pr["Beta"], f.num_in), ("Prima de riesgo de mercado", pr["PRM"], f.pct_in), ("Costo de deuda", pr["Costo de deuda"], f.pct_in),
               ("Tasa de impuestos", pr["Tasa de impuestos"], f.pct_in), ("Peso de capital E/V", None, None),
               ("Deuda neta", pr["Deuda neta"], f.num_in), ("Acciones en circulación", pr["Acciones"], f.num_in),
               ("Crecimiento terminal g", pr["g terminal"], f.pct_in)]
        base = fila
        for k, (lab, v, fm) in enumerate(ent):
            r = base + k
            ws.write(r, 1, lab, f.lab_r)
            if v is not None:
                ws.write_number(r, 3, float(v), fm)
        Rk = lambda k: base + k + 1  # fila Excel del supuesto k
        ke_r, w_r = base + 11, base + 12
        wv = float(pr["WACC"])
        ke = float(pr["Ke (CAPM)"])
        # E/V implícito en el WACC calculado por la plataforma: WACC = e·Ke + (1−e)·Kd(1−t)
        kdn = float(pr["Costo de deuda"]) * (1 - float(pr["Tasa de impuestos"]))
        e_v = (wv - kdn) / (ke - kdn) if abs(ke - kdn) > 1e-12 else 1.0
        ws.write_number(base + 6, 3, float(min(max(e_v, 0.0), 1.0)), f.pct_in)
        ws.write(ke_r, 1, "Ke = rf + β·PRM (CAPM)", f.lab_r); ws.write_formula(ke_r, 3, f"=D{Rk(1)}+D{Rk(2)}*D{Rk(3)}", f.pct)
        ws.write(w_r, 1, "WACC = E/V·Ke + D/V·Kd·(1−t)", f.lab_r)
        ws.write_formula(w_r, 3, f"=D{Rk(6)}*D{ke_r + 1}+(1-D{Rk(6)})*D{Rk(4)}*(1-D{Rk(5)})", f.pct)
        t0 = w_r + 2
        for j, e in enumerate(["Año", "Crecimiento", "FCFF", "Factor de descuento", "Valor presente"]):
            ws.write(t0, 1 + j, e, hw)
        crec = [float(v) for v in str(pr["Crecimientos"]).replace("%", "").split(",")]
        for k, g in enumerate(crec):
            r, R = t0 + 1 + k, t0 + 2 + k
            ws.write_number(r, 1, k + 1, f.ent)
            ws.write_number(r, 2, g / 100, f.pct_in)
            ws.write_formula(r, 3, f"={'D' + str(Rk(0)) if k == 0 else 'D' + str(R - 1)}*(1+C{R})", f.mon)
            ws.write_formula(r, 4, f"=1/(1+$D${w_r + 1})^B{R}", f.num6)
            ws.write_formula(r, 5, f"=D{R}*E{R}", f.mon)
        u = t0 + len(crec)
        U = u + 1
        res = [("Valor terminal", f"=D{U}*(1+D{Rk(9)})/(D{w_r + 1}-D{Rk(9)})", f.mon),
               ("VP del valor terminal", f"=C{U + 1}*E{U}", f.mon), ("Valor de la empresa", f"=SUM(F{t0 + 2}:F{U})+C{U + 2}", f.mon),
               ("Valor del capital", f"=C{U + 3}-D{Rk(7)}", f.mon), ("Valor por acción", f"=C{U + 4}/D{Rk(8)}", f.res4),
               ("Potencial vs precio", f"=C{U + 5}/$E$6-1", f.pct_b)]
        for k, (lab, fo, fm) in enumerate(res):
            r = u + 1 + k
            ws.write(r, 1, lab, f.lab_r)
            ws.write_formula(r, 2, fo, fm)
        dcf_cell = f"{S}!$C${u + 6}"
        ws.write(u + 8, 1, "Supuestos por omisión de la sección 4 (crecimientos y g son hipótesis del analista). Un valor DCF no implica que "
                           "el precio lo alcance.", f.nota)
        fila = u + 10
    # ---------- E. derivados ----------
    dv = x["derivados"]
    ws.merge_range(fila, 1, fila, 9, "E. DERIVADOS Y COBERTURAS (Black-Scholes con fórmulas)", f.head)
    p0 = fila + 1
    par = [("S (precio)", "=$E$6", f.num), ("K (at-the-money)", f"=D{p0 + 1}", f.num_in), ("T (años)", f"={N}!$E$5/365", f.num4),
           ("r continua", x.get("r_cont", 0.0), f.pct_in), ("q dividendos", x.get("q", 0.0), f.pct_in), ("σ (volatilidad anual)", "=$E$9", f.pct)]
    for k, (lab, v, fm) in enumerate(par):
        ws.write(p0 + k, 1, lab, f.lab_r)
        if isinstance(v, str):
            ws.write_formula(p0 + k, 3, v, fm)
        else:
            ws.write_number(p0 + k, 3, float(v or 0.0), fm)
    Sx, Kx, Tx, rx, qx, sx = (f"$D${p0 + 1 + k}" for k in range(6))
    o0 = p0 + 7
    for j, e in enumerate(["Opción", "Prima BSM", "Delta", "Gamma", "Vega (1 pt)", "Theta (día)", "Rho (1 pt)"]):
        ws.write(o0, 1 + j, e, hw)
    d1 = f"((LN({Sx}/{Kx})+({rx}-{qx}+{sx}^2/2)*{Tx})/({sx}*SQRT({Tx})))"
    d2 = f"({d1}-{sx}*SQRT({Tx}))"
    nd1 = f"(EXP(-0.5*{d1}^2)/SQRT(2*PI()))"  # -x^2 en Excel es (−x)^2: se escribe -0.5*x^2
    for k, tipo in enumerate(("CALL", "PUT")):
        r = o0 + 1 + k
        ws.write(r, 1, f"{tipo} at-the-money", f.lab_r)
        ws.write_formula(r, 2, "=" + _bs(tipo, Sx, Kx, Tx, rx, qx, sx), f.num4)
        ws.write_formula(r, 3, f"=EXP(-{qx}*{Tx})*NORMSDIST({d1})" + ("" if tipo == "CALL" else f"-EXP(-{qx}*{Tx})"), f.num4)
        ws.write_formula(r, 4, f"=EXP(-{qx}*{Tx})*{nd1}/({Sx}*{sx}*SQRT({Tx}))", f.num6)
        ws.write_formula(r, 5, f"={Sx}*EXP(-{qx}*{Tx})*{nd1}*SQRT({Tx})/100", f.num4)
        if tipo == "CALL":
            th = f"=(-{Sx}*EXP(-{qx}*{Tx})*{nd1}*{sx}/(2*SQRT({Tx}))-{rx}*{Kx}*EXP(-{rx}*{Tx})*NORMSDIST({d2})+{qx}*{Sx}*EXP(-{qx}*{Tx})*NORMSDIST({d1}))/365"
            rh = f"={Kx}*{Tx}*EXP(-{rx}*{Tx})*NORMSDIST({d2})/100"
        else:
            th = f"=(-{Sx}*EXP(-{qx}*{Tx})*{nd1}*{sx}/(2*SQRT({Tx}))+{rx}*{Kx}*EXP(-{rx}*{Tx})*NORMSDIST(-{d2})-{qx}*{Sx}*EXP(-{qx}*{Tx})*NORMSDIST(-{d1}))/365"
            rh = f"=-{Kx}*{Tx}*EXP(-{rx}*{Tx})*NORMSDIST(-{d2})/100"
        ws.write_formula(r, 6, th, f.num4)
        ws.write_formula(r, 7, rh, f.num4)
    # estrategias (costos con fórmulas; pérdida/ganancia/BE de la plataforma)
    e0 = o0 + 4
    est = dv["estrategias"]
    for j, e in enumerate(["Estrategia", "Costo neto por acción (fórmula)", "Costo % del precio", "Pérdida máxima", "Ganancia máxima",
                           "Break-even", "Costo de cubrir la posición (MXN)"]):
        ws.write(e0, 1 + j, e, hw)
    a_ = f"$D${p0 + 1}*{float(x.get('ancho', 0.05))}"
    patas = {"Straddle": [("CALL", Sx, 1), ("PUT", Sx, 1)], "Strangle": [("CALL", f"({Sx}+{a_})", 1), ("PUT", f"({Sx}-{a_})", 1)],
             "Collar": [("PUT", f"{Sx}*0.95", 1), ("CALL", f"{Sx}*1.05", -1)], "Cap (call vendida)": [("CALL", f"{Sx}*1.05", -1)],
             "Floor (put comprada)": [("PUT", f"{Sx}*0.95", 1)], "Butterfly": [("CALL", f"({Sx}-{a_})", 1), ("CALL", Sx, -2), ("CALL", f"({Sx}+{a_})", 1)],
             "Call larga": [("CALL", Sx, 1)]}
    for k, (_, row) in enumerate(est.iterrows()):
        r, R = e0 + 1 + k, e0 + 2 + k
        ws.write(r, 1, row["estrategia"], f.lab_r)
        legs = patas.get(row["estrategia"], [])
        if legs:
            ws.write_formula(r, 2, "=" + "+".join(f"({pos})*{_bs(t, Sx, K, Tx, rx, qx, sx)}" for t, K, pos in legs), f.num4)
            ws.write_formula(r, 3, f"=C{R}/{Sx}", f.pct)
        for j, col in enumerate(["pérdida máxima", "ganancia máxima"]):
            v = row[col]
            ws.write(r, 4 + j, "Ilimitada" if not np.isfinite(v) else float(v), f.txt_c if not np.isfinite(v) else f.num4)
        ws.write(r, 6, row["break-even"], f.txt)
        if row["estrategia"] in ("Collar", "Floor (put comprada)"):
            ws.write_formula(r, 7, f"=D{R}*$E$14", f.mon)
    # cobertura con futuros
    c0 = e0 + len(est) + 3
    cob = dv["cobertura"]
    ws.merge_range(c0, 1, c0, 4, "FUTUROS Y COBERTURA CON EL ÍNDICE", f.head)
    ws.write(c0 + 1, 1, "Futuro teórico sobre la acción F = S·e^((r−q)T)", f.lab_r)
    ws.write_formula(c0 + 1, 3, f"={Sx}*EXP(({rx}-{qx})*{Tx})", f.num)
    if "nivel del índice" in cob:
        ws.write(c0 + 2, 1, "Índice de cobertura", f.lab_r); ws.write(c0 + 2, 3, cob["índice para cubrir"], f.txt)
        ws.write(c0 + 3, 1, "Nivel del índice", f.lab_r); ws.write_number(c0 + 3, 3, float(cob["nivel del índice"]), f.num_in)
        ws.write(c0 + 4, 1, "Futuro teórico del índice", f.lab_r); ws.write_formula(c0 + 4, 3, f"=D{c0 + 4}*EXP({rx}*{Tx})", f.num)
        ws.write(c0 + 5, 1, "Multiplicador", f.lab_r); ws.write_number(c0 + 5, 3, float(cob["multiplicador"]), f.num_in)
        ws.write(c0 + 6, 1, "Beta de cobertura", f.lab_r)
        bc = x["ficha"].get("beta vs S&P 500") if fi["moneda"] == "USD" else None
        if bc is not None and _num(bc):
            ws.write_number(c0 + 6, 3, float(bc), f.num_in)
        else:
            ws.write_formula(c0 + 6, 3, '=IF(ISNUMBER($E$10),$E$10,1)', f.num4)
        ws.write(c0 + 7, 1, "Valor de la posición (moneda de la acción)", f.lab_r)
        ws.write_formula(c0 + 7, 3, f"=$E$14/{float(x.get('usdmxn', 1.0)) if fi['moneda'] == 'USD' else 1}", f.mon)
        ws.write(c0 + 8, 1, "Contratos para cubrir N = β·V / (F·M)", f.lab_r)
        ws.write_formula(c0 + 8, 3, f"=D{c0 + 7}*D{c0 + 8}/(D{c0 + 5}*D{c0 + 6})", f.num4)
        ws.write(c0 + 9, 1, "Contratos enteros (venta para cubrir)", f.lab_r); ws.write_formula(c0 + 9, 3, f"=ROUND(D{c0 + 9},0)", f.ent)
    ws.write(c0 + 11, 1, "Primas teóricas (opciones europeas). Las opciones sobre acciones mexicanas pueden no tener mercado listado en MexDer.", f.nota)
    # gráfica de precio
    ch = _chart(wb, "line", f"{fi['empresa']}: cierre ({fi['moneda']})", 560, 280)
    ch.add_series({"name": "Cierre", "categories": f"={S}!${COL(cS)}${s0 + 2}:${COL(cS)}${s0 + 1 + n}",
                   "values": f"={S}!${COL(cS + 1)}${s0 + 2}:${COL(cS + 1)}${s0 + 1 + n}", "line": {"color": "#0B1F3A", "width": 1.5}})
    ch.set_legend({"none": True}); ch.set_x_axis({"interval_unit": max(n // 6, 1), "num_font": {"size": 8}})
    ws.insert_chart("H5", ch)
    ws.set_column("A:A", 2); ws.set_column("B:B", 40); ws.set_column("C:C", 22); ws.set_column("D:D", 18); ws.set_column("E:H", 16)
    ws.set_column(cS, cS + 10, 12)
    return {"hoja": nombre, "vol": f"{S}!$E$9", "beta": f"{S}!$E$10", "dd": f"{S}!$E$12", "rend": f"{S}!$E$8", "var95": f"{S}!$D$18",
            "dcf": dcf_cell}


def hoja_comparativo(wb, f, lista: list[dict], refs: list[dict]):
    ws = wb.add_worksheet(H_COMP)
    hw = _hw(wb)
    ws.merge_range("B2:N2", "ANÁLISIS DE LAS ACCIONES DE LA CANASTA — COMPARATIVO", f.bloque)
    ws.write("B3", "Una hoja 'AN <ticker>' por acción con el detalle. Las columnas con fórmula leen esas hojas; tendencia, RSI y figuras son "
                   "resultados de la plataforma. Informativo: no cambia los pesos de la nota.", f.nota)
    hdr = ["Empresa", "Ticker", "Mercado", "Moneda", "Rend. período", "Volatilidad anual", "Beta vs IPC", "Beta vs S&P 500", "Máx. drawdown",
           "VaR 95% 1 día", "Tendencia primaria", "RSI 14", "Figuras", "Valor DCF / acción", "Precio", "Potencial DCF", "Hoja"]
    ws.set_row(4, 30)
    for j, e in enumerate(hdr):
        ws.write(4, 1 + j, e, hw)
    for i, (x, rf_) in enumerate(zip(lista, refs)):
        r, R = 5 + i, 6 + i
        s = x["resumen"]
        ws.write(r, 1, s["empresa"], f.lab_r); ws.write(r, 2, s["ticker"], f.txt); ws.write(r, 3, s["mercado"], f.txt); ws.write(r, 4, s["moneda"], f.txt_c)
        ws.write_formula(r, 5, f"={rf_['rend']}", f.pct); ws.write_formula(r, 6, f"={rf_['vol']}", f.pct)
        ws.write_formula(r, 7, f"={rf_['beta']}", f.num)
        if _num(s["beta vs S&P 500"]):
            ws.write_number(r, 8, float(s["beta vs S&P 500"]), f.num)
        ws.write_formula(r, 9, f"={rf_['dd']}", f.pct)
        ws.write_formula(r, 10, f"={rf_['var95']}", f.pct)
        ws.write(r, 11, s["tendencia primaria"], f.txt); ws.write(r, 12, s["RSI 14"], f.txt); ws.write_number(r, 13, s["figuras detectadas"], f.ent)
        if rf_["dcf"]:
            ws.write_formula(r, 14, f"={rf_['dcf']}", f.num)
            ws.write_formula(r, 16, f'=IF(P{R}>0,O{R}/P{R}-1,"")', f.pct)
        else:
            ws.write(r, 14, "n/d", f.txt_c)
        ws.write_formula(r, 15, f"='{rf_['hoja']}'!$E$6", f.num)
        ws.write_url(r, 17, f"internal:'{rf_['hoja']}'!A1", string=rf_["hoja"])
    a, b = 6, 5 + len(lista)
    sc = wb.add_chart({"type": "scatter"})
    sc.add_series({"name": "Acciones", "categories": f"={q(H_COMP)}!$G${a}:$G${b}", "values": f"={q(H_COMP)}!$F${a}:$F${b}",
                   "marker": {"type": "circle", "size": 8, "fill": {"color": "#14B8C4"}, "border": {"color": "#0B1F3A"}},
                   "data_labels": {"value": False, "custom": [{"value": f"={q(H_COMP)}!$C${a + i}"} for i in range(len(lista))]}})
    sc.set_title({"name": "Riesgo y rendimiento de la canasta", "name_font": {"size": 11}})
    sc.set_x_axis({"name": "Volatilidad anual", "num_format": "0%"}); sc.set_y_axis({"name": "Rendimiento del período", "num_format": "0%"})
    sc.set_legend({"none": True}); sc.set_size({"width": 560, "height": 320})
    ws.insert_chart(b + 2, 1, sc)
    ws.set_column("A:A", 2); ws.set_column("B:B", 16); ws.set_column("C:E", 12); ws.set_column("F:Q", 13); ws.set_column("L:M", 20)
    ws.set_column("R:R", 16)


def agregar(wb, f, analisis: list[dict], pf_ref: str, usdmxn: float) -> list[str]:
    """Agrega el comparativo y una hoja por acción; devuelve los nombres en orden."""
    ok = [x for x in analisis if "error" not in x]
    if not ok:
        return []
    usados = {w.get_name().lower() for w in wb.worksheets_objs} | {H_COMP.lower()}
    nombres = [nombre_hoja(x["ficha"]["ticker"], usados) for x in ok]
    refs = [hoja_accion(wb, f, {**x, "usdmxn": usdmxn}, nm, pf_ref) for x, nm in zip(ok, nombres)]
    hoja_comparativo(wb, f, ok, refs)
    return [H_COMP] + nombres
