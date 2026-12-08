"""Análisis completo de cada acción de la canasta de la nota estructurada.

Aplica a cada emisora los mismos motores de la plataforma (secciones 4 a 13): mercado, técnico, tendencias, patrones,
riesgo, estados financieros, razones, DCF, futuros (teórico y cobertura), opciones (BSM, CRR, griegas) y estrategias.
Es informativo: no cambia los pesos de la nota. Cada bloque falla de forma aislada y deja la razón en "avisos".
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from . import fundamentals as fd
from . import nota as nt
from . import options as op
from . import patterns as pt
from . import risk
from . import technical as ta

CRECIMIENTOS_DCF = [0.06, 0.06, 0.05, 0.05, 0.04]   # mismos supuestos por omisión que la sección 4 (editables)
G_TERMINAL = 0.035
MERCADOS_US = ("NYSE", "NASDAQ")


def es_us(mercado: str, simbolo: str) -> bool:
    return (mercado or "").upper() in MERCADOS_US or not str(simbolo).upper().endswith(".MX")


def _ultimo(s):
    s = s.dropna()
    return float(s.iloc[-1]) if len(s) else np.nan


def senales_tecnicas(df: pd.DataFrame) -> pd.DataFrame:
    c = df["Close"]
    filas = []
    for n in (9, 14, 25):
        v = _ultimo(ta.rsi_wilder(c, n))
        filas.append({"indicador": f"RSI {n} (Wilder)", "valor": v,
                      "lectura": "Sobrecompra (>70)" if v > 70 else ("Sobreventa (<30)" if v < 30 else "Neutral (30–70)")})
    v = _ultimo(ta.roc(c, 12))
    filas.append({"indicador": "ROC 12", "valor": v, "lectura": "Impulso positivo" if v > 0 else "Impulso negativo"})
    v = _ultimo(ta.williams_r(df["High"], df["Low"], c, 14))
    filas.append({"indicador": "Williams %R 14", "valor": v,
                  "lectura": "Sobrecompra (>−20)" if v > -20 else ("Sobreventa (<−80)" if v < -80 else "Neutral")})
    est = ta.estocastico(df["High"], df["Low"], c, 14, 3, 3, "lento")
    vk, vd = _ultimo(est["%K"]), _ultimo(est["%D"])
    filas.append({"indicador": "Estocástico lento %K/%D", "valor": vk,
                  "lectura": ("%K sobre %D" if vk > vd else "%K bajo %D") + (" · sobrecompra" if vk > 80 else (" · sobreventa" if vk < 20 else ""))})
    for n in (20, 50, 200):
        m = ta.sma(c, n)
        if m.notna().any():
            filas.append({"indicador": f"SMA {n}", "valor": _ultimo(m),
                          "lectura": "Precio por encima" if c.iloc[-1] > m.dropna().iloc[-1] else "Precio por debajo"})
    m20, m50 = ta.sma(c, 20), ta.sma(c, 50)
    if m50.notna().sum() > 1:
        filas.append({"indicador": "Cruce SMA20/SMA50", "valor": _ultimo(m20) - _ultimo(m50),
                      "lectura": "SMA20 > SMA50 (sesgo alcista)" if _ultimo(m20) > _ultimo(m50) else "SMA20 < SMA50 (sesgo bajista)"})
    return pd.DataFrame(filas)


def figuras(df: pd.DataFrame, ventana=5) -> tuple[pd.DataFrame, pd.DataFrame]:
    fig = pt.dobles(df, ventana, 0.03, 0.03) + pt.hch(df, ventana, 0.04, 0.02) + pt.banderas(df, 10, 0.08)
    filas = [{k: v for k, v in f.items() if k != "puntos"} for f in fig]
    geo = pt.geometricas(df, ventana, 3)
    if geo:
        filas.append({k: v for k, v in geo.items() if not k.startswith("linea")})
    return pd.DataFrame(filas), pt.soportes_resistencias(df, ventana, 0.015)


def tabla_riesgo(c: pd.Series, dias: int, monto: float) -> pd.DataFrame:
    r = ta.rend_log(c).dropna()
    filas = []
    for nivel in (0.95, 0.99):
        for nombre, f in [("VaR histórico", risk.var_historico), ("ES histórico", risk.es_historico),
                          ("VaR paramétrico normal", risk.var_parametrico), ("ES paramétrico normal", risk.es_parametrico)]:
            v1 = f(r, nivel)
            vh = risk.escalar_horizonte(v1, dias)
            filas.append({"medida": nombre, "confianza": f"{nivel:.0%}", "1 día %": v1 * 100, f"{dias} días %": vh * 100,
                          f"{dias} días $ (posición)": vh * monto})
    return pd.DataFrame(filas)


def dcf_por_omision(inf: dict, precio: float, beta: float, rf: float, prm: float) -> dict:
    """DCF con los supuestos por omisión de la sección 4 (FCFF base = último FCFF histórico del proveedor)."""
    inc, bal, cash = inf.get("income_a"), inf.get("balance_a"), inf.get("cash_a")
    i = inf.get("info") or {}
    _, extra = fd.ratios(inc, bal, cash, i, precio)
    fcff_h = fd.fcff_historico(inc, cash) if cash is not None else pd.Series(dtype=float)
    if not fcff_h.dropna().size:
        return {"aviso": "El proveedor no entrega flujos suficientes para calcular el FCFF histórico."}
    fcff0 = float(fcff_h.dropna().iloc[-1])
    if fcff0 <= 0:
        return {"aviso": f"El último FCFF histórico es negativo ({fcff0:,.0f}); un DCF con crecimiento constante no es representativo."}
    gi, dt_ = extra.get("gasto_intereses"), extra.get("deuda_total")
    kd = abs(gi) / dt_ if (gi and dt_ and not np.isnan(gi) and dt_ > 0) else 0.10
    kd = min(kd, 0.30)
    t = extra.get("tasa_efectiva")
    t = t if t and not np.isnan(t) and 0 <= t < 0.6 else 0.30
    acciones = extra.get("acciones")
    if not acciones or np.isnan(acciones):
        return {"aviso": "El proveedor no entrega el número de acciones en circulación."}
    E = extra.get("capitalizacion") if extra.get("capitalizacion") and not np.isnan(extra["capitalizacion"]) else precio * acciones
    D = extra.get("deuda_total") if extra.get("deuda_total") and not np.isnan(extra["deuda_total"]) else 0.0
    DN = extra.get("deuda_neta") if extra.get("deuda_neta") and not np.isnan(extra["deuda_neta"]) else D
    ke = fd.capm(rf, beta, prm, 0.0)
    w = fd.wacc(E, D, ke, kd, t)
    if w <= G_TERMINAL:
        return {"aviso": f"WACC ({w:.2%}) no supera el crecimiento terminal ({G_TERMINAL:.2%})."}
    r = fd.dcf(fcff0, CRECIMIENTOS_DCF, G_TERMINAL, w, DN, acciones, False)
    ws = [w + d for d in (-0.02, -0.01, 0, 0.01, 0.02)]
    gs = [G_TERMINAL + d for d in (-0.01, -0.005, 0, 0.005, 0.01)]
    return {"parametros": {"FCFF base": fcff0, "Tasa libre de riesgo": rf, "Beta": beta, "PRM": prm, "Ke (CAPM)": ke,
                           "Costo de deuda": kd, "Tasa de impuestos": t, "WACC": w, "Crecimientos": ", ".join(f"{g:.0%}" for g in CRECIMIENTOS_DCF),
                           "g terminal": G_TERMINAL, "Deuda neta": DN, "Acciones": acciones},
            "valor_por_accion": r["valor_por_accion"], "precio": precio, "potencial": r["valor_por_accion"] / precio - 1,
            "valor_empresa": r["valor_empresa"], "peso_vt": r["peso_vt_%"], "tabla": r["tabla"],
            "sensibilidad": fd.sensibilidad_dcf(fcff0, CRECIMIENTOS_DCF, DN, acciones, ws, gs)}


def derivados(S0: float, sigma: float, r_cont: float, q: float, dias: int, beta: float, monto_local: float,
              indice: float | None, nombre_indice: str, mult_indice: float, ancho: float = 0.05) -> dict:
    T = dias / 365
    F = S0 * math.exp((r_cont - q) * T)
    opciones = []
    for tipo in ("call", "put"):
        g = op.griegas(S0, S0, T, r_cont, q, sigma, tipo)
        opciones.append({"opción": f"{tipo.upper()} at-the-money", "strike": S0, "prima BSM": op.bsm(S0, S0, T, r_cont, q, sigma, tipo),
                         "prima CRR (200 pasos)": op.crr(S0, S0, T, r_cont, q, sigma, 200, tipo),
                         **{k: v for k, v in g.items() if k in ("delta", "gamma", "vega", "theta", "rho")}})
    estr = []
    for clave, nombre in [("STRADDLE", "Straddle"), ("STG", "Strangle"), ("COLLAR", "Collar"), ("CAP", "Cap (call vendida)"),
                          ("FLOOR", "Floor (put comprada)"), ("BTF", "Butterfly"), ("CALL", "Call larga")]:
        legs = nt.legs_estrategia(clave, S0, T, r_cont, q, sigma, ancho)
        s = nt.resumen_estrategia(legs, S0)
        estr.append({"estrategia": nombre, "costo neto por acción": s["costo_neto"], "costo % del precio": s["costo_neto"] / S0,
                     "pérdida máxima": s["perdida_max"], "ganancia máxima": s["ganancia_max"],
                     "break-even": ", ".join(f"{b:,.2f}" for b in s["break_even"]) or "—",
                     "costo para cubrir la posición": s["costo_neto"] / S0 * monto_local if clave in ("FLOOR", "COLLAR") else np.nan})
    cob = {"futuro teórico sobre la acción": F, "base (F − S)": F - S0}
    if indice and not np.isnan(indice):
        F_i = indice * math.exp(r_cont * T)
        n = beta * monto_local / (F_i * mult_indice) if F_i > 0 else np.nan
        cob.update({"índice para cubrir": nombre_indice, "nivel del índice": indice, "futuro teórico del índice": F_i,
                    "multiplicador": mult_indice, "contratos para cubrir (β·V / F·M)": n,
                    "contratos enteros": int(round(n)) if not np.isnan(n) else np.nan})
    return {"opciones": pd.DataFrame(opciones), "estrategias": pd.DataFrame(estr), "cobertura": cob}


def analizar_accion(a: dict, df: pd.DataFrame, mk: pd.DataFrame, inf: dict | None, *, dias: int, rf_corto_cont: float,
                    rf_largo: float, prm: float, montos: dict, usdmxn: float = np.nan, sp: pd.DataFrame | None = None,
                    q: float = 0.0, ancho: float = 0.05) -> dict:
    """Todos los análisis de la plataforma sobre una acción de la canasta.

    a: acción de la nota (nombre, simbolo, mercado, sector, beta, pesos). montos: $ MXN asignados por perfil.
    Para EE.UU.: precios y estados en USD; la cobertura se calcula con el E-mini S&P 500 y la tasa larga es la del Tesoro.
    """
    out = {"accion": a, "avisos": [], "r_cont": rf_corto_cont, "q": q, "ancho": ancho}
    c = df["Close"].dropna()
    us = es_us(a.get("mercado", ""), a.get("simbolo", ""))
    moneda = "USD" if us else "MXN"
    fx = usdmxn if us else 1.0
    monto_ref = max(montos.values()) if montos else 0.0
    monto_local = monto_ref / fx if fx and not np.isnan(fx) else np.nan
    S0 = float(c.iloc[-1])
    sigma = float(ta.volatilidad(c, 252))
    b_ipc = risk.beta(c, mk["Close"]) if mk is not None and not mk.empty else {"beta": np.nan, "r2": np.nan}
    b_sp = risk.beta(c, sp["Close"]) if (us and sp is not None and not sp.empty) else {"beta": np.nan, "r2": np.nan}
    md = risk.max_drawdown(c)
    try:
        liq = risk.liquidez(df)
    except Exception:
        liq = {}
    out["ficha"] = {"empresa": a["nombre"], "ticker": a.get("simbolo"), "mercado": a.get("mercado"), "sector": a.get("sector"),
                    "moneda": moneda, "precio": S0, "fecha": str(c.index.max().date()), "observaciones": len(c),
                    "rend. período": float(c.iloc[-1] / c.iloc[0] - 1), "volatilidad anual": sigma,
                    "beta vs IPC": b_ipc.get("beta"), "R² vs IPC": b_ipc.get("r2"), "beta vs S&P 500": b_sp.get("beta"),
                    "máx. drawdown": md["max_drawdown"], "beta usada en la nota": a.get("beta"),
                    "volumen promedio": liq.get("volumen_promedio"), "Amihud ×1e6": liq.get("amihud_x1e6"),
                    **{f"$ {pf}": v for pf, v in montos.items()}}
    # técnico y tendencias
    try:
        out["tecnico"] = senales_tecnicas(df)
        out["tendencias"] = ta.clasificar_tendencias(c)
        reg = ta.regresion_tendencia(c)
        out["regresion"] = {k: v for k, v in reg.items() if k != "ajuste"}
        out["cambio_estructural"] = ta.cambio_estructural(c)
        fa = ta.fibonacci_auto(df, 5)
        out["fibonacci"] = ta.fibonacci(fa["alto"], fa["bajo"], fa["tendencia"], False) if fa else pd.DataFrame()
    except Exception as e:
        out["avisos"].append(f"Técnico: {e}")
    try:
        out["patrones"], out["soportes"] = figuras(df)
    except Exception as e:
        out["patrones"], out["soportes"] = pd.DataFrame(), pd.DataFrame()
        out["avisos"].append(f"Patrones: {e}")
    # riesgo
    out["riesgo"] = tabla_riesgo(c, dias, monto_local if not np.isnan(monto_local) else 0.0)
    out["sensibilidad"] = risk.sensibilidad_mercado(b_ipc.get("beta") if not np.isnan(b_ipc.get("beta", np.nan)) else a.get("beta", 1.0))
    # fundamentales
    inf = inf or {}
    if inf.get("income_a") is not None or inf.get("balance_a") is not None:
        try:
            out["estados"] = fd.resumen(inf.get("income_a"), inf.get("balance_a"), inf.get("cash_a"))
            out["ratios"], _ = fd.ratios(inf.get("income_a"), inf.get("balance_a"), inf.get("cash_a"), inf.get("info"), S0)
        except Exception as e:
            out["avisos"].append(f"Estados financieros: {e}")
        beta_dcf = b_sp.get("beta") if us and not np.isnan(b_sp.get("beta", np.nan)) else b_ipc.get("beta")
        if beta_dcf is None or np.isnan(beta_dcf):
            beta_dcf = a.get("beta", 1.0)
        try:
            if rf_largo is None or np.isnan(rf_largo):
                raise ValueError("no se obtuvo la tasa libre de riesgo de largo plazo")
            out["dcf"] = dcf_por_omision(inf, S0, beta_dcf, rf_largo, prm)
        except Exception as e:
            out["dcf"] = {"aviso": f"No se pudo calcular: {e}"}
    else:
        out["dcf"] = {"aviso": "El proveedor no entregó estados financieros para esta emisora."}
        out["avisos"].append("Sin estados financieros del proveedor.")
    # derivados y coberturas
    if us:
        indice = float(sp["Close"].dropna().iloc[-1]) if sp is not None and not sp.empty else np.nan
        nombre_i, mult_i, beta_h = "S&P 500 (E-mini ES, CME)", 50.0, b_sp.get("beta")
    else:
        indice = float(mk["Close"].dropna().iloc[-1]) if mk is not None and not mk.empty else np.nan
        nombre_i, mult_i, beta_h = "S&P/BMV IPC (futuro MexDer)", 10.0, b_ipc.get("beta")
    if beta_h is None or np.isnan(beta_h):
        beta_h = a.get("beta", 1.0)
    out["derivados"] = derivados(S0, sigma, rf_corto_cont, q, dias, beta_h, monto_local if not np.isnan(monto_local) else 0.0,
                                 indice, nombre_i, mult_i, ancho)
    out["serie"] = pd.DataFrame({"Cierre": c, "IPC": mk["Close"].reindex(c.index) if mk is not None and not mk.empty else np.nan})
    out["resumen"] = resumen_linea(out)
    return out


def resumen_linea(x: dict) -> dict:
    f = x["ficha"]
    tec = x.get("tecnico", pd.DataFrame())
    rsi14 = tec.loc[tec["indicador"] == "RSI 14 (Wilder)", "lectura"].iloc[0] if not tec.empty else ""
    tend = x.get("tendencias", pd.DataFrame())
    prim = tend.loc[tend["horizonte"] == "Primaria", "dirección"].iloc[0] if not tend.empty and (tend["horizonte"] == "Primaria").any() else ""
    v95 = x["riesgo"].query("medida == 'VaR histórico' and confianza == '95%'")
    d = x.get("dcf", {})
    pat = x.get("patrones", pd.DataFrame())
    return {"empresa": f["empresa"], "ticker": f["ticker"], "mercado": f["mercado"], "moneda": f["moneda"], "precio": f["precio"],
            "fecha": f["fecha"], "rend. período": f["rend. período"], "volatilidad anual": f["volatilidad anual"],
            "beta vs IPC": f["beta vs IPC"], "beta vs S&P 500": f["beta vs S&P 500"], "máx. drawdown": f["máx. drawdown"],
            "VaR 95% horizonte": float(v95.iloc[0, 3]) / 100 if not v95.empty else np.nan,
            "tendencia primaria": prim, "RSI 14": rsi14,
            "figuras detectadas": int(len(pat)) if isinstance(pat, pd.DataFrame) else 0,
            "valor DCF por acción": d.get("valor_por_accion", np.nan), "potencial DCF": d.get("potencial", np.nan)}


def riesgo_tasas(p: dict, r: dict) -> pd.DataFrame:
    """Riesgo de tasas de la renta fija de la nota por perfil: duración, DV01 y choques paralelos (derivados de tasas)."""
    filas = []
    div = r["resumen"].set_index("perfil")
    for pf in p["perfiles"]:
        sel = p["renta_fija"].get(pf) or {}
        krf = float(div.loc[pf, "KRF $"])
        dur = float(sel.get("duración", 0.0))
        fila = {"perfil": pf, "instrumento": sel.get("instrumento", ""), "monto": krf, "duración (años)": dur, "DV01 $": krf * dur * 1e-4}
        for bp in (-200, -100, -50, 50, 100, 200):
            fila[f"{bp:+d} pb $"] = -krf * dur * bp * 1e-4
        filas.append(fila)
    return pd.DataFrame(filas)


def cap_floor_renta_fija(p: dict, r: dict, tasa_ref: float, sigma: float = 0.20, distancia: float = 0.005) -> pd.DataFrame:
    """Floor (protege ingreso de tasa variable) y cap teóricos con Black-76 sobre el monto de renta fija y el horizonte de la nota.
    Valuación teórica OTC; sigma es un supuesto del analista (editable)."""
    from .rates import black76
    T = p["dias"] / 360
    df_ = math.exp(-tasa_ref * p["dias"] / 360)
    filas = []
    div = r["resumen"].set_index("perfil")
    for pf in p["perfiles"]:
        krf = float(div.loc[pf, "KRF $"])
        for tipo, K in (("floor", tasa_ref - distancia), ("cap", tasa_ref + distancia)):
            u = black76(tasa_ref, K, T, sigma, tipo)
            filas.append({"perfil": pf, "instrumento": tipo, "tasa de referencia": tasa_ref, "strike": K, "volatilidad (supuesto)": sigma,
                          "prima $": krf * T * u * df_, "prima % del monto": T * u * df_})
    return pd.DataFrame(filas)
