import marimo

__generated_with = "0.25.1"
app = marimo.App(width="medium")


@app.cell
def _():
    import marimo as mo
    import matplotlib.pyplot as plt
    import numpy as np
    import pandas as pd
    import pypsa

    return mo, np, pd, plt, pypsa


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    # Basics of how prices are crated in PyPSA-AT
    """)
    return


@app.cell(hide_code=True)
def _(mo, pypsa):
    NETWORK_YEAR = 2040
    _path = mo.notebook_dir().parent / f"resources/20261020_carbon_accounting_run/networks/solved_{NETWORK_YEAR}.nc"
    mo.stop(not _path.exists(), mo.md(f"_Network `{_path}` not found._"))
    network = pypsa.Network(_path)  # loaded once, read-only in all cells below
    return NETWORK_YEAR, network


@app.cell
def _(NETWORK_YEAR, network, np, pd):
    GRID_YEAR, GRID_LOCATION = NETWORK_YEAR, "AT11"
    _n = network
    _lv = f"{GRID_LOCATION} low voltage"
    _l = _n.links.index[(_n.links.carrier == "electricity distribution grid") & (_n.links.bus1 == _lv)]
    _w = _n.snapshot_weightings.objective
    _eta = _n.get_switchable_as_dense("Link", "efficiency")[_l] # combines fixed and variable efficiencies in one table
    _mu = lambda k: _n.links_t[k].reindex(columns=_l, fill_value=0.0).div(_w, axis=0)
    _lam0 = _n.buses_t.marginal_price[_n.links.loc[_l, "bus0"]].set_axis(_l, axis=1)
    _mu_nz = _n.global_constraints.mu.get(f"net-zero-electricity-production-{GRID_LOCATION[:2]}", 0.0)
    # links condition is written per MWh of input, but we need the price per MWh of output.

    # writing the split between elements of the price to dict. 
    _elements = {
        "energy λ0": _lam0, # price of energy at bus0 (input)
        "grid losses λ0·(1/η−1)": _lam0 * (1 / _eta - 1), # links/lines losses of this link
        "opex c/η": (1 / _eta).mul(_n.links.loc[_l, "marginal_cost"], axis=1), # opex of the respective element – eg. ~0 for elec grid
        "grid annuity −μ_upper/(w·η)": -_mu("mu_upper") / _eta, # capacity rent of this link -> capex if summed over year for extendable elem
        "lower bound −μ_lower/(w·η)": -_mu("mu_lower") / _eta, # reverse flow capacities or must run (eg. Sabatier -> =^ Subsidies)
        "AT EAG μ_NZ·(1−η)/η": _mu_nz * (1 - _eta) / _eta, # net-zero-electricity prod constraint
    }
    _d = -_n.links_t.p1[_l]  # delivered flow (bus1) per vintage, weight of the vintage average
    # elements (eg. capex) split over the snapshots (for capex: that run at max cap)
    # - rows: snapshots
    # - columns: elements of price
    grid_split = pd.DataFrame({k: (v * _d).sum(axis=1) / _d.sum(axis=1) for k, v in _elements.items()})
    grid_split["λ1 (model)"] = _n.buses_t.marginal_price[_lv]
    grid_split["residual"] = grid_split["λ1 (model)"] - grid_split.iloc[:, :-1].sum(axis=1)

    _vint = _l.str.rsplit("-", n=1).str[-1]
    _avail = _n.get_switchable_as_dense("Link", "p_max_pu")[_l] * _n.links.loc[_l, "p_nom_opt"]
    grid_flows = pd.concat(
        {"available capacity": _avail.set_axis(_vint, axis=1), "p0": _n.links_t.p0[_l].set_axis(_vint, axis=1)},
        axis=1,
    )
    grid_check = pd.DataFrame(
        {
            "extendable": _n.links.loc[_l, "p_nom_extendable"].to_numpy(),
            "p_nom_opt [MW]": _n.links.loc[_l, "p_nom_opt"].to_numpy(),
            "snapshots at capacity": (_n.links_t.p0[_l] >= _avail * (1 - 1e-4)).sum().to_numpy(),
            "capital_cost [EUR/MW/a]": _n.links.loc[_l, "capital_cost"].to_numpy(),
            "−Σ_t μ_upper [EUR/MW/a]": -_n.links_t.mu_upper[_l].sum().to_numpy(),
        },
        index=pd.Index(_vint, name="vintage"),
    )
    _loads = _n.loads.index[(_n.loads.carrier == "industry electricity") & (_n.loads.bus == _lv)]
    _p = _n.loads_t.p[_loads].sum(axis=1) * _w
    grid_yearly = grid_split.drop(columns="residual").mul(_p, axis=0).sum() / _p.sum() if _p.sum() > 0 else pd.Series(np.nan, index=grid_split.columns)
    grid_mu_nz = _mu_nz
    return (
        GRID_LOCATION,
        GRID_YEAR,
        grid_check,
        grid_flows,
        grid_mu_nz,
        grid_split,
        grid_yearly,
    )


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## Price basics
    - The marginal price $\lambda_b$ of a bus is the dual of its energy balance: _the cost of supplying one more MWh to that bus in that snapshot through the cheapest option available_. costs enter through the respective components (Generator / Link `marginal_cost`, `capital_cost`).
    - For a **Link that supplies bus1**, its stationarity condition gives the price at bus1. Inputs:
      - its marginal cost $c$ (EUR per MWh of input $p_0$)
      - the price of its input bus ($\lambda_0$)
      - the prices of the buses at its further ports ($\lambda_k$, $k \geq 2$, e.g. the `co2 atmosphere` bus):

    $$
    \begin{aligned}
    0 &= c + \lambda_0 - \eta_1 \lambda_1 - \sum_{k \geq 2} \eta_k \lambda_k \\
    \lambda_1 &= \Big(c + \lambda_0 + \sum_{k \geq 2} (-\eta_k \lambda_k)\Big) / \eta_1
    \end{aligned}
    $$

    - This holds while the Link runs strictly between its limits and eg. does not have to be extended. At a limit, the bound duals ($+\mu_\text{upper} - \mu_\text{lower}$) also enter the condition and capital costs reach the price.
    - $c$ contains only variable costs per MWh input. Fuel costs sit on the Generators and enter through $\lambda_0$.

    #### Example
    > gas supply for industry (2040, AL, yearly time-weighted means)

    | Link | bus0 | bus1 | bus2 | η1 | η2 [t/MWh] | c [EUR/MWh] | p_nom_opt |
    |---|---|---|---|---|---|---|---|
    | gas for industry | AL gas | AL gas for industry | co2 atmosphere | 1.0 | 0.198 | 0.0105 | 105 MW |

      $c$ is only noise here. The marginal costs of gas are part of the bus0 of this link. The Link itself has no `marginal_cost` in `prepare_sector_network.py`, as it just connects the `gas` bus with the `gas for industry` bus. With $\eta_1 = 1$ it converts nothing, but attaches the CO2 emissions to industrial gas use, so the "futher buses" ($\eta_k \lambda_k$ is the link to the co2-bus.)

    $$
    \begin{aligned}
    \lambda_1 &= (c + \lambda_\text{gas} - \eta_2 \lambda_\text{co2}) / \eta_1 \\
              &= (0.0105 + 25.66 - 0.198 \cdot (-312.35)) / 1.0 \\
              &= \underbrace{25.67}_{c + \lambda_\text{gas}} + \underbrace{61.85}_{\gamma\ (\text{CO}_2)} = 87.52\ \text{EUR/MWh}
    \end{aligned}
    $$

    - This equals the model value $\lambda(\text{AL gas for industry}) = 87.52$.

    > the html-file `gas-for-industry_AL.html` shows the network-topology of this example.

    #### The main elements are then

    **(1)** The links marginal costs $c$ and the price of the starting bus $\lambda_0$

    **(2)** The prices of the buses at the extra ports (eg. co_2 atmosphere) $\lambda_k$

    **(3)** Potential capital costs, whenever the Link does not run strictly between its limits (eg. $\mu_{upper}$, when a line has to be extended)
    """)
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## (1) Price of the starting bus of the supplyers link $\lambda_0$
    - $\lambda_0$ is the price of the bus, the link, that supplies the bus we focus on, starts from (eg. Link `gas for industry` for the bus `gas for industry`)
    - it includes operating costs, as well as other cost elements, as it is itself build from the cost elements of its inflowing links.
    - This can be traced back, what we show here. This chain will then end at a _Generator_, the element in pypsa, where energy enters the system
    """)
    return


@app.cell(hide_code=True, expand_output=True)
def _(mo, network, pd, plt):
    _n = network
    _w = _n.snapshot_weightings.objective
    _lam = _n.buses_t.marginal_price
    # chain by hand here for the example of 'AL gas for industry'
    _start = "AL biogas"  # Generator at the start of the chain: λ = marginal_cost (fuel)
    _chain = ["AL biogas to gas CC-2040", "AL gas for industry"]  # Links, each bus1 = next bus0

    def _link_split(l):
        """Exact stationarity split of λ(bus1) of Link l per snapshot; λ0 kept as one term."""
        _L, _e1 = _n.links.loc[l], _n.get_switchable_as_dense("Link", "efficiency")[l]
        # again devide by efficiency for bus0 from bus1 value
        _s = {"λ0": _lam[_L.bus0] / _e1, "VOM c/η1": _L.marginal_cost / _e1}
        # get buses of multi-links
        for _k in [c[3:] for c in _n.links.columns if c[:3] == "bus" and c[3:].isdigit() and int(c[3:]) >= 2]:
            if _L[f"bus{_k}"]:
                _ek = _n.get_switchable_as_dense("Link", f"efficiency{_k}")[l]
                _s[f"port {_L[f'bus{_k}']} −η{_k}λ{_k}/η1"] = -_ek * _lam[_L[f"bus{_k}"]] / _e1
        _s["capacity rent −μ_upper/(w·η1)"] = -_n.links_t.mu_upper[l] / _w / _e1
        _s["lower bound −μ_lower/(w·η1)"] = -_n.links_t.mu_lower[l] / _w / _e1
        return pd.DataFrame(_s)

    # walk the chain: the λ0 term of each Link is replaced by the split of the step before
    _gen = _n.generators.loc[_start]
    _parts = {(f"{_start} (Generator)", "fuel: marginal_cost"): pd.Series(_gen.marginal_cost, index=_n.snapshots)}
    _check = {f"λ({_start}) − marginal_cost": _lam[_start] - _gen.marginal_cost}
    for _l in _chain:
        _sp = _link_split(_l)
        _scale = 1 / _n.get_switchable_as_dense("Link", "efficiency")[_l]  # upstream parts pass through 1/η1
        _parts = {k: v * _scale for k, v in _parts.items()}
        _parts.update({(_l, k): _sp[k] for k in _sp.columns if k != "λ0"})
        _check[f"λ({_n.links.at[_l, 'bus1']}) − Σ parts"] = _lam[_n.links.at[_l, "bus1"]] - sum(_parts.values())
    trace_split = pd.DataFrame(_parts)
    trace_check = pd.DataFrame(_check)

    _loads = _n.loads.index[_n.loads.bus == _n.links.at[_chain[-1], "bus1"]]
    _p = _n.loads_t.p[_loads].sum(axis=1) * _w
    trace_yearly = trace_split.mul(_p, axis=0).sum() / _p.sum()
    trace_yearly = trace_yearly[trace_yearly.abs() > 1e-3]

    # all Links delivering into the starting bus of the last step: why the chain goes via biogas to gas CC
    _bus0 = _n.links.at[_chain[-1], "bus0"]
    _sup = _n.links.index[_n.links.bus1 == _bus0]
    _sup = _sup[-_n.links_t.p1[_sup].mean() > 1e-3]
    trace_suppliers = pd.DataFrame({
        "delivered [MW]": -_n.links_t.p1[_sup].mul(_w, axis=0).sum() / _w.sum(),
        "p_nom_opt [MW]": _n.links.loc[_sup, "p_nom_opt"],
        "extendable": _n.links.loc[_sup, "p_nom_extendable"],
        "cost w/o bounds [EUR/MWh]": pd.Series({s: _link_split(s).filter(regex="^(λ0|VOM|port)").sum(axis=1).mul(_w).sum() / _w.sum() for s in _sup}),
        "bound term [EUR/MWh]": pd.Series({s: _link_split(s).filter(regex="^(capacity|lower)").sum(axis=1).mul(_w).sum() / _w.sum() for s in _sup}),
        "capital_cost [EUR/MW/a]": _n.links.loc[_sup, "capital_cost"],
        "−Σ_t μ_upper": -_n.links_t.mu_upper[_sup].sum(),
    })
    trace_final = _lam[_n.links.at[_chain[-1], "bus1"]].mul(_p).sum() / _p.sum()
    trace_link_split = _link_split  # reused by the Sabatier cell

    # waterfall: each element steps up or down, subtotals are the bus prices along the chain
    _colors = dict(zip(trace_yearly.index.unique(0), ["#9c9c9c", "#257de0", "#f47230"]))
    _fig, _ax = plt.subplots(figsize=(13, 5))
    _x, _level, _ticks = 0, 0.0, []
    for _step in trace_yearly.index.unique(0):
        for _el, _v in trace_yearly[_step].items():
            _ax.bar(_x, _v, 0.7, bottom=_level, color=_colors[_step], edgecolor="white")
            _ax.annotate(f"{_v:+.1f}", (_x, _level + max(_v, 0)), xytext=(0, 3), textcoords="offset points", ha="center", fontsize=8)
            _ticks.append(_el)
            _level += _v
            _x += 1
        if _step in _chain:
            _ax.bar(_x, _level, 0.7, color="#1a1a1a")
            _ax.annotate(f"{_level:.2f}", (_x, _level), xytext=(0, 3), textcoords="offset points", ha="center", fontsize=8, fontweight="bold")
            _ticks.append(f"= λ({_n.links.at[_step, 'bus1']})")
            _x += 1
    _ax.set_xticks(range(_x), _ticks, rotation=30, ha="right", fontsize=8)
    _ax.axhline(0, color="#9c9c9c", linewidth=0.8)
    _ax.set_ylabel("EUR/MWh")
    _ax.set_title("Price chain AL biogas → AL gas → AL gas for industry, 2040, load-weighted year")
    _ax.legend(handles=[plt.Rectangle((0, 0), 1, 1, color=c) for c in _colors.values()] + [plt.Rectangle((0, 0), 1, 1, color="#1a1a1a")],
               labels=list(_colors) + ["bus price (subtotal)"], frameon=False, fontsize=8, loc="lower right")
    _ax.grid(axis="y", color="#e6e6e6", linewidth=0.6)
    _ax.set_axisbelow(True)
    _ax.spines[["top", "right"]].set_visible(False)
    _fig.tight_layout()
    _y = trace_yearly
    _bc = "AL biogas to gas CC-2040"
    mo.vstack([
        mo.md(rf"""
    #### (1a) Tracing $\lambda_0$ upstream: `AL gas for industry`, 2040

    - $\lambda_0$ is the dual of the energy balance of bus0. $\lambda_0$ can be split along any **supplier**
      of bus0, into that supplier's $c$, its input price, its extra ports and its bound duals.
      Applied step by step, this ends at a Generator, whose price is its `marginal_cost` (fuel).
    - `AL gas` has no Generator and no Store itself. All Links that deliver into it sit at a bound (table below):
      biogas to gas CC runs at its optimal capacity ($\mu_{{upper}} \neq 0$), Sabatier-2025 runs at its
      must-run minimum `p_min_pu = 0.3` ($\mu_{{lower}} \neq 0$). 
      The only Link at `AL gas` that runs strictly between its limits is the consumer `AL gas for industry` (`capital_cost = 0`), as it represents a connection only and therefore also does not have real costs.
    - The chain runs through **{_bc}** (blue): it is extendable and
      $-\sum_t \mu_{{upper}} =$ `capital_cost`, so its capacity rent
      ({_y[(_bc, "capacity rent −μ_upper/(w·η1)")]:.1f} EUR/MWh) recovers the annuity and fixes the yearly level of
      $\lambda(\text{{AL gas}})$. Sabatier-2025 is not extendable. Its negative bound term is a must-run
      loss with no investment condition behind it.
    - The port prices $\lambda(\text{{co2 atmosphere}})$ and $\lambda(\text{{AL co2 stored}})$ belong to element (2) and are
      not traced further here. Biogas to gas CC takes the biogenic CO2 from the atmosphere (credit) and puts
      part of it into `AL co2 stored`, whose price is negative, so storing costs.
    - Load-weighted year: the elements sum to **{_y.sum():.2f}**, model λ = **{trace_final:.2f}** EUR/MWh.
      Largest per-snapshot |residual|: {trace_check.abs().max().max():.1e} EUR/MWh.
    """),
        _fig,
        mo.md("Links delivering into `AL gas` (time-weighted means). Bound term = capacity rent + lower bound."),
        trace_suppliers.round(2),
        _y.rename("EUR/MWh").to_frame().round(3),
    ])
    return (trace_link_split,)


@app.cell(hide_code=True, expand_output=True)
def _(mo, network, np, pd, plt, trace_link_split):
    _n, _w = network, network.snapshot_weightings.objective
    _sab, _bio, _bus = "AL Sabatier-2025", "AL biogas to gas CC-2040", "AL gas"
    _lam = _n.buses_t.marginal_price[_bus] # buses price
    _split = trace_link_split(_sab)
    _ceiling = _split.filter(regex="^(λ0|VOM|port)").sum(axis=1)  # Sabatier cost without bound terms
    _floor = trace_link_split(_bio).filter(regex="^(λ0|VOM|port)").sum(axis=1)  # biogas to gas CC cost
    _p_min = _n.links.at[_sab, "p_min_pu"] * _n.links.at[_sab, "p_nom"]
    sabatier_table = pd.DataFrame({
        "p0 [MW]": _n.links_t.p0[_sab],
        "p_min_pu·p_nom [MW]": _p_min,
        "ceiling: Sabatier cost": _ceiling,
        "λ(AL gas)": _lam,
        "floor: biogas to gas CC cost": _floor,
        "must-run loss λ − ceiling": _lam - _ceiling, # "subsidies" for Sabatier to run
        "check −μ_lower/(w·η1)": _split["lower bound −μ_lower/(w·η1)"],
    })

    _x = np.arange(len(_lam))
    _fig, (_a, _b) = plt.subplots(2, 1, figsize=(13, 8), sharex=True, gridspec_kw={"height_ratios": [3, 2]})
    # top: Sabatier split per snapshot, positive parts up, negative parts down
    _colors = dict(zip([c for c in _split.columns if c != "λ0"], ["#f2a600", "#6a4ce2", "#f47230", "#9c9c9c"]))
    _colors = {"λ0": "#257de0", **_colors}
    _pp = _split.clip(lower=0).cumsum(axis=1).shift(axis=1, fill_value=0)
    _nn = _split.clip(upper=0).cumsum(axis=1).shift(axis=1, fill_value=0)
    for _k, _c in _colors.items():
        _v = _split[_k]
        _label = _k.replace("λ0", "λ0/η1 (AL H2)")
        _a.bar(_x, _v, 0.7, bottom=_pp[_k].where(_v >= 0, _nn[_k]), color=_c, edgecolor="white", linewidth=1, label=_label)
    _a.scatter(_x, _lam, marker="D", s=30, color="#1a1a1a", zorder=3, label="λ(AL gas) (model)")
    _a.set_title(f"Stationarity split of {_sab} per snapshot, 2040: the lower-bound term closes the gap to λ(AL gas)")
    # bottom: the price range per snapshot
    _b.fill_between(_x, _floor, _ceiling, color="#e6e6e6", label="range allowed by this optimal solution with Sabatier at p_nom_min")
    _b.plot(_x, _ceiling, color="#f47230", marker="o", label="ceiling: Sabatier-2025 cost (not reached)")
    _b.plot(_x, _floor, color="#257de0", marker="o", label="floor: biogas to gas CC cost")
    _b.plot(_x, _lam, color="#1a1a1a", marker="D", label="λ(AL gas) (model)")
    _b.axhline((_lam * _w).sum() / _w.sum(), color="#1a1a1a", linestyle=":", linewidth=1, label="yearly mean λ, fixed by biogas to gas CC annuity")
    _b.set_xticks(_x, _lam.index.strftime("%d %b %H:%M"), rotation=45, ha="right", fontsize=8)
    for _ax in (_a, _b):
        _ax.set_ylabel("EUR/MWh")
        _ax.axhline(0, color="#9c9c9c", linewidth=0.8)
        _ax.grid(axis="y", color="#e6e6e6", linewidth=0.6)
        _ax.set_axisbelow(True)
        _ax.spines[["top", "right"]].set_visible(False)
        _ax.legend(frameon=False, fontsize=8, loc="center left", bbox_to_anchor=(1.0, 0.5))
    _fig.tight_layout()

    _t = sabatier_table
    mo.vstack([
        mo.md(rf"""
    #### (1b) Whats with the other link, Sabatier? 
    > Why Sabatier-2025 does not set λ(AL gas)

    - Every Link that carries flow meets its condition at the same time. Only a Link **strictly between its limits** has no bound term and so
      fixes the price at its own cost. At `AL gas` no supplier is strictly between its limits in any snapshot.
    - `{_sab}` is not extendable and has `p_min_pu = {_n.links.at[_sab, "p_min_pu"]}`. It runs at its
      minimum {_p_min:.1f} MW  in {int((_t["p0 [MW]"] / _p_min - 1).abs().lt(1e-3).sum())} of {len(_t)} snapshots.
    - Its cost without bound terms (H2 input, VOM, CO2 taken from `AL co2 stored`) is the **ceiling**.
    - That gap is the term $-\mu_{{lower}}/(w\,\eta_1)$: the loss Sabatier makes per MWh because it must run (so to say the money we must pay to the supplier, so they run)
      It closes the split exactly, so Sabatier's condition holds, but it only *takes* the price.
    - Sabatier has no investment condition (not extendable), so it has no influence on the yearly level
      either. That level is fixed by the annuity of biogas to gas CC (cell above).
    """),
        _fig,
        _t.round(2),
    ])
    return


@app.cell(hide_code=True, expand_output=True)
def _(NETWORK_YEAR, mo, network, pd, plt):
    _n, _w = network, network.snapshot_weightings.objective
    _lam, _gc = _n.buses_t.marginal_price, _n.global_constraints.mu
    _mu_eu, _mu_at = _gc["CO2Limit-upper"], _gc["co2_limit-AT"]
    _links = {"AL": "AL gas for industry", "AT31": "AT31 gas for industry"}

    def _co2_split(l: str) -> pd.DataFrame:
        """Per-snapshot price split of a `gas for industry` Link, incl. the national CO2 term (EUR/MWh bus1)."""
        _r = _n.links.loc[l]
        _e1 = _r.efficiency
        # pypsa-de add_national_co2_budgets: Links named `AT…` with a `co2 atmosphere` port
        # times the intensity (efficiency2) and divided by the efficiency (_e1) to get values of starting bus.
        _nat = -_mu_at * _r.efficiency2 / _e1 if l.startswith("AT") and _r.bus2 == "co2 atmosphere" else 0.0
        return pd.DataFrame({
            "λ0 (gas)": _lam[_r.bus0] / _e1,
            "VOM c/η1": _r.marginal_cost / _e1,
            "EU CO2 cap −η2λ(co2 atmosphere)/η1": -_r.efficiency2 * _lam[_r.bus2] / _e1,
            "national CO2 cap −η2μ(co2_limit-AT)/η1": _nat,
            "bound terms −(μ_upper+μ_lower)/(w·η1)": -(_n.links_t.mu_upper[l] + _n.links_t.mu_lower[l]) / _w / _e1,
        })

    _splits = {k: _co2_split(l) for k, l in _links.items()}
    _model = {k: _lam[_n.links.at[l, "bus1"]] for k, l in _links.items()}
    co2_compare = pd.DataFrame({k: (_s.mul(_w, axis=0).sum() / _w.sum()) for k, _s in _splits.items()}).T
    co2_compare["sum of elements"] = co2_compare.sum(axis=1)
    co2_compare["λ(gas for industry) (model)"] = [(_model[k] * _w).sum() / _w.sum() for k in _links]
    co2_compare["max |residual| per snapshot"] = [
        (_model[k] - _splits[k].sum(axis=1)).abs().max() for k in _links
    ]

    _parts = [c for c in co2_compare.columns[:5] if co2_compare[c].abs().max() > 1e-3]
    _colors = dict(zip(co2_compare.columns[:5], ["#257de0", "#f2a600", "#6a4ce2", "#f47230", "#9c9c9c"]))
    _fig, _ax = plt.subplots(figsize=(11, 3.2))
    _left = pd.Series(0.0, index=co2_compare.index)
    for _c in _parts:
        _v = co2_compare[_c]
        _ax.barh(co2_compare.index, _v, left=_left, color=_colors[_c], edgecolor="white", linewidth=1, label=_c)
        for _y, (_x0, _dx) in enumerate(zip(_left, _v)):
            if abs(_dx) > 3:
                _ax.text(_x0 + _dx / 2, _y, f"{_dx:.2f}", ha="center", va="center", color="white", fontsize=9)
        _left += _v
    for _y, _tot in enumerate(co2_compare["λ(gas for industry) (model)"]):
        _ax.text(_tot + 1, _y, f"{_tot:.2f} EUR/MWh", va="center", fontsize=9)
    _ax.invert_yaxis()
    _ax.set_xlabel("EUR/MWh (yearly time-weighted mean)")
    _ax.set_title(f"Price of gas for industry {NETWORK_YEAR}: AL vs AT31")
    _ax.spines[["top", "right"]].set_visible(False)
    _ax.legend(frameon=False, fontsize=8, loc="upper center", bbox_to_anchor=(0.5, -0.3), ncol=2)
    _fig.tight_layout()

    _eta2 = _n.links.at[_links["AT31"], "efficiency2"]
    mo.vstack([
        mo.md(rf"""
    ## (2) The price of the extra port: CO2
    #### AL vs. AT: the same Link, two CO2 prices

    - **EU cap, via the bus:** `co2 atmosphere` is one bus for all of Europe. Its price is the dual of the EU
      constraint that the whole system has to be net-zero in 2050 (μ = {_mu_eu:.2f} EUR/t). It reaches every
      emitting Link as $-\eta_\text{{gas}} \lambda_\text{{co2}}$: {_eta2} t/MWh × {-_lam["co2 atmosphere"].mean():.2f} EUR/t
      = {co2_compare.iloc[0, 2]:.2f} EUR/MWh, in AL and in AT alike.
    - **National cap, via the Link.** the constraint for net-zero 2040 in Austria (μ = {_mu_at:.2f} EUR/t) caps the emissions of Links named
      `AT…` with a `co2 atmosphere` port). It does not sit on the bus, but on the links from AT-buses to `co2 atmosphere`, so its price is also not a bus-price, but a links price. It enters the stationarity condition of each AT Link directly, as an extra term
      $-\eta_2 \mu_\text{{AT}} / \eta_1$ = {co2_compare.iloc[1, 3]:.2f} EUR/MWh. 
    - $\lambda_0$ (gas) itself also differs: {co2_compare.iloc[1, 0]:.2f} in AT31 vs. {co2_compare.iloc[0, 0]:.2f} in AL.
      This difference comes from the gas suppliers of each region.
    - As an example of an Austrian region prices at AT31 `gas for industry` bus then consists of the following elements 

    ```bash
    ┌───────────────────────────────────────┬─────────┐
    │                Element                │ EUR/MWh │
    ├───────────────────────────────────────┼─────────┤
    │ λ(AT31 gas)                           │ 23.41   │
    ├───────────────────────────────────────┼─────────┤
    │ VOM                                   │ 0.01    │
    ├───────────────────────────────────────┼─────────┤
    │ EU CO2 price (via co2 atmosphere bus) │ 61.85   │
    ├───────────────────────────────────────┼─────────┤
    │ National CO2 price (co2_limit-AT)     │ 12.95   │
    ├───────────────────────────────────────┼─────────┤
    │ λ(AT31 gas for industry)              │ 98.21   │
    └───────────────────────────────────────┴─────────┘
    ```
    """),
        _fig,
        co2_compare.round(3),
    ])
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## (3) Potential Capital costs
    -  This is the dual of the bound p0 ≤ p_nom, and it is non-zero only in snapshots where the Link runs at its bound.
    -  eg. for an extendable link: $\sum_t \mu_{upper, t} ,\bar p_t= \text{capital costs}$
    """)
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ### Example: distribution grid → `industry electricity` (2040, AT11)

    Network: `20261020_carbon_accounting_run`, 2040, location AT11. The `industry electricity`
    Load sits on `AT11 low voltage`. That bus is supplied by the `electricity distribution grid`
    Link (`AT11` → `AT11 low voltage`), which has three vintages. The Link carries flow in every
    snapshot, so its stationarity condition holds in every snapshot and splits λ1 exactly:

    $$
    \begin{aligned}
    \lambda_{1,t} = \underbrace{\lambda_{0,t}}_{\text{energy}} + \underbrace{\lambda_{0,t}\left(\tfrac{1}{\eta_1}-1\right)}_{\text{grid losses}} + \underbrace{\tfrac{c}{\eta_1}}_{\text{opex}}
    \underbrace{- \tfrac{\mu^{upper}_t}{w_t\,\eta_1}}_{\text{grid annuity}}
    \underbrace{- \tfrac{\mu^{lower}_t}{w_t\,\eta_1}}_{\text{lower bound}} + \underbrace{\mu_{NZ}\,\tfrac{1-\eta_1}{\eta_1}}_{\text{AT EAG}}
    \end{aligned}
    $$


    - $c$ is the Link's `marginal_cost`, i.e. VOM plus solver noise. It never contains
      capital costs.
    - The capital cost appears only through $\mu^{upper}$, the dual of $p_0 \le p_{nom}$. This
      dual is non-zero only in snapshots where the flow sits **at** the capacity. For the
      extendable vintage, $-\sum_t \mu^{upper}_t =$ `capital_cost`: the whole annuity is
      recovered in those snapshots.
    - $\mu_{NZ}$ is the dual of `net-zero-electricity-production-AT`. That constraint counts the
      distribution-grid losses $p_0(1-\eta_1)$ as demand that domestic renewables must cover.
    - `mu_upper`/`mu_lower` are stored ×$w$
    - The three vintages are averaged with their delivered flow $-p_1$ as weights.
    """)
    return


@app.cell
def _(GRID_LOCATION, GRID_YEAR, grid_check, grid_flows, mo, np, plt):
    _x = np.arange(len(grid_flows))
    _labels = grid_flows.index.strftime("%d %b %H:%M")
    _p0, _cap = grid_flows["p0"], grid_flows["available capacity"]
    _fig, _ax = plt.subplots(figsize=(13, 4))
    _bottom = np.zeros(len(_x))
    for _v, _c in zip(_p0.columns, ["#a9c8f0", "#5b9be6", "#257de0"]):
        _ax.bar(_x, _p0[_v], 0.7, bottom=_bottom, color=_c, edgecolor="white", linewidth=1, label=f"p0, vintage {_v}")
        _bottom += _p0[_v].to_numpy()
    _ax.step(np.append(_x, _x[-1] + 1) - 0.5, np.append(_cap.sum(axis=1), _cap.sum(axis=1).iloc[-1]),
             where="post", color="#1a1a1a", linewidth=1.5, label="available capacity Σ p_max_pu·p_nom_opt")
    _bind = np.flatnonzero(_p0.sum(axis=1).to_numpy() >= _cap.sum(axis=1).to_numpy() * (1 - 1e-6))
    for _i in _bind:
        _ax.annotate("p0 = capacity", (_i, _bottom[_i]), xytext=(0, 8), textcoords="offset points",
                     ha="center", fontsize=8, color="#f47230", fontweight="bold")
    _ax.set_xticks(_x, _labels, rotation=45, ha="right", fontsize=8)
    _ax.set_ylabel("MW")
    _ax.set_title(f"{GRID_LOCATION} electricity distribution grid, {GRID_YEAR}: flow vs available capacity per snapshot")
    _ax.legend(frameon=False, fontsize=8, loc="upper right")
    _ax.grid(axis="y", color="#e6e6e6", linewidth=0.6)
    _ax.set_axisbelow(True)
    _ax.spines[["top", "right"]].set_visible(False)
    _fig.tight_layout()
    mo.vstack([
        _fig,
        mo.md("Capital cost recovery per vintage: `−Σ_t μ_upper` against `capital_cost`."),
        grid_check.round(1),
    ])
    return


@app.cell(hide_code=True, expand_output=True)
def _(
    GRID_LOCATION,
    GRID_YEAR,
    grid_mu_nz,
    grid_split,
    grid_yearly,
    mo,
    np,
    pd,
    plt,
):
    _colors = {
        "energy λ0": "#257de0",
        "grid losses λ0·(1/η−1)": "#00b894",
        "opex c/η": "#f2a600",
        "grid annuity −μ_upper/(w·η)": "#f47230",
        "lower bound −μ_lower/(w·η)": "#9c9c9c",
        "AT EAG μ_NZ·(1−η)/η": "#6a4ce2",
    }
    _x = np.arange(len(grid_split))
    _fig, (_a, _b) = plt.subplots(1, 2, figsize=(16, 4.8), gridspec_kw={"width_ratios": [4, 1]}, sharey=True)
    for _ax, _data, _xx in [(_a, grid_split[list(_colors)], _x),
                            (_b, grid_yearly[list(_colors)].to_frame().T, np.array([0]))]:
        # positive parts stack upwards from 0, negative parts downwards
        _pp = _data.clip(lower=0).cumsum(axis=1).shift(axis=1, fill_value=0)
        _nn = _data.clip(upper=0).cumsum(axis=1).shift(axis=1, fill_value=0)
        for _k, _c in _colors.items():
            _v = _data[_k]
            _ax.bar(_xx, _v, 0.7, bottom=_pp[_k].where(_v >= 0, _nn[_k]), color=_c, edgecolor="white", linewidth=1, label=_k)
        _ax.axhline(0, color="#9c9c9c", linewidth=0.8)
        _ax.grid(axis="y", color="#e6e6e6", linewidth=0.6)
        _ax.set_axisbelow(True)
        _ax.spines[["top", "right"]].set_visible(False)
    _a.scatter(_x, grid_split["λ1 (model)"], marker="D", s=30, color="#1a1a1a", zorder=3, label="λ1 (model)")
    _b.scatter([0], [grid_yearly["λ1 (model)"]], marker="D", s=30, color="#1a1a1a", zorder=3)
    _a.set_xticks(_x, grid_split.index.strftime("%d %b %H:%M"), rotation=45, ha="right", fontsize=8)
    _b.set_xticks([0], ["Load-weighted\nyear"])
    _a.set_ylabel("EUR/MWh")
    _a.set_title(f"Price of {GRID_LOCATION} low voltage per snapshot, {GRID_YEAR}")
    _b.set_title("industry electricity")
    _h, _l = _a.get_legend_handles_labels()
    _fig.legend(_h, _l, loc="lower center", ncol=4, frameon=False, bbox_to_anchor=(0.5, -0.1))
    _fig.tight_layout()

    _spike = grid_split["grid annuity −μ_upper/(w·η)"]
    _ts = _spike.idxmax()
    _rest = grid_split.drop(index=_ts)
    mo.vstack([
        _fig,
        mo.md(f"""
    - In **{_ts:%d %b %H:%M}** the grid annuity adds **{_spike.max():.2f} EUR/MWh** to λ1
      (model λ1 = {grid_split.at[_ts, "λ1 (model)"]:.2f}). In the other snapshots it is at most
      {_rest["grid annuity −μ_upper/(w·η)"].abs().max():.3f} EUR/MWh.
    - Load-weighted over the year, `industry electricity` in {GRID_LOCATION} pays
      **{grid_yearly["λ1 (model)"]:.2f} EUR/MWh**. Of this, **{grid_yearly["grid annuity −μ_upper/(w·η)"]:.2f}**
      is the grid annuity and **{grid_yearly["energy λ0"]:.2f}** is the energy price λ0 at the AC bus.
      λ0 itself contains upstream capacity rents (generation, storage, lines) in the same way.
    - AT EAG term: μ_NZ = {grid_mu_nz:.2f} EUR/MWh, giving a constant
      {grid_split["AT EAG μ_NZ·(1−η)/η"].mean():.3f} EUR/MWh.
    - Largest |residual| over all snapshots: **{grid_split["residual"].abs().max():.1e}** EUR/MWh.
    """),
        pd.concat([grid_split, grid_yearly.rename("Load-weighted year").to_frame().T]).round(3),
    ])
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ---
    ## Decomposition of price elements including CO$_2$ - Limits
    """)
    return


@app.cell(hide_code=True)
def _(network, np, pd):
    # helpers: Load-weighted prices with and without CO2, incl. the national CO2 term
    NAT_CARRIERS = [
        "industry electricity",
        "gas for industry",
        "H2 for industry",
        "solid biomass for industry",
        "coal for industry",
        "naphtha for industry",
        "industry methanol",
    ]

    def _is_co2_carrier(bus_carrier):
        return isinstance(bus_carrier, str) and ("co2" in bus_carrier or bus_carrier == "process emissions")

    def _link_ports(n):
        return sorted(int(c[3:]) for c in n.links.columns if c.startswith("bus") and c[3:].isdigit())

    def _efficiency(n, k):
        return n.get_switchable_as_dense("Link", "efficiency" if k == 1 else f"efficiency{k}")

    def _national_co2_duals(n):
        """Duals of national CO2 limits `co2_limit-<ct>` (EUR/t, ≤ constraint → mu ≤ 0)."""
        gc = n.global_constraints
        return {i.split("-", 1)[1]: gc.at[i, "mu"] for i in gc.index if i.startswith("co2_limit-")}

    def _co2_port_term(n, links):
        """Per snapshot and Link: Σ_{k≥2} (−η_k·λ_k) over CO2 ports (D9 item 2).
        Gets all connections to the co2-bus for the current link
        Multiply the value with the links efficiency (=emission intensity)"""
        lam = n.buses_t.marginal_price
        co2 = pd.DataFrame(0.0, index=n.snapshots, columns=links)
        for k in _link_ports(n):
            if k < 2:
                continue
            bk = n.links.loc[links, f"bus{k}"]
            bk = bk[bk.notna() & bk.ne("")]
            mask = bk.map(n.buses.carrier).map(_is_co2_carrier)
            bk = bk[mask.astype(bool)]
            if bk.empty:
                continue
            co2[bk.index] += -(_efficiency(n, k)[bk.index] * lam[bk.values].set_axis(bk.index, axis=1))
        return co2

    def _national_co2_term(n, links):
        """Per snapshot and Link: −μ_ct · Σ η_k over `co2 atmosphere` ports, for Links named `<ct>…` (not D9).
        Gets the duals of national constraint from the constraint itself. Multiplies with the efficiencies of the respective link to the co2-bus"""
        mu = _national_co2_duals(n)
        out = pd.DataFrame(0.0, index=n.snapshots, columns=links)
        for k in _link_ports(n):
            if k < 1:
                continue
            bk = n.links.loc[links, f"bus{k}"]
            hit = (bk == "co2 atmosphere") & bk.index.str[:2].isin(list(mu))
            if not hit.any():
                continue
            idx = bk.index[hit]
            out[idx] += -_efficiency(n, k)[idx] * pd.Series([mu[i[:2]] for i in idx], index=idx)
        return out

    def _gamma(n, buses, national):
        """CO2 cost per delivered MWh γ_t(b); with `national=True` the national CO2 term is added."""
        sup = n.links.index[n.links.bus1.isin(buses)]
        p0 = n.links_t.p0.reindex(columns=sup, fill_value=0.0)
        co2 = _co2_port_term(n, sup)
        if national:
            co2 = co2 + _national_co2_term(n, sup)
        bus1 = n.links.loc[sup, "bus1"]
        num = (p0 * co2).T.groupby(bus1).sum().T
        den = (p0 * _efficiency(n, 1)[sup]).T.groupby(bus1).sum().T
        g = (num / den.where(den != 0)).fillna(0.0)
        return g.reindex(index=n.snapshots, columns=pd.Index(buses), fill_value=0.0)

    # pre-processing for emissions elements decomposition
    _n = network

    # AT industry loads
    _loads = _n.loads[_n.loads.carrier.isin(NAT_CARRIERS) & _n.loads.bus.map(_n.buses.location).str.startswith("AT")]

    # power in AT industry loads
    _p = _n.loads_t.p.reindex(columns=_loads.index, fill_value=0.0)

    # marginal prices of AT industry buses
    _lam = _n.buses_t.marginal_price[_loads.bus].set_axis(_loads.index, axis=1)

    _g = _n.snapshot_weightings.generators
    _cols = {}
    for _key, _nat in [("without CO2", False), ("without CO2 incl. national", True)]:
        _gam = _gamma(_n, _loads.bus.unique(), _nat)[_loads.bus].set_axis(_loads.index, axis=1)
        _cols[_key] = (_p * (_lam - _gam)).mul(_g, axis=0).sum()
    # main tabular for that: 
    # - W: weighted power 
    # - with CO2: price calculated from energy * price/energy
    _tab = pd.DataFrame(
        {"carrier": _loads.carrier, "W": _p.mul(_g, axis=0).sum(), "with CO2": (_p * _lam).mul(_g, axis=0).sum(), **_cols}
    )
    # create carrier-values from bus-values
    _s = _tab.groupby("carrier").sum()
    _w = _s["W"].where(_s["W"] != 0, np.nan)
    # receive price per energy
    nat_co2_at = _s.drop(columns="W").div(_w, axis=0)
    nat_co2_at["national CO2 part"] = nat_co2_at["without CO2"] - nat_co2_at["without CO2 incl. national"]
    nat_co2_at = nat_co2_at.reindex([c for c in NAT_CARRIERS if c in nat_co2_at.index])
    nat_co2_mu = pd.Series(_national_co2_duals(_n), name="μ [EUR/t]").rename_axis("country")
    return nat_co2_at, nat_co2_mu


@app.cell(hide_code=True, expand_output=True)
def _(NETWORK_YEAR, mo, nat_co2_at, nat_co2_mu, np, plt):
    _at = nat_co2_at
    _fig, _ax = plt.subplots(figsize=(10, 4))
    _x = np.arange(len(_at))
    for _off, _col, _c, _lab in [
        (-0.27, "with CO2", "#eb6834", "with CO2 (λ_b)"),
        (0.0, "without CO2", "#2a78d6", "without CO2 (D9)"),
        (0.27, "without CO2 incl. national", "#6250d6", "without CO2 incl. national limit"),
    ]:
        _ax.bar(_x + _off, _at[_col], 0.26, color=_c, label=_lab)
        for _xi, _v in zip(_x + _off, _at[_col]):
            _ax.text(_xi, _v, f"{_v:.0f}", ha="center", va="bottom", fontsize=7, color="#52514e")
    _ax.set_xticks(_x, [c.replace(" for industry", "").replace("industry ", "") for c in _at.index], rotation=30, ha="right")
    _ax.set_ylabel("EUR/MWh")
    _ax.set_title(f"AT locations, {NETWORK_YEAR}: Load-weighted price with CO2, D9, and without the national CO2 limit too")
    _ax.legend(frameon=False, fontsize=8, ncols=3, loc="upper center", bbox_to_anchor=(0.5, -0.25))
    _ax.spines[["top", "right"]].set_visible(False)
    _ax.grid(axis="y", color="#e5e4e0", linewidth=0.6)
    _ax.set_axisbelow(True)
    _fig.tight_layout()
    mo.vstack(
        [
            mo.md(
                r"""
    ### Special case: national CO2 limits

    Duals of `co2_limit-<ct>` in the network [EUR/t]. A non-zero value means the national limit binds, and every
    Link named `<ct>…` with a `co2 atmosphere` port pays $-\mu_\text{ct}\,\eta_k$ per MWh input **on top of** the
    `co2 atmosphere` bus price. D9 only looks at bus duals, so this part stays in the "without CO2" price.
    `naphtha for industry` is not affected directly: its CO2 goes to `process emissions`, and the national term
    of the Link from `process emissions` to `co2 atmosphere` is already in the `process emissions` bus dual (D9
    removes it).
    """
            ),
            nat_co2_mu.round(3).to_frame(),
            _fig,
            _at[["with CO2", "without CO2", "without CO2 incl. national", "national CO2 part"]].round(3),
        ]
    )
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## Price elements of the `Price|Final Energy|Industry|…` variables

    > uses again the 2040 Network loaded on top of the notebook.

    Each price variable is the bus marginal price $\lambda$ at the industry Loads, weighted with their
    consumption (step 6 below). This section splits it into its cost elements.

    ### Method: tracing the price through the supply chain

    The method has three levels:
    - **Steps 1–4: one step of the chain.** One supplier $s$ (a Link, Generator, Store or Line) delivers into one
      bus $r$ in one snapshot $t$. Its condition splits $\lambda_r$ into **direct elements** (final) and the
      **prices of its input buses** $\lambda_u$ (still open).
    - **Step 5: the whole chain.** All suppliers of a bus are combined, and the open prices $\lambda_u$ are
      replaced step by step with the same split at bus $u$, until no open price is left.
    - **Step 6: the price variable.** The elements per bus and snapshot are averaged over the Loads and the year.

    **Step 1: all ports in one sum.** We start from the Link condition from *Price basics*:

    $$0 = c + \lambda_0 - \eta_1 \lambda_1 - \sum_{k \geq 2} \eta_k \lambda_k$$

    - PyPSA defines the flow at port $k$ as $p_k = -\eta_k\,p_0$. For the input port this gives $\eta_0 = -1$, so
    $\lambda_0 = -\eta_0\lambda_0$
    - generalizing the other elements to one therm gives $- \eta_1 \lambda_1 - \sum_{K \geq 2} \eta_k \lambda_k = \sum_{i \neq k} \eta_i \lambda_i$.
    - Outputs have $\eta_i > 0$
    - inputs have $\eta_i < 0$.

    A Link can supply more than bus1 (a CHP also supplies heat at port 2). For any port $r$ that it supplies. Pluging this in, the formula generalizes to

    $$
    \begin{align}
    0 &= c + \underbrace{\lambda_0}_{\eta_r \lambda_r = -1 \lambda_r} - \underbrace{\eta_1 \lambda_1 - \sum_{k \geq 2} \eta_k \lambda_k}_{\sum_{i \neq r} \eta_i \lambda_i}\\
    \eta_r\lambda_r &= c - \sum_{i \neq r} \eta_i\lambda_i
    \end{align}
    $$

    With $r = 1$, this is the formula above again.

    **Step 2: bounds (element (3)).** If the Link is at a limit, the bound duals enter the condition, as in the
    grid example. PyPSA stores them as `mu_upper` $\mu^{upper} \le 0$ and `mu_lower` $\mu^{lower} \ge 0$, both
    multiplied by the snapshot weighting $w$. Adding this therm to step 1 gives:

    $$\eta_r\lambda_r = c - \frac{\mu^{upper} + \mu^{lower}}{w} - \sum_{i \neq r} \eta_i\lambda_i$$

    **Step 3: global constraints (new term).** A global constraint $g$ (for example `co2_limit-AT` or
    `net-zero-electricity-production-AT`) contains the Link flow with a coefficient $c_g$ per MWh of $p_0$. Its dual
    $\mu_g$ adds $-\mu_g c_g$ to the condition.
    - $\mu$ is a property of the constraint. It represents the price of the constraint (eg. one `t` of CO$_2$)
    - $c_g$ is a property of the link/technology. It represents the amount of elements, the respective link eats up per element flow.
    Two cases appeared above already:
    - the national CO2 term $-\mu_\text{AT}\,\eta_k$ of the `co2 atmosphere` port. ($c_g = \eta_k$ here)
    - the AT EAG term $\mu_{NZ}(1-\eta_1)$ of the distribution grid. There the losses $(1-\eta_1)\,p_0$ count in the constraint.

    The complete condition of one supplier, per MWh of $p_0$:

    $$\eta_r\,\lambda_r = c \;-\; \frac{\mu^{upper}+\mu^{lower}}{w} \;-\; \sum_g \mu_g c_g \;-\; \sum_{i\neq r}\eta_i\lambda_i$$

    **Other components that supply a bus follow the same pattern:**
    - **Generator:** one port and no input ($\eta_r = 1$). Its `marginal_cost` is the primary fuel cost:
      $\lambda_r = c - (\mu^{upper}+\mu^{lower})/w - \sum_g \mu_g c_g$.
    - **Store / StorageUnit, when discharging:** is booked as "storage (intertemporal)" and not traced further (yet)
    - **Line / Transformer from bus $u$:** $\lambda_r = \lambda_u + (\lambda_r - \lambda_u)$. The second term is
      "transmission congestion". It is zero, if flows are unrestricted (then prices are equal between sending bus `u` and receiving bus `r`.)

    **Step 4: sort the ports.** Divide the condition by $\eta_r$ to get $\lambda_r$. Each term $-\eta_i\lambda_i/\eta_r$ of a port $i \neq r$ is then sorted by type at the bus at port $i$:
    - **energy input** ($\eta_i < 0$, for example $\lambda_0$): the price of an upstream bus. It is split again with
      the same condition at the suppliers of that bus (done in the next step)
    - **CO2 bus** (`co2 atmosphere`, `process emissions`, `co2 stored`): element (2), booked directly, like the
      $\gamma$ term of the gas example.
    - **indirect energy output** ($\eta_i > 0$, $i \neq r$): credit for a by-product, for example CHP heat.

    **Result of steps 1–4: one step of the chain.** Divide the step 3 condition by $\eta_r$ and split the port sum
    $\sum_{i\neq r}$ up into the three groups: energy inputs $I^{in}$ (incl. port 0), CO2 ports $I^{CO2}$ and
    by-product outputs $I^{out}$. For supplier $s$ of bus $r$ in snapshot $t$:

    $$
    \begin{aligned}
    \lambda_{r} \;=\;& \underbrace{\frac{c}{\eta_r}}_{d^{\,\text{opex: conversion}}}
    \;\underbrace{-\,\frac{\mu^{upper}+\mu^{lower}}{w\,\eta_r}}_{d^{\,\text{capacity rent}}}
    \;\underbrace{-\,\frac{\mu_\text{AT}\,c_\text{AT}}{\eta_r}}_{d^{\,\text{CO2 national cap}}}
    \;\underbrace{-\sum_{g \neq \text{AT}} \frac{\mu_g c_g}{\eta_r}}_{d^{\,\text{residual}}} \\
    & \underbrace{-\sum_{i \in I^{CO2}} \frac{\eta_i\lambda_i}{\eta_r}}_{d^{\,\text{CO2 price / CO2 capture}}}
    \;\underbrace{-\sum_{i \in I^{out}} \frac{\eta_i\lambda_i}{\eta_r}}_{d^{\,\text{by-product credit}}}
    \;+\;\sum_{u \in I^{in}} \underbrace{\Big(-\frac{\eta_u}{\eta_r}\Big)}_{a_{s,u}}\lambda_u
    \end{aligned}
    $$

    (all terms in snapshot $t$; $\mu_\text{AT}, c_\text{AT}$ belong to `co2_limit-AT`). In short:

    $$
    \begin{align}
    \lambda_{r,t} = \underbrace{\sum_e d^{\,e}_{s,t}}_{\text{direct elements, final}} \;+\; \underbrace{\sum_{u \in I^{in}} a_{s,u,t}\,\lambda_{u,t}}_{\text{input buses, still open}}
    \end{align}
    $$

    - $d^{\,e}_{s,t}$ is the sum of all terms of the step 3 condition that belong to element $e$, per MWh delivered
      at $r$ from $s$. The CO2 ports split further by their bus: `co2 atmosphere` / `process emissions` → "CO2 price (EU cap)",
      `co2 stored` → "CO2 capture/storage value".
    - $d^{\,\text{residual}}$ holds the global constraints other than `co2_limit-AT`. They are  calculated as the rest: $d^{\,\text{residual}} = \lambda_r - \big(\text{all other } d\big) - \sum_u a_{s,u}\lambda_u$.
      It is labelled by the supplier (see "Residuals" below).
    - $a_{s,u,t} = -\eta_u/\eta_r \ge 0$ is the MWh of input bus $u$ needed per MWh delivered at $r$. For port 0
      ($\eta_0 = -1$) it is $1/\eta_r$.
    - **Other components:**
      - **Generator:** $d^{\,\text{opex: primary fuel/generation}} = c$, plus capacity rent and residual. There is no $a$, so the chain ends here.
      - **Store / StorageUnit:** $d^{\,\text{storage}} = \lambda_r$ and no $a$.
      - **Line / Transformer:** $d^{\,\text{congestion}} = \lambda_r - \lambda_u$ and $a_{s,u} = 1$.

    **Step 5: from one step to the whole chain (new formulas).** The step 4 formula holds for *one* supplier $s$.
    Step 5a combines all suppliers of a bus, step 5b replaces the open prices $\lambda_u$ step by step.

    *5a: all suppliers of one bus.* Usually more than one component delivers into bus $r$ (vintages, different
    technologies). Two new quantities describe them:
    - $S_{r,t}$: the set of suppliers that deliver into bus $r$ in snapshot $t$.
    - $q_{s,t} > 0$: the power [MW] that supplier $s$ delivers into $r$. For a Link this is the flow at port $r$
      with reversed sign, $q_{s,t} = -p_{r,t} = \eta_r\,p_{0,t}$. For a Generator it is $p_t$, for a discharging
      Store $p_t$, for a Line the flow arriving at $r$.

    The step 4 formula holds for **every** $s \in S_{r,t}$, and the left side $\lambda_{r,t}$ is the same for all of
    them. Multiply the step 4 formula of each supplier by $q_{s,t}$, add over all $s \in S_{r,t}$ and divide by
    $\sum_s q_{s,t}$ gives:

    $$
    \lambda_{r,t}
    = \frac{\sum_{s} q_{s,t}\Big(\sum_e d^{\,e}_{s,t} + \sum_u a_{s,u,t}\,\lambda_{u,t}\Big)}{\sum_{s} q_{s,t}}
    = \sum_e \underbrace{\frac{\sum_{s} q_{s,t}\, d^{\,e}_{s,t}}{\sum_{s} q_{s,t}}}_{D^{\,e}_{r,t}}
    \;+\; \sum_u \underbrace{\frac{\sum_{s} q_{s,t}\, a_{s,u,t}}{\sum_{s} q_{s,t}}}_{A_{r,u,t}}\,\lambda_{u,t}
    $$

    (all sums over $s \in S_{r,t}$; $a_{s,u,t} = 0$ if $u$ is not an input bus of $s$). So:

    $$\lambda_{r,t} = \sum_e D^{\,e}_{r,t} + \sum_u A_{r,u,t}\,\lambda_{u,t}$$

    This is the step 4 formula for the **bus** instead of one supplier:
    - $D^{\,e}_{r,t}$ is the supply-weighted mean of the direct elements $d^{\,e}_{s,t}$ of all suppliers of $r$.
    - $A_{r,u,t}$ is the supply-weighted mean of the input shares $a_{s,u,t}$: the MWh of bus $u$ needed per MWh
      delivered into $r$.

    Generalize again for all buses, writen as vectors and matrices:
    - $\lambda_t$: the prices of all buses (one entry per bus).
    - $D_t$: one row per bus, one column per element, entries $D^{\,e}_{r,t}$.
    - $A_t$: one row and one column per bus, entries $A_{r,u,t}$.
    - $\mathbf{1}$: a column of ones, so adding up the price elements to one price: $(D_t\mathbf{1})_r = \sum_e D^{\,e}_{r,t}$.

    $$\lambda_t = D_t\,\mathbf{1} + A_t\,\lambda_t$$

    *5b: building the chain.* The 5a formula still contains the open prices $\lambda_{u,t}$ of the input buses. For each of
    them the 5a formula holds as well, at bus $u$ with *its* input buses $v$:
    $\lambda_{u,t} = \sum_e D^{\,e}_{u,t} + \sum_v A_{u,v,t}\,\lambda_{v,t}$. Inserting this into the 5a formula of bus $r$:

    $$
    \begin{align}
    \lambda_{r,t} = \underbrace{\sum_e D^{\,e}_{r,t}}_{\text{step at } r}+ \underbrace{\sum_u A_{r,u,t} \sum_e D^{\,e}_{u,t}}_{\text{step at the input buses } u}+ \underbrace{\sum_u \sum_v A_{r,u,t}\,A_{u,v,t}\,\lambda_{v,t}}_{\text{still open, at the inputs } v \text{ of } u}
    \end{align}
    $$

    This is so-to-say recursive – each insertion moves one step upstream. The elements of bus $u$ count with the share $A_{r,u,t}$, the
    elements of bus $v$ with $A_{r,u,t}A_{u,v,t}$, i.e. with the MWh of $v$ needed per MWh at $r$. In matrix form
    this is $\lambda_t = D_t\mathbf 1 + A_t D_t\mathbf 1 + A_t^2\lambda_t$, where $A_t^2 = A_t A_t$. Repeating the
    insertion $K$ times:

    $$\lambda_t = \sum_{k=0}^{K} A_t^k\, D_t\,\mathbf{1} \;+\; A_t^{K+1}\lambda_t$$

    - $A_t^0$ is the identity (the step at $r$ itself), $A_t^1 = A_t$ the step at the input buses, $A_t^2$ the step
      at their inputs, and so on. $(A_t^k)_{r,v}$ is the MWh of bus $v$ needed $k$ steps upstream per MWh at $r$.
    - The chain ends at Generators and Stores (no input bus, row of zeros in $A_t$) and at the CO2 buses, which
      are in $D_t$, not in $A_t$. So the last term $A_t^{K+1}\lambda_t$ shrinks with every step.

    Leaving out $\mathbf 1$ keeps the price elements apart, creating the spit we want to see. The full-chain elements of bus $r$ are

    $$C^{\,e}_{r,t} = \sum_{k=0}^{K} \big(A_t^k\, D_t\big)_{r,e}, \qquad \text{"unattributed"} \mathrel{+}= \lambda_{r,t} - \sum_e C^{\,e}_{r,t}$$

    $K$ is reached once a further step adds less than $10^{-10}$ EUR/MWh. The rest $A_t^{K+1}\lambda_t$ is then
    booked as "unattributed". It does not vanish only for lossless loops (e.g. simultaneous charging and
    discharging). With it, $\sum_e C^{\,e}_{r,t} = \lambda_{r,t}$ exactly.

    **Residuals.** Only $c$, the bound duals, the CO2 ports and `co2_limit-AT` are calculated explicitly.
    Every other global-constraint term is calculated as the rest, $\lambda_r$ minus the explicit terms. That rest
    is labelled by the supplier link/generator:
    - generators with a finite `e_sum_max` → "resource potential rent"
    - other components named `AT…` → "AT EAG constraints"
    - all others → "other constraints"

    **Step 6: from bus prices to the price variable.** Step 5 gives the elements $C^{\,e}_{r,t}$ for every bus $r$
    and snapshot $t$. For a price variable, e.g. `Price|Final Energy|Industry|Gases`, we need a value over all of the carriers busses, so one value per element for the year. It averages $C^{\,e}_{r,t}$ over the buses where the industry Loads of that carrier sit, and over the snapshots, weighted with the energy they consume. For that weighting, we need new quantities:
    - $L$: the set of Loads $l$ of the carrier in AT (e.g. all `gas for industry` Loads at `AT…` locations).
    - $b(l)$: the bus of Load $l$. It takes the role of bus $r$ from step 5: $C^{\,e}_{b(l),t}$ are the step 5
      elements of that bus.
    - $p_{l,t}$: the consumption of Load $l$ in snapshot $t$.
    - $w_t$: the snapshot weighting, the same $w$ as in step 2. So $w_t\,p_{l,t}$ is the energy Load
      $l$ takes in snapshot $t$.

    Each element of the price variable is the consumption-weighted mean of the step 5 elements:

    $$P^{\,e} = \frac{\sum_{t}\sum_{l \in L} w_t\, p_{l,t}\; C^{\,e}_{b(l),t}}{\sum_{t}\sum_{l \in L} w_t\, p_{l,t}}$$

    The price variable itself is the same mean of the bus prices. Since $\sum_e C^{\,e}_{r,t} = \lambda_{r,t}$
    (step 5), the elements add up to it:

    $$\sum_e P^{\,e} = \frac{\sum_{t}\sum_{l \in L} w_t\, p_{l,t}\; \lambda_{b(l),t}}{\sum_{t}\sum_{l \in L} w_t\, p_{l,t}} = P$$

    In the tables below, the element columns are $P^{\,e}$ and the column "D9 price" is the sum, that corresponds to the respective price-variable. The check $|\sum_e P^{\,e} - P|$ is shown with the table. The buckets of the graph add up the $P^{\,e}$ of their
    elements.

    | Element | Source term | Bucket |
    |---|---|---|
    | opex: primary fuel/generation | Generator `marginal_cost` (fossil imports, biomass, …) | **opex** |
    | opex: conversion | Link `marginal_cost` (VOM) | **opex** |
    | capacity rent | bound duals `mu_upper/mu_lower`. For extendable assets, these are the capex annuity recovered in the hours the capacity binds (zero-profit). For existing or limited assets, they are a scarcity rent. | **capex** |
    | resource potential rent | residuals of generators with finite `e_sum_max` (biomass/biogas potentials) | scarcity of primary resource |
    | CO2 price (EU cap) | −η·λ of the ports at `co2 atmosphere` / `process emissions` (`CO2Limit`) | **emissions, overall cap** |
    | CO2 national cap (AT) | −μ(`co2_limit-AT`)·η of the CO2-atmosphere port of `AT…` links | **emissions, national cap** |
    | CO2 capture/storage value | −η·λ of the ports at `co2 stored` (sequestration limit, CO2 use) | emissions (CCS) |
    | AT EAG constraints | residuals of `AT…` components: `net-zero-electricity-production-AT`, `green-gas-production-AT`, `green-h2-production-AT` | national policy |
    | other | other GCs, by-product credits (CHP heat), transmission congestion, storage discharge (intertemporal value, not traced further), unattributed loops | – |
    """)
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ### From the formulation to the code

    The tracer cell is at `:949`, the run cell at `:1189`. The steps follow the "Method" section of the notebook.

    #### Steps 1–4: one supplier s → bus r (per snapshot t)

    | Step | Formula | Code | What happens |
    |---|---|---|---|
    | **1** port sum, η_i | `η_r λ_r = c − Σ_{i≠r} η_i λ_i`, with `p_i = −η_i p0` | `_add_links` `:1059` `eta = {i: -p[i]/p0}`; loop `for r in ports` | η is computed from the dispatch, so η_0 = −1 and time-varying η come out automatically. Each output port r is its own supplier. |
    | **2** bound duals | `− (μ^upper + μ^lower)/w` | `_add_links` `:1063` `bound`; `_add_generators` `:1110` | μ is read from `links_t`/`generators_t` and divided by `tr.w` (objective weighting). |
    | **3** global constraint `co2_limit-AT` | `− μ_AT c_AT`, with `c_AT = η_k` of the `co2 atmosphere` port | `_add_links` `:1068–1075` `nat` | Only `AT…` Links without shipping/aviation. GC name → country comes from `national_co2`. |
    | **3** other GCs (EAG, …) | `− Σ_{g≠AT} μ_g c_g` | not explicit; this is the residual in `PriceTracer.add` `:1013` | `res = λ_r − explained` |
    | **4** divide by η_r | `d^opex = c/η_r`, `d^rent = −(μ^u+μ^l)/(w η_r)`, `d^AT = nat/η_r` | `_add_links` `:1082` `direct = {…}` | Every direct term is divided by `er = eta[r]`. |
    | **4** sort ports i≠r | `term = −η_i λ_i / η_r` | `_add_links` `:1090–1101` | Sorted by the bus carrier at port i: |
    | | → I^CO2 | `_CO2_PORT` `:969` | `co2`, `process emissions` → *CO2 price (EU cap)*; `co2 stored` → *CO2 capture/storage value* |
    | | → I^out (η_i > 0) | `:1100` | *by-product credit* |
    | | → I^in (η_i < 0): `a_{s,u} = −η_u/η_r` | `:1099` `is_input`, `:1101` `upstream.append` | Not a direct term. Stored as an arc to bus u. |
    | **4** other components | Generator: `d = c + rent`, no a | `_add_generators` `:1106` | `marginal_cost` → *opex: primary fuel* |
    | | Store: `d = λ_r`, no a | `_add_storage` `:1134` | *storage (intertemporal)* |
    | | Line: `d = λ_r − λ_u`, `a = 1` | `_add_branches` `:1146` | *transmission congestion*, plus an arc with factor 1 |
    | Residual | `d^res = λ_r − Σd − Σ a λ_u` | `PriceTracer.add` `:1013–1015`; label from `_residual_cat` `:1048` | finite `e_sum_max` → *resource potential rent*; name `AT…` → *AT EAG*; otherwise *other constraints* |

    #### Step 5a: all suppliers of a bus

    | Formula | Code |
    |---|---|
    | `q_s` = supply into r (Link `−p_r`, Generator `p`, Line `−p0/−p1`) | `inj` argument of `tr.add`; only `inj > _EPS` is kept (`add`, start) |
    | `Σ_s q_s` | `np.add.at(self.W, …)` `:1001` |
    | `Σ_s q_s d^e_s` | `np.add.at(self.D, (t, r, K[e]), q·d)` `:1005` |
    | `Σ_s q_s a_{s,u}` | `self.arcs` (values `ww * f`) in `add` |
    | `D^e_r = Σ q d / Σ q` | `solve` `:1033` `D = self.D[t] * inv` |
    | `A_{r,u} = Σ q a / Σ q` | `solve` `:1032` `A = csr((vv * inv[rr], (rr, uu)))` |

    #### Step 5b: the chain

    | Formula | Code (`PriceTracer.solve` `:1019`) |
    |---|---|
    | `C_t = Σ_{k=0}^{K} A_t^k D_t` | `term = A @ term; acc += term` `:1037` |
    | stop when the step adds < 1e-10 | `tol=1e-10`, `depth=300` |
    | leaving out **1** keeps the elements apart | `D` is (bus × element); A multiplies only the bus axis |
    | `unattributed += λ − Σ_e C^e` | `:1041` |
    | one step only (`k = 0`) | returned as `direct` |

    `decompose_prices` `:1150` calls the `_add_*` functions in order and `solve`. It returns `traced` (C), `direct` (D) and `residuals` (`tr.checks`).

    #### Step 6: price variable

    | Formula | Code |
    |---|---|
    | `L`, `b(l)`: AT Loads of the carrier | `load_weighted_elements` `:1164`: `n.loads` by carrier and location; carrier from `INDUSTRY_LOADS` (run cell) |
    | `P^e = Σ_t Σ_l w_t p_{l,t} C^e_{b(l),t} / Σ w p` | `:1182` `cost = Σ_l C[bus_l] · w·p_l`, then `/ total_w` |
    | `P = Σ_e P^e` (D9) | `_d9_at` `:1200` with the same weights; check `:1215` `\|Σ P^e − D9\|` |

    #### Where code and text differ (to fix in the text or the code)
    1. **Step 3, national CO2:** the code also excludes shipping/aviation Links. The text only says "`AT…` links".
    2. **Step 3, AT EAG** (`μ_NZ(1−η)`): the text presents it as an explicit term. In the code it only appears through the residual and the `AT` name prefix.
    3. **Step 2 / capacity rent:** in the code μ_lower is in the same element. The text's table describes it only as capex/scarcity.
    4. **Step 4, sorting inputs:** the code uses `eta_i · sign(p0) < 0`, not only `η_i < 0`. This also covers Links that run backwards (p0 < 0). The text doesn't mention it.
    """)
    return


@app.cell
def _(np, pd, pypsa):
    import scipy.sparse as sp

    PRICE_ELEMENTS = [
        "opex: primary fuel/generation",
        "opex: conversion",
        "capacity rent (capex/scarcity)",
        "resource potential rent",
        "CO2 price (EU cap)",
        "CO2 national cap (AT)",
        "CO2 capture/storage value",
        "AT EAG constraints",
        "other constraints",
        "by-product credit",
        "transmission congestion",
        "storage (intertemporal)",
        "unattributed",
    ]
    _K = {c: i for i, c in enumerate(PRICE_ELEMENTS)}
    _CO2_PORT = {
        "co2": "CO2 price (EU cap)",
        "process emissions": "CO2 price (EU cap)",
        "co2 stored": "CO2 capture/storage value",
    }
    _EPS = 1e-6

    class PriceTracer:
        """Collect supply arcs per (snapshot, bus) and trace prices upstream."""

        def __init__(self, n: pypsa.Network) -> None:
            self.n = n
            self.buses = n.buses.index
            self.bi = pd.Series(np.arange(len(self.buses)), index=self.buses)
            self.T, self.B = len(n.snapshots), len(self.buses)
            self.lam = n.buses_t.marginal_price.reindex(columns=self.buses).fillna(0.0).to_numpy()
            self.w = n.snapshot_weightings.objective.to_numpy()[:, None]
            self.W = np.zeros((self.T, self.B))
            self.D = np.zeros((self.T, self.B, len(PRICE_ELEMENTS)))
            self.arcs = []
            self.checks = []

        def idx(self, names) -> np.ndarray:
            return self.bi.reindex(names).fillna(0).astype(int).to_numpy()

        def add(self, r, inj, direct, upstream, residual_cat, comp, carrier) -> None:
            """Register arcs (arrays (T, m)); the KKT residual goes to *residual_cat*."""
            inj = np.where(np.nan_to_num(inj) > _EPS, inj, 0.0)
            t = np.broadcast_to(np.arange(self.T)[:, None], inj.shape)
            r = np.broadcast_to(r, inj.shape)
            m = inj > 0
            tt, rr, ww = t[m], r[m], inj[m]
            np.add.at(self.W, (tt, rr), ww)
            explained = np.zeros(ww.shape)
            for cat, val in direct.items():
                v = np.broadcast_to(val, inj.shape)[m]
                np.add.at(self.D, (tt, rr, _K[cat]), ww * v)
                explained += v
            for u, f in upstream:
                u = np.broadcast_to(u, inj.shape)[m]
                f = np.broadcast_to(f, inj.shape)[m]
                keep = f != 0
                self.arcs.append((tt[keep], rr[keep], u[keep], (ww * f)[keep]))
                explained += f * self.lam[tt, u]
            res = self.lam[tt, rr] - explained
            rc = np.broadcast_to(np.asarray(residual_cat), inj.shape)[m]
            np.add.at(self.D, (tt, rr, np.array([_K[c] for c in rc], dtype=int)), ww * res)
            car = np.broadcast_to(np.asarray(carrier, dtype=object), inj.shape)[m]
            self.checks.append(pd.DataFrame({"comp": comp, "carrier": car, "w": ww, "res": res, "cat": rc}))

        def solve(self, depth: int = 300, tol: float = 1e-10) -> tuple[np.ndarray, np.ndarray]:
            """Return traced elements C and direct (one-step) elements, both (T, B, K).

            Truncated series C = Σ_k A^k D; the remainder (lossless loops, e.g.
            simultaneous charge/discharge) goes to "unattributed", so Σ C = λ.
            """
            tt, rr, uu, vv = (np.concatenate([a[j] for a in self.arcs]) for j in range(4))
            C = np.zeros_like(self.D)
            direct = np.zeros_like(self.D)
            for t in range(self.T):
                has = self.W[t] > 0
                inv = np.where(has, 1.0 / np.where(has, self.W[t], 1.0), 0.0)
                m = tt == t
                A = sp.csr_matrix((vv[m] * inv[rr[m]], (rr[m], uu[m])), shape=(self.B, self.B))
                D = self.D[t] * inv[:, None]
                direct[t] = D
                term, acc = D, D.copy()
                for _ in range(depth):
                    term = A @ term
                    acc += term
                    if np.abs(term).max() < tol:
                        break
                acc[:, _K["unattributed"]] += self.lam[t] - acc.sum(axis=1)
                C[t] = acc
            return C, direct

    def _ports(df: pd.DataFrame) -> list[int]:
        return sorted(int(c[3:]) for c in df.columns if c.startswith("bus") and c[3:].isdigit())

    def _residual_cat(names: pd.Index, shape, limited=None) -> np.ndarray:
        cat = np.where(names.str.startswith("AT"), "AT EAG constraints", "other constraints")
        if limited is not None:
            cat = np.where(limited, "resource potential rent", cat)
        return np.broadcast_to(cat, shape)

    def _add_links(tr: PriceTracer, national_co2: dict[str, str]) -> None:
        n, links = tr.n, tr.n.links
        ports = _ports(links)
        p = {i: n.links_t[f"p{i}"].reindex(columns=links.index).fillna(0.0).to_numpy() for i in ports}
        p0 = np.where(np.abs(p[0]) > 1e-9, p[0], np.nan)
        eta = {i: -p[i] / p0 for i in ports}
        bus = {i: links[f"bus{i}"].where(links[f"bus{i}"].isin(tr.buses), "").to_numpy() for i in ports}
        bcar = {i: pd.Series(bus[i]).map(n.buses.carrier).fillna("").to_numpy() for i in ports}
        lam = {i: np.where(bus[i] != "", tr.lam[:, tr.idx(bus[i])], 0.0) for i in ports}
        bound = -(
            n.links_t.mu_upper.reindex(columns=links.index).fillna(0.0)
            + n.links_t.mu_lower.reindex(columns=links.index).fillna(0.0)
        ).to_numpy() / tr.w
        gc = n.global_constraints.mu
        nat = np.zeros_like(p[0])
        for gname, ct in national_co2.items():
            if gname not in gc:
                continue
            # pypsa-de add_national_co2_budgets: Link-p × eff of co2-atmosphere ports
            sel = (links.index.str[:2] == ct) & ~links.carrier.str.contains("shipping|aviation")
            for i in ports:
                nat += np.where(sel & (bus[i] == "co2 atmosphere"), -gc[gname] * np.nan_to_num(eta[i]), 0.0)
        rescat = _residual_cat(links.index, p[0].shape)
        for r in ports:
            inj = np.where(bus[r] != "", -p[r], 0.0)
            if not (inj > _EPS).any():
                continue
            er = eta[r]
            direct = {
                "opex: conversion": links.marginal_cost.to_numpy() / er,
                "capacity rent (capex/scarcity)": bound / er,
                "CO2 national cap (AT)": nat / er,
                "CO2 price (EU cap)": 0.0,
                "CO2 capture/storage value": 0.0,
                "by-product credit": 0.0,
            }
            upstream = []
            for i in ports:
                if i == r:
                    continue
                ok = bus[i] != ""
                term = np.where(ok, -eta[i] * lam[i] / er, 0.0)
                for car, cat in _CO2_PORT.items():
                    direct[cat] = direct[cat] + np.where(ok & (bcar[i] == car), term, 0.0)
                energy = ok & ~np.isin(bcar[i], list(_CO2_PORT))
                is_input = energy & (eta[i] * np.sign(p0) < 0)
                direct["by-product credit"] = direct["by-product credit"] + np.where(energy & ~is_input, term, 0.0)
                upstream.append((tr.idx(bus[i]), np.where(is_input, -eta[i] / er, 0.0)))
            direct = {k: np.nan_to_num(v) for k, v in direct.items()}
            upstream = [(u, np.nan_to_num(f)) for u, f in upstream]
            tr.add(tr.idx(bus[r]), inj, direct, upstream, rescat, "Link", links.carrier.to_numpy())

    def _add_generators(tr: PriceTracer) -> None:
        n = tr.n
        g = n.generators[(n.generators.sign > 0) & n.generators.bus.isin(tr.buses)]
        p = n.generators_t.p.reindex(columns=g.index).fillna(0.0).to_numpy()
        bound = -(
            n.generators_t.mu_upper.reindex(columns=g.index).fillna(0.0)
            + n.generators_t.mu_lower.reindex(columns=g.index).fillna(0.0)
        ).to_numpy() / tr.w
        mc = n.get_switchable_as_dense("Generator", "marginal_cost")[g.index].to_numpy()
        limited = np.isfinite(g.e_sum_max.to_numpy()) if "e_sum_max" in g else None
        tr.add(
            tr.idx(g.bus),
            p,
            {"opex: primary fuel/generation": mc, "capacity rent (capex/scarcity)": bound},
            [],
            _residual_cat(g.index, p.shape, limited),
            "Generator",
            g.carrier.to_numpy(),
        )

    def _add_storage(tr: PriceTracer) -> None:
        n = tr.n
        for comp, df, pt in [("Store", n.stores, n.stores_t.p), ("StorageUnit", n.storage_units, n.storage_units_t.p)]:
            df = df[df.bus.isin(tr.buses)]
            if df.empty:
                continue
            p = pt.reindex(columns=df.index).fillna(0.0).to_numpy()
            b = tr.idx(df.bus)
            tr.add(b, p, {"storage (intertemporal)": tr.lam[:, b]}, [],
                   np.broadcast_to("unattributed", p.shape), comp, df.carrier.to_numpy())

    def _add_branches(tr: PriceTracer) -> None:
        n = tr.n
        for comp, df, dft in [("Line", n.lines, n.lines_t), ("Transformer", n.transformers, n.transformers_t)]:
            if df.empty:
                continue
            p0 = dft.p0.reindex(columns=df.index).fillna(0.0).to_numpy()
            p1 = dft.p1.reindex(columns=df.index).fillna(0.0).to_numpy()
            b0, b1 = tr.idx(df.bus0), tr.idx(df.bus1)
            for r, u, inj in [(b1, b0, -p1), (b0, b1, -p0)]:
                cong = tr.lam[:, r] - tr.lam[:, u]
                tr.add(r, inj, {"transmission congestion": cong}, [(u, np.ones_like(inj))],
                       np.broadcast_to("unattributed", inj.shape), comp, df.carrier.to_numpy())

    def decompose_prices(n: pypsa.Network, national_co2: dict[str, str] | None = None) -> dict[str, pd.DataFrame]:
        """Return traced and direct price elements [snapshot, bus] × PRICE_ELEMENTS, plus KKT residuals."""
        national_co2 = {"co2_limit-AT": "AT"} if national_co2 is None else national_co2
        with np.errstate(all="ignore"):
            tr = PriceTracer(n)
            _add_links(tr, national_co2)
            _add_generators(tr)
            _add_storage(tr)
            _add_branches(tr)
            C, direct = tr.solve()
        idx = pd.MultiIndex.from_product([n.snapshots, tr.buses], names=["snapshot", "bus"])
        frame = lambda a: pd.DataFrame(a.reshape(-1, len(PRICE_ELEMENTS)), index=idx, columns=PRICE_ELEMENTS)
        return {"traced": frame(C), "direct": frame(direct), "residuals": pd.concat(tr.checks, ignore_index=True)}

    def load_weighted_elements(
        n: pypsa.Network,
        elements: pd.DataFrame,
        carriers: dict[str, str],
        country: str = "AT",
        locations: list[str] | None = None,
    ) -> pd.DataFrame:
        """Load-weighted (D9) price elements per variable for one country, or exactly the given *locations*."""
        w = n.snapshot_weightings.objective
        loc = n.loads.bus.map(n.buses.location)
        in_region = loc.isin(locations) if locations is not None else loc.str.startswith(country)
        rows = {}
        for var, car in carriers.items():
            loads = n.loads[(n.loads.carrier == car) & in_region]
            p = n.loads_t.p[loads.index].mul(w, axis=0)
            total_w = p.to_numpy().sum()
            if loads.empty or total_w <= 0:
                continue
            cost = sum(elements.xs(b, level="bus").mul(p[l], axis=0).sum() for l, b in loads.bus.items())
            rows[var] = cost / total_w
        return pd.DataFrame(rows).T

    return PRICE_ELEMENTS, decompose_prices, load_weighted_elements


@app.cell(hide_code=True)
def _(decompose_prices, load_weighted_elements, network, np, pd):
    INDUSTRY_LOADS = {
        "Electricity": "industry electricity",
        "Gases": "gas for industry",
        "Hydrogen": "H2 for industry",
        "Solids|Biomass": "solid biomass for industry",
        "Solids|Coal": "coal for industry",
        "Liquids|Oil": "naphtha for industry",
    }

    def _d9_at(n, carrier: str) -> float:
        """Load-weighted bus price λ over the AT Loads of *carrier* (D9, same weights as the elements)."""
        loads = n.loads[(n.loads.carrier == carrier) & n.loads.bus.map(n.buses.location).str.startswith("AT")]
        p = n.loads_t.p[loads.index].mul(n.snapshot_weightings.objective, axis=0)
        lam = n.buses_t.marginal_price[loads.bus].set_axis(loads.index, axis=1)
        return (p * lam).to_numpy().sum() / p.to_numpy().sum() if p.to_numpy().sum() > 0 else np.nan

    price_decomposition = decompose_prices(network)
    traced_elements = load_weighted_elements(network, price_decomposition["traced"], INDUSTRY_LOADS).rename_axis("variable")
    traced_elements["D9 price"] = pd.Series({v: _d9_at(network, c) for v, c in INDUSTRY_LOADS.items()})
    return INDUSTRY_LOADS, price_decomposition, traced_elements


@app.cell(hide_code=True, expand_output=True)
def _(NETWORK_YEAR, PRICE_ELEMENTS, mo, traced_elements):
    _check = (traced_elements[PRICE_ELEMENTS].sum(axis=1) - traced_elements["D9 price"]).abs().max()
    mo.vstack([
        mo.md(f"""
    ### Full-chain price elements, AT, {NETWORK_YEAR}, EUR_2020/MWh

    Load-weighted over all AT industry Loads and snapshots. Check: the largest
    |Σ elements − D9 price| is **{_check:.1e}** EUR/MWh.
    """),
        traced_elements.round(2).T,
    ])
    return


@app.cell(hide_code=True)
def _(PRICE_ELEMENTS, pd, traced_elements):
    PRICE_BUCKETS = {
        "opex": ["opex: primary fuel/generation", "opex: conversion"],
        "capex / capacity rent": ["capacity rent (capex/scarcity)"],
        "resource potential rent": ["resource potential rent"],
        "CO2 EU cap": ["CO2 price (EU cap)"],
        "CO2 national cap AT": ["CO2 national cap (AT)"],
        "CO2 capture/storage": ["CO2 capture/storage value"],
        "AT EAG constraints": ["AT EAG constraints"],
        "storage (intertemporal)": ["storage (intertemporal)"],
        "other": ["other constraints", "by-product credit", "transmission congestion", "unattributed"],
    }
    assert sorted(sum(PRICE_BUCKETS.values(), [])) == sorted(PRICE_ELEMENTS)
    price_buckets = pd.DataFrame(
        {b: traced_elements[cols].sum(axis=1) for b, cols in PRICE_BUCKETS.items()}
    ).assign(**{"D9 price": traced_elements["D9 price"]})
    price_buckets.round(1)
    return PRICE_BUCKETS, price_buckets


@app.cell(hide_code=True)
def _(NETWORK_YEAR, pd, plt, price_buckets):
    def plot_price_buckets(df: pd.DataFrame, title: str) -> plt.Figure:
        """Stacked price buckets per row (positive up, negative down) with the D9 price as marker."""
        # categorical slots 1–8 (validated palette, light mode); "other" in neutral gray
        colors = dict(zip(df.columns[:-1], [
            "#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647", "#9c9c9c",
        ]))
        fig, ax = plt.subplots(figsize=(10, 4.8))
        x = range(len(df))
        pos = df.iloc[:, :-1].clip(lower=0).cumsum(axis=1).shift(axis=1, fill_value=0)
        neg = df.iloc[:, :-1].clip(upper=0).cumsum(axis=1).shift(axis=1, fill_value=0)
        for b in colors:
            v = df[b]
            ax.bar(x, v, 0.6, bottom=pos[b].where(v >= 0, neg[b]), color=colors[b],
                   edgecolor="white", linewidth=1, label=b)
        ax.scatter(x, df["D9 price"], marker="D", s=40, color="#1a1a1a", zorder=3, label="D9 price (total)")
        ax.axhline(0, color="#9c9c9c", linewidth=0.8)
        ax.set_xticks(list(x), df.index, rotation=45, ha="right")
        ax.set_ylabel("EUR_2020/MWh")
        ax.grid(axis="y", color="#e6e6e6", linewidth=0.6)
        ax.set_axisbelow(True)
        ax.spines[["top", "right"]].set_visible(False)
        ax.legend(loc="upper center", ncol=5, frameon=False, fontsize=8, bbox_to_anchor=(0.5, -0.35))
        ax.set_title(title)
        fig.tight_layout()
        return fig

    plot_price_buckets(price_buckets, f"Price elements of Price|Final Energy|Industry|… (AT, {NETWORK_YEAR})")
    return (plot_price_buckets,)


@app.cell(hide_code=True)
def _(INDUSTRY_LOADS, mo):
    region_variable = mo.ui.dropdown(options=list(INDUSTRY_LOADS), value="Electricity", label="Industry variable")
    mo.vstack([
        mo.md("""
    ### Regional comparison of the price elements

    Same traced decomposition and load weighting as above, for one industry variable to be choosen, per
    AT location and for DE, IT, FR, PL (load-weighted over all of the country's locations).
    "CO2 national cap (AT)" and "AT EAG constraints" are AT-specific: outside AT they only
    appear where AT prices are traced into the region; binding constraints of other countries (DE)
    are counted to "other constraints".
    """),
        region_variable,
    ])
    return (region_variable,)


@app.cell(hide_code=True)
def _(
    INDUSTRY_LOADS,
    PRICE_BUCKETS,
    PRICE_ELEMENTS,
    load_weighted_elements,
    network,
    pd,
    price_decomposition,
):
    _loc = network.loads.bus.map(network.buses.location)
    _at = sorted(l for l in _loc.unique() if l.startswith("AT"))
    REGIONS = {l: [l] for l in _at} | {c: sorted(l for l in _loc.unique() if l.startswith(c)) for c in ["DE", "IT", "FR", "PL"]}

    def _d9(locations: list[str], carrier: str) -> float:
        """Load-weighted bus price λ over the *carrier* Loads at *locations*."""
        loads = network.loads[(network.loads.carrier == carrier) & _loc.isin(locations)]
        p = network.loads_t.p[loads.index].mul(network.snapshot_weightings.objective, axis=0)
        lam = network.buses_t.marginal_price[loads.bus].set_axis(loads.index, axis=1)
        return (p * lam).to_numpy().sum() / p.to_numpy().sum() if p.to_numpy().sum() > 0 else float("nan")

    _rows = {}
    for _region, _locs in REGIONS.items():
        _el = load_weighted_elements(network, price_decomposition["traced"], INDUSTRY_LOADS, locations=_locs)
        _el["D9 price"] = pd.Series({v: _d9(_locs, c) for v, c in INDUSTRY_LOADS.items()})
        _rows[_region] = _el
    regional_elements = pd.concat(_rows, names=["region", "variable"])
    regional_buckets = pd.DataFrame(
        {b: regional_elements[cols].sum(axis=1) for b, cols in PRICE_BUCKETS.items()}
    ).assign(**{"D9 price": regional_elements["D9 price"]})
    regional_check = (regional_elements[PRICE_ELEMENTS].sum(axis=1) - regional_elements["D9 price"]).abs().max()
    return regional_buckets, regional_check


@app.cell(hide_code=True, expand_output=True)
def _(
    NETWORK_YEAR,
    mo,
    plot_price_buckets,
    region_variable,
    regional_buckets,
    regional_check,
):
    _df = regional_buckets.xs(region_variable.value, level="variable")
    mo.vstack([
        plot_price_buckets(_df, f"Price elements of Price|Final Energy|Industry|{region_variable.value} by region ({NETWORK_YEAR})"),
        mo.md(f"Check: the largest |Σ elements − D9 price| over all regions and variables is **{regional_check:.1e}** EUR/MWh."),
        _df.round(2).T,
    ])
    return


@app.cell
def _():
    return


if __name__ == "__main__":
    app.run()
