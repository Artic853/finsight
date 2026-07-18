"""Generate a 50+ document synthetic filings corpus (TXT + PDF).

Creates varied earnings releases across sectors/quarters so retrieval can be
evaluated at realistic scale. A handful are rendered as real PDFs (via fpdf2,
if installed) to exercise the pypdf ingestion path.

Run:  python scripts/generate_corpus.py [--count 50] [--out data/generated_corpus]
"""

import argparse
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

SECTORS = {
    "bank": {
        "names": ["Meridian Bank", "Cascade Bancorp", "Northline Bank", "Vertex Bank",
                  "Harborstone Bank", "Crestwall Bank", "Pinebridge Bank", "Suryoday Bank",
                  "Kalinga Bank", "Westgate Bank"],
        "template": """{name} — {quarter} Earnings Release
Ticker: {ticker}
Sector: Banking

Headline Results

{name} reported net profit of Rs {profit:,} crore for {quarter}, {updown} {growth:.1f}% year-on-year. Net interest income came in at Rs {nii:,} crore, a change of {nii_growth:.1f}% over the prior year. Net interest margin (NIM) stood at {nim:.2f}%, compared with {nim_prev:.2f}% in the preceding quarter, reflecting {nim_reason}.

Balance Sheet

Gross advances grew {loan_growth:.1f}% year-on-year to Rs {advances:.1f} lakh crore, led by {loan_leader}. Deposits rose {dep_growth:.1f}% with the CASA ratio at {casa:.1f}%. Capital adequacy under Basel III stood at {crar:.1f}% with CET-1 at {cet1:.1f}%.

Asset Quality

Gross NPA was {gnpa:.2f}% of advances and net NPA {nnpa:.2f}%. Provision coverage ratio stood at {pcr:.1f}%. Fresh slippages of Rs {slippages:,} crore were concentrated in {slippage_area}. Credit cost was {credit_cost:.2f}% annualised.

Guidance and Risks

Management guided FY loan growth of {guide_lo}%–{guide_hi}% and NIM in the {nim_lo:.1f}%–{nim_hi:.1f}% band. Key risks flagged: {risk1}, {risk2}, and {risk3}.""",
    },
    "it": {
        "names": ["Quantara Systems", "Silverleaf Tech", "Novacore Solutions", "Bridgepoint Digital",
                  "Aurelia Infotech", "Datamark Global", "Cobaltware", "Zenithsoft",
                  "Kernelworks", "Optiver Digital"],
        "template": """{name} — {quarter} Earnings Report
Ticker: {ticker}
Sector: IT Services

Financial Highlights

{name} reported quarterly revenue of ${revenue:.2f} billion, {updown} {growth:.1f}% year-over-year in constant currency. Diluted EPS was ${eps:.2f}. Operating margin was {opm:.1f}%, {margin_dir} {margin_bps} basis points sequentially on {margin_reason}. Free cash flow was ${fcf:.1f} billion, {fcf_conv}% of net income.

Segments and Deals

Cloud and infrastructure revenue grew {cloud_growth:.1f}% year-over-year; the AI and data unit grew {ai_growth:.1f}% and now contributes {ai_share}% of revenue. Total contract value of new bookings was ${tcv:.1f} billion, a book-to-bill of {btb:.2f}. The company signed {big_deals} deals above $100 million.

People

Headcount stood at {headcount:,}, with trailing-twelve-month attrition at {attrition:.1f}% and utilisation of {util:.1f}%.

Guidance and Risks

Management guided revenue growth of {guide_lo}%–{guide_hi}% and operating margin of {opm_lo}%–{opm_hi}% for the fiscal year. Risks cited: {risk1}, {risk2}, and {risk3}.""",
    },
    "pharma": {
        "names": ["Helixia Pharma", "Stellar Biosciences", "Medvale Labs", "Curanova Health",
                  "Arogya Lifesciences", "Trident Pharma", "Biocrest Labs", "Verdant Remedies",
                  "Panacea Biotech", "Orchid Therapeutics"],
        "template": """{name} — {quarter} Results
Ticker: {ticker}
Sector: Pharmaceuticals

Overview

{name} posted revenue of Rs {revenue_cr:,} crore for {quarter}, {updown} {growth:.1f}% year-on-year, with EBITDA margin of {ebitda:.1f}%. US generics revenue was ${us_rev} million, {us_dir} {us_growth:.1f}% on {us_reason}. Domestic formulations grew {dom_growth:.1f}%, ahead of market growth of {mkt_growth:.1f}%.

R&D and Pipeline

R&D spend was {rnd:.1f}% of sales. The company filed {andas} ANDAs during the quarter and received {approvals} approvals, including {notable}. The specialty pipeline advanced with {pipeline_note}.

Regulatory

The {plant} facility completed a regulatory inspection with {inspection_outcome}. Management noted remediation at the {plant2} site is {remediation_status}.

Outlook

Management expects {guide_note}, with gross margin in the {gm_lo}%–{gm_hi}% range. Risks: {risk1}, {risk2}, and {risk3}.""",
    },
    "energy": {
        "names": ["Voltamp Energy", "Suncrest Power", "Gridline Utilities", "Petronova Resources",
                  "Windward Renewables", "Thermacore Power", "Deltagrid Energy", "Solaris Infra",
                  "Hydrastone Power", "Embergen Fuels"],
        "template": """{name} — {quarter} Performance Review
Ticker: {ticker}
Sector: Energy & Utilities

Operating Performance

{name} reported revenue of Rs {revenue_cr:,} crore, {updown} {growth:.1f}% year-on-year, with EBITDA of Rs {ebitda_cr:,} crore. Generation volume was {gen_twh:.1f} TWh at a plant load factor of {plf:.1f}%. Renewable capacity stood at {re_cap:.1f} GW, {re_add} MW added during the quarter.

Financials

Net debt to EBITDA was {nd_ebitda:.1f}x. Average realisation was Rs {realisation:.2f} per unit against a fuel cost of Rs {fuel:.2f} per unit. Receivable days improved to {rec_days} from {rec_days_prev}.

Projects and Capex

Capex for the quarter was Rs {capex:,} crore, directed at {capex_area}. The {project} project is {project_status}, with commissioning expected in {commission}.

Outlook

Management guided capacity addition of {guide_gw:.1f} GW over the next fiscal year and flagged {risk1}, {risk2}, and {risk3} as key monitorables.""",
    },
}

QUARTERS = ["Q1 FY2025", "Q2 FY2025", "Q3 FY2025", "Q4 FY2025", "Q1 FY2026", "Q2 FY2026"]

RISKS = {
    "bank": ["deposit repricing pressure", "unsecured retail stress", "microfinance slippages",
             "slower corporate capex", "regulatory tightening on risk weights", "margin compression"],
    "it": ["cautious discretionary spend", "elongated deal cycles", "wage inflation",
           "currency volatility", "pricing pressure in commoditised deals", "European macro softness"],
    "pharma": ["US price erosion", "regulatory inspection outcomes", "API cost inflation",
               "pipeline concentration", "litigation on key products", "currency headwinds"],
    "energy": ["fuel cost volatility", "merchant tariff softness", "receivable delays from discoms",
               "execution delays in renewables", "interest rate pressure on leverage", "monsoon variability"],
}


def _ticker(name: str, used: set) -> str:
    base = "".join(w[0] for w in name.upper().split())[:3]
    cand, i = base, 1
    while cand in used:
        cand = f"{base}{i}"
        i += 1
    used.add(cand)
    return cand


def generate(count: int, out_dir: Path, seed: int = 7) -> list[Path]:
    rng = random.Random(seed)
    out_dir.mkdir(parents=True, exist_ok=True)
    used_tickers: set = set()
    paths = []
    combos = [(s, n, q) for s, cfg in SECTORS.items() for n in cfg["names"] for q in QUARTERS]
    rng.shuffle(combos)

    for sector, name, quarter in combos[:count]:
        cfg = SECTORS[sector]
        r = rng
        risks = r.sample(RISKS[sector], 3)
        common = dict(
            name=name, quarter=quarter, ticker=_ticker(name, used_tickers),
            updown=r.choice(["up", "down"]), growth=r.uniform(2, 24),
            risk1=risks[0], risk2=risks[1], risk3=risks[2],
        )
        if sector == "bank":
            fields = dict(
                profit=r.randint(800, 22000), nii=r.randint(2500, 45000),
                nii_growth=r.uniform(4, 18), nim=r.uniform(2.8, 4.6), nim_prev=r.uniform(2.8, 4.6),
                nim_reason=r.choice(["a rise in the cost of deposits", "improved loan mix",
                                     "completion of deposit repricing"]),
                loan_growth=r.uniform(8, 20), advances=r.uniform(1.5, 40),
                loan_leader=r.choice(["retail mortgages", "SME lending", "vehicle finance", "corporate credit"]),
                dep_growth=r.uniform(7, 18), casa=r.uniform(33, 46),
                crar=r.uniform(14, 19), cet1=r.uniform(11, 16),
                gnpa=r.uniform(0.7, 3.5), nnpa=r.uniform(0.15, 1.0), pcr=r.uniform(70, 92),
                slippages=r.randint(600, 9000),
                slippage_area=r.choice(["unsecured retail", "microfinance", "mid-corporate", "agriculture"]),
                credit_cost=r.uniform(0.3, 1.2),
                guide_lo=r.randint(10, 14), guide_hi=r.randint(15, 19),
                nim_lo=r.uniform(2.9, 3.8), nim_hi=r.uniform(3.9, 4.5),
            )
        elif sector == "it":
            fields = dict(
                revenue=r.uniform(1.2, 12), eps=r.uniform(0.6, 2.4), opm=r.uniform(16, 26),
                margin_dir=r.choice(["expanding", "contracting"]), margin_bps=r.randint(20, 140),
                margin_reason=r.choice(["improved utilisation", "pricing discipline",
                                        "pyramid rationalisation", "currency tailwinds"]),
                fcf=r.uniform(0.4, 3.2), fcf_conv=r.randint(85, 125),
                cloud_growth=r.uniform(6, 18), ai_growth=r.uniform(20, 60), ai_share=r.randint(4, 14),
                tcv=r.uniform(2, 15), btb=r.uniform(0.9, 1.6), big_deals=r.randint(4, 30),
                headcount=r.randint(40_000, 350_000), attrition=r.uniform(10, 18), util=r.uniform(80, 88),
                guide_lo=r.randint(3, 7), guide_hi=r.randint(8, 12),
                opm_lo=r.randint(18, 21), opm_hi=r.randint(22, 25),
            )
        elif sector == "pharma":
            fields = dict(
                revenue_cr=r.randint(1200, 14000), ebitda=r.uniform(18, 30),
                us_rev=r.randint(120, 900), us_dir=r.choice(["up", "down"]), us_growth=r.uniform(1, 20),
                us_reason=r.choice(["new launches", "price erosion in base portfolio", "market share gains"]),
                dom_growth=r.uniform(6, 16), mkt_growth=r.uniform(5, 10),
                rnd=r.uniform(5, 11), andas=r.randint(1, 9), approvals=r.randint(0, 6),
                notable=r.choice(["a complex injectable", "a respiratory product", "an oncology generic"]),
                pipeline_note=r.choice(["two assets entering Phase 3", "a biosimilar filing in Europe",
                                        "positive interim data in dermatology"]),
                plant=r.choice(["Vizag", "Baddi", "Goa", "Indore"]),
                inspection_outcome=r.choice(["zero observations", "three procedural observations",
                                             "a voluntary action indicated status"]),
                plant2=r.choice(["Halol", "Roorkee", "Nashik"]),
                remediation_status=r.choice(["on track", "awaiting reinspection", "substantially complete"]),
                guide_note=r.choice(["double-digit revenue growth", "high-single-digit growth",
                                     "margin expansion of 100 bps"]),
                gm_lo=r.randint(54, 60), gm_hi=r.randint(61, 68),
            )
        else:
            fields = dict(
                revenue_cr=r.randint(2500, 30000), ebitda_cr=r.randint(700, 9000),
                gen_twh=r.uniform(4, 30), plf=r.uniform(55, 92),
                re_cap=r.uniform(1, 15), re_add=r.randint(50, 900),
                nd_ebitda=r.uniform(1.5, 4.5), realisation=r.uniform(3.5, 7.5), fuel=r.uniform(1.8, 4.2),
                rec_days=r.randint(45, 120), rec_days_prev=r.randint(60, 150),
                capex=r.randint(500, 8000),
                capex_area=r.choice(["solar capacity", "transmission strengthening",
                                     "flue gas desulphurisation", "pumped storage"]),
                project=r.choice(["Khavda solar", "coastal wind", "grid battery", "green hydrogen pilot"]),
                project_status=r.choice(["ahead of schedule", "on schedule", "delayed by land acquisition"]),
                commission=r.choice(["Q3 FY2027", "Q1 FY2028", "H2 FY2027"]),
                guide_gw=r.uniform(0.5, 4),
            )
        text = cfg["template"].format(**common, **fields)
        fname = f"{common['ticker'].lower()}_{quarter.replace(' ', '_').lower()}"
        paths.append(_write(out_dir, fname, text, as_pdf=len(paths) < 5))
    return paths


def _write(out_dir: Path, stem: str, text: str, as_pdf: bool) -> Path:
    if as_pdf:
        try:
            from fpdf import FPDF

            pdf = FPDF()
            pdf.set_auto_page_break(auto=True, margin=15)
            pdf.add_page()
            pdf.set_font("Helvetica", size=11)
            for line in text.split("\n"):
                pdf.multi_cell(0, 6, line.encode("latin-1", "replace").decode("latin-1"),
                               new_x="LMARGIN", new_y="NEXT")
            path = out_dir / f"{stem}.pdf"
            pdf.output(str(path))
            return path
        except ImportError:
            pass  # fpdf2 not installed — fall back to txt
    path = out_dir / f"{stem}.txt"
    path.write_text(text, encoding="utf-8")
    return path


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", type=int, default=50)
    ap.add_argument("--out", default="data/generated_corpus")
    args = ap.parse_args()
    files = generate(args.count, Path(args.out))
    pdfs = sum(1 for f in files if f.suffix == ".pdf")
    print(f"Generated {len(files)} filings ({pdfs} PDF, {len(files) - pdfs} TXT) in {args.out}")
