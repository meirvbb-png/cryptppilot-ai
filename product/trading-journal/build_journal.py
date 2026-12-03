"""Builds 'Smart Trading Journal' — an .xlsx product for Gumroad. Works in Excel, Google Sheets and LibreOffice.
Three sheets: Dashboard (auto stats + charts), Trades (you fill, formulas compute R/P&L), Settings (dropdown lists).
Everything calculates with spreadsheet formulas, so it keeps working after the buyer edits it. No macros."""
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side, NamedStyle
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.formatting.rule import CellIsRule, ColorScaleRule
from openpyxl.chart import LineChart, BarChart, PieChart, Reference
from openpyxl.utils import get_column_letter

BG = "0B0F17"; CARD = "131A26"; LINE = "243044"; TEXT = "E6EDF6"; MUTED = "8A98AD"
GREEN = "22C55E"; RED = "EF4444"; BLUE = "3B82F6"; AMBER = "F59E0B"; ACCENT = "FF8A1F"
NROWS = 500                                               # ready-to-fill trade rows

thin = Side(style="thin", color=LINE)
border = Border(left=thin, right=thin, top=thin, bottom=thin)
wb = openpyxl.Workbook()


def fill(hexv):
    return PatternFill("solid", fgColor=hexv)


def style_sheet(ws):
    ws.sheet_view.showGridLines = False
    ws.sheet_properties.tabColor = ACCENT


# ----------------------------------------------------------------- Settings sheet (dropdown sources)
st = wb.active; st.title = "Settings"; style_sheet(st)
st["A1"] = "Settings — edit these lists; they fill the dropdowns in Trades"; st["A1"].font = Font(bold=True, size=13, color=TEXT)
lists = {
    "A": ("Markets", ["Crypto", "Stocks", "Forex", "Futures", "Options"]),
    "B": ("Direction", ["Long", "Short"]),
    "C": ("Setups", ["Breakout", "Pullback", "Trend", "Reversal", "Range", "News", "Scalp", "Swing", "Other"]),
    "D": ("Result", ["Win", "Loss", "Break-even", "Open"]),
    "E": ("Emotions", ["Calm", "Confident", "FOMO", "Revenge", "Fear", "Greed", "Bored", "Disciplined"]),
    "F": ("Mistakes", ["None", "No stop", "Moved stop", "Oversized", "Chased entry", "Too early", "Too late", "Broke plan"]),
    "G": ("Sessions", ["Asia", "London", "New York", "Overnight"]),
}
for col, (name, vals) in lists.items():
    c = st[f"{col}2"]; c.value = name; c.font = Font(bold=True, color=ACCENT); c.fill = fill(CARD)
    for i, v in enumerate(vals):
        st[f"{col}{3+i}"] = v
    st.column_dimensions[col].width = 15
st.sheet_state = "visible"


# ----------------------------------------------------------------- Trades sheet
tr = wb.create_sheet("Trades"); style_sheet(tr); tr.sheet_properties.tabColor = BLUE
cols = [("#", 5), ("Date", 12), ("Market", 10), ("Symbol", 12), ("Direction", 10), ("Setup", 12), ("Session", 10),
        ("Entry", 11), ("Stop", 11), ("Target", 11), ("Exit", 11), ("Size (units)", 12), ("Risk $", 10),
        ("Fees $", 9), ("Net P&L $", 12), ("R multiple", 11), ("Return %", 10), ("Result", 11),
        ("Emotion", 11), ("Mistake", 12), ("Notes", 40)]
tr["A1"] = "TRADES — fill the white columns; grey columns calculate themselves"
tr["A1"].font = Font(bold=True, size=13, color=ACCENT)
tr.merge_cells("A1:U1")
head = 3
auto = {"Risk $", "Net P&L $", "R multiple", "Return %", "Result"}      # computed columns (greyed)
for j, (name, w) in enumerate(cols):
    c = tr.cell(head, j + 1, name)
    c.font = Font(bold=True, color=("0B0F17" if name in auto else TEXT), size=10)
    c.fill = fill(ACCENT if name in auto else CARD)
    c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    c.border = border
    tr.column_dimensions[get_column_letter(j + 1)].width = w
tr.freeze_panes = "A4"
tr.row_dimensions[head].height = 30

# dropdowns
dv_src = {"Market": "A", "Direction": "B", "Setup": "C", "Session": "G", "Emotion": "E", "Mistake": "F"}
colmap = {name: get_column_letter(i + 1) for i, (name, _) in enumerate(cols)}
for field, scol in dv_src.items():
    n = len(lists[scol][1])
    dv = DataValidation(type="list", formula1=f"=Settings!${scol}$3:${scol}${2+n}", allow_blank=True)
    tr.add_data_validation(dv); L = colmap[field]
    dv.add(f"{L}{head+1}:{L}{head+NROWS}")

for r in range(head + 1, head + NROWS + 1):
    e, sl, tp, ex, sz, fee = (f"{colmap[k]}{r}" for k in ("Entry", "Stop", "Target", "Exit", "Size (units)", "Fees $"))
    d = colmap["Direction"] + str(r)
    tr[f'{colmap["#"]}{r}'] = r - head
    tr[f'{colmap["Risk $"]}{r}'] = f'=IF(AND(ISNUMBER({e}),ISNUMBER({sl}),ISNUMBER({sz})),ABS({e}-{sl})*{sz},"")'
    pnl = f'=IF(AND(ISNUMBER({e}),ISNUMBER({ex}),ISNUMBER({sz})),(IF({d}="Short",-1,1)*({ex}-{e})*{sz})-IF(ISNUMBER({fee}),{fee},0),"")'
    tr[f'{colmap["Net P&L $"]}{r}'] = pnl
    pl = colmap["Net P&L $"] + str(r); rk = colmap["Risk $"] + str(r)
    tr[f'{colmap["R multiple"]}{r}'] = f'=IF(AND(ISNUMBER({pl}),ISNUMBER({rk}),{rk}>0),{pl}/{rk},"")'
    tr[f'{colmap["Return %"]}{r}'] = f'=IF(AND(ISNUMBER({pl}),ISNUMBER({e}),ISNUMBER({sz}),{e}*{sz}<>0),{pl}/({e}*{sz}),"")'
    tr[f'{colmap["Result"]}{r}'] = f'=IF(NOT(ISNUMBER({ex})),"Open",IF(ISNUMBER({pl}),IF({pl}>0,"Win",IF({pl}<0,"Loss","Break-even")),""))'
    for name in ("Risk $", "Net P&L $", "R multiple", "Return %", "Result"):
        tr[f"{colmap[name]}{r}"].fill = fill("0F1520")
    for j in range(len(cols)):
        cc = tr.cell(r, j + 1); cc.border = border; cc.font = Font(color=TEXT, size=10)
        if cols[j][0] not in auto:
            cc.fill = fill("0B0F17")                      # input cells: dark bg, readable light text
        if cols[j][0] in ("Entry", "Stop", "Target", "Exit"):
            cc.number_format = "#,##0.######"
        if cols[j][0] in ("Risk $", "Fees $", "Net P&L $"):
            cc.number_format = "$#,##0.00"
        if cols[j][0] == "Return %":
            cc.number_format = "0.0%"
        if cols[j][0] == "R multiple":
            cc.number_format = "0.00"
pl_range = f'{colmap["Net P&L $"]}{head+1}:{colmap["Net P&L $"]}{head+NROWS}'
r_range = f'{colmap["R multiple"]}{head+1}:{colmap["R multiple"]}{head+NROWS}'
for rng in (pl_range, r_range):
    tr.conditional_formatting.add(rng, CellIsRule(operator="greaterThan", formula=["0"], font=Font(color=GREEN, bold=True)))
    tr.conditional_formatting.add(rng, CellIsRule(operator="lessThan", formula=["0"], font=Font(color=RED, bold=True)))


# ----------------------------------------------------------------- Dashboard
db = wb.create_sheet("Dashboard", 0); style_sheet(db); db.sheet_properties.tabColor = ACCENT
for col in range(1, 12):
    db.column_dimensions[get_column_letter(col)].width = 14
db["B2"] = "SMART TRADING JOURNAL"; db["B2"].font = Font(bold=True, size=20, color=ACCENT)
db["B3"] = "Your edge, measured. Fill the Trades tab — every number here updates itself."
db["B3"].font = Font(color=MUTED, size=11)
RES = f'Trades!{colmap["Result"]}{head+1}:{colmap["Result"]}{head+NROWS}'
PLc = f'Trades!{pl_range}'; Rc = f'Trades!{r_range}'
RET = f'Trades!{colmap["Return %"]}{head+1}:{colmap["Return %"]}{head+NROWS}'
SET = f'Trades!{colmap["Setup"]}{head+1}:{colmap["Setup"]}{head+NROWS}'
EMO = f'Trades!{colmap["Emotion"]}{head+1}:{colmap["Emotion"]}{head+NROWS}'

kpis = [
    ("Closed trades", f'=COUNTIF({RES},"Win")+COUNTIF({RES},"Loss")+COUNTIF({RES},"Break-even")', "0", BLUE),
    ("Win rate", f'=IFERROR((COUNTIF({RES},"Win"))/(COUNTIF({RES},"Win")+COUNTIF({RES},"Loss")),0)', "0.0%", GREEN),
    ("Net P&L", f'=SUM({PLc})', "$#,##0.00", GREEN),
    ("Total R", f'=SUM({Rc})', "0.00", AMBER),
    ("Avg win", f'=IFERROR(AVERAGEIF({PLc},">0"),0)', "$#,##0.00", GREEN),
    ("Avg loss", f'=IFERROR(AVERAGEIF({PLc},"<0"),0)', "$#,##0.00", RED),
    ("Profit factor", f'=IFERROR(SUMIF({PLc},">0")/-SUMIF({PLc},"<0"),0)', "0.00", BLUE),
    ("Expectancy / trade (R)", f'=IFERROR(AVERAGE({Rc}),0)', "0.00", AMBER),
]
r0 = 5
for i, (label, formula, fmt, color) in enumerate(kpis):
    row = r0 + (i // 4) * 3; col = 2 + (i % 4) * 2
    lc = db.cell(row, col, label); lc.font = Font(color=MUTED, size=9); lc.fill = fill(CARD)
    db.cell(row, col + 1).fill = fill(CARD)
    vc = db.cell(row + 1, col); vc.value = formula; vc.number_format = fmt; vc.font = Font(bold=True, size=16, color=color); vc.fill = fill(CARD)
    db.cell(row + 1, col + 1).fill = fill(CARD)
    for rr in (row, row + 1):
        for cc in (col, col + 1):
            db.cell(rr, cc).border = border

# helper table for equity curve + setup stats (below the fold)
h = 40
db.cell(h, 1, "Equity curve (running Net P&L)").font = Font(bold=True, color=ACCENT)
db.cell(h + 1, 1, "Trade #"); db.cell(h + 1, 2, "Cumulative P&L")
for k in range(1, 121):                                   # first 120 closed trades
    rrow = head + k
    db.cell(h + 1 + k, 1, k)
    db.cell(h + 1 + k, 2, f'=IF(ISNUMBER(Trades!{colmap["Net P&L $"]}{rrow}),SUM(Trades!${colmap["Net P&L $"]}${head+1}:{colmap["Net P&L $"]}{rrow}),NA())')
    db.cell(h + 1 + k, 2).number_format = "$#,##0"
eq = LineChart(); eq.title = "Equity curve"; eq.height = 7; eq.width = 16; eq.style = 2
data = Reference(db, min_col=2, min_row=h + 1, max_row=h + 121)
eq.add_data(data, titles_from_data=True); eq.x_axis.delete = eq.y_axis.delete = False
db.add_chart(eq, "B14")

# setup win-rate table + chart
sh = 40; sc = 5
db.cell(sh, sc, "By setup").font = Font(bold=True, color=ACCENT)
db.cell(sh + 1, sc, "Setup"); db.cell(sh + 1, sc + 1, "Trades"); db.cell(sh + 1, sc + 2, "Total R")
for i, s in enumerate(lists["C"][1]):
    rr = sh + 2 + i
    db.cell(rr, sc, s)
    db.cell(rr, sc + 1, f'=COUNTIF({SET},"{s}")')
    db.cell(rr, sc + 2, f'=SUMIF({SET},"{s}",{Rc})')
    db.cell(rr, sc + 2).number_format = "0.00"
bar = BarChart(); bar.title = "Total R by setup"; bar.height = 7; bar.width = 10; bar.type = "bar"
bd = Reference(db, min_col=sc + 2, min_row=sh + 1, max_row=sh + 1 + len(lists["C"][1]))
cats = Reference(db, min_col=sc, min_row=sh + 2, max_row=sh + 1 + len(lists["C"][1]))
bar.add_data(bd, titles_from_data=True); bar.set_categories(cats); bar.legend = None
db.add_chart(bar, "F14")

db.cell(26, 2, "⚠️ Educational tool only. It records and analyses YOUR trades — it does not give advice or guarantee profit.").font = Font(color=MUTED, size=9, italic=True)

# a couple of example rows so the buyer sees it working, clearly marked
examples = [("2026-01-05", "Crypto", "BTCUSDT", "Long", "Breakout", "New York", 60000, 59000, 63000, 63000, 0.05, 1.2, "Confident", "None", "EXAMPLE — delete me"),
            ("2026-01-06", "Crypto", "ETHUSDT", "Short", "Reversal", "London", 2500, 2560, 2380, 2560, 0.4, 0.5, "FOMO", "Chased entry", "EXAMPLE — delete me")]
for i, ex in enumerate(examples):
    rr = head + 1 + i
    for field, val in zip(["Date", "Market", "Symbol", "Direction", "Setup", "Session", "Entry", "Stop", "Target", "Exit", "Size (units)", "Fees $", "Emotion", "Mistake", "Notes"], ex):
        tr[f"{colmap[field]}{rr}"] = val

wb.save("/home/user/cryptppilot-ai/product/trading-journal/Smart-Trading-Journal.xlsx")
print("saved xlsx")
